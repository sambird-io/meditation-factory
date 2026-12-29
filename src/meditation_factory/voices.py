"""Speech adapters return a mono WAV and reported usage, never a billing guess."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Annotated, Protocol

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

from .scripts import visible

Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=8)]
Unit = Annotated[float, Field(ge=0, le=1)]


class Dictionary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pronunciation_dictionary_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    version_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    provider: str = "mock"
    model: str = "eleven_multilingual_v2"
    voice_env: str = Field(
        default="ELEVENLABS_VOICE_ID", pattern=r"^ELEVENLABS_VOICE_ID(_[A-Z0-9_]+)?$"
    )
    rights: str = ""
    commercial_use: bool = Field(default=False, strict=True)
    human_performance: bool = Field(default=False, strict=True)
    usd_per_k: Money = Decimal("0.08")
    wpm: int = Field(default=105, ge=40, le=240)
    speed: float = Field(default=1.0, ge=0.7, le=1.2)
    stability: Unit = 0.6
    similarity: Unit = 0.75
    style: Unit = 0
    neighbour_context: bool = False
    pronunciation: dict[str, str] = {}
    dictionaries: list[Dictionary] = Field(default_factory=list, max_length=3)
    watch_words: dict[str, str] = {}
    sentence_s: float = Field(default=1, ge=0, le=30)
    paragraph_s: float = Field(default=2, ge=0, le=60)
    reflective_s: float = Field(default=5, gt=0, le=120)
    warmth: str = "Quiet and conversational"
    breath: str = "Natural, no added sounds"
    intonation: str = "Let each invitation settle"

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        # The existing synthetic default retains the exact snapshot and keys.
        settings = handler(self)
        if not self.human_performance:
            settings.pop("human_performance", None)
        return settings

    @model_validator(mode="after")
    def origin(self):
        if self.rights:
            visible(self.rights)
        if self.human_performance and (self.provider != "recorded" or not self.rights.strip()):
            raise ValueError("A human performance requires a recorded profile and rights record")
        return self

    def spoken(self, text: str) -> str:
        if not self.pronunciation:
            return text
        aliases = {word.casefold(): sub for word, sub in self.pronunciation.items()}
        if len(aliases) != len(self.pronunciation) or any(
            not w.strip() or not sub.strip() for w, sub in aliases.items()
        ):
            raise ValueError("Use nonblank, distinct pronunciation entries")
        # Longest phrase wins. Never run another rule against an inserted alias.
        terms = "|".join(re.escape(w) for w in sorted(aliases, key=len, reverse=True))
        return re.sub(
            r"(?<!\w)(?:" + terms + r")(?!\w)",
            lambda m: aliases.get(m[0].casefold(), m[0]),
            text,
            flags=re.IGNORECASE,
        )


@dataclass(frozen=True)
class Line:
    text: str
    language: str
    direction: str
    previous_text: str = ""
    next_text: str = ""


class Voice(Protocol):
    paid: bool

    def preflight(self) -> None: ...
    def identity(self) -> str: ...
    def estimate(self, line: Line) -> Decimal: ...
    def speak(self, line: Line, path: Path) -> dict: ...


class TransientError(RuntimeError):
    """Only transient errors may be retried, with a fresh reservation."""


class Mock:
    paid = False

    def __init__(self, profile: Profile):
        self.profile = profile

    def preflight(self) -> None:
        pass

    def identity(self) -> str:
        return "timing-tone-v2"

    def estimate(self, line: Line) -> Decimal:
        return Decimal(0)

    def speak(self, line: Line, path: Path) -> dict:
        rate = 24000
        duration = 60 * len(line.text.split()) / self.profile.wpm
        t = np.arange(round(rate * duration)) / rate
        # Whole-Hz buckets made unrelated equal-length paragraphs sound identical.
        # Vary phase too, so nearby frequencies remain distinct after PCM encoding.
        fingerprint = sha256(line.text.encode()).digest()
        hz = 150 + 140 * int.from_bytes(fingerprint[:6], "big") / 2**48
        phase = 2 * np.pi * int.from_bytes(fingerprint[6:10], "big") / 2**32
        envelope = np.minimum(1, np.minimum(t, duration - t) * 50)
        tone = (0.12 + 0.06 * np.cos(20 * t)) * np.sin(2 * np.pi * hz * t + phase) * envelope
        sf.write(path, tone, rate, format="WAV")
        return {"reported_usd": "0"}


class ElevenLabs:
    paid = True

    def __init__(self, profile: Profile):
        if profile.model not in {"eleven_multilingual_v2", "eleven_flash_v2_5"}:
            raise ValueError("Use eleven_multilingual_v2 or eleven_flash_v2_5 for speed control")
        if profile.usd_per_k < (
            Decimal("0.08") if profile.model.endswith("_v2") else Decimal("0.04")
        ):
            raise ValueError(
                "Rate below supported list price. Set a conservative rate including premiums"
            )
        self.profile = profile
        self.voice = os.environ.get(profile.voice_env, "")

    def identity(self) -> str:
        if not re.fullmatch("[A-Za-z0-9_-]{5,128}", self.voice):
            raise ValueError(f"Set {self.profile.voice_env} privately before estimating")
        return sha256(self.voice.encode()).hexdigest()

    def estimate(self, line: Line) -> Decimal:
        # Reserve for every transmitted character, even if the provider discounts context.
        size = len(line.text) + len(line.previous_text) + len(line.next_text)
        if size > 10000:
            raise ValueError("Split narration into segments of at most 10,000 characters")
        return self.profile.usd_per_k * size / 1000

    def preflight(self) -> None:
        key = os.environ.get("ELEVENLABS_API_KEY", "")
        if not re.fullmatch(r"[!-~]+", key) or not self.profile.rights.strip():
            raise ValueError("Set ELEVENLABS_API_KEY and document voice rights before generation")
        visible(self.profile.rights)
        self.identity()

    @staticmethod
    def _pcm(response):
        # Reading a fixed maximum does not make http.client detect an early EOF.
        limit = 64_000_000
        headers = {key.lower(): value for key, value in response.headers.items()}
        size = headers.get("content-length")
        kind = headers.get("content-type", "").partition(";")[0].strip().lower()
        if kind not in {
            "",
            "audio/pcm",
            "audio/x-pcm",
            "audio/raw",
            "application/octet-stream",
        } or (size is not None and (not re.fullmatch("[0-9]{1,9}", size) or int(size) > limit)):
            raise ValueError("Expected raw PCM from the speech provider")
        raw = response.read(limit + 1)
        if (
            not raw
            or len(raw) % 2
            or len(raw) > limit
            or (size is not None and len(raw) != int(size))
            or raw.startswith((b"ID3", b"OggS", b"fLaC"))
            or (raw.startswith(b"RIFF") and raw[8:12] == b"WAVE")
        ):
            raise ValueError("Invalid or truncated PCM response")
        return raw, {k: headers.get(k) for k in ("character-cost", "request-id")}

    def cache_input(self, line: Line) -> dict:
        """Use the actual request body. Private direction and predicted WPM stay local."""
        p = self.profile
        body = {
            "model_id": p.model,
            "text": line.text,
            "voice_settings": {
                "speed": p.speed,
                "stability": p.stability,
                "similarity_boost": p.similarity,
                "style": p.style,
            },
        }
        if p.dictionaries:
            body["pronunciation_dictionary_locators"] = [d.model_dump() for d in p.dictionaries]
        if line.previous_text:
            body["previous_text"] = line.previous_text
        if line.next_text:
            body["next_text"] = line.next_text
        return body

    def speak(self, line: Line, path: Path) -> dict:
        self.preflight()
        key = os.environ["ELEVENLABS_API_KEY"]
        body = self.cache_input(line)
        conn = HTTPSConnection("api.elevenlabs.io", timeout=90)
        try:
            try:
                conn.request(
                    "POST",
                    f"/v1/text-to-speech/{self.voice}?output_format=pcm_24000",
                    json.dumps(body).encode(),
                    {"xi-api-key": key, "Content-Type": "application/json"},
                )
                response = conn.getresponse()
            except ValueError:
                raise ValueError(
                    "Invalid speech provider request. Check private settings"
                ) from None
            if response.status == 429 or response.status >= 500:
                raise TransientError(f"Speech provider HTTP {response.status}")
            if response.status != 200:
                raise ValueError(
                    f"Speech provider HTTP {response.status}. Check plan, model and credentials"
                )
            raw, usage = self._pcm(response)
        except (OSError, HTTPException):
            raise TransientError("Speech transport interrupted") from None
        finally:
            conn.close()
        sf.write(path, np.frombuffer(raw, dtype="<i2"), 24000, format="WAV")
        return {**usage, "reported_usd": None}


VOICES: dict[str, type[Voice]] = {"mock": Mock, "elevenlabs": ElevenLabs}
