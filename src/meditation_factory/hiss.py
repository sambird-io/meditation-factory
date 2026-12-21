"""Measure quiet intervals beside speech, then verify the same intervals after encoding."""

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from .acoustics import _level, _runs


def _energy(x, n, step):
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::step]
    return _level(np.mean(frames**2, axis=1))


def _broadband(x, rate):
    """Estimate diffuse 1.5–12 kHz power in 10 ms frames, separately per channel."""
    n = rate // 100
    frames = x[: len(x) // n * n].reshape(-1, n)
    w = np.hanning(n)
    # A median over frequency is less sensitive to narrow tonal peaks. For
    # Gaussian noise the median bin power is ln(2) times its expected power.
    power = abs(np.fft.rfft(frames * w, axis=1)[:, 15:120]) ** 2
    return _level(np.median(power, axis=1) * 2 * power.shape[1] / (np.log(2) * (w @ w) * n))


def _sustained(levels):
    # Five out of six consecutive 10 ms frames must sustain this level.
    blocks = np.lib.stride_tricks.sliding_window_view(levels, 6)
    return round(float(np.partition(blocks, 1, axis=1)[:, 1].max()), 1)


def _windows(levels, noise, ref, ambiguous):
    """Freeze probes before treatment, including short gaps inside a sentence."""
    quiet = levels < min(-55, ref - 40)
    # A continuous, louder noise floor can otherwise disqualify itself from
    # measurement. Avoid classifying a single fricative as a stationary floor.
    for a, z in _runs((levels < ref - 20) & (noise > levels - 7)):
        if z - a < 10 or np.std(levels[a:z]) >= 1.5:
            continue
        # Brief broadband energy between two strong syllables can be the
        # friction in a word. Keep it intact and ask for contextual replay.
        if (
            z - a < 20
            and not quiet[a:z].all()
            and np.any(levels[max(0, a - 4) : a] >= ref - 20)
            and np.any(levels[z : z + 4] >= ref - 20)
        ):
            ambiguous.append(int(a))
        else:
            quiet[a:z] = True
    for a, z in _runs(quiet):
        # Guard releases and onsets. Retain the outermost frames of a take.
        left = a + 2 if a else 0
        right = z - 2 if z < len(levels) else z
        if right - left < 6:
            continue
        yield {
            "first": int(left),
            "stop": int(right),
            "position": "entrance" if not a else "exit" if z == len(levels) else "within",
            "before_dbfs": _sustained(noise[left:right]),
        }


def _reduce(x, rate, depth, report):
    """Smooth downward expansion in three complementary bands, without a hard gate."""
    n = rate // 100
    hop = n // 2
    env = _energy(x, n, hop)
    active = env[env > -95]
    if not len(active):
        report["status"] = "insufficient quiet audio"
        return x
    ref = float(np.percentile(active, 95))
    # Exclude digital silence, isolated dips, and all but very quiet material.
    eligible = (env > max(-98, ref - 79)) & (env < min(-58, ref - 44))
    eligible = ndimage.binary_opening(eligible, structure=np.ones(10, dtype=bool))
    if eligible.sum() < 20:
        report["status"] = "insufficient quiet audio"
        return x

    bands = []
    previous = np.zeros_like(x)
    for cutoff in (320, 2300):
        sos = signal.butter(3, cutoff, fs=rate, output="sos")
        low = signal.sosfiltfilt(sos, x).astype(x.dtype)
        bands.append(low - previous)
        previous = low
    bands.append(x - previous)
    power = np.stack([_energy(y, n, hop) for y in bands])
    # Bound the influence of a quiet breath or an unusually clean take.
    floor = np.clip(np.median(power[:, eligible], axis=1), ref - np.array([60, 61, 54]), ref - 53)
    above = power - floor[:, None]
    u = np.clip((above - 3) / 14, 0, 1)
    openness = u * u * (3 - 2 * u)

    # Look ahead and hold for 10 ms. Protect the full spectrum of strong
    # syllables, including quiet bands beside a bright or breathy consonant.
    def smooth(values, width):
        return ndimage.gaussian_filter1d(
            ndimage.maximum_filter1d(values, 5, axis=-1), width, axis=-1
        )

    protect = smooth(np.clip((env - ref + 47) / 16, 0, 1), 1)
    gains = -depth * (1 - smooth(openness, 1.5)) * (1 - protect**2)
    y = x.copy()
    centres = np.arange(len(env)) * hop + n // 2
    samples = np.arange(len(x))
    for band, gain in zip(bands, gains, strict=True):
        curve = np.interp(samples, centres, gain)
        y += band * (10 ** (curve / 20) - 1)
    # Preserve digital holds and fade endpoints without forcing individual
    # zero crossings in the filtered waveform back to their original positions.
    zero = x == 0
    y[zero & (np.r_[True, zero[:-1]] | np.r_[zero[1:], True])] = 0
    report.update(status="applied", band_reference_dbfs=[round(float(v), 1) for v in floor])
    return y


def prepare(x, rate, depth):
    """Use the same pre-treatment probe positions for bypass and processed renders."""
    n = rate // 100
    levels = _energy(x, n, n)
    active = levels[levels > -95]
    if not len(active):
        return x, {"windows": [], "status": "silent", "requested_db": depth, "ambiguous": []}
    ref = float(np.percentile(active, 95))
    noise = _broadband(x, rate)
    ambiguous = []
    windows = list(_windows(levels, noise, ref, ambiguous))
    report = {
        "windows": windows,
        "status": "disabled",
        "requested_db": depth,
        "ambiguous": ambiguous,
    }
    y = x
    if depth:
        if not windows:
            report["status"] = "no measurable quiet interval"
        elif max(w["before_dbfs"] for w in windows) < -98:
            report["status"] = "below measurement threshold"
        else:
            y = _reduce(x, rate, depth, report)
    after = _broadband(y, rate) if y is not x else noise
    for w in windows:
        w["after_dbfs"] = _sustained(after[w["first"] : w["stop"]])
    return y, report


def _measure(file, start, stop):
    file.seek(start)
    x = file.read(stop - start, always_2d=True, dtype="float32")
    if len(x) != stop - start or not np.isfinite(x).all():
        raise ValueError("Missing or invalid audio in a hiss probe")
    return max(_sustained(_broadband(channel, file.samplerate)) for channel in x.T)


def verify(out, spans, takes, rate, limit, cues, issues):
    """Trace the same short windows through the bed, master and decoded MP3."""
    rows = []
    n = rate // 100
    with (
        sf.SoundFile(out / "bed.wav") as bed,
        sf.SoundFile(out / "master.wav") as master,
        sf.SoundFile(out / "mobile.mp3") as mobile,
    ):
        for i, ((offset, end), take) in enumerate(zip(spans, takes, strict=True), 1):
            report = take["source"]["hiss"]
            windows = report["windows"]
            for frame in report["ambiguous"]:
                cues.append(
                    {
                        "at_s": (offset + frame * n) / rate,
                        "reason": "Check this short airy sound in the word. Listen for a consonant or a burst of hiss.",
                    }
                )
            if not windows and limit is not None:
                issues.append(f"No quiet interval to verify hiss in segment {i}")
            for w in windows:
                start = offset + w["first"] * n
                stop = offset + w["stop"] * n
                row = {
                    "segment": i,
                    "position": w["position"],
                    "at_s": round(start / rate, 3),
                    "duration_s": round((stop - start) / rate, 3),
                    "before_dbfs": w["before_dbfs"],
                    "after_dbfs": w["after_dbfs"],
                    "bed_dbfs": _measure(bed, start, stop),
                    "master_dbfs": _measure(master, start, stop),
                    "mobile_dbfs": _measure(mobile, start, stop),
                }
                rows.append(row)
                peak = max(row["master_dbfs"], row["mobile_dbfs"])
                if limit is not None and peak > limit:
                    issues.append(
                        f"Broadband noise above {limit:g} dBFS at {row['at_s']} s in segment {i}"
                    )
                if peak > -85 or row["mobile_dbfs"] > max(-90, row["master_dbfs"] + 6):
                    cues.append(
                        {
                            "at_s": row["at_s"],
                            "reason": "Check for a wash of hiss, breath or ambience beside the words",
                        }
                    )
            if report["status"] == "applied":
                cues.append(
                    {
                        "at_s": offset / rate + take["lead_s"],
                        "reason": f"Compare passage {i} with the untreated voice. Check for hiss, clipped breaths, dulled consonants and an abrupt fade.",
                    }
                )
            elif report["requested_db"] and report["status"] != "below measurement threshold":
                cues.append(
                    {
                        "at_s": offset / rate,
                        "reason": f"Hiss reduction bypassed in passage {i} ({report['status']}). Check by ear.",
                    }
                )
            if limit is not None:
                for side, at in [("entrance", offset), ("exit", end)]:
                    if not any(w["position"] == side for w in windows):
                        cues.append(
                            {
                                "at_s": at / rate,
                                "reason": f"Too little quiet audio at the {side} of passage {i}. Check the transition by ear.",
                            }
                        )
    return rows
