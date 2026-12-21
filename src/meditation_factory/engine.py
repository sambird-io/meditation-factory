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

from . import audio, learning, pacing, quality, scripts
from .recordings import Recorded
from .reviewer import player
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
    return pacing.plan(manifest, profile, spoken_s)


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
            if self.profile.provider == "recorded":
                self.voice = Recorded(store, manifest)
            else:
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
        for layer in self.layers:
            if layer.placements:
                duration = sf.info(layer.asset(store.root)).duration
                for item in layer.placements:
                    if (
                        item.after_segment > len(self.lines)
                        or item.start_s + item.duration_s > duration
                    ):
                        self.issues.append("Ambience placement outside source or script")
        if self.profile.provider == "recorded" and (
            self.profile.pronunciation or self.profile.dictionaries
        ):
            self.issues.append("Apply pronunciation rules before importing a recorded take")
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
            "engine": "0.7.0",
        }
        if isinstance(self.voice, Recorded):
            self.snapshot["recordings"] = self.voice.records
            self.snapshot["reported_settings"] = self.profile.model_dump(
                mode="json", include={"model", "speed", "stability"}, exclude_unset=True
            )
        self.rev = digest(self.snapshot)
        self.dir = self.base / self.rev
        self.file = self.dir / "state.json"
        self.state = (
            read(self.file) if self.file.exists() else {"stage": "draft", "events": [], "takes": {}}
        )
        self.cache = store.private / "takes"
        self.spoken = sum(len(line.text.split()) * 60 / self.profile.wpm for line in self.lines)
        if isinstance(self.voice, Recorded):
            files = [self.voice.files[s.text] for s in manifest.segments]
            self.spoken = sum(sf.info(f).duration for f in files)
            padding = pacing.padding_for(files) if manifest.timing == "natural" else None
            self.pauses = pacing.plan(manifest, self.profile, self.spoken, padding)
        else:
            self.pauses = pauses_for(manifest, self.profile, self.spoken)
        if (
            manifest.timing == "target"
            and abs(self.spoken + sum(self.pauses) - manifest.target_s) > cfg.tolerance_s
        ):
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
                "watch_words",
                "rights",
                "usd_per_k",
                "sentence_s",
                "paragraph_s",
                "reflective_s",
            },
        )
        if not settings["dictionaries"]:
            del settings["dictionaries"]
        # Alias edits invalidate only affected prompts and transmitted context.
        settings["pronunciation"] = {}
        for s, line in zip(self.m.segments, self.lines, strict=True):
            # Preserve existing take keys when no neighbouring text is sent.
            fields = {
                k: v for k, v in vars(line).items() if v or k not in {"previous_text", "next_text"}
            }
            if isinstance(self.voice, Recorded):
                fields["recording"] = self.voice.records[s.id]["sha256"]
            key = digest([self.snapshot["voice"], settings, fields, self.state["takes"].get(s.id)])
            yield s.id, line, key

    def cached(self, key: str) -> bool:
        path = self.cache / f"{key}.wav"
        meta = path.with_suffix(".json")
        return path.is_file() and meta.is_file() and read(meta)["sha256"] == checksum(path)

    def estimate(self, redo=None) -> dict:
        if redo and (
            isinstance(self.voice, Recorded) or set(redo) - {s.id for s in self.m.segments}
        ):
            raise ValueError(
                "Select valid segments for synthesis or prepare a replacement recording"
            )
        missing = {}
        for name, line, key in self.take_keys():
            if redo and name in redo:
                missing[name] = self.voice.estimate(line)
            elif key not in missing and not self.cached(key):
                missing[key] = self.voice.estimate(line)
        total = sum(missing.values(), Decimal(0))
        return {
            "id": self.m.id,
            "revision": self.rev,
            "stage": self.state["stage"],
            "issues": self.issues,
            "speech_s": round(self.spoken, 3),
            "required_silence_s": round(sum(self.pauses), 3),
            "estimated_duration_s": round(self.spoken + sum(self.pauses), 3),
            "purpose": pacing.purpose(self.m),
            "timing": self.m.timing,
            "pauses_s": self.pauses,
            "uncached": len(missing),
            "estimated_usd": str(total),
            "with_retries_usd": str(total * (1 + self.store.cfg.budget.retries)),
            "usd_per_minute": str(
                total
                * 60
                / Decimal(
                    str(
                        self.m.target_s
                        if self.m.timing == "target"
                        else self.spoken + sum(self.pauses)
                    )
                )
            ),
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

    @staticmethod
    def _measure(report, manifest, pauses):
        report["pauses_s"] = pauses
        report["pacing"] = pacing.summary(manifest, report)
        report["passed"] = report["technical_passed"] = report["passed"] and not report["issues"]
        report["human_review_required"] = True
        report["release_approved"] = False

    def sample(self, first: str, last: str, *, dry=False):
        """Local mix study. Never request speech, write a build or change review state."""
        if self.profile.provider != "recorded":
            raise ValueError("Sample requires prepared recordings")
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        ids = [s.id for s in self.m.segments]
        if first not in ids or last not in ids or ids.index(first) > ids.index(last):
            raise ValueError("Select consecutive passages in script order")
        a, b = ids.index(first), ids.index(last) + 1
        clips = [self.voice.files[s.text] for s in self.m.segments[a:b]]
        if any(checksum(path) != path.stem for path in clips):
            raise ValueError("Prepared recording changed")
        layers = []
        for layer in [] if dry else self.layers:
            if (
                layer.path
                and checksum(layer.asset(self.store.root)) != self.snapshot["assets"][layer.path]
            ):
                raise ValueError("Ambience changed")
            if not layer.placements:
                layers.append(layer)
                continue
            local = [
                item.model_copy(update={"after_segment": item.after_segment - a})
                for item in layer.placements
                if a < item.after_segment <= b
            ]
            if local:
                layers.append(layer.model_copy(update={"placements": local}))
        folder = self.store.private / "samples" / self.job / self.rev / uuid4().hex
        folder.mkdir(parents=True)
        report = self.renderer(
            clips,
            self.pauses[a:b],
            layers,
            self.store.cfg.mastering,
            folder,
            self.store.root,
            self.m.title,
        )
        excerpt = self.m.model_copy(update={"segments": self.m.segments[a:b]})
        self._measure(report, excerpt, self.pauses[a:b])
        report.update(
            sample=True,
            revision=self.rev,
            segments=ids[a:b],
            dry=dry,
            preview=str(folder / "mobile.mp3"),
        )
        save(folder / "quality.json", report)
        return report

    def produce(self, redo: list[str] | None = None):
        self.require("approved for generation", "generated", "quality checked", "human reviewed")
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        if redo and isinstance(self.voice, Recorded):
            raise ValueError("Prepare a replacement recording for that segment before rendering")
        if redo:
            if set(redo) - {s.id for s in self.m.segments}:
                raise ValueError("Unknown segment for regeneration")
            self.state["takes"].update({name: uuid4().hex for name in redo})
        cost = Decimal(self.estimate()["estimated_usd"])
        if self.voice.paid:
            self.store.check(self.job, Decimal(self.state["cap"]), cost)
            if cost:
                self.voice.preflight()
        before = now()
        generated = []
        self.transition(
            "approved for generation",
            build=None,
            hashes={},
            listener=None,
            notes=None,
            approver=None,
            audited=False,
        )
        self.cache.mkdir(parents=True, exist_ok=True)
        clips, sources = [], {}
        for name, line, key in self.take_keys():
            path = self.cache / f"{key}.wav"
            if not self.cached(key):
                self._generate(line, key, path)
                generated.append(name)
            clips.append(path)
            sources[name] = {"key": key, "sha256": checksum(path)}
        self.transition("generated", sources=sources)
        actual = sum(sf.info(p).duration for p in clips)
        padding = pacing.padding_for(clips) if self.m.timing == "natural" else None
        pauses = pacing.plan(self.m, self.profile, actual, padding)
        build = uuid4().hex
        out = self.dir / build
        out.mkdir()
        report = self.renderer(
            clips, pauses, self.layers, self.store.cfg.mastering, out, self.store.root, self.m.title
        )
        expected = self.m.target_s if self.m.timing == "target" else actual + sum(pauses)
        if abs(report["duration_s"] - expected) > self.store.cfg.tolerance_s:
            report["issues"].append("Actual duration outside tolerance")
        if len({s["sha256"] for s in sources.values()}) != len(clips):
            report["issues"].append("Identical narration takes detected")
        if any(
            checksum(layer.asset(self.store.root)) != self.snapshot["assets"][layer.path]
            for layer in self.layers
            if layer.path
        ):
            report["issues"].append("Layer changed during render")
        self._measure(report, self.m, pauses)
        save(out / "quality.json", report)
        save(out / "production.json", learning.production(self, report, generated, before))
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

    def _checked_files(self):
        if not self.state.get("build"):
            raise ValueError("Render first")
        out = self.dir / self.state["build"]
        if not {"quality.json", "mobile.mp3"} <= self.state["hashes"].keys():
            raise ValueError("Incomplete build checksums")
        for name, value in self.state["hashes"].items():
            if checksum(out / name) != value:
                raise ValueError(f"Checksum mismatch for {name}")
        return out

    def verified(self):
        out = self._checked_files()
        if not read(out / "quality.json")["technical_passed"]:
            raise ValueError("Failed quality gates")
        return out

    def qa(self):
        """Join the immutable render report with the current, verified review state."""
        out = self._checked_files()
        report = read(out / "quality.json")
        state = self.state
        mock = self.profile.provider == "mock"
        reviewed = bool(state.get("listener")) and not mock
        report.update(stage=state["stage"], build=out.name, audited=bool(state.get("audited")))
        if report["audited"] or reviewed:
            sheet = self._sheet(out)
            report.update(audit_summary=sheet["summary"], review=str(out / "review.html"))
            if reviewed:
                self._validate_assessment(out, sheet)
            report["pending_listening_decisions"] = (
                0 if reviewed else len(sheet["words"]) + len(sheet["cues"])
            )
        report.update(
            human_review_required=not reviewed,
            release_approved=bool(
                report["technical_passed"]
                and reviewed
                and state.get("approver")
                and state["stage"] in {"approved", "published"}
                and not state.get("sandbox")
            ),
            mock=mock,
        )
        return report

    def audit(self, evidence, comparisons=()):
        self.require("quality checked", "human reviewed", "approved")
        out = self.verified()
        notes, blocked = learning.findings(self)
        stem = out / "voice.wav"
        report = read(out / "quality.json")
        sheet = quality.assess(
            self.m,
            self.profile,
            report,
            evidence,
            checksum(out / "mobile.mp3"),
            out.name,
            notes,
            stem if stem.exists() else None,
        )
        comparisons = list(comparisons)
        quality.cross_check(sheet, comparisons, report["duration_s"])
        sheet.update(watch=notes, rejected_segments=blocked, title=self.m.title)
        save(out / "evidence.json", evidence)
        save(out / "cross-checks.json", comparisons)
        save(out / "sheet.json", sheet)
        (out / "review.html").write_text(player(sheet), encoding="utf8")
        hashes = {**self.state["hashes"]}
        hashes.pop("assessment.json", None)
        for name in ("evidence.json", "cross-checks.json", "sheet.json", "review.html"):
            hashes[name] = checksum(out / name)
        self.transition(
            "quality checked", hashes=hashes, audited=True, listener=None, notes=None, approver=None
        )
        return {
            "summary": sheet["summary"],
            "review": str(out / "review.html"),
            "rejected_segments": blocked,
            "technical_passed": True,
            "release_approved": False,
            "human_review_required": True,
        }

    def _sheet(self, out):
        if (
            not self.state.get("audited")
            or not {"sheet.json", "evidence.json"} <= self.state["hashes"].keys()
        ):
            raise ValueError("Audit the complete mix before recording a listening review")
        sheet = read(out / "sheet.json")
        notes, blocked = learning.findings(self)
        if blocked or sheet["rejected_segments"]:
            raise ValueError("Replace rejected takes and audit again")
        if sheet["watch"] != notes:
            raise ValueError("New voice findings. Audit again")
        if (
            sheet["build"] != out.name
            or sheet["audio_sha256"] != checksum(out / "mobile.mp3")
            or digest(read(out / "evidence.json")) != sheet["evidence"]
            or "cross-checks.json" not in self.state["hashes"]
            or digest(read(out / "cross-checks.json")) != sheet.get("cross_checks")
        ):
            raise ValueError("Audit does not match this build")
        return sheet

    def _validate_assessment(self, out, sheet):
        if "assessment.json" not in self.state["hashes"]:
            raise ValueError("Missing human assessment")
        quality.validate_review(read(out / "assessment.json"), sheet, self.state["listener"])

    def _reviewed(self):
        out = self.verified()
        if self.profile.provider != "mock":
            self._validate_assessment(out, self._sheet(out))
        return out

    def listen(self, by: str, notes: str, assessment=None):
        self.require("quality checked")
        self.reviewer(by)
        if not notes.strip():
            raise ValueError("Record listening notes")
        out = self.verified()
        if self.profile.provider != "mock":
            sheet = self._sheet(out)
            if not assessment:
                raise ValueError("A completed human assessment is required")
            result = quality.validate_review(assessment, sheet, by)
            save(out / "assessment.json", result)
            self.state["hashes"]["assessment.json"] = checksum(out / "assessment.json")
        self.transition("human reviewed", by, listener=by, notes=notes)

    def approve(self, by: str):
        self.require("human reviewed")
        self.reviewer(by)
        if self.store.cfg.separate_approver and by in {
            self.state["editor"],
            self.state["listener"],
        }:
            raise ValueError("Requires a separate approver")
        self._reviewed()
        self.transition("approved", by, approver=by)

    def export(self, sandbox: bool = False):
        self.require("approved", "published")
        if self.state["stage"] == "published" and sandbox != self.state["sandbox"]:
            raise ValueError("Published releases cannot change destination")
        if self.profile.provider == "mock" and not sandbox:
            raise ValueError("Mock recordings require --sandbox")
        out = self._reviewed()
        if self.profile.provider == "recorded" and not sandbox and not self.profile.rights.strip():
            raise ValueError("Document recording rights before publication")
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
        if not sandbox:
            save(
                self.store.internal / "proofs" / f"{digest(item)}.json",
                {"revision": self.rev, "build": out.name, "hashes": self.state["hashes"]},
            )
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
