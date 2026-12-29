"""Exercise the public CLI with real codecs, and failure paths with fake providers."""

from decimal import Decimal
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import ValidationError

from meditation_factory import learning, quality, release, voices
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import draft
from meditation_factory.voices import Mock, TransientError
from meditation_factory.workspace import Store, Workspace, checksum, digest, read, save


def test_cli_end_to_end(tmp_path):
    def cmd(*args):
        return main(["-w", str(tmp_path), *args])

    assert cmd("init") == 0
    assert cmd("new", "morning", "A morning practice", "--seconds", "120") == 0
    script = tmp_path / "script.txt"
    script.write_text("Notice your feet.\n\nFeel the ground.")
    assert cmd("new", "sit", "Short practice", "--script", str(script), "--seconds", "8") == 0
    assert cmd("estimate", "sit", "morning") == 0
    assert not (tmp_path / "private").exists()
    assert cmd("publish", "sit", "--sandbox") == 2
    assert cmd("render", "sit") == 2
    assert cmd("review", "sit", "--by", "editor") == 0
    assert cmd("authorize", "sit", "--max-usd", "0") == 0
    assert cmd("render", "sit") == 0
    assert cmd("qa", "sit") == 0
    assert cmd("qa", "sit", "--require-approval") == 1
    assert cmd("preview", "sit") == 0
    assert cmd("preview", "sit", "--segment", "s01") == 0
    assert cmd("approve", "sit", "--by", "editor") == 2
    assert cmd("listen", "sit", "--by", "editor", "--notes", "Test only") == 0
    assert cmd("approve", "sit", "--by", "editor") == 0
    assert cmd("publish", "sit") == 2
    assert cmd("publish", "sit", "--sandbox") == 0
    assert cmd("qa", "sit", "--require-approval") == 1
    root = tmp_path / "sandbox"
    (item,) = read(root / "catalogue.json")["items"]
    assert item["status"] == "sandbox"
    assert not {"brief", "objective", "narration", "notes"}.intersection(item)
    for asset in item["assets"].values():
        assert checksum(root / asset["path"]) == asset["sha256"]
    assert cmd("retire", "sit") == 0
    assert not read(root / "catalogue.json")["items"]
    assert cmd("publish", "sit", "--sandbox") == 2
    assert not (tmp_path / "published").exists()


class Metered(Mock):
    paid = True
    calls: ClassVar[list[str]] = []
    fail_at: ClassVar[set[int]] = set()

    def estimate(self, line):
        return Decimal("0.10")

    def speak(self, line, path):
        self.calls.append(line.text)
        if len(self.calls) in self.fail_at:
            raise TransientError("interrupted")
        super().speak(line, path)
        return {"character-cost": len(line.text), "reported_usd": None}


def fake_render(clips, pauses, layers, settings, out, root, title):
    (out / "mobile.mp3").write_bytes(b"test fixture")
    return {"passed": True, "issues": [], "duration_s": 12.0}


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr("meditation_factory.engine.time.sleep", lambda _: None)
    Metered.calls = []
    Metered.fail_at = set()

    def create(*, retries=0, month="2", amount="1", **updates):
        save(
            tmp_path / "workspace.json",
            {
                "voices": {
                    "default": {
                        "provider": "metered",
                        "commercial_use": True,
                        "rights": "test tones only",
                    }
                },
                "budget": {"job_usd": amount, "month_usd": month, "retries": retries},
                "separate_approver": True,
            },
        )
        store = Store(tmp_path)
        m = draft(
            "sit",
            "Grounding",
            store.cfg.editorial,
            text="Rest here.\n\nNotice one sound.",
            target_s=12,
        )
        return Production(
            store,
            m.model_copy(update=updates),
            renderer=fake_render,
            providers={"metered": Metered},
        )

    return create


def authorize(p, cap="1"):
    p.review("editor")
    p.authorize(Decimal(cap))
    return p


