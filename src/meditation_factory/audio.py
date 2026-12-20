"""Offline stereo assembly, mastering and technical checks for local renders."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Literal, Self

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy import ndimage, signal

from . import continuity


def tame_bursts(x, rate, band, threshold):
    """Linked stereo attenuation above the canopy's median high-frequency energy."""
    h = signal.sosfiltfilt(
        signal.butter(3, band, fs=rate, btype="highpass", output="sos"), x, axis=0
    )
    size = rate // 20
    frames = h[: len(h) // size * size].reshape(-1, size, x.shape[1])
    db = 10 * np.log10(np.mean(frames**2, axis=(1, 2)) + 1e-15)
    reduction = np.clip(db - np.median(db) - threshold, 0, 18)
    env = ndimage.gaussian_filter1d(ndimage.maximum_filter1d(reduction, 17), 4)
    gain = np.interp(np.arange(len(x)), np.arange(len(env)) * size + size / 2, 10 ** (-env / 20))
    return (x + (gain[:, None] - 1) * h).astype("float32")


class Layer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["rain", "surf", "file"]
    path: str | None = None
    license: str | None = None
    level_db: float = Field(default=-24, ge=-60, le=-6)
    duck_db: float = Field(default=6, ge=0, le=24)
    burst_margin_db: float | None = Field(default=None, ge=2, le=18)
    seed: int = Field(default=1, ge=0)
    crossfade_s: float = Field(default=0.8, ge=0.01, le=10)

    @model_validator(mode="after")
    def check_asset(self) -> Self:
        if self.kind == "file":
            if not self.path or not (self.license or "").strip():
                raise ValueError("File layers need a workspace path and license record")
            if Path(self.path).is_absolute() or ".." in Path(self.path).parts:
                raise ValueError("Use a path inside the workspace")
        elif self.path or self.license:
            raise ValueError("Only file layers accept path and license")
        return self

    def asset(self, root: Path) -> Path:
        path = (root / (self.path or "")).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError("Missing or unsafe ambience file")
        return path


class Mastering(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    rate: Literal[44100, 48000] = 48000
    bitrate_kbps: Literal[96, 128, 160, 192, 256, 320] = 128
    lufs: float = Field(default=-16, ge=-30, le=-12)
    true_peak_db: float = Field(default=-1, ge=-6, le=-0.5)
    tolerance_lu: float = Field(default=1, ge=0.1, le=4)
    fade_in_s: float = Field(default=1, ge=0, le=60)
    fade_out_s: float = Field(default=3, ge=0, le=60)
    max_gap_s: float = Field(default=3, gt=0, le=30)
    max_spread_db: float = Field(default=9, gt=0, le=24)
    min_voice_margin_db: float = Field(default=14, ge=6, le=40)
    soften_plosives: bool = False
    highpass_hz: float = Field(default=55, ge=0, le=150)


def _db(value: float) -> float:
    return round(20 * math.log10(max(1e-9, value)), 3)


def _gain(db: float) -> float:
    return 10 ** (db / 20)


def _load(path: Path, rate: int, mono: bool = False) -> np.ndarray:
    data, hz = sf.read(path, always_2d=True, dtype="float32")
    if not data.size or not np.isfinite(data).all() or data.shape[1] > (1 if mono else 2):
        raise ValueError("Audio must be finite, nonempty and have the expected channels")
    if mono and np.max(np.abs(data)) >= 0.9999:
        raise ValueError("Clipped narration source")
    if hz != rate:
        divisor = math.gcd(hz, rate)
        data = signal.resample_poly(data, rate // divisor, hz // divisor, axis=0)
    return data[:, 0] if mono else data


def _soften_bursts(x, rate, detected=None):
    """Only act on brief, low-frequency releases surrounded by quiet, never sustained vowels."""
    n = rate // 100
    m = len(x) // n * n
    frames = x[:m].reshape(-1, n)
    power = np.mean(frames**2, axis=1)
    active = power > power.max() * 0.0006
    edges = np.diff(np.r_[0, active, 0])
    envelope = np.zeros(len(x))
    for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
        if not (2 <= b - a <= 16 and a >= 5 and b + 5 < len(active)):
            continue
        if active[a - 5 : a].any() or active[b : b + 5].any():
            continue
        burst = x[a * n : b * n]
        energy = abs(np.fft.rfft(burst * np.hanning(len(burst)), n=rate)) ** 2
        if energy[:170].sum() < 0.68 * energy.sum():
            continue
        if detected is not None:
            detected.append(round(float(a * n / rate), 3))
        envelope[(a - 2) * n : (b + 2) * n] = signal.windows.tukey((b - a + 4) * n, 4 / (b - a + 4))
    if not envelope.any():
        return x
    filtered = signal.sosfiltfilt(signal.butter(3, 175, "highpass", fs=rate, output="sos"), x)
    return (x + (filtered * _gain(-5) - x) * envelope).astype("float32")


def _segment(
    path: Path, cfg: Mastering, index: int, issues: list[str], detected=None
) -> tuple[np.ndarray, float]:
    x = _load(path, cfg.rate, mono=True)
    if cfg.highpass_hz:
        sos = signal.butter(2, cfg.highpass_hz, "highpass", fs=cfg.rate, output="sos")
        x = signal.sosfilt(sos, x).astype("float32")
    if cfg.soften_plosives and len(x) >= cfg.rate // 4:
        x = _soften_bursts(x, cfg.rate, detected)
    # Analyse only supplied speech. Authored silences have no upper limit here.
    width = cfg.rate // 25
    if len(x) < width:
        raise ValueError(f"Segment {index} shorter than 40 ms")
    windows = x[: len(x) // width * width].reshape(-1, width)
    rms = np.sqrt(np.mean(windows**2, axis=1))
    active = rms > _gain(-55)
    if not active.any():
        raise ValueError(f"Silent narration in segment {index}")
    if np.max(np.diff(np.r_[-1, np.flatnonzero(active), len(active)]) - 1) / 25 > cfg.max_gap_s:
        issues.append(f"Unexpected silence in segment {index}")
    # High spectral flatness throughout a clip suggests broadband noise.
    energy = np.abs(np.fft.rfft(windows[active][::4] * np.hanning(width))) ** 2 + 1e-16
    # Ignore the stop band of resampled sources. Each bin spans 25 Hz.
    energy = energy[:, 4:240]
    flatness = np.exp(np.log(energy).mean(axis=1)) / energy.mean(axis=1)
    if np.median(flatness) > 0.35:
        issues.append(f"Possible broadband noise in segment {index}")
    if np.max(np.abs(np.diff(x))) > 0.7:
        issues.append(f"Abrupt sample jump in segment {index}")
    level = _db(float(np.sqrt(np.mean(rms[active] ** 2))))
    # Keep relative dynamics, correcting at most 4 dB towards the reference.
    change = max(-4, min(4, -23 - level))
    x *= _gain(change)
    ramp = np.linspace(0, 1, round(cfg.rate * 0.006))
    x[: len(ramp)] *= ramp
    x[-len(ramp) :] *= ramp[::-1]
    return x, level + change


def _texture(layer: Layer, rate: int, root: Path) -> np.ndarray:
    if layer.kind == "file":
        data = _load(layer.asset(root), rate)
    else:
        rain = layer.kind == "rain"
        rng = np.random.default_rng(layer.seed)
        data = rng.standard_normal((rate * 17, 2), dtype="float32")
        sos = signal.butter(
            2, [190, 4200] if rain else [65, 1300], "bandpass", fs=rate, output="sos"
        )
        data = signal.sosfilt(sos, data, axis=0).astype("float32")
        if not rain:
            data *= (0.72 + 0.28 * np.sin(np.arange(len(data)) * 2 * np.pi / (rate * 8)))[:, None]
    if len(data) < rate // 10:
        raise ValueError("Ambience must be at least 100 ms long")
    if layer.burst_margin_db is not None:
        data = tame_bursts(data, rate, 1750, layer.burst_margin_db)
    # Crossfade the wrap, leaving the first complete loop phase-continuous.
    n = min(round(layer.crossfade_s * rate), len(data) // 3)
    theta = np.linspace(0, np.pi / 2, n)[:, None]
    data[-n:] = data[-n:] * np.cos(theta) + data[:n] * np.sin(theta)
    loop = data[n:]
    rms = np.sqrt(np.mean(loop**2))
    if rms < 1e-8:
        raise ValueError("Silent ambience file")
    return loop / rms


def _bed(
    layers: list[Layer],
    cfg: Mastering,
    out: Path,
    root: Path,
    spans: list[tuple[int, int]],
    frames: int,
    voice_db: float,
) -> float:
    """Stream the timeline in blocks, anticipating narration by 400 ms."""
    sources = [(layer, _texture(layer, cfg.rate, root)) for layer in layers]
    peak_rms = 0.0
    with sf.SoundFile(out, "w", cfg.rate, 2, subtype="FLOAT") as stem:
        for pos in range(0, frames, cfg.rate):
            t = np.arange(pos, min(frames, pos + cfg.rate))
            env = np.zeros(len(t))
            for start, end in spans:
                if end + cfg.rate >= pos and start - 0.4 * cfg.rate <= t[-1]:
                    env = np.maximum(
                        env,
                        np.interp(
                            t, [start - 0.4 * cfg.rate, start, end, end + cfg.rate], [0, 1, 1, 0]
                        ),
                    )
            mix = np.zeros((len(t), 2), dtype="float32")
            for layer, loop in sources:
                gain = _gain(voice_db + layer.level_db) * 10 ** (-layer.duck_db * env / 20)
                mix += loop[t % len(loop)] * gain[:, None]
            if cfg.fade_in_s:
                mix *= np.minimum(1, t / (cfg.fade_in_s * cfg.rate))[:, None]
            if cfg.fade_out_s:
                mix *= np.minimum(1, (frames - 1 - t) / (cfg.fade_out_s * cfg.rate))[:, None]
            if (env == 1).any():
                peak_rms = max(peak_rms, float(np.sqrt(np.mean(mix[env == 1] ** 2))))
            stem.write(mix)
    return _db(peak_rms)


def _binary() -> str:
    path = os.getenv("FFMPEG") or shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise ValueError("Install FFmpeg or set FFMPEG to its executable") from exc
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(*args: str) -> str:
    proc = subprocess.run(
        [_binary(), "-nostdin", "-nostats", "-hide_banner", "-xerror", "-y", *args],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=1800,
    )
    if proc.returncode:
        raise ValueError(f"FFmpeg failed: {proc.stderr[-600:]}")
    return proc.stderr


def _measure(*inputs: str, mix: str = "") -> dict[str, float]:
    log = _run(
        *inputs, "-filter_complex", mix + "ebur128=peak=true:framelog=verbose", "-f", "null", "-"
    )
    summary = log.rsplit("Summary:", 1)[-1]
    values = re.search(r"I:\s+([-\d.]+) LUFS.*?Peak:\s+([-\d.]+) dBFS", summary, re.DOTALL)
    if not values:
        raise ValueError("No measurable signal or unsupported FFmpeg ebur128 output")
    return {"lufs": float(values[1]), "true_peak_db": float(values[2])}


def render(
    clips: list[Path],
    pauses: list[float],
    layers: list[Layer],
    settings: Mastering,
    out: Path,
    root: Path,
    title: str,
) -> dict:
    if not clips or len(clips) != len(pauses) or any(not math.isfinite(p) or p < 0 for p in pauses):
        raise ValueError("Supply one nonnegative pause per clip")
    cfg = settings
    issues: list[str] = []
    spans, levels, takes = [], [], []
    acoustic = []
    voice, bed = out / "voice.wav", out / "bed.wav"
    master, mobile = out / "master.wav", out / "mobile.mp3"
    with sf.SoundFile(voice, "w", cfg.rate, 1, subtype="FLOAT") as stem:
        silence = np.zeros(cfg.rate, dtype="float32")
        for i, (clip, pause) in enumerate(zip(clips, pauses, strict=True), start=1):
            positions = []
            x, level = _segment(clip, cfg, i, issues, positions)
            for at in positions:
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + at,
                        "reason": "Check the softened low burst and consonant release",
                    }
                )
            levels.append(level)
            takes.append({**continuity.describe(x, cfg.rate), "level_db": level})
            spans.append((stem.tell(), stem.tell() + len(x)))
            stem.write(x)
            samples = round(pause * cfg.rate)
            while samples:
                stem.write(silence[:samples])
                samples -= min(samples, cfg.rate)
        frames = stem.tell()
    if max(levels) - min(levels) > cfg.max_spread_db:
        issues.append("Inconsistent segment levels")
    bed_db = _bed(layers, cfg, bed, root, spans, frames, float(np.median(levels)))
    if min(levels) - bed_db < cfg.min_voice_margin_db:
        issues.append("Ambience may mask narration")

    inputs = ["-i", str(voice), "-i", str(bed)]
    mix = "[0:a]pan=stereo|c0=c0|c1=c0[v];[v][1:a]amix=inputs=2:normalize=0,"
    raw = _measure(*inputs, mix=mix)
    if raw["lufs"] <= -69.9:
        raise ValueError("Signal too short or quiet for integrated loudness")
    gain = cfg.lufs - raw["lufs"]
    graph = mix + f"volume={gain}dB"
    # Preserve silence and natural dynamics by avoiding automatic gain riding.
    ceiling = cfg.true_peak_db - 1
    if raw["true_peak_db"] + gain > ceiling:
        graph += (
            f",aresample={cfg.rate * 4},alimiter=limit={_gain(ceiling)}:attack=5:"
            f"release=100:level=false:latency=true,aresample={cfg.rate}"
        )
    _run(
        *inputs,
        "-filter_complex",
        graph,
        "-metadata",
        f"title={title}",
        "-c:a",
        "pcm_s24le",
        str(master),
    )
    _run("-i", str(master), "-c:a", "libmp3lame", "-b:a", f"{cfg.bitrate_kbps}k", str(mobile))
    metrics = {}
    for path in (master, mobile):
        info = sf.info(path)
        reading = _measure("-i", str(path))
        metrics[path.name] = reading
        if (
            info.channels != 2
            or info.samplerate != cfg.rate
            or abs(info.frames - frames) > (0 if path == master else cfg.rate * 0.08)
        ):
            issues.append(f"Unexpected format or length in {path.name}")
        if abs(reading["lufs"] - cfg.lufs) > cfg.tolerance_lu:
            issues.append(f"Loudness out of range in {path.name}")
        if reading["true_peak_db"] > cfg.true_peak_db:
            issues.append(f"True peak too high in {path.name}")
    return {
        "passed": not issues,
        "issues": issues,
        "duration_s": frames / cfg.rate,
        "metrics": metrics,
        "segment_db": levels,
        "speech_bed_db": bed_db,
        "speech_frames": spans,
        "acoustic_cues": acoustic,
        "takes": takes,
        "transitions": continuity.compare(takes, spans, cfg.rate),
        "rate": cfg.rate,
    }
