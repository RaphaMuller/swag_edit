"""Local audio telemetry extraction and vocal dynamics analysis for swag_edit."""

from src.audio_intel.analyzer import AnalysisConfig, AudioEvent, analyze_audio
from src.audio_intel.extractor import extract_audio, resolve_ffmpeg_binary
from src.audio_intel.transcriber import (
    DialogueBlock,
    TranscriptSegment,
    align_transcriptions,
    build_dialogue_blocks,
    transcribe_audio,
)

__all__ = [
    "AnalysisConfig",
    "AudioEvent",
    "DialogueBlock",
    "TranscriptSegment",
    "align_transcriptions",
    "analyze_audio",
    "build_dialogue_blocks",
    "extract_audio",
    "resolve_ffmpeg_binary",
    "transcribe_audio",
]
