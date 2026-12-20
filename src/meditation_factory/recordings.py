"""Prepare authorised continuous narration without cutting through voiced material."""

import shutil
import tempfile
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import numpy as np
import soundfile as sf

from .workspace import checksum, digest, read, save


def split_take(source: Path, windows: list, folder: Path) -> list[Path]:
    """Split only inside editor-selected quiet intervals. Preserve all frame positions."""
    x, r = sf.read(source, dtype="float32")
    if x.ndim != 1 or r < 16000 or not len(x) or not np.isfinite(x).all() or abs(x).max() >= 0.9999:
        raise ValueError("Supply unclipped, finite mono narration at 16 kHz or above")
    # A single conservative calibration for the complete recording.
    peak = float(abs(x).max())
    if peak < 0.001:
        raise ValueError("Silent source")
    active = x[abs(x) > peak * 0.035]
    x *= min(4.0, 0.8 / peak, 0.085 / float(np.sqrt(np.mean(active**2))))
    cuts = [0]
    edge = 0.0
    pad = round(0.04 * r)
    for pair in windows:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(type(n) in (float, int) for n in pair)
        ):
            raise ValueError("Use [start, end] in seconds for every cut")
        a, b = pair
        if not edge <= a < b <= len(x) / r or b - a < 0.2:
            raise ValueError("Invalid or overlapping cut windows")
        edge = b
        points = np.arange(round(a * r) + 2 * pad, round(b * r) - 2 * pad, r // 100)
        levels = np.array([np.mean(x[i - pad : i + pad] ** 2) for i in points])
        if levels.min() > 10**-5.4:
            raise ValueError("No quiet 80 ms cut. Widen a real pause or re-record")
        cut = int(points[levels.argmin()])
        fade = round(0.02 * r)
        ramp = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
        x[cut - fade : cut] *= ramp[::-1]
        x[cut : cut + fade] *= ramp
        cuts.append(cut)
    cuts.append(len(x))
    paths = []
    for i, (a, b) in enumerate(pairwise(cuts)):
        if (b - a) < 0.1 * r or not np.any(abs(x[a:b]) > 0.001):
            raise ValueError("Empty narration segment")
        path = folder / f"{i}.wav"
        sf.write(path, x[a:b], r, subtype="PCM_24")
        paths.append(path)
    return paths


def prepare(store, m, source, windows, selected=None):
    """Persist versioned, private, single-take PCM inputs or replace a single passage."""
    if store.cfg.voices[m.narration].provider != "recorded":
        raise ValueError("Choose a recorded narration profile")
    names = [s.id for s in m.segments]
    if selected and selected not in names:
        raise ValueError("Unknown segment")
    segments = [s for s in m.segments if not selected or s.id == selected]
    if not isinstance(windows, list) or len(windows) != len(segments) - 1:
        raise ValueError("Supply one cut window per join")
    folder = store.private / "recordings" / m.narration / m.id
    folder.mkdir(parents=True, exist_ok=True)
    index = folder / "index.json"
    current = read(index) if selected and index.exists() else {}
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        sha = checksum(source)
        files = split_take(source, windows, Path(tmp))
        if checksum(source) != sha:
            raise ValueError("Source changed during preparation")
        for s, path in zip(segments, files, strict=True):
            key = checksum(path)
            path.replace(folder / f"{key}.wav")
            current[s.id] = {
                "sha256": key,
                "source": sha,
                "text": digest(s.text),
                "windows": windows,
            }
    save(index, current)
    return {"prepared": [s.id for s in segments], "source_sha256": sha}


class Recorded:
    """Original synthesis is external. Importing existing takes has no API charge."""

    paid = False

    def __init__(self, store, m):
        self.folder = store.private / "recordings" / m.narration / m.id
        self.name = m.narration
        self.records = read(self.folder / "index.json")
        self.files = {}
        for s in m.segments:
            d = self.records.get(s.id, {})
            key = d.get("sha256", "")
            path = self.folder / f"{key}.wav"
            if (
                d.get("text") != digest(s.text)
                or path.resolve().parent != self.folder.resolve()
                or checksum(path) != key
            ):
                raise ValueError(f"Prepare the current script for segment {s.id}")
            self.files[s.text] = path

    def identity(self):
        return digest(["recorded", self.name])

    def estimate(self, line):
        return Decimal(0)

    def speak(self, line, path):
        source = self.files[line.text]
        shutil.copyfile(source, path)
        if checksum(path) != source.stem:
            raise ValueError("Prepared recording changed")
        return {"reported_usd": "0", "external": True}

    def preflight(self):
        pass
