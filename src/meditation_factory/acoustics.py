"""Inspect quiet parts of the signal separately from active speech."""

from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal


def _level(power):
    return 10 * np.log10(np.maximum(power, 1e-14))


def _runs(mask):
    edges = np.diff(np.r_[0, mask, 0])
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True)


def soften_sibilance(x, rate, maximum_db):
    """Reduce only high-band bursts that dominate an otherwise voiced recording."""
    if not maximum_db:
        return x, []
    sos = signal.butter(3, 4500, "highpass", fs=rate, output="sos")
    high = signal.sosfiltfilt(sos, x)
    n = rate // 100

    def levels(y):
        return _level(np.mean(y[: len(y) // n * n].reshape(-1, n) ** 2, axis=1))

    upper = levels(high)
    lower = levels(x - high)
    reference = np.percentile(lower, 95)
    # Two or more frames protect short plosives. Leave quiet breaths alone.
    active = (upper > lower + 2) & (upper > max(reference - 14, -47))
    reduction = np.zeros_like(upper)
    events = []
    for a, b in _runs(active):
        if not 2 <= b - a <= 30:
            continue
        depth = min(maximum_db, (upper[a:b].max() - reference + 14) * 0.5)
        if depth < 0.5:
            continue
        reduction[a:b] = depth
        events.append({"at_s": round(float(a * n / rate), 3), "depth_db": round(float(depth), 2)})
    if not events:
        return x, []
    smooth = ndimage.gaussian_filter1d(reduction, 1)
    gain = np.interp(np.arange(len(x)), np.arange(len(smooth)) * n + n / 2, 10 ** (-smooth / 20))
    return (x + (gain - 1) * high).astype("float32"), events


def inspect_take(x, rate, soften=False):
    """Measure before EQ and levelling. Only duck isolated impulses in quiet handles."""
    n = round(rate / 1000)
    frames = x[: len(x) // n * n].reshape(-1, n)
    db = _level(np.mean(frames**2, axis=1))
    ref = float(np.percentile(db, 95))
    # Inspect the original boundaries before the renderer fades to zero.
    edges = []
    for side, block in (("start", db[:5]), ("end", db[-5:])):
        if np.median(block) > max(-48, ref - 18):
            edges.append(side)
    width = rate // 25
    levels = _level(np.mean(x[: len(x) // width * width].reshape(-1, width) ** 2, axis=1))
    events = []
    # Reject consonant releases, sibilants and inhales with energy on either side.
    for a, b in _runs(db > ref - 40):
        if b - a > 8 or a < 24 or b + 24 > len(db):
            continue
        peak = float(db[a:b].max())
        flank = max(db[a - 24 : a - 2].max(), db[b + 2 : b + 24].max())
        if flank > ref - 40 or peak - flank < 13 or peak < ref - 36:
            continue
        events.append(
            {
                "at_s": round(float(a * n / rate), 4),
                "width_ms": round(float((b - a) * n * 1000 / rate), 2),
                "contrast_db": round(float(peak - flank), 1),
                "attenuation_db": 14 if soften else 0,
            }
        )
        if soften:
            # Keep the sample count and background intact outside the short taper.
            edge = np.sin(np.linspace(0, np.pi / 2, n * 3)) ** 2
            envelope = np.r_[edge, np.ones((b - a) * n), edge[::-1]]
            x[(a - 3) * n : (b + 3) * n] *= 10 ** (-14 * envelope / 20)
    # A pause in the supplied recording is different from inserted digital silence.
    quiet = [(a, b) for a, b in _runs(levels < levels.max() - 20) if b - a >= 8]
    floor = None
    if quiet:
        a, b = max(quiet, key=lambda pair: np.percentile(levels[slice(*pair)], 20))
        floor = {
            "at_s": round(float(a / 25), 2),
            "duration_s": round(float((b - a) / 25), 2),
            "floor_dbfs": round(float(np.percentile(levels[a:b], 20)), 1),
        }
    return {"quiet_window": floor, "impulses": events, "active_edges": edges}


def _window(f, start, end):
    """100 ms stereo RMS, measured per channel to avoid phase cancellation."""
    f.seek(start)
    n = f.samplerate // 10
    values = []
    while end - start >= n:
        count = min(100, (end - start) // n)
        x = f.read(count * n, always_2d=True, dtype="float32")
        if len(x) != count * n or not np.all(np.isfinite(x)):
            raise ValueError("Missing or invalid audio in a rest")
        power = np.mean(x.reshape(count, n, -1) ** 2, axis=1).max(axis=1)
        values.extend(_level(power).tolist())
        start += len(x)
    return [round(float(d), 1) for d in np.percentile(values, [20, 95])]


def inspect_rests(out: Path, spans, frames, rate, limit, cues, issues):
    """Trace persistent sound through inserted gaps, excluding encoder edge spill."""
    results = []
    with (
        sf.SoundFile(out / "bed.wav") as bed,
        sf.SoundFile(out / "master.wav") as master,
        sf.SoundFile(out / "mobile.mp3") as mobile,
    ):
        for i, (_, end) in enumerate(spans):
            following = spans[i + 1][0] if i + 1 < len(spans) else frames
            start, stop = end + rate // 5, following - rate // 5
            if stop - start < rate // 2:
                continue
            row = {
                "after_segment": i + 1,
                "at_s": round(start / rate, 3),
                "duration_s": round((stop - start) / rate, 3),
            }
            for name, file in [("bed", bed), ("master", master), ("mobile", mobile)]:
                floor, high = _window(file, start, stop)
                row[name] = {"floor_dbfs": floor, "p95_dbfs": high}
            results.append(row)
            loudest = max(row["mobile"]["floor_dbfs"], row["master"]["floor_dbfs"])
            if limit is not None and loudest > limit:
                issues.append(
                    f"Persistent sound above {limit:g} dBFS in rest after segment {i + 1}"
                )
            if loudest > -58 or row["mobile"]["floor_dbfs"] > max(
                -80, row["master"]["floor_dbfs"] + 6
            ):
                cues.append(
                    {
                        "at_s": row["at_s"],
                        "reason": "Compare the background, master and MP3 for sustained noise in the rest",
                    }
                )
    return results
