"""Synthetic fixtures for optional voice treatment and delivery safeguards."""

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import audio, proximity


def db(x):
    return 10 * np.log10(np.mean(x**2) + 1e-15)


def phrase(rate):
    t = np.arange(rate) / rate
    envelope = np.where(t < 0.52, 1.0, np.exp(-(t - 0.52) / 0.043))
    voiced = 0.12 * np.sin(2 * np.pi * 240 * t) + 0.032 * np.sin(2 * np.pi * 480 * t)
    return (voiced * envelope).astype("float32")


@pytest.mark.parametrize("rate", [44100, 48000])
def test_reduce_decaying_energy_without_shifting_pitch_or_clipping_words(rate):
    x = phrase(rate)
    source = x.copy()
    y, report = proximity.process(x, rate, 0.0, 8.0)
    steady = slice(rate // 10, rate // 2)
    falling = slice(round(rate * 0.61), round(rate * 0.68))
    assert len(y) == len(x) and y.dtype == x.dtype and np.array_equal(x, source)
    assert db(y[falling]) < db(x[falling]) - 3
    assert abs(db(y[steady]) - db(x[steady])) < 0.1
    assert np.argmax(abs(np.fft.rfft(x[steady]))) == np.argmax(abs(np.fft.rfft(y[steady])))
    assert abs(report["level_change_db"]) < 0.15
    assert report["tail_reduction_db"] == 8


@pytest.mark.parametrize("rate", [44100, 48000])
def test_quiet_gaps_and_release_survive_processing(rate):
    rng = np.random.default_rng(101)
    breath = rng.normal(0, 0.007, rate // 6).astype("float32")
    floor = rng.normal(0, 0.00003, rate // 3).astype("float32")
    zeros = np.zeros(rate // 3, dtype="float32")
    x = np.r_[floor, phrase(rate), breath, zeros, phrase(rate), floor]
    y, log = proximity.process(x, rate, 1.0, 7.5)
    assert abs(log["level_change_db"]) < 0.25 and np.all(np.isfinite(y))
    assert abs(db(y[: rate // 5]) - db(x[: rate // 5])) < 0.2
    start = len(floor) + rate
    end = start + len(breath)
    assert abs(db(y[start:end]) - db(breath)) < 2
    assert np.all(y[end : end + len(zeros)] == 0)
    assert np.allclose(y, proximity.process(x, rate, 1.0, 7.5)[0])


def test_tone_rebalances_voice_without_making_the_whole_file_louder():
    rate = 48000
    t = np.arange(rate) / rate
    x = (0.12 * np.sin(2 * np.pi * 250 * t) + 0.01 * np.sin(2 * np.pi * 2400 * t)).astype("float32")
    bypass, log = proximity.process(x, rate, 0.0, 0.0)
    assert bypass is x and log is None
    y, log = proximity.process(x, rate, 1.0, 0.0)

    def ratio(clip):
        freq = abs(np.fft.rfft(clip))
        return 20 * np.log10(freq[2400] / freq[250])

    assert 3 < ratio(y) - ratio(x) < 6
    assert abs(db(y) - db(x)) < 0.1 and log["peak_dbfs"] < 0
    assert np.argmax(np.correlate(y[:5000], x[:5000], "full")) in range(4995, 5005)


@pytest.mark.parametrize(
    "cfg",
    [
        {"close_mic": -0.01},
        {"close_mic": 1.1},
        {"tail_reduction_db": 10},
        {"tail_reduction_db": float("nan")},
    ],
)
def test_reject_excessive_settings(cfg):
    with pytest.raises(ValidationError):
        audio.Mastering(**cfg)


def test_final_hiss_checks_and_listening_cues_are_retained(tmp_path):
    rate = 48000
    noise = np.random.default_rng(34).normal(0, 0.00018, rate // 3)
    x = np.r_[noise, phrase(rate), noise, phrase(rate), noise]
    source = tmp_path / "source.wav"
    sf.write(source, x, rate, subtype="PCM_24")
    cfg = audio.Mastering(
        hiss_reduction_db=34, max_hiss_dbfs=-85, close_mic=0.85, tail_reduction_db=7
    )
    result = audio.render([source], [1.0], [], cfg, tmp_path, tmp_path, "Fixture")
    assert result["passed"], result["issues"]
    assert result["speech_frames"] == [(0, len(x))]
    assert result["takes"][0]["source"]["proximity"]["close_mic"] == 0.85
    assert "ends of words" in str(result["acoustic_cues"])
    assert len(result["hiss_probes"]) >= 3
    assert all(max(p["master_dbfs"], p["mobile_dbfs"]) <= -85 for p in result["hiss_probes"])
    voice, _ = sf.read(tmp_path / "voice.wav")
    assert not np.any(voice[len(x) :])


def test_bad_output_blocks_mix(tmp_path, monkeypatch):
    path = tmp_path / "source.wav"
    sf.write(path, phrase(48000), 48000)

    def faulty(x, *args):
        return x * 12, {"level_change_db": 21.58}

    monkeypatch.setattr(proximity, "process", faulty)
    issues = []
    audio._segment(path, audio.Mastering(close_mic=1.0), 1, issues)
    assert "Peak or abrupt jump" in str(issues) and "changed level" in str(issues)
