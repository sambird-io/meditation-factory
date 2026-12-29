"""Offline regression cases for speech joins, timing and neighbour-aware caching."""

import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from meditation_factory.continuity import compare, describe
from meditation_factory.engine import Production, pauses_for
from meditation_factory.scripts import Manifest, Segment
from meditation_factory.voices import Profile
from meditation_factory.workspace import Store, digest, save


def example():
    path = Path(__file__).parents[1] / "examples/demo/a-gentle-start.json"
    return Manifest.model_validate_json(path.read_text())


@pytest.mark.parametrize("rate", [44100, 48000])
def test_equal_level_pitch_and_tone_shift(rate):
    t = np.arange(rate) / rate

    def take(f, bright, gain):
        signal = np.sin(2 * np.pi * t * f) + bright * np.sin(2 * np.pi * t * f * 20)
        x = np.r_[np.zeros(rate // 5), signal * gain / np.std(signal), np.zeros(rate // 5)]
        return dict(describe(x, rate), level_db=round(20 * np.log10(gain), 2))

    a, b, c = take(80, 0.05, 0.1), take(96, 0.3, 0.1), take(96, 0.3, 0.05)
    spans = [(0, int(rate * 1.4)), (3 * rate, int(rate * 4.4)), (6 * rate, int(rate * 7.4))]
    first, second = compare([a, b, c], spans, rate)
    assert first["listen_for"] == ["pitch", "tone"]
    assert first["at_s"] == 3.2 and first["gap_s"] == 2
    assert first["pitch_change_st"] == pytest.approx(3.16, abs=0.08)
    assert second["listen_for"] == ["level"]
    assert second["presence_change_db"] == 0
    json.dumps(first, allow_nan=False)


def test_abstain_on_short_or_unvoiced_passages():
    rng = np.random.default_rng(13)
    for n in [1920, 48000]:
        assert describe(rng.normal(0, 0.02, n), 48000)["pitch_hz"] is None


def test_repeated_long_gaps_only():
    a = {"pitch_hz": None, "presence_db": -15, "level_db": -23, "lead_s": 0, "tail_s": 0}
    starts = [0, 2, 4, 6, 17, 25, 36, 47, 51]
    joins = compare([a] * len(starts), [(s, s + 1) for s in starts], 1)
    assert [j["segment"] for j in joins if "repeated gap" in j["listen_for"]] == [5, 7, 8]
    assert all(j["pitch_change_st"] is None for j in joins)
    assert not compare([a], [(0, 1)], 1)


@pytest.mark.parametrize(
    "fields",
    [
        {"pause_weight": 0},
        {"pause_weight": -1},
        {"pause_s": 0, "pause_weight": 1},
        {"pause_weight": float("nan")},
    ],
)
def test_invalid_pause(fields):
    with pytest.raises(ValidationError):
        Segment(id="a", text="A.", **fields)


def test_weights_reflow_without_changing_authored_gaps():
    m = example()
    assert m.timing == "natural"
    assert pauses_for(m, Profile(), 80.0) == pytest.approx([3, 4.6, 6.9, 4, 5.5, 7.6, 4.8, 4.5])
    # Recreate the original fixed-duration arrangement.
    m.timing = "target"
    for i, seconds in [(0, 4), (3, 6), (7, 5)]:
        m.segments[i].pause_weight = None
        m.segments[i].pause_s = seconds
    m.segments[1].pause_weight = 3
    m.segments[5].pause_weight = 6
    for speech in [80.0, 100.0, 200.0]:
        pauses = pauses_for(m, Profile(), speech)
        assert [pauses[i] for i in (0, 3, 7)] == [4, 6, 5]
        assert sum(pauses) == pytest.approx(max(15, m.target_s - speech))
        assert pauses[5] == pytest.approx(2 * pauses[1])
        assert min(pauses) >= 0


def test_context_respects_boundaries_pronunciation_and_cache(tmp_path):
    m = example()
    save(
        tmp_path / "workspace.json",
        {
            "voices": {
                "default": {"neighbour_context": True, "pronunciation": {"light": "sunshine"}}
            }
        },
    )
    store = Store(tmp_path)
    original = Production(store, m)
    assert original.lines[0].previous_text == original.lines[-1].next_text == ""
    assert "sunshine" in original.lines[0].next_text
    assert original.lines[2].previous_text == original.lines[1].text

    def changed():
        edited = Production(store, m)
        return [
            i
            for i, (a, b) in enumerate(zip(original.take_keys(), edited.take_keys()))
            if a[2] != b[2]
        ]

    m.segments[1].pause_weight = 1
    assert not changed()
    m.segments[2].text = "A new passage. " * 30
    assert changed() == [1, 2, 3]
    assert len(Production(store, m).lines[1].next_text) == 240


def test_no_context_preserves_existing_cache_key(tmp_path):
    save(tmp_path / "workspace.json", {})
    p = Production(Store(tmp_path), example())
    _, line, key = next(p.take_keys())
    settings = p.profile.model_dump(
        mode="json",
        exclude={
            "neighbour_context",
            "watch_words",
            "dictionaries",
            "rights",
            "commercial_use",
            "usd_per_k",
            "sentence_s",
            "paragraph_s",
            "reflective_s",
        },
    )
    assert key == digest(
        [
            p.voice.identity(),
            settings,
            {"text": line.text, "language": line.language, "direction": line.direction},
            None,
        ]
    )


def test_clearance_changes_revision_without_charging_for_new_speech(tmp_path):
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    original = Production(store, example())
    keys = list(original.take_keys())
    profile = store.cfg.voices[original.m.narration]
    profile.commercial_use = True
    profile.rights = "Updated test scope"
    revised = Production(store, example())
    assert revised.rev != original.rev
    assert list(revised.take_keys()) == keys
