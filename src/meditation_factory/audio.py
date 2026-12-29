"""Offline stereo assembly, mastering and technical checks for local renders."""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, Self

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy import ndimage, signal

from . import acoustics, consistency, continuity, hiss, proximity, scenes
from .scripts import visible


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


class Placement(BaseModel):
    """Play part of a recording once, relative to an editor-selected passage."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    after_segment: int = Field(ge=1)
    offset_s: float = Field(default=0, ge=-60, le=60)
    start_s: float = Field(default=0, ge=0)
    duration_s: float = Field(ge=0.2, le=300)
    fade_s: float = Field(default=1, ge=0.02, le=60)

    @model_validator(mode="after")
    def check_fades(self) -> Self:
        if 2 * self.fade_s > self.duration_s:
            raise ValueError("Both fades must fit the sound")
        return self


class Layer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["rain", "surf", "file", "stem"]
    path: str | None = None
    license: str | None = None
    level_db: float = Field(default=-24, ge=-60, le=0)
    duck_db: float = Field(default=6, ge=0, le=24)
    burst_margin_db: float | None = Field(default=None, ge=2, le=18)
    seed: int = Field(default=1, ge=0)
    crossfade_s: float = Field(default=0.8, ge=0.01, le=10)
    placements: list[Placement] = Field(default_factory=list)
    highpass_hz: float = Field(default=0, ge=0, le=1500)

    @model_validator(mode="after")
    def check_asset(self) -> Self:
        if self.kind == "stem":
            if (
                "level_db" not in self.model_fields_set
                or self.duck_db
                or self.placements
                or self.highpass_hz
                or self.burst_margin_db is not None
            ):
                raise ValueError(
                    "Pre-mixed stems require explicit gain, zero ducking and no effects"
                )
        elif self.level_db > -6:
            raise ValueError("Relative bed level cannot exceed -6 dB")
        if self.kind in ("file", "stem"):
            if not self.path or not (self.license or "").strip():
                raise ValueError("File layers need a workspace path and license record")
            visible(self.license)
            if Path(self.path).is_absolute() or ".." in Path(self.path).parts:
                raise ValueError("Use a path inside the workspace")
        elif self.path or self.license or self.placements or self.highpass_hz:
            raise ValueError("Only file layers accept assets, high-pass filtering and placements")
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
    soften_clicks: bool = False
    deess_db: float = Field(default=0, ge=0, le=5)
    level_match: float = Field(default=1, ge=0, le=1)
    max_rest_floor_dbfs: float | None = Field(default=None, ge=-100, le=-30)
    hiss_reduction_db: float = Field(default=0, ge=0, le=36)
    max_hiss_dbfs: float | None = Field(default=None, ge=-110, le=-40)
    close_mic: float = Field(default=0, ge=0, le=1)
    tail_reduction_db: float = Field(default=0, ge=0, le=9)
    voice_compression: float = Field(default=0, ge=0, le=1)
    tone_match: float = Field(default=0, ge=0, le=1)
    voice_range_db: list[float] | None = Field(default=None, min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.voice_range_db is not None:
            low, high = self.voice_range_db
            if not 0 <= low < high <= 18:
                raise ValueError("Use an increasing voice range between 0 and 18 dB")
        return self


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
    path: Path, cfg: Mastering, index: int, issues: list[str], detected=None, source=None
) -> tuple[np.ndarray, float]:
    x = _load(path, cfg.rate, mono=True)
    width = cfg.rate // 25
    if len(x) < width:
        raise ValueError(f"Segment {index} shorter than 40 ms")
    if np.max(np.abs(np.diff(x))) > 0.7:
        issues.append(f"Abrupt sample jump in segment {index}")
    findings = acoustics.inspect_take(x, cfg.rate, cfg.soften_clicks)
    if source is not None:
        source.update(findings)
    if cfg.highpass_hz:
        sos = signal.butter(2, cfg.highpass_hz, "highpass", fs=cfg.rate, output="sos")
        x = signal.sosfilt(sos, x).astype("float32")
    if cfg.soften_plosives and len(x) >= cfg.rate // 4:
        x = _soften_bursts(x, cfg.rate, detected)
    x, sibilants = acoustics.soften_sibilance(x, cfg.rate, cfg.deess_db)
    if source is not None:
        source["sibilants"] = sibilants
    # Analyse only supplied speech. Authored silences have no upper limit here.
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
    level = _db(float(np.sqrt(np.mean(rms[active] ** 2))))
    # Keep relative dynamics, correcting at most 4 dB towards the reference.
    change = cfg.level_match * max(-4, min(4, -23 - level))
    if source is not None:
        source["level_change_db"] = round(change, 3)
    x *= _gain(change)
    ramp = np.linspace(0, 1, round(cfg.rate * 0.006))
    x[: len(ramp)] *= ramp
    x[-len(ramp) :] *= ramp[::-1]
    x, noise = hiss.prepare(x, cfg.rate, cfg.hiss_reduction_db)
    x, treatment = proximity.process(x, cfg.rate, cfg.close_mic, cfg.tail_reduction_db)
    if treatment:
        if np.max(abs(x)) >= 1 or np.max(abs(np.diff(x))) > 0.7:
            issues.append(f"Peak or abrupt jump after voice processing in segment {index}")
        if abs(treatment["level_change_db"]) > 1:
            issues.append(f"Voice processing changed level by over 1 dB in segment {index}")
    if source is not None:
        source["hiss"] = noise
        if treatment:
            source["proximity"] = treatment
    return x, level + change


def _texture(layer: Layer, rate: int, root: Path) -> np.ndarray:
    if layer.kind == "file":
        data = _load(layer.asset(root), rate)
        if layer.highpass_hz:
            sos = signal.butter(2, layer.highpass_hz, "highpass", fs=rate, output="sos")
            data = signal.sosfilt(sos, data, axis=0).astype("float32")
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
    if layer.placements:
        return data
    # Crossfade the wrap, leaving the first complete loop phase-continuous.
    n = min(round(layer.crossfade_s * rate), len(data) // 3)
    theta = np.linspace(0, np.pi / 2, n)[:, None]
    data[-n:] = data[-n:] * np.cos(theta) + data[:n] * np.sin(theta)
    loop = data[n:]
    rms = np.sqrt(np.mean(loop**2))
    if rms < 1e-8:
        raise ValueError("Silent ambience file")
    return loop / rms


def _placements(layer, data, spans, frames, rate):
    """Limit the loudest 100 ms of each event, without boosting the whole loop."""
    for item in layer.placements:
        if item.after_segment > len(spans):
            raise ValueError("Ambience placement references an unknown segment")
        start = spans[item.after_segment - 1][1] + round(item.offset_s * rate)
        i = round(item.start_s * rate)
        length = round(item.duration_s * rate)
        if start < 0 or start + length > frames or i + length > len(data):
            raise ValueError("Ambience placement outside source or programme")
        x = data[i : i + length].copy()
        n = round(item.fade_s * rate)
        fade = np.sin(np.linspace(0, np.pi / 2, n))[:, None] ** 2
        x[:n] *= fade
        x[-n:] *= fade[::-1]
        width = rate // 10
        blocks = x[: len(x) // width * width].reshape(-1, width, x.shape[1])
        peak = np.sqrt(
            max(np.mean(blocks**2, axis=1).max(), np.mean(x[-width:] ** 2, axis=0).max())
        )
        if peak < 1e-8:
            raise ValueError("Silent ambience placement")
        yield start, x / peak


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
    sources = []
    for layer in layers:
        data = _texture(layer, cfg.rate, root)
        if layer.placements:
            for start, event in _placements(layer, data, spans, frames, cfg.rate):
                sources.append((layer, start, event))
        else:
            sources.append((layer, None, data))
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
            for layer, start, loop in sources:
                if start is not None and (start > t[-1] or start + len(loop) <= pos):
                    continue
                gain = _gain(voice_db + layer.level_db) * 10 ** (-layer.duck_db * env / 20)
                if start is None:
                    mix += loop[t % len(loop)] * gain[:, None]
                else:
                    a, b = max(pos, start), min(pos + len(t), start + len(loop))
                    mix[a - pos : b - pos] += (
                        loop[a - start : b - start] * gain[a - pos : b - pos, None]
                    )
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


def preflight_layers(layers, cfg, root, spans, frames):
    """Exercise the real decoders and placements before requesting metered speech."""
    if any(layer.kind == "stem" for layer in layers):
        with TemporaryDirectory() as tmp:
            scenes.combine(layers, cfg, Path(tmp) / "bed.wav", root, spans, frames)
        return
    for layer in layers:
        if layer.kind == "file":
            data = _texture(layer, cfg.rate, root)
            if not np.isfinite(data).all():
                raise ValueError("Invalid ambience audio")
            # The generator validates each selected excerpt, including silent cuts.
            for _ in _placements(layer, data, spans, frames, cfg.rate):
                pass


def preflight() -> None:
    """Exercise the local encoder and critical filters before any paid synthesis."""
    try:
        _run(
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo:d=0.5",
            "-af",
            "alimiter=level=false:latency=true,ebur128=peak=true:framelog=verbose",
            "-c:a",
            "libmp3lame",
            "-f",
            "null",
            "-",
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError(
            "Check FFmpeg with libmp3lame, alimiter and ebur128 before generation"
        ) from None


def _measure(*inputs: str, mix: str = "") -> dict[str, float]:
    log = _run(
        *inputs, "-filter_complex", mix + "ebur128=peak=true:framelog=verbose", "-f", "null", "-"
    )
    summary = log.rsplit("Summary:", 1)[-1]
    values = re.search(
        r"I:\s+([-\d.]+) LUFS.*?LRA:\s+([\d.]+) LU.*?Peak:\s+([-\d.]+) dBFS",
        summary,
        re.DOTALL,
    )
    if not values:
        raise ValueError("No measurable signal or unsupported FFmpeg ebur128 output")
    return {"lufs": float(values[1]), "lra_lu": float(values[2]), "true_peak_db": float(values[3])}


def pcm_digest(path: Path) -> str:
    """Compare decoded samples across lossless container and bit-depth changes."""
    with sf.SoundFile(path) as f:
        h = hashlib.sha256(f"{f.samplerate}/{f.channels}/".encode())
        for block in f.blocks(blocksize=65536, dtype="float32"):
            h.update(block.astype("<f4", copy=False).tobytes())
        return h.hexdigest()


def verify_timeline(clips, pauses, voice: Path, spans, rate: int, arrival_s: float) -> dict:
    """Reopen the narration stem and check every interval, independent of the mix."""
    checks = {"passed": False, "arrival_frames": 0, "gaps": []}
    if not clips or len(spans) != len(clips) or len(pauses) != len(clips):
        return checks
    with sf.SoundFile(voice) as stem:
        if stem.channels != 1 or stem.samplerate != rate:
            return checks

        seen = {}

        def valid_span(start, end, *, quiet, fingerprint=None):
            if not 0 <= start <= end <= stem.frames:
                return False
            stem.seek(start)
            heard = False
            while stem.tell() < end:
                block = stem.read(min(rate, end - stem.tell()), dtype="float32")
                if not len(block) or not np.isfinite(block).all():
                    return False
                heard = heard or bool(np.any(block))
                if fingerprint is not None:
                    fingerprint.update(block.tobytes())
            return not heard if quiet else heard

        first = spans[0][0]
        checks["arrival_frames"] = first
        checks["passed"] = first == round(arrival_s * rate) and valid_span(0, first, quiet=True)
        for i, (path, (start, end), pause) in enumerate(zip(clips, spans, pauses, strict=True)):
            until = spans[i + 1][0] if i + 1 < len(spans) else stem.frames
            info = sf.info(path)
            expected = (info.frames * rate + info.samplerate - 1) // info.samplerate
            silent = valid_span(end, until, quiet=True)
            h = hashlib.sha256()
            present = end - start == expected and valid_span(start, end, quiet=False, fingerprint=h)
            duplicate = seen.get(h.digest()) if present else None
            if present:
                seen.setdefault(h.digest(), i + 1)
            requested = round(pause * rate)
            checks["gaps"].append(
                {
                    "after_segment": i + 1,
                    "clip_present": present,
                    "duplicate_of": duplicate,
                    "expected_frames": requested,
                    "actual_frames": until - end,
                    "silent": silent,
                }
            )
            if not silent or not present or duplicate or until - end != requested:
                checks["passed"] = False
    return checks


def render(
    clips: list[Path],
    pauses: list[float],
    layers: list[Layer],
    settings: Mastering,
    out: Path,
    root: Path,
    title: str,
    *,
    trims_db: list[float] | None = None,
    arrival_s: float = 0,
) -> dict:
    if not 0 <= arrival_s <= 30:
        raise ValueError("Arrival must be between 0 and 30 seconds")
    if not clips or len(clips) != len(pauses) or any(not math.isfinite(p) or p < 0 for p in pauses):
        raise ValueError("Supply one nonnegative pause per clip")
    if trims_db is not None and (
        len(trims_db) != len(clips) or not all(-6 <= t <= 0 for t in trims_db)
    ):
        raise ValueError("Supply a trim from -6 to 0 dB per clip")
    cfg = settings
    issues: list[str] = []
    spans, levels, takes = [], [], []
    acoustic = []
    voice, bed = out / "voice.wav", out / "bed.wav"
    master, mobile = out / "master.wav", out / "mobile.mp3"
    with sf.SoundFile(voice, "w", cfg.rate, 1, subtype="FLOAT") as stem:
        silence = np.zeros(cfg.rate, dtype="float32")
        if arrival_s:
            stem.write(np.zeros(round(arrival_s * cfg.rate), dtype="float32"))
        for i, (clip, pause) in enumerate(zip(clips, pauses, strict=True), start=1):
            positions = []
            source = {}
            x, level = _segment(clip, cfg, i, issues, positions, source)
            if "proximity" in source:
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate,
                        "reason": f"Compare passage {i} with the original voice. Check distance, warmth, breaths and the ends of words.",
                    }
                )
            for side in source["active_edges"]:
                offset = 0 if side == "start" else len(x) - 1
                acoustic.append(
                    {
                        "at_s": (stem.tell() + offset) / cfg.rate,
                        "reason": f"Check the {side} of passage {i} for a cut word or breath",
                    }
                )
            if source["sibilants"]:
                strongest = max(source["sibilants"], key=lambda event: event["depth_db"])
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + strongest["at_s"],
                        "reason": "Check softened sibilants for clarity and natural air in this passage",
                    }
                )
            for event in source["isolated_sounds"]:
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + event["at_s"],
                        "reason": "Check a detached sound before, after or between phrases",
                    }
                )
            for event in source["impulses"]:
                action = "softened" if event["attenuation_db"] else "possible"
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + event["at_s"],
                        "reason": f"Check {action} click against the original consonant or breath",
                    }
                )
            quiet = source["quiet_window"]
            if quiet and quiet["floor_dbfs"] + source["level_change_db"] > level - 35:
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + quiet["at_s"],
                        "reason": "Check the source pause for hiss, breath or room noise",
                    }
                )
            for at in positions:
                acoustic.append(
                    {
                        "at_s": stem.tell() / cfg.rate + at,
                        "reason": "Check the softened low burst and consonant release",
                    }
                )
            # Set the editorial level after matching, independently of source
            # treatment. Keep the same bed reference and all finished-level gates.
            if trims_db and (trim := trims_db[i - 1]):
                x *= _gain(trim)
                source["trim_db"] = trim
            levels.append(level)
            takes.append(
                {
                    **continuity.describe(x, cfg.rate),
                    "level_db": consistency.active_level(x, cfg.rate),
                    "source": source,
                }
            )
            spans.append((stem.tell(), stem.tell() + len(x)))
            stem.write(x)
            samples = round(pause * cfg.rate)
            while samples:
                stem.write(silence[:samples])
                samples -= min(samples, cfg.rate)
        frames = stem.tell()
    consistency.balance(voice, spans, takes, cfg, acoustic, issues)
    checked = verify_timeline(clips, pauses, voice, spans, cfg.rate, arrival_s)
    if not checked["passed"]:
        issues.append("Missing or repeated narration or inaccurate pause in the voice stem")
    finished_levels = [take["level_db"] for take in takes]
    if max(finished_levels) - min(finished_levels) > cfg.max_spread_db:
        issues.append("Inconsistent processed narration levels")
    if max(levels) - min(levels) > cfg.max_spread_db:
        issues.append("Inconsistent segment levels")
    printed = any(layer.kind == "stem" for layer in layers)
    if printed:
        stats = scenes.combine(layers, cfg, bed, root, spans, frames)
        bed_db = stats["max_speech_bed_dbfs"]
        if stats["max_100ms_channel_dbfs"] > min(finished_levels) - 6:
            issues.append("Sound event too loud relative to the narration")
    else:
        bed_db = _bed(layers, cfg, bed, root, spans, frames, float(np.median(levels)))
    if min(min(levels), min(finished_levels)) - bed_db < cfg.min_voice_margin_db:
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
    limited = raw["true_peak_db"] + gain > ceiling
    if limited:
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
        if info.channels == 2:
            reading.update(acoustics.stereo(path))
            if abs(reading["left_minus_right_db"]) > 1 or reading["mono_loss_db"] > 1:
                issues.append(f"Uneven stereo or mono cancellation in {path.name}")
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
    rests = acoustics.inspect_rests(
        out,
        spans,
        frames,
        cfg.rate,
        cfg.max_rest_floor_dbfs,
        acoustic,
        issues,
        reference_gain=_gain(gain) if printed else None,
    )
    probes = hiss.verify(out, spans, takes, cfg.rate, cfg.max_hiss_dbfs, acoustic, issues)
    balance = consistency.inspect(out, spans, takes, cfg, acoustic, issues)
    return {
        "passed": not issues,
        "issues": issues,
        "duration_s": frames / cfg.rate,
        "metrics": metrics,
        "segment_db": levels,
        "speech_bed_db": bed_db,
        "mastering": {"before": raw, "gain_db": round(gain, 4), "limiter": limited},
        **({"stems": stats} if printed else {}),
        "speech_frames": spans,
        "pause_checks": checked,
        "acoustic_cues": acoustic,
        "rests": rests,
        "hiss_probes": probes,
        "consistency": balance,
        "takes": takes,
        "transitions": continuity.compare(takes, spans, cfg.rate),
        "rate": cfg.rate,
    }