def test_resume_and_cache(job):
    p = authorize(job())
    Metered.fail_at = {2}
    with pytest.raises(TransientError):
        p.produce()
    resumed = job()
    assert resumed.estimate()["uncached"] == 1
    assert resumed.produce()["passed"]
    assert len(Metered.calls) == 3
    assert Decimal(resumed.costs()["job_reserved_usd"]) == Decimal("0.30")
    assert len([r for r in resumed.costs()["usage"] if r["status"] == "pending"]) == 1
    assert resumed.estimate()["uncached"] == 0
    changed = job(ambience="rain")
    assert changed.estimate()["uncached"] == 0
    assert changed.state["stage"] == "draft"
    segments = p.m.segments
    segments[0] = segments[0].model_copy(update={"text": "Let yourself settle."})
    assert job(segments=segments).estimate()["uncached"] == 1
    resumed.produce(["s02"])
    assert len(Metered.calls) == 4
    assert Metered.calls[-1] == "Notice one sound."
    with pytest.raises(ValueError, match="Unknown segment"):
        resumed.produce(["missing"])


@pytest.mark.parametrize(
    "cap,amount,month",
    [("0", "1", "1"), ("0.19", "1", "1"), ("1", "0.19", "1"), ("1", "1", "0.19")],
)
def test_spend_before_network(job, cap, amount, month):
    with pytest.raises(ValueError):
        authorize(job(amount=amount, month=month), cap)
    assert not Metered.calls


def test_month_shared_across_jobs(job):
    authorize(job(month="0.30")).produce()
    with pytest.raises(ValueError, match="Monthly"):
        authorize(
            job(
                month="0.30",
                id="next",
                language="en-GB",
                segments=[s.model_copy(update={"text": "Now " + s.text}) for s in job().m.segments],
            )
        )
    assert len(Metered.calls) == 2


def test_retries_reserved_and_bounded(job):
    Metered.fail_at = {1, 2, 3}
    p = authorize(job(retries=1))
    with pytest.raises(TransientError):
        p.produce()
    assert len(Metered.calls) == 2
    assert p.costs()["attempts"] == 2


def test_budget_stops_retry(job):
    Metered.fail_at = {1, 2, 3}
    p = authorize(job(retries=3), "0.20")
    with pytest.raises(ValueError, match="Job spending"):
        p.produce()
    assert len(Metered.calls) == 2


def evidence(p):
    return {
        "audio_sha256": p.state["hashes"]["mobile.mp3"],
        "recogniser": "fixture",
        "words": [
            {"text": t, "confidence": 0.99, "start": i, "end": i + 0.3}
            for i, t in enumerate(["Rest", "here", "notice", "one", "sound"])
        ],
    }


def fixture_review(p):
    """Only the non-speech test double may use this simulated decision."""
    assert isinstance(p.voice, Metered)
    p.audit(evidence(p))
    sheet = read(p.dir / p.state["build"] / "sheet.json")
    return {
        "reviewed_by": "one",
        "sheet": digest(sheet),
        "whole_session": True,
        "heard_in_context": True,
        "unresolved": [],
        "listening": {
            "dimensions": {
                name: {"score": 9.5, "evidence": "Synthetic fixture only"}
                for name in release.WEIGHTS
            },
            "independent_human": True,
            "followed_practice": True,
            "would_return": True,
            "playback": "Test double",
            "return_reason": "Synthetic test only",
        },
        "scores": dict.fromkeys(quality.DIMENSIONS, 4),
        "decisions": {
            **{w["id"]: "heard as scripted" for w in sheet["words"]},
            **{c["id"]: "acceptable" for c in sheet["cues"]},
        },
        "reasons": {v["id"]: "Fixture only" for v in sheet["words"] + sheet["cues"]},
    }


def fixture_clearance(p):
    """Simulate permission only for the synthetic non-speech double."""
    assert isinstance(p.voice, Metered)
    form = p.clearance()
    form["no_critical_defects"] = True
    fields = {"evidence": "Test tones only", "by": "test", "verified_on": "2025-01-01"}
    for key in ("editorial", "safeguarding"):
        form[key].update(fields)
    for item in form["assets"].values():
        item.update(
            **fields, scope="synthetic test only", commercial=True, valid_through="perpetual"
        )
    return form


