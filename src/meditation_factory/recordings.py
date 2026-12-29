"""Prepare authorised continuous narration without cutting through voiced material."""

import shutil
import tempfile
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import numpy as np
import soundfile as sf

from .workspace import checksum, digest, read, save


def split_take(source: Path, windows: list, folder: Path, *, holds=None) -> list[Path]:
    """Use original source times for all cuts and optional pauses within passages."""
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
    edits = []
    for rows, size in [(windows, 2), ([] if holds is None else holds, 3)]:
        if not isinstance(rows, list):
            raise ValueError("Supply a list of intervals")  # noqa: TRY004 - CLI input error
        previous = 0
        for row in rows:
            if (
                not isinstance(row, list)
                or len(row) != size
                or not all(type(n) is int or (type(n) is float and np.isfinite(n)) for n in row)
            ):
                raise ValueError(
                    "Use [start, end] for cuts and [start, end, extra seconds] for holds"
                )
            a, b = row[:2]
            if a < previous or (size == 3 and not 0.05 <= row[2] <= 1.5):
                raise ValueError("Invalid window order or extra pause outside 0.05 to 1.5 seconds")
            previous = b
            edits.append((a, b, row[2] if size == 3 else 0))
    inserts = []
    for a, b, extra in sorted(edits):
        if not edge <= a < b <= len(x) / r or b - a < 0.2:
            raise ValueError("Invalid or overlapping cut windows")
        edge = b
        points = np.arange(round(a * r) + 2 * pad, round(b * r) - 2 * pad, r // 100)
        levels = np.array([np.mean(x[i - pad : i + pad] ** 2) for i in points])
        if levels.min() > 10**-5.4:
            raise ValueError("No quiet 80 ms cut. Widen a real pause or re-record")
        cut = int(points[levels.argmin()])
        if abs(x[cut - pad : cut + pad]).max() > 0.01:
            raise ValueError("Transient in quiet cut window. Select a cleaner pause")
        fade = round(0.02 * r)
        ramp = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
        x[cut - fade : cut] *= ramp[::-1]
        x[cut : cut + fade] *= ramp
        if extra:
            inserts.append((cut, round(extra * r)))
        else:
            cuts.append(cut)
    cuts.append(len(x))
    paths = []
    for i, (a, b) in enumerate(pairwise(cuts)):
        if (b - a) < 0.1 * r or not np.any(abs(x[a:b]) > 0.001):
            raise ValueError("Empty narration segment")
        path = folder / f"{i}.wav"
        pieces = []
        previous = a
        for cut, count in inserts:
            if a < cut < b:
                if not np.any(abs(x[previous:cut]) > 0.001) or not np.any(abs(x[cut:b]) > 0.001):
                    raise ValueError("Place extra pauses inside a spoken passage")
                pieces.extend((x[previous:cut], np.zeros(count, dtype=x.dtype)))
                previous = cut
        pieces.append(x[previous:b])
        sf.write(path, np.concatenate(pieces), r, subtype="PCM_24")
        paths.append(path)
    return paths


def _hold_time(windows, holds, index, rate):
    # Hold and cut windows are validated, disjoint and in original source time.
    start = windows[index - 1][1] if index else 0
    end = windows[index][0] if index < len(windows) else float("inf")
    return sum(round(seconds * rate) for a, b, seconds in holds if start <= a and b <= end) / rate


def prepare(store, m, source, windows, selected=None, *, lead_in_s=0.0, holds=None):
    """Persist versioned, private, single-take PCM inputs or replace a single passage."""
    if m.narration not in store.cfg.voices:
        raise ValueError("Choose a configured voice before preparing recordings")
    if store.cfg.voices[m.narration].provider != "recorded":
        raise ValueError("Choose a recorded narration profile")
    names = [s.id for s in m.segments]
    if not 0 <= lead_in_s <= 2 or (lead_in_s and selected and selected != names[0]):
        raise ValueError("Use a lead-in of 0 to 2 seconds on the first passage only")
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
        files = split_take(source, windows, Path(tmp), holds=holds)
        if lead_in_s:
            first, rate = sf.read(files[0])
            sf.write(
                files[0], np.r_[np.zeros(round(rate * lead_in_s)), first], rate, subtype="PCM_24"
            )
        if checksum(source) != sha:
            raise ValueError("Source changed during preparation")
        for i, (s, path) in enumerate(zip(segments, files, strict=True)):
            key = checksum(path)
            path.replace(folder / f"{key}.wav")
            current[s.id] = {
                "sha256": key,
                "source": sha,
                "text": digest(s.text),
                "windows": windows,
                "holds": holds or [],
                "hold_s": _hold_time(windows, holds or [], i, sf.info(source).samplerate),
                "lead_in_s": lead_in_s if s.id == names[0] else 0.0,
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
        self.holds = {}
        for index, s in enumerate(m.segments):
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
            self.holds[s.id] = d.get("hold_s")
            if self.holds[s.id] is None:
                # Older receipts copied the entire edit list onto each take.
                cuts = d.get("windows", [])
                self.holds[s.id] = _hold_time(
                    cuts, d.get("holds", []), index if cuts else 0, sf.info(path).samplerate
                )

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
