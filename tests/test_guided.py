"""Practice intervals are constraints on heard space, not on silence inserted by the mixer."""

import json
from decimal import Decimal
from pathlib import Path
from typing import get_args

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from meditation_factory import audio, pacing, recordings, score
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import Editorial, Manifest, Rest, Segment, Stage, draft
from meditation_factory.voices import Profile
from meditation_factory.workspace import Store, read, save

EXAMPLE = Path(__file__).parents[1] / "examples" / "one-sound.score"


def test_plan_and_import_before_recording(tmp_path, capsys):
    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "recorded"}}})

    def cmd(*params):
        return main(["-w", str(tmp_path), *params])

    assert cmd("score", "demo", "--source", str(EXAMPLE)) == 0
    data = read(tmp_path / "demo.json")
    assert data["timing"] == "guided" and len(data["safety"]) == 1
    assert data["segments"][3]["direction"] == "Ask with ordinary curiosity."
    assert cmd("score", "demo", "--source", str(EXAMPLE)) == 2
    capsys.readouterr()
    assert cmd("plan", "demo") == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["estimated_duration_s"] == 120
    assert plan["cues"][4]["rest"]["action"] == "Return independently"
    assert plan["estimated_minimum_s"] < 120 < plan["estimated_maximum_s"]
    assert not (tmp_path / "private").exists()
    data["target_s"] = 12
    save(tmp_path / "demo.json", data)
    assert cmd("plan", "demo") == 1
    assert "Cannot fit" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("# arrival", "# deep"),
        ("space silence 23 16 32", "space breath 7 2 10"),
        ("choose body 10", "choose none 10"),
        ("here transition", "here"),
        ("settle body 8", "settle body 8 5"),
        ("settle body 8", "settle body nan"),
    ],
)
def test_invalid_script_rows(before, after):
    source = EXAMPLE.read_text().replace(before, after)
    with pytest.raises(ValueError, match="Line"):
        score.parse("test", source, Editorial())


def test_import_blocks_unsafe_script(tmp_path):
    save(tmp_path / "workspace.json", {})
    script = tmp_path / "change.score"
    script.write_text(EXAMPLE.read_text().replace("What can you hear?", "Hold your breath."))
    assert main(["-w", str(tmp_path), "score", "fail", "--source", str(script)]) == 2
    assert not (tmp_path / "fail.json").exists()


def guided(target=63.0):
    base = draft("example", "Practise noticing", Editorial(), target_s=target)
    segments = [
        Segment(
            id=f"part{i}",
            text=f"Choose option {i}.",
            rest=Rest(
                stage=stage,
                kind=kind,
                min_s=1 + i,
                preferred_s=3 + i,
                max_s=5 + i,
                action=f"Try {i}",
            ),
        )
        for i, (stage, kind) in enumerate(
            zip(
                get_args(Stage),
                (
                    "conversation",
                    "transition",
                    "breath",
                    "body",
                    "silence",
                    "reflection",
                    "transition",
                ),
                strict=True,
            )
        )
    ]
    return Manifest.model_validate({**base.model_dump(), "timing": "guided", "segments": segments})


@pytest.mark.parametrize("target", [49, 51.2, 62.99, 63, 75.4, 77])
@pytest.mark.parametrize("rate", [44100, 48000])
def test_allocate_exactly_inside_all_bounds(target, rate):
    m = guided(target)
    gaps = pacing.plan(m, Profile(), 21, rate=rate)
    assert sum(round(rate * x) for x in gaps) == round((target - 21) * rate)
    for s, g in zip(m.segments, gaps, strict=True):
        assert s.rest.min_s <= g <= s.rest.max_s
        if target <= 63:
            assert g <= s.rest.preferred_s
        if target >= 63:
            assert g >= s.rest.preferred_s


