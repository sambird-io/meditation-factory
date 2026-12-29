"""Generated signals only. These tests do not establish a listener's preference."""

import json

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import audio, cli, consistency, quality
from meditation_factory.scripts import Editorial, draft
from meditation_factory.voices import Profile


def syllables(rate, presence=0.12):
    t = np.arange(rate * 4) / rate
    # Distinct levels without any change in pitch or upper-band balance.
    envelope = 10 ** ((-8 + 7 * np.sin(2 * np.pi * 2 * t)) / 20)
    return (
        0.2 * envelope * (np.sin(2 * np.pi * 225 * t) + presence * np.sin(2 * np.pi * 2250 * t))
    ).astype("float32")


@pytest.mark.parametrize("rate", [44100, 48000])
def test_meter_ignores_gain_and_long_rest_but_preserves_dynamics(tmp_path, rate):
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    x = syllables(rate)
    sf.write(a, x, rate, subtype="FLOAT")
    quiet = np.zeros(12 * rate, dtype="float32")
    channel = np.r_[x, quiet, x] * 0.1
    sf.write(b, np.column_stack([channel, channel]), rate, subtype="FLOAT")
    first, second = consistency.benchmark(a), consistency.benchmark(b)
    assert 11 < first["voice_range_db"] < 14
    assert first["voice_range_db"] == pytest.approx(second["voice_range_db"], abs=0.2)
    assert 0 < first["phrase_range_db"] < first["voice_range_db"]
    assert second["eligible_s"] == first["eligible_s"] * 2


