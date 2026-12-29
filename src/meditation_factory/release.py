"""Build-bound human listening, editorial, safeguarding and commercial evidence.

This is a local accountability record, not identity authentication or legal advice.
Never infer consent from successful rendering, a paid request or a file label.
"""

from __future__ import annotations

import unicodedata
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .workspace import digest

WEIGHTS = {
    "Human vocal realism": 20,
    "Pacing, breathing and silence": 20,
    "Emotional presence and authenticity": 15,
    "Script quality and depth": 15,
    "Audio engineering and mastering": 10,
    "Sound design": 10,
    "Overall listener experience": 10,
}
MINIMUM = Decimal(9)
TARGET = Decimal("9.5")


def visible(value: str) -> str:
    if not any(c.isprintable() and not c.isspace() for c in value):
        raise ValueError("Supply visible text")
    return value


Note = Annotated[str, Field(min_length=1), AfterValidator(visible)]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True
    )


def person(name: str) -> str:
    normal = unicodedata.normalize("NFKC", name).casefold()
    visible = "".join(c for c in normal if unicodedata.category(c) != "Cf")
    return " ".join(visible.split())


def independent(*names: str) -> None:
    people = {person(n) for n in names}
    if "" in people or len(people) != len(names):
        raise ValueError("Requires a separate editor, independent human listener and approver")


class Rating(Strict):
    score: float = Field(ge=0, le=10)
    evidence: Note


class Listening(Strict):
    dimensions: dict[str, Rating]
    independent_human: bool
    followed_practice: bool
    playback: Note
    would_return: bool
    return_reason: Note

    def weighted(self) -> Decimal:
        if self.dimensions.keys() != WEIGHTS.keys():
            raise ValueError("Provide all seven listening scores with evidence")
        return sum(Decimal(str(self.dimensions[d].score)) * w for d, w in WEIGHTS.items()) / 100

    def check(self) -> None:
        score = self.weighted()
        if not (self.independent_human and self.followed_practice and self.would_return):
            raise ValueError("Independent human practice and positive return decision required")
        if score < TARGET or min(d.score for d in self.dimensions.values()) < MINIMUM:
            raise ValueError(
                f"Requires every dimension ≥9 and weighted score ≥9.5, received {score}"
            )


class Check(Strict):
    by: Note
    evidence: Note
    verified_on: Note

    def verify(self, today: date) -> None:
        if date.fromisoformat(self.verified_on) > today:
            raise ValueError("Evidence date cannot be in the future")


class Permission(Check):
    fingerprint: Note
    commercial: bool
    scope: Note
    valid_through: Note

    def valid(self, today: date) -> None:
        self.verify(today)
        if not self.commercial:
            raise ValueError("Every asset requires commercial clearance")
        if self.valid_through != "perpetual" and date.fromisoformat(self.valid_through) < today:
            raise ValueError("Expired asset clearance")


class Clearance(Strict):
    build: Note
    revision: Note
    sheet_sha256: Note
    no_critical_defects: bool
    editorial: Check
    safeguarding: Check
    assets: dict[str, Permission]


def synthetic(inputs):
    """A WAV alone says nothing about the origin of a performance."""
    profile = inputs["workspace"]["voices"][inputs["manifest"]["narration"]]
    if not profile.get("human_performance", False):
        return True
    if (
        profile["human_performance"] is not True
        or profile.get("provider") != "recorded"
        or not inputs.get("recordings")
        or not profile.get("rights", "").strip()
    ):
        raise ValueError("Human disclosure requires documented recorded performances")
    return False


def permissions(inputs, state):
    """A group receipt for one voice covers exactly these takes, across all segments."""
    m = inputs["manifest"]
    workspace = inputs["workspace"]
    profile = workspace["voices"][m["narration"]]
    expected = {s["id"] for s in m["segments"]}
    if state["sources"].keys() != expected:
        raise ValueError("Missing performance receipts")
    rights = {
        "script": digest(m),
        "voice": digest([inputs["voice"], profile, inputs.get("recordings"), state["sources"]]),
        "delivery": state["hashes"]["mobile.mp3"],
    }
    if m.get("artwork"):
        # The public reference is carried in the catalogue. No external fetch.
        rights["artwork"] = digest(m["artwork"])
    for i, layer in enumerate(workspace["beds"][m["ambience"]], start=1):
        key = layer.get("path")
        rights[f"layer-{i}-{layer['kind']}"] = digest(
            [layer, inputs["assets"][key] if key else None]
        )
    return rights


def template(inputs, state):
    check = {"by": "", "evidence": "", "verified_on": ""}
    return {
        "build": state["build"],
        "revision": digest(inputs),
        "sheet_sha256": state["hashes"]["sheet.json"],
        "no_critical_defects": False,
        "editorial": dict(check),
        "safeguarding": dict(check),
        "assets": {
            name: {
                **check,
                "fingerprint": key,
                "commercial": False,
                "scope": "",
                "valid_through": "",
            }
            for name, key in permissions(inputs, state).items()
        },
    }


def validate(document, inputs, state, approver):
    independent(state["editor"], state["listener"], approver)
    profile = inputs["workspace"]["voices"][inputs["manifest"]["narration"]]
    synthetic(inputs)
    if profile.get("commercial_use") is not True or not profile.get("rights", "").strip():
        raise ValueError("Private voice profile. Verify commercial use and rights before release")
    if not document:
        raise ValueError("Supply a completed clearance file for this build")
    c = Clearance.model_validate(document)
    # Someone other than the initial script reviewer can check the final wording.
    # Both editorial checks must remain independent of listening and approval.
    independent(c.editorial.by, state["listener"], approver)
    if (
        c.revision != digest(inputs)
        or c.build != state["build"]
        or c.sheet_sha256 != state["hashes"]["sheet.json"]
        or {key: item.fingerprint for key, item in c.assets.items()} != permissions(inputs, state)
    ):
        raise ValueError("Clearance does not cover this exact build, worksheet and assets")
    if not c.no_critical_defects:
        raise ValueError("Resolve all critical defects before approval")
    today = datetime.now(UTC).date()
    c.editorial.verify(today)
    c.safeguarding.verify(today)
    for item in c.assets.values():
        item.valid(today)
    return c.model_dump()