def test_existing_padding_and_fixed_responses():
    m = guided(63)
    padding = [0.1, 0.12, 0.3, 0.23, 0.35, 0.7, 0.45]
    for s in m.segments:
        s.rest.min_s = s.rest.max_s = s.rest.preferred_s
    gaps = pacing.plan(m, Profile(), 23.25, padding)
    assert gaps == pytest.approx(
        [s.rest.preferred_s - e for s, e in zip(m.segments, padding, strict=True)]
    )
    assert sum(gaps) == pytest.approx(42 - 2.25)
    with pytest.raises(ValueError, match="padding"):
        pacing.plan(m, Profile(), 23.25, [40] + padding[1:])
    with pytest.raises(ValueError, match="Feasible"):
        pacing.plan(m, Profile(), 23.50, padding)


@pytest.mark.parametrize("duration", [47, 78])
def test_infeasible_target_never_steals_practice_time(duration):
    with pytest.raises(ValueError, match="49.000–77.000"):
        pacing.plan(guided(duration), Profile(), 21)


@pytest.mark.parametrize(
    "defect", ["short", "order", "missing", "action", "conflict", "legacy", "number"]
)
def test_guided_metadata_checked_before_synthesis(defect):
    data = guided().model_dump()
    segment = data["segments"][2]
    match defect:
        case "short":
            segment["rest"]["max_s"] = 2
        case "order":
            segment["rest"]["stage"] = "return"
        case "missing":
            del segment["rest"]
        case "action":
            segment["rest"]["action"] = "  "
        case "conflict":
            segment["pause_s"] = 1
        case "legacy":
            data["timing"] = "target"
        case "number":
            segment["rest"]["max_s"] = float("inf")
    with pytest.raises(ValidationError):
        Manifest.model_validate(data)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_measured_after_individual_resampling(tmp_path, rate):
    clips = []
    for i in range(7):
        clip = tmp_path / f"{i}.wav"
        x = np.zeros(24011 + i)
        x[2400:21000] = 0.1
        sf.write(clip, x, 24000)
        clips.append(clip)
    m = guided(50.003)
    duration, pauses = pacing.measured_plan(m, Profile(), clips, rate)
    assert round(duration * rate) + sum(round(t * rate) for t in pauses) == round(m.target_s * rate)
    for s, t, e in zip(m.segments, pauses, pacing.padding_for(clips), strict=True):
        assert s.rest.min_s <= t + e <= s.rest.max_s


def test_real_render_and_reassembly_preserve_speech(tmp_path):
    m = guided(54)
    save(tmp_path / "workspace.json", {})
    p = Production(Store(tmp_path), m)
    p.review("test")
    p.authorize(Decimal(0))
    first = p.produce()
    assert first["technical_passed"], first["issues"]
    assert first["duration_s"] == 54
    assert all(r["within_bounds"] for r in first["pacing"]["rests"])
    assert first["pacing"]["rests"][-1]["until_s"] == 54
    m.segments[3].rest.preferred_s += 0.4
    other = Production(p.store, m)
    assert other.rev != p.rev and other.estimate()["uncached"] == 0
    first["duration_s"] -= 30
    first["takes"][0]["source"]["isolated_sounds"] = [{"at_s": 0.008}]
    Production._measure(first, m, first["pauses_s"])
    assert not first["technical_passed"]
    assert "part6: measured rest outside bounds" in first["issues"]
    assert any("Isolated sound in passage 1" in issue for issue in first["issues"])


def test_editorial_taper_preserves_speech_keys_and_cannot_boost(tmp_path):
    source = EXAMPLE.read_text()
    m = score.parse("test", source, Editorial())
    assert "trim_db" not in m.model_dump()["segments"][-1]
    save(tmp_path / "workspace.json", {})
    p = Production(Store(tmp_path), m)
    for trim in ("2", "nan", "-6.1", "-inf", ""):
        with pytest.raises(ValueError, match="Line"):
            score.parse(
                "test",
                source.replace("end transition 5", f"end transition 5 trim={trim}"),
                Editorial(),
            )
    other = score.parse(
        "test", source.replace("end transition 5", "end transition 5 trim=-2.5"), Editorial()
    )
    q = Production(p.store, other)
    assert other.model_dump()["segments"][-1]["trim_db"] == -2.5
    assert p.rev != q.rev and list(p.take_keys()) == list(q.take_keys())
    with pytest.raises(ValueError, match="trim"):
        audio.render([tmp_path], [2], [], audio.Mastering(), tmp_path, tmp_path, "", trims_db=[])


