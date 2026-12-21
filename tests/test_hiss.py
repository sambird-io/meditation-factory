"""Synthetic speech, breaths and quiet shoulders. Never upload a voice fixture."""

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import audio, hiss


def tone(rate, seconds=1):
    t = np.arange(round(rate * seconds)) / rate
    return (0.15 * np.sin(2 * np.pi * 211 * t)).astype("float32")


def noise(rate, seconds, db=-72):
    return (
        np.random.default_rng(726)
        .normal(0, 10 ** (db / 20), round(rate * seconds))
        .astype("float32")
    )


@pytest.mark.parametrize("rate", [44100, 48000])
def test_three_band_cleanup_preserves_timing_voice_breath_and_exact_holds(rate):
    lead = noise(rate, 0.3)
    breath = noise(rate, 0.18, -38)
    x = np.r_[
        lead, tone(rate), breath, tone(rate), lead, np.zeros(rate // 4, dtype="float32"), lead
    ]
    original = x.copy()
    bypass, raw = hiss.prepare(x, rate, 0)
    result, cleaned = hiss.prepare(x, rate, 32)
    assert bypass is x and np.array_equal(x, original)
    assert len(result) == len(x) and np.isfinite(result).all()
    assert cleaned["status"] == "applied"
    for a, b in zip(raw["windows"], cleaned["windows"], strict=True):
        assert (a["first"], a["stop"], a["before_dbfs"]) == (
            b["first"],
            b["stop"],
            b["before_dbfs"],
        )
        assert a["after_dbfs"] - b["after_dbfs"] > 26
    assert np.max(abs(result[rate // 2 : rate * 2] - x[rate // 2 : rate * 2])) < 1e-6
    assert np.all(result[-len(lead) - rate // 4 : -len(lead)] == 0)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_short_friction_surrounded_by_words_does_not_register_as_noise(rate):
    air = noise(rate, 0.12, -44)
    x = np.r_[noise(rate, 0.3), tone(rate), air, tone(rate), noise(rate, 0.3)]
    y, result = hiss.prepare(x, rate, 34)
    assert result["ambiguous"] == [130]
    assert [w["position"] for w in result["windows"]] == ["entrance", "exit"]
    assert np.allclose(y[round(1.3 * rate) : round(1.42 * rate)], air, atol=1e-5)


def test_no_guessing_a_profile_from_silence_or_unbroken_speech():
    for x in [np.zeros(48000), tone(48000), np.r_[tone(48000), np.zeros(12000)]]:
        y, result = hiss.prepare(x, 48000, 32)
        assert y is x and result["status"] != "applied"


def test_louder_floor_must_not_hide_from_measurement():
    x = np.r_[noise(48000, 0.19, -47), tone(48000)]
    result, analysis = hiss.prepare(x, 48000, 34)
    assert analysis["windows"][0]["before_dbfs"] > -54
    assert analysis["status"] == "insufficient quiet audio"
    assert result is x


def test_hiss_next_to_words_fails_even_when_inserted_pause_is_silent(tmp_path):
    r = 48000
    path = tmp_path / "noisy.wav"
    quiet = noise(r, 0.21)
    sf.write(path, np.r_[quiet, tone(r), quiet, tone(r), quiet], r, subtype="PCM_24")

    def render(depth):
        folder = tmp_path / str(depth)
        folder.mkdir()
        cfg = audio.Mastering(hiss_reduction_db=depth, max_hiss_dbfs=-85, max_rest_floor_dbfs=-75)
        return audio.render([path], [2], [], cfg, folder, tmp_path, "Test")

    raw = render(0)
    cleaned = render(34)
    assert not raw["passed"] and cleaned["passed"], cleaned["issues"]
    assert raw["rests"][0]["mobile"]["floor_dbfs"] < -95
    assert len(raw["issues"]) == 3 and all("Broadband noise" in note for note in raw["issues"])
    assert cleaned["speech_frames"] == raw["speech_frames"]
    assert [w["position"] for w in cleaned["hiss_probes"]] == ["entrance", "within", "exit"]
    for a, b in zip(raw["hiss_probes"], cleaned["hiss_probes"], strict=True):
        assert a["at_s"] == b["at_s"] and a["duration_s"] == b["duration_s"]
        for field in ["master_dbfs", "mobile_dbfs"]:
            assert b[field] < a[field] - 25
    assert any("untreated" in cue["reason"] for cue in cleaned["acoustic_cues"])


def test_check_both_channels_and_fail_closed_on_missing_data(tmp_path):
    x = noise(48000, 0.3, -55)
    path = tmp_path / "stereo.wav"
    sf.write(path, np.column_stack([x, -x]), 48000)
    with sf.SoundFile(path) as f:
        assert hiss._measure(f, 0, len(x)) > -62
        with pytest.raises(ValueError, match="Missing"):
            hiss._measure(f, 0, len(x) + 1)


def test_missing_window_is_reported_when_hiss_gate_enabled(tmp_path):
    rate = 48000
    path = tmp_path / "tone.wav"
    sf.write(path, tone(rate), rate)
    report = audio.render(
        [path], [1], [], audio.Mastering(max_hiss_dbfs=-85), tmp_path, tmp_path, "Test"
    )
    assert not report["passed"]
    assert "No quiet interval" in str(report["issues"])


@pytest.mark.parametrize(
    "config",
    [
        {"hiss_reduction_db": 37},
        {"hiss_reduction_db": -1},
        {"max_hiss_dbfs": -10},
        {"max_hiss_dbfs": float("nan")},
    ],
)
def test_invalid_noise_settings(config):
    with pytest.raises(ValidationError):
        audio.Mastering(**config)


def test_tonal_signal_does_not_register_as_broadband_noise():
    r = 48000
    tone_db = hiss._sustained(hiss._broadband(0.02 * tone(r), r))
    noise_db = hiss._sustained(hiss._broadband(noise(r, 1, -68), r))
    assert tone_db < -105 < noise_db


@pytest.mark.parametrize("where", ["master.wav", "mobile.mp3"])
def test_check_assembled_audio_even_when_voice_probe_was_clean(tmp_path, where):
    r = 48000
    x = np.r_[np.zeros(9600), tone(r)]
    _, report = hiss.prepare(x, r, 0)
    stereo = np.zeros((len(x), 2))
    for name in ["bed.wav", "master.wav", "mobile.mp3"]:
        y = stereo.copy()
        if name == where:
            y[:9600, 1] = noise(r, 0.2, -69)
        # Use lossless input to isolate which channel the verifier reads.
        sf.write(tmp_path / name, y, r, subtype="FLOAT", format="WAV")
    takes = [{"source": {"hiss": report}, "lead_s": 0.2}]
    cues = []
    issues = []
    (probe,) = hiss.verify(tmp_path, [(0, len(x))], takes, r, -85, cues, issues)
    assert probe["before_dbfs"] < -105
    assert probe["bed_dbfs"] < -105
    assert len(issues) == 1 and "Broadband noise" in issues[0]
    assert any("wash of hiss" in cue["reason"] for cue in cues)
    assert any("exit" in cue["reason"] for cue in cues)
    # Even without an explicit blocking threshold, require a listening decision.
    cues.clear()
    issues.clear()
    hiss.verify(tmp_path, [(0, len(x))], takes, r, None, cues, issues)
    assert cues and not issues
