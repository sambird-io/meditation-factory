"""Local speech measurements and reversible clip processing for prepared performances.

48 kHz mono only. No time, pitch, stereo, ambience or release decisions here.
The level detector used for comparisons is deliberately separate from the gain law.
"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy import ndimage, signal

from . import consistency

RATE = 48000
HOP = RATE // 25
# ITU-R BS.1770-5 Annex 1, 48 kHz. A relative speech proxy is not programme LUFS.
WEIGHT = np.array(
    [
        [
            1.53512485958697,
            -2.69169618940638,
            1.19839281085285,
            1.0,
            -1.69065929318241,
            0.73248077421585,
        ],
        [1.0, -2.0, 1.0, 1.0, -1.99004745483398, 0.99007225036621],
    ]
)


def _check(x, rate):
    if rate != RATE or x.ndim != 1 or len(x) < HOP or not np.isfinite(x).all():
        raise ValueError("Use finite 48 kHz mono audio of at least 40 ms")


def _db(p):
    return 10 * np.log10(np.maximum(p, 1e-14))


def _frames(x, n):
    return x[: len(x) // n * n].reshape(-1, n)


def _round(v):
    return round(float(v), 3)


def local_windows(rows):
    """Time-locked comparison windows (40 ms frames) on either side of >=560 ms quiet."""
    if not len(rows) or rows[:, 0].max() < -70:
        return []
    level = rows[:, 0]
    reference = np.percentile(level[level > level.max() - 40], 95)
    edges = np.diff(np.r_[0, level < reference - 30, 0])
    gaps = [
        (int(a), int(b))
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True)
        if b - a >= 14
    ]
    windows = []
    for i, (a, b) in enumerate(gaps):
        left = max(gaps[i - 1][1] if i else 0, a - 63)
        right = min(gaps[i + 1][0] if i + 1 < len(gaps) else len(level), b + 63)
        if min(len(consistency._strong(rows[u:v])[0]) for u, v in ((left, a), (b, right))) >= 8:
            windows.append((left, a, b, right))
    return windows


def compare(rows, window):
    """Re-use a reference window even if a treatment changes which gaps are detected."""
    left, a, b, right = window
    if not 0 <= left < a <= b < right <= len(rows):
        raise ValueError("Invalid phrase comparison")
    result = []
    for start, end in ((left, a), (b, right)):
        strong, _ = consistency._strong(rows[start:end])
        if len(strong) < 8:
            return None
        result.append(
            [
                round(float(np.percentile(strong[:, 0], 70)), 2),
                _round(np.median(strong[:, 2])),
                _round(np.median(strong[:, 3])),
            ]
        )
    before, after = result
    return {
        "before": before[0],
        "after": after[0],
        "delta": round(after[0] - before[0], 2),
        "presence_delta": _round(after[1] - before[1]),
        "air_delta": _round(after[2] - before[2]),
    }


def profile(x, rate=RATE, *, rows=None):
    """Describe a cue, including its active body, spectrum and entry from quiet."""
    _check(x, rate)
    if rows is None:
        rows = consistency._frames(x, rate)
    strong, ref = consistency._strong(rows)
    if ref is None or len(strong) < 8:
        return None
    k = signal.sosfilt(WEIGHT, x)
    kl = _db(np.mean(_frames(k, HOP) ** 2, axis=1))
    eligible = (rows[:, 0] > ref - 18) & (rows[:, 1] > ref - 18) & (rows[:, 3] < -6)
    first = np.flatnonzero(eligible)[0]
    first_quarter = kl[first : first + 7]
    lo, level, hi = np.percentile(strong[:, 0], [10, 70, 90])
    mid = signal.sosfilt(signal.butter(2, [110, 460], fs=RATE, btype="bandpass", output="sos"), x)
    weight = np.mean(_frames(mid, HOP) ** 2, axis=1)
    return {
        "strong_dbfs": _round(level),
        "active_dbfs": consistency.active_level(x, rate),
        "weighted_db": _round(np.percentile(kl[eligible], 65)),
        "entry_db": _round(np.percentile(first_quarter, 75)),
        "presence_db": _round(np.median(strong[:, 2])),
        "air_db": _round(np.median(strong[:, 3])),
        "body_db": _round(_db(np.sum(weight[eligible]) / np.sum(10 ** (strong[:, 0] / 10)))),
        "range_db": _round(hi - lo),
        "peak_dbfs": _round(_db(np.max(abs(x)) ** 2)),
    }


def distance(a, b):
    """Flag potential changes of proximity. Phonetics and pitch also affect these proxies."""
    if not a or not b:
        return {"listen_for": ["insufficient voice"]}
    delta = {
        k: _round(b[k] - a[k])
        for k in ("weighted_db", "presence_db", "body_db", "air_db", "strong_dbfs")
    }
    reasons = [
        k
        for k, value in (
            ("weighted_db", 3),
            ("presence_db", 5),
            ("body_db", 3),
            ("air_db", 7),
            ("strong_dbfs", 3),
        )
        if abs(delta[k]) >= value
    ]
    return {**delta, "listen_for": reasons}


def analyse(x, rate=RATE):
    _check(x, rate)
    rows = consistency._frames(x, rate)
    windows = local_windows(rows)
    return {
        "profile": profile(x, rate, rows=rows),
        "returns": [
            dict(
                start_s=a / 25,
                end_s=b / 25,
                frames=[left, a, b, right],
                **compare(rows, (left, a, b, right)),
            )
            for left, a, b, right in windows
        ],
    }


class Curve(BaseModel):
    """Gain and broad presence offsets keyed in seconds from the start of the prepared clip."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    db: list[list[float]] = Field(default_factory=list)
    presence: list[list[float]] = Field(default_factory=list)
    reason: str = Field(min_length=3)

    @model_validator(mode="after")
    def valid(self):
        for controls, bound in ((self.db, 7.0), (self.presence, 2.0)):
            last = -1.0
            for point in controls:
                if (
                    len(point) != 2
                    or point[0] < 0
                    or point[0] - last < 0.00999
                    or abs(point[1]) > bound
                ):
                    raise ValueError(
                        "Use ordered control points with bounded gain, at least 10 ms apart"
                    )
                last = point[0]
        if not (self.db or self.presence) or not self.reason.strip():
            raise ValueError("Document the reason for the treatment")
        return self


