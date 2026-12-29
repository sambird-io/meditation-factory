"""Exercise catalogue and approval invariants with synthetic non-speech fixtures only."""

from pathlib import Path

import pytest
import test_pipeline

from meditation_factory import learning
from meditation_factory.delivery import Directory, sync
from meditation_factory.workspace import read, save

job = test_pipeline.job


def approved(job, **changes):
    p = test_pipeline.authorize(job(**changes))
    p.produce()
    p.listen("one", "synthetic fixture", test_pipeline.fixture_review(p))
    p.approve("two", test_pipeline.fixture_clearance(p))
    return p


@pytest.mark.parametrize(
    "fault",
    [
        "private",
        "notes",
        "tamper",
        "duplicate",
        "sidecar",
        "extra",
        "link",
        "missing",
        "item_link",
        "wrong_shape",
        "version",
    ],
)
def test_corrupt_package_stops_export_and_sync_before_writes(job, tmp_path, fault):
    p = approved(job)
    file = Path(p.export())
    data = read(file)
    dest = p.store.public / p.job
    match fault:
        case "private":
            data["notes"] = "should not be delivered"
        case "notes":
            data["items"][0]["notes"] = "no"
        case "tamper":
            data["items"][0]["title"] = "different"
        case "duplicate":
            data["items"].append(data["items"][0])
        case "sidecar":
            save(dest / "item.json", {})
        case "extra":
            save(dest / "assessment.json", {"private": True})
        case "link" | "item_link":
            name = "mobile.mp3" if fault == "link" else "item.json"
            (dest / name).rename(tmp_path / name)
            (dest / name).symlink_to(tmp_path / name)
        case "missing":
            (dest / "mobile.mp3").unlink()
        case "wrong_shape":
            data["items"] = {}
        case "version":
            data["schema_version"] = True
    save(file, data)
    original = file.read_bytes()
    target = Directory(tmp_path / "consumer")
    with pytest.raises(ValueError):
        sync(p.store, target)
    with pytest.raises(ValueError):
        p.export()
    assert not target.root.exists() and file.read_bytes() == original


def test_published_metadata_includes_approved_public_credits_only(job, tmp_path):
    from meditation_factory.scripts import Credits

    p = approved(
        job,
        credits=Credits(
            narrator="Public voice",
            license="Review demonstration only",
            attribution=["Original bed"],
        ),
    )
    data = read(Path(p.export()))
    (item,) = data["items"]
    assert item["approval"] == "approved"
    assert item["narrator"] == {"credit": "Public voice", "kind": "synthetic", "language": "en-GB"}
    assert item["licensing"]["notice"] == "Review demonstration only"
    assert item["licensing"]["attribution"] == ["Original bed"]
    assert item["licensing"]["valid_through"] == "perpetual"
    assert item["provenance"]["build"] == p.state["build"]
    assert item["provenance"]["engine_version"] == p.snapshot["engine"]
    assert item["provenance"]["source"] == "synthesis"
    for secret in (
        "synthetic fixture",
        "test tones only",
        "ELEVENLABS",
        "profile",
        "voice_env",
        "reviewed_by",
    ):
        assert secret not in str(data)
    target = Directory(tmp_path / "consumer")
    sync(p.store, target)
    assert read(target.root / "catalogue.json") == data


@pytest.mark.parametrize("change", ["title", "cover", "settings", "snapshot", "listener", "stage"])
def test_changed_objects_do_not_inherit_approval(job, change):
    p = approved(job)
    match change:
        case "title":
            p.m.title = "Something else"
        case "cover":
            p.m.artwork = "unreviewed.jpg"
        case "settings":
            p.store.cfg.mastering.lufs = -23
        case "snapshot":
            p.snapshot["manifest"]["title"] = "Changed"
        case "listener":
            p.state["listener"] = "replacement"
        case "stage":
            p.state["stage"] = "human reviewed"
    with pytest.raises(ValueError):
        p.qa()
    with pytest.raises(ValueError):
        p.export()
    assert not p.store.public.exists()


def test_cannot_replace_identical_assets_from_another_revision(job, tmp_path):
    p = approved(job)
    f = Path(p.export())
    previous = read(f)
    q = approved(job, brief="Edited brief")
    assert p.rev != q.rev
    with pytest.raises(ValueError, match="version|Version"):
        q.export()
    assert read(f) == previous
    sync(p.store, Directory(tmp_path / "still-live"))


def test_retirement_cannot_be_undone_by_another_instance(job):
    p = approved(job)
    f = Path(p.export())
    other = job()
    other.retire()
    with pytest.raises(ValueError, match="state changed"):
        p.qa()
    with pytest.raises(ValueError, match="state changed"):
        p.export()
    assert read(f)["items"] == []


def test_concern_blocks_additions_but_allows_withdrawal(job, tmp_path):
    p = approved(job)
    f = Path(p.export())
    learning.record(p, "Rest", "Check the word", "one", "s01")
    segments = [
        s.model_copy(update={"text": t})
        for s, t in zip(p.m.segments, ("Stay here.", "Notice the light."), strict=True)
    ]
    q = approved(job, id="another", segments=segments)
    with pytest.raises(ValueError, match="Reassess"):
        q.export()
    assert not (p.store.public / q.job).exists()
    p.retire()
    assert not read(f)["items"]
    q.export()
    sync(q.store, Directory(tmp_path / "consumer"))


