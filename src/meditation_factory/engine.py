"""One immutable input snapshot per revision, checkpointed after every take."""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import soundfile as sf

from . import audio, scripts
from .voices import VOICES, Line, Profile, TransientError, Voice
from .workspace import Store, checksum, digest, now, read, save


class Renderer(Protocol):
    def __call__(
        self,
        clips: list[Path],
        pauses: list[float],
        layers: list[audio.Layer],
        settings: audio.Mastering,
        out: Path,
        root: Path,
        title: str,
    ) -> dict: ...


def pauses_for(manifest: scripts.Manifest, profile: Profile, spoken_s: float) -> list[float]:
    fixed = sum(s.pause_s or 0 for s in manifest.segments)
    weights = []
    for i, s in enumerate(manifest.segments):
        if s.pause_s is not None:
            weights.append(0.0)
        elif s.pause_weight is not None:
            weights.append(s.pause_weight)
        elif i == len(manifest.segments) - 1:
            weights.append(profile.paragraph_s)
        elif len(s.text.split()) < 8:
            weights.append(profile.sentence_s)
        else:
            weights.append(profile.reflective_s)
    available = max(0, manifest.target_s - spoken_s - fixed)
    total = sum(weights)
    return [
        s.pause_s if s.pause_s is not None else (available * w / total if total else 0)
        for s, w in zip(manifest.segments, weights, strict=True)
    ]


