"""Cross-check built stems, job status and the human listening boundary."""

import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import test_pipeline
from pydantic import ValidationError
from test_publication import approved

from meditation_factory import audio, learning, pacing
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import Manifest, draft
from meditation_factory.workspace import Store, read, save

job = test_pipeline.job


@pytest.mark.parametrize("rate", [44100, 48000])
def test_independent_silence_measurement_and_zero_length_join(tmp_path, rate):
    paths = []
    for i in range(3):
        path = tmp_path / f"{i}.wav"
        sf.write(path, 0.1 * np.sin(np.arange(24003 + i) * (0.07 + 0.009 * i)), 24000)
        paths.append(path)
    gaps = [0, 1.4754, 2.004]
    result = audio.render(
        paths, gaps, [], audio.Mastering(rate=rate), tmp_path, tmp_path, "Trial", arrival_s=0.25
    )
    checks = result["pause_checks"]
    assert result["passed"]
    assert checks["passed"] and checks["arrival_frames"] == round(0.25 * rate)
    assert [r["actual_frames"] for r in checks["gaps"]] == [round(g * rate) for g in gaps]
    assert all(r["silent"] for r in checks["gaps"])

    def verify():
        return audio.verify_timeline(
            paths, gaps, tmp_path / "voice.wav", result["speech_frames"], rate, 0.25
        )

    assert verify()["passed"]
    with sf.SoundFile(tmp_path / "voice.wav", "r+") as f:
        f.seek(result["speech_frames"][1][1] + rate)
        f.write(np.array([0.01]))
    assert not verify()["passed"] and not verify()["gaps"][1]["silent"]
    result["speech_frames"].pop()
    assert not verify()["passed"]


def test_wrong_join_fails_even_when_total_time_matches(tmp_path):
    rate = 24000
    clip = tmp_path / "clip.wav"
    sf.write(clip, np.ones(rate) * 0.03, rate)
    stem = tmp_path / "stem.wav"
    sf.write(stem, np.zeros(4 * rate), rate)
    spans = [(0, rate), (2 * rate + 1, 3 * rate + 1)]
    proof = audio.verify_timeline([clip, clip], [1, 1], stem, spans, rate, 0)
    assert not proof["passed"]
    assert [r["actual_frames"] for r in proof["gaps"]] == [rate + 1, rate - 1]


def test_lifecycle_status_and_current_review(job):
    p = job()
    assert p.status()["lifecycle"] == "draft"
    test_pipeline.authorize(p)
    assert p.status()["lifecycle"] == "validated"
    p.produce()
    assert p.qa()["lifecycle"] == "qa_passed"
    review = test_pipeline.fixture_review(p)
    status = p.status()
    assert status["lifecycle"] == "awaiting_human_review"
    assert status["human_review_required"] and not status["release_approved"]
    p.listen("one", "test only", review)
    assert p.status()["lifecycle"] == "human_reviewed"
    p.approve("two", test_pipeline.fixture_clearance(p))
    assert p.status()["lifecycle"] == "approved"
    p.export()
    assert p.status()["lifecycle"] == "published" and p.status()["release_approved"]
    p.retire()
    assert p.status()["lifecycle"] == "retired" and not p.status()["release_approved"]


def test_failed_qa_is_never_a_passed_milestone(job):
    p = test_pipeline.authorize(job())

    def render(*args):
        return {
            **test_pipeline.fake_render(*args),
            "passed": False,
            "issues": ["synthetic failure"],
        }

    p.renderer = render
    p.produce()
    assert p.status()["lifecycle"] == "qa_failed"
    assert not p.status()["technical_passed"]


