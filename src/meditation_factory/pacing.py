"""Silence belongs to the timeline. Never resample or stretch words to fit a target."""

import re
from dataclasses import asdict, dataclass

import numpy as np
import soundfile as sf

from .scripts import Manifest
from .voices import Profile


@dataclass(frozen=True)
class Pace:
    cue: float
    practice: float
    finish: float
    longest: float
    low_wpm: int
    high_wpm: int


# Editorial starting points, not clinical limits. Rates include short phrase pauses.
PRESETS = {
    "morning": Pace(2, 5, 4, 8, 115, 185),
    "grounding": Pace(2.5, 6, 5, 10, 105, 180),
    "reflective": Pace(3, 9, 6, 16, 95, 175),
    "breathing": Pace(2, 7, 5, 13, 100, 180),
    "sleep": Pace(4, 12, 10, 22, 80, 165),
}


def purpose(m: Manifest) -> str:
    if m.purpose:
        return m.purpose
    for text in (m.category, m.brief):
        for name, pattern in [
            ("sleep", r"sleep|bedtime|night"),
            ("morning", r"morning|waking"),
            ("grounding", r"grounding|ground|reset"),
            ("breathing", r"breathing|breath"),
            ("reflective", r"reflective|reflection"),
        ]:
            if re.search(r"\b(" + pattern + r")\b", text.casefold()):
                return name
    return "reflective"


def plan(m: Manifest, profile: Profile, spoken: float, padding=None) -> list[float]:
    p = PRESETS[purpose(m)]
    weights = []
    for i, s in enumerate(m.segments):
        if s.pause_s is not None:
            weights.append(0.0)
        elif s.pause_weight is not None:
            weights.append(s.pause_weight)
        elif i == len(m.segments) - 1:
            weights.append(profile.paragraph_s)
        elif len(s.text.split()) < 8:
            weights.append(profile.sentence_s)
        else:
            weights.append(profile.reflective_s)
    total = sum(weights)
    available = max(0, m.target_s - spoken - sum(s.pause_s or 0 for s in m.segments))
    pauses = []
    for i, (s, w) in enumerate(zip(m.segments, weights, strict=True)):
        if s.pause_s is not None:
            pauses.append(s.pause_s)
        elif m.timing == "target":
            pauses.append(available * w / total if total else 0.0)
        else:
            # Natural mode bounds individual rests. Do not fill spare time.
            if s.pause_for:
                gap = {
                    "link": p.cue / 2,
                    "cue": p.cue,
                    "practice": p.practice,
                    "listen": p.longest,
                    "finish": p.finish,
                }[s.pause_for]
            elif i == len(weights) - 1:
                gap = p.finish
            elif s.pause_weight is not None:
                gap = p.practice * w / profile.reflective_s
            else:
                gap = p.cue if len(s.text.split()) < 8 else p.practice
            pauses.append(max(0.0, min(gap, p.longest) - (padding[i] if padding else 0.0)))
    return pauses


def padding_for(clips):
    edges = []
    for clip in clips:
        x, r = sf.read(clip, dtype="float32")
        n = r // 50
        if x.ndim != 1 or len(x) < n:
            raise ValueError("Expected a mono narration clip")
        power = np.mean(x[: len(x) // n * n].reshape(-1, n) ** 2, axis=1)
        active = np.flatnonzero(power > power.max() * 0.0004)
        if not len(active):
            raise ValueError("Silent narration")
        edges.append((float(active[0] * n / r), float((len(x) - (active[-1] + 1) * n) / r)))
    return [
        tail + following[0]
        for (_, tail), following in zip(edges, edges[1:] + [(0, 0)], strict=True)
    ]


def brisk(words, seconds, guide):
    # Very short prompts and small timing errors are poor evidence of haste.
    return words >= 7 and 0 < seconds < 60 * words / (guide.high_wpm * 1.1)


def summary(m, report):
    name = purpose(m)
    p = PRESETS[name]
    words = sum(len(s.text.split()) for s in m.segments)
    frames = report.get("speech_frames", [])
    gaps = report.get("transitions", [])
    duration = report["duration_s"]
    result = {
        "purpose": name,
        "timing": m.timing,
        "guide": asdict(p),
        "programme_wpm": round(60 * words / max(duration, 0.001), 1),
        "cues": [],
        "passages": [],
    }
    if len(frames) != len(m.segments) or len(report.get("takes", [])) != len(frames):
        result["cues"].append("Missing clip boundaries. Check timing throughout.")
        return result
    seconds = 0
    previous = None
    english = m.language.lower().startswith("en")
    for s, (a, e), take in zip(m.segments, frames, report["takes"], strict=True):
        start = a / report["rate"] + take["lead_s"]
        end = e / report["rate"] - take["tail_s"]
        span = end - start
        seconds += span
        gap = round(start - previous, 3) if previous is not None else None
        count = len(s.text.split())
        wpm = round(60 * count / span, 1) if span > 0 else None
        notes = []
        # Include the tail and lead of the recordings. Allow one 40 ms
        # analysis frame at either edge of a planned practice pause.
        if gap is not None and gap >= p.practice - 0.08:
            notes.append(f"Check warmth and pace on return after {gap:g} s of space")
        if english and brisk(count, span, p):
            notes.append(f"Check brisk passage ({wpm:g} wpm)")
        if span <= 0:
            notes.append("Check unreliable speech boundaries")
        result["passages"].append(
            {
                "segment": s.id,
                "at_s": round(start, 3),
                "end_s": round(end, 3),
                "gap_s": gap,
                "wpm": wpm,
                "listen_for": notes,
                "replay_from_s": round(max(0, previous - 2 if previous is not None else 0), 3),
            }
        )
        previous = end
    rate = 60 * words / max(seconds, 0.001)
    result.update(
        phrase_wpm=round(rate, 1),
        phrase_s=round(seconds, 2),
        inserted_s=round(sum(report["pauses_s"]), 2),
    )
    if english and not p.low_wpm <= rate <= p.high_wpm:
        result["cues"].append("Listen for rushed or drawn-out phrases")
    for join in gaps:
        if join["gap_s"] > p.longest + 0.2:
            result["cues"].append(f"Long pause before segment {join['segment']}")
    if report["pauses_s"][-1] > p.longest:
        result["cues"].append("Check long ending")
    return result
