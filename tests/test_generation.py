"""Offline provider, accounting, preflight and recovery regressions."""

import json
from decimal import Decimal

import pytest
import test_pipeline
from test_pipeline import Metered, authorize

from meditation_factory import audio, voices
from meditation_factory.cli import main
from meditation_factory.engine import Production
from meditation_factory.scripts import draft
from meditation_factory.workspace import Store, read, save

job = test_pipeline.job


def test_provider_cannot_rewrite_local_reservations(job, monkeypatch):
    def speak(self, line, path):
        voices.Mock.speak(self, line, path)
        return {
            "reserved_usd": "0",
            "job": "remote-job",
            "time": "2000-01-01",
            "reported_usd": "0.06",
            "request-id": "remote-request",
        }

    monkeypatch.setattr(Metered, "speak", speak)
    p = authorize(job(amount="0.20"), "0.20")
    p.produce()
    totals = p.costs()
    assert totals["attempts"] == 2
    assert totals["job_reserved_usd"] == "0.20"
    assert totals["reported_usd"] == "0.12" and totals["pending_requests"] == 0
    assert all(
        r["job"] == p.job and r["provider_usage"]["request-id"] == "remote-request"
        for r in totals["usage"]
    )
    with pytest.raises(ValueError, match="Job spending"):
        p.produce(["s01"])


@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity"])
def test_paid_adapter_needs_positive_estimate(job, monkeypatch, amount):
    monkeypatch.setattr(Metered, "estimate", lambda self, line: Decimal(amount))
    p = job()
    with pytest.raises(ValueError, match="estimate"):
        authorize(p)
    assert not Metered.calls and p.costs()["attempts"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("reserved_usd", "-0.10"),
        ("reserved_usd", "0"),
        ("reserved_usd", "NaN"),
        ("reserved_usd", True),
        ("time", "2021"),
        ("time", "2999-06-02T00:00:00+00:00"),
        ("status", "skipped"),
        ("job", ""),
        ("characters", False),
        ("key", "oops"),
    ],
)
def test_damaged_ledger_stops_retake(job, field, value):
    p = authorize(job())
    p.produce()
    path = next(p.store.ledger.glob("*.json"))
    save(path, {**read(path), field: value})
    with pytest.raises(ValueError, match="ledger"):
        p.produce(["s01"])
    assert len(Metered.calls) == 2


def test_cached_pair_is_bound_to_request(job):
    p = authorize(job())
    p.produce()
    a, b = [key for _, _, key in p.take_keys()]
    for ext in (".wav", ".json"):
        left, right = p.cache / (a + ext), p.cache / (b + ext)
        one, two = left.read_bytes(), right.read_bytes()
        left.write_bytes(two)
        right.write_bytes(one)
    with pytest.raises(ValueError, match="Invalid cached take"):
        p.produce()
    assert len(Metered.calls) == 2


def test_failed_regeneration_preserves_selection_and_current_build(job):
    p = authorize(job(), "0.20")
    p.produce()
    current = read(p.file)
    with pytest.raises(ValueError, match="Job spending"):
        p.produce(["s02"])
    assert p.state == current == read(p.file)
    assert p.estimate()["uncached"] == 0 and p.qa()["technical_passed"]