@pytest.mark.parametrize("rate", [44100, 48000])
def test_voice_control_preserves_silence_and_air(rate):
    x = syllables(rate)
    breath = np.random.default_rng(42).normal(0, 0.009, rate // 3)
    silence = np.zeros(rate // 2)
    full = np.r_[x, silence, breath, silence, x].astype("float32")
    result = consistency._smooth_voice(full, rate, 0.8, 1.2)
    assert len(result) == len(full)
    assert np.array_equal(result, consistency._smooth_voice(full, rate, 0.8, 1.2))
    a = len(x)
    b = a + len(silence)
    assert not result[a:b].any()
    assert np.max(abs(result)) < 1
    diff = 10 * np.log10(np.mean(result[b : b + len(breath)] ** 2) / np.mean(breath**2))
    assert abs(diff) < 0.5
    before, after = (consistency.summary(consistency._frames(y, rate)) for y in (full, result))
    assert 5 < after["voice_range_db"] < before["voice_range_db"] - 2
    assert np.argmax(abs(np.fft.rfft(result[:a]))) == np.argmax(abs(np.fft.rfft(x)))


@pytest.mark.parametrize(
    "settings",
    [
        {"tone_match": 1.1},
        {"voice_compression": -0.1},
        {"voice_range_db": [8, 8]},
        {"voice_range_db": [13, 8]},
        {"voice_range_db": [-1, 10]},
        {"voice_range_db": [1, 19]},
        {"voice_range_db": [10]},
        {"voice_range_db": [1, float("nan")]},
    ],
)
def test_invalid_settings_fail(settings):
    with pytest.raises(ValidationError):
        audio.Mastering(**settings)


def test_local_benchmark_has_no_workspace_or_approval(tmp_path, capsys):
    p = tmp_path / "test.wav"
    sf.write(p, syllables(24000), 24000)
    root = tmp_path / "missing"
    assert cli.main(["-w", str(root), "benchmark", str(p)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result.pop("lufs") < -10 and result.pop("true_peak_db") < 0
    assert result.pop("lra_lu") >= 0
    assert result == {"file": "test.wav", **consistency.benchmark(p)}
    assert not root.exists()


@pytest.mark.parametrize("kind", ["silence", "short", "antiphase", "fricative"])
def test_insufficient_voice_has_no_score(tmp_path, kind):
    sr = 24000
    x = syllables(sr)
    sample = {
        "silence": np.zeros(sr * 3),
        "short": x[:sr],
        "antiphase": np.column_stack((x, -x)),
        "fricative": np.sin(2 * np.pi * 6000 * np.arange(sr * 4) / sr) * 0.1,
    }[kind]
    sf.write(tmp_path / "test.wav", sample, sr, subtype="FLOAT")
    result = consistency.benchmark(tmp_path / "test.wav")
    assert result["voice_range_db"] is result["phrase_range_db"] is None


def test_bounds_on_each_file_include_insufficient_and_flat_signals(tmp_path):
    rate = 48000
    x = syllables(rate)
    sf.write(tmp_path / "voice.wav", x, rate)
    sf.write(tmp_path / "master.wav", x[:rate], rate)
    sf.write(
        tmp_path / "mobile.mp3", np.sin(2 * np.pi * 225 * np.arange(4 * rate) / rate) * 0.1, rate
    )
    issues = []
    result = consistency.inspect(
        tmp_path,
        [(0, len(x))],
        [{"lead_s": 0}],
        audio.Mastering(voice_range_db=[6, 11]),
        [],
        issues,
    )
    assert len(issues) == 3
    assert result["master.wav"]["voice_range_db"] is None
    assert result["voice.wav"]["voice_range_db"] > 11
    assert result["mobile.mp3"]["voice_range_db"] < 6


def test_tone_clamp_and_real_render_are_audited(tmp_path):
    sr = 48000
    paths = []
    for i, colour in enumerate([0.1, 0.12, 0.54]):
        p = tmp_path / f"{i}.wav"
        sf.write(p, syllables(sr, colour), sr)
        paths.append(p)
    settings = audio.Mastering(tone_match=1.0, voice_compression=0.8)
    result = audio.render(paths, [0.8, 0.8, 0.8], [], settings, tmp_path, tmp_path, "Comparison")
    assert result["passed"], result["issues"]
    assert result["takes"][-1]["source"]["balance"]["tone_adjustment_db"] == -2
    assert len(result["consistency"]["mobile.mp3"]["passages"]) == 3
    assert any("finished MP3" in c["reason"] for c in result["acoustic_cues"])
    x, _ = sf.read(tmp_path / "voice.wav", dtype="float32")
    for (a, z), take in zip(result["speech_frames"], result["takes"], strict=True):
        assert take["level_db"] == consistency.active_level(x[a:z], sr)
        assert not np.any(x[z : z + sr // 2])
    assert (
        result["consistency"]["mobile.mp3"]["voice_range_db"]
        == consistency.benchmark(tmp_path / "mobile.mp3")["voice_range_db"]
    )


def test_comparison_cue_replays_the_previous_sentence():
    m = draft("first", "Morning", Editorial(), text="Sit down.\n\nLook up.")
    cue = {"segment": 2, "at_s": 10, "reason": "Check the finished MP3 for tone at the return"}
    passage = {
        "segment": m.segments[1].id,
        "at_s": 10,
        "end_s": 11,
        "replay_from_s": 1.3,
        "listen_for": [],
    }
    report = {
        "duration_s": 12.0,
        "rate": 100,
        "speech_frames": [[0, 350], [990, 1100]],
        "acoustic_cues": [cue],
        "pacing": {"passages": [passage]},
    }
    evidence = {
        "audio_sha256": "0" * 64,
        "recogniser": "test",
        "words": [
            {"text": t, "start": s, "end": s + 0.2, "confidence": 0.98}
            for t, s in zip(["Sit", "down", "Look", "up"], [2.0, 2.3, 10.0, 10.3], strict=True)
        ],
    }
    sheet = quality.assess(m, Profile(), report, evidence, "0" * 64, "test")
    event = next(c for c in sheet["cues"] if "finished MP3" in c["reason"])
    assert event["segment"] == m.segments[1].id and event["replay_from_s"] == 1.3


def test_uniform_passages_bypass_balancing(tmp_path):
    rate = 48000
    x = 0.1 * np.sin(2 * np.pi * 225 * np.arange(2 * rate) / rate)
    f = tmp_path / "narration.wav"
    sf.write(f, x, rate, subtype="FLOAT")
    raw = f.read_bytes()
    cues, issues, takes = [], [], [{"source": {}}]
    consistency.balance(
        f, [(0, len(x))], takes, audio.Mastering(voice_compression=1.0), cues, issues
    )
    assert not cues and not issues
    assert not takes[0]["source"] and f.read_bytes() == raw


def test_local_flat_ending_prompts_listening_even_with_good_average(tmp_path):
    rate = 48000
    wave = syllables(rate)
    fixed = 0.07 * np.sin(2 * np.pi * 225 * np.arange(len(wave)) / rate)
    initial = consistency._smooth_voice(wave, rate, 0.5, 0.0)
    x = np.concatenate([initial] * 6 + [fixed] * 3)
    spans = [(i * len(wave), (i + 1) * len(wave)) for i in range(9)]
    for name in ("voice.wav", "master.wav", "mobile.mp3"):
        sf.write(tmp_path / name, x, rate)
    cues, issues = [], []
    report = consistency.inspect(
        tmp_path, spans, [{"lead_s": 0} for _ in spans], audio.Mastering(), cues, issues
    )
    assert 7 < report["mobile.mp3"]["voice_range_db"] < 12
    assert any("passages 7–9" in event["reason"] and event["segment"] == 7 for event in cues)


def test_no_false_match_from_one_or_two_takes(tmp_path):
    rate = 48000
    data = np.r_[syllables(rate), syllables(rate, 0.4)]
    path = tmp_path / "voice.wav"
    sf.write(path, data, rate, subtype="FLOAT")
    takes = [{"source": {}}, {"source": {}}]
    issues, cues = [], []
    settings = audio.Mastering(tone_match=1.0)
    consistency.balance(
        path, [(0, len(data) // 2), (len(data) // 2, len(data))], takes, settings, cues, issues
    )
    assert all("Insufficient voice" in event["reason"] for event in cues)
    assert not issues and len(cues) == 2 and np.array_equal(sf.read(path)[0], data)


def test_drift_across_the_session_without_a_large_jump():
    profiles = [
        {"tone_db": v, "strong_dbfs": -16} for v in [-20, -19, -18, -17, -15, -13, -12, -10, -9]
    ]
    cues = []
    consistency._compare(
        profiles,
        [(24000 * i, 24000 * (i + 1)) for i in range(9)],
        [{"lead_s": 0} for _ in profiles],
        24000,
        cues,
    )
    assert {event["segment"] for event in cues} == {1, 8, 9}
    assert all("whole recording" in event["reason"] for event in cues)


def evidence(text, sha="0" * 64):
    return {
        "audio_sha256": sha,
        "recogniser": "fixture",
        "words": [
            {"text": word, "start": i * 0.4, "end": i * 0.4 + 0.32, "confidence": 0.9}
            for i, word in enumerate(text.split())
        ],
    }


def test_cross_check_preserves_conflicts_despite_exact_primary():
    text = "Come back to this quiet room."
    m = draft("room", "Quiet", Editorial(), text=text)
    sheet = quality.assess(m, Profile(), {"duration_s": 5}, evidence(text), "0" * 64, "test")
    quality.cross_check(
        sheet,
        [evidence("Come back to quiet room room"), evidence("Come back to that quiet room")],
        5,
    )
    assert sheet["summary"]["matched"] == 6 and sheet["summary"]["cross_checks"] == 2
    assert sheet["summary"]["cues"] == len(sheet["cues"])
    assert sheet["summary"]["flagged_words"] >= 1
    assert "missed" in str(sheet["words"][3]["flags"])
    assert "that" in str(sheet["words"][3]["flags"])
    assert sheet["cues"][-1]["replay_from_s"] == 0.0
    assert "extra word" in sheet["cues"][-1]["reason"]
    with pytest.raises(ValueError, match="different audio"):
        quality.cross_check(sheet, [evidence(text, "1" * 64)], 5)
    with pytest.raises(ValueError, match="Duplicate"):
        quality.cross_check(sheet, [evidence(text)], 5)


def test_finished_check_reuses_takes_and_rejects_changed_evidence(tmp_path):
    from decimal import Decimal

    from meditation_factory import recordings
    from meditation_factory.engine import Production
    from meditation_factory.workspace import Store, save

    save(
        tmp_path / "workspace.json",
        {
            "voices": {"default": {"provider": "recorded", "rights": "test"}},
            "mastering": {"voice_compression": 0.65, "voice_range_db": [2, 17]},
        },
    )
    store = Store(tmp_path)
    m = draft("listen", "Morning", Editorial(), text="Hear a sound.")
    source = tmp_path / "source.wav"
    sf.write(source, syllables(48000), 48000)
    recordings.prepare(store, m, source, [])
    p = Production(store, m)
    p.review("editor")
    p.authorize(Decimal(0))
    assert p.produce()["technical_passed"]
    sha = p.state["hashes"]["mobile.mp3"]
    primary = evidence("Hear a sound.", sha)
    secondary = evidence("Hear a sound sound.", sha)
    p.audit(primary, [secondary])
    result = p.qa()
    assert result["audit_summary"]["cross_checks"] == 1
    assert result["pending_listening_decisions"] > 3 and not result["release_approved"]
    out = p.verified()
    (out / "cross-checks.json").write_text("[]")
    with pytest.raises(ValueError):
        p.qa()