def test_separation_tamper_and_revision(job):
    p = authorize(job())
    p.produce()
    p.listen("one", "Practice review", fixture_review(p))
    with pytest.raises(ValueError, match="separate"):
        p.approve("one")
    p.approve("two", fixture_clearance(p))
    with pytest.raises(ValueError):
        job(title="Edited").export()
    (p.dir / p.state["build"] / "mobile.mp3").write_text("changed")
    with pytest.raises(ValueError, match="Checksum"):
        p.export()


@pytest.mark.parametrize(
    "fault",
    [
        "same person",
        "missing rubric",
        "not human",
        "did not follow",
        "reject",
        "missing evidence",
        "missing dimension",
        "too low",
        "rounding",
        "not finite",
        "out of range",
        "missing playback",
    ],
)
def test_weighted_human_gate(job, fault):
    p = authorize(job())
    p.produce()
    doc = fixture_review(p)
    heard = doc["listening"]
    ratings = heard["dimensions"]
    realism = ratings["Human vocal realism"]
    by = "one"
    match fault:
        case "same person":
            by = doc["reviewed_by"] = "ＥＤＩＴＯＲ"
        case "missing rubric":
            del doc["listening"]
        case "not human":
            heard["independent_human"] = False
        case "did not follow":
            heard["followed_practice"] = False
        case "reject":
            heard["would_return"] = False
        case "missing evidence":
            realism["evidence"] = "   "
        case "missing dimension":
            ratings.pop("Sound design")
        case "too low":
            for row in ratings.values():
                row["score"] = 10
            realism["score"] = 8.99
        case "rounding":
            realism["score"] = 9.4999
        case "not finite":
            realism["score"] = float("nan")
        case "out of range":
            realism["score"] = 10.1
        case "missing playback":
            heard["playback"] = " "
    with pytest.raises(ValueError):
        p.listen(by, "test", doc)
    assert p.qa()["human_review_required"]


@pytest.mark.parametrize(
    "fault",
    [
        "empty",
        "blank",
        "missing voice",
        "unlicensed",
        "stale",
        "expired",
        "future",
        "critical",
        "safeguarding",
        "same approver",
        "listener checked wording",
        "approver checked wording",
        "invisible editor",
        "wrong fingerprint",
        "worksheet",
        "unknown asset",
    ],
)
def test_build_clearance_is_required(job, fault):
    p = authorize(job())
    p.produce()
    p.listen("one", "test", fixture_review(p))
    proof = fixture_clearance(p)
    by = "two"
    voice = proof["assets"]["voice"]
    match fault:
        case "empty":
            proof = None
        case "blank":
            proof = p.clearance()
        case "missing voice":
            del proof["assets"]["voice"]
        case "unlicensed":
            voice["commercial"] = False
        case "stale":
            proof["build"] = "changed"
        case "expired":
            voice["valid_through"] = "2000-01-01"
        case "future":
            voice["verified_on"] = "2999-01-01"
        case "critical":
            proof["no_critical_defects"] = False
        case "safeguarding":
            proof["safeguarding"]["evidence"] = "  "
        case "same approver":
            by = " ONE  "
        case "listener checked wording":
            proof["editorial"]["by"] = "  On\u200be "
        case "approver checked wording":
            proof["editorial"]["by"] = " ＴＷＯ "
        case "invisible editor":
            proof["editorial"]["by"] = "\u200d"
        case "wrong fingerprint":
            voice["fingerprint"] = "not this voice"
        case "worksheet":
            proof["sheet_sha256"] = "different-sheet"
        case "unknown asset":
            proof["assets"]["other"] = voice
    with pytest.raises(ValueError):
        p.approve(by, proof)
    assert not p.qa()["release_approved"]


