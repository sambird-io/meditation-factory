"""Small creator-facing commands. Every command emits one JSON result per item."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from . import __version__, audio, catalogue, consistency, learning, pacing, recordings, score
from .engine import Production, retire_version
from .scripts import Manifest, Slug, draft
from .workspace import Store, Workspace, read, read_state, save


def parser():
    p = argparse.ArgumentParser(
        prog="meditate", description="Produce and review guided audio locally."
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument(
        "-w",
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Directory containing workspace.json",
    )
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("init", help="Create a private workspace with free defaults")
    schema = sub.add_parser("schema", help="Print a JSON Schema without opening a workspace")
    schema.add_argument("contract", choices=["manifest", "workspace", "catalogue"])
    sub.add_parser("list", help="Browse recorded revisions")
    compare = sub.add_parser(
        "benchmark", help="Compare local voice-led recordings without a workspace"
    )
    compare.add_argument("files", nargs="+", type=Path)
    new = sub.add_parser("new", help="Draft a brief or import paragraphs")
    new.add_argument("slug")
    new.add_argument("brief")
    new.add_argument("--script", type=Path)
    new.add_argument("--seconds", type=float)
    new.add_argument("--timing", choices=["target", "natural"])
    new.add_argument("--purpose", choices=sorted(pacing.PRESETS))
    guided = sub.add_parser(
        "score", help="Import an authored guided practice and its listener actions"
    )
    guided.add_argument("slug")
    guided.add_argument("--source", type=Path, required=True)
    guided.add_argument("--voice")
    guided.add_argument("--bed")
    for action, help_text in {
        "plan": "Check a script and print performance cues before synthesis or recording",
        "prepare": "Import an existing, authorised continuous mono performance",
        "inspect": "Check local takes and practice time before mixing, without speech requests",
        "sample": "Audition consecutive recorded passages locally, before rendering",
        "audit": "Align the complete delivery file and prepare a listening worksheet",
        "watch": "Record a voice-specific finding and optionally reject a take",
        "history": "Compare build costs, retakes and quality across revisions",
        "show": "Read the script, directions and current stage",
        "estimate": "Dry run with cache, budget and timing estimates",
        "review": "Confirm editorial review of this revision",
        "authorize": "Approve generation up to a total per job in USD",
        "render": "Resume or produce approved jobs",
        "preview": "Locate an assembled file or an individual take",
        "status": "Show lifecycle and approval status for the current revision",
        "qa": "Verify the build, automated checks, listening review and release status",
        "cost": "Inspect reservations and provider usage",
        "listen": "Record a completed human listening assessment",
        "approve": "Sign off the finished recording for publication",
        "clearance": "Write an unsigned, build-specific clearance form",
        "publish": "Export a reviewed package and update the catalogue",
        "retire": "Remove a published version from the catalogue",
    }.items():
        cmd = sub.add_parser(action, help=help_text)
        cmd.add_argument(
            "ids", nargs="+" if action in {"estimate", "render", "authorize", "review"} else 1
        )
        if action in {"review", "listen", "approve", "watch"}:
            cmd.add_argument("--by", required=True)
        if action == "authorize":
            cmd.add_argument(
                "--max-usd",
                required=True,
                help="Cumulative limit for EACH id/version including retries",
            )
        if action in {"render", "estimate", "authorize"}:
            cmd.add_argument("--redo", action="append", metavar="SEGMENT")
        if action == "prepare":
            cmd.add_argument("--lead-in", type=float, default=0)
            cmd.add_argument(
                "--holds",
                type=Path,
                help="JSON intervals for extending quiet moments in the source",
            )
            cmd.add_argument("--source", type=Path, required=True)
            cmd.add_argument("--windows", type=Path)
            cmd.add_argument("--segment")
        if action == "sample":
            cmd.add_argument("--first", required=True)
            cmd.add_argument("--last", required=True)
            cmd.add_argument("--dry", action="store_true")
        if action == "watch":
            cmd.add_argument("--word", required=True)
            cmd.add_argument("--notes", required=True)
            cmd.add_argument("--reject-segment")
        if action == "audit":
            inputs = cmd.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--evidence", type=Path)
            inputs.add_argument("--model", type=Path)
            cmd.add_argument(
                "--cross-check",
                type=Path,
                action="append",
                default=[],
                help="Additional full-file evidence JSON. Repeat for each cross-check.",
            )
        if action == "listen":
            cmd.add_argument("--assessment", type=Path)
            cmd.add_argument("--notes", required=True)
        if action == "approve":
            cmd.add_argument("--clearance", type=Path)
        if action == "clearance":
            cmd.add_argument("--out", type=Path, required=True)
        if action == "retire":
            cmd.add_argument(
                "--version",
                type=int,
                help="Withdraw a live version without a voice or current manifest",
            )
        if action == "publish":
            cmd.add_argument("--sandbox", action="store_true")
        if action == "preview":
            cmd.add_argument("--segment")
        if action == "qa":
            cmd.add_argument("--require-approval", action="store_true")
    return p


def emit(data):
    print(json.dumps(data, ensure_ascii=False, allow_nan=False), flush=True)


def run_item(p: Production, args):
    match args.action:
        case "show":
            return {"stage": p.state["stage"], "manifest": p.m.model_dump()}
        case "estimate":
            return p.estimate(args.redo)
        case "review":
            p.review(args.by)
        case "authorize":
            p.authorize(Decimal(args.max_usd), args.redo)
        case "render":
            return p.produce(args.redo)
        case "inspect":
            return p.inspect()
        case "sample":
            return p.sample(args.first, args.last, dry=args.dry)
        case "preview":
            if args.segment:
                for name, _, key in p.take_keys():
                    if name == args.segment and p.cached(key):
                        return {"path": str(p.cache / f"{key}.wav")}
                raise ValueError("No cached take for this segment")
            report = p.qa()
            return {
                "path": str(p.dir / p.state["build"] / "mobile.mp3"),
                "technical_passed": report["technical_passed"],
                "human_review_required": report["human_review_required"],
                "release_approved": report["release_approved"],
            }
        case "status":
            return p.status()
        case "qa":
            return p.qa()
        case "watch":
            return learning.record(p, args.word, args.notes, args.by, args.reject_segment)
        case "audit":
            comparisons = [read(path) for path in args.cross_check]
            if args.evidence:
                return p.audit(read(args.evidence), comparisons)
            from .transcribe import transcribe

            p.require("quality checked", "human reviewed", "approved")
            try:
                evidence = transcribe(
                    p.verified() / "mobile.mp3", args.model, p.m.language, audio._binary()
                )
            except ImportError as exc:
                raise ValueError("Install the asr extra or supply --evidence") from exc
            return p.audit(evidence, comparisons)
        case "listen":
            p.listen(args.by, args.notes, read(args.assessment) if args.assessment else None)
        case "approve":
            p.approve(args.by, read(args.clearance) if args.clearance else None)
        case "clearance":
            document = p.clearance()
            with args.out.open("x", encoding="utf8") as f:
                json.dump(document, f, ensure_ascii=False, indent=2)
            return {"unsigned": str(args.out)}
        case "publish":
            return {"catalogue": p.export(args.sandbox)}
        case "retire":
            p.retire()
    return {"id": p.m.id, "stage": p.state["stage"]}


def run(args):
    if args.action == "schema":
        model = {"manifest": Manifest, "workspace": Workspace, "catalogue": catalogue.Catalogue}
        emit(model[args.contract].model_json_schema())
        return 0
    if args.action == "benchmark":
        for path in args.files:
            path = path.resolve(strict=True)
            result = consistency.benchmark(path)
            meter = audio._measure("-i", str(path))
            emit({"file": path.name, **result, **meter})
        return 0
    root = args.workspace.resolve()
    if args.action == "init":
        path = root / "workspace.json"
        if path.exists():
            raise ValueError("Workspace already exists")
        save(path, Workspace().model_dump(mode="json"))
        emit({"workspace": str(path)})
        return 0
    store = Store(root)
    store.internal.mkdir(exist_ok=True)
    import fcntl

    with (store.internal / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "list":
            for path in sorted(store.private.glob("*/v*/*/state.json")):
                emit(
                    {
                        "revision": str(path.parent.relative_to(store.private)),
                        "stage": read_state(path)["stage"],
                    }
                )
            return 0
        if args.action in {"new", "score"}:
            if args.action == "score":
                m = score.parse(
                    args.slug,
                    args.source.read_text(encoding="utf8"),
                    store.cfg.editorial,
                    voice=args.voice,
                    bed=args.bed,
                )
                report = score.preflight(m, store.cfg, store.root)
                if report["issues"]:
                    raise ValueError(" / ".join(report["issues"]))
            else:
                text = args.script.read_text(encoding="utf8") if args.script else None
                m = draft(
                    args.slug, args.brief, store.cfg.editorial, text=text, target_s=args.seconds
                )
                if args.timing:
                    m.timing = args.timing
                if args.purpose:
                    m.purpose = args.purpose
            path = root / f"{m.id}.json"
            if path.exists():
                raise ValueError("File exists. Choose a new id")
            save(path, m.model_dump(mode="json"))
            emit({"manifest": str(path)})
            return 0
        if getattr(args, "redo", None) and len(args.ids) != 1:
            raise ValueError("Select a single production for --redo")
        if (args.action == "clearance" or getattr(args, "clearance", None)) and len(args.ids) != 1:
            raise ValueError("Select one recording per clearance")
        failed = False
        for slug in args.ids:
            name = TypeAdapter(Slug).validate_python(slug)
            if args.action == "retire" and args.version is not None:
                emit({"job": name, "stage": retire_version(store, name, args.version)})
                continue
            m = Manifest.model_validate_json((root / f"{name}.json").read_bytes())
            if m.id != name:
                raise ValueError("Manifest id must match filename")
            if args.action == "plan":
                result = score.preflight(m, store.cfg, store.root)
            elif args.action == "cost":
                # Reconciliation must work even after a voice, key or source is lost.
                result = store.costs(f"{name}/v{m.version}", m.target_s)
            elif args.action == "prepare":
                result = recordings.prepare(
                    store,
                    m,
                    args.source,
                    read(args.windows) if args.windows else [],
                    args.segment,
                    lead_in_s=args.lead_in,
                    holds=read(args.holds) if args.holds else None,
                )
            elif args.action == "history":
                result = {"builds": list(learning.history(store, slug))}
            else:
                result = run_item(Production(store, m), args)
            emit({"job": slug, **result})
            failed |= result.get("passed") is False or bool(result.get("issues"))
            if args.action == "qa" and args.require_approval:
                failed |= not result["release_approved"]
        return int(failed)


def main(argv=None):
    try:
        return run(parser().parse_args(argv))
    except ValidationError as exc:
        message = str(exc.errors(include_input=False, include_url=False, include_context=False))
    except BlockingIOError:
        message = "Workspace is busy"
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, InvalidOperation) as exc:
        message = str(exc) or type(exc).__name__
    print(json.dumps({"error": message}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
