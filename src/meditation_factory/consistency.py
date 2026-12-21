"""Relative level and tone checks for voice-led recordings. No speaker identification."""

from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from . import continuity

METHOD = "speech-range-v1"


def _db(power):
    return 10 * np.log10(np.maximum(power, 1e-14))


def _frames(x, rate):
    """40 ms levels, low-mid power and two band ratios. Bound the FFT working set."""
    n = rate // 25
    rows = x[: len(x) // n * n].reshape(-1, n)
    result = np.empty((len(rows), 4))
    window = np.hanning(n)
    for i in range(0, len(rows), 250):
        block = rows[i : i + 250]
        spectrum = np.abs(np.fft.rfft(block * window, axis=1)) ** 2
        spectrum *= 2 / (n * np.sum(window**2))
        body = _db(spectrum[:, 5:56].sum(axis=1))
        result[i : i + len(block)] = np.column_stack(
            (
                _db(np.mean(block**2, axis=1)),
                body,
                _db(spectrum[:, 56:160].sum(axis=1)) - body,
                _db(spectrum[:, 160:320].sum(axis=1)) - body,
            )
        )
    return result


def _strong(rows):
    if not len(rows) or rows[:, 0].max() < -90:
        return rows[:0], None
    level = rows[:, 0]
    ref = np.percentile(level[level > level.max() - 40], 96)
    # Exclude rests, most breaths, narrow high sounds and sibilants from the comparison.
    mask = (level > ref - 18) & (rows[:, 1] > ref - 18) & (rows[:, 3] < -6)
    return rows[mask], ref


def _profile(rows):
    strong, _ = _strong(rows)
    if len(strong) < 12:
        return None
    return {
        "strong_dbfs": round(float(np.percentile(strong[:, 0], 70)), 2),
        "tone_db": round(float(np.median(strong[:, 2])), 2),
        "voice_range_db": _range(strong[:, 0]),
    }


def _range(levels):
    lo, hi = np.percentile(levels, [10, 90])
    return round(float(hi - lo), 2)


def summary(rows):
    """Same measurements for a local reference and a decoded delivery file."""
    strong, ref = _strong(rows)
    result = {
        "method": METHOD,
        "eligible_s": round(len(strong) / 25, 2),
        "voice_range_db": None,
        "phrase_range_db": None,
    }
    if len(strong) < 50:
        return result
    result["voice_range_db"] = _range(strong[:, 0])
    powers = 10 ** (rows[:, 0] / 10)
    windows = np.lib.stride_tricks.sliding_window_view(powers, 10)[::2]
    levels = _db(windows.mean(axis=1))
    active = levels[levels > ref - 16]
    if len(active) >= 25:
        result["phrase_range_db"] = _range(active)
    return result


def _read(path):
    with sf.SoundFile(path) as f:
        if f.channels > 2 or f.samplerate < 16000 or not len(f):
            raise ValueError("Supply nonempty mono or stereo audio at 16 kHz or above")
        rows = []
        for block in f.blocks(blocksize=250 * (f.samplerate // 25), always_2d=True):
            if not np.isfinite(block).all():
                raise ValueError("Nonfinite audio in comparison")
            rows.append(_frames(block.mean(axis=1), f.samplerate))
        return np.concatenate(rows), f.samplerate


def benchmark(path: Path):
    rows, _ = _read(path)
    return summary(rows)


def active_level(x, rate):
    """Use the renderer's 40 ms activity gate on the actual voice samples."""
    n = rate // 25
    power = np.mean(x[: len(x) // n * n].reshape(-1, n) ** 2, axis=1)
    active = power[power > 10**-5.5]
    if not len(active):
        raise ValueError("Silent narration after processing")
    return round(float(_db(np.mean(active))), 3)


def _smooth_voice(x, rate, amount, tone):
    """Gently rein in strong syllables. Blend back to dry on air and quiet edges."""
    n = rate // 50
    hop = n // 4

    def envelope(y):
        windows = np.lib.stride_tricks.sliding_window_view(y, n)[::hop]
        return _db(np.mean(windows**2, axis=1, dtype=float))

    levels = envelope(x)
    reference = np.percentile(levels[levels > levels.max() - 40], 95)
    body = signal.sosfilt(signal.butter(2, 1300, fs=rate, output="sos"), x)
    voice = np.clip((envelope(body) - levels + 11) / 9, 0, 1)
    blend = ndimage.gaussian_filter1d(voice * np.clip((levels - reference + 33) / 13, 0, 1), 2)
    gain = np.clip((reference - 8 - levels) * 0.51, -4.7, 3.4) * amount
    centres = np.arange(len(levels)) * hop + n // 2
    index = np.arange(len(x))
    curve = np.interp(index, centres, ndimage.gaussian_filter1d(gain, 2.5))
    y = x
    if tone:
        band = signal.butter(2, [1250, 4500], btype="bandpass", fs=rate, output="sos")
        y = x + signal.sosfiltfilt(band, x) * (10 ** (tone / 20) - 1)
    y = y * 10 ** (curve / 20)
    match = np.clip(_db(np.mean(x**2)) - _db(np.mean(y**2)), -2, 3)
    y = (x + (y * 10 ** (match / 20) - x) * np.interp(index, centres, blend)).astype(x.dtype)
    silent = x == 0
    y[silent & (np.r_[True, silent[:-1]] | np.r_[silent[1:], True])] = 0
    if not np.isfinite(y).all() or not np.any(y):
        raise ValueError("Invalid balanced voice")
    return y


def balance(path, spans, takes, cfg, cues, issues):
    """Work on the private float stem. Keep original recordings and timeline intact."""
    if not (cfg.voice_compression or cfg.tone_match):
        return
    with sf.SoundFile(path, "r+") as f:

        def read(span):
            f.seek(span[0])
            return f.read(span[1] - span[0], dtype="float32")

        profiles = [_profile(_frames(read(span), cfg.rate)) for span in spans]
        tones = [row["tone_db"] for row in profiles if row]
        centre = np.median(tones) if len(tones) >= 3 else None
        for i, (span, take, profile) in enumerate(zip(spans, takes, profiles, strict=True), 1):
            at = span[0] / cfg.rate
            if not profile or (cfg.tone_match and centre is None):
                cues.append(
                    {
                        "at_s": at,
                        "reason": f"Insufficient voice for matching passage {i}. Compare manually.",
                    }
                )
            if not profile:
                continue
            tone = (
                0.0
                if centre is None
                else float(np.clip((centre - profile["tone_db"]) * cfg.tone_match, -2, 2))
            )
            # Leave already even passages alone. This stays independent of the
            # configured acceptance band, which must never drive automatic retries.
            amount = cfg.voice_compression * float(
                np.clip((profile["voice_range_db"] - 8.5) / 5, 0, 1)
            )
            if not (amount or tone):
                continue
            x = read(span)
            y = _smooth_voice(x, cfg.rate, amount, tone)
            change = float(_db(np.mean(y**2)) - _db(np.mean(x**2)))
            if abs(change) > 1 or np.max(abs(y)) >= 1 or np.max(abs(np.diff(y))) > 0.7:
                issues.append(f"Excessive change after balancing passage {i}")
            take.update(continuity.describe(y, cfg.rate), level_db=active_level(y, cfg.rate))
            take["source"]["balance"] = {
                "before": profile,
                "tone_adjustment_db": round(tone, 2),
                "level_change_db": round(change, 3),
                "voice_compression": round(amount, 3),
            }
            f.seek(span[0])
            f.write(y)
    if not any("balance" in take["source"] for take in takes):
        return
    cues.append(
        {
            "at_s": 0,
            "reason": "Compare the balanced voice with the original for flattened emphasis, breaths and changing distance.",
        }
    )


def inspect(out, spans, takes, cfg, cues, issues):
    """Measure after all processing. Preserve the original gain reference for bed placement."""
    report = {}
    for name in ("voice.wav", "master.wav", "mobile.mp3"):
        rows, rate = _read(out / name)
        readings = summary(rows)
        report[name] = readings
        limits = cfg.voice_range_db
        value = readings["voice_range_db"]
        if limits and (value is None or not limits[0] <= value <= limits[1]):
            issues.append(f"Voice range outside limits or insufficient evidence in {name}")
        if name == "voice.wav":
            if value is None or not 7 <= value <= 12:
                cues.append(
                    {
                        "at_s": 0,
                        "reason": "Check speech dynamics for uneven emphasis or excessive compression. Short samples may have too little evidence.",
                    }
                )
            continue

        n = rate // 25
        profiles = [_profile(rows[round(a / n) : round(z / n)]) for a, z in spans]
        readings["passages"] = profiles
        levels = [p["strong_dbfs"] for p in profiles if p]
        if levels and max(levels) - min(levels) > cfg.max_spread_db:
            issues.append(f"Inconsistent finished passage levels in {name}")
        if name == "mobile.mp3":
            _compare(profiles, spans, takes, rate, cues)
            # A comfortable overall result can conceal an uneven ending.
            for i in range(len(spans) - 2):
                section = rows[round(spans[i][0] / n) : round(spans[i + 2][1] / n)]
                local = summary(section)["voice_range_db"]
                if local is not None and not 7 <= local <= 12:
                    cues.append(
                        {
                            "at_s": spans[i][0] / rate + takes[i]["lead_s"],
                            "segment": i + 1,
                            "reason": f"Check emphasis and comfort through passages {i + 1}–{i + 3} ({local:g} dB voice range).",
                        }
                    )
    return report


def _compare(profiles, spans, takes, rate, cues):
    tones = [row["tone_db"] for row in profiles if row]
    centre = np.median(tones) if len(tones) >= 3 else None
    for i, row in enumerate(profiles):
        previous = profiles[i - 1] if i else None
        flags = []
        if not row:
            flags.append("insufficient speech for comparison")
        else:
            if centre is not None and abs(row["tone_db"] - centre) >= 4.5:
                flags.append("tone relative to the whole recording")
            if previous and abs(row["tone_db"] - previous["tone_db"]) >= 6:
                flags.append("tone at the return")
            if previous and abs(row["strong_dbfs"] - previous["strong_dbfs"]) >= 3:
                flags.append("level at the return")
        if flags:
            cues.append(
                {
                    "at_s": spans[i][0] / rate + takes[i]["lead_s"],
                    "segment": i + 1,
                    "reason": "Check the finished MP3 for " + " and ".join(flags),
                }
            )