def test_other_beds_do_not_orphan_approval_and_private_profiles_cannot_release(job):
    p = authorize(job())
    p.produce()
    p.store.cfg.beds["unrelated"] = []
    same = Production(p.store, p.m, renderer=fake_render, providers={"metered": Metered})
    assert same.rev == p.rev
    p.store.cfg.voices[p.m.narration].commercial_use = False
    private = authorize(
        Production(p.store, p.m, renderer=fake_render, providers={"metered": Metered})
    )
    assert private.rev != p.rev and not private.estimate()["uncached"]
    private.produce()
    private.listen("one", "test", fixture_review(private))
    with pytest.raises(ValueError, match="Private voice"):
        private.approve("two", fixture_clearance(private))


def test_recheck_permissions_before_sync(job, tmp_path):
    from meditation_factory.delivery import Directory, sync

    p = authorize(job())
    p.produce()
    p.listen("one", "fixture", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    p.export()
    (p.dir / p.state["build"] / "clearance.json").write_text("{}")
    target = Directory(tmp_path / "delivery")
    with pytest.raises(ValueError, match="evidence"):
        sync(p.store, target)
    assert not target.root.exists()


def test_failed_gate(job):
    p = authorize(job())

    def failed(*args):
        return {**fake_render(*args), "duration_s": 90.0}

    p.renderer = failed
    assert not p.produce()["passed"]
    assert not p.qa()["technical_passed"] and not p.qa()["release_approved"]
    with pytest.raises(ValueError, match="quality gates"):
        p.listen("one", "Review")


def test_qa_separates_technical_pass_from_current_review_and_approval(job):
    p = authorize(job())
    with pytest.raises(ValueError, match="Render first"):
        p.qa()
    report = p.produce()
    assert report["technical_passed"] and not report["release_approved"]
    assert p.qa()["human_review_required"] and not p.qa()["audited"]
    review = fixture_review(p)
    assert p.qa()["audit_summary"]["matched"] == 5
    assert p.qa()["pending_listening_decisions"] == len(review["decisions"])
    assert p.qa()["human_review_required"] and not p.qa()["release_approved"]
    p.listen("one", "Test only", review)
    assert not p.qa()["human_review_required"] and not p.qa()["release_approved"]
    p.approve("two", fixture_clearance(p))
    assert p.qa()["release_approved"]
    assert p.qa()["weighted_score"] == 9.5
    assert p.qa()["pending_listening_decisions"] == 0
    p.audit(evidence(p))
    assert p.qa()["human_review_required"] and not p.qa()["release_approved"]
    learning.record(p, "sound", "Check the ending", "one")
    with pytest.raises(ValueError, match="New voice"):
        p.qa()


def test_versions(job):
    for version in [1, 2]:
        p = authorize(job(version=version))
        p.produce()
        p.listen("one", "Review", fixture_review(p))
        p.approve("two", fixture_clearance(p))
        path = Path(p.export())
        p.export()
    assert [i["version"] for i in read(path)["items"]] == [1, 2]
    assert len(Metered.calls) == 2


@pytest.mark.parametrize(
    "settings",
    [
        {"budget": {"job_usd": -1}},
        {"voices": {"default": {"speed": 2}}},
        {"publication": "../out"},
        {"unexpected": "typo"},
        {"budget": {"month_usd": "NaN"}},
    ],
)
def test_reject_configuration(settings):
    with pytest.raises(ValidationError):
        Workspace.model_validate(settings)


def test_eleven_contract(tmp_path, monkeypatch):
    import json

    import soundfile as sf

    requests = []

    class Transport:
        status = 200
        headers: ClassVar[dict] = {"character-cost": "5", "request-id": "test"}

        def __init__(self, host, timeout):
            assert host == "api.elevenlabs.io"

        def request(self, method, url, body, headers):
            assert method == "POST" and url.endswith("output_format=pcm_24000")
            requests.append(json.loads(body))
            assert json.loads(body)["text"] == "Hello"
            assert "stage notes" not in body.decode()

        def getresponse(self):
            return self

        def read(self, n):
            return b"\x00\x01" * 2400

        def close(self):
            pass

    monkeypatch.setattr(voices, "HTTPSConnection", Transport)
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "dummy")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "dummy")
    v = voices.ElevenLabs(voices.Profile(provider="elevenlabs", rights="test only"))
    line = voices.Line("Hello", "en-GB", "stage notes")
    assert v.estimate(line) == Decimal("0.0004")
    wav = tmp_path / "speech.wav"
    assert v.speak(line, wav)["character-cost"] == "5"
    assert sf.info(wav).samplerate == 24000
    assert not {"next_text", "previous_text"}.intersection(requests[-1])
    line = voices.Line("Hello", "en-GB", "stage notes", "One.", "Next.")
    assert v.estimate(line) == Decimal("0.00112")
    v.speak(line, wav)
    assert requests[-1]["previous_text"] == "One." and requests[-1]["next_text"] == "Next."
    d = {"pronunciation_dictionary_id": "fixture", "version_id": "rev1"}
    v = voices.ElevenLabs(voices.Profile(provider="elevenlabs", rights="test", dictionaries=[d]))
    v.speak(line, wav)
    assert requests[-1]["pronunciation_dictionary_locators"] == [d]
    assert requests[-1]["voice_settings"]["speed"] == 1.0
    Transport.status = 429
    with pytest.raises(TransientError):
        v.speak(line, wav)