def test_ledger_readable_without_provider_settings(job, tmp_path, capsys, monkeypatch):
    p = authorize(job())
    p.produce()
    save(tmp_path / "sit.json", p.m.model_dump(mode="json"))
    save(tmp_path / "workspace.json", {"voices": {"default": {"provider": "elevenlabs"}}})
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    assert main(["-w", str(tmp_path), "cost", "sit"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["attempts"] == 2 and data["job_reserved_usd"] == "0.20"
    assert data["reported_usd"] is None


def test_codecs_checked_before_first_metered_request(job, monkeypatch, tmp_path):
    p = authorize(job())
    p.renderer = audio.render
    monkeypatch.setenv("FFMPEG", str(tmp_path / "missing-ffmpeg"))
    with pytest.raises(ValueError, match="FFmpeg"):
        p.produce()
    assert not Metered.calls and p.costs()["attempts"] == 0


@pytest.mark.parametrize("key", [" test", "invalid\nkey", "invalid\tkey", "é"])
def test_invalid_key_is_rejected_before_reservation(tmp_path, monkeypatch, key):
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "fixture")
    monkeypatch.setenv("ELEVENLABS_API_KEY", key)
    monkeypatch.setattr(voices, "HTTPSConnection", lambda *a, **kw: pytest.fail("network"))
    save(
        tmp_path / "workspace.json",
        {
            "voices": {"default": {"provider": "elevenlabs", "rights": "test"}},
            "budget": {"month_usd": "1", "job_usd": "1"},
        },
    )
    store = Store(tmp_path)
    p = authorize(Production(store, draft("sit", "Example", store.cfg.editorial, text="Sit here.")))
    with pytest.raises(ValueError, match="API_KEY") as err:
        p.produce()
    assert key not in str(err.value) and not p.costs()["attempts"]


@pytest.mark.parametrize(
    ("headers", "data"),
    [
        ({"content-length": "6000"}, b"\x01\x00" * 1600),
        ({"content-type": "text/html"}, b"ok" * 1500),
        ({"content-type": "audio/mpeg"}, b"ID3!" * 1500),
        ({"content-type": "audio/pcm"}, b"RIFF\x00\x00\x00\x00WAVE" + b"X" * 3000),
        ({"content-type": "application/json"}, b"{}" * 1500),
        ({"content-type": "audio/pcm"}, b"x" * 3001),
        ({"content-type": "audio/pcm"}, b""),
        ({"content-length": "invalid"}, b"xx" * 1500),
    ],
)
def test_pcm_contract_rejects_corrupt_responses(tmp_path, monkeypatch, headers, data):
    class Connection:
        status = 200

        def __init__(self, *a, **kw):
            self.headers = headers

        def request(self, *a, **kw):
            pass

        def getresponse(self):
            return self

        def read(self, n):
            return data

        def close(self):
            pass

    monkeypatch.setattr(voices, "HTTPSConnection", Connection)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "fixture")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "fixture")
    v = voices.ElevenLabs(voices.Profile(provider="elevenlabs", rights="test only"))
    wav = tmp_path / "test.wav"
    with pytest.raises(ValueError, match="PCM"):
        v.speak(voices.Line("One word.", "en-GB", "private"), wav)
    assert not wav.exists()


def test_prepare_missing_voice_is_a_cli_error(tmp_path, capsys):
    save(tmp_path / "workspace.json", {})
    m = draft("sit", "Example", Store(tmp_path).cfg.editorial, text="Sit here.")
    save(tmp_path / "sit.json", {**m.model_dump(), "narration": "unconfigured"})
    assert main(["-w", str(tmp_path), "prepare", "sit", "--source", str(tmp_path / "no.wav")]) == 2
    assert "voice" in json.loads(capsys.readouterr().err)["error"].lower()


def test_actual_overrun_blocks_next_request_without_rewriting_reservation(job, monkeypatch):
    original = Metered.speak

    def returned(self, line, path):
        return {**original(self, line, path), "reported_usd": "0.11"}

    monkeypatch.setattr(Metered, "speak", returned)
    p = authorize(job(), "0.20")
    with pytest.raises(ValueError, match="Job spending"):
        p.produce()
    assert len(Metered.calls) == 1
    assert p.costs()["job_reserved_usd"] == "0.10"
    assert p.costs()["job_exposure_usd"] == "0.11"


def test_missing_cache_receipt_can_be_explicitly_requoted(job):
    p = authorize(job(), "0.20")
    p.produce()
    name, line, key = next(p.take_keys())
    (p.cache / f"{key}.json").unlink()
    with pytest.raises(ValueError, match="Invalid cached take"):
        p.authorize(Decimal(".30"))
    assert p.estimate([name])["uncached_characters"] == len(line.text)
    p.authorize(Decimal(".30"), [name])
    assert p.produce([name])["passed"]
    assert len(Metered.calls) == 3


