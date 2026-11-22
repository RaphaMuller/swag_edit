"""FFmpeg clip renderer with NVENC-to-CPU fallback, .ass subtitles, and post-render validation."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.audio_intel.extractor import resolve_ffmpeg_binary
from src.clip_maker.builder import DEFAULT_PRESETS_PATH, build_ffmpeg_command, load_presets
from src.clip_maker.compiler import compile_clips
from src.clip_maker.subtitles import generate_ass_subtitle

DURATION_REGEX = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
MIN_CLIP_SIZE_BYTES = 100 * 1024


@dataclass(frozen=True)
class RenderReport:
    """Execution and validation result for a single rendered clip."""

    clip_id: str
    output_path: Path
    preset_used: str
    used_cpu_fallback: bool
    size_bytes: int
    expected_duration: float
    actual_duration: float | None
    valid: bool
    error: str = ""


def parse_duration_from_ffmpeg_stderr(stderr_text: str) -> float | None:
    """Extract duration in seconds from FFmpeg stderr output."""
    match = DURATION_REGEX.search(stderr_text)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)


def probe_duration_seconds(ffmpeg_bin: str, media_path: Path) -> float | None:
    """Inspect media duration via `ffmpeg -i` (works without ffprobe)."""
    result = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(media_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return parse_duration_from_ffmpeg_stderr(result.stderr)


def validate_output_clip(
    output_path: Path,
    expected_duration: float,
    ffmpeg_bin: str,
    is_stream_copy: bool = False,
) -> tuple[bool, int, float | None, str]:
    """Validate clip existence, minimum size (>100KB), and duration tolerance."""
    if not output_path.is_file():
        return False, 0, None, f"Output file missing: {output_path}"

    size_bytes = output_path.stat().st_size
    if size_bytes <= MIN_CLIP_SIZE_BYTES:
        return False, size_bytes, None, f"Output file too small ({size_bytes} bytes)"

    actual_duration = probe_duration_seconds(ffmpeg_bin, output_path)
    if actual_duration is None:
        return False, size_bytes, None, "Could not read duration from rendered clip"

    tolerance = 2.5 if is_stream_copy else 0.5
    if abs(actual_duration - expected_duration) > tolerance:
        return (
            False,
            size_bytes,
            actual_duration,
            f"Duration mismatch: expected {expected_duration:.2f}s, got {actual_duration:.2f}s (tol +/-{tolerance}s)",
        )

    return True, size_bytes, actual_duration, ""


def render_manifest(
    manifest_path: Path,
    presets_path: Path = DEFAULT_PRESETS_PATH,
    output_dir: Path = Path("data/output"),
    cache_dir: Path = Path("data/cache"),
    preset_override: str | None = None,
    dry_run: bool = False,
    compile_output: bool = False,
) -> tuple[list[RenderReport], Path | None]:
    """Render all cuts defined in a validated cut_manifest.json.

    Returns (reports, compiled_video_path_or_none).
    """
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    source_video = Path(manifest["source_video_path"])
    if not source_video.is_file():
        raise FileNotFoundError(f"Source video not found: {source_video}")

    presets = load_presets(presets_path)
    preset_name = preset_override or manifest.get("preset_selected", "youtube_highlight_16_9")
    if preset_name not in presets:
        available = ", ".join(sorted(presets.keys()))
        raise ValueError(f"Unknown preset '{preset_name}'. Available: {available}")

    preset_cfg = presets[preset_name]
    is_stream_copy = preset_cfg.get("video_codec") == "copy"
    orientation = str(preset_cfg.get("orientation", "horizontal"))
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(cache_dir)

    reports: list[RenderReport] = []
    valid_clip_paths: list[Path] = []

    for cut in manifest.get("cuts", []):
        clip_id = str(cut["clip_id"])
        ts_start = float(cut["timestamp_start"])
        ts_end = float(cut["timestamp_end"])
        expected_duration = round(ts_end - ts_start, 3)
        target_filename = str(cut["target_filename"])
        output_path = output_dir / target_filename

        subtitle_path: Path | None = None
        if (
            not is_stream_copy
            and cut.get("burn_subtitles")
            and str(cut.get("dialogue_highlight", "")).strip()
        ):
            subtitle_path = generate_ass_subtitle(
                text=str(cut["dialogue_highlight"]),
                clip_duration=expected_duration,
                output_ass_path=cache_dir / f"{clip_id}.ass",
                orientation=orientation,
            )

        try:
            cmd = build_ffmpeg_command(
                ffmpeg_bin=ffmpeg_bin,
                source_video=source_video,
                output_path=output_path,
                timestamp_start=ts_start,
                timestamp_end=ts_end,
                preset_name=preset_name,
                preset_cfg=preset_cfg,
                use_cpu_fallback=False,
                subtitle_path=subtitle_path,
            )

            if dry_run:
                reports.append(
                    RenderReport(
                        clip_id=clip_id,
                        output_path=output_path,
                        preset_used=preset_name,
                        used_cpu_fallback=False,
                        size_bytes=0,
                        expected_duration=expected_duration,
                        actual_duration=None,
                        valid=True,
                        error=" ".join(cmd),
                    )
                )
                continue

            used_fallback = False
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)

            if result.returncode != 0 and str(preset_cfg.get("video_codec", "")).endswith("_nvenc"):
                used_fallback = True
                fallback_cmd = build_ffmpeg_command(
                    ffmpeg_bin=ffmpeg_bin,
                    source_video=source_video,
                    output_path=output_path,
                    timestamp_start=ts_start,
                    timestamp_end=ts_end,
                    preset_name=preset_name,
                    preset_cfg=preset_cfg,
                    use_cpu_fallback=True,
                    subtitle_path=subtitle_path,
                )
                result = subprocess.run(fallback_cmd, capture_output=True, text=True, check=False)

            if result.returncode != 0:
                reports.append(
                    RenderReport(
                        clip_id=clip_id,
                        output_path=output_path,
                        preset_used=preset_name,
                        used_cpu_fallback=used_fallback,
                        size_bytes=0,
                        expected_duration=expected_duration,
                        actual_duration=None,
                        valid=False,
                        error=result.stderr.strip()[-500:],
                    )
                )
                continue

            valid, size_bytes, actual_duration, val_error = validate_output_clip(
                output_path=output_path,
                expected_duration=expected_duration,
                ffmpeg_bin=ffmpeg_bin,
                is_stream_copy=is_stream_copy,
            )
            if valid:
                valid_clip_paths.append(output_path)

            reports.append(
                RenderReport(
                    clip_id=clip_id,
                    output_path=output_path,
                    preset_used=preset_name,
                    used_cpu_fallback=used_fallback,
                    size_bytes=size_bytes,
                    expected_duration=expected_duration,
                    actual_duration=actual_duration,
                    valid=valid,
                    error=val_error,
                )
            )
        finally:
            if not dry_run and subtitle_path is not None and subtitle_path.exists():
                subtitle_path.unlink()

    compiled_path: Path | None = None
    if compile_output and not dry_run and len(valid_clip_paths) >= 2:
        match_id = str(manifest.get("match_id", Path(manifest_path).stem))
        compiled_target = output_dir / f"{match_id}_{preset_name}_compiled.mp4"
        compiled_path = compile_clips(
            clip_paths=valid_clip_paths,
            output_path=compiled_target,
            ffmpeg_bin=ffmpeg_bin,
        )

    return reports, compiled_path
