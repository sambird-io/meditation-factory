"""One immutable input snapshot per revision, checkpointed after every take."""

from __future__ import annotations

import re
import shutil
import time
from collections.abc import Callable, Mapping
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol
from uuid import uuid4

import numpy as np
import soundfile as sf
from pydantic import TypeAdapter

from . import (
    __version__,
    audio,
    catalogue,
    continuity,
    delivery,
    learning,
    pacing,
    quality,
    release,
    score,
    scripts,
)
from .recordings import Recorded
from .reviewer import player
from .voices import VOICES, Line, Profile, TransientError, Voice
from .workspace import Store, checksum, digest, now, read, read_state, save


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
        *,
        trims_db: list[float] | None = None,
    ) -> dict: ...


def pauses_for(manifest: scripts.Manifest, profile: Profile, spoken_s: float) -> list[float]:
    return pacing.plan(manifest, profile, spoken_s)


def _transition(path, state, stage, by="", **data):
    event = {"stage": stage, "by": by, "time": now()}
    updated = dict(state, stage=stage, events=[*state["events"], event], **data)
    save(path, updated)
    return updated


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
        self._prompt_hash = digest([vars(line) for line in self.lines])
        self.issues = [issue for check in checks for issue in check(manifest, cfg.editorial)]
        self.issues.extend(score.performance_issues(manifest, cfg, spoken, store.root))
        self.job = f"{manifest.id}/v{manifest.version}"
        self.base = store.private / self.job
        profile_settings = self._settings()
        self.snapshot = {
            "manifest": manifest.model_dump(mode="json"),
            "workspace": profile_settings,
            "voice": self.voice.identity(),
            "assets": {
                layer.path: checksum(layer.asset(store.root)) for layer in self.layers if layer.path
            },
            "engine": __version__,
        }
        if isinstance(self.voice, Recorded):
            self.snapshot["recordings"] = self.voice.records
            self.snapshot["reported_settings"] = self.profile.model_dump(
                mode="json", include={"model", "speed", "stability"}, exclude_unset=True
            )
        self.holds = self.voice.holds if isinstance(self.voice, Recorded) else {}
        self.rev = digest(self.snapshot)
        self.dir = self.base / self.rev
        self.file = self.dir / "state.json"
        self.state = (
            read_state(self.file)
            if self.file.exists()
            else {"stage": "draft", "events": [], "takes": {}}
        )
        self.cache = store.private / "takes"
        self.spoken = sum(len(line.text.split()) * 60 / self.profile.wpm for line in self.lines)
        if isinstance(self.voice, Recorded):
            files = [self.voice.files[s.text] for s in manifest.segments]
            self.spoken, self.pauses = pacing.measured_plan(
                manifest, self.profile, files, cfg.mastering.rate
            )
        else:
            self.pauses = pauses_for(manifest, self.profile, self.spoken)
        if (
            manifest.timing == "target"
            and abs(self.spoken + sum(self.pauses) - manifest.target_s) > cfg.tolerance_s
        ):
            self.issues.append(
                "Estimated timing cannot fit target. Adjust pauses, pace or target_s"
            )

    def _settings(self):
        # Do not orphan a review when the writer adds an unrelated profile.
        cfg = self.store.cfg
        if (
            cfg.voices.get(self.m.narration) != self.profile
            or cfg.beds.get(self.m.ambience) != self.layers
        ):
            raise ValueError("Selected profile changed. Reload the production")
        data = cfg.model_dump(mode="json")
        data["voices"] = {self.m.narration: data["voices"][self.m.narration]}
        data["beds"] = {self.m.ambience: data["beds"][self.m.ambience]}
        return data

    def _current(self):
        """A stale Python object cannot continue a withdrawn or changed production."""
        if (
            digest(self.m.model_dump(mode="json")) != digest(self.snapshot.get("manifest"))
            or digest([vars(line) for line in self.lines]) != self._prompt_hash
            or self._settings() != self.snapshot.get("workspace")
            or self.voice.identity() != self.snapshot["voice"]
            or digest(self.snapshot) != self.rev
        ):
            raise ValueError("Production inputs changed. Reload and review the new revision")
        persisted = (
            read_state(self.file)
            if self.file.exists()
            else {"stage": "draft", "events": [], "takes": {}}
        )
        if digest(persisted) != digest(self.state):
            raise ValueError("Review state changed. Reload before continuing")

    def require(self, *stages: str):
        self._current()
        if self.state["stage"] not in stages:
            raise ValueError(f"Current stage {self.state['stage']}. Requires {' or '.join(stages)}")

    def transition(self, stage: str, by: str = "", **data):
        self._current()
        self.state = _transition(self.file, self.state, stage, by, **data)

    def reviewer(self, by: str):
        people = self.store.cfg.reviewers
        if not by.strip() or (people and by not in people):
            raise ValueError("Supply a permitted reviewer name")
        scripts.visible(by)

    def review(self, by: str):
        self.require("draft")
        self.reviewer(by)
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        save(self.dir / "inputs.json", self.snapshot)
        self.transition("script reviewed", by, editor=by)

    def authorize(self, cap: Decimal, redo: list[str] | None = None):
        self.require("script reviewed", "approved for generation", "generated", "quality checked")
        cost = Decimal(self.estimate(redo)["estimated_usd"])
        if not cap.is_finite() or cap < 0 or (cost > 0 and cap == 0):
            raise ValueError("Explicit positive spending cap required")
        self.store.check(self.job, cap, cost)
        self.transition("approved for generation", cap=str(cap))

    def take_keys(self):
        if self.voice.identity() != self.snapshot["voice"]:
            raise ValueError("Voice changed. Reload and review the new revision")
        settings = self.profile.model_dump(
            mode="json",
            exclude={
                "neighbour_context",
                "watch_words",
                "rights",
                "commercial_use",
                "human_performance",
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
        cache_input = getattr(self.voice, "cache_input", None)
        for s, line in zip(self.m.segments, self.lines, strict=True):
            if cache_input is not None:
                material = [
                    self.profile.provider,
                    self.snapshot["voice"],
                    cache_input(line),
                    self.state["takes"].get(s.id),
                ]
                yield s.id, line, digest(material)
                continue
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
        if self.cache.is_symlink() or path.is_symlink() or meta.is_symlink():
            raise ValueError(f"Invalid cached take {key}. Restore local files")
        if not path.exists() and not meta.exists():
            if self.voice.paid and self.store.returned(key):
                raise ValueError(
                    f"Missing paid take {key}. Restore the cached pair or explicitly redo the segment"
                )
            return False
        # A partial write or modified file isn't a licence to spend again.
        # Keep the evidence for recovery. An explicit --redo uses a fresh key.
        try:
            receipt = read(meta)
            valid = (
                isinstance(receipt, dict)
                and receipt.get("key") == key
                and isinstance(receipt.get("usage"), dict)
                and path.is_file()
                and receipt.get("sha256") == checksum(path)
            )
        except (OSError, ValueError):
            valid = False
        if not valid:
            raise ValueError(
                f"Invalid cached take {key}. Restore the WAV and receipt or redo the segment"
            )
        return True

    def _price(self, line: Line) -> Decimal:
        amount = self.voice.estimate(line)
        if (
            not isinstance(amount, Decimal)
            or not amount.is_finite()
            or amount < 0
            or (amount > 0) != self.voice.paid
        ):
            raise ValueError(
                "Invalid provider estimate. Paid requests require a positive USD amount"
            )
        return amount

    def estimate(self, redo=None) -> dict:
        if redo and (
            isinstance(self.voice, Recorded) or set(redo) - {s.id for s in self.m.segments}
        ):
            raise ValueError(
                "Select valid segments for synthesis or prepare a replacement recording"
            )
        missing = {}
        characters = 0
        for name, line, key in self.take_keys():
            if redo and name in redo:
                missing["redo/" + name] = self._price(line)
            elif key not in missing and not self.cached(key):
                missing[key] = self._price(line)
            else:
                continue
            characters += len(line.text) + len(line.previous_text) + len(line.next_text)
        total = sum(missing.values(), Decimal(0))
        return {
            "id": self.m.id,
            "revision": self.rev,
            "stage": self.state["stage"],
            "issues": self.issues,
            "speech_s": round(self.spoken, 3),
            "required_silence_s": round(self.m.arrival_s + sum(self.pauses), 3),
            "estimated_duration_s": round(self.m.arrival_s + self.spoken + sum(self.pauses), 3),
            "purpose": pacing.purpose(self.m),
            "timing": self.m.timing,
            "pauses_s": self.pauses,
            "uncached": len(missing),
            "uncached_characters": characters,
            "estimated_usd": str(total),
            "with_retries_usd": str(total * (1 + self.store.cfg.budget.retries)),
            "usd_per_minute": str(
                total
                * 60
                / Decimal(
                    str(
                        self.m.target_s
                        if self.m.timing != "natural"
                        else self.spoken + sum(self.pauses)
                    )
                )
            ),
        }

    def _generate(self, line: Line, key: str, path: Path):
        for attempt in range(self.store.cfg.budget.retries + 1):
            tmp = path.with_suffix(f".{uuid4().hex}.part")
            row = None
            if self.voice.identity() != self.snapshot["voice"]:
                raise ValueError("Voice changed before generation")
            if self.voice.paid:
                row = self.store.reserve(
                    self.job,
                    Decimal(self.state["cap"]),
                    self._price(line),
                    key,
                    len(line.text) + len(line.previous_text) + len(line.next_text),
                )
            try:
                usage = self.store.received(row, self.voice.speak(line, tmp))
                if self.voice.identity() != self.snapshot["voice"]:
                    raise ValueError("Voice changed during generation. Reconcile before retrying")
                with sf.SoundFile(tmp) as take:
                    if (
                        take.format != "WAV"
                        or take.channels != 1
                        or take.samplerate < 16000
                        or take.frames < take.samplerate * 0.04
                    ):
                        raise ValueError(
                            "Provider must return a mono WAV of at least 40 ms at 16 kHz or above"
                        )
                    peak = 0.0
                    for samples in take.blocks(blocksize=65536, dtype="float32"):
                        if not np.isfinite(samples).all():
                            raise ValueError("Invalid provider samples")
                        peak = max(peak, float(abs(samples).max()))
                    if peak < 0.001 or peak >= 0.9999:
                        raise ValueError("Silent or clipped provider audio")
                tmp.replace(path)
                save(
                    path.with_suffix(".json"),
                    {"key": key, "sha256": checksum(path), "usage": usage},
                )
                if row:
                    save(row, dict(read(row), status="completed"))
                return
            except TransientError:
                if attempt >= self.store.cfg.budget.retries:
                    raise
                time.sleep(2**attempt)
            finally:
                tmp.unlink(missing_ok=True)

    @staticmethod
    def _measure(report, manifest, pauses, holds=None):
        report["pauses_s"] = pauses
        report["pacing"] = pacing.summary(manifest, report, holds)
        if manifest.timing == "guided":
            for i, take in enumerate(report.get("takes", []), 1):
                if take.get("source", {}).get("isolated_sounds"):
                    report["issues"].append(f"Isolated sound in passage {i}. Check the recording")
            rests = report["pacing"].get("rests", [])
            if len(rests) != len(manifest.segments):
                report["issues"].append("Missing measured practice intervals")
            for rest in rests:
                if not rest["within_bounds"]:
                    report["issues"].append(f"{rest['segment']}: measured rest outside bounds")
        report["passed"] = report["technical_passed"] = report["passed"] and not report["issues"]
        report["human_review_required"] = True
        report["release_approved"] = False

    def _mix(self, clips, pauses, layers, out, segments):
        trims = [s.trim_db for s in segments]
        # Leave the original seven-argument renderer interface usable for a unity mix.
        kwargs = {"trims_db": trims} if any(trims) else {}
        if self.m.arrival_s and segments[0].id == self.m.segments[0].id:
            kwargs["arrival_s"] = self.m.arrival_s
        return self.renderer(
            clips,
            pauses,
            layers,
            self.store.cfg.mastering,
            out,
            self.store.root,
            self.m.title,
            **kwargs,
        )

    def inspect(self):
        """Check prepared or already generated speech. No calls, mix or state mutation."""
        paths = []
        keys = set()
        for name, line, key in self.take_keys():
            if isinstance(self.voice, Recorded):
                path = self.voice.files[line.text]
                if checksum(path) != self.voice.records[name]["sha256"]:
                    raise ValueError(f"Prepared recording changed for {name}")
            elif self.cached(key):
                path = self.cache / f"{key}.wav"
            else:
                raise ValueError(f"No local take for {name}. Inspect only after recording")
            paths.append(path)
            keys.add(audio.pcm_digest(path))
        issues = list(self.issues)
        if len(keys) != len(paths):
            issues.append("Identical narration takes detected")
        cfg = self.store.cfg.mastering
        # Use the renderer's own checks and measured planner. Keep findings
        # relative to the original clip as well as the assembled timeline.
        spoken, pauses = pacing.measured_plan(self.m, self.profile, paths, cfg.rate)
        cursor = round(self.m.arrival_s * cfg.rate)
        spans, takes, rows = [], [], []
        for i, (segment, path, gap) in enumerate(
            zip(self.m.segments, paths, pauses, strict=True), 1
        ):
            source = {}
            before = len(issues)
            x, level = audio._segment(path, cfg, i, issues, source=source)
            spans.append((cursor, cursor + len(x)))
            takes.append({**continuity.describe(x, cfg.rate), "level_db": level, "source": source})
            rows.append(
                {
                    "segment": segment.id,
                    "sha256": checksum(path),
                    "clip_start_s": cursor / cfg.rate,
                    "duration_s": len(x) / cfg.rate,
                    "active_edges": source["active_edges"],
                    "isolated_sounds": source["isolated_sounds"],
                    "impulses": source["impulses"],
                    "issues": issues[before:],
                }
            )
            cursor += len(x) + round(gap * cfg.rate)
        report = {
            "revision": self.rev,
            "inspection_only": True,
            "release_approved": False,
            "duration_s": cursor / cfg.rate,
            "clip_s": spoken,
            "rate": cfg.rate,
            "takes": takes,
            "speech_frames": spans,
            "issues": issues,
            "pauses_s": pauses,
            "transitions": continuity.compare(takes, spans, cfg.rate),
        }
        report["pacing"] = pacing.summary(self.m, report, self.holds)
        if self.m.timing == "guided":
            for row, rest in zip(rows, report["pacing"]["rests"], strict=True):
                for event in row["isolated_sounds"]:
                    row["issues"].append(f"Isolated sound at {event['at_s']} s in source")
                if not rest["within_bounds"]:
                    row["issues"].append("Practice interval outside bounds")
                issues.extend(
                    f"{row['segment']}: {msg}" for msg in row["issues"] if msg not in issues
                )
        report["takes"] = rows
        report["passed"] = not issues
        return report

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
            if layer.kind == "stem" and (a or b != len(ids)):
                raise ValueError("Select the complete aligned scene or sample the voice with --dry")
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
        pauses = self.pauses[a:b]
        if b < len(ids) and self.m.timing == "guided":
            # The complete mix already credits the next recording's quiet lead.
            # Preserve that space even when the next recording is outside the study.
            following = self.voice.files[self.m.segments[b].text]
            if checksum(following) != following.stem:
                raise ValueError("Prepared recording changed")
            pauses[-1] += (
                pacing.padding_for([clips[-1], following])[0] - pacing.padding_for([clips[-1]])[0]
            )
        report = self._mix(clips, pauses, layers, folder, self.m.segments[a:b])
        excerpt = self.m.model_copy(update={"segments": self.m.segments[a:b]})
        self._measure(report, excerpt, pauses, self.holds)
        report.update(
            sample=True,
            revision=self.rev,
            segments=ids[a:b],
            dry=dry,
            preview=str(folder / "mobile.mp3"),
        )
        save(folder / "quality.json", report)
        return report

    def _preflight_layers(self, paid_request):
        if not self.snapshot["assets"]:
            return
        cfg = self.store.cfg.mastering
        # Placements may depend on a spoken duration we cannot yet know. Reject
        # failures on the proposed timeline and recheck on the actual one in render.
        if paid_request:
            pos = round(self.m.arrival_s * cfg.rate)
            spans = []
            for line, gap in zip(self.lines, self.pauses, strict=True):
                end = pos + round(len(line.text.split()) * 60 * cfg.rate / self.profile.wpm)
                spans.append((pos, end))
                pos = end + round(gap * cfg.rate)
            if self.m.timing == "guided":
                pos = round(self.m.target_s * cfg.rate)
            audio.preflight_layers(self.layers, cfg, self.store.root, spans, pos)
        if any(
            checksum(layer.asset(self.store.root)) != self.snapshot["assets"][layer.path]
            for layer in self.layers
            if layer.path
        ):
            raise ValueError("Ambience layer changed. Reload and review the new revision")

    def produce(self, redo: list[str] | None = None):
        self.require("approved for generation", "generated", "quality checked", "human reviewed")
        if self.issues:
            raise ValueError(" / ".join(self.issues))
        if redo and isinstance(self.voice, Recorded):
            raise ValueError("Prepare a replacement recording for that segment before rendering")
        if redo and set(redo) - {s.id for s in self.m.segments}:
            raise ValueError("Unknown segment for regeneration")
        # Do not mutate the current revision on rejected, unaffordable or invalid retakes.
        plan = self.estimate(redo)
        cost = Decimal(plan["estimated_usd"])
        if self.voice.paid:
            self.store.check(self.job, Decimal(self.state["cap"]), cost)
            if plan["uncached"]:
                self.voice.preflight()
        if self.renderer is audio.render:
            audio.preflight()
        self._preflight_layers(self.voice.paid and plan["uncached"] > 0)
        takes = {**self.state["takes"], **{name: uuid4().hex for name in redo or ()}}
        before = now()
        generated = []
        self.transition(
            "approved for generation",
            takes=takes,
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
            sha = checksum(path)
            if isinstance(self.voice, Recorded) and sha != self.voice.records[name]["sha256"]:
                raise ValueError(f"Cached audio differs from prepared take {name}")
            clips.append(path)
            sources[name] = {"key": key, "sha256": sha, "pcm_sha256": audio.pcm_digest(path)}
        self.transition("generated", sources=sources)
        actual, pauses = pacing.measured_plan(
            self.m, self.profile, clips, self.store.cfg.mastering.rate
        )
        build = uuid4().hex
        out = self.dir / build
        out.mkdir()
        report = self._mix(clips, pauses, self.layers, out, self.m.segments)
        expected = self.m.target_s if self.m.timing != "natural" else actual + sum(pauses)
        if abs(report["duration_s"] - expected) > self.store.cfg.tolerance_s:
            report["issues"].append("Actual duration outside tolerance")
        if len({s["pcm_sha256"] for s in sources.values()}) != len(clips):
            report["issues"].append("Identical narration takes detected")
        if any(
            checksum(layer.asset(self.store.root)) != self.snapshot["assets"][layer.path]
            for layer in self.layers
            if layer.path
        ):
            report["issues"].append("Layer changed during render")
        for segment, path in zip(self.m.segments, clips, strict=True):
            if checksum(path) != sources[segment.id]["sha256"]:
                report["issues"].append(f"Take changed during render for {segment.id}")
        self._measure(report, self.m, pauses, self.holds)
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
        return self.store.costs(
            self.job,
            self.m.target_s if duration is None else duration,
            rendered=duration is not None,
        )

    def _checked_files(self):
        if not self.state.get("build"):
            raise ValueError("Render first")
        if digest(read(self.dir / "inputs.json")) != self.rev:
            raise ValueError("Revision input mismatch")
        out = self.dir / self.state["build"]
        required = {"quality.json", "mobile.mp3", "production.json", "costs.json", "transcript.txt"}
        if self.renderer is audio.render:
            required.update(("master.wav", "voice.wav", "bed.wav"))
        if self.state.get("audited"):
            required.update(("sheet.json", "review.html", "evidence.json", "cross-checks.json"))
        if not required <= self.state["hashes"].keys():
            raise ValueError("Incomplete build checksums")
        self._current()
        if out.is_symlink() or out.parent.resolve() != self.dir.resolve():
            raise ValueError("Unexpected build directory")
        for name, value in self.state["hashes"].items():
            path = out / name
            if (
                name != path.name
                or path.is_symlink()
                or not path.is_file()
                or checksum(path) != value
            ):
                raise ValueError(f"Checksum mismatch for {name}")
        learning.check_sources(self.m, self.state, out)
        return out

    def verified(self):
        out = self._checked_files()
        if not read(out / "quality.json")["technical_passed"]:
            raise ValueError("Failed quality gates")
        return out

    def status(self):
        """Show the current revision without treating authorisation as a rendered build."""
        self._current()
        if self.state.get("build"):
            report = self.qa()
            return {
                key: report[key]
                for key in (
                    "stage",
                    "build",
                    "lifecycle",
                    "technical_passed",
                    "human_review_required",
                    "release_approved",
                    "mock",
                    "audited",
                )
            }
        stage = self.state["stage"]
        return {
            "stage": stage,
            "lifecycle": {"draft": "draft", "generated": "narration_ready"}.get(stage, "validated"),
            "build": None,
            "technical_passed": None,
            "human_review_required": True,
            "release_approved": False,
            "mock": self.profile.provider == "mock",
            "audited": False,
            "issues": self.issues,
        }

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
                scores = self._validate_assessment(out, sheet)
                report["weighted_score"] = float(scores.weighted())
            report["pending_listening_decisions"] = (
                0 if reviewed else len(sheet["words"]) + len(sheet["cues"])
            )
        if not mock and state["stage"] in {"approved", "published"}:
            self._validate_clearance(out)
        if state["stage"] == "published":
            sandbox = state["sandbox"]
            data = delivery.verified_index(self.store, sandbox)
            if catalogue.make_item(self.snapshot, state, out, sandbox) not in data["items"]:
                raise ValueError(
                    "Incomplete publication. Repeat publish or retire the pending version"
                )
        report.update(
            commercial_profile=self.profile.commercial_use and bool(self.profile.rights.strip()),
            clearance_recorded="clearance.json" in state["hashes"],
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
        lifecycle = state["stage"].replace(" ", "_")
        if lifecycle == "approved_for_generation":
            lifecycle = "validated"
        elif lifecycle == "quality_checked":
            lifecycle = "awaiting_human_review" if report["audited"] else "qa_passed"
        elif lifecycle == "published" and state.get("sandbox"):
            lifecycle = "sandbox_exported"
        elif mock and lifecycle in {"human_reviewed", "approved"}:
            lifecycle = "sandbox_" + lifecycle
        report["lifecycle"] = lifecycle if report["technical_passed"] else "qa_failed"
        return report

    def _record_review(self, out, files, stage, by="", *, retire=(), **data):
        """Stage new records and retain superseded evidence outside the active build."""
        with TemporaryDirectory(dir=self.dir, prefix="review-") as folder:
            pending = Path(folder)
            hashes = {**self.state["hashes"]}
            for name, value in files.items():
                if name == "review.html":
                    (pending / name).write_text(value, encoding="utf8")
                else:
                    save(pending / name, value)
                hashes[name] = checksum(pending / name)
            for name in retire:
                hashes.pop(name, None)
            existing = set(files).union(retire)
            if any(
                (out / name).is_symlink()
                or ((out / name).exists() and name not in self.state["hashes"])
                for name in existing
            ):
                raise ValueError("Preserve untracked review evidence before continuing")
            original = self.state
            if read(self.file) != original:
                raise ValueError("Review state changed. Reload before continuing")
            if (
                hashes == self.state["hashes"]
                and self.state["stage"] == stage
                and all(self.state.get(k) == v for k, v in data.items())
            ):
                return
            previous = self.dir / "review-history" / out.name / uuid4().hex
            old = existing.intersection(self.state["hashes"])
            moved, written = [], []
            if old:
                # Persist the last complete index alongside the original files. A
                # forced process exit leaves a recoverable, never auto-approved copy.
                save(previous / "state.json", self.state)
            try:
                for name in sorted(old):
                    (out / name).replace(previous / name)
                    moved.append(name)
                for name in files:
                    (pending / name).replace(out / name)
                    written.append(name)
                self.transition(stage, by, hashes=hashes, **data)
            except BaseException:
                # Never roll back files if the atomic state replacement succeeded.
                if read(self.file) == original:
                    for name in written:
                        (out / name).unlink(missing_ok=True)
                    for name in moved:
                        (previous / name).replace(out / name)
                raise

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
        sheet.update(
            watch=notes, rejected_segments=blocked, title=self.m.title, weights=release.WEIGHTS
        )
        timing = report.get("pacing", {})
        sheet["rests"] = [
            {**rest, "at_s": item["at_s"]}
            for rest, item in zip(timing.get("rests", []), timing.get("passages", []), strict=False)
        ]
        self._record_review(
            out,
            {
                "evidence.json": evidence,
                "cross-checks.json": comparisons,
                "sheet.json": sheet,
                "review.html": player(sheet),
            },
            "quality checked",
            retire=("assessment.json", "clearance.json"),
            audited=True,
            listener=None,
            notes=None,
            approver=None,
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
        release.independent(self.state["editor"], self.state["listener"])
        checked = quality.validate_review(
            read(out / "assessment.json"), sheet, self.state["listener"]
        )
        return release.Listening.model_validate(checked["listening"])

    def clearance(self):
        """A blank form with fingerprints for this reviewed script and delivery."""
        self._sheet(self.verified())
        return release.template(self.snapshot, self.state)

    def _validate_clearance(self, out):
        if "clearance.json" not in self.state["hashes"] or not self.state.get("approver"):
            raise ValueError("Missing clearance or approver")
        release.validate(
            read(out / "clearance.json"), self.snapshot, self.state, self.state["approver"]
        )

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
            release.independent(self.state["editor"], by)
            result = quality.validate_review(assessment, sheet, by)
            return self._record_review(
                out, {"assessment.json": result}, "human reviewed", by, listener=by, notes=notes
            )
        self.transition("human reviewed", by, listener=by, notes=notes)

    def approve(self, by: str, clearance=None):
        self.require("human reviewed")
        self.reviewer(by)
        if self.store.cfg.separate_approver and by in {
            self.state["editor"],
            self.state["listener"],
        }:
            raise ValueError("Requires a separate approver")
        out = self._reviewed()
        if self.profile.provider != "mock":
            proof = release.validate(clearance, self.snapshot, self.state, by)
            return self._record_review(out, {"clearance.json": proof}, "approved", by, approver=by)
        self.transition("approved", by, approver=by)

    def _package(self, root, out, item):
        dest = root / self.job
        if dest.parent.is_symlink() or dest.is_symlink():
            raise ValueError("Refusing symlinked publication destination")
        if dest.exists():
            if (
                (dest / "item.json").is_symlink()
                or not (dest / "item.json").is_file()
                or read(dest / "item.json") != item
            ):
                raise ValueError(
                    "Version already exists. Increment version or verify package integrity"
                )
        else:
            self.store.internal.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=self.store.internal) as tmp:
                stage = Path(tmp) / "package"
                stage.mkdir()
                for name in catalogue.ASSETS:
                    shutil.copyfile(out / name, stage / name)
                    if checksum(stage / name) != self.state["hashes"][name]:
                        raise ValueError("Asset changed during export")
                save(stage / "item.json", item)
                dest.parent.mkdir(parents=True, exist_ok=True)
                stage.rename(dest)
        catalogue.package(root, item)

    def _receipt(self, item, out):
        proof = self.store.internal / "proofs" / f"{digest(item)}.json"
        receipt = {
            "revision": self.rev,
            "build": out.name,
            "hashes": self.state["hashes"],
            "approver": self.state["approver"],
            "editor": self.state["editor"],
            "listener": self.state["listener"],
        }
        if (
            proof.parent.is_symlink()
            or proof.is_symlink()
            or (proof.exists() and read(proof) != receipt)
        ):
            raise ValueError("Conflicting publication receipt")
        if not proof.exists():
            save(proof, receipt)

    def export(self, sandbox: bool = False):
        self.require("approved", "published")
        if self.state["stage"] == "published" and sandbox != self.state["sandbox"]:
            raise ValueError("Published releases cannot change destination")
        out = self._reviewed()
        if self.profile.provider != "mock":
            self._validate_clearance(out)
        root = self.store.sandbox if sandbox else self.store.public
        index = root / "catalogue.json"
        item = catalogue.make_item(self.snapshot, self.state, out, sandbox)
        if not index.exists():
            if (
                index.is_symlink()
                or root.is_symlink()
                or any(root.glob("*/v*/item.json"))
                or (not sandbox and any((self.store.internal / "proofs").glob("*.json")))
            ):
                raise ValueError("Missing catalogue. Restore the complete index from backup")
            # A durable empty index distinguishes a new workspace from a lost
            # catalogue, including after an interrupted first publication.
            save(index, {"schema_version": 1, "items": []})
        data = delivery.verified_index(self.store, sandbox)
        for prior in data["items"]:
            if (prior["id"], prior["version"]) == (item["id"], item["version"]):
                if prior != item:
                    raise ValueError("Version already exists. Increment version")
                return str(index)
        self._package(root, out, item)
        if not sandbox:
            self._receipt(item, out)
        # All bytes, receipts and local state precede catalogue visibility. If the
        # last atomic write is interrupted the same publish command can finish it.
        if self.state["stage"] != "published":
            self.transition("published", sandbox=sandbox)
        data["items"].append(item)
        save(index, data)
        return str(index)

    def retire(self):
        self.require("published", "retiring")
        self.state = _withdraw(self.store, self.file, self.state, self.m.id, self.m.version)


def _withdraw(store, path, state, slug, version):
    # Expired grants or fresh listening concerns must not prevent withdrawal.
    sandbox = state["sandbox"]
    root = store.sandbox if sandbox else store.public
    data = catalogue.load(root, sandbox)
    remaining = []
    for item in data["items"]:
        if (item["id"], item["version"]) != (slug, version):
            remaining.append(item)
        elif item["provenance"]["build"] != state["build"]:
            raise ValueError("This production does not own the listed version")
    if read(path) != state:
        raise ValueError("Review state changed. Reload before continuing")
    if state["stage"] != "retiring":
        state = _transition(path, state, "retiring")
    save(root / "catalogue.json", {**data, "items": remaining})
    return _transition(path, state, "retired")


def retire_version(store: Store, slug: str, version: int):
    """Withdraw a live version using the local journal, even without voice credentials."""
    TypeAdapter(scripts.Slug).validate_python(slug)
    if type(version) is not int or version < 1:
        raise ValueError("Invalid id or version")
    data = catalogue.load(store.public, False)
    base = store.private / slug / f"v{version}"
    item = next((i for i in data["items"] if (i["id"], i["version"]) == (slug, version)), None)
    if base.resolve() != base:
        raise ValueError("Unexpected production location")
    if item:
        receipt = store.internal / "proofs" / f"{digest(item)}.json"
        if receipt.is_symlink() or receipt.parent.is_symlink():
            raise ValueError("Unexpected receipt location")
        proof = read(receipt)
        revision = proof.get("revision") if isinstance(proof, dict) else None
        if (
            not isinstance(revision, str)
            or not re.fullmatch("[0-9a-f]{64}", revision)
            or (proof.get("build") != item["provenance"]["build"])
        ):
            raise ValueError("Invalid publication receipt")
        path = base / revision / "state.json"
    else:
        # Recover a cancelled publication just before its final index write,
        # or a withdrawal after removing the entry and before finishing the journal.
        pending = []
        for candidate in base.glob("*/state.json"):
            if candidate.resolve() != candidate:
                continue
            journal = read(candidate)
            if (
                journal.get("stage") in {"retiring", "published"}
                and journal.get("sandbox") is False
            ):
                pending.append(candidate)
        if len(pending) != 1:
            raise ValueError("No matching live version or pending withdrawal")
        path = pending[0]
    if path.resolve() != path:
        raise ValueError("Unexpected production location")
    state = read(path)
    if state.get("stage") not in {"published", "retiring"} or state.get("sandbox") is not False:
        raise ValueError("Version is not a live production")
    return _withdraw(store, path, state, slug, version)["stage"]