class Treatment(BaseModel):
    """Per-clip automation is independent of the downstream high pass and master."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    warmth_db: float = Field(default=0, ge=-1.5, le=1.5)
    air_db: float = Field(default=0, ge=-2, le=2)
    presence_db: float = Field(default=0, ge=-2, le=2)
    stabilise: float = Field(default=0, ge=0, le=1)
    deess_db: float = Field(default=0, ge=0, le=4)
    ease_in_db: float = Field(default=0, ge=0, le=3)
    control: Curve | None = None


def _curve(n, points):
    if not points:
        return 0.0
    if points[-1][0] > n / RATE:
        raise ValueError("Automation past end of clip")
    points = np.asarray(points)
    return np.interp(np.arange(n), points[:, 0] * RATE, points[:, 1])


def _env(x, hop):
    return _db(np.mean(_frames(x, hop) ** 2, axis=1))


def _interpolate(v, n, hop):
    return np.interp(np.arange(n), np.arange(len(v)) * hop + hop / 2, v)


def _shape(y, hz, db):
    if np.isscalar(db) and db == 0:
        return y
    sos = signal.butter(
        2, hz, fs=RATE, btype="highpass" if np.isscalar(hz) else "bandpass", output="sos"
    )
    return y + signal.sosfiltfilt(sos, y) * (10 ** (db / 20) - 1)


def process(x, cfg: Treatment, rate=RATE):
    """Return a new clip and an auditable record. Do not move a syllable or fill a gap."""
    _check(x, rate)
    if np.max(abs(x)) >= 0.9999 or np.max(abs(x)) < 1e-6:
        raise ValueError("Check clipped or silent source")
    if cfg == Treatment():
        return x.copy(), {"bypassed": True}
    gain_db = 0.0
    colour = cfg.presence_db
    n = len(x)
    if cfg.control:
        gain_db = _curve(n, cfg.control.db)
        colour = colour + _curve(n, cfg.control.presence)
    y = x.astype("float64") * 10 ** (gain_db / 20)
    y = _shape(y, (145, 360), cfg.warmth_db)
    y = _shape(y, (1350, 3850), colour)
    y = _shape(y, 5200, cfg.air_db)
    hop = rate // 100
    levels = _env(signal.sosfilt(WEIGHT, y), hop)
    ref = np.percentile(levels[levels > levels.max() - 32], 90)
    body = signal.sosfilt(signal.butter(2, [95, 1350], fs=rate, btype="bandpass", output="sos"), y)
    low = _env(body, hop)
    gate = np.clip((low - ref + 24) / 12, 0, 1)
    # A slow, symmetric ride on supported vowels. No upward gate on quiet tails.
    den = ndimage.gaussian_filter1d(gate, 14)
    centre = ndimage.gaussian_filter1d(gate * levels, 14) / np.maximum(den, 0.00001)
    ride = (
        cfg.stabilise * np.clip((ref - 5.6 - centre) * 0.42, -2.2, 1.9) * np.clip(den * 2.8, 0, 1)
    )
    if cfg.ease_in_db:
        first = np.flatnonzero(low > ref - 19)
        if len(first):
            t = (np.arange(len(ride)) - first[0]) * 0.01
            ride -= cfg.ease_in_db * np.clip(1 - t / 1.35, 0, 1) ** 1.2
    ride = ndimage.gaussian_filter1d(ride, 4)
    if cfg.deess_db:
        high = signal.sosfiltfilt(
            signal.butter(3, 4400, fs=rate, btype="highpass", output="sos"), y
        )
        top = _env(high, hop)
        # A consonant must stand above both the vowel and the quiet air.
        cut = (
            cfg.deess_db * np.clip((top - low + 2) / 9, 0, 1) * np.clip((top - ref + 24) / 12, 0, 1)
        )
        reduction = ndimage.gaussian_filter1d(ndimage.maximum_filter1d(cut, 3), 1.2)
        y += high * (10 ** (-_interpolate(reduction, n, hop) / 20) - 1)
    else:
        reduction = np.zeros_like(ride)
    y *= 10 ** (_interpolate(ride, n, hop) / 20)
    # No ringing in digital holds.
    silent = x == 0
    y[silent & (np.r_[True, silent[:-1]] | np.r_[silent[1:], True])] = 0
    if np.max(abs(y)) >= 0.9999 or not np.isfinite(y).all() or np.max(abs(np.diff(y))) > 0.7:
        raise ValueError("Overload or abrupt jump in processed take")
    return y.astype("float32"), {
        "bypassed": False,
        "ride_min_db": _round(ride.min()),
        "ride_max_db": _round(ride.max()),
        "max_deess_db": _round(reduction.max()),
        "deess_over_one_s": _round(np.sum(reduction > 1) / 100),
        "input_peak_dbfs": _round(_db(np.max(abs(x)) ** 2)),
        "output_peak_dbfs": _round(_db(np.max(abs(y)) ** 2)),
    }
