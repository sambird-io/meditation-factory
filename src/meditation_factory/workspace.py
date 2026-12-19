"""Workspace contracts, atomic local storage and fail-closed cost accounting."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .audio import Layer, Mastering
from .scripts import Editorial, Slug
from .voices import Money, Profile

Folder = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")]


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Budget(Config):
    job_usd: Money = Decimal(0)
    month_usd: Money = Decimal(0)
    retries: int = Field(default=0, ge=0, le=3)


class Workspace(Config):
    schema_version: int = Field(default=1, ge=1, le=1)
    brand: str = "Independent"
    editorial: Editorial = Editorial()
    voices: dict[Slug, Profile] = {"default": Profile()}
    beds: dict[Slug, list[Layer]] = {"quiet": [], "rain": [Layer(kind="rain")]}
    mastering: Mastering = Mastering()
    budget: Budget = Budget()
    tolerance_s: float = Field(default=1, ge=0.01, le=60)
    reviewers: list[str] = []
    separate_approver: bool = False
    storage: Folder = "private"
    publication: Folder = "published"


def now() -> str:
    return datetime.now(UTC).isoformat()


def digest(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def save(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with tmp.open("x", encoding="utf8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class Store:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.cfg = Workspace.model_validate_json((root / "workspace.json").read_bytes())
        self.internal = self.root / ".factory"
        self.private = self.root / self.cfg.storage
        self.public = self.root / self.cfg.publication
        self.sandbox = self.root / "sandbox"
        paths = (self.private, self.public, self.sandbox, self.internal)
        if len({str(p).casefold() for p in paths}) != len(paths) or any(
            p.is_symlink() for p in paths
        ):
            raise ValueError("Use distinct local directories for storage, sandbox and publication")
        self.ledger = self.internal / "usage"

    def totals(self, job: str) -> dict:
        monthly = cumulative = Decimal(0)
        attempts = 0
        usage = []
        for path in sorted(self.ledger.glob("*.json")):
            row = read(path)
            value = Decimal(row["reserved_usd"])
            if row["time"][:7] == now()[:7]:
                monthly += value
            if row["job"] == job:
                cumulative += value
                attempts += 1
                usage.append(row)
        return {
            "month_reserved_usd": str(monthly),
            "job_reserved_usd": str(cumulative),
            "attempts": attempts,
            "usage": usage,
        }

    def check(self, job: str, cap: Decimal, extra: Decimal) -> None:
        totals = self.totals(job)
        if not extra.is_finite() or extra < 0 or not cap.is_finite() or cap < 0:
            raise ValueError("Invalid reservation or spending limit")
        if Decimal(totals["job_reserved_usd"]) + extra > min(cap, self.cfg.budget.job_usd):
            raise ValueError("Job spending limit exceeded")
        if Decimal(totals["month_reserved_usd"]) + extra > self.cfg.budget.month_usd:
            raise ValueError("Monthly spending limit exceeded")

    def reserve(self, job: str, cap: Decimal, amount: Decimal, key: str, characters: int) -> Path:
        self.check(job, cap, amount)
        path = self.ledger / f"{uuid4().hex}.json"
        save(
            path,
            {
                "time": now(),
                "job": job,
                "reserved_usd": str(amount),
                "key": key,
                "characters": characters,
                "status": "pending",
                "reported_usd": None,
            },
        )
        return path
