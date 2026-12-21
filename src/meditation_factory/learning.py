"""Private, append-only voice notes and per-build trends. No automatic promotion."""

from decimal import Decimal

from .quality import tokens
from .workspace import digest, now, read, save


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
    if reject_segment is not None:
        if not p.state.get("build") or reject_segment not in {s.id for s in matches}:
            raise ValueError("Choose a rendered segment containing this word")
        rejected = p.state["sources"][reject_segment]["sha256"]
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
    }
    save(_folder(p.store, p.snapshot["voice"], p.m.language) / f"{digest(row)}.json", row)
    return row


def findings(p):
    return lookup(p.store, p.snapshot["voice"], p.m, p.state)


def lookup(store, voice, m, state):
    terms = {t for s in m.segments for t in tokens(s.text)}
    takes = {s["sha256"]: key for key, s in state.get("sources", {}).items()}
    notes = {}
    rejected = set()
    for path in sorted(_folder(store, voice, m.language).glob("*.json")):
        entry = read(path)
        if digest(entry) != path.stem:
            raise ValueError("Voice finding changed. Restore the original record")
        if entry["word"] in terms:
            notes.setdefault(entry["word"], []).append(entry["note"])
        if entry["rejected_take"] in takes:
            rejected.add(takes[entry["rejected_take"]])
    return {t: " / ".join(items) for t, items in notes.items()}, sorted(rejected)


def history(store, slug):
    """Compare like-for-like segments within a voice. Never impute a listener score."""
    rows = []
    for path in (store.private / slug).glob("v*/*/*/production.json"):
        out = path.parent
        entry = read(path)
        sheet = read(out / "sheet.json") if (out / "sheet.json").exists() else {}
        state = read(out.parent / "state.json")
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
        "takes": {
            s.id: {"script": digest(s.text), "sha256": p.state["sources"][s.id]["sha256"]}
            for s in p.m.segments
        },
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