@pytest.mark.parametrize(
    ("fault", "exception"), [(TimeoutError, voices.TransientError), (ValueError, ValueError)]
)
def test_transport_errors_do_not_contain_private_request(monkeypatch, tmp_path, fault, exception):
    class Broken:
        def __init__(self, *a, **kw):
            pass

        def request(self, method, url, body, headers):
            raise fault(headers["xi-api-key"] + " " + url + " " + body.decode("utf8"))

        def close(self):
            pass

    monkeypatch.setattr(voices, "HTTPSConnection", Broken)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "sensitive-test-value")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "sensitive-voice")
    voice = voices.ElevenLabs(voices.Profile(provider="elevenlabs", rights="test"))
    with pytest.raises(exception) as info:
        voice.speak(voices.Line("sensitive passage", "en-GB", "direction"), tmp_path / "bad.wav")
    assert "sensitive" not in str(info.value)


def test_malformed_audio_stays_pending_and_out_of_cache(job, monkeypatch):
    import numpy as np
    import soundfile as sf

    def broken(self, line, path):
        sf.write(path, np.zeros(24000), 24000, format="WAV")
        return {"reported_usd": None}

    monkeypatch.setattr(Metered, "speak", broken)
    p = authorize(job())
    with pytest.raises(ValueError, match="Silent"):
        p.produce()
    assert not list(p.cache.iterdir())
    assert p.costs()["pending_requests"] == 1 and p.costs()["reported_usd"] is None


def test_absent_paid_pair_needs_explicit_retake_even_after_mix_edit(job):
    p = authorize(job())
    p.produce()
    name, _, key = next(p.take_keys())
    for ext in (".wav", ".json"):
        (p.cache / f"{key}{ext}").unlink()
    with pytest.raises(ValueError, match="Missing paid take"):
        job(ambience="rain").estimate()
    with pytest.raises(ValueError, match="Missing paid take"):
        p.produce()
    assert len(Metered.calls) == 2
    assert p.produce([name])["passed"]
    assert len(Metered.calls) == 3


def test_reported_charge_survives_a_bad_waveform(job, monkeypatch):
    import numpy as np
    import soundfile as sf

    def broken(self, line, path):
        sf.write(path, np.zeros(24000), 24000, format="WAV")
        return {"reported_usd": Decimal("0.30")}

    monkeypatch.setattr(Metered, "speak", broken)
    p = authorize(job(), "0.30")
    with pytest.raises(ValueError, match="Silent"):
        p.produce()
    assert p.costs()["job_exposure_usd"] == "0.30"
    with pytest.raises(ValueError, match="Job spending"):
        p.produce(["s01"])
    assert p.costs()["attempts"] == 1


def test_invalid_usage_never_installs_audio(job, monkeypatch):
    def bad_report(self, line, path):
        voices.Mock.speak(self, line, path)
        return {"reported_usd": "NaN"}

    monkeypatch.setattr(Metered, "speak", bad_report)
    p = authorize(job())
    with pytest.raises(ValueError, match="USD"):
        p.produce()
    assert p.costs()["pending_requests"] == 1 and not list(p.cache.iterdir())


def test_only_transmitted_edits_invalidate_elevenlabs_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "fixture")
    save(
        tmp_path / "workspace.json",
        {"voices": {"default": {"provider": "elevenlabs", "rights": "test"}}},
    )
    store = Store(tmp_path)
    m = draft("sit", "Example", store.cfg.editorial, text="Stay here.\n\nNotice something near.")

    def keys():
        return [key for _, _, key in Production(store, m).take_keys()]

    first = keys()
    profile = store.cfg.voices["default"]
    profile.wpm = 95
    profile.warmth = "Lightly"
    profile.intonation = "Even"
    profile.breath = "Ordinary"
    m.segments[0].direction = "Softer"
    assert keys() == first
    m.segments[0].text = "Stay with this."
    changed = keys()
    assert changed[0] != first[0] and changed[1] == first[1]
    profile.speed = 0.98
    assert all(a != b for a, b in zip(keys(), changed, strict=True))


