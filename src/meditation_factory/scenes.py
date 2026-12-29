"""Programme-time sound cues and additive stereo stems. No playback loops or sidechains."""

from __future__ import annotations

import math
from contextlib import ExitStack
from itertools import pairwise
from typing import Literal

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Cue(BaseModel):
    """An editor's one-shot event, including the whole release in its duration."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    asset: str = Field(min_length=1)
    purpose: str = Field(min_length=3)
    at_s: float = Field(ge=0)
    duration_s: float = Field(ge=0.1)
    offset_s: float = Field(default=0, ge=0)
    gain_db: float = Field(ge=-96, le=12)
    in_s: float = Field(default=0.02, ge=0.002)
    out_s: float = Field(default=0.5, ge=0.02)
    curve: Literal["cosine", "sine", "linear"] = "cosine"
    decay_db: float = Field(default=0, ge=0, le=60)

    @model_validator(mode="after")
    def validate_cue(self):
        if self.in_s + self.out_s > self.duration_s:
            raise ValueError("Include attack and release within the cue")
        if not self.purpose.strip() or not self.asset.strip():
            raise ValueError("Name the sound and its purpose")
        return self


def _fade(n, curve):
    x = np.linspace(0, 1, n)
    if curve == "linear":
        return x
    y = np.sin(x * math.pi / 2)
    return y if curve == "sine" else y**2


def place(stem, source, cue: Cue, rate, *, protected=()):
    """Add an event from an already selected stereo source. Never trim an overrun."""
    if stem.ndim != 2 or source.ndim != 2 or stem.shape[1] != 2 or source.shape[1] != 2:
        raise ValueError("Expected two stereo arrays")
    a, n, b, fade, release = (
        round(t * rate) for t in (cue.at_s, cue.duration_s, cue.offset_s, cue.in_s, cue.out_s)
    )
    if min(fade, release) < 2 or fade + release > n:
        raise ValueError("Fade too short or overlapping at this sample rate")
    if a + n > len(stem) or b + n > len(source):
        raise ValueError("Cue runs past source or programme")
    for start, end in protected:
        if not 0 <= start < end <= len(stem) / rate:
            raise ValueError("Invalid protected time")
        if a < round(end * rate) and a + n > round(start * rate):
            raise ValueError("Cue enters a protected rest")
    x = source[b : b + n]
    if not np.isfinite(x).all():
        raise ValueError("Invalid source audio")
    gain = 10 ** (np.linspace(cue.gain_db, cue.gain_db - cue.decay_db, n) / 20)
    gain[:fade] *= _fade(fade, cue.curve)
    gain[-release:] *= _fade(release, cue.curve)[::-1]
    stem[a : a + n] += x * gain[:, None]


def automate(stem, rate, points):
    """In-place dB automation with zero-slope joins. Hold both outside values."""
    if not points:
        return
    data = np.asarray(points, dtype="float64")
    if data.ndim != 2 or data.shape[1] != 2 or not np.isfinite(data).all():
        raise ValueError("Use finite time and dB pairs")
    times, levels = data.T
    if (
        times[0] < 0
        or times[-1] > len(stem) / rate
        or np.any(np.diff(times) < 0.009999)
        or np.min(levels) < -140
        or np.max(levels) > 18
    ):
        raise ValueError("Order points at least 10 ms apart within duration and gain limits")
    frames = np.rint(times * rate).astype(int)
    stem[: frames[0]] *= 10 ** (levels[0] / 20)
    for i, (a, b) in enumerate(pairwise(frames)):
        for start in range(a, b, 10 * rate):
            stop = min(b, start + 10 * rate)
            t = (np.arange(start, stop) - a) / (b - a)
            db = levels[i] + (levels[i + 1] - levels[i]) * (0.5 - 0.5 * np.cos(np.pi * t))
            stem[start:stop] *= (10 ** (db / 20)).reshape((-1,) + (1,) * (stem.ndim - 1))
    stem[frames[-1] :] *= 10 ** (levels[-1] / 20)


def combine(layers, cfg, out, root, spans, frames):
    """Sum calibrated, full-duration stereo WAVs. Preserve authored gain and fades."""
    if any(layer.kind != "stem" for layer in layers):
        raise ValueError("Use a dedicated bed of aligned stems")
    rate = cfg.rate
    peak = 0.0
    peak_block = 0.0
    with ExitStack() as stack:
        sources = []
        for layer in layers:
            f = stack.enter_context(sf.SoundFile(layer.asset(root)))
            if f.format not in ("WAV", "WAVEX") or (len(f), f.channels, f.samplerate) != (
                frames,
                2,
                rate,
            ):
                raise ValueError("Stems must be stereo WAV at the exact session length and rate")
            sources.append((f, 10 ** (layer.level_db / 20)))
        # Count the entire clip including breaths, even during digital holds.
        dest = stack.enter_context(sf.SoundFile(out, "w", rate, 2, subtype="FLOAT"))
        for pos in range(0, frames, rate):
            count = min(rate, frames - pos)
            mix = np.zeros((count, 2), dtype="float32")
            for f, gain in sources:
                data = f.read(count, dtype="float32")
                if len(data) != count or not np.isfinite(data).all() or abs(data).max() >= 0.9999:
                    raise ValueError("Invalid or clipped stem")
                mix += data * gain
            if abs(mix).max() >= 0.9999:
                raise ValueError("Clipped stem sum")
            if (not pos and abs(mix[0]).max() > 1e-5) or (
                pos + count == frames and abs(mix[-1]).max() > 1e-5
            ):
                raise ValueError("Stem sum must fade to zero at both edges")
            block = rate // 10
            powers = np.add.reduceat(mix**2, np.arange(0, count, block), axis=0)
            widths = np.minimum(block, count - np.arange(0, count, block))
            peak_block = max(peak_block, float((powers / widths[:, None]).max()))
            speech = np.zeros(count, dtype=bool)
            for a, b in spans:
                if b > pos and a < pos + count:
                    speech[max(a - pos, 0) : min(b - pos, count)] = True
            if speech.any():
                peak = max(peak, float(np.mean(mix[speech] ** 2)))
            dest.write(mix)
    return {
        "max_speech_bed_dbfs": round(10 * math.log10(max(1e-18, peak)), 3),
        "max_100ms_channel_dbfs": round(10 * math.log10(max(1e-18, peak_block)), 3),
        "arrival_frames": spans[0][0],
    }
