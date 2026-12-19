from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory.audio import Layer, Mastering, render


def tone(duration: float = 1.0, frequency: int = 310) -> np.ndarray:
    return 0.15 * np.sin(2 * np.pi * frequency * np.arange(round(duration * 24000)) / 24000)


def test_stems_and_pauses(tmp_path: Path):
    sf.write(tmp_path / "a.wav", tone(), 24000)
    sf.write(tmp_path / "b.wav", tone(0.701, 392), 24000)
    sf.write(tmp_path / "music.wav", tone(0.5, 140), 24000)
    layers = [
        Layer(kind="file", path="music.wav", license="original", level_db=-30),
        Layer(kind="rain", seed=2),
    ]
    report = render(
        [tmp_path / "a.wav", tmp_path / "b.wav"],
        [4.001, 0.25],
        layers,
        Mastering(),
        tmp_path,
        tmp_path,
        "Test",
    )
    assert report["passed"], report
    assert len(report["takes"]) == 2
    assert report["transitions"][0]["gap_s"] == pytest.approx(4.001, abs=0.08)
    assert report["duration_s"] == pytest.approx(5.952)
    voice, rate = sf.read(tmp_path / "voice.wav")
    assert not voice[rate : round(rate * 5.001)].any()
    bed, _ = sf.read(tmp_path / "bed.wav")
    assert np.std(bed[rate * 2 : rate * 3]) > np.std(bed[:rate]) * 1.5
    assert np.max(np.abs(bed[[0, -1]])) < 1e-7
    assert sf.info(tmp_path / "master.wav").subtype == "PCM_24"
    assert sf.info(tmp_path / "mobile.mp3").channels == 2


def test_noise_and_gap(tmp_path: Path):
    source = tmp_path / "bad.wav"
    sf.write(source, np.r_[np.random.default_rng(2).normal(0, 0.08, 48000), np.zeros(96000)], 24000)
    report = render([source], [0], [], Mastering(), tmp_path, tmp_path, "Test")
    assert not report["passed"]
    assert "noise" in str(report["issues"]) and "silence" in str(report["issues"])


@pytest.mark.parametrize("level", [0, 1])
def test_unusable_source(tmp_path: Path, level: int):
    source = tmp_path / "bad.wav"
    sf.write(source, np.full(24000, level, dtype=float), 24000)
    with pytest.raises(ValueError, match="Silent|Clipped"):
        render([source], [0], [], Mastering(), tmp_path, tmp_path, "Test")


def test_asset_restrictions(tmp_path: Path):
    with pytest.raises(ValidationError):
        Layer(kind="file", path="a.wav")
    with pytest.raises(ValidationError):
        Layer(kind="file", path="../outside.wav", license="original")
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.wav"
    target.touch()
    (root / "a.wav").symlink_to(target)
    with pytest.raises(ValueError, match="unsafe"):
        Layer(kind="file", path="a.wav", license="original").asset(root)


def test_limiter_preserves_length_and_masks_fail(tmp_path: Path):
    source = tmp_path / "speech.wav"
    signal = tone(4) * 0.4
    signal[24000:24100] *= 14
    sf.write(source, signal, 24000)
    report = render(
        [source],
        [0.5],
        [Layer(kind="surf", level_db=-6, duck_db=0)],
        Mastering(rate=44100),
        tmp_path,
        tmp_path,
        "Test",
    )
    assert "mask" in str(report["issues"])
    assert sf.info(tmp_path / "master.wav").frames == 44100 * 4.5
    assert report["metrics"]["master.wav"]["true_peak_db"] <= -1
