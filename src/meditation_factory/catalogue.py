"""Public catalogue v1. Only approved public fields cross the workspace boundary."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import release
from .scripts import Credits, Language, Line, Manifest, Slug
from .workspace import checksum, digest, read

ASSETS = ("mobile.mp3", "transcript.txt")


class Public(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Asset(Public):
    path: Line
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


class Narrator(Public):
    credit: Line | None
    kind: Literal["synthetic", "human", "timing-tone"]
    language: Language


class Licensing(Public):
    notice: Line
    attribution: list[Line]
    valid_through: Line | None


class Provenance(Public):
    engine_version: Line
    build: str = Field(pattern="^[a-f0-9]{32}$")
    source: Literal["synthesis", "recording", "mock"]


class Accessibility(Public):
    transcript: bool
    synthetic_voice: bool


class Item(Public):
    id: Slug
    version: int = Field(ge=1)
    title: Line
    description: Line
    language: Language
    category: Line
    audience: Line
    tags: list[Line]
    safety: list[Line]
    artwork: Line | None
    duration_s: float = Field(gt=0)
    status: Literal["sandbox", "published"]
    approval: Literal["test_only", "approved"]
    narrator: Narrator
    licensing: Licensing
    provenance: Provenance
    accessibility: Accessibility
    assets: dict[Literal["mobile.mp3", "transcript.txt"], Asset]


class Catalogue(Public):
    schema_version: Literal[1]
    items: list[Item]


def make_item(inputs, state, out: Path, sandbox: bool) -> dict:
    """Derive every public field from the approved input, report and permissions."""
    m = Manifest.model_validate(inputs["manifest"])
    provider = inputs["workspace"]["voices"][m.narration]["provider"]
    mock = provider == "mock"
    if mock and not sandbox:
        raise ValueError("Mock recordings require --sandbox")
    synthetic = release.synthetic(inputs)
    credits = m.credits or Credits()
    expiry = None
    if not sandbox:
        permissions = read(out / "clearance.json")["assets"].values()
        expiry = min(
            (
                date.fromisoformat(a["valid_through"]).isoformat()
                for a in permissions
                if a["valid_through"] != "perpetual"
            ),
            default="perpetual",
        )
    fields = m.model_dump(
        include={
            "id",
            "version",
            "title",
            "description",
            "language",
            "category",
            "audience",
            "safety",
            "tags",
            "artwork",
        }
    )
    return Item(
        **fields,
        duration_s=read(out / "quality.json")["duration_s"],
        status="sandbox" if sandbox else "published",
        approval="test_only" if sandbox else "approved",
        narrator=Narrator(
            credit=credits.narrator,
            kind="timing-tone" if mock else "synthetic" if synthetic else "human",
            language=m.language,
        ),
        licensing=Licensing(
            notice=credits.license, attribution=credits.attribution, valid_through=expiry
        ),
        provenance=Provenance(
            engine_version=inputs["engine"],
            build=out.name,
            source="mock" if mock else "recording" if provider == "recorded" else "synthesis",
        ),
        accessibility=Accessibility(transcript=True, synthetic_voice=synthetic),
        assets={
            name: Asset(path=f"{m.id}/v{m.version}/{name}", sha256=state["hashes"][name])
            for name in ASSETS
        },
    ).model_dump(mode="json")


def load(root: Path, sandbox: bool) -> dict:
    """Check the envelope and its unique keys before interpreting any paths."""
    index = root / "catalogue.json"
    if root.is_symlink() or index.is_symlink():
        raise ValueError("Refusing symlinked catalogue")
    try:
        data = read(index)
        catalogue = Catalogue.model_validate(data)
    except (ValidationError, OSError, ValueError):
        raise ValueError("Missing or invalid catalogue. Check schema, fields and backups") from None
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported catalogue schema")
    seen = set()
    for item in catalogue.items:
        key = (item.id, item.version)
        if key in seen:
            raise ValueError("Duplicate published version")
        seen.add(key)
        if (item.status, item.approval) != (
            ("sandbox", "test_only") if sandbox else ("published", "approved")
        ) or set(item.assets) != set(ASSETS):
            raise ValueError("Unexpected catalogue status or assets")
    return data


def package(root: Path, item: dict) -> Path:
    """Check the index, sidecar, exact allowlist and both files together."""
    prefix = f"{item['id']}/v{item['version']}"
    folder = root / prefix
    if (
        root.is_symlink()
        or folder.parent.is_symlink()
        or folder.is_symlink()
        or not folder.is_dir()
        or {p.name for p in folder.iterdir()} != {*ASSETS, "item.json"}
        or any(p.is_symlink() or not p.is_file() for p in folder.iterdir())
        or digest(read(folder / "item.json")) != digest(item)
    ):
        raise ValueError("Invalid published asset package or item metadata")
    for name in ASSETS:
        asset = item["assets"][name]
        if asset["path"] != f"{prefix}/{name}" or checksum(folder / name) != asset["sha256"]:
            raise ValueError("Invalid published asset")
    return folder
