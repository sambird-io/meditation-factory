"""The editorial contract. A writer can suggest copy, never approve it."""

import re
import unicodedata
from typing import Annotated, Literal, Protocol, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]
Language = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$")]
Line = Annotated[str, StringConstraints(min_length=1)]


class EditorialModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True
    )


class Segment(EditorialModel):
    id: Slug
    text: Line
    direction: Line = "Conversational, leaving room for the listener."
    pause_s: float | None = Field(default=None, ge=0)
    pause_weight: float | None = Field(default=None, gt=0, le=120)
    pause_for: Literal["link", "cue", "practice", "listen", "finish"] | None = None

    @model_validator(mode="after")
    def pause_mode(self) -> Self:
        if sum(v is not None for v in (self.pause_weight, self.pause_s, self.pause_for)) > 1:
            raise ValueError("Choose one of pause_s, pause_weight or pause_for")
        return self


class Manifest(EditorialModel):
    id: Slug
    version: int = Field(default=1, ge=1)
    title: Line
    description: Line
    audience: Line
    objective: Line
    target_s: float = Field(gt=0)
    timing: Literal["target", "natural"] = "target"
    purpose: Literal["morning", "grounding", "reflective", "breathing", "sleep"] | None = None
    category: Line
    language: Language
    tags: list[Line] = []
    safety: list[Line] = []
    brief: Line
    prompt_version: Line = "manual"
    narration: Slug = "default"
    ambience: Slug = "quiet"
    opening: Line = "Start at speaking volume, with an easy first phrase."
    closing: Line = "Soften the last phrase without dropping the final word."
    artwork: Line | None = None
    segments: list[Segment] = Field(min_length=1)

    @field_validator("artwork")
    @classmethod
    def public_reference(cls, artwork: str | None) -> str | None:
        if artwork is not None and not re.fullmatch(
            r"(?:https://[a-zA-Z0-9.-]+/)?(?:[a-zA-Z0-9][a-zA-Z0-9._-]*/)*[a-zA-Z0-9][a-zA-Z0-9._-]*",
            artwork,
        ):
            raise ValueError(
                "Use a public catalogue path or HTTPS URL without credentials or query"
            )
        return artwork

    @model_validator(mode="after")
    def distinct_ids(self) -> Self:
        if self.timing != "natural" and any(s.pause_for for s in self.segments):
            raise ValueError("Use natural timing with pause_for")
        if len({s.id for s in self.segments}) != len(self.segments):
            raise ValueError("segment ids must be unique within a script")
        return self


class Editorial(EditorialModel):
    language: Language = "en-GB"
    audience: Line = "Adults"
    categories: list[Line] = []
    audiences: list[Line] = []
    forbidden: list[Line] = []
    required: list[Line] = []
    style: Line = "Conversational and warm. Leave room for a different experience."
    prompt: Line = "Offer a concrete sensory anchor and a choice of how to engage."
    prompt_version: Line = "local-1"
    narration: Slug = "default"
    ambience: Slug = "quiet"
    ambience_keywords: dict[Line, Slug] = {}
    # Ordered keyword -> copy. Private workspaces can supply their own language and style.
    passages: dict[Line, list[Line]] = {}


class DraftProvider(Protocol):
    def __call__(
        self,
        slug: str,
        brief: str,
        policy: Editorial,
        *,
        text: str | None = None,
        target_s: float | None = None,
    ) -> Manifest: ...


class ContentCheck(Protocol):
    def __call__(self, manifest: Manifest, policy: Editorial) -> list[str]: ...


