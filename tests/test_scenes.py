"""Synthetic calibrated stem controls, including the failure cases for a quiet interval."""

import numpy as np
import pytest
import soundfile as sf

from meditation_factory import acoustics, audio, pacing, scenes, score
from meditation_factory.scripts import Editorial, Manifest
from meditation_factory.workspace import Workspace

RATE = 48000


def stem(**changes):
    fields = {
        "kind": "stem",
        "path": "air.wav",
        "license": "Generated test fixture",
        "level_db": 0,
        "duck_db": 0,
    }
    return audio.Layer(**{**fields, **changes})


def test_event_tail_protection_and_automation():
    x = np.ones((RATE, 2))
    dest = np.zeros_like(x)
    event = scenes.Cue(
        asset="low",
        purpose="Signal a return",
        at_s=0.125,
        offset_s=0.2,
        duration_s=0.5,
        in_s=0.03,
        out_s=0.1,
        gain_db=-12,
        decay_db=8,
    )
    scenes.place(dest, x, event, RATE, protected=[(0.625, 0.72)])
    assert np.all(x == 1)
    assert np.array_equal(dest[:, 0], dest[:, 1])
    assert not dest[:6001].any() and not dest[29999:].any()
    assert dest[18000, 0] == pytest.approx(10 ** (-16 / 20), abs=1e-5)
    with pytest.raises(ValueError, match="protected"):
        scenes.place(dest, x, event, RATE, protected=[(0.625 - 1 / RATE, 0.72)])
    with pytest.raises(ValueError, match="past source"):
        scenes.place(dest, x[:24000], event, RATE)
    with pytest.raises(ValueError):
        scenes.place(dest, x[:, 0], event, RATE)
    controls = [[0.2, 0], [0.8, -12]]
    scenes.automate(x, RATE, controls)
    assert x[0, 0] == 1 and x[-1, 0] == pytest.approx(10 ** (-12 / 20))
    assert x[24000, 0] == pytest.approx(10 ** (-6 / 20))
    assert np.abs(np.diff(x[:, 0])).max() < 1e-4
    for points in [[[0.3, 0], [0.1, 2]], [[0, np.nan]], [[1.01, 0]], [[0, 95]]]:
        with pytest.raises(ValueError):
            scenes.automate(x, RATE, points)


def test_one_shot_cannot_reenter_as_a_loop(tmp_path):
    for changes in (
        {"path": "../x"},
        {"duck_db": 1},
        {"highpass_hz": 10},
        {"level_db": 1},
        {"license": " "},
    ):
        with pytest.raises(ValueError):
            stem(**changes)
    with pytest.raises(ValueError):
        audio.Layer(kind="file", path="x.wav", license="test", level_db=-3)
    with pytest.raises(ValueError):
        audio.Layer(kind="stem", path="x.wav", license="test", duck_db=0)
    path = tmp_path / "bed.wav"
    signal = np.zeros((RATE * 3, 2), dtype="float32")
    signal[22500:35000] = 0.01
    signal[RATE : RATE * 2, 0] = -0.003

    def combine(layers, x=signal, rate=RATE):
        sf.write(tmp_path / "air.wav", x, rate, subtype="FLOAT")
        return scenes.combine(
            layers, audio.Mastering(), path, tmp_path, [(RATE, RATE * 2)], len(signal)
        )

    result = combine([stem()])
    actual = sf.read(path, dtype="float32")[0]
    assert np.array_equal(actual, signal)
    assert not actual[2 * RATE :].any()
    assert result["max_speech_bed_dbfs"] == pytest.approx(-53.47, abs=0.01)
    assert result["max_100ms_channel_dbfs"] == pytest.approx(-40)
    with pytest.raises(ValueError):
        combine([stem()], signal[:-1])
    with pytest.raises(ValueError):
        combine([stem()], rate=44100)
    with pytest.raises(ValueError):
        combine([stem(), audio.Layer(kind="rain")])
    with pytest.raises(ValueError):
        combine([stem()], signal[:, 0])
    for pos, invalid in [(0, 0.2), (-1, 0.8), (75900, np.nan), (48000, 1)]:
        copy = signal.copy()
        copy[pos] = invalid
        with pytest.raises(ValueError):
            combine([stem()], copy)


