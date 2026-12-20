"""Evidence from the delivery file and a separate contract for the human decision."""

from __future__ import annotations

import difflib
import re
import unicodedata
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field

from .continuity import estimate_pitch
from .workspace import digest

DIMENSIONS = (
    "pronunciation",
    "British or requested accent",
    "cadence and emphasis",
    "warmth and reassurance",
    "naturalness",
    "voice consistency",
    "breaths",
    "pace and silence",
    "ambience",
    "transitions",
    "audio integrity",
    "immersion",
)
NOTE = Annotated[str, Field(min_length=1)]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True
    )


class Word(Strict):
    text: NOTE
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    confidence: float | None = Field(default=None, ge=0, le=1)


class Evidence(Strict):
    audio_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    recogniser: NOTE
    words: list[Word] = Field(min_length=1)


class Assessment(Strict):
    sheet: NOTE
    reviewed_by: NOTE
    whole_session: bool
    heard_in_context: bool
    unresolved: list[str]
    scores: dict[str, Annotated[int, Field(ge=1, le=5)]]
    decisions: dict[str, Literal["heard as scripted", "acceptable", "needs correction"]]
    reasons: dict[str, NOTE]


def validate_review(data, sheet, reviewer):
    review = Assessment.model_validate(data)
    if review.sheet != digest(sheet) or reviewer != review.reviewed_by:
        raise ValueError("Wrong recording, sheet or reviewer")
    if not review.whole_session or not review.heard_in_context or review.unresolved:
        raise ValueError("Whole-session listening and resolution of every concern required")
    if set(review.scores) != set(DIMENSIONS) or min(review.scores.values()) < 4:
        raise ValueError("Every listening dimension must score at least 4/5")
    expected = {w["id"]: "heard as scripted" for w in sheet["words"]}
    expected.update({c["id"]: "acceptable" for c in sheet["cues"]})
    if review.decisions != expected:
        raise ValueError("Review every word and cue. Resolve or repair all findings")
    flagged = {w["id"] for w in sheet["words"] if w["flags"]}
    flagged.update(c["id"] for c in sheet["cues"])
    if not flagged <= review.reasons.keys() or not review.reasons.keys() <= expected.keys():
        raise ValueError("Provide a listening reason for each flag and cue")
    return review.model_dump()


def tokens(s):
    return re.findall(
        r"[^\W_]+(?:'[^\W_]+)*", unicodedata.normalize("NFKC", s).replace("’", "'").casefold()
    )


def _pairs(expected, observed):
    matcher = difflib.SequenceMatcher(None, expected, observed, autojunk=False)
    for code, i, j, a, b in matcher.get_opcodes():
        for offset in range(max(j - i, b - a)):
            ref = i + offset if i + offset < j else None
            hyp = a + offset if a + offset < b else None
            yield ref, hyp, code


def _evidence(data, sha, duration):
    evidence = Evidence.model_validate(data)
    if evidence.audio_sha256 != sha:
        raise ValueError("Transcription belongs to different audio")
    observed = []
    last = 0.0
    for w in evidence.words:
        if w.start < last or w.end < w.start or w.end > duration + 0.08:
            raise ValueError("Word times outside the delivery file or out of order")
        last = w.start
        for term in tokens(w.text):
            observed.append((term, w))
    if not observed:
        raise ValueError("No recognisable words")
    return evidence, observed