@pytest.mark.parametrize(
    "fault",
    ["silent", "short", "channels", "nan", "changed", "deleted", "late", "early", "empty_event"],
)
def test_invalid_bed_stops_before_the_first_reservation(job, tmp_path, fault):
    import numpy as np
    import soundfile as sf

    setup = job()
    x = np.linspace(-0.1, 0.1, 24000, dtype=np.float32)
    y = x.copy()
    if fault == "silent":
        y *= 0
    elif fault == "short":
        y = x[:480]
    elif fault == "channels":
        y = np.column_stack((x, x, x))
    elif fault == "nan":
        y[0] = np.nan
    elif fault == "empty_event":
        y[:18000] = 0
    path = tmp_path / "source.wav"
    sf.write(path, y, 24000, subtype="FLOAT")
    placements = []
    if fault in {"late", "early", "empty_event"}:
        placements = [
            audio.Placement(
                after_segment=2 if fault == "late" else 1,
                offset_s={"late": 30, "early": -30}.get(fault, 0),
                duration_s=0.5,
                fade_s=0.1,
            )
        ]
    setup.store.cfg.beds["quiet"] = [
        audio.Layer(kind="file", path="source.wav", license="synthetic", placements=placements)
    ]
    p = authorize(Production(setup.store, setup.m, providers={"metered": Metered}))
    if fault == "changed":
        sf.write(path, -x, 24000, subtype="FLOAT")
    elif fault == "deleted":
        path.unlink()
    before = p.file.read_bytes()
    with pytest.raises(ValueError, match="(?i)ambience|layer|audio"):
        p.produce()
    assert not Metered.calls and not p.costs()["attempts"]
    assert p.file.read_bytes() == before


def test_preflight_checks_full_printed_stem_without_rejecting_silence(tmp_path):
    import numpy as np
    import soundfile as sf

    rate = 48000
    bed = tmp_path / "stem.wav"
    layer = audio.Layer(kind="stem", path=bed.name, level_db=-12, duck_db=0, license="fixture")
    data = np.zeros((rate, 2))
    sf.write(bed, data, rate, subtype="FLOAT")
    audio.preflight_layers([layer], audio.Mastering(), tmp_path, [(0, rate)], rate)
    data[377, 0] = np.nan
    sf.write(bed, data, rate, subtype="FLOAT")
    with pytest.raises(ValueError, match="stem"):
        audio.preflight_layers([layer], audio.Mastering(), tmp_path, [(0, rate)], rate)


@pytest.mark.parametrize("mode", ["other_free", "same_free", "cached_only"])
def test_zero_cost_jobs_allowed_after_prior_spend(job, tmp_path, mode):
    p = authorize(job())
    p.produce()
    assert len(Metered.calls) == 2
    old = read(tmp_path / "workspace.json")
    cfg = {"voices": old["voices"]} if mode == "cached_only" else {}
    save(tmp_path / "workspace.json", cfg)
    m = p.m.model_copy(update={"id": "other"}) if mode == "other_free" else p.m
    q = Production(
        Store(tmp_path),
        m,
        renderer=test_pipeline.fake_render,
        providers={"metered": Metered} if mode == "cached_only" else None,
    )
    q.review("editor")
    assert Decimal(q.estimate()["estimated_usd"]) == 0
    q.authorize(Decimal(0))
    q.produce()
    assert len(Metered.calls) == 2
    if mode == "cached_only":
        with pytest.raises(ValueError):
            q.produce(["s01"])
        assert len(Metered.calls) == 2


@pytest.mark.parametrize("when", ["before", "during"])
def test_provider_identity_is_bound_to_authorisation_and_response(job, when):
    class Switch(Metered):
        selected = "original"

        def identity(self):
            return self.selected

        def speak(self, line, path):
            self.selected = "other"
            return super().speak(line, path)

    setup = job()
    p = authorize(Production(setup.store, setup.m, providers={"metered": Switch}))
    if when == "before":
        p.voice.selected = "other"
    with pytest.raises(ValueError, match="changed"):
        p.produce()
    assert not list(p.cache.glob("*.wav"))
    assert len(Metered.calls) == (0 if when == "before" else 1)
    assert p.costs()["pending_requests"] == len(Metered.calls)