def test_sample_keeps_next_lead_and_local_mix_trim(tmp_path):
    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "recorded"}}})
    store = Store(tmp_path)
    m = guided(49)
    m.segments[3].trim_db = -2.5
    src = tmp_path / "raw.wav"
    for i, s in enumerate(m.segments):
        tone = 0.1 * np.sin(2 * np.pi * (200 + i) * np.arange(48000) / 48000)
        sf.write(src, np.r_[np.zeros(14400), tone, np.zeros(7200)], 48000)
        recordings.prepare(store, m, src, [], selected=s.id)
    p = Production(store, m)
    pauses = p.pauses.copy()
    r = p.sample("part2", "part3")
    assert p.pauses == pauses
    assert r["pauses_s"][1] == pytest.approx(pauses[3] + 0.3)
    assert "trim_db" not in r["takes"][0]["source"]
    assert r["takes"][1]["source"]["trim_db"] == -2.5
    assert r["takes"][1]["level_db"] == pytest.approx(r["takes"][0]["level_db"] - 2.5, abs=0.1)
    assert all(t["within_bounds"] for t in r["pacing"]["rests"])
    assert r["technical_passed"], r["issues"]


def test_inspect_finds_detached_source_before_mixing(tmp_path):
    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "recorded"}}})
    store = Store(tmp_path)
    m = guided(49)
    raw = tmp_path / "raw.wav"
    for i, segment in enumerate(m.segments):
        samples = np.r_[
            np.zeros(14400),
            0.12 * np.sin(2 * np.pi * (167 + i) * np.arange(48000) / 48000),
            np.zeros(7200),
        ]
        if i == 3:
            samples[380:580] = 0.04
        sf.write(raw, samples, 48000)
        recordings.prepare(store, m, raw, [], selected=segment.id)
    p = Production(store, m)
    result = p.inspect()
    assert not result["passed"] and result["inspection_only"]
    assert result["duration_s"] == 49
    assert result["takes"][3]["isolated_sounds"][0]["at_s"] == pytest.approx(0.008, abs=0.002)
    assert any("part3" in message for message in result["issues"])
    assert not p.dir.exists() and not p.cache.exists()
    sf.write(p.voice.files[m.segments[0].text], np.zeros(480), 48000)
    with pytest.raises(ValueError, match="Prepared recording changed"):
        p.inspect()


def test_script_and_plan_check_the_actual_words_and_layer_limits(tmp_path):
    from meditation_factory.workspace import Workspace

    g = score.parse("demo", EXAMPLE.read_text(), Editorial())
    cfg = Workspace.model_validate(
        {"voices": {"default": {"pronunciation": {"room": "hold your breath"}}}}
    )
    assert "potentially unsafe breathing" in score.preflight(g, cfg)["issues"]
    cfg.voices["default"].provider = "recorded"
    assert any("before importing" in x for x in score.preflight(g, cfg)["issues"])
    sf.write(tmp_path / "bed.wav", np.zeros(48000), 48000)
    cfg = Workspace.model_validate(
        {
            "beds": {
                "quiet": [
                    {
                        "kind": "file",
                        "path": "bed.wav",
                        "license": "test",
                        "placements": [{"after_segment": 1, "duration_s": 3}],
                    }
                ]
            }
        }
    )
    assert (
        "Ambience placement outside source or script" in score.preflight(g, cfg, tmp_path)["issues"]
    )
    assert any("breath" in line for line in score.preflight(guided(), Workspace())["advisories"])
