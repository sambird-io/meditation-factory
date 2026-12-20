"""Offline word timestamps for a finished MP3. No reference text or network fallback."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def transcribe(path: Path, model_dir: Path, language: str, ffmpeg: str) -> dict:
    import numpy as np
    from faster_whisper import WhisperModel

    before = file_hash(path)
    if not (model_dir / "model.bin").is_file():
        raise ValueError("Choose a local faster-whisper model directory")
    model = WhisperModel(
        str(model_dir.resolve()),
        device="cpu",
        compute_type="int8",
        local_files_only=True,
        cpu_threads=4,
    )
    pcm = subprocess.check_output(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            "16000",
            "pipe:1",
        ],
        timeout=1800,
    )
    segments, _ = model.transcribe(
        np.frombuffer(pcm, dtype="<f4").copy(),
        language=language.split("-")[0].lower(),
        temperature=0.0,
        beam_size=4,
        condition_on_previous_text=False,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
    )
    words = [
        {"text": w.word.strip(), "start": w.start, "end": w.end, "confidence": w.probability}
        for s in segments
        for w in s.words
        if w.word.strip()
    ]
    if file_hash(path) != before:
        raise ValueError("Audio changed during transcription")
    return {
        "audio_sha256": before,
        "recogniser": "faster-whisper/" + file_hash(model_dir / "model.bin"),
        "words": words,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--language", default="en-GB")
    args = parser.parse_args()
    print(
        json.dumps(
            transcribe(args.audio, args.model, args.language, os.getenv("FFMPEG", "ffmpeg")),
            allow_nan=False,
        )
    )
