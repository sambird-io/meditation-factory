"""Small authoring format for guided scripts. No provider calls or credentials."""

from __future__ import annotations

import soundfile as sf

from . import pacing
from .scripts import Editorial, Manifest, Rest, Segment, review

# Editorial starting points, not physiological rules. Bounds explicitly written
# by the author below take precedence over the proportions.
DEFAULTS = {
    "conversation": (1.2, 0.74, 1.2),
    "transition": (2.2, 0.71, 1.33),
    "body": (5.5, 0.73, 1.36),
    "reflection": (4.5, 0.72, 1.4),
    "breath": (9.0, 0.83, 1.36),
    "silence": (14, 0.78, 1.45),
}
DIRECTION = {
    "arrival": "Address one listener in your usual voice.",
    "comfort": "Offer a real choice, without emphasis or pressure.",
    "practice": "Take an interest in the detail as you speak.",
    "deepening": "Keep each invitation connected and clear.",
    "reflection": "Rejoin the listener quietly without whispering.",
    "integration": "Reconnect the practice to an ordinary moment.",
    "return": "Leave time for the last words. Keep them audible.",
}


def _passage(row: str, stage: str) -> Segment:
    spec, action, text, *notes = (part.strip() for part in row.split("|"))
    name, kind, preferred, *limits = spec.split()
    if stage not in DIRECTION or kind not in DEFAULTS or len(notes) > 1:
        raise ValueError("Check stage, pause type and number of columns")
    trim = (
        float(limits.pop().removeprefix("trim="))
        if limits and limits[-1].startswith("trim=")
        else 0.0
    )
    pref = float(preferred)
    floor, lo, hi = DEFAULTS[kind]
    low, high = (
        map(float, limits) if limits else (round(max(floor, pref * lo), 2), round(pref * hi, 2))
    )
    if low < floor:
        raise ValueError(f"Allow at least {floor:g} seconds for {kind}")
    return Segment(
        id=name,
        text=text,
        trim_db=trim,
        direction=notes[0] if notes else DIRECTION[stage],
        rest=Rest(stage=stage, kind=kind, action=action, min_s=low, preferred_s=pref, max_s=high),
    )


def parse(slug: str, content: str, policy: Editorial, *, voice=None, bed=None) -> Manifest:
    """Import the five-line header, stage headings, optional safety notes and cue rows."""
    title, meta, brief, description, objective, *rows = content.strip().splitlines()
    seconds, purpose = meta.split()
    safety = []
    stage = ""
    segments = []
    for n, row in enumerate(rows, 6):
        line = row.strip()
        if not line:
            continue
        if line.startswith("@safety "):
            safety.append(line[8:].strip())
        elif line.startswith("# "):
            stage = line[2:].strip()
            if stage not in DIRECTION:
                raise ValueError(f"Line {n}: unknown stage")
        else:
            try:
                segments.append(_passage(line, stage))
            except ValueError as exc:
                raise ValueError(f"Line {n}: {exc}") from exc
    if not segments:
        raise ValueError("Supply spoken passages")
    return Manifest(
        id=slug,
        title=title,
        brief=brief,
        description=description,
        objective=objective,
        target_s=float(seconds),
        timing="guided",
        purpose=purpose,
        audience=policy.audience,
        category=next(
            (x for x in policy.categories if x.casefold() in brief.casefold()),
            (policy.categories or [purpose.title()])[0],
        ),
        language=policy.language,
        tags=[purpose],
        safety=safety,
        narration=voice or policy.narration,
        ambience=bed or policy.ambience,
        opening=segments[0].direction,
        closing=segments[-1].direction,
        segments=segments,
        prompt_version="score-1",
    )


def performance_issues(m: Manifest, cfg, spoken, root=None) -> list[str]:
    """Apply the same checks at script import, planning and production."""
    profile = cfg.voices[m.narration]
    findings = []
    layers = cfg.beds[m.ambience]
    if any(layer.kind == "stem" for layer in layers) and (
        m.timing != "guided" or any(layer.kind != "stem" for layer in layers)
    ):
        findings.append("Use a dedicated stem bed with guided timing")
    for layer in layers:
        duration = None
        if root is not None and layer.path:
            info = sf.info(layer.asset(root))
            duration = info.duration
            if layer.kind == "stem" and (
                info.format not in ("WAV", "WAVEX")
                or info.channels != 2
                or info.samplerate != cfg.mastering.rate
                or info.frames != round(m.target_s * cfg.mastering.rate)
            ):
                findings.append("Expected a full-duration stereo WAV stem at the session rate")
        if any(
            item.after_segment > len(m.segments)
            or (duration is not None and item.start_s + item.duration_s > duration)
            for item in layer.placements
        ):
            findings.append("Ambience placement outside source or script")
    if profile.provider == "recorded" and (profile.pronunciation or profile.dictionaries):
        findings.append("Apply pronunciation rules before importing a recorded take")
    if profile.pronunciation:
        pronounced = m.model_copy(
            update={
                "segments": [
                    segment.model_copy(update={"text": text})
                    for segment, text in zip(m.segments, spoken, strict=True)
                ]
            }
        )
        findings.extend(review(pronounced, cfg.editorial))
    return findings


def preflight(m: Manifest, cfg, root=None) -> dict:
    """Make timing pressure visible early, even when recordings do not yet exist."""
    issues = review(m, cfg.editorial)
    if m.narration not in cfg.voices or m.ambience not in cfg.beds:
        raise ValueError("Choose a configured voice and soundscape")
    profile = cfg.voices[m.narration]
    lines = [profile.spoken(s.text) for s in m.segments]
    issues.extend(performance_issues(m, cfg, lines, root))
    words = sum(len(x.split()) for x in lines)
    spoken = 60 * words / profile.wpm
    data = {
        "timing": m.timing,
        "issues": issues,
        "estimated": True,
        "advisories": [
            f"{s.id}: check opportunity for {s.rest.kind} against the score minimum"
            for s in m.segments
            if s.rest and s.rest.min_s < DEFAULTS[s.rest.kind][0]
        ],
        "words": words,
        "characters": sum(map(len, lines)),
        "estimated_speech_s": round(spoken, 2),
        "target_s": m.target_s,
        "cues": [],
    }
    if m.timing == "guided":
        fixed = spoken + m.arrival_s
        data["estimated_minimum_s"] = round(fixed + sum(s.rest.min_s for s in m.segments), 2)
        data["estimated_maximum_s"] = round(fixed + sum(s.rest.max_s for s in m.segments), 2)
        if m.arrival_s:
            data["arrival_s"] = m.arrival_s
    try:
        pauses = pacing.plan(m, profile, spoken, rate=cfg.mastering.rate)
    except ValueError as exc:
        issues.append(str(exc))
        return data
    data["estimated_duration_s"] = round(m.arrival_s + spoken + sum(pauses), 3)
    if m.timing == "target" and abs(spoken + sum(pauses) - m.target_s) > cfg.tolerance_s:
        issues.append("Target and estimated duration differ. Review the script and rests")
    for segment, gap, line in zip(m.segments, pauses, lines, strict=True):
        cue = {
            "id": segment.id,
            "text": line,
            "direction": segment.direction,
            "trim_db": segment.trim_db,
            "estimated_gap_s": round(gap, 3),
        }
        if segment.rest:
            cue["rest"] = segment.rest.model_dump()
        data["cues"].append(cue)
    return data
