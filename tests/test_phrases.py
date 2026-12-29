"""Synthetic signals for local speech analysis. No customer material or network."""

import numpy as np
import pytest

from meditation_factory import phrases as ph


def two_phrases():
    t = np.arange(ph.RATE) / ph.RATE
    low = np.sin(2 * np.pi * 175 * t)
    body = low + 0.12 * np.sin(2 * np.pi * 1700 * t)
    return np.concatenate([0.05 * body, np.zeros(ph.RATE), 0.10 * body]).astype("float32")


def test_frozen_window_and_bounded_ride():
    x = two_phrases()
    original = x.copy()
    report = ph.analyse(x)
    assert len(report["returns"]) == 1
    window = report["returns"][0]
    assert window["delta"] == pytest.approx(6.02, abs=0.05)
    assert (window["start_s"], window["end_s"]) == (1.0, 2.0)
    cfg = ph.Treatment(
        control=ph.Curve(
            db=[[0, 1], [1, 1], [2, -2]], presence=[[0, 1]], reason="Manual lift and easing"
        ),
        stabilise=0.8,
        warmth_db=0.5,
        air_db=-1,
        deess_db=2.5,
        ease_in_db=1,
    )
    y, trace = ph.process(x, cfg)
    assert np.array_equal(original, x)
    assert len(y) == len(x) and not y[ph.RATE : 2 * ph.RATE].any()
    assert -2.2 <= trace["ride_min_db"] < trace["ride_max_db"] <= 1.9
    y2, trace2 = ph.process(x, cfg)
    assert trace == trace2 and np.array_equal(y, y2)
    current = ph.analyse(y)
    assert 0.3 < current["returns"][0]["delta"] < 5.5
    assert ph.distance(report["profile"], report["profile"])["listen_for"] == []
    assert "weighted_db" in ph.distance(report["profile"], ph.profile(x / 2))["listen_for"]


def test_silence_insufficient_evidence_and_invalid_inputs():
    blank = np.zeros(ph.RATE)
    assert ph.analyse(blank) == {"returns": [], "profile": None}
    assert ph.distance(None, None)["listen_for"]
    with pytest.raises(ValueError, match="silent"):
        ph.process(blank, ph.Treatment())
    for y in (blank[:300], np.column_stack([blank, blank]), blank + np.nan):
        with pytest.raises(ValueError):
            ph.analyse(y)
    with pytest.raises(ValueError, match="48 kHz"):
        ph.analyse(two_phrases(), 44100)
    x = two_phrases()
    z, report = ph.process(x, ph.Treatment())
    assert z is not x and np.array_equal(z, x) and report["bypassed"]
    with pytest.raises(ValueError):
        ph.process(20 * x, ph.Treatment())
    with pytest.raises(ValueError):
        ph.process(
            x,
            ph.Treatment(control=ph.Curve(db=[[0, 0], [3.05, -1]], reason="Out of range")),
        )


@pytest.mark.parametrize(
    "points",
    [[[0, 8]], [[0, 1], [0.009, 0]], [[0, np.nan]], [[-1, 1]], [[0, 0, 2]], [[2, 0], [1, 0]]],
)
def test_controls(points):
    with pytest.raises(ValueError):
        ph.Curve(db=points, reason="Invalid test points")


def test_deesser_only_acts_on_exposed_high_sound():
    x = two_phrases()
    x[ph.RATE : 2 * ph.RATE] = 0.06 * np.sin(2 * np.pi * 6400 * np.arange(ph.RATE) / ph.RATE)
    y, data = ph.process(x, ph.Treatment(deess_db=3))
    assert 2 < data["max_deess_db"] <= 3
    assert np.linalg.norm(y[60000:85000]) < 0.9 * np.linalg.norm(x[60000:85000])
    assert np.allclose(y[12000:26000], x[12000:26000], atol=1e-4)
