"""Push a verified live catalogue to a consumer-controlled storage destination."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from . import learning, quality, release
from .scripts import Manifest
from .workspace import Store, checksum, digest, read, save


class Destination(Protocol):
    def put(self, key: str, source: Path, sha256: str) -> None:
        """Store one asset under its immutable key and verify the digest."""
        ...

    def publish(self, catalogue: dict) -> None:
        """Replace the live index after all asset writes succeed."""
        ...


class Directory:
    """A second, local delivery directory under the caller's control."""

    def __init__(self, root: Path):
        self.root = root.resolve()

    def put(self, key: str, source: Path, sha256: str) -> None:
        import shutil
        from uuid import uuid4

        target = self.root / key
        if not target.resolve().is_relative_to(self.root):
            raise ValueError("Destination escapes delivery root")
        if target.exists():
            if checksum(target) != sha256:
                raise ValueError("Destination version conflict")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix("." + uuid4().hex + ".tmp")
        try:
            shutil.copyfile(source, tmp)
            if checksum(tmp) != sha256:
                raise ValueError("Corrupt delivery")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)

    def publish(self, catalogue: dict) -> None:
        save(self.root / "catalogue.json", catalogue)


def _release(store, item, prefix):
    """Recheck local evidence without API keys or a live provider."""
    path = store.internal / "proofs" / f"{digest(item)}.json"
    if not path.is_file():
        raise ValueError("No private approval receipt for published item")
    receipt = read(path)
    folder = store.private / prefix / receipt["revision"]
    if folder.parent.resolve() != (store.private / prefix).resolve() or folder.is_symlink():
        raise ValueError("Unexpected proof location")
    state = read(folder / "state.json")
    inputs = read(folder / "inputs.json")
    if (
        digest(inputs) != receipt["revision"]
        or state["stage"] != "published"
        or state["build"] != receipt["build"]
        or state["hashes"] != receipt["hashes"]
        or state.get("sandbox")
        or not state.get("audited")
        or any(
            state.get(k) != receipt.get(k) or not state.get(k)
            for k in ("editor", "listener", "approver")
        )
    ):
        raise ValueError("Stale publication receipt")
    out = folder / state["build"]
    required = {
        "evidence.json",
        "cross-checks.json",
        "sheet.json",
        "quality.json",
        "assessment.json",
        "clearance.json",
        "mobile.mp3",
        "transcript.txt",
        "costs.json",
        "production.json",
        "review.html",
    }
    if (
        out.parent.resolve() != folder.resolve()
        or out.is_symlink()
        or not required <= receipt["hashes"].keys()
    ):
        raise ValueError("Incomplete published evidence")
    for name, expected in receipt["hashes"].items():
        path = out / name
        if (
            name != path.name
            or path.is_symlink()
            or not path.is_file()
            or checksum(path) != expected
        ):
            raise ValueError("Published review evidence has changed")
    sheet = read(out / "sheet.json")
    notes, rejected = learning.lookup(
        store, inputs["voice"], Manifest.model_validate(inputs["manifest"]), state
    )
    if (
        rejected
        or item["accessibility"]
        != {"transcript": True, "synthetic_voice": release.synthetic(inputs)}
        or not read(out / "quality.json").get("technical_passed")
        or sheet["build"] != state["build"]
        or sheet.get("cross_checks") != digest(read(out / "cross-checks.json"))
        or sheet["evidence"] != digest(read(out / "evidence.json"))
        or any(receipt["hashes"][k] != v["sha256"] for k, v in item["assets"].items())
        or notes != sheet["watch"]
        or sheet["audio_sha256"] != item["assets"]["mobile.mp3"]["sha256"]
    ):
        raise ValueError("Reassess published recording before delivery")
    quality.validate_review(read(out / "assessment.json"), sheet, state["listener"])
    release.validate(read(out / "clearance.json"), inputs, state, state["approver"])


def sync(store: Store, destination: Destination) -> None:
    """Only the controlled live file export can feed this publisher."""
    from pydantic import TypeAdapter

    from .scripts import Slug

    data = read(store.public / "catalogue.json")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported catalogue schema")
    transfers = {}
    for item in data["items"]:
        slug = TypeAdapter(Slug).validate_python(item["id"])
        version = item["version"]
        if item["status"] != "published" or type(version) is not int or version < 1:
            raise ValueError("Invalid live item")
        prefix = f"{slug}/v{version}"
        if prefix in transfers:
            raise ValueError("Duplicate published version")
        transfers[prefix] = []
        if set(item["assets"]) != {"mobile.mp3", "transcript.txt"}:
            raise ValueError("Unexpected asset list")
        _release(store, item, prefix)
        for name, asset in item["assets"].items():
            key = f"{prefix}/{name}"
            source = (store.public / key).resolve()
            if (
                asset["path"] != key
                or not source.is_relative_to(store.public)
                or checksum(source) != asset["sha256"]
            ):
                raise ValueError("Invalid published asset")
            transfers[prefix].append((key, source, asset["sha256"]))
    # Do not send even one file if a later entry has invalid rights or bytes.
    # Destinations recheck bytes on put and switch the index only at the end.
    for assets in transfers.values():
        for key, source, sha256 in assets:
            destination.put(key, source, sha256)
    destination.publish(data)