def _normalise(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


# Conservative triage. Even a quotation or a negation can require an editor's attention.
_RISKS = {
    "medical claim or treatment substitution": (
        r"\b(?:cures?|(?:heals?|treats?|prevents?) (?:your |all )?(?:trauma|addiction|depression|anxiety|panic attacks|ptsd|disease|relapse)|"
        r"guarantee[ds]?|(?:replace\w*|substitute\w*|instead of|avoid|stop|skip|delay|quit|discontinue|"
        r"do(?:n t| not) (?:need|call|seek)|no (?:longer )?need (?:for|to))\b"
        r".{0,45}\b(?:care|medical|medici\w+|treatment|therapy|doctor|medication|"
        r"emergency|help|detox\w*|support|ambulance|999|911)|detox\w* (?:alone|at home|without supervision))\b"
    ),
    "potentially unsafe breathing": (
        r"\b(?:hold(?:ing)? (?:your |the |our )?breath|stop breathing|hyperventilat\w*|"
        r"breath retention|force (?:a |your |the )?breath|breathe (?:as )?(?:rapidly|fast)|"
        r"(?:inhale|breathe in) (?:deeply )?and hold|hold (?:it |the air )?for \w+ (?:seconds?|counts?))\b"
    ),
    "coercive instruction": r"\b(?:you must|ignore (?:your |the )?(?:pain|discomfort)|do not stop)\b",
}


def review(manifest: Manifest, policy: Editorial) -> list[str]:
    """Return blocking editorial findings. Never treat an empty result as approval."""
    findings = []
    if policy.language.casefold() != manifest.language.casefold():
        findings.append(f"language does not match {policy.language}")
    if policy.categories and manifest.category not in policy.categories:
        findings.append("category outside workspace taxonomy")
    if policy.audiences and manifest.audience not in policy.audiences:
        findings.append("audience outside workspace policy")

    seen = set()
    sentences = set()
    for segment in manifest.segments:
        line = _normalise(segment.text)
        if not line:
            findings.append(f"{segment.id}: no spoken words")
        if line in seen:
            findings.append(f"{segment.id}: repeated segment")
        seen.add(line)
        for phrase in re.split(r"[.!?]+", segment.text):
            sentence = _normalise(phrase)
            if sentence in sentences and len(sentence.split()) >= 5:
                findings.append(f"{segment.id}: repeated sentence")
            sentences.add(sentence)
        if re.search(r"<[^>]+>|\[[^\]]+\]", segment.text):
            findings.append(f"{segment.id}: move performance markup out of spoken text")

    spoken = _normalise(" ".join(s.text for s in manifest.segments))
    metadata = _normalise(
        " ".join(
            [
                manifest.title,
                manifest.description,
                manifest.objective,
                manifest.category,
                manifest.audience,
                *manifest.tags,
                *manifest.safety,
            ]
        )
    )
    combined = f" {metadata} {spoken} "
    for name, pattern in _RISKS.items():
        if re.search(pattern, combined):
            findings.append(name)
    for phrase in policy.forbidden:
        if f" {_normalise(phrase)} " in combined:
            findings.append(f"forbidden phrase: {phrase}")
    for phrase in policy.required:
        if f" {_normalise(phrase)} " not in f" {spoken} ":
            findings.append(f"missing required phrase: {phrase}")
    return findings


# The local writer chooses original copy. It never speaks untrusted brief text.
_OPEN = "Make yourself comfortable somewhere you can pause. Keep your eyes open if you like. You can leave the practice at any point."
_ANCHORS = {
    "morning": [
        "Let the day begin here, with the light where you are. See where it lands, or feel the air against your cheek.",
        "Perhaps a list of things to do has already started to form. Pick out just the first small thing.",
        "Imagine the very first movement it calls for. Reaching for a cup, perhaps. Or putting a foot on the floor.",
        "Leave the rest of the list where it is for a while. Come back to the light.",
    ],
    "evening": [
        "Choose one ordinary moment from the day. A door opening, perhaps, or the feel of a familiar cup.",
        "Let one detail come into focus. If you'd prefer to stay here, there's the weight of the fabric against your skin.",
        "The day may have left a few loose ends. See if one of them can wait until tomorrow.",
        "Feel the surface beneath you again. How much of your weight can you let it take?",
    ],
    "overwhelm": [
        "Choose a single thing nearby. Something small enough to take in at a glance or to feel in your hand.",
        "Find the edge of it. Follow that edge until it turns a corner or curves away.",
        "If something pressing takes your attention, you can choose to deal with it, or pick up the line again.",
        "Take in the space around the object now. Notice where it meets the rest of the room.",
    ],
    "ground": [
        "Find a point of contact. Your feet on the floor, perhaps, or one hand resting on the other.",
        "Where is the pressure strongest? Let your attention rest there for a moment.",
        "Try a tiny shift of weight, if that's comfortable. See what changes at that point of contact.",
        "Let the movement settle. You can return to this feeling whenever you choose.",
    ],
}
_EXTRA = [
    "Somewhere nearby there may be a steady sound. Listen for the slight changes in it.",
    "Let another sound come and go. What can you hear in the space it leaves behind?",
    "Now try listening to the whole room at once. Include the quieter sounds at the edges.",
    "As you sit here, notice where your hands have settled. Give them a little more room if that feels good.",
    "If it's comfortable, bring a finger and thumb together. Explore the texture of one fingertip against the other.",
    "Allow the fingers to part again. Notice how long the impression of that touch stays with you.",
    "There may be a place where the air feels cooler on your skin. Spend a little time with that sensation.",
    "Let your breathing carry on at its own pace. If you like, follow one breath. Or stay with the air on your skin.",
    "A thought might carry you quite a distance. When you notice, pick up a familiar sound nearby.",
    "Choose the point of contact or the sound you found easiest to follow. I'll leave you a little time with it.",
]
_CLOSE = "When you're ready, take in your surroundings again. Choose one small movement to carry you into what comes next."


def _duration(brief: str) -> float | None:
    numbers = dict(
        zip(
            [
                "one",
                "two",
                "three",
                "four",
                "five",
                "six",
                "seven",
                "eight",
                "nine",
                "ten",
                "eleven",
                "twelve",
                "thirteen",
                "fourteen",
                "fifteen",
                "sixteen",
                "seventeen",
                "eighteen",
                "nineteen",
                "twenty",
            ],
            range(1, 21),
            strict=True,
        )
    )
    for tens, base in (("twenty", 20), ("thirty", 30), ("forty", 40), ("fifty", 50)):
        numbers[tens] = base
        for unit, n in list(numbers.items())[:9]:
            numbers[f"{tens} {unit}"] = base + n
    brief = brief.replace("-", " ")
    match = re.search(rf"\b(\d+(?:\.\d+)?|{'|'.join(numbers)})[ -]?(?:minutes?|mins?|m)\b", brief)
    if not match:
        return None
    value = match.group(1)
    return 60 * float(numbers.get(value, value))


def draft(
    slug: str,
    brief: str,
    policy: Editorial,
    *,
    text: str | None = None,
    target_s: float | None = None,
) -> Manifest:
    """Import paragraphs or prepare an editable local first pass."""
    request = brief.casefold()
    requested = _duration(request) if target_s is None else target_s
    duration = 180.0 if requested is None else requested
    if text is not None:
        if not text.strip():
            raise ValueError("script is empty")
        lines = re.split(r"\n\s*\n", text.strip())
    elif policy.passages:
        lines = next((v for k, v in policy.passages.items() if k.casefold() in request), [])
        if not lines:
            raise ValueError("brief did not match any workspace passage")
    else:
        if policy.language.split("-")[0].casefold() != "en":
            raise ValueError("provide translated passages or import a script for this language")
        key = next((k for k in _ANCHORS if k in request), "ground")
        if re.search(r"\b(?:sleep|bedtime|night)\b", request) and key == "ground":
            key = "evening"
        # Add material for longer sits, reserving space for practice between prompts.
        copy = _ANCHORS[key] + _EXTRA
        lines = [_OPEN, *copy[: max(1, min(len(copy), round(duration / 42)))], _CLOSE]

    category = next((c for c in policy.categories if c.casefold() in request), None)
    audience = next((a for a in policy.audiences if a.casefold() in request), policy.audience)
    return Manifest(
        id=slug,
        title=slug.replace("-", " ").replace("_", " ").title(),
        brief=brief,
        description="A guided practice with space between prompts.",
        objective=policy.prompt if text is None else "Follow the creator's guided practice.",
        category=category or (policy.categories or ["Meditation"])[0],
        audience=audience,
        language=policy.language,
        target_s=duration,
        timing="natural" if requested is None else "target",
        prompt_version=policy.prompt_version if text is None else "import",
        narration=policy.narration,
        ambience=next(
            (
                profile
                for keyword, profile in policy.ambience_keywords.items()
                if keyword.casefold() in request
            ),
            policy.ambience,
        ),
        safety=["Pause or stop if uncomfortable. Practise only where it is safe to rest."]
        if policy.language.casefold().startswith("en")
        else [],
        segments=[
            Segment(id=f"s{i:02}", text=line, direction=policy.style)
            for i, line in enumerate(lines, 1)
        ],
    )
