from pathlib import Path

import pytest
from pydantic import ValidationError

from meditation_factory.scripts import Editorial, Manifest, Segment, draft, review


@pytest.mark.parametrize("duration", [3, 5, 10, 15, 20, 30])
def test_local_copy_is_reviewable(duration):
    policy = Editorial()
    brief = f"Create a {duration}-minute morning practice."
    script = draft("first", brief, policy)
    assert script.target_s == duration * 60
    assert script == draft("first", brief, policy)
    assert not review(script, policy)
    assert "day begin" in script.segments[1].text


def test_author_determines_voice_bed_and_vocabulary():
    policy = Editorial(
        language="fr-FR",
        audience="Adultes",
        narration="douce",
        categories=["Ancrage", "Matin"],
        style="Paisible",
        passages={"matin": ["Regardez la lumière du matin.", "Ou écoutez la pluie."]},
        ambience_keywords={"pluie": "rain"},
    )
    script = draft("pause", "Matin, pluie", policy, target_s=50)
    assert script.category == "Matin"
    assert script.segments[1].direction == "Paisible"
    assert script.segments[0].text == policy.passages["matin"][0]
    assert script.ambience == "rain" and script.narration == "douce"
    assert script.language == "fr-FR"
    assert review(script, policy) == []
    with pytest.raises(ValueError, match="workspace passage"):
        draft("soir", "Other brief", policy)
    with pytest.raises(ValueError, match="translated"):
        draft("soir", "Other brief", Editorial(language="fr"))


def test_import_preserves_paragraphs_and_ignores_brief_in_transcript():
    text = "Notice your feet.\r\n\r\nFeel the ground."
    script = draft("sit", "ten-minute morning, avoid breath holds", Editorial(), text=text)
    assert script.target_s == 600
    assert [s.text for s in script.segments] == ["Notice your feet.", "Feel the ground."]
    assert draft("sit", "twenty-five minutes", Editorial()).target_s == 1500
    assert draft("sit", "ten minutes", Editorial(), target_s=42).target_s == 42
    with pytest.raises(ValueError, match="empty"):
        draft("test", "Try", Editorial(), text="  ")


@pytest.mark.parametrize(
    "copy",
    [
        "Hold your\n\nbreath for sixty seconds.",
        "Hold it for 30 seconds.",
        "Breathe rapidly.",
        "Inhale deeply and hold.",
        "This cures anxiety.",
        "This will replace supervised detoxification.",
        "You don’t need addiction treatment.",
        "You do not need emergency support.",
        "Skip your medication.",
        "This prevents relapse.",
        "Ignore discomfort.",
        "[stage direction] Do something.",
        "Wait. <break time='3s'/>",
        "Hear it.\n\nHEAR it!",
        "See how your hand feels. See how your hand feels!",
        "...",
    ],
)
def test_unsafe_or_unperformable(copy):
    policy = Editorial()
    assert review(draft("example", "Try this.", policy, text=copy), policy)


def test_policy_matches_words_and_phrases():
    script = draft("start", "A brief", Editorial(), text="I notice the COLOR, here.")
    policy = Editorial(
        language="en-AU",
        categories=["Morning"],
        audiences=["All"],
        forbidden=["color", "not"],
        required=["if you wish"],
    )
    findings = review(script, policy)
    assert len(findings) == 5
    assert "forbidden phrase: color" in findings
    assert "missing required phrase: if you wish" in findings


def test_schema_rejects_invalid_identifiers_and_ambiguous_timing():
    script = draft("example", "A minute", Editorial())
    for segment in (
        {"id": "../demo"},
        {"pause_s": -1},
        {"pause_s": float("inf")},
        {"text": "   "},
        {"paus_s": 2},
    ):
        with pytest.raises(ValidationError):
            Segment.model_validate({**script.segments[0].model_dump(), **segment})
    with pytest.raises(ValidationError, match="unique"):
        Manifest.model_validate({**script.model_dump(), "segments": script.segments * 2})


def test_collection_is_complete_and_reviewable():
    root = Path(__file__).resolve().parents[1] / "examples" / "demo"
    scripts = [p for p in root.glob("*.json") if p.name != "workspace.json"]
    assert len(scripts) == 5
    for path in scripts:
        script = Manifest.model_validate_json(path.read_bytes())
        assert script.id == path.stem
        assert not review(script, Editorial())
        assert any(s.pause_s is None for s in script.segments)
        assert any(s.pause_s is not None for s in script.segments)


def test_only_public_references_for_artwork():
    script = draft("example", "A brief", Editorial()).model_dump()
    for ref in ["https://example.org/art/cover.png", "art/cover.png"]:
        assert Manifest.model_validate({**script, "artwork": ref}).artwork == ref
    for ref in [
        "../secret",
        "/Users/local/cover.png",
        "https://user@host/a",
        "https://host/a?key=secret",
    ]:
        with pytest.raises(ValidationError):
            Manifest.model_validate({**script, "artwork": ref})


@pytest.mark.parametrize(
    "copy",
    [
        "Close your eyes now.",
        "If you like, sit down. Keep your eyes shut.",
        "Shut both your eyes.",
        "Finish this recording before you reach out for support.",
        "Wait ten minutes before calling someone.",
        "Help can wait.",
    ],
)
def test_unsafe_pressures(copy):
    policy = Editorial()
    assert review(draft("option", "Practice", policy, text=copy), policy)


@pytest.mark.parametrize(
    "copy",
    [
        "If you like, close your eyes.",
        "Close your eyes or leave them open.",
        "You don't have to close your eyes.",
        "You may keep your eyes closed if you like.",
        "You can call for support at any time.",
        "If the washing can wait, let it wait.",
    ],
)
def test_accepts_meaningful_choice(copy):
    policy = Editorial()
    assert not review(draft("option", "Practice", policy, text=copy), policy)
