"""Private, append-only voice notes and per-build trends. No automatic promotion."""

from decimal import Decimal

from .quality import tokens
from .workspace import digest, now, read, read_state, save


def _folder(store, voice, language):
    # Keep findings across speed, dictionary, prompt and script revisions.
    return store.private / "learning" / digest([voice, language.casefold()])


def record(p, term, note, by, reject_segment=None):
    p.reviewer(by)
    words = tokens(term)
    if len(words) != 1 or not note.strip():
        raise ValueError("Supply a single word and listening note")
    word = words[0]
    matches = [s for s in p.m.segments if word in tokens(s.text)]
    if not matches:
        raise ValueError("Choose a word from the original script")
    rejected = None
    pcm = None
    if reject_segment is not None:
        if not p.state.get("build") or reject_segment not in {s.id for s in matches}:
            raise ValueError("Choose a rendered segment containing this word")
        p._checked_files()
        rejected = p.state["sources"][reject_segment]["sha256"]
        pcm = p.state["sources"][reject_segment]["pcm_sha256"]
    row = {
        "version": 1,
        "time": now(),
        "by": by,
        "job": p.job,
        "build": p.state.get("build"),
        "audio": p.state.get("hashes", {}).get("mobile.mp3"),
        "segment": reject_segment,
        "word": word,
        "note": note.strip(),
        "rejected_take": rejected,
        "rejected_pcm": pcm,
    }
    save(_folder(p.store, p.snapshot["voice"], p.m.language) / f"{digest(row)}.json", row)
    return row


def _sources(m, state):
    sources = state.get("sources")
    if not isinstance(sources, dict) or sources.keys() != {s.id for s in m.segments}:
        raise ValueError("Incomplete narration sources")
    try:
        return {
            s.id: {
                "script": digest(s.text),
                "sha256": sources[s.id]["sha256"],
                "pcm_sha256": sources[s.id]["pcm_sha256"],
            }
            for s in m.segments
        }
    except (TypeError, KeyError):
        raise ValueError("Invalid narration sources") from None


def check_sources(m, state, out):
    if _sources(m, state) != read(out / "production.json").get("takes"):
        raise ValueError("Narration sources differ from production evidence")


def _entries(root):
    try:
        folders = sorted(root.iterdir())
    except FileNotFoundError:
        if root.is_symlink():
            raise ValueError("Unexpected voice history location") from None
        return
    if root.is_symlink():
        raise ValueError("Unexpected voice history location")
    for folder in folders:
        if folder.is_symlink():
            raise ValueError("Unexpected voice history location")
        if not folder.is_dir():
            continue
        # glob would silently suppress a read error in another voice's history.
        for path in sorted(folder.iterdir()):
            if path.suffix != ".json":
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError("Invalid voice finding")
            yield path


def findings(p):
    return lookup(p.store, p.snapshot["voice"], p.m, p.state)


def lookup(store, voice, m, state):
    terms = {t for s in m.segments for t in tokens(s.text)}
    sources = _sources(m, state)
    takes = {s["sha256"]: key for key, s in sources.items()}
    pcm = {s["pcm_sha256"]: key for key, s in sources.items()}
    notes = {}
    rejected = set()
    # Editorial notes follow one language and speaker. An explicitly rejected
    # waveform must stay blocked even if re-imported under another profile.
    local = _folder(store, voice, m.language)
    for path in _entries(local.parent):
        entry = read(path)
        if digest(entry) != path.stem:
            raise ValueError("Voice finding changed. Restore the original record")
        if path.parent == local and entry["word"] in terms:
            notes.setdefault(entry["word"], []).append(entry["note"])
        if entry["rejected_take"] in takes:
            rejected.add(takes[entry["rejected_take"]])
        if entry.get("rejected_pcm") in pcm:
            rejected.add(pcm[entry["rejected_pcm"]])
    return {t: " / ".join(items) for t, items in notes.items()}, sorted(rejected)


def history(store, slug):
    """Compare like-for-like segments within a voice. Never impute a listener score."""
    rows = []
    for path in (store.private / slug).glob("v*/*/*/production.json"):
        out = path.parent
        entry = read(path)
        sheet = read(out / "sheet.json") if (out / "sheet.json").exists() else {}
        state = read_state(out.parent / "state.json")
        current = state.get("build") == out.name
        review = read(out / "assessment.json") if (out / "assessment.json").exists() else {}
        if review.get("sheet") != digest(sheet) or (current and not state.get("listener")):
            review = {}
        rows.append(
            {
                **entry,
                "build": out.name,
                "stage": state["stage"] if current else "superseded",
                "alignment": sheet.get("summary"),
                "listener_scores": review.get("scores"),
            }
        )
    previous = {}
    for row in sorted(rows, key=lambda r: r["time"]):
        voice = row.pop("voice")
        takes = row.pop("takes")
        old = previous.get(voice, {})
        comparable = [k for k, t in takes.items() if k in old and t["script"] == old[k]["script"]]
        changed = [k for k in comparable if takes[k]["sha256"] != old[k]["sha256"]]
        row.update(
            replaced=changed,
            comparable=len(comparable),
            replacement_rate=len(changed) / len(comparable) if comparable else None,
        )
        previous[voice] = takes
        yield row


def production(p, report, generated, before):
    totals = p.costs(report["duration_s"])
    new = [r for r in totals["usage"] if r["time"] >= before]
    settings = p.snapshot.get("reported_settings", p.profile.model_dump())
    return {
        "time": now(),
        "job": p.job,
        "voice": p.snapshot["voice"],
        "profile": p.m.narration,
        "provider": p.profile.provider,
        "model": settings.get("model"),
        "speed": settings.get("speed"),
        "stability": settings.get("stability"),
        "clicks_softened": sum(
            bool(event["attenuation_db"])
            for take in report.get("takes", [])
            for event in take.get("source", {}).get("impulses", [])
        ),
        "loudest_rest_floor_dbfs": max(
            (rest["mobile"]["floor_dbfs"] for rest in report.get("rests", [])), default=None
        ),
        "hiss_probes": len(report.get("hiss_probes", [])),
        "loudest_hiss_dbfs": max(
            (max(row["mobile_dbfs"], row["master_dbfs"]) for row in report.get("hiss_probes", [])),
            default=None,
        ),
        "hiss_reduction_db": p.store.cfg.mastering.hiss_reduction_db,
        "close_mic": p.store.cfg.mastering.close_mic,
        "tail_reduction_db": p.store.cfg.mastering.tail_reduction_db,
        "voice_compression": p.store.cfg.mastering.voice_compression,
        "tone_match": p.store.cfg.mastering.tone_match,
        "voice_range_db": p.store.cfg.mastering.voice_range_db,
        "consistency": {
            key: value
            for key, value in report.get("consistency", {}).get("mobile.mp3", {}).items()
            if key != "passages"
        },
        "generated_or_imported": generated,
        "takes": _sources(p.m, p.state),
        "technical_passed": report["passed"],
        "pacing": report["pacing"],
        "reserved_usd": str(sum((Decimal(r["reserved_usd"]) for r in new), Decimal(0))),
        "job_reserved_usd": totals["job_reserved_usd"],
        "requests": len(new),
        "reported_usd": str(sum((Decimal(r["reported_usd"]) for r in new), Decimal(0)))
        if new and all(r.get("reported_usd") is not None for r in new)
        else None,
        "pending_requests": sum(r["status"] == "pending" for r in totals["usage"]),
    }