def test_delivery_only_after_complete_verification(job, tmp_path):
    from meditation_factory.delivery import Directory, sync

    p = authorize(job())
    p.produce()
    p.listen("one", "Testing", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    p.export()
    dest = Directory(tmp_path / "delivery")
    sync(p.store, dest)
    assert read(dest.root / "catalogue.json") == read(p.store.public / "catalogue.json")
    (p.store.public / p.job / "mobile.mp3").write_text("changed")
    with pytest.raises(ValueError, match="Invalid published asset"):
        sync(p.store, Directory(tmp_path / "broken"))
    assert not (tmp_path / "broken" / "catalogue.json").exists()


def test_pronunciation_review(tmp_path):
    save(
        tmp_path / "workspace.json",
        {"voices": {"default": {"pronunciation": {"Rest": "Hold your breath"}}}},
    )
    store = Store(tmp_path)
    m = draft("test", "Example", store.cfg.editorial, text="Rest here.")
    with pytest.raises(ValueError, match="breathing"):
        Production(store, m).review("editor")


def test_no_reservation_when_provider_not_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "dummy")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    save(
        tmp_path / "workspace.json",
        {
            "voices": {"default": {"provider": "elevenlabs"}},
            "budget": {"month_usd": "1", "job_usd": "1"},
        },
    )
    store = Store(tmp_path)
    m = draft("test", "Example", store.cfg.editorial, text="Rest here.")
    p = authorize(Production(store, m))
    with pytest.raises(ValueError, match="API_KEY"):
        p.produce()
    assert p.costs()["attempts"] == 0


@pytest.mark.parametrize(
    "fault",
    [
        "unchecked",
        "missing score",
        "low warmth",
        "unresolved",
        "empty reason",
        "no context",
        "incomplete listen",
        "wrong listener",
        "correction",
        "wrong sheet",
    ],
)
def test_review_fails_closed(job, fault):
    p = authorize(job())
    p.produce()
    result = fixture_review(p)
    match fault:
        case "unchecked":
            del result["decisions"]["w3"]
        case "missing score":
            del result["scores"]["immersion"]
        case "low warmth":
            result["scores"]["warmth and reassurance"] = 3
        case "unresolved":
            result["unresolved"] = ["questionable ending"]
        case "empty reason":
            result["reasons"]["c1"] = "  "
        case "no context":
            result["heard_in_context"] = False
        case "incomplete listen":
            result["whole_session"] = False
        case "wrong listener":
            result["reviewed_by"] = "other"
        case "correction":
            result["decisions"]["w1"] = "needs correction"
        case "wrong sheet":
            result["sheet"] = "another"
    with pytest.raises(ValueError):
        p.listen("one", "test", result)
    assert p.state["stage"] == "quality checked"
    with pytest.raises(ValueError):
        p.approve("two")


