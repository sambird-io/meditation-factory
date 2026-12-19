"""Push a verified live catalogue to a consumer-controlled storage destination."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .workspace import Store, checksum, read, save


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


def sync(store: Store, destination: Destination) -> None:
    """Only the controlled live file export can feed this publisher."""
    from pydantic import TypeAdapter

    from .scripts import Slug

    data = read(store.public / "catalogue.json")
    if data["schema_version"] != 1:
        raise ValueError("Unsupported catalogue schema")
    for item in data["items"]:
        slug = TypeAdapter(Slug).validate_python(item["id"])
        version = item["version"]
        if item["status"] != "published" or type(version) is not int or version < 1:
            raise ValueError("Invalid live item")
        prefix = f"{slug}/v{version}"
        if set(item["assets"]) != {"mobile.mp3", "transcript.txt"}:
            raise ValueError("Unexpected asset list")
        for name, asset in item["assets"].items():
            key = f"{prefix}/{name}"
            source = (store.public / key).resolve()
            if (
                asset["path"] != key
                or not source.is_relative_to(store.public)
                or checksum(source) != asset["sha256"]
            ):
                raise ValueError("Invalid published asset")
            destination.put(key, source, asset["sha256"])
    destination.publish(data)
