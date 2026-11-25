from __future__ import annotations

import gc
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .sync import extract_audio_track_mono


@dataclass(frozen=True)
class WordTimestamp:
    word: str
    start_ms: int
    end_ms: int
    probability: float


@dataclass(frozen=True)
class TranscriptLine:
    speaker: str
    user_id: str
    start_ms: int
    end_ms: int
    text: str
    words: list[WordTimestamp]


@dataclass(frozen=True)
class MatchTranscript:
    session_id: str
    marker_name: str
    video_offset_ms: float
    lines: list[TranscriptLine]


def _register_cuda_dlls() -> None:
    """Register bundled NVIDIA cuBLAS/cuDNN DLL folders from the active venv on Windows."""
    if os.name != "nt":
        return
    nvidia_root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if not nvidia_root.is_dir():
        return
    for bin_dir in nvidia_root.glob("*/bin"):
        if bin_dir.is_dir():
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = f"{bin_dir};{os.environ.get('PATH', '')}"


def _load_whisper_model(
    model_size: str = "large-v3-turbo",
    device: str = "cuda",
    compute_type: str = "float16",
) -> Any:
    if device == "cuda":
        _register_cuda_dlls()
    from faster_whisper import WhisperModel

    return WhisperModel(model_size, device=device, compute_type=compute_type)


def _shift_ms(seconds: float, offset_ms: float) -> int:
    return max(0, int(round(seconds * 1000.0 + offset_ms)))


def transcribe_track(
    wav_path: str | Path,
    speaker: str,
    user_id: str,
    offset_ms: float = 0.0,
    language: str = "pt",
    model_size: str = "large-v3-turbo",
    device: str = "cuda",
    compute_type: str = "float16",
    model: Any | None = None,
    decode_with_ffmpeg: bool = True,
    skip_pre_video: bool = True,
) -> list[TranscriptLine]:
    """Transcribe a single speaker WAV and align timestamps to the OBS video timeline."""
    path = Path(wav_path)
    if not path.is_file():
        raise FileNotFoundError(f"WAV file not found: {path}")

    owns_model = model is None
    active_model = model if model is not None else _load_whisper_model(model_size, device, compute_type)

    try:
        audio_input: Any = (
            extract_audio_track_mono(path, audio_stream_index=0, sample_rate=16000, max_duration_sec=None).astype(
                np.float32
            )
            if decode_with_ffmpeg
            else str(path)
        )
        segments, _ = active_model.transcribe(
            audio_input,
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )

        lines: list[TranscriptLine] = []
        for seg in segments:
            text = (getattr(seg, "text", "") or "").strip()
            if not text:
                continue

            raw_end_ms = int(round(float(seg.end) * 1000.0 + offset_ms))
            if skip_pre_video and raw_end_ms <= 0:
                continue

            start_ms = _shift_ms(float(seg.start), offset_ms)
            end_ms = max(start_ms, raw_end_ms)

            raw_words = getattr(seg, "words", None) or []
            words: list[WordTimestamp] = []
            for w in raw_words:
                w_text = (getattr(w, "word", "") or "").strip()
                if not w_text:
                    continue
                w_raw_end = int(round(float(w.end) * 1000.0 + offset_ms))
                if skip_pre_video and w_raw_end <= 0:
                    continue
                w_start = _shift_ms(float(w.start), offset_ms)
                w_end = max(w_start, w_raw_end)
                prob = round(float(getattr(w, "probability", 1.0)), 4)
                words.append(
                    WordTimestamp(
                        word=w_text,
                        start_ms=w_start,
                        end_ms=w_end,
                        probability=prob,
                    )
                )

            lines.append(
                TranscriptLine(
                    speaker=speaker,
                    user_id=user_id,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    text=text,
                    words=words,
                )
            )
        return lines
    finally:
        if owns_model:
            del active_model
            gc.collect()


def merge_speaker_lines(lines: Iterable[TranscriptLine]) -> list[TranscriptLine]:
    """Sort multi-speaker lines chronologically by video timestamp."""
    return sorted(lines, key=lambda item: (item.start_ms, item.end_ms, item.speaker))


def transcribe_match(
    tracks: Iterable[dict[str, str]],
    session_id: str,
    marker_name: str,
    video_offset_ms: float = 0.0,
    language: str = "pt",
    model_size: str = "large-v3-turbo",
    device: str = "cuda",
    compute_type: str = "float16",
    output_json: str | Path | None = None,
    model: Any | None = None,
    decode_with_ffmpeg: bool = True,
) -> MatchTranscript:
    """Transcribe all speaker tracks of a match on-demand and merge into one script.

    Each item in `tracks` must contain: `wav_path`, `speaker`, `user_id`.
    """
    owns_model = model is None
    active_model = model if model is not None else _load_whisper_model(model_size, device, compute_type)

    try:
        all_lines: list[TranscriptLine] = []
        for track in tracks:
            track_lines = transcribe_track(
                wav_path=track["wav_path"],
                speaker=track["speaker"],
                user_id=track["user_id"],
                offset_ms=video_offset_ms,
                language=language,
                model=active_model,
                decode_with_ffmpeg=decode_with_ffmpeg,
            )
            all_lines.extend(track_lines)
    finally:
        if owns_model:
            del active_model
            gc.collect()

    merged = merge_speaker_lines(all_lines)
    transcript = MatchTranscript(
        session_id=session_id,
        marker_name=marker_name,
        video_offset_ms=video_offset_ms,
        lines=merged,
    )

    if output_json is not None:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(asdict(transcript), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    return transcript