def test_similar_timing_tones_do_not_trip_the_real_duplicate_gate(tmp_path):
    # This pair has the same word count and collided in the old 140-tone palette.
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    m = draft(
        "anchor",
        "A quiet moment",
        store.cfg.editorial,
        text="Notice the sound.\n\nNotice the object.",
        target_s=12,
    )
    p = authorize(Production(store, m), "0")
    result = p.produce()
    assert result["technical_passed"] and result["pause_checks"]["passed"]
    first, second = (source["pcm_sha256"] for source in p.state["sources"].values())
    assert first != second
    assert p.voice.identity() != "timing-tone-v1"
    assert p.estimate()["uncached"] == 0
    p.produce(["s01"])
    assert p.state["sources"]["s01"]["pcm_sha256"] == first


@pytest.mark.parametrize("field", ["stage", "events", "takes", "hashes", "build", "cap"])
def test_malformed_journal_has_a_stable_recovery_error(tmp_path, capsys, field):
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    m = draft("anchor", "Pause", store.cfg.editorial, text="Feel the floor.", target_s=6)
    save(tmp_path / "anchor.json", m.model_dump(mode="json"))
    p = test_pipeline.authorize(Production(store, m, renderer=test_pipeline.fake_render), "0")
    p.produce()
    broken = read(p.file)
    del broken[field]
    save(p.file, broken)
    for command in (["status", "anchor"], ["list"], ["history", "anchor"], ["render", "anchor"]):
        assert main(["-w", str(tmp_path), *command]) == 2
        assert "production state" in json.loads(capsys.readouterr().err)["error"]
    assert read(p.file) == broken


def test_natural_session_labels_estimated_and_measured_unit_costs(job, tmp_path, capsys):
    p = authorize(job(timing="natural", target_s=180))
    save(tmp_path / "sit.json", p.m.model_dump(mode="json"))
    p.produce()
    charged = read(p.dir / p.state["build"] / "costs.json")
    assert charged["duration_basis"] == "rendered" and charged["duration_s"] == 12
    assert Decimal(charged["reserved_usd_per_minute"]) == 1
    assert main(["-w", str(tmp_path), "cost", "sit"]) == 0
    live = json.loads(capsys.readouterr().out)
    assert live["duration_basis"] == "target" and live["duration_s"] == 180
    assert Decimal(live["reserved_usd_per_minute"]) == Decimal("0.20") / 3
    assert live["job_reserved_usd"] == charged["job_reserved_usd"] == "0.20"


def test_cached_rerender_preflights_encoder_before_superseding_mix(tmp_path, monkeypatch):
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    m = draft("anchor", "Practice", store.cfg.editorial, text="Notice your feet.", target_s=8)
    p = authorize(Production(store, m), "0")
    assert p.produce()["technical_passed"]
    current = read(p.file)
    assert p.estimate()["uncached"] == 0
    monkeypatch.setenv("FFMPEG", str(tmp_path / "absent-encoder"))
    with pytest.raises(ValueError, match="Check FFmpeg"):
        p.produce()
    assert p.state == read(p.file) == current
    assert p.qa()["technical_passed"] and p.status()["build"] == current["build"]


@pytest.mark.parametrize("amount", ["1000001", "0.000000000000000"])
def test_unsupported_cap_cannot_strand_a_free_production(tmp_path, amount):
    save(tmp_path / "workspace.json", {})
    store = Store(tmp_path)
    m = draft("free", "Pause", store.cfg.editorial, text="Notice the chair.", target_s=9)
    p = Production(store, m)
    p.review("editor")
    previous = read(p.file)
    with pytest.raises(ValueError, match="Unsupported USD amount"):
        p.authorize(Decimal(amount))
    assert previous == p.state == read(p.file)
    q = Production(store, m)
    q.authorize(Decimal(0))
    assert Production(store, m).status()["lifecycle"] == "validated"
