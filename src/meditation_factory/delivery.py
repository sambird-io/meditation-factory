"""Push a verified live catalogue to a consumer-controlled storage destination."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from . import catalogue, learning, quality, release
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
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("No private approval receipt for published item")
    receipt = read(path)
    if not re.fullmatch("[0-9a-f]{64}", receipt["revision"]):
        raise ValueError("Unexpected publication revision")
    folder = store.private / prefix / receipt["revision"]
    if folder.resolve() != folder or folder.is_symlink():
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
    manifest = Manifest.model_validate(inputs["manifest"])
    learning.check_sources(manifest, state, out)
    notes, rejected = learning.lookup(store, inputs["voice"], manifest, state)
    if (
        rejected
        or item["accessibility"]
        != {"transcript": True, "synthetic_voice": release.synthetic(inputs)}
        or read(out / "quality.json").get("technical_passed") is not True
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

    if digest(catalogue.make_item(inputs, state, out, False)) != digest(item):
        raise ValueError("Catalogue differs from the approved build")


def verified_index(store: Store, sandbox: bool = False) -> dict:
    """Validate the whole prior listing before republishing even one entry."""
    root = store.sandbox if sandbox else store.public
    data = catalogue.load(root, sandbox)
    for item in data["items"]:
        catalogue.package(root, item)
        if not sandbox:
            prefix = f"{item['id']}/v{item['version']}"
            try:
                _release(store, item, prefix)
            except (KeyError, TypeError, OSError, AttributeError):
                raise ValueError("Invalid or missing publication evidence") from None
    return data


def sync(store: Store, destination: Destination) -> None:
    """Preflight every proof and byte before writing the first file. Switch the index last."""
    data = verified_index(store)
    for item in data["items"]:
        for name in catalogue.ASSETS:
            asset = item["assets"][name]
            destination.put(asset["path"], store.public / asset["path"], asset["sha256"])
    destination.publish(data)