def test_spoken_calibration_excludes_authored_space_and_retains_audio_cache(tmp_path):
    save(tmp_path / "workspace.json", {"voices": {"default": {"wpm": 95}}})
    store = Store(tmp_path)
    m = draft(
        "test",
        "Morning",
        store.cfg.editorial,
        text="Take the time to look around.\n\nFeel both feet.",
        target_s=24,
    )
    p = test_pipeline.authorize(Production(store, m), "0")
    result = p.produce()
    pace = result["pacing"]
    assert 94 < pace["phrase_wpm"] < 97 and pace["programme_wpm"] == 22.5
    assert pace["calibration"] == {"min_wpm": 85, "max_wpm": 105, "within_range": True}
    modified = Manifest.model_validate({**m.model_dump(), "calibration_wpm": [110, 130]})
    assert Production(store, modified).estimate()["uncached"] == 0
    assert not pacing.summary(modified, result)["calibration"]["within_range"]
    for limits in [[105, 85], [0, 90], [95], ["wrong", 130]]:
        with pytest.raises(ValidationError):
            Manifest.model_validate({**m.model_dump(), "calibration_wpm": limits})


@pytest.mark.parametrize(
    ("contract", "key"),
    [("manifest", "segments"), ("workspace", "mastering"), ("catalogue", "items")],
)
def test_json_schemas_do_not_need_a_workspace(tmp_path, contract, key, capsys):
    assert main(["-w", str(tmp_path), "schema", contract]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert key in schema["properties"] and schema["additionalProperties"] is False
    assert not list(tmp_path.iterdir())


def test_withdrawal_without_a_provider_or_original_manifest(job, tmp_path, capsys):
    p = approved(job)
    f = Path(p.export())
    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "recorded"}}})
    assert main(["-w", str(tmp_path), "retire", "sit", "--version", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["stage"] == "retired"
    assert not read(f)["items"] and read(p.file)["stage"] == "retired"


def test_rejected_waveform_is_blocked_across_voice_names(job):
    p = test_pipeline.authorize(job())
    p.produce()
    learning.record(p, "Rest", "Reject this exact recording", "one", "s01")

    class Alias(test_pipeline.Metered):
        def identity(self):
            return "renamed"

    q = Production(p.store, p.m, renderer=test_pipeline.fake_render, providers={"metered": Alias})
    test_pipeline.authorize(q).produce()
    assert p.state["sources"]["s01"]["sha256"] == q.state["sources"]["s01"]["sha256"]
    assert q.audit(test_pipeline.evidence(q))["rejected_segments"] == ["s01"]
    assert learning.findings(q)[0] == {}


def test_resumable_orphaned_withdrawal(job, tmp_path, monkeypatch):
    p = approved(job)
    index = Path(p.export())
    save(tmp_path / "workspace.json", {})
    original = Path.replace

    def interrupt_after_removal(path, dest):
        if dest == p.file and not read(index)["items"]:
            raise OSError("lost power")
        return original(path, dest)

    cmd = ["-w", str(tmp_path), "retire", "sit", "--version"]
    assert main([*cmd, "0"]) == 2 and main([*cmd, "2"]) == 2
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt_after_removal)
        assert main([*cmd, "1"]) == 2
    assert read(p.file)["stage"] == "retiring" and not read(index)["items"]
    assert main([*cmd, "1"]) == 0
    assert read(p.file)["stage"] == "retired"


def test_orphaned_withdrawal_refuses_foreign_receipt(job, tmp_path):
    p = approved(job)
    index = Path(p.export())
    proof = next((p.store.internal / "proofs").glob("*.json"))
    save(proof, {**read(proof), "revision": "../../elsewhere"})
    assert main(["-w", str(tmp_path), "retire", "sit", "--version", "1"]) == 2
    assert len(read(index)["items"]) == 1 and read(p.file)["stage"] == "published"


def test_repeated_rendered_span_fails_even_with_correct_gap_and_different_sources(tmp_path):
    r = 24000
    a, b = (0.1 * np.sin(2 * np.pi * f * np.arange(r) / r) for f in (170, 191))
    sf.write(tmp_path / "a.wav", a, r)
    sf.write(tmp_path / "b.wav", b, r)
    stem = tmp_path / "voice.wav"
    sf.write(stem, np.r_[a, np.zeros(r), a], r)
    paths = [tmp_path / "a.wav", tmp_path / "b.wav"]
    spans = [(0, r), (2 * r, 3 * r)]
    report = audio.verify_timeline(paths, [1, 0], stem, spans, r, 0)
    assert not report["passed"]
    assert report["gaps"][1]["duplicate_of"] == 1
    sf.write(stem, np.r_[a, np.zeros(r), b], r)
    assert audio.verify_timeline(paths, [1, 0], stem, spans, r, 0)["passed"]


def test_rejection_cannot_be_bypassed_by_rewrapping_the_waveform(job):
    p = test_pipeline.authorize(job())
    p.produce()
    learning.record(p, "Rest", "Exact samples rejected", "one", "s01")

    class Rewrap(test_pipeline.Metered):
        def identity(self):
            return "new file"

        def speak(self, line, path):
            report = super().speak(line, path)
            x, r = sf.read(path)
            sf.write(path, x, r, format="WAV", subtype="PCM_24")
            return report

    q = Production(p.store, p.m, renderer=test_pipeline.fake_render, providers={"metered": Rewrap})
    test_pipeline.authorize(q).produce()
    assert p.state["sources"]["s01"]["sha256"] != q.state["sources"]["s01"]["sha256"]
    assert q.audit(test_pipeline.evidence(q))["rejected_segments"] == ["s01"]


def test_block_released_sources_that_no_longer_match_report(job):
    p = approved(job)
    state = read(p.file)
    state["sources"]["s01"]["sha256"] = "0" * 64
    save(p.file, state)
    with pytest.raises(ValueError, match="sources"):
        job().qa()


def test_unreadable_voice_history_cannot_silently_clear_a_rejection(job, monkeypatch):
    p = test_pipeline.authorize(job())
    p.produce()
    learning.record(p, "Rest", "Check stress", "one", "s01")
    hidden = learning._folder(p.store, p.snapshot["voice"], p.m.language)
    original = Path.iterdir

    def files(path):
        if path == hidden:
            raise PermissionError("not readable")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", files)
    with pytest.raises((ValueError, PermissionError)):
        p.audit(test_pipeline.evidence(p))


def test_composed_holds_are_excluded_only_from_their_own_spoken_span(tmp_path):
    from meditation_factory import recordings

    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "recorded"}}})
    store = Store(tmp_path)
    m = draft(
        "test",
        "Morning",
        store.cfg.editorial,
        text="Find some space to sit here.\n\nLook around you.",
        target_s=12,
    )
    rate = 24000
    x = 0.1 * np.sin(2 * np.pi * 178 * np.arange(int(1.35 * rate)) / rate)
    source = tmp_path / "source.wav"
    sf.write(source, np.r_[x, np.zeros(7200), x, np.zeros(rate), -x], rate)
    recordings.prepare(store, m, source, [[3.25, 3.75]], holds=[[1.35, 1.65, 1]])
    p = test_pipeline.authorize(Production(store, m), "0")
    before = p.inspect()["pacing"]
    sample = p.sample("s01", "s01", dry=True)["pacing"]
    result = p.produce()["pacing"]
    for rate_info in [before, sample, result]:
        first = rate_info["passages"][0]
        assert first["wpm"] == pytest.approx(120, abs=2)
        assert abs(round(1000 * (first["end_s"] - first["at_s"])) - 4000) <= 40
        assert rate_info["hold_s"] == 1
        assert not rate_info["calibration"]["within_range"]
    assert result["passages"][1]["hold_s"] == 0
    assert p.sample("s02", "s02", dry=True)["pacing"]["hold_s"] == 0


def test_new_cap_keeps_verified_mix_until_the_next_render(job):
    p = test_pipeline.authorize(job())
    p.produce()
    build = p.qa()["build"]
    p.authorize(Decimal(1), ["s01"])
    status = p.status()
    assert status["stage"] == "approved for generation"
    assert status["lifecycle"] == p.qa()["lifecycle"] == "validated"
    assert status["technical_passed"] and status["build"] == build
    assert not status["release_approved"]
    p.produce(["s01"])
    assert p.status()["lifecycle"] == "qa_passed" and p.state["build"] != build
