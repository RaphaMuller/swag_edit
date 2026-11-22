"""Local audio telemetry extraction and vocal dynamics analysis for swag_edit."""

from src.audio_intel.analyzer import AnalysisConfig, AudioEvent, analyze_audio
from src.audio_intel.extractor import extract_audio, resolve_ffmpeg_binary
from src.audio_intel.transcriber import (
    TranscriptSegment,
    align_transcriptions,
    transcribe_audio,
)

__all__ = [
    "AnalysisConfig",
    "AudioEvent",
    "TranscriptSegment",
    "align_transcriptions",
    "analyze_audio",
    "extract_audio",
    "resolve_ffmpeg_binary",
    "transcribe_audio",
]