@pytest.mark.parametrize("failure", ["state.json", "catalogue.json", "proof"])
def test_failed_publication_is_recoverable_and_keeps_previous_index(
    job, tmp_path, monkeypatch, failure
):
    first = approved(job, id="first")
    file = Path(first.export())
    original = file.read_bytes()
    p = approved(job)
    replace = Path.replace

    def fail(path, dest):
        if dest.name == failure or (failure == "proof" and dest.parent.name == "proofs"):
            raise OSError("simulated write failure")
        return replace(path, dest)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="simulated"):
            p.export()
    assert file.read_bytes() == original
    sync(first.store, Directory(tmp_path / "prior"))
    resumed = job()
    if failure == "catalogue.json":
        with pytest.raises(ValueError, match="Incomplete publication"):
            resumed.qa()
    resumed.export()
    again = read(resumed.file)
    resumed.export()
    assert read(resumed.file) == again
    assert len(read(file)["items"]) == 2
    sync(resumed.store, Directory(tmp_path / "after"))


def test_incomplete_retirement_is_not_republished(job, monkeypatch, tmp_path):
    p = approved(job)
    index = Path(p.export())
    original = Path.replace

    def fail(path, dest):
        if dest == index:
            raise OSError("interrupted withdrawal")
        return original(path, dest)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="interrupted"):
            p.retire()
    q = job()
    assert not q.qa()["release_approved"]
    with pytest.raises(ValueError):
        q.export()
    with pytest.raises(ValueError):
        sync(q.store, Directory(tmp_path / "delivery"))
    q.retire()
    assert read(index)["items"] == []


def test_timing_text_cannot_change_after_authorization(job):
    from dataclasses import replace

    p = test_pipeline.authorize(job())
    p.lines[0] = replace(p.lines[0], text="Different speech")
    with pytest.raises(ValueError, match="inputs changed"):
        p.produce()
    assert not test_pipeline.Metered.calls


def test_invisible_evidence_cannot_clear_audio(job):
    p = test_pipeline.authorize(job())
    p.produce()
    assessment = test_pipeline.fixture_review(p)
    assessment["listening"]["return_reason"] = "\u200b"
    with pytest.raises(ValueError, match="visible"):
        p.listen("one", "fixture", assessment)
    assert not p.qa()["release_approved"]


def test_effective_expiry_uses_dates_instead_of_string_order(job):
    p = test_pipeline.authorize(job())
    p.produce()
    p.listen("one", "synthetic fixture", test_pipeline.fixture_review(p))
    proof = test_pipeline.fixture_clearance(p)
    proof["assets"]["delivery"]["valid_through"] = "20990101"
    proof["assets"]["voice"]["valid_through"] = "2099-12-31"
    p.approve("two", proof)
    (item,) = read(Path(p.export()))["items"]
    assert item["licensing"]["valid_through"] == "2099-01-01"


def test_missing_prior_index_never_silently_drops_listings(job, tmp_path):
    p = approved(job)
    index = Path(p.export())
    index.rename(tmp_path / "backup")
    q = approved(job, id="another")
    with pytest.raises(ValueError, match="Missing catalogue"):
        q.export()
    assert not index.exists()


@pytest.mark.parametrize("field", ["narrator", "license", "attribution"])
def test_public_credits_follow_editorial_exclusions(job, field):
    from meditation_factory import scripts

    p = job()
    policy = p.store.cfg.editorial.model_copy(update={"forbidden": ["Private fixture"]})
    phrase = "Priva\u200bte fixture"
    credit = scripts.Credits(**{field: [phrase] if field == "attribution" else phrase})
    m = p.m.model_copy(update={"credits": credit})
    assert "forbidden phrase: Private fixture" in scripts.review(m, policy)


@pytest.mark.parametrize("field", ["title", "audience", "description", "objective", "category"])
def test_required_metadata_needs_visible_content(job, field):
    from meditation_factory import scripts

    data = job().m.model_dump()
    data[field] = "\u200b"
    with pytest.raises(ValueError, match="visible"):
        scripts.Manifest.model_validate(data)


def test_invisible_rights_are_not_a_licence(monkeypatch):
    from meditation_factory import audio, voices

    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "testonly")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "testonly")
    with pytest.raises(ValueError, match="visible|rights"):
        voices.ElevenLabs(voices.Profile(provider="elevenlabs", rights="\u200b")).preflight()
    with pytest.raises(ValueError, match="visible|license"):
        audio.Layer(kind="file", path="sound.wav", license="\u200b")


def test_withdraw_after_interrupted_first_publication_without_a_voice(job, monkeypatch):
    from meditation_factory.engine import retire_version

    p = approved(job)
    f = p.store.public / "catalogue.json"
    original = Path.replace

    def interrupt(source, dest):
        if dest == f and f.exists():
            raise OSError("index update interrupted")
        return original(source, dest)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            p.export()
    assert read(p.file)["stage"] == "published"
    assert not read(f)["items"]
    assert retire_version(p.store, "sit", 1) == "retired"
    assert read(p.file)["stage"] == "retired"
