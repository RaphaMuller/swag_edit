"""Local speech-to-text transcription using faster-whisper and event alignment."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from src.audio_intel.analyzer import AudioEvent, load_wav_mono

LAUGHTER_PATTERN = re.compile(r"\b(k{3,}|h[ae]h[ae]+|ah[ae]+|rs{2,})\b", re.IGNORECASE)


def _register_nvidia_dll_dirs() -> None:
    """Register pip-installed NVIDIA CUDA/cuDNN bin folders on Windows."""
    if sys.platform != "win32":
        return

    site_packages = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if not site_packages.is_dir():
        return

    current_path = os.environ.get("PATH", "")
    added: list[str] = []
    for bin_dir in site_packages.glob("*/bin"):
        if bin_dir.is_dir():
            bin_str = str(bin_dir)
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(bin_str)
            if bin_str not in current_path:
                added.append(bin_str)

    if added:
        os.environ["PATH"] = os.pathsep.join(added) + os.pathsep + current_path


@dataclass(frozen=True)
class WordTiming:
    """Single word timestamp returned by faster-whisper with optional speaker label."""

    start: float
    end: float
    word: str
    speaker: str = "SPEAKER_00"


@dataclass(frozen=True)
class TranscriptSegment:
    """Single timestamped transcription segment with optional word timings and speaker label."""

    start: float
    end: float
    text: str
    words: tuple[WordTiming, ...] = ()
    speaker: str = "SPEAKER_00"


@dataclass
class DialogueBlock:
    """Continuous conversation block grouped by natural pauses, capturing banter even at normal volume."""

    id: str
    timestamp_start: float
    timestamp_end: float
    text: str
    has_peak_event: bool = False
    words: tuple[WordTiming, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "timestamp_start": round(self.timestamp_start, 2),
            "timestamp_end": round(self.timestamp_end, 2),
            "duration": round(self.timestamp_end - self.timestamp_start, 2),
            "has_peak_event": self.has_peak_event,
            "text": self.text,
            "words": [
                {
                    "start": round(w.start, 3),
                    "end": round(w.end, 3),
                    "word": w.word,
                    "speaker": w.speaker,
                }
                for w in self.words
            ],
        }


def resolve_whisper_runtime(
    device: str = "auto",
    model_size: str | None = None,
) -> tuple[str, str, str]:
    """Select (model_size, device, compute_type) prioritizing CUDA float16 when available."""
    resolved_device = device
    if resolved_device == "auto":
        try:
            import ctranslate2

            resolved_device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            resolved_device = "cpu"

    if resolved_device == "cuda":
        return model_size or "large-v3-turbo", "cuda", "float16"
    return model_size or "base", "cpu", "int8"


def transcribe_audio(
    wav_path: Path,
    model_size: str | None = None,
    device: str = "auto",
    language: str | None = "pt",
    min_word_probability: float = 0.55,
) -> list[TranscriptSegment]:
    """Transcribe a WAV file locally using faster-whisper with anti-hallucination filters."""
    _register_nvidia_dll_dirs()
    from faster_whisper import WhisperModel

    selected_model, selected_device, compute_type = resolve_whisper_runtime(
        device=device,
        model_size=model_size,
    )

    model = WhisperModel(
        selected_model,
        device=selected_device,
        compute_type=compute_type,
    )

    _sample_rate, samples = load_wav_mono(Path(wav_path))

    segments_iter, _info = model.transcribe(
        samples,
        language=language,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False,
        no_speech_threshold=0.6,
        log_prob_threshold=-0.8,
    )

    results: list[TranscriptSegment] = []
    for seg in segments_iter:
        raw_words = getattr(seg, "words", None) or []
        filtered_words = tuple(
            WordTiming(
                start=float(w.start),
                end=float(w.end),
                word=w.word.strip(),
            )
            for w in raw_words
            if getattr(w, "word", "").strip()
            and float(getattr(w, "probability", 1.0)) >= min_word_probability
        )
        text = " ".join(w.word for w in filtered_words).strip() if raw_words else seg.text.strip()
        if text:
            results.append(
                TranscriptSegment(
                    start=float(seg.start),
                    end=float(seg.end),
                    text=text,
                    words=filtered_words,
                )
            )
    return results


def align_transcriptions(
    events: list[AudioEvent],
    segments: list[TranscriptSegment],
    padding_sec: float = 1.5,
) -> list[AudioEvent]:
    """Attach overlapping transcript text to each detected AudioEvent."""
    for event in events:
        win_start = event.timestamp_start - padding_sec
        win_end = event.timestamp_end + padding_sec

        matched_texts = [
            seg.text
            for seg in segments
            if seg.end >= win_start and seg.start <= win_end
        ]
        event.transcription = " ".join(matched_texts).strip()

        if event.classification == "animated_speech" and LAUGHTER_PATTERN.search(event.transcription):
            event.classification = "laughter"

    return events


def build_dialogue_blocks(
    segments: list[TranscriptSegment],
    events: list[AudioEvent] | None = None,
    pause_gap_sec: float = 3.0,
    max_block_sec: float = 45.0,
) -> list[DialogueBlock]:
    """Group full transcript segments into conversational blocks separated by pauses > pause_gap_sec.

    Flags blocks that overlap detected peak AudioEvents so pure group banter (has_peak_event=False)
    is clearly separated from loud gameplay action.
    """
    if not segments:
        return []

    events = events or []
    blocks: list[DialogueBlock] = []

    curr_start = segments[0].start
    curr_end = segments[0].end
    curr_texts = [segments[0].text]
    curr_words: list[WordTiming] = list(segments[0].words)

    def _flush() -> None:
        has_peak = any(
            evt.timestamp_end >= curr_start and evt.timestamp_start <= curr_end
            for evt in events
        )
        blocks.append(
            DialogueBlock(
                id=f"dlg_{len(blocks) + 1:03d}",
                timestamp_start=curr_start,
                timestamp_end=curr_end,
                text=" ".join(curr_texts).strip(),
                has_peak_event=has_peak,
                words=tuple(curr_words),
            )
        )

    for seg in segments[1:]:
        gap = seg.start - curr_end
        projected_duration = seg.end - curr_start
        if gap <= pause_gap_sec and projected_duration <= max_block_sec:
            curr_end = max(curr_end, seg.end)
            curr_texts.append(seg.text)
            curr_words.extend(seg.words)
        else:
            _flush()
            curr_start = seg.start
            curr_end = seg.end
            curr_texts = [seg.text]
            curr_words = list(seg.words)

    _flush()
    return blocks
