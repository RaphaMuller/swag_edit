"""Deterministic FFmpeg command builder backed by presets, recipes, SFX, music, and overlays."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_PRESETS_PATH = Path("templates/ffmpeg_presets.json")

OVERLAY_POSITIONS: dict[str, tuple[str, str]] = {
    "center": ("(W-w)/2", "(H-h)/2"),
    "top_center": ("(W-w)/2", "120"),
    "bottom_center": ("(W-w)/2", "H-h-220"),
    "top_right": ("W-w-40", "80"),
    "bottom_right": ("W-w-40", "H-h-160"),
}


@dataclass(frozen=True)
class SfxCue:
    """Resolved sound effect cue placed at a relative timestamp inside the clip."""

    path: Path
    at_sec: float
    volume_db: float = -8.0


@dataclass(frozen=True)
class BgMusicTrack:
    """Resolved looping background music track mixed under the voice."""

    path: Path
    volume_db: float = -26.0


@dataclass(frozen=True)
class OverlayCue:
    """Resolved video/image overlay with optional chroma key and display window."""

    path: Path
    at_sec: float = 0.0
    duration_sec: float | None = None
    chroma_key: str | None = None
    position: str = "bottom_center"
    scale_width: int = 480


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
    sfx_cues: list[SfxCue] | None = None,
    bg_music: BgMusicTrack | None = None,
    overlays: list[OverlayCue] | None = None,
    split_broll_path: Path | None = None,
) -> list[str]:
    """Build an FFmpeg CLI argument list supporting presets, .ass subtitles, SFX, music, overlays, and split-screen."""
    duration = round(timestamp_end - timestamp_start, 3)
    if duration <= 0:
        raise ValueError(
            f"Invalid cut interval: start={timestamp_start}, end={timestamp_end}"
        )

    sfx_cues = sfx_cues or []
    overlays = overlays or []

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

    next_input_idx = 1
    broll_idx: int | None = None
    overlay_indices: list[tuple[int, OverlayCue]] = []
    bg_music_idx: int | None = None
    sfx_indices: list[tuple[int, SfxCue]] = []

    if split_broll_path is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(split_broll_path)])
        broll_idx = next_input_idx
        next_input_idx += 1

    for ov in overlays:
        cmd.extend(["-i", str(ov.path)])
        overlay_indices.append((next_input_idx, ov))
        next_input_idx += 1

    if bg_music is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(bg_music.path)])
        bg_music_idx = next_input_idx
        next_input_idx += 1

    for cue in sfx_cues:
        cmd.extend(["-i", str(cue.path)])
        sfx_indices.append((next_input_idx, cue))
        next_input_idx += 1

    filter_complex = preset_cfg.get("filter_complex")
    video_filters = list(preset_cfg.get("video_filters", []))
    audio_filters = list(preset_cfg.get("audio_filters", []))

    if preset_name == "clip_with_fade" and duration > 1.0:
        fade_out_start = round(duration - 0.5, 3)
        video_filters.append(f"fade=t=out:st={fade_out_start}:d=0.5")
        audio_filters.insert(1, f"afade=t=out:st={fade_out_start}:d=0.5")

    needs_complex_graph = bool(
        filter_complex or broll_idx is not None or overlay_indices or bg_music_idx is not None or sfx_indices
    )

    if needs_complex_graph:
        graph_parts: list[str] = []

        # --- Video graph ---
        if broll_idx is not None:
            graph_parts.append(
                "[0:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[vtop]"
            )
            graph_parts.append(
                f"[{broll_idx}:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[vbot]"
            )
            graph_parts.append("[vtop][vbot]vstack=inputs=2[vcurr]")
            video_label = "[vcurr]"
        elif filter_complex:
            graph_parts.append(str(filter_complex))
            video_label = "[vout]"
        elif video_filters:
            graph_parts.append(f"[0:v]{','.join(video_filters)}[vbase]")
            video_label = "[vbase]"
        else:
            video_label = "0:v"

        for ov_num, (inp_idx, ov) in enumerate(overlay_indices):
            ov_chain = [f"scale={ov.scale_width}:-1"]
            if ov.chroma_key:
                ov_chain.append(f"colorkey={ov.chroma_key}:0.25:0.1")
            if ov.at_sec > 0:
                ov_chain.append(f"setpts=PTS+{ov.at_sec:.3f}/TB")
            ov_tag = f"[ov{ov_num}]"
            graph_parts.append(f"[{inp_idx}:v]{','.join(ov_chain)}{ov_tag}")

            pos_x, pos_y = OVERLAY_POSITIONS.get(ov.position, OVERLAY_POSITIONS["bottom_center"])
            end_expr = f"{ov.at_sec + ov.duration_sec:.3f}" if ov.duration_sec else f"{duration:.3f}"
            enable_expr = f"between(t,{ov.at_sec:.3f},{end_expr})"
            next_v = f"[vov{ov_num}]"
            src_v = f"[{video_label}]" if not video_label.startswith("[") else video_label
            graph_parts.append(
                f"{src_v}{ov_tag}overlay=x={pos_x}:y={pos_y}:enable='{enable_expr}':eof_action=pass{next_v}"
            )
            video_label = next_v

        if subtitle_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_path)
            src_v = f"[{video_label}]" if not video_label.startswith("[") else video_label
            graph_parts.append(f"{src_v}ass={escaped_ass}[vsub]")
            video_label = "[vsub]"

        # --- Audio graph ---
        has_extra_audio = bg_music_idx is not None or bool(sfx_indices)
        if has_extra_audio:
            base_af = ",".join(audio_filters) if audio_filters else "anull"
            graph_parts.append(f"[0:a]{base_af}[a0]")
            mix_inputs = ["[a0]"]

            if bg_music_idx is not None and bg_music is not None:
                graph_parts.append(
                    f"[{bg_music_idx}:a]volume={bg_music.volume_db}dB,"
                    f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[abg]"
                )
                mix_inputs.append("[abg]")

            for sfx_num, (inp_idx, cue) in enumerate(sfx_indices):
                delay_ms = max(0, int(round(cue.at_sec * 1000)))
                tag = f"[asfx{sfx_num}]"
                graph_parts.append(
                    f"[{inp_idx}:a]adelay={delay_ms}|{delay_ms},volume={cue.volume_db}dB{tag}"
                )
                mix_inputs.append(tag)

            graph_parts.append(
                f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:normalize=0[aout]"
            )
            audio_map = "[aout]"
        else:
            audio_map = "0:a?"

        cmd.extend(["-filter_complex", ";".join(graph_parts), "-map", video_label, "-map", audio_map])
        if not has_extra_audio and audio_filters:
            cmd.extend(["-af", ",".join(audio_filters)])
    else:
        if subtitle_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_path)
            video_filters.append(f"ass={escaped_ass}")
        if video_filters:
            cmd.extend(["-vf", ",".join(video_filters)])
        if audio_filters:
            cmd.extend(["-af", ",".join(audio_filters)])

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

    cmd.extend(["-c:a", audio_codec])
    audio_bitrate = preset_cfg.get("audio_bitrate")
    if audio_bitrate:
        cmd.extend(["-b:a", str(audio_bitrate)])
    audio_sample_rate = preset_cfg.get("audio_sample_rate")
    if audio_sample_rate:
        cmd.extend(["-ar", str(audio_sample_rate)])

    cmd.extend(["-shortest", "-movflags", "+faststart", str(output_path)])
    return cmd
