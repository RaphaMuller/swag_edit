"""Deterministic FFmpeg command builder backed by templates/ffmpeg_presets.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_PRESETS_PATH = Path("templates/ffmpeg_presets.json")


def load_presets(presets_path: Path = DEFAULT_PRESETS_PATH) -> dict[str, dict[str, Any]]:
    """Load render presets dictionary from JSON."""
    data = json.loads(Path(presets_path).read_text(encoding="utf-8"))
    presets = data.get("presets")
    if not isinstance(presets, dict) or not presets:
        raise ValueError(f"Invalid or empty presets file: {presets_path}")
    return presets


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Return an FFmpeg-safe filter path, preferring CWD-relative paths to avoid drive colons and apostrophes."""
    try:
        raw = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        raw = path.resolve().as_posix()
    return raw.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def build_ffmpeg_command(
    ffmpeg_bin: str,
    source_video: Path,
    output_path: Path,
    timestamp_start: float,
    timestamp_end: float,
    preset_name: str,
    preset_cfg: dict[str, Any],
    use_cpu_fallback: bool = False,
    subtitle_path: Path | None = None,
) -> list[str]:
    """Build an FFmpeg CLI argument list for a single cut.

    Places -ss before -i for fast keyframe seeking and uses -t <duration> after -i
    for accurate cut length. Supports linear -vf, -filter_complex, NVENC/CPU fallback,
    and optional .ass subtitle burn-in.
    """
    duration = round(timestamp_end - timestamp_start, 3)
    if duration <= 0:
        raise ValueError(
            f"Invalid cut interval: start={timestamp_start}, end={timestamp_end}"
        )

    cmd: list[str] = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{timestamp_start:.3f}",
        "-i",
        str(source_video),
        "-t",
        f"{duration:.3f}",
    ]

    video_codec = str(preset_cfg.get("video_codec", "copy"))
    audio_codec = str(preset_cfg.get("audio_codec", "copy"))

    if video_codec == "copy" and audio_codec == "copy":
        cmd.extend(["-c", "copy"])
        extra_flags = preset_cfg.get("extra_flags", [])
        cmd.extend(str(flag) for flag in extra_flags)
        cmd.append(str(output_path))
        return cmd

    filter_complex = preset_cfg.get("filter_complex")
    video_filters = list(preset_cfg.get("video_filters", []))
    audio_filters = list(preset_cfg.get("audio_filters", []))

    if preset_name == "clip_with_fade" and duration > 1.0:
        fade_out_start = round(duration - 0.5, 3)
        video_filters.append(f"fade=t=out:st={fade_out_start}:d=0.5")
        audio_filters.insert(1, f"afade=t=out:st={fade_out_start}:d=0.5")

    if filter_complex:
        graph = str(filter_complex)
        video_map = "[vout]"
        if subtitle_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_path)
            graph = f"{graph};[vout]ass={escaped_ass}[vsub]"
            video_map = "[vsub]"
        cmd.extend(["-filter_complex", graph, "-map", video_map, "-map", "0:a?"])
    else:
        if subtitle_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_path)
            video_filters.append(f"ass={escaped_ass}")
        if video_filters:
            cmd.extend(["-vf", ",".join(video_filters)])

    if use_cpu_fallback and video_codec.endswith("_nvenc"):
        cq_value = preset_cfg.get("cq", 16)
        cmd.extend(["-c:v", "libx264", "-preset", "slow", "-crf", str(cq_value)])
    else:
        cmd.extend(["-c:v", video_codec])
        preset_speed = preset_cfg.get("preset_speed")
        if preset_speed:
            cmd.extend(["-preset", str(preset_speed)])
        tune = preset_cfg.get("tune")
        if tune:
            cmd.extend(["-tune", str(tune)])
        rate_control = preset_cfg.get("rate_control")
        if rate_control:
            cmd.extend(["-rc", str(rate_control)])
        cq_value = preset_cfg.get("cq")
        video_bitrate = preset_cfg.get("video_bitrate")
        if cq_value is not None:
            cmd.extend(["-cq", str(cq_value), "-b:v", "0"])
        elif video_bitrate:
            cmd.extend(["-b:v", str(video_bitrate)])
        maxrate = preset_cfg.get("maxrate")
        if maxrate:
            cmd.extend(["-maxrate", str(maxrate)])
        bufsize = preset_cfg.get("bufsize")
        if bufsize:
            cmd.extend(["-bufsize", str(bufsize)])
        multipass = preset_cfg.get("multipass")
        if multipass:
            cmd.extend(["-multipass", str(multipass)])
        if preset_cfg.get("spatial_aq"):
            cmd.extend(["-spatial-aq", "1"])
        if preset_cfg.get("temporal_aq"):
            cmd.extend(["-temporal-aq", "1"])

    pixel_format = preset_cfg.get("pixel_format")
    if pixel_format:
        cmd.extend(["-pix_fmt", str(pixel_format)])

    if audio_filters:
        cmd.extend(["-af", ",".join(audio_filters)])

    cmd.extend(["-c:a", audio_codec])
    audio_bitrate = preset_cfg.get("audio_bitrate")
    if audio_bitrate:
        cmd.extend(["-b:a", str(audio_bitrate)])
    audio_sample_rate = preset_cfg.get("audio_sample_rate")
    if audio_sample_rate:
        cmd.extend(["-ar", str(audio_sample_rate)])

    cmd.extend(["-movflags", "+faststart", str(output_path)])
    return cmd