class Production:
    def __init__(
        self,
        store: Store,
        manifest: scripts.Manifest,
        *,
        renderer: Renderer = audio.render,
        checks: tuple[scripts.ContentCheck, ...] = (scripts.review,),
        providers: Mapping[str, Callable[[Profile], Voice]] | None = None,
    ):
        self.store, self.m, self.renderer = store, manifest, renderer
        cfg = store.cfg
        try:
            self.profile = cfg.voices[manifest.narration]
            self.layers = cfg.beds[manifest.ambience]
            self.voice = (providers or VOICES)[self.profile.provider](self.profile)
        except KeyError as exc:
            raise ValueError(f"Unknown profile or provider {exc}") from None
        spoken = [self.profile.spoken(s.text) for s in manifest.segments]
        context = self.profile.neighbour_context
        self.lines = [
            Line(
                spoken[i],
                manifest.language,
                s.direction,
                previous_text=spoken[i - 1][-240:] if context and i else "",
                next_text=spoken[i + 1][:240] if context and i + 1 < len(spoken) else "",
            )
            for i, s in enumerate(manifest.segments)
        ]
        self.issues = [issue for check in checks for issue in check(manifest, cfg.editorial)]
        if self.profile.pronunciation:
            pronounced = manifest.model_copy(
                update={
                    "segments": [
                        s.model_copy(update={"text": line.text})
                        for s, line in zip(manifest.segments, self.lines, strict=True)
                    ]
                }
            )
            self.issues += scripts.review(pronounced, cfg.editorial)
        self.job = f"{manifest.id}/v{manifest.version}"
        self.base = store.private / self.job
        self.snapshot = {
            "manifest": manifest.model_dump(mode="json"),
            "workspace": cfg.model_dump(mode="json"),
            "voice": self.voice.identity(),
            "assets": {
                layer.path: checksum(layer.asset(store.root)) for layer in self.layers if layer.path
            },
            "engine": "0.1.0",
        }
        self.rev = digest(self.snapshot)
        self.dir = self.base / self.rev
        self.file = self.dir / "state.json"
        self.state = (
            read(self.file) if self.file.exists() else {"stage": "draft", "events": [], "takes": {}}
        )
        self.cache = store.private / "takes"
        self.spoken = sum(len(line.text.split()) * 60 / self.profile.wpm for line in self.lines)
        self.pauses = pauses_for(manifest, self.profile, self.spoken)
        if abs(self.spoken + sum(self.pauses) - manifest.target_s) > cfg.tolerance_s:
            self.issues.append(
                "Estimated timing cannot fit target. Adjust pauses, pace or target_s"
            )

    def require(self, *stages: str):
        if self.state["stage"] not in stages:
            raise ValueError(f"Current stage {self.state['stage']}. Requires {' or '.join(stages)}")

    def transition(self, stage: str, by: str = "", **data):
        self.state.update(stage=stage, **data)
        self.state["events"].append({"stage": stage, "by": by, "time": now()})
        save(self.file, self.state)

    def reviewer(self, by: str):
        people = self.store.cfg.reviewers
        if not by.strip() or (people and by not in people):
            raise ValueError("Supply a permitted reviewer name")

    def review(self, by: str):
        self.require("draft")
        self.reviewer(by)
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        save(self.dir / "inputs.json", self.snapshot)
        self.transition("script reviewed", by, editor=by)

    def authorize(self, cap: Decimal):
        self.require("script reviewed", "approved for generation", "generated", "quality checked")
        if not cap.is_finite() or (self.voice.paid and cap <= 0):
            raise ValueError("Explicit positive spending cap required")
        self.store.check(self.job, cap, Decimal(self.estimate()["estimated_usd"]))
        self.transition("approved for generation", cap=str(cap))

    def take_keys(self):
        settings = self.profile.model_dump(
            mode="json",
            exclude={
                "neighbour_context",
                "rights",
                "usd_per_k",
                "sentence_s",
                "paragraph_s",
                "reflective_s",
            },
        )
        for s, line in zip(self.m.segments, self.lines, strict=True):
            # Preserve existing take keys when no neighbouring text is sent.
            fields = {
                k: v for k, v in vars(line).items() if v or k not in {"previous_text", "next_text"}
            }
            key = digest([self.snapshot["voice"], settings, fields, self.state["takes"].get(s.id)])
            yield s.id, line, key

    def cached(self, key: str) -> bool:
        path = self.cache / f"{key}.wav"
        meta = path.with_suffix(".json")
        return path.is_file() and meta.is_file() and read(meta)["sha256"] == checksum(path)

    def estimate(self) -> dict:
        missing = {}
        for _, line, key in self.take_keys():
            if key not in missing and not self.cached(key):
                missing[key] = self.voice.estimate(line)
        total = sum(missing.values(), Decimal(0))
        return {
            "id": self.m.id,
            "revision": self.rev,
            "stage": self.state["stage"],
            "issues": self.issues,
            "speech_s": round(self.spoken, 3),
            "required_silence_s": round(self.m.target_s - self.spoken, 3),
            "pauses_s": self.pauses,
            "uncached": len(missing),
            "estimated_usd": str(total),
            "with_retries_usd": str(total * (1 + self.store.cfg.budget.retries)),
            "usd_per_minute": str(total * 60 / Decimal(str(self.m.target_s))),
        }

    def _generate(self, line: Line, key: str, path: Path):
        for attempt in range(self.store.cfg.budget.retries + 1):
            tmp = path.with_suffix(".part")
            row = None
            if self.voice.paid:
                row = self.store.reserve(
                    self.job,
                    Decimal(self.state["cap"]),
                    self.voice.estimate(line),
                    key,
                    len(line.text) + len(line.previous_text) + len(line.next_text),
                )
            try:
                usage = self.voice.speak(line, tmp)
                info = sf.info(tmp)
                if info.format != "WAV" or info.channels != 1 or info.frames < 1:
                    raise ValueError("Provider must return a non-empty mono WAV")
                tmp.replace(path)
                save(path.with_suffix(".json"), {"sha256": checksum(path), "usage": usage})
                if row:
                    save(row, {**read(row), **usage, "status": "completed"})
                return
            except TransientError:
                if attempt >= self.store.cfg.budget.retries:
                    raise
                time.sleep(2**attempt)
            finally:
                tmp.unlink(missing_ok=True)

    def produce(self, redo: list[str] | None = None):
        self.require("approved for generation", "generated", "quality checked", "human reviewed")
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        if redo:
            if set(redo) - {s.id for s in self.m.segments}:
                raise ValueError("Unknown segment for regeneration")
            self.state["takes"].update({name: uuid4().hex for name in redo})
        cost = Decimal(self.estimate()["estimated_usd"])
        if self.voice.paid:
            self.store.check(self.job, Decimal(self.state["cap"]), cost)
            if cost:
                self.voice.preflight()
        self.transition("approved for generation", build=None, hashes={})
        self.cache.mkdir(parents=True, exist_ok=True)
        clips, sources = [], {}
        for name, line, key in self.take_keys():
            path = self.cache / f"{key}.wav"
            if not self.cached(key):
                self._generate(line, key, path)
            clips.append(path)
            sources[name] = {"key": key, "sha256": checksum(path)}
        self.transition("generated", sources=sources)
        actual = sum(sf.info(p).duration for p in clips)
        pauses = pauses_for(self.m, self.profile, actual)
        build = uuid4().hex
        out = self.dir / build
        out.mkdir()
        report = self.renderer(
            clips, pauses, self.layers, self.store.cfg.mastering, out, self.store.root, self.m.title
        )
        report["pauses_s"] = pauses
        if abs(report["duration_s"] - self.m.target_s) > self.store.cfg.tolerance_s:
            report["issues"].append("Actual duration outside tolerance")
        if len({s["sha256"] for s in sources.values()}) != len(clips):
            report["issues"].append("Identical narration takes detected")
        if any(
            checksum(layer.asset(self.store.root)) != self.snapshot["assets"][layer.path]
            for layer in self.layers
            if layer.path
        ):
            report["issues"].append("Layer changed during render")
        report["passed"] = report["passed"] and not report["issues"]
        save(out / "quality.json", report)
        save(out / "costs.json", self.costs(report["duration_s"]))
        (out / "transcript.txt").write_text(
            "\n\n".join(s.text for s in self.m.segments) + "\n", encoding="utf8"
        )
        hashes = {p.name: checksum(p) for p in out.iterdir() if p.is_file()}
        self.transition("quality checked", build=build, hashes=hashes)
        return dict(report, preview=str(out / "mobile.mp3"))

    def costs(self, duration: float | None = None):
        data = self.store.totals(self.job)
        data["reserved_usd_per_minute"] = str(
            Decimal(data["job_reserved_usd"]) * 60 / Decimal(str(duration or self.m.target_s))
        )
        return data

    def verified(self):
        out = self.dir / self.state["build"]
        for name, value in self.state["hashes"].items():
            if checksum(out / name) != value:
                raise ValueError(f"Checksum mismatch for {name}")
        if not read(out / "quality.json")["passed"]:
            raise ValueError("Failed quality gates")
        return out

    def listen(self, by: str, notes: str):
        self.require("quality checked")
        self.reviewer(by)
        if not notes.strip():
            raise ValueError("Record listening notes")
        self.verified()
        self.transition("human reviewed", by, listener=by, notes=notes)

    def approve(self, by: str):
        self.require("human reviewed")
        self.reviewer(by)
        if self.store.cfg.separate_approver and by in {
            self.state["editor"],
            self.state["listener"],
        }:
            raise ValueError("Requires a separate approver")
        self.verified()
        self.transition("approved", by, approver=by)

    def export(self, sandbox: bool = False):
        self.require("approved", "published")
        if self.state["stage"] == "published" and sandbox != self.state["sandbox"]:
            raise ValueError("Published releases cannot change destination")
        if self.profile.provider == "mock" and not sandbox:
            raise ValueError("Mock recordings require --sandbox")
        out = self.verified()
        root = self.store.sandbox if sandbox else self.store.public
        dest = root / self.job
        catalogue = root / "catalogue.json"
        data = read(catalogue) if catalogue.exists() else {"schema_version": 1, "items": []}
        item = self.m.model_dump(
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
        names = ["mobile.mp3", "transcript.txt"]
        item.update(
            duration_s=read(out / "quality.json")["duration_s"],
            status="sandbox" if sandbox else "published",
            accessibility={"transcript": True, "synthetic_voice": True},
            assets={
                n: {"path": f"{self.job}/{n}", "sha256": self.state["hashes"][n]} for n in names
            },
        )
        if dest.parent.is_symlink() or dest.is_symlink() or catalogue.is_symlink():
            raise ValueError("Refusing symlinked publication destination")
        if dest.exists():
            if read(dest / "item.json") != item or any(
                checksum(dest / n) != self.state["hashes"][n] for n in names
            ):
                raise ValueError(
                    "Version already exists. Increment version or verify package integrity"
                )
        else:
            stage = self.store.internal / uuid4().hex
            stage.mkdir()
            for n in names:
                shutil.copyfile(out / n, stage / n)
                if checksum(stage / n) != self.state["hashes"][n]:
                    raise ValueError("Asset changed during export")
            save(stage / "item.json", item)
            dest.parent.mkdir(parents=True, exist_ok=True)
            stage.rename(dest)
        if item not in data["items"]:
            data["items"].append(item)
            save(catalogue, data)
        self.transition("published", sandbox=sandbox)
        return str(catalogue)

    def retire(self):
        self.require("published")
        root = self.store.sandbox if self.state["sandbox"] else self.store.public
        path = root / "catalogue.json"
        data = read(path)
        data["items"] = [
            i for i in data["items"] if (i["id"], i["version"]) != (self.m.id, self.m.version)
        ]
        save(path, data)
        self.transition("retired")
