"""Offline spelling, acoustic, timing and imported-performance regressions."""

from decimal import Decimal

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import audio, learning, pacing, quality, recordings
from meditation_factory.engine import Production
from meditation_factory.reviewer import player
from meditation_factory.scripts import Editorial, draft
from meditation_factory.voices import Profile
from meditation_factory.workspace import Store, read, save


def manifest(text="With your eyes open, see the light."):
    return draft("first", "Morning", Editorial(), text=text)


def evidence(text):
    return {
        "audio_sha256": "0" * 64,
        "recogniser": "test",
        "words": [
            {"text": word, "start": i * 0.35, "end": i * 0.35 + 0.28, "confidence": 0.99}
            for i, word in enumerate(text.split())
        ],
    }


def analyse(data, m=None):
    return quality.assess(m or manifest(), Profile(), {"duration_s": 8.0}, data, "0" * 64, "test")


def test_open_even_when_recognition_confident():
    m = manifest()
    s = analyse(evidence("With your eyes OPEN, see the light."))
    assert len(s["words"]) == s["summary"]["matched"] == 7
    word = s["words"][3]
    assert word["word"] == word["heard"] == "open"
    assert word["confidence"] > 0.98 and "syllable" in word["flags"][0]
    assert s["script"]["s01"] == m.segments[0].text
    assert s["review_required"]


def test_extra_missing_uncertain_and_changed_words():
    s = analyse(evidence("With eyes open open see the night."))
    assert s["summary"]["matched"] == 5
    assert s["words"][1]["heard"] is None
    assert "Possible omission" in s["words"][1]["flags"]
    assert s["words"][-1]["heard"] == "night"
    assert any("repeated" in c["reason"] for c in s["cues"])
    data = evidence("With your eyes open, see the light.")
    data["words"][1]["confidence"] = 0.849
    data["words"][2].pop("confidence")
    s = analyse(data)
    assert all("Uncertain recognition" in w["flags"] for w in s["words"][1:3])


@pytest.mark.parametrize("fault", ["hash", "backwards", "beyond", "empty", "nan", "no words"])
def test_invalid_evidence(fault):
    d = evidence("Keep eyes open")
    match fault:
        case "hash":
            d["audio_sha256"] = "1" * 64
        case "backwards":
            d["words"][-1]["start"] = 0.1
        case "beyond":
            d["words"][-1]["end"] = 10.0
        case "empty":
            d["words"] = []
        case "nan":
            d["words"][1]["confidence"] = float("nan")
        case "no words":
            d = evidence("... ___")
    with pytest.raises(ValueError):
        analyse(d)


def test_intrusive_breath_vs_sentence_boundary(tmp_path):
    f = tmp_path / "voice.wav"
    x = np.zeros(40000)
    x[9000:11000] = 0.08
    sf.write(f, x, 16000)
    d = evidence("Rest here")
    d["words"][1].update(start=1.6, end=2.0)

    def cues(text):
        s = quality.assess(
            manifest(text), Profile(), {"duration_s": 2.5}, d, "0" * 64, "test", voice_path=f
        )
        return " ".join(c["reason"] for c in s["cues"])

    assert "breath" in cues("Rest here.")
    assert "pause before" in cues("Rest here.")
    assert "pause before" not in cues("Rest. Here.")


def test_long_return_uses_actual_gap_and_catches_hidden_sentence_speed():
    m = manifest(
        "Keep your feet on the ground.\n\nYou can feel the floor beneath your feet. Rest here."
    )
    m.purpose = "grounding"
    report = {
        "duration_s": 23,
        "rate": 100,
        "speech_frames": [(0, 400), (1250, 1900)],
        "takes": [{"lead_s": 0.5, "tail_s": 0.75}, {"lead_s": 0.75, "tail_s": 0.25}],
        "pauses_s": [8.5, 4],
    }
    plan = report["pacing"] = pacing.summary(m, report)
    assert not plan["cues"] and 105 < plan["phrase_wpm"] < 180
    entry = plan["passages"][1]
    assert entry["gap_s"] == 10 and entry["wpm"] < 180
    data = evidence(" ".join(s.text for s in m.segments))
    for i, word in enumerate(data["words"]):
        start = 0.5 + i * 0.4 if i < 6 else 13.25 + (i - 6) * 0.25
        if i >= 14:
            start += 2.7
        word.update(start=start, end=start + 0.2)
    result = quality.assess(m, Profile(), report, data, "0" * 64, "build")
    checks = [c for c in result["cues"] if c["segment"] == "s02" and c["at_s"] == 13.25]
    assert any("return" in c["reason"] for c in checks)
    assert any("brisk sentence" in c["reason"] for c in checks)
    assert all(c["replay_from_s"] == 1.25 for c in checks)
    assert result["summary"]["matched"] == 16
    data["words"][8]["text"] = "wrong"
    changed = quality.assess(m, Profile(), report, data, "0" * 64, "build")
    assert not any("brisk sentence" in c["reason"] for c in changed["cues"])


