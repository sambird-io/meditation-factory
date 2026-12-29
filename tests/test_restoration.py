import numpy as np
import pytest

from meditation_factory.restoration import Spot, soften


def spot(**kw):
    return Spot(**{"at_s": 0.5, "width_ms": 8, "depth_db": 12, "reason": "Released stop", **kw})


def test_exact_bounds_and_repeatable_fades():
    x = np.full(48000, 0.1, dtype="float32")
    y, (report,) = soften(x, [spot()])
    assert len(y) == len(x) and (x == 0.1).all()
    assert y[24000] == pytest.approx(0.1 * 10 ** (-12 / 20))
    a, b = report["from_frame"], report["until_frame"]
    assert np.array_equal(x[: a + 1], y[: a + 1]) and np.array_equal(x[b - 1 :], y[b - 1 :])
    assert np.all(np.diff(y[a:24000]) <= 0)
    assert np.all(np.diff(y[24000:b]) >= 0)
    assert np.array_equal(soften(x, [spot()])[0], y)
    assert np.array_equal(soften(x, [])[0], x)


def test_frequency_selective_and_silent_hold():
    for hz, lo, hi in [(210, 0.99, 1.01), (7500, 0.24, 0.30)]:
        x = np.sin(2 * np.pi * hz * np.arange(48000) / 48000) * 0.15
        x[24000:24080] = 0
        y, _ = soften(x, [spot(part="upper", width_ms=36)])
        assert not y[24000:24080].any()
        s = slice(23300, 23920)
        assert lo < np.linalg.norm(y[s]) / np.linalg.norm(x[s]) < hi


def test_guards_on_timing_and_audio():
    x = np.full(48000, 0.125)
    for data in [x * np.nan, x * 8, x.astype("int16"), x[:4000], x[:, None]]:
        with pytest.raises(ValueError):
            soften(data, [spot()])
    with pytest.raises(ValueError):
        soften(x, [spot()], 44100)
    for t in (0.003, 0.517, 0.999, 0.09):
        with pytest.raises(ValueError):
            soften(x, [spot(), spot(at_s=t)])
    for fields in (
        {"depth_db": -3},
        {"depth_db": 25},
        {"reason": "  "},
        {"taper_ms": 1},
        {"width_ms": 120},
        {"at_s": float("nan")},
        {"part": "low"},
        {"unused": 1},
    ):
        with pytest.raises(ValueError):
            soften(x, [spot(**fields)])
