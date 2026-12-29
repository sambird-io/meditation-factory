"""Inspect quiet parts of the signal separately from active speech."""

from itertools import pairwise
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


def _candidates(db, ref):
    """Classify millisecond peaks against the original signal before any edits."""
    for a, b in _runs(db > ref - 40):
        if b - a > 8 or a < 24 or b + 24 > len(db):
            continue
        peak = float(db[a:b].max())
        flank = max(db[a - 24 : a - 2].max(), db[b + 2 : b + 24].max())
        if flank <= ref - 40 and peak - flank >= 13 and peak >= ref - 36:
            yield a, b, float(peak - flank), 14

    # Two nearby ticks defeat a single-peak test. Look for two narrow spikes
    # with a quiet valley, well away from voiced sound. Preserve the valley.
    for (a, b), (c, e) in pairwise(_runs(db > ref - 34)):
        if a < 32 or e + 32 > len(db) or b - a > 4 or e - c > 4 or not 7 <= c - b < 24:
            continue
        floor = max(db[a - 32 : a - 2].max(), db[b + 2 : c - 2].max(), db[e + 2 : e + 32].max())
        first, second = db[a:b].max(), db[c:e].max()
        if floor > ref - 36 or min(first, second) - floor < 10 or max(first, second) > ref - 20:
            continue
        yield a, b, float(first - floor), 8
        yield c, e, float(second - floor), 8

    # A tick in a deep rest may sit below the speech-relative trigger. Require
    # quiet on BOTH sides for longer, including the decay of any final stop.
    peaks = ndimage.maximum_filter1d(db, 65)
    for i in np.flatnonzero((db == peaks) & (db >= ref - 41) & (db < ref - 22)):
        if i < 32 or i + 32 >= len(db):
            continue
        left, right = db[i - 32 : i - 8], db[i + 9 : i + 33]
        peak = float(db[i])
        flank = float(max(left.max(), right.max()))
        if flank > min(ref - 44, peak - 6):
            continue
        background = float(max(np.median(left), np.median(right)))
        if background > min(ref - 48, peak - 13):
            continue
        core = np.flatnonzero(db[i - 8 : i + 9] >= peak - 6)
        if core[-1] - core[0] >= 8:
            continue
        a, b = i - 8 + core[0], i - 7 + core[-1]
        yield a, b, peak - flank, min(22, round(peak - background - 3))


def _impulses(db, ref):
    """Never stack overlapping 3 ms tapers, even for flat or repeated peaks."""
    pending = None
    for event in sorted(_candidates(db, ref)):
        if pending is not None:
            if event[0] < pending[1] + 6:
                if event[3] > pending[3]:
                    pending = event
                continue
            yield pending
        pending = event
    if pending is not None:
        yield pending


def _strays(x, n, rate):
    """Flag detached pre-roll, tail or pause sounds. Never auto-cut a possible breath."""
    # A short burst plus ringing can escape the narrower impulse test. Include
    # the file edges and merge nearby cycles of the same event before measuring.
    # Very low rumble can connect a tick to an otherwise inaudible tail. Filter
    # the detector input only. Keep a lower support threshold than the peak gate.
    y = signal.sosfilt(signal.butter(2, 65, fs=rate, btype="highpass", output="sos"), x)
    step = n / rate
    db = _level(np.mean(y[: len(y) // n * n].reshape(-1, n) ** 2, axis=1))
    ref = float(np.percentile(db, 95))
    threshold = max(-72, ref - 39)
    active = np.flatnonzero(db > threshold)
    if not len(active):
        return []
    events = []
    starts = np.r_[0, np.flatnonzero(np.diff(active) * step > 0.12) + 1]
    for a, b in zip(active[starts], active[np.r_[starts[1:] - 1, -1]] + 1, strict=True):
        if (b - a) * step > 0.028:
            continue
        peak = float(db[a:b].max())
        if peak > max(-60, ref - 32):
            events.append(
                {
                    "at_s": round(float(a * step), 4),
                    "duration_ms": round(float((b - a) * step * 1000), 2),
                    "peak_ms_dbfs": round(peak, 1),
                }
            )
    return events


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
    for a, b, contrast, depth in _impulses(db, ref):
        events.append(
            {
                "at_s": round(float(a * n / rate), 4),
                "width_ms": round(float((b - a) * n * 1000 / rate), 2),
                "contrast_db": round(contrast, 1),
                "attenuation_db": depth if soften else 0,
            }
        )
        if soften:
            # Keep the sample count and background intact outside the short taper.
            edge = np.sin(np.linspace(0, np.pi / 2, n * 3)) ** 2
            envelope = np.r_[edge, np.ones((b - a) * n), edge[::-1]]
            x[(a - 3) * n : (b + 3) * n] *= 10 ** (-depth * envelope / 20)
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
    return {
        "quiet_window": floor,
        "impulses": events,
        "active_edges": edges,
        "isolated_sounds": _strays(x, n, rate),
    }


def stereo(path: Path) -> dict[str, float]:
    """Check decoded stereo and a mono downmix in bounded memory, before rounding."""
    left = right = mono = 0.0
    for block in sf.blocks(path, blocksize=65536, always_2d=True, dtype="float32"):
        if block.shape[1] != 2 or not np.all(np.isfinite(block)):
            raise ValueError("Invalid stereo audio")
        a, b = block.T
        left += float(np.sum(a * a, dtype=np.float64))
        right += float(np.sum(b * b, dtype=np.float64))
        mono += float(np.sum((a + b) ** 2, dtype=np.float64)) / 4
    if not left + right:
        raise ValueError("Silent stereo delivery")
    return {
        "left_minus_right_db": round(float(_level(left) - _level(right)), 3),
        "mono_loss_db": round(float(_level((left + right) / 2) - _level(mono)), 3),
    }


def _window(f, start, end, *, reference=None, gain=None):
    """100 ms stereo RMS, measured per channel to avoid phase cancellation."""
    f.seek(start)
    if reference is not None:
        reference.seek(start)
    n = f.samplerate // 10
    values = []
    while end - start >= n:
        count = min(100, (end - start) // n)
        x = f.read(count * n, always_2d=True, dtype="float32")
        if len(x) != count * n or not np.all(np.isfinite(x)):
            raise ValueError("Missing or invalid audio in a rest")
        if reference is not None:
            expected = reference.read(count * n, always_2d=True, dtype="float32")
            if expected.shape != x.shape or not np.all(np.isfinite(expected)):
                raise ValueError("Missing or invalid stem reference")
            x -= expected * gain
        power = np.mean(x.reshape(count, n, -1) ** 2, axis=1).max(axis=1)
        values.extend(_level(power).tolist())
        start += len(x)
    return [round(float(d), 1) for d in np.percentile(values, [20, 95])]


def inspect_rests(out: Path, spans, frames, rate, limit, cues, issues, *, reference_gain=None):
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
            assessed = loudest
            if reference_gain is not None:
                # Only full-length calibrated stems qualify. Never estimate a best-fit
                # gain from the mix. Keep absolute floors and cues for listening.
                for name, file in (("master", master), ("mobile", mobile)):
                    floor, high = _window(file, start, stop, reference=bed, gain=reference_gain)
                    row[name].update(residual_floor_dbfs=floor, residual_p95_dbfs=high)
                    if limit is not None and high > limit + 6:
                        issues.append(f"Unexpected {name} residual in rest after segment {i + 1}")
                assessed = max(row[k]["residual_floor_dbfs"] for k in ("master", "mobile"))
            if limit is not None and assessed > limit:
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
