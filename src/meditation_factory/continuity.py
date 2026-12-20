"""Listening cues for a single narrator. These are estimates, never speaker identification."""

import math

import numpy as np


def estimate_pitch(frames: np.ndarray, rate: int) -> float | None:
    # Estimate periodicity only on strong frames. Bound FFT work for long takes.
    frames = frames - frames.mean(axis=1, keepdims=True)
    power = np.abs(np.fft.rfft(frames, n=2 * frames.shape[1])) ** 2
    ac = np.fft.irfft(power)
    lo, hi = math.ceil(rate / 350), math.floor(rate / 65)
    # Correct for the shrinking overlap at low pitches. Prefer the first strong
    # local maximum over a later repetition of essentially the same period.
    energy = np.cumsum(frames**2, axis=1, dtype=float)
    lags = np.arange(lo - 1, hi + 2)
    norm = energy[:, -1 - lags] + (energy[:, -1:] - energy[:, lags - 1])
    scores = 2 * ac[:, lags] / np.maximum(norm, 1e-16)
    centre = scores[:, 1:-1]
    peaks = (centre > scores[:, :-2]) & (centre >= scores[:, 2:])
    valid = peaks & (centre >= np.maximum(0.70, 0.99 * centre.max(axis=1, keepdims=True)))
    periodic = valid.any(axis=1)
    lag = lo + valid.argmax(axis=1)
    if periodic.sum() < max(6, 0.2 * len(frames)):
        return None
    return round(float(np.median(rate / lag[periodic])), 1)


def describe(x: np.ndarray, rate: int) -> dict:
    """Measure post-gain mono speech in 40 ms frames, including edge padding."""
    width = rate // 25
    frames = x[: len(x) // width * width].reshape(-1, width)
    power = np.mean(frames**2, axis=1)
    if not np.any(power > 0):
        raise ValueError("Silent narration after edge fades")
    # Use a relative gate so delivery gain cannot change the estimated pause.
    active = np.flatnonzero(power >= np.percentile(power[power > 0], 95) * 10**-3.2)
    strong = frames[power >= power.max() * 0.01]
    sample = strong[:: max(1, math.ceil(len(strong) / 256))]
    energy = np.abs(np.fft.rfft(sample * np.hanning(width))) ** 2
    # 25 Hz bins. Compare upper speech energy to total energy below 4 kHz.
    share = energy[:, 56:160].sum() / max(1e-16, energy[:, :160].sum())
    return {
        "pitch_hz": estimate_pitch(sample, rate),
        "presence_db": round(10 * math.log10(max(1e-12, share)), 2),
        "lead_s": float(active[0] / 25),
        "tail_s": float(len(x) / rate - (active[-1] + 1) / 25),
    }


def compare(takes: list[dict], spans: list[tuple[int, int]], rate: int) -> list[dict]:
    """Mark the incoming phrase. Do not retune, trim, or fail an expressive reading."""
    joins = []
    for i in range(1, len(takes)):
        a, b = takes[i - 1], takes[i]
        start = spans[i][0] / rate + b["lead_s"]
        gap = start - spans[i - 1][1] / rate + a["tail_s"]
        pitch = None
        cues = []
        if a["pitch_hz"] and b["pitch_hz"]:
            pitch = 12 * math.log2(b["pitch_hz"] / a["pitch_hz"])
            if abs(pitch) >= 2.5:
                cues.append("pitch")
        presence = b["presence_db"] - a["presence_db"]
        if abs(presence) >= 5:
            cues.append("tone")
        if abs(b["level_db"] - a["level_db"]) >= 3:
            cues.append("level")
        joins.append(
            {
                "segment": i + 1,
                "at_s": round(start, 3),
                "gap_s": round(gap, 3),
                "pitch_change_st": None if pitch is None else round(pitch, 2),
                "presence_change_db": round(presence, 2),
                "listen_for": cues,
            }
        )
    # Mark all members of a cluster of three or more long, almost equal pauses.
    ordered = sorted((j for j in joins if j["gap_s"] >= 4), key=lambda j: j["gap_s"])
    for i in range(2, len(ordered)):
        if ordered[i]["gap_s"] - ordered[i - 2]["gap_s"] <= 0.4:
            for j in ordered[i - 2 : i + 1]:
                if "repeated gap" not in j["listen_for"]:
                    j["listen_for"].append("repeated gap")
    return joins