def _interval(voice, start, end):
    """Analyse the narration stem between aligned words, excluding ambience."""
    if voice is None or end - start < 0.5:
        return None
    r = voice.samplerate
    voice.seek(min(len(voice), round((start + 0.20) * r)))
    x = voice.read(min(3 * r, round((end - start - 0.4) * r)), dtype="float32")
    if len(x) < r // 25:
        return None
    n = r // 25
    power = np.mean(x[: len(x) // n * n].reshape(-1, n) ** 2, axis=1)
    return round(float(10 * np.log10(max(float(power.max()), 1e-12))), 1)


def _prosody(voice, words):
    """Triage emphasis, never grade a vowel. Low-confidence times remain manual."""
    rate = voice.samplerate
    n = rate // 25
    for row in words:
        if row["end_s"] is None:
            continue
        length = min(2 * rate, round(rate * (row["end_s"] - row["at_s"])))
        if length < 2 * n:
            continue
        voice.seek(min(len(voice), round(row["at_s"] * rate)))
        x = voice.read(length, dtype="float32")
        if len(x) < 2 * n:
            continue
        frames = x[: len(x) // n * n].reshape(-1, n)
        power = np.mean(frames**2, axis=1)
        row["peak_frame_db"] = round(10 * float(np.log10(max(float(power.max()), 1e-12))), 1)
        strong = frames[power > max(1e-7, 0.04 * power.max())]
        row["pitch_hz"] = estimate_pitch(strong, rate) if len(strong) >= 6 else None
    # Local comparison lets a narrator gently soften towards the close.
    for i, row in enumerate(words):
        around = words[max(0, i - 8) : i + 9]
        for key, label, low, high in [
            ("peak_frame_db", "word level or alignment", -13, 8),
            ("pitch_hz", "intonation and stress", -6, 6),
        ]:
            values = [w[key] for w in around if w.get(key) and w is not row]
            if len(values) < 4 or row.get(key) is None:
                continue
            centre = float(np.median(values))
            delta = 12 * np.log2(row[key] / centre) if key == "pitch_hz" else row[key] - centre
            if delta < low or delta > high:
                row["flags"].append("Check " + label)


def assess(m, profile, report, evidence, sha, build, watch=None, voice_path: Path | None = None):
    """Reconcile against editorial text, never the provider prompt or alias."""
    ev, heard = _evidence(evidence, sha, report["duration_s"])
    expected = [(i, term) for i, s in enumerate(m.segments) for term in tokens(s.text)]
    if not expected:
        raise ValueError("Script has no comparable words")
    words = []
    cues = []

    def cue(at, segment, reason):
        cues.append(
            {"id": f"c{len(cues) + 1}", "at_s": round(at, 3), "segment": segment, "reason": reason}
        )

    rules = {}
    if m.language.casefold() == "en-gb":
        rules["open"] = "Check the vowel, initial stress and soft second syllable in context."
    for term, note in [*profile.watch_words.items(), *(watch or {}).items()]:
        for token in tokens(term):
            rules[token] = " ".join(
                filter(None, [rules.get(token), note or "Known pronunciation risk"])
            )
    for term in profile.pronunciation:
        for token in tokens(term):
            rules.setdefault(token, "Verify this alias against the original wording")
    segments = m.segments
    spans = report.get("speech_frames", [])
    if len(spans) != len(segments):
        spans = []
        cue(0, None, "Missing segment times. Check the entire script against playback.")
    previous = 0.0
    last_index = 0
    for ref, hyp, _ in _pairs([t for _, t in expected], [t for t, _ in heard]):
        w = heard[hyp][1] if hyp is not None else None
        if ref is None:
            i = expected[last_index][0]
            cue(w.start, segments[i].id, f"Extra or repeated word detected: {heard[hyp][0]}")
            continue
        last_index = ref
        i, term = expected[ref]
        start = spans[i][0] / report["rate"] if spans else 0.0
        end = spans[i][1] / report["rate"] if spans else report["duration_s"]
        actual = heard[hyp][0] if w else None
        flags = []
        if term in rules:
            flags.append(rules[term])
        if actual != term:
            flags.append("Possible omission" if not w else "Different word recognised")
        if not w or w.confidence is None or w.confidence < 0.85:
            flags.append("Uncertain recognition")
        if w:
            if w.start < start - 0.35 or w.end > end + 0.35:
                flags.append("Outside expected passage")
            if w.start < previous - 0.03 or w.end - w.start < 0.04:
                flags.append("Unreliable word boundary")
            if w.end - w.start > max(0.72, 0.125 * len(term)):
                flags.append("Check length and stress")
            previous = w.end
        words.append(
            {
                "id": f"w{ref + 1}",
                "segment": segments[i].id,
                "word": term,
                "at_s": w.start if w else max(previous, start),
                "end_s": w.end if w else None,
                "heard": actual,
                "confidence": w.confidence if w else None,
                "flags": flags,
            }
        )
    for t in report.get("transitions", []):
        if t["listen_for"]:
            cue(t["at_s"], segments[t["segment"] - 1].id, ", ".join(t["listen_for"]))
    for note in report.get("pacing", {}).get("cues", []):
        cue(0, None, note)
    for issue in report.get("acoustic_cues", []):
        cue(issue["at_s"], None, issue["reason"])
    voice = sf.SoundFile(voice_path) if voice_path else None
    try:
        if voice is not None:
            _prosody(voice, words)
        boundaries = set()
        n = 0
        for segment in segments:
            for part in re.split(r"(?<=[.!?])\s+", segment.text):
                n += len(tokens(part))
                boundaries.add(f"w{n}")
        for prev, row in pairwise(words):
            sid = prev["segment"]
            if sid != row["segment"] or prev["end_s"] is None or row["end_s"] is None:
                continue
            gap = row["at_s"] - prev["end_s"]
            if gap < 0.35:
                continue
            boundary = prev["id"] in boundaries
            if gap > (2.5 if boundary else 0.9):
                cue(prev["end_s"], sid, f"Check {gap:.2f} s pause before {row['word']}")
            db = _interval(voice, prev["end_s"], row["at_s"])
            if db is not None and db > -35:
                cue(
                    prev["end_s"],
                    sid,
                    f"Check breath, noise or timestamp before {row['word']} ({db} dBFS)",
                )
    finally:
        if voice is not None:
            voice.close()
    count = sum(w["word"] == w["heard"] for w in words)
    return {
        "version": 1,
        "build": build,
        "audio_sha256": sha,
        "evidence": digest(evidence),
        "recogniser": ev.recogniser,
        "language": m.language,
        "narration": m.narration,
        "script": {s.id: s.text for s in m.segments},
        "words": words,
        "cues": cues,
        "summary": {
            "expected": len(words),
            "matched": count,
            "flagged_words": sum(bool(w["flags"]) for w in words),
            "recognised": len(heard),
            "cues": len(cues),
        },
        "pacing": report.get("pacing", {}),
        "review_required": True,
    }
