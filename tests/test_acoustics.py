"""Synthetic fixtures only. No marks of human acceptance on production material."""

from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import acoustics, audio, learning, pacing, recordings
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import Editorial, Manifest, Segment, draft
from meditation_factory.voices import Profile
from meditation_factory.workspace import Store, read, save


def sine(rate=48000, hz=185, duration=1, gain=0.125):
    return (np.sin(2 * np.pi * hz * np.arange(round(rate * duration)) / rate) * gain).astype(
        "float32"
    )


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_detached_ringing_at_either_edge_and_in_preroll(rate):
    x = np.zeros(rate * 4, dtype="float32")
    x[2 * rate : 3 * rate] = sine(rate)
    for start in (0.005, 1.1, 3.98):
        i = round(start * rate)
        pulse = sine(rate, 880, 0.016, 0.013)
        x[i : i + len(pulse)] = pulse
    original = x.copy()
    report = acoustics.inspect_take(x, rate)
    assert [e["at_s"] for e in report["isolated_sounds"]] == pytest.approx(
        [0.005, 1.1, 3.98], abs=0.002
    )
    assert np.array_equal(original, x)


def test_detached_sound_check_excludes_nearby_consonants_and_sustained_air():
    r = 48000
    x = np.zeros(2 * r, dtype="float32")
    x[: r // 10] = sine(r, 1300, 0.1, 0.01)
    x[r - 4800 : r - 4560] = 0.014
    x[r:] = sine(r)
    assert not acoustics.inspect_take(x, r)["isolated_sounds"]


def test_low_frequency_decay_does_not_hide_ringing_click():
    r = 48000
    x = np.zeros(r * 2)
    x[r:] = sine(r)
    x[240:1008] = sine(r, 760, 0.016, 0.012)
    t = np.arange(r // 4) / r
    x[: len(t)] += 0.002 * np.sin(2 * np.pi * 6 * t) * np.exp(-4 * t)
    (event,) = acoustics.inspect_take(x, r)["isolated_sounds"]
    assert event["at_s"] == pytest.approx(0.005, abs=0.002)


def test_delivery_channels_and_mono_downmix(tmp_path):
    x = sine(duration=2)
    path = tmp_path / "output.wav"
    for scale, expected, loss in [(1, 0, 0), (0.5, 6.021, 0.458), (-1, 0, 100)]:
        sf.write(path, np.stack((x, scale * x), axis=1), 48000, subtype="FLOAT")
        checks = acoustics.stereo(path)
        assert checks["left_minus_right_db"] == pytest.approx(expected, abs=0.002)
        assert (
            checks["mono_loss_db"] >= 100
            if scale < 0
            else (checks["mono_loss_db"] == pytest.approx(loss, abs=0.002))
        )
    sf.write(path, x * 0, 48000)
    with pytest.raises(ValueError, match="Invalid stereo"):
        acoustics.stereo(path)
    sf.write(path, np.zeros((100, 2)), 48000)
    with pytest.raises(ValueError, match="Silent stereo"):
        acoustics.stereo(path)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_click_filter_preserves_breath_and_speech(rate):
    # Impulse, sustained soft air, a stop directly before voicing, then a vowel.
    rng = np.random.default_rng(35)
    x = np.zeros(rate * 2, dtype="float32")
    x[rate // 4 : rate // 4 + 32] = 0.015
    x[rate // 2 : rate // 2 + rate // 5] = rng.normal(0, 0.004, rate // 5)
    x[rate - 400 : rate - 355] = 0.012
    x[rate:] = sine(rate)
    original = x.copy()
    findings = acoustics.inspect_take(x, rate)
    assert np.array_equal(original, x)
    assert len(findings["impulses"]) == 1
    assert findings["impulses"][0]["attenuation_db"] == 0
    result = acoustics.inspect_take(x, rate, True)
    assert result["impulses"][0]["at_s"] == pytest.approx(0.25, abs=0.002)
    assert x[rate // 4] == pytest.approx(0.015 * 10 ** (-14 / 20), rel=0.001)
    assert np.array_equal(original[rate // 3 :], x[rate // 3 :])
    assert result["active_edges"] == ["end"]


def test_loud_original_boundary_and_jump_are_never_hidden(tmp_path):
    path = tmp_path / "click.wav"
    x = sine()
    x[24000:30000] = 0
    x[27000] = 0.85
    sf.write(path, x, 48000)
    report = {}
    issues = []
    y, _ = audio._segment(path, audio.Mastering(soften_clicks=True), 1, issues, source=report)
    assert "jump" in str(issues)
    assert report["active_edges"] == ["start", "end"]
    assert y[0] == y[-1] == 0


@pytest.mark.parametrize("rate", [44100, 48000])
def test_faint_tick_with_a_nearby_consonant_is_protected(rate):
    n = round(rate / 1000)
    x = np.full(rate * 2, 0.00016, dtype="float32")
    x[rate:] = sine(rate)
    x[200 * n : 202 * n] = 0.00135  # below the original fixed contrast test
    x[400 * n : 402 * n] = 0.00135
    x[420 * n : 470 * n] = 0.007
    x[600 * n : 612 * n] = 0.00135  # too wide
    original = x.copy()
    candidates = acoustics.inspect_take(x, rate)["impulses"]
    assert len(candidates) == 1 and candidates[0]["attenuation_db"] == 0
    assert np.array_equal(x, original)
    (event,) = acoustics.inspect_take(x, rate, True)["impulses"]
    assert 0 < event["attenuation_db"] <= 22
    assert x[200 * n] == pytest.approx(original[200 * n] * 10 ** (-event["attenuation_db"] / 20))
    assert np.array_equal(x[: 197 * n], original[: 197 * n])
    assert np.array_equal(x[205 * n :], original[205 * n :])


def test_pair_of_ticks_preserves_intervening_air_and_onset():
    n = 48
    x = np.full(96000, 0.00032, dtype="float32")
    x[48000:] = sine()
    for i in (180, 197, 955, 972):
        x[i * n : (i + 2) * n] = 0.006
    before = x.copy()
    events = acoustics.inspect_take(x, 48000, True)["impulses"]
    assert [e["at_s"] for e in events] == [0.18, 0.197]
    assert np.array_equal(x[185 * n : 194 * n], before[185 * n : 194 * n])
    assert np.array_equal(x[205 * n :], before[205 * n :])


def test_deesser_leaves_tone_and_quiet_air_alone():
    x = sine()
    air = sine(hz=7100, gain=0.0008)
    x[12000:22000] = air[12000:22000]
    x[30000:36000] = sine(hz=7400, gain=0.09)[:6000]
    assert acoustics.soften_sibilance(x, 48000, 0)[0] is x
    y, events = acoustics.soften_sibilance(x, 48000, 3)
    assert len(events) == 1
    assert events[0]["depth_db"] == 3
    assert np.allclose(y[:22000], x[:22000])
    assert np.std(y[31500:34500]) / np.std(x[31500:34500]) == pytest.approx(0.72, abs=0.03)
    assert not acoustics.soften_sibilance(sine(hz=6800), 48000, 3)[1]


def test_different_delivery_strengths(tmp_path):
    for i, gain in enumerate([0.06, 0.14]):
        sf.write(tmp_path / f"{i}.wav", sine(gain=gain), 48000)

    def delta(amount):
        cfg = audio.Mastering(level_match=amount)
        a, b = [audio._segment(tmp_path / f"{i}.wav", cfg, i, [])[1] for i in [0, 1]]
        return b - a

    assert delta(0) > 7 and delta(1) < 1
    assert delta(0.5) == pytest.approx((delta(0) + delta(1)) * 0.5)


def test_background_floor_worse_channel_and_silence(tmp_path):
    x = sine(duration=3, gain=0.004)
    for filename in ["bed.wav", "master.wav", "mobile.mp3"]:
        sf.write(tmp_path / filename, np.stack((x, -x), axis=1), 48000)
    issues = []
    cues = []
    rows = acoustics.inspect_rests(
        tmp_path, [(0, 12000), (110000, 140000)], len(x), 48000, -62, cues, issues
    )
    assert len(rows) == len(issues) == len(cues) == 1
    assert rows[0]["master"]["floor_dbfs"] == pytest.approx(-51, abs=0.1)
    assert "segment 1" in issues[0] and rows[0]["at_s"] == 0.45


def test_a_rest_ceiling_can_hold_a_render(tmp_path):
    path = tmp_path / "speech.wav"
    sf.write(path, sine(duration=2), 48000)
    report = audio.render(
        [path],
        [3],
        [audio.Layer(kind="rain", level_db=-28)],
        audio.Mastering(fade_out_s=0.1, max_rest_floor_dbfs=-62),
        tmp_path,
        tmp_path,
        "test",
    )
    assert not report["passed"]
    assert "Persistent sound" in str(report["issues"])
    assert any("background" in c["reason"] for c in report["acoustic_cues"])


def test_placements_preserve_stereo_shape_and_quiet(tmp_path):
    r = 48000
    x = sine(hz=700, duration=3)
    sf.write(tmp_path / "birds.wav", np.stack((x, 0.5 * x), axis=1), r, subtype="FLOAT")
    layer = audio.Layer(
        kind="file",
        path="birds.wav",
        license="test",
        level_db=-36,
        highpass_hz=300,
        duck_db=0,
        placements=[
            {"after_segment": 1, "offset_s": 0.4, "start_s": 1, "duration_s": 1.2, "fade_s": 0.4}
        ],
    )
    name = tmp_path / "bed.wav"
    audio._bed([layer], audio.Mastering(fade_out_s=0), name, tmp_path, [(0, r)], r * 4, -23)
    y, _ = sf.read(name)
    assert not y[: int(1.4 * r)].any() and not y[int(2.6 * r) :].any()
    assert np.std(y[int(1.9 * r) : int(2.1 * r), 0]) == pytest.approx(10 ** (-59 / 20), rel=0.001)
    assert np.allclose(y[:, 0], 2 * y[:, 1])
    assert abs(y[int(1.4 * r) + 5, 0]) < 1e-8


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "rain", "placements": [{"after_segment": 1, "duration_s": 3}]},
        {
            "kind": "file",
            "path": "a",
            "license": "test",
            "placements": [{"after_segment": 2, "duration_s": 1, "fade_s": 0.9}],
        },
    ],
)
def test_invalid_layers(fields):
    with pytest.raises(ValidationError):
        audio.Layer.model_validate(fields)


def test_pause_intent_uses_the_purpose_and_existing_padding():
    m = draft("test", "Evening", Editorial(), text="Rest.\n\nLook up.")
    m.timing = "natural"
    m.purpose = "grounding"
    m.segments = [
        Segment(id=k, text="Take a moment.", pause_for=k)
        for k in ["link", "cue", "practice", "listen", "finish"]
    ]
    assert pacing.plan(m, Profile(), 20, [0.25] * 5) == [1, 2.25, 5.75, 9.75, 4.75]
    m.purpose = "sleep"
    assert pacing.plan(m, Profile(), 20)[3] == 22
    with pytest.raises(ValidationError):
        Segment(id="x", text="rest", pause_for="listen", pause_s=3.0)
    with pytest.raises(ValidationError):
        Manifest.model_validate({**m.model_dump(), "timing": "target"})


def test_sample_command_uses_recordings_only_and_preserves_review_state(tmp_path, capsys):
    save(
        tmp_path / "workspace.json",
        {
            "voices": {"default": {"provider": "recorded"}},
            "beds": {
                "quiet": [
                    {
                        "kind": "file",
                        "path": "bed.wav",
                        "license": "test",
                        "level_db": -40,
                        "placements": [{"after_segment": 2, "duration_s": 1, "fade_s": 0.3}],
                    }
                ]
            },
        },
    )
    s = Store(tmp_path)
    m = draft("session", "Grounding", s.cfg.editorial, text="Rest here.\n\nLook around.")
    m.timing = "natural"
    save(tmp_path / "session.json", m.model_dump(mode="json"))
    src = tmp_path / "take.wav"
    sf.write(src, np.r_[sine(), np.zeros(48000), sine(hz=230)], 48000)
    sf.write(tmp_path / "bed.wav", sine(hz=500, duration=2), 48000)
    cuts = tmp_path / "cuts.json"
    save(cuts, [[1.2, 1.8]])

    def cmd(*args):
        return main(["-w", str(tmp_path), *args])

    assert (
        cmd("prepare", "session", "--source", str(src), "--windows", str(cuts), "--lead-in", ".45")
        == 0
    )
    with pytest.raises(ValueError, match="lead-in"):
        recordings.prepare(s, m, src, [], selected="s02", lead_in_s=0.5)
    p = Production(s, m)
    assert not sf.read(p.voice.files["Rest here."], frames=21600)[0].any()
    assert cmd("sample", "session", "--first", "s02", "--last", "s01") == 2
    assert cmd("sample", "session", "--first", "s02", "--last", "s02") == 0
    (sample,) = list((s.private / "samples").rglob("quality.json"))
    assert read(sample)["sample"] and sf.read(sample.parent / "bed.wav")[0].any()
    report = read(sample)
    assert [item["segment"] for item in report["pacing"]["passages"]] == ["s02"]
    assert report["pauses_s"] == [p.pauses[1]]
    assert report["human_review_required"] and not report["release_approved"]
    assert not p.file.exists() and not s.ledger.exists()
    p.review("editor")
    p.authorize(Decimal(0))
    assert p.produce()["passed"]
    state = read(p.file)
    ref = p.sample("s01", "s02", dry=True)
    assert ref["segments"] == ["s01", "s02"]
    assert ref["pacing"] == p.qa()["pacing"]
    assert not sf.read(Path(ref["preview"]).parent / "bed.wav")[0].any()
    assert read(p.file) == state
    assert p.verified().is_dir()
    (record,) = list(learning.history(s, m.id))
    assert record["speed"] is None and record["stability"] is None
    with pytest.raises(ValueError, match="approved"):
        p.export()
    p.voice.files["Look around."].write_bytes(b"changed")
    with pytest.raises(ValueError, match="recording changed"):
        p.sample("s02", "s02")


def test_reject_synthesis_for_local_sample(tmp_path):
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    m = draft("test", "Grounding", store.cfg.editorial, text="Rest here.")
    p = Production(store, m)
    with pytest.raises(ValueError, match="prepared"):
        p.sample("s01", "s01")
    assert not p.file.exists()


def test_holds_leave_words_and_next_cut_in_source_time(tmp_path):
    x = sine()
    src = tmp_path / "performance.wav"
    sf.write(src, np.r_[x, x * 0, x, x * 0, x], 48000)
    a, b = recordings.split_take(src, [[3.1, 3.9]], tmp_path)
    original = [sf.read(p)[0] for p in [a, b]]
    a, b = recordings.split_take(src, [[3.1, 3.9]], tmp_path, holds=[[1.2, 1.8, 0.4]])
    held = sf.read(a)[0]
    assert len(held) - len(original[0]) == 19200
    assert np.array_equal(held[:48000], original[0][:48000])
    assert np.array_equal(held[115200:], original[0][96000:])
    assert np.array_equal(sf.read(b)[0], original[1])
    for holds in [
        [[1.1, 1.9, 0]],
        [[3.1, 3.9, 0.4]],
        [[0.0, 0.8, 0.2]],
        [[1.0, 1.5, float("nan")]],
        [[1.0, 2.0]],
        {},
    ]:
        with pytest.raises(ValueError):
            recordings.split_take(src, [[3.2, 3.8]], tmp_path, holds=holds)


def test_refuse_click_in_cut_even_if_mean_is_quiet(tmp_path):
    x = sine(duration=2)
    x[48000:60000] = 0
    x[48000:60000:1800] = 0.02
    src = tmp_path / "take.wav"
    sf.write(src, x, 48000)
    with pytest.raises(ValueError, match="Transient"):
        recordings.split_take(src, [[1.0, 1.25]], tmp_path)


def test_inspection_flags_source_floor_and_logs_edits(tmp_path):
    src = tmp_path / "speech.wav"
    rng = np.random.default_rng(44)
    x = np.r_[sine(), rng.normal(0, 0.003, 24000), sine(), np.zeros(24000), sine()]
    x[130000:130024] = 0.025
    sf.write(src, x, 48000)
    report = audio.render(
        [src], [0.1], [], audio.Mastering(soften_clicks=True), tmp_path, tmp_path, "test"
    )
    reasons = str(report["acoustic_cues"])
    assert "hiss" in reasons and "softened click" in reasons
    assert report["takes"][0]["source"]["quiet_window"]["floor_dbfs"] > -54
    assert not report["rests"]
