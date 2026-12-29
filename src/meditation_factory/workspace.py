"""Workspace contracts, atomic local storage and fail-closed cost accounting."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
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


def read_state(path: Path) -> dict:
    """Reject a damaged journal before interpreting a stage or changing a take."""
    rendered = {"quality checked", "human reviewed", "approved", "published", "retiring", "retired"}
    stages = rendered | {"script reviewed", "approved for generation", "generated"}
    try:
        if path.is_symlink():
            raise ValueError
        state = read(path)
        stage = state["stage"]
        if (
            stage not in stages
            or not isinstance(state["events"], list)
            or state["events"][-1]["stage"] != stage
            or not isinstance(state["takes"], dict)
            or not all(re.fullmatch("[0-9a-f]{32}", v) for v in state["takes"].values())
            or not isinstance(state["editor"], str)
        ):
            raise ValueError
        if stage != "script reviewed":
            _amount(state["cap"])
        if (stage in rendered or state.get("build") is not None) and (
            not re.fullmatch("[0-9a-f]{32}", state["build"])
            or not isinstance(state["hashes"], dict)
            or not isinstance(state["sources"], dict)
        ):
            raise ValueError
        if stage in {"published", "retiring", "retired"} and type(state["sandbox"]) is not bool:
            raise ValueError
        return state
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError(
            "Invalid production state. Restore state.json from a verified backup"
        ) from None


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


def _amount(value, *, positive=False) -> Decimal:
    """Parse a provider amount without accepting booleans, refunds or non-finite values."""
    if type(value) not in (int, float, str, Decimal):
        raise ValueError("Expected a USD amount")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid USD amount") from None
    if not amount.is_finite() or amount < 0 or (positive and not amount):
        raise ValueError("Invalid USD amount")
    if amount > 1_000_000 or amount.as_tuple().exponent < -14:
        raise ValueError("Unsupported USD amount or precision")
    return amount


def _reservation(row, current):
    """Retain support for old receipts with provider fields at the top level."""
    if (
        not isinstance(row, dict)
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}/v[1-9][0-9]*", row["job"])
        or not re.fullmatch("[a-f0-9]{64}", row["key"])
        or type(row["characters"]) is not int
        or row["characters"] < 1
        or row["status"] not in ("pending", "completed")
        or not isinstance(row["reserved_usd"], str)
    ):
        raise ValueError("Invalid reservation")
    stamp = datetime.fromisoformat(row["time"])
    if stamp.tzinfo != UTC or stamp > current:
        raise ValueError("Invalid timestamp")
    if row["reported_usd"] is not None:
        _amount(row["reported_usd"])
        if row["status"] != "completed" and "provider_usage" not in row:
            raise ValueError("Pending request with reported amount")
    return stamp, _amount(row["reserved_usd"], positive=True)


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

    def _reservations(self, current):
        if self.ledger.is_symlink():
            raise ValueError("Unexpected ledger directory")
        try:
            paths = sorted(self.ledger.iterdir())
        except FileNotFoundError:
            paths = []
        for path in paths:
            if path.suffix != ".json":
                continue
            try:
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Unexpected ledger file")
                row = read(path)
                stamp, value = _reservation(row, current)
            except (KeyError, TypeError, ValueError, OSError, OverflowError):
                raise ValueError(
                    f"Damaged spending ledger ({path.name}). Restore and reconcile before retrying"
                ) from None
            yield row, stamp, value

    def returned(self, key: str) -> bool:
        return any(
            row["key"] == key and (row["status"] == "completed" or "provider_usage" in row)
            for row, _, _ in self._reservations(datetime.now(UTC))
        )

    def totals(self, job: str) -> dict:
        monthly = cumulative = exposure = job_exposure = Decimal(0)
        usage = []
        current = datetime.now(UTC)
        for row, stamp, value in self._reservations(current):
            # A provider overrun increases exposure. A reported discount never
            # releases previously reserved funds.
            liability = max(value, _amount(row["reported_usd"] or 0))
            if (stamp.year, stamp.month) == (current.year, current.month):
                monthly += value
                exposure += liability
            if row["job"] == job:
                cumulative += value
                job_exposure += liability
                usage.append(row)
        reported = [r["reported_usd"] for r in usage if r["reported_usd"] is not None]
        return {
            "month_reserved_usd": str(monthly),
            "job_reserved_usd": str(cumulative),
            "month_exposure_usd": str(exposure),
            "job_exposure_usd": str(job_exposure),
            "attempts": len(usage),
            "pending_requests": sum(r["status"] == "pending" for r in usage),
            "reported_usd": str(sum(map(_amount, reported), Decimal(0)))
            if usage and len(reported) == len(usage)
            else None,
            "usage": sorted(usage, key=lambda r: r["time"]),
        }

    def costs(self, job: str, duration: float, *, rendered: bool = False) -> dict:
        data = self.totals(job)
        data.update(duration_s=duration, duration_basis="rendered" if rendered else "target")
        data["reserved_usd_per_minute"] = str(
            Decimal(data["job_reserved_usd"]) * 60 / Decimal(str(duration))
        )
        return data

    @staticmethod
    def received(path: Path | None, usage: dict) -> dict:
        """Account for a known charge even if decoding or cache installation fails."""
        if not isinstance(usage, dict):
            raise ValueError("Expected provider usage metadata")  # noqa: TRY004 - data error
        reported = usage.get("reported_usd")
        usage = dict(usage, reported_usd=None if reported is None else str(_amount(reported)))
        try:
            json.dumps(usage, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("Provider usage must be valid JSON") from None
        if path is not None:
            # Never merge provider fields into the local reservation.
            row = read(path)
            _reservation(row, datetime.now(UTC))
            if row["status"] != "pending":
                raise ValueError("Expected a pending reservation")
            save(path, dict(row, provider_usage=usage, reported_usd=usage["reported_usd"]))
        return usage

    def check(self, job: str, cap: Decimal, extra: Decimal) -> None:
        totals = self.totals(job)
        if not extra.is_finite() or extra < 0 or not cap.is_finite() or cap < 0:
            raise ValueError("Invalid reservation or spending limit")
        # An accepted cap must also be readable by the production journal.
        _amount(cap)
        # Reading the ledger remains mandatory. Historical liability is not
        # a new charge. A later cache miss must still reserve a positive amount.
        if not extra:
            return
        if Decimal(totals["job_exposure_usd"]) + extra > min(cap, self.cfg.budget.job_usd):
            raise ValueError("Job spending limit exceeded")
        if Decimal(totals["month_exposure_usd"]) + extra > self.cfg.budget.month_usd:
            raise ValueError("Monthly spending limit exceeded")

    def reserve(self, job: str, cap: Decimal, amount: Decimal, key: str, characters: int) -> Path:
        amount = _amount(amount, positive=True)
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