@pytest.mark.parametrize(("language", "expected"), [("en-GB", True), ("fr-FR", False)])
def test_local_speed_survives_a_calm_average(language, expected):
    m = manifest(
        "Stay where you feel most comfortable.\n\nNow let your hands find a place to rest."
    )
    m.language = language
    report = {
        "duration_s": 16,
        "rate": 100,
        "speech_frames": [(0, 400), (710, 940)],
        "takes": [{"lead_s": 0, "tail_s": 0}] * 2,
        "pauses_s": [3.1, 6.6],
    }
    result = pacing.summary(m, report)
    assert not result["cues"]
    last = result["passages"][-1]
    assert last["wpm"] > 210 and last["at_s"] == 7.1
    assert bool(last["listen_for"]) is expected


def test_displaced_word_does_not_turn_speech_into_a_noise_alarm(tmp_path):
    m = manifest("Rest.\n\nAnd return.")
    data = evidence("Rest and return")
    data["words"][2].update(start=4.2, end=4.8)
    x = np.zeros(16000 * 5)
    x[16000 * 3 : 16000 * 4] = 0.15
    f = tmp_path / "voice.wav"
    sf.write(f, x, 16000)
    report = {"rate": 100, "duration_s": 5, "speech_frames": [(0, 90), (300, 500)]}
    result = quality.assess(m, Profile(), report, data, "0" * 64, "build", voice_path=f)
    word = result["words"][1]
    assert word["at_s"] == 0.35 and "Outside expected passage" in word["flags"]
    assert word["replay_from_s"] == 1 and "peak_frame_db" not in word
    assert not word["timing_reliable"]
    (cue,) = result["cues"]
    assert cue["at_s"] == 3 and "Locate" in cue["reason"]


def test_word_level_anomaly_is_a_prompt_to_listen(tmp_path):
    d = evidence("With your eyes open see the light")
    x = 0.055 * np.sin(2 * np.pi * 120 * np.arange(48000) / 16000)
    x[11200:16000] *= 0.06
    f = tmp_path / "voice.wav"
    sf.write(f, x, 16000)
    s = quality.assess(
        manifest(), Profile(), {"duration_s": 3.0}, d, "0" * 64, "test", voice_path=f
    )
    assert s["words"][0]["pitch_hz"] == pytest.approx(120, abs=2)
    assert "Check word level or alignment" in s["words"][2]["flags"]


def test_script_text_escaped_in_player():
    result = analyse(evidence("One"))
    result.update(title="</script><img src=x>", rejected_segments=[])
    html = player(result)
    assert "<img" not in html and html.count("</script>") == 1
    assert "__PAYLOAD__" not in html


def test_dictionary_and_aliases():
    p = Profile(pronunciation={"one": "two", "two": "three", "one hand": "a palm"})
    assert p.spoken("ONE two one HAND someone") == "two three a palm someone"
    with pytest.raises(ValueError):
        Profile(pronunciation={"a": "b", "A": "c"}).spoken("a")
    d = {"pronunciation_dictionary_id": "x", "version_id": "1"}
    with pytest.raises(ValidationError):
        Profile(dictionaries=[d] * 4)


@pytest.mark.parametrize(
    ("purpose", "silence"),
    [("morning", 5), ("grounding", 6), ("reflective", 9), ("breathing", 7), ("sleep", 12)],
)
def test_purpose_controls_space_not_word_duration(purpose, silence):
    m = manifest("Feel the light from the window on your face.\n\nReturn.")
    m.purpose = purpose
    assert m.timing == "natural"
    a = pacing.plan(m, Profile(), 30, [0.5, 0.25])
    assert a[0] == silence - 0.5 and a == pacing.plan(m, Profile(), 115, [0.5, 0.25])
    m.segments[0].pause_s = 2.0
    assert pacing.plan(m, Profile(), 30, [0.5, 0.25])[0] == 2
    assert draft("fixed", "Three-minute breathing practice", Editorial()).timing == "target"


