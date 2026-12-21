"""Optional close-mic voicing for a single centred narrator. No synthetic room sound."""

import numpy as np
from scipy import ndimage, signal

from .acoustics import _level


def _tame_decay(x, rate, depth):
    """Attenuate falling bands relative to recent energy, without estimating room size."""
    n = 4 * round(0.006 * rate)
    overlap = 3 * n // 4
    freq, _, spectrum = signal.stft(x, rate, nperseg=n, noverlap=overlap)
    edges = [350, 650, 1100, 1700, 2500, 3600, 5200, 7500, 11000]
    # Spare high-frequency consonants and soft air.
    weights = np.array([0.83, 1, 1, 1, 1, 0.7, 0.5, 0.2, 0.15, 0.08])
    index = np.searchsorted(edges, freq, side="right")
    power = np.abs(spectrum) ** 2
    bands = np.stack([power[index == i].sum(axis=0) for i in range(len(weights))])
    bands = ndimage.gaussian_filter1d(bands, 0.9, axis=1)
    # The envelope lags by 36 ms and carries roughly 43 ms of history.
    delayed = np.pad(bands, ((0, 0), (6, 0)))[:, : bands.shape[1]]
    past = _level(signal.lfilter([0.13], [1, -0.87], delayed, axis=1))
    total = _level(bands.sum(axis=0))
    active = total[total > -100]
    if not len(active):
        return x
    reference = np.percentile(active, 95)
    fall = np.clip((past - _level(bands) - 1) / 15, 0, 1) ** 1.1
    fall *= np.clip((reference - total - 7) / 14, 0, 1) ** 0.8
    fall *= np.clip((past - reference + 50) / 18, 0, 1)
    # Smooth across frequency and time to avoid sharp spectral holes.
    mask = ndimage.gaussian_filter((fall * weights[:, None])[index], (2.4, 1.4))
    spectrum *= 10 ** (-depth * mask / 20)
    return signal.istft(spectrum, rate, nperseg=n, noverlap=overlap)[1][: len(x)]


def _tone(x, rate, amount):
    # Broad bells. Retain warmth, ease low-mid resonance, bring articulation
    # forward and avoid extra brightness on sibilants.
    for hz, q, db in [
        (250, 0.94, -1.25),
        (510, 1.2, -1.05),
        (1010, 1, 0.92),
        (2390, 0.87, 3.1),
        (7800, 0.7, -2.55),
    ]:
        w = 2 * np.pi * hz / rate
        a = np.sin(w) / (2 * q)
        g = 10 ** (db * amount / 40)
        centre = -2 * np.cos(w)
        x = signal.lfilter([1 + a * g, centre, 1 - a * g], [1 + a / g, centre, 1 - a / g], x)
    return x


def process(x, rate, amount, depth):
    """Preserve timing, silence and approximate level while comparing voice treatments."""
    if not amount and not depth:
        return x, None
    n = rate // 100
    hop = n // 2
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop]
    levels = _level(np.mean(frames**2, axis=1))
    if not np.any(levels > -88):
        return x, None
    direct = _tame_decay(x, rate, depth) if depth else x
    y = _tone(direct, rate, amount) if amount else direct

    # Restrict gain to speech with substantial low/mid energy. Broad, airy
    # breaths and fricatives should not acquire the makeup gain of a vowel.
    low = signal.sosfiltfilt(signal.butter(2, 1300, fs=rate, output="sos"), x)
    low_frames = np.lib.stride_tricks.sliding_window_view(low, n)[::hop]
    share = _level(np.mean(low_frames**2, axis=1)) - levels
    voiced = ndimage.gaussian_filter1d(np.clip((share + 9) / 8, 0, 1), 2)

    envelope = ndimage.maximum_filter1d(levels, 9)
    reference = np.percentile(envelope[envelope > -88], 95)
    envelope = ndimage.gaussian_filter1d(envelope, 5)
    speech = np.clip((envelope - reference + 37) / 11, 0, 1)
    motion = np.clip((reference - envelope - 7) / 7, -1.5, 1.8) * amount
    centres = np.arange(len(levels)) * hop + n // 2
    samples = np.arange(len(x))
    gain = ndimage.gaussian_filter1d(motion * speech, 4)
    y = y * 10 ** (np.interp(samples, centres, gain) / 20)
    # Match after levelling. Blend back to the already cleaned voice near
    # the noise floor so that an EQ boost cannot unmask a quiet lead-in.
    match = float(np.clip(_level(x @ x) - _level(y @ y), -3, 3))
    blend = ndimage.gaussian_filter1d(
        np.clip((ndimage.maximum_filter1d(levels, 3) - reference + 49) / 13, 0, 1), 1.2
    )
    wet = np.interp(samples, centres, blend * voiced)
    y = (direct + wet * (y * 10 ** (match / 20) - direct)).astype(x.dtype)
    # Preserve genuine pauses and fade endpoints, leaving individual
    # zero crossings free to move with the filters.
    silent = x == 0
    y[silent & (np.r_[True, silent[:-1]] | np.r_[silent[1:], True])] = 0
    if not np.isfinite(y).all() or not np.any(y):
        raise ValueError("Invalid processed voice")
    result = {
        "close_mic": amount,
        "tail_reduction_db": depth,
        "makeup_db": round(match, 3),
        "level_change_db": round(float(_level(y @ y) - _level(x @ x)), 3),
        "peak_dbfs": round(float(_level(np.max(y * y))), 2),
    }
    return y, result
