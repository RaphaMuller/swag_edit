"""CLI entry point for the swag-audio-intel telemetry pipeline."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from src.audio_intel.analyzer import AnalysisConfig, analyze_audio
from src.audio_intel.diarizer import diarize_segments
from src.audio_intel.extractor import extract_audio
from src.audio_intel.transcriber import (
    DialogueBlock,
    align_transcriptions,
    build_dialogue_blocks,
    transcribe_audio,
)
from src.audio_intel.voiceprint import enroll_voice_from_video


def _sanitize_match_id(raw_name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_name.strip()).strip("_")
    return cleaned or "match"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swag-audio-intel",
        description="Extract audio telemetry (RMS peaks, vocal dynamics, Whisper transcript) from gameplay recordings.",
    )
    parser.add_argument(
        "video_path",
        type=Path,
        help="Path to the source gameplay video (read-only).",
    )
    parser.add_argument(
        "--match-id",
        type=str,
        default=None,
        help="Identifier for output files (defaults to sanitized video filename).",
    )
    parser.add_argument(
        "--audio-track",
        type=int,
        default=None,
        help="Explicit FFmpeg audio stream index (0=desktop, 1=mic). Default: auto (tries 1, falls back to 0).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="faster-whisper model size (e.g. tiny, base, small, medium, large-v3-turbo).",
    )
    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "cpu"],
        default="auto",
        help="Inference device for faster-whisper (default: auto).",
    )
    parser.add_argument(
        "--language",
        type=str,
        default="pt",
        help="Spoken language code for transcription (default: pt).",
    )
    parser.add_argument(
        "--speakers",
        type=int,
        default=None,
        help="Expected number of distinct speakers in the call (e.g. 3). Default: auto-detect up to 4.",
    )
    parser.add_argument(
        "--enroll-voice",
        type=str,
        default=None,
        help="Enroll a clean voice sample for this friend name (e.g. patryck) using --start and --end.",
    )
    parser.add_argument(
        "--start",
        type=float,
        default=None,
        help="Start timestamp in seconds for --enroll-voice.",
    )
    parser.add_argument(
        "--end",
        type=float,
        default=None,
        help="End timestamp in seconds for --enroll-voice.",
    )
    parser.add_argument(
        "--skip-transcription",
        action="store_true",
        help="Skip Whisper transcription and run audio energy/dynamics analysis only.",
    )
    parser.add_argument(
        "--keep-cache",
        action="store_true",
        help="Keep the extracted temporary WAV file in data/cache/.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data/cache"),
        help="Directory for temporary extracted WAV files (default: data/cache).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/telemetry"),
        help="Directory for telemetry JSON output (default: data/telemetry).",
    )
    return parser


def run_pipeline(args: argparse.Namespace) -> Path:
    source_video = args.video_path.resolve()
    match_id = _sanitize_match_id(args.match_id or source_video.stem)
    cache_wav = args.cache_dir / f"{match_id}_mic.wav"
    output_json = args.output_dir / f"{match_id}_telemetry.json"

    wav_path, used_track = extract_audio(
        source_video=source_video,
        output_wav=cache_wav,
        audio_track=args.audio_track,
    )

    dialogue_blocks: list[DialogueBlock] = []
    try:
        duration_seconds, events = analyze_audio(wav_path, config=AnalysisConfig())

        if not args.skip_transcription:
            segments = transcribe_audio(
                wav_path=wav_path,
                model_size=args.model,
                device=args.device,
                language=args.language,
            )
            segments = diarize_segments(
                wav_path=wav_path,
                segments=segments,
                num_speakers=args.speakers,
            )
            align_transcriptions(events, segments)
            dialogue_blocks = build_dialogue_blocks(segments, events=events)
    finally:
        if not args.keep_cache and wav_path.exists():
            wav_path.unlink()

    payload = {
        "source_video_path": source_video.as_posix(),
        "match_id": match_id,
        "duration_seconds": duration_seconds,
        "audio_track_used": used_track,
        "events": [event.to_dict() for event in events],
        "dialogue_blocks": [block.to_dict() for block in dialogue_blocks],
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_json


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.enroll_voice:
        if args.start is None or args.end is None:
            parser.error("--enroll-voice requires both --start and --end timestamps.")
        sample_path = enroll_voice_from_video(
            source_video=args.video_path,
            speaker_name=args.enroll_voice,
            start_sec=args.start,
            end_sec=args.end,
        )
        print(f"Enrolled voice sample for '{args.enroll_voice}': {sample_path}")
        return 0

    output_path = run_pipeline(args)
    print(f"Telemetry written to: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