def test_recheck_entire_mix_after_single_retake(job):
    p = authorize(job())
    p.produce()
    with pytest.raises(ValueError, match="Audit"):
        p.listen("one", "a note alone")
    old = fixture_review(p)
    with pytest.raises(ValueError, match="assessment"):
        p.listen("one", "a note alone")
    p.listen("one", "fixture", old)
    p.produce(["s01"])
    assert len(Metered.calls) == 3
    assert p.state["listener"] is None
    with pytest.raises(ValueError, match="Audit"):
        p.listen("one", "test", old)
    current = fixture_review(p)
    with pytest.raises(ValueError, match="Wrong recording"):
        p.listen("one", "test", old)
    p.listen("one", "test", current)
    history = list(learning.history(p.store, p.m.id))
    assert [h["reserved_usd"] for h in history] == ["0.20", "0.10"]
    assert history[-1]["generated_or_imported"] == ["s01"]
    assert history[-1]["reported_usd"] is None
    assert history[-1]["listener_scores"]["naturalness"] == 4


def test_rejected_audio_cannot_be_recycled(job):
    p = authorize(job())
    p.produce()
    p.listen("one", "fixture", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    learning.record(p, "Rest", "Check stress in context", "one", "s01")
    with pytest.raises(ValueError, match="Replace rejected"):
        p.export()
    p.audit(evidence(p))
    p.produce(["s01"])
    # This provider is deterministic. New keys cannot launder the same audio.
    with pytest.raises(ValueError, match="Replace rejected"):
        p.listen("one", "fixture", fixture_review(p))
    second = authorize(job(id="other"))
    second.produce()
    assert second.audit(evidence(second))["rejected_segments"] == ["s01"]


def test_matching_voice_feedback_invalidates_approval(job):
    p = authorize(job())
    p.produce()
    p.listen("one", "test", fixture_review(p))
    learning.record(p, "sound", "Check for a breath", "one")
    with pytest.raises(ValueError, match="New voice"):
        p.approve("two")
    p.audit(evidence(p))
    assert (
        "Check for a breath" in read(p.dir / p.state["build"] / "sheet.json")["words"][-1]["flags"]
    )
    with pytest.raises(ValueError, match="original script"):
        learning.record(p, "typo", "x", "one")


@pytest.mark.parametrize(
    "file",
    [
        "assessment.json",
        "evidence.json",
        "cross-checks.json",
        "clearance.json",
        "sheet.json",
        "review.html",
    ],
)
def test_integrity_of_listening_material(job, file):
    p = authorize(job())
    p.produce()
    p.listen("one", "test", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    (p.dir / p.state["build"] / file).write_text("{}")
    with pytest.raises(ValueError, match="Checksum"):
        p.qa()
    with pytest.raises(ValueError, match="Checksum"):
        p.export()


def test_voice_alias_invalidation_is_local(job):
    p = authorize(job())
    p.produce()
    edited = job()
    edited.store.cfg.voices["default"].pronunciation = {"here": "near"}
    alt = Production(edited.store, edited.m, providers={"metered": Metered})
    assert alt.estimate()["uncached"] == 1
    edited.store.cfg.voices["default"].pronunciation = {"unrelated": "other"}
    alt = Production(edited.store, edited.m, providers={"metered": Metered})
    assert not alt.estimate()["uncached"]


def test_preflight_retake_and_new_concern_before_sync(job, tmp_path):
    from meditation_factory.delivery import Directory, sync

    p = authorize(job())
    p.produce()
    assert p.estimate(["s02"])["estimated_usd"] == "0.10"
    assert len(Metered.calls) == 2
    p.listen("one", "fixture", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    p.export()
    learning.record(p, "Rest", "Check vowels", "one")
    target = Directory(tmp_path / "delivery")
    with pytest.raises(ValueError, match="Reassess"):
        sync(p.store, target)
    assert not target.root.exists()


@pytest.mark.parametrize(
    "failure", ["truncated", "malformed", "partial", "changed", "wrong receipt"]
)
def test_corrupt_cache_does_not_repeat_charge(job, failure):
    p = authorize(job())
    p.produce()
    s, _, key = next(p.take_keys())
    path = p.cache / f"{key}.wav"
    meta = path.with_suffix(".json")
    if failure == "truncated":
        meta.write_text("{")
    elif failure == "malformed":
        meta.write_text("[]")
    elif failure == "partial":
        meta.unlink()
    elif failure == "changed":
        path.write_bytes(b"changed")
    else:
        meta.write_text("{}")
    for command in (p.estimate, p.produce, p.inspect):
        with pytest.raises(ValueError, match="Invalid cached take"):
            command()
    assert len(Metered.calls) == 2
    assert p.state["stage"] == "quality checked"
    assert p.produce([s])["passed"]
    assert len(Metered.calls) == 3


def test_inspection_read_only_no_synthesis(job):
    p = job()
    with pytest.raises(ValueError, match="No local take"):
        p.inspect()
    assert Metered.calls == [] and not p.file.exists()
    authorize(p).produce()
    before = p.file.read_bytes()
    inspection = p.inspect()
    assert inspection["inspection_only"] and not inspection["release_approved"]
    assert [take["segment"] for take in inspection["takes"]] == ["s01", "s02"]
    assert before == p.file.read_bytes() and len(Metered.calls) == 2


@pytest.mark.parametrize(
    "name",
    [
        "evidence.json",
        "sheet.json",
        "review.html",
        "cross-checks.json",
        "costs.json",
        "transcript.txt",
        "production.json",
    ],
)
def test_partial_checksum_set_fails_closed(job, name):
    p = authorize(job())
    p.produce()
    p.audit(evidence(p))
    del p.state["hashes"][name]
    with pytest.raises(ValueError, match="Incomplete build checksums"):
        p.qa()


@pytest.mark.parametrize("defect", ["dup", "later clearance", "later transcript", "production"])
def test_sync_validates_entire_catalogue_before_first_write(job, tmp_path, defect):
    from meditation_factory.delivery import Directory, sync

    for slug in ("first", "later"):
        p = authorize(job(id=slug))
        p.produce()
        p.listen("one", "Test only", fixture_review(p))
        p.approve("two", fixture_clearance(p))
        p.export()
    if defect == "dup":
        index = p.store.public / "catalogue.json"
        data = read(index)
        data["items"].append(data["items"][0])
        save(index, data)
    elif defect == "later clearance":
        (p.dir / p.state["build"] / "clearance.json").unlink()
    elif defect == "production":
        (p.dir / p.state["build"] / "production.json").write_text("changed")
    else:
        (p.store.public / "later/v1/transcript.txt").write_text("changed")
    target = Directory(tmp_path / "new-destination")
    with pytest.raises(ValueError):
        sync(p.store, target)
    assert not target.root.exists()


def test_artwork_reference_needs_its_own_permission_and_synthetic_default(job):
    p = authorize(job(artwork="covers/one.png"))
    p.produce()
    p.listen("one", "Test only", fixture_review(p))
    proof = fixture_clearance(p)
    art = proof["assets"].pop("artwork")
    assert art["fingerprint"] == digest("covers/one.png")
    with pytest.raises(ValueError, match="does not cover"):
        p.approve("two", proof)
    proof["assets"]["artwork"] = art
    p.approve("two", proof)
    item = read(Path(p.export()))["items"][0]
    assert item["accessibility"]["synthetic_voice"] is True


def test_human_performance_requires_documented_original_recording():
    for values in (
        {"provider": "recorded"},
        {"provider": "mock", "rights": "test"},
        {"provider": "elevenlabs", "rights": "test"},
    ):
        with pytest.raises(ValidationError, match="human performance"):
            voices.Profile(human_performance=True, **values)
    profile = voices.Profile(
        provider="recorded", human_performance=True, rights="release reference"
    )
    cfg = {
        "manifest": {"narration": "guide"},
        "workspace": {"voices": {"guide": profile.model_dump()}},
    }
    with pytest.raises(ValueError, match="documented"):
        release.synthetic(cfg)
    cfg["recordings"] = {"one": {"sha256": "fixture"}}
    assert not release.synthetic(cfg)
    del cfg["workspace"]["voices"]["guide"]["human_performance"]
    assert release.synthetic(cfg)


@pytest.mark.parametrize("fail_at", ["review.html", "sheet.json", "state.json"])
def test_interrupted_audit_preserves_prior_evidence(job, monkeypatch, fail_at):
    p = authorize(job())
    p.produce()
    p.listen("one", "fixture", fixture_review(p))
    p.approve("two", fixture_clearance(p))
    state = read(p.file)
    out = p.verified()
    replace = Path.replace
    failed = False

    def fault(path, to):
        nonlocal failed
        if not failed and to in {out / fail_at, p.file} and to.name == fail_at:
            failed = True
            raise OSError("Simulated disk failure")
        return replace(path, to)

    monkeypatch.setattr(Path, "replace", fault)
    with pytest.raises(OSError, match="Simulated"):
        p.audit({**evidence(p), "recogniser": "other engine"})
    assert failed and p.state == read(p.file) == state
    assert p.qa()["release_approved"] and job().qa()["release_approved"]
    p.audit({**evidence(p), "recogniser": "other engine"})
    assert p.qa()["human_review_required"] and not p.qa()["release_approved"]
    for name in ("assessment.json", "clearance.json"):
        assert not (out / name).exists()
        (file,) = (p.dir / "review-history" / out.name).glob(f"*/{name}")
        assert checksum(file) == state["hashes"][name]
        assert read(file.parent / "state.json") == state


@pytest.mark.parametrize("stage", ["audit", "listen", "approve"])
def test_no_partial_human_record_after_interruption(job, stage, monkeypatch):
    p = authorize(job())
    p.produce()
    if stage != "audit":
        doc = fixture_review(p)
    if stage == "approve":
        p.listen("one", "fixture", doc)
        proof = fixture_clearance(p)
    before = read(p.file)
    folder = p.verified()
    expected = set(folder.iterdir())
    replace = Path.replace

    def fault(path, to):
        if to == p.file:
            raise OSError("Cannot write index")
        return replace(path, to)

    monkeypatch.setattr(Path, "replace", fault)
    with pytest.raises(OSError, match="index"):
        if stage == "audit":
            p.audit(evidence(p))
        elif stage == "listen":
            p.listen("one", "fixture", doc)
        else:
            p.approve("two", proof)
    assert p.state == read(p.file) == before
    assert set(folder.iterdir()) == expected
    assert not job().qa()["release_approved"]


def test_repeated_audit_is_read_only_until_the_evidence_changes(job):
    p = authorize(job())
    p.produce()
    p.audit(evidence(p))
    state = read(p.file)
    p.audit(evidence(p))
    assert read(p.file) == state
    assert not (p.dir / "review-history").exists()
    unfiled = p.verified() / "assessment.json"
    unfiled.write_text("retain this")
    with pytest.raises(ValueError, match="untracked"):
        p.audit(evidence(p))
    assert unfiled.read_text() == "retain this"
    assert read(p.file) == state


def test_stale_review_instance_cannot_retire_a_newer_audit(job):
    p = authorize(job())
    p.produce()
    stale = job()
    p.audit(evidence(p))
    with pytest.raises(ValueError, match="untracked|state changed"):
        stale.audit(evidence(stale))
    assert job().qa()["audited"]
