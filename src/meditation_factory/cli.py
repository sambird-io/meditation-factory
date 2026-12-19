"""Small creator-facing commands. Every command emits one JSON result per item."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .engine import Production
from .scripts import Manifest, Slug, draft
from .workspace import Store, Workspace, read, save


def parser():
    p = argparse.ArgumentParser(
        prog="meditate", description="Produce and review guided audio locally."
    )
    p.add_argument(
        "-w",
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Directory containing workspace.json",
    )
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("init", help="Create a private workspace with free defaults")
    sub.add_parser("list", help="Browse recorded revisions")
    new = sub.add_parser("new", help="Draft a brief or import paragraphs")
    new.add_argument("slug")
    new.add_argument("brief")
    new.add_argument("--script", type=Path)
    new.add_argument("--seconds", type=float)
    for action, help_text in {
        "show": "Read the script, directions and current stage",
        "estimate": "Dry run with cache, budget and timing estimates",
        "review": "Confirm editorial review of this revision",
        "authorize": "Approve generation up to a total per job in USD",
        "render": "Resume or produce approved jobs",
        "preview": "Locate an assembled file or an individual take",
        "qa": "Inspect technical checks",
        "cost": "Inspect reservations and provider usage",
        "listen": "Record a completed human listening assessment",
        "approve": "Sign off the finished recording for publication",
        "publish": "Export a reviewed package and update the catalogue",
        "retire": "Remove a published version from the catalogue",
    }.items():
        cmd = sub.add_parser(action, help=help_text)
        cmd.add_argument(
            "ids", nargs="+" if action in {"estimate", "render", "authorize", "review"} else 1
        )
        if action in {"review", "listen", "approve"}:
            cmd.add_argument("--by", required=True)
        if action == "authorize":
            cmd.add_argument(
                "--max-usd",
                required=True,
                help="Cumulative limit for EACH id/version including retries",
            )
        if action == "render":
            cmd.add_argument("--redo", action="append", metavar="SEGMENT")
        if action == "listen":
            cmd.add_argument("--notes", required=True)
        if action == "publish":
            cmd.add_argument("--sandbox", action="store_true")
        if action == "preview":
            cmd.add_argument("--segment")
    return p


def emit(data):
    print(json.dumps(data, ensure_ascii=False, allow_nan=False), flush=True)


def run_item(p: Production, args):
    match args.action:
        case "show":
            return {"stage": p.state["stage"], "manifest": p.m.model_dump()}
        case "estimate":
            return p.estimate()
        case "review":
            p.review(args.by)
        case "authorize":
            p.authorize(Decimal(args.max_usd))
        case "render":
            return p.produce(args.redo)
        case "cost":
            return p.costs()
        case "preview":
            if args.segment:
                for name, _, key in p.take_keys():
                    if name == args.segment and p.cached(key):
                        return {"path": str(p.cache / f"{key}.wav")}
                raise ValueError("No cached take for this segment")
            if not p.state.get("build"):
                raise ValueError("Render first")
            return {"path": str(p.dir / p.state["build"] / "mobile.mp3")}
        case "qa":
            if not p.state.get("build"):
                raise ValueError("Render first")
            return read(p.dir / p.state["build"] / "quality.json")
        case "listen":
            p.listen(args.by, args.notes)
        case "approve":
            p.approve(args.by)
        case "publish":
            return {"catalogue": p.export(args.sandbox)}
        case "retire":
            p.retire()
    return {"id": p.m.id, "stage": p.state["stage"]}


def run(args):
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
                        "stage": read(path)["stage"],
                    }
                )
            return 0
        if args.action == "new":
            text = args.script.read_text(encoding="utf8") if args.script else None
            m = draft(args.slug, args.brief, store.cfg.editorial, text=text, target_s=args.seconds)
            path = root / f"{m.id}.json"
            if path.exists():
                raise ValueError("File exists. Choose a new id")
            save(path, m.model_dump(mode="json"))
            emit({"manifest": str(path)})
            return 0
        if getattr(args, "redo", None) and len(args.ids) != 1:
            raise ValueError("Select a single production for --redo")
        failed = False
        for slug in args.ids:
            name = TypeAdapter(Slug).validate_python(slug)
            m = Manifest.model_validate_json((root / f"{name}.json").read_bytes())
            if m.id != name:
                raise ValueError("Manifest id must match filename")
            result = run_item(Production(store, m), args)
            emit({"job": slug, **result})
            failed |= result.get("passed") is False or bool(result.get("issues"))
        return int(failed)


def main(argv=None):
    try:
        return run(parser().parse_args(argv))
    except ValidationError as exc:
        message = str(exc.errors(include_input=False, include_url=False, include_context=False))
    except BlockingIOError:
        message = "Workspace is busy"
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired, InvalidOperation) as exc:
        message = str(exc) or type(exc).__name__
    print(json.dumps({"error": message}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