def test_natural_mode_preserves_authored_targets():
    m = manifest("Find a seat.\n\nLook around.")
    m.segments[0].pause_weight = 100
    assert pacing.plan(m, Profile(), 4)[0] == 8
    assert pacing.plan(m, Profile(), 4, [11.0, 3.0])[0] == 0
    m.timing = "target"
    assert sum(pacing.plan(m, Profile(), 4)) == pytest.approx(m.target_s - 4)


def test_burst_attenuation_preserves_sustained_voice():
    r = 24000
    a = 0.3 * np.sin(2 * np.pi * 110 * np.arange(r) / r)
    a[10000:] = 0
    a[16000:17500] = a[:1500]
    found = []
    y = audio._soften_bursts(a, r, found)
    assert found == [pytest.approx(0.66, abs=0.01)]
    assert np.allclose(y[:10000], a[:10000])
    assert np.std(y[16000:17500]) < 0.35 * np.std(a[16000:17500])


def test_stereo_bird_control():
    r = 24000
    t = np.arange(r * 4) / r
    x = 0.05 * np.sin(2 * np.pi * 220 * t) + 0.002 * np.sin(2 * np.pi * 3000 * t)
    x[r : r * 2] += 0.22 * np.sin(2 * np.pi * 3400 * t[r : r * 2])
    y = audio.tame_bursts(np.stack((x, x), axis=-1), r, 1750, 4)
    assert np.std(y[r : r * 2, 0]) < 0.5 * np.std(x[r : r * 2])
    assert np.allclose(y[:, 0], y[:, 1])


def test_refuse_midword_cuts(tmp_path):
    source = tmp_path / "sample.wav"
    sf.write(source, 0.1 * np.sin(2 * np.pi * 180 * np.arange(24000) / 24000), 24000)
    with pytest.raises(ValueError, match="quiet"):
        recordings.split_take(source, [[0.2, 0.6]], tmp_path)
    with pytest.raises(ValueError, match="Invalid"):
        recordings.split_take(source, [[0.1, 0.15]], tmp_path)


def test_offline_recording_to_fresh_mix_and_audit(tmp_path):
    save(
        tmp_path / "workspace.json",
        {"voices": {"default": {"provider": "recorded", "rights": "test"}}},
    )
    store = Store(tmp_path)
    m = manifest("Look around.\n\nNotice a shape.")
    r = 24000
    t = np.arange(r) / r

    def tone(hz):
        return 0.13 * np.sin(2 * np.pi * hz * t) * np.sin(np.pi * t)

    src = tmp_path / "test.wav"
    sf.write(src, np.r_[tone(130), np.zeros(r), tone(150)], r)
    recordings.prepare(store, m, src, [[1.1, 1.9]])

    def build(missing):
        p = Production(store, m)
        assert p.estimate()["uncached"] == missing
        p.review("editor")
        p.authorize(Decimal(0))
        assert p.produce()["technical_passed"]
        return p

    p = build(2)
    d = evidence("Look around Notice a shape")
    d["audio_sha256"] = p.state["hashes"]["mobile.mp3"]
    assert p.audit(d)["summary"]["expected"] == 5
    learning.record(p, "Look", "Check the vowel", "editor", "s01")
    sf.write(src, tone(155), r)
    recordings.prepare(store, m, src, [], selected="s01")
    other = build(1)
    assert p.state["sources"]["s02"] == other.state["sources"]["s02"]
    with pytest.raises(ValueError, match="different audio"):
        other.audit(d)
    with pytest.raises(ValueError, match="replacement"):
        other.produce(["s01"])
    d["audio_sha256"] = other.state["hashes"]["mobile.mp3"]
    assert not other.audit(d)["rejected_segments"]
    sheet = read(other.dir / other.state["build"] / "sheet.json")
    assert "Check the vowel" in sheet["words"][0]["flags"]
    assert list(learning.history(store, m.id))[-1]["replacement_rate"] == 0.5
    assert not store.public.exists()
