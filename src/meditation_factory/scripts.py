"""The editorial contract. A writer can suggest copy, never approve it."""

import re
import unicodedata
from itertools import groupby
from typing import Annotated, Literal, Protocol, Self, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)


def visible(value: str) -> str:
    if not any(
        c.isprintable() and not c.isspace() and unicodedata.category(c)[0] != "M" for c in value
    ):
        raise ValueError("Supply visible text")
    return value


Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]
Language = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$")]
Line = Annotated[str, StringConstraints(min_length=1), AfterValidator(visible)]


class EditorialModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True
    )


Stage = Literal[
    "arrival", "comfort", "practice", "deepening", "reflection", "integration", "return"
]
RestKind = Literal["conversation", "reflection", "breath", "body", "silence", "transition"]


class Rest(EditorialModel):
    """An opportunity to act, measured between heard words, including quiet clip edges."""

    stage: Stage
    kind: RestKind
    action: Line
    min_s: float = Field(ge=0)
    preferred_s: float = Field(gt=0)
    max_s: float = Field(gt=0)

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if not self.min_s <= self.preferred_s <= self.max_s:
            raise ValueError("Use min_s <= preferred_s <= max_s for a rest")
        return self


class Segment(EditorialModel):
    id: Slug
    text: Line
    direction: Line = "Conversational, leaving room for the listener."
    pause_s: float | None = Field(default=None, ge=0)
    pause_weight: float | None = Field(default=None, gt=0, le=120)
    pause_for: Literal["link", "cue", "practice", "listen", "finish"] | None = None
    rest: Rest | None = None
    trim_db: float = Field(default=0, ge=-6, le=0)

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        # A unity mix retains an existing script fingerprint. This is a mix
        # decision, never part of the prompt, identity or speech cache.
        fields = handler(self)
        if not self.trim_db:
            fields.pop("trim_db", None)
        return fields

    @model_validator(mode="after")
    def pause_mode(self) -> Self:
        if (
            sum(v is not None for v in (self.pause_weight, self.pause_s, self.pause_for, self.rest))
            > 1
        ):
            raise ValueError("Choose one of pause_s, pause_weight, pause_for or rest")
        return self


class Credits(EditorialModel):
    """Opt-in, public copy. Never infer a narrator credit from a private voice profile."""

    narrator: Line | None = None
    license: Line = "No onward licence specified"
    attribution: list[Line] = []


class Manifest(EditorialModel):
    id: Slug
    version: int = Field(default=1, ge=1)
    title: Line
    description: Line
    audience: Line
    objective: Line
    target_s: float = Field(gt=0)
    timing: Literal["target", "natural", "guided"] = "target"
    arrival_s: float = Field(default=0, ge=0, le=30)
    calibration_wpm: list[int] = Field(default=[85, 105], min_length=2, max_length=2)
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
    credits: Credits | None = None
    segments: list[Segment] = Field(min_length=1)

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        fields = handler(self)
        if self.credits is None:
            fields.pop("credits", None)
        if not self.arrival_s:
            fields.pop("arrival_s", None)
        return fields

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
        lo, hi = self.calibration_wpm
        if not 1 <= lo < hi <= 400:
            raise ValueError("Choose an increasing speech calibration range from 1 to 400 wpm")
        if self.arrival_s and self.timing != "guided":
            raise ValueError("Use guided timing for an authored arrival")
        if self.timing == "guided":
            if any(s.rest is None for s in self.segments):
                raise ValueError("Guided timing requires a rest after every passage")
            stages = tuple(k for k, _ in groupby(s.rest.stage for s in self.segments))
            if stages != get_args(Stage):
                raise ValueError("Guide the seven stages in order: " + ", ".join(get_args(Stage)))
        elif any(s.rest for s in self.segments):
            raise ValueError("Use guided timing with rest")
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
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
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
    "delaying support": (
        r"\b(?:wait|finish|complete|stay|keep (?:going|listening))\b.{0,48}"
        r"\bbefore\b.{0,36}\b(?:call\w*|contact\w*|reach\w* out|help|support|care|treatment)\b"
        r"|\b(?:help|support|treatment|the doctor|your medication|the ambulance) can wait\b"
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

    if manifest.language.lower().split("-")[0] == "en":
        # Check each sentence, so an earlier unrelated choice cannot excuse
        # a later order. Borderline wording always needs a human reading.
        for phrase in re.split(r"[.!?]+", " ".join(s.text for s in manifest.segments)):
            text = _normalise(phrase)
            if re.search(
                r"\b(?:(?:close|shut) (?:both )?(?:your|the) eyes|keep your eyes (?:closed|shut))\b",
                text,
            ) and not re.search(
                r"\b(?:if you (?:like|wish|want|prefer|d like)|if (?:it |that )?(?:feels|s) (?:comfortable|right)|you (?:can|may|might|could)|or (?:keep|leave) (?:them|your eyes) open|don t (?:have|need) to|no need to)\b",
                text,
            ):
                findings.append("Offer a genuine choice about closing the eyes")
                break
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
    credits = manifest.credits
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
                manifest.artwork or "",
                *(
                    (credits.narrator or "", credits.license, *credits.attribution)
                    if credits
                    else ()
                ),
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
