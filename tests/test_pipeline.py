"""Exercise the public CLI with real codecs, and failure paths with fake providers."""

from decimal import Decimal
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import ValidationError

from meditation_factory import voices
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import draft
from meditation_factory.voices import Mock, TransientError
from meditation_factory.workspace import Store, Workspace, checksum, read, save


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
    assert cmd("preview", "sit", "--segment", "s01") == 0
    assert cmd("approve", "sit", "--by", "editor") == 2
    assert cmd("listen", "sit", "--by", "editor", "--notes", "Test only") == 0
    assert cmd("approve", "sit", "--by", "editor") == 0
    assert cmd("publish", "sit") == 2
    assert cmd("publish", "sit", "--sandbox") == 0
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
                "voices": {"default": {"provider": "metered"}},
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


def test_separation_tamper_and_revision(job):
    p = authorize(job())
    p.produce()
    p.listen("one", "Practice review")
    with pytest.raises(ValueError, match="separate"):
        p.approve("one")
    p.approve("two")
    with pytest.raises(ValueError):
        job(title="Edited").export()
    (p.dir / p.state["build"] / "mobile.mp3").write_text("changed")
    with pytest.raises(ValueError, match="Checksum"):
        p.export()


def test_failed_gate(job):
    p = authorize(job())

    def failed(*args):
        return {**fake_render(*args), "duration_s": 90.0}

    p.renderer = failed
    assert not p.produce()["passed"]
    with pytest.raises(ValueError, match="quality gates"):
        p.listen("one", "Review")


def test_versions(job):
    for version in [1, 2]:
        p = authorize(job(version=version))
        p.produce()
        p.listen("one", "Review")
        p.approve("two")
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
    Transport.status = 429
    with pytest.raises(TransientError):
        v.speak(line, wav)


def test_delivery_only_after_complete_verification(job, tmp_path):
    from meditation_factory.delivery import Directory, sync

    p = authorize(job())
    p.produce()
    p.listen("one", "Testing")
    p.approve("two")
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