def test_printed_scene_retains_rest_floor_and_reports_interference(tmp_path):
    t = np.arange(3 * RATE) / RATE
    air = np.tile((0.008 * np.sin(2 * np.pi * 721 * t))[:, None], (1, 2))
    sf.write(tmp_path / "bed.wav", air, RATE, subtype="FLOAT")

    def inspect(sound, gain):
        # Lossless containers under both filenames isolate the residual logic
        # from the codec. The integration test below uses actual MP3.
        for name in ("master.wav", "mobile.mp3"):
            sf.write(tmp_path / name, sound, RATE, format="WAV", subtype="FLOAT")
        issues = []
        rows = acoustics.inspect_rests(
            tmp_path, [(0, RATE)], len(air), RATE, -62, [], issues, reference_gain=gain
        )
        return issues, rows[0]["mobile"]

    issues, orig = inspect(1.5 * air, None)
    assert issues and orig["floor_dbfs"] > -62
    issues, ok = inspect(1.5 * air, 1.5)
    assert not issues and ok["floor_dbfs"] > -62
    assert ok["residual_floor_dbfs"] < -100
    # No adaptive fit to the observed mix. Even an over-loud copy fails.
    assert inspect(2 * air, 1.5)[0]
    left_only = 1.5 * air
    left_only[RATE:, 0] += 0.004
    assert inspect(left_only, 1.5)[0]
    burst = 1.5 * air
    burst[2 * RATE : 2 * RATE + RATE // 4] += 0.01
    assert any("residual" in issue for issue in inspect(burst, 1.5)[0])


def test_arrival_fits_guided_time_and_keeps_default_fingerprint():
    from pathlib import Path

    script = (Path(__file__).parents[1] / "examples" / "one-sound.score").read_text()
    m = score.parse("test", script, Editorial())
    material = m.model_dump(mode="json")
    assert "arrival_s" not in material
    a = Manifest.model_validate({**material, "arrival_s": 3.21})
    assert a.model_dump()["arrival_s"] == 3.21
    cfg = Workspace()
    before = score.preflight(m, cfg)
    after = score.preflight(a, cfg)
    assert after["estimated_duration_s"] == m.target_s
    assert after["estimated_minimum_s"] == pytest.approx(before["estimated_minimum_s"] + 3.21)
    profile = cfg.voices[a.narration]
    spoken = sum(len(s.text.split()) for s in a.segments) * 60 / profile.wpm
    gaps = pacing.plan(a, profile, spoken)
    assert round(spoken * RATE) + sum(round(v * RATE) for v in gaps) + round(
        a.arrival_s * RATE
    ) == round(a.target_s * RATE)
    with pytest.raises(ValueError):
        Manifest.model_validate({**material, "arrival_s": 40})


def test_rendered_stem_preserves_exact_placement_and_mp3_evidence(tmp_path):
    t = np.arange(2 * RATE) / RATE
    x = 0.1 * np.sin(2 * np.pi * t * 273) * np.hanning(len(t))
    source = tmp_path / "take.wav"
    sf.write(source, x, RATE)
    t = np.arange(5 * RATE) / RATE
    bed = np.tile((0.002 * np.sin(2 * np.pi * t * 119) * np.hanning(len(t)))[:, None], (1, 2))
    sf.write(tmp_path / "air.wav", bed, RATE, subtype="PCM_24")
    cfg = audio.Mastering(max_rest_floor_dbfs=-62, bitrate_kbps=192)
    report = audio.render([source], [2], [stem()], cfg, tmp_path, tmp_path, "Mock", arrival_s=1)
    assert report["passed"], report["issues"]
    assert report["speech_frames"] == [(RATE, 3 * RATE)]
    assert report["duration_s"] == 5
    assert report["rests"][0]["mobile"]["residual_p95_dbfs"] < -62
    assert sf.info(tmp_path / "mobile.mp3").format == "MP3"
    assert sf.info(tmp_path / "master.wav").subtype == "PCM_24"
    assert not sf.read(tmp_path / "voice.wav", frames=RATE)[0].any()


def test_versioned_profile_preflight_and_source_identity(tmp_path):
    """Only fixture files. A fader changes the render identity without changing speech keys."""
    from pathlib import Path

    from meditation_factory import phrases
    from meditation_factory.engine import Production
    from meditation_factory.workspace import Store, read, save

    base = Path(__file__).parents[1] / "examples"
    data = read(base / "production-profile.json")
    assert data["version"] == 1
    phrases.Treatment.model_validate(data["treatment"])
    manifest = score.parse("test", (base / "one-sound.score").read_text(), Editorial())
    practice = Manifest.model_validate({**manifest.model_dump(), **data["manifest_fields"]})
    save(tmp_path / "workspace.json", data["workspace"])
    store = Store(tmp_path)
    assert store.cfg.budget.job_usd == store.cfg.budget.month_usd == 0
    assert not store.cfg.budget.retries
    layers = store.cfg.beds[practice.ambience]
    (tmp_path / "assets").mkdir()
    size = round(practice.target_s * RATE)
    # Sparse empty test stems exercise the header and hash checks without any real media.
    for layer in layers:
        with sf.SoundFile(tmp_path / layer.path, "w", RATE, 2, subtype="PCM_24") as writer:
            writer.seek(size - 1)
            writer.write(np.zeros((1, 2)))
    p = Production(store, practice)
    assert not p.issues
    assert p.snapshot["assets"].keys() == {s.path for s in layers}
    assert p.estimate()["estimated_duration_s"] == practice.target_s
    first = list(p.take_keys())
    store.cfg.beds[practice.ambience][0].level_db = -3
    q = Production(store, practice)
    assert q.rev != p.rev and list(q.take_keys()) == first
    datum = np.zeros((10 * RATE, 2))
    for row in data["events"]:
        scenes.place(datum, np.full_like(datum, 0.1), scenes.Cue(**row), RATE, protected=[(9, 10)])
    assert datum.max() > 0 and not datum[9 * RATE :].any()
    with pytest.raises(ValueError, match="protected"):
        scenes.place(
            datum, datum.copy(), scenes.Cue(**data["events"][1]), RATE, protected=[(8, 10)]
        )
    air = np.ones((12000, 2))
    scenes.automate(air, 100, data["air_gain_db"])
    assert air[4500, 0] == pytest.approx(10 ** (-5 / 20))
    assert data["protected"][0][0] > max(row["at_s"] + row["duration_s"] for row in data["events"])
    sf.write(tmp_path / layers[0].path, np.zeros((RATE, 2)), RATE)
    assert any("full-duration" in issue for issue in Production(store, practice).issues)
    layers.append(audio.Layer(kind="rain"))
    assert any("dedicated" in issue for issue in Production(store, practice).issues)


def test_legacy_rest_floor_keeps_its_absolute_threshold(tmp_path):
    # A general file bed cannot benefit from the known-stem residual rule.
    t = np.arange(3 * RATE) / RATE
    bed = np.tile((0.005 * np.sin(2 * np.pi * 680 * t))[:, None], (1, 2))
    for name in ("bed.wav", "mobile.mp3", "master.wav"):
        sf.write(tmp_path / name, bed, RATE, format="WAV", subtype="FLOAT")
    issues = []
    rows = acoustics.inspect_rests(tmp_path, [(0, RATE)], len(bed), RATE, -62, [], issues)
    assert any("Persistent sound" in message for message in issues)
    assert "residual_floor_dbfs" not in rows[0]["mobile"]


def test_partial_sample_does_not_rewind_the_scene(tmp_path):
    from pathlib import Path

    from meditation_factory import recordings
    from meditation_factory.engine import Production
    from meditation_factory.workspace import Store, save

    text = (Path(__file__).parents[1] / "examples" / "one-sound.score").read_text()
    m = score.parse("test", text, Editorial())
    m = Manifest.model_validate(
        {**m.model_dump(), "ambience": "printed", "arrival_s": 1.5, "target_s": 84}
    )
    save(
        tmp_path / "workspace.json",
        {
            "beds": {"printed": [stem().model_dump()]},
            "voices": {"default": {"provider": "recorded"}},
        },
    )
    store = Store(tmp_path)
    with sf.SoundFile(tmp_path / "air.wav", "w", RATE, 2, subtype="PCM_24") as f:
        f.seek(round(m.target_s * RATE) - 1)
        f.write(np.zeros((1, 2)))
    for i, seg in enumerate(m.segments):
        signal = 0.1 * np.sin(2 * np.pi * (170 + i) * np.arange(2 * RATE) / RATE)
        sf.write(tmp_path / "source.wav", np.r_[np.zeros(6000), signal, np.zeros(6000)], RATE)
        recordings.prepare(store, m, tmp_path / "source.wav", [], selected=seg.id)
    trial = Production(store, m)
    assert not trial.issues
    with pytest.raises(ValueError, match="complete aligned scene"):
        trial.sample("choose", "detail")
    assert trial.sample("here", "settle", dry=True)["speech_frames"][0][0] == 72000
    assert trial.sample("choose", "detail", dry=True)["speech_frames"][0][0] == 0
    assert not trial.file.exists()
    sf.write(tmp_path / "air.wav", np.zeros((5, 2)), RATE)
    with pytest.raises(ValueError, match="Ambience changed"):
        trial.sample("here", "end")
    assert not trial.file.exists()
