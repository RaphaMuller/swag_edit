"""Deterministic FFmpeg command builder backed by presets, recipes, SFX, music, and overlays."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.clip_maker.camera import (
    CameraKeyframe,
    FxCue,
    build_camera_filter_chain,
    build_wide_dynamic_zoom_chain,
)

DEFAULT_PRESETS_PATH = Path("templates/ffmpeg_presets.json")

OVERLAY_POSITIONS: dict[str, tuple[str, str]] = {
    "center": ("(W-w)/2", "(H-h)/2"),
    "top_center": ("(W-w)/2", "120"),
    "bottom_center": ("(W-w)/2", "H-h-220"),
    "above_subtitle": ("(W-w)/2", "H-h-560"),
    "top_right": ("W-w-40", "80"),
    "bottom_right": ("W-w-40", "H-h-160"),
}


@dataclass(frozen=True)
class SfxCue:
    """Resolved sound effect cue placed at a relative timestamp inside the clip."""

    path: Path
    at_sec: float
    volume_db: float = -8.0


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


@dataclass(frozen=True)
class BgMusicTrack:
    """Resolved looping background music track with optional 3-act fade-in, climax cut, and voice ducking."""

    path: Path
    volume_db: float = -26.0
    fade_in_sec: float = 0.0
    cut_at_sec: float | None = None
    ducking: bool = False


def escape_drawtext(text: str) -> str:
    """Escape text for FFmpeg drawtext filter."""
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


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
    top_splash_path: Path | None = None,
    seam_title: str | None = None,
    title_duration_sec: float | None = None,
    crop_x_anchor: str | None = None,
    camera_keyframes: list[CameraKeyframe] | None = None,
    fx_cues: list[FxCue] | None = None,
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
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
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
    splash_idx: int | None = None
    broll_idx: int | None = None
    overlay_indices: list[tuple[int, OverlayCue]] = []
    bg_music_idx: int | None = None
    sfx_indices: list[tuple[int, SfxCue]] = []

    layout = preset_cfg.get("layout")
    if layout == "splash_35_65" and top_splash_path is not None:
        if top_splash_path.suffix.lower() in IMAGE_EXTENSIONS:
            cmd.extend(["-loop", "1", "-i", str(top_splash_path)])
        else:
            cmd.extend(["-stream_loop", "-1", "-i", str(top_splash_path)])
        splash_idx = next_input_idx
        next_input_idx += 1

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
        layout in {"splash_35_65", "wide_focus_9_16"}
        or filter_complex
        or broll_idx is not None
        or overlay_indices
        or bg_music_idx is not None
        or sfx_indices
        or seam_title
        or crop_x_anchor
        or camera_keyframes
        or fx_cues
    )

    if needs_complex_graph:
        graph_parts: list[str] = []

        # --- Video graph ---
        if layout == "wide_focus_9_16":
            fg_chain = build_wide_dynamic_zoom_chain(
                target_w=1080,
                target_h=1080,
                fps=60,
                camera_keyframes=camera_keyframes,
                fx_cues=fx_cues,
            )
            graph_parts.append("[0:v]split=2[vbg_src][vfg_src]")
            graph_parts.append(
                "[vbg_src]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,boxblur=24:6,eq=brightness=-0.30[vbg]"
            )
            graph_parts.append(f"[vfg_src]{fg_chain}[vfg]")
            graph_parts.append("[vbg][vfg]overlay=(W-w)/2:(H-h)/2[vcurr]")
            video_label = "[vcurr]"
        elif layout == "splash_35_65":
            bot_chain = build_camera_filter_chain(
                target_w=1080,
                target_h=1248,
                crop_hud_ratio=0.86,
                crop_x_anchor=crop_x_anchor,
                camera_keyframes=camera_keyframes,
                fx_cues=fx_cues,
            )
            if splash_idx is not None:
                graph_parts.append(
                    f"[{splash_idx}:v]scale=1080:672:force_original_aspect_ratio=increase:flags=lanczos,"
                    "crop=1080:672,eq=brightness=-0.12:contrast=1.08,vignette=PI/4[vtop]"
                )
                graph_parts.append(f"[0:v]{bot_chain}[vbot]")
            else:
                graph_parts.append("[0:v]split=2[vsrc_top][vsrc_bot]")
                graph_parts.append(
                    "[vsrc_top]scale=1080:672:force_original_aspect_ratio=increase,"
                    "crop=1080:672,boxblur=18:4,eq=brightness=-0.22[vtop]"
                )
                graph_parts.append(f"[vsrc_bot]{bot_chain}[vbot]")
            graph_parts.append("[vtop][vbot]vstack=inputs=2[vcurr]")
            video_label = "[vcurr]"
        elif broll_idx is not None:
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
        elif (crop_x_anchor or camera_keyframes or fx_cues) and preset_cfg.get("orientation") == "vertical":
            cam_chain = build_camera_filter_chain(
                target_w=1080,
                target_h=1920,
                crop_hud_ratio=0.86,
                crop_x_anchor=crop_x_anchor,
                camera_keyframes=camera_keyframes,
                fx_cues=fx_cues,
            )
            graph_parts.append(f"[0:v]{cam_chain}[vbase]")
            video_label = "[vbase]"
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

        if seam_title and seam_title.strip():
            escaped_title = escape_drawtext(seam_title.strip())
            y_pos = "672-text_h/2" if layout == "splash_35_65" else "80"
            draw_opts = (
                f"drawtext=font=Arial:text='{escaped_title}':fontsize=52:fontcolor=white:"
                f"borderw=4:bordercolor=black:shadowx=2:shadowy=2:x=(w-text_w)/2:y={y_pos}"
            )
            if title_duration_sec is not None and title_duration_sec > 0:
                draw_opts += f":enable='between(t,0,{title_duration_sec:.2f})'"
            src_v = f"[{video_label}]" if not video_label.startswith("[") else video_label
            graph_parts.append(f"{src_v}{draw_opts}[vtitle]")
            video_label = "[vtitle]"

        if subtitle_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_path)
            src_v = f"[{video_label}]" if not video_label.startswith("[") else video_label
            graph_parts.append(f"{src_v}ass={escaped_ass}[vsub]")
            video_label = "[vsub]"

        # --- Audio graph ---
        has_extra_audio = bg_music_idx is not None or bool(sfx_indices)
        if has_extra_audio:
            base_af = ",".join(audio_filters) if audio_filters else "anull"
            use_ducking = bg_music_idx is not None and bg_music is not None and bg_music.ducking

            if use_ducking:
                graph_parts.append(f"[0:a]{base_af},asplit=2[a0_main][a0_sc]")
                mix_inputs = ["[a0_main]"]
            else:
                graph_parts.append(f"[0:a]{base_af}[a0]")
                mix_inputs = ["[a0]"]

            if bg_music_idx is not None and bg_music is not None:
                bg_chain = [
                    f"volume={bg_music.volume_db}dB",
                    f"atrim=0:{duration:.3f}",
                    "asetpts=PTS-STARTPTS",
                ]
                if bg_music.fade_in_sec > 0:
                    bg_chain.append(f"afade=t=in:st=0:d={bg_music.fade_in_sec:.3f}")
                if bg_music.cut_at_sec is not None and 0 < bg_music.cut_at_sec < duration:
                    bg_chain.append(f"volume=0:enable='gt(t,{bg_music.cut_at_sec:.3f})'")
                if use_ducking:
                    graph_parts.append(f"[{bg_music_idx}:a]{','.join(bg_chain)}[abg_raw]")
                    graph_parts.append(
                        "[abg_raw][a0_sc]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350[abg]"
                    )
                else:
                    graph_parts.append(f"[{bg_music_idx}:a]{','.join(bg_chain)}[abg]")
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

    cmd.extend(["-t", f"{duration:.3f}", "-movflags", "+faststart", str(output_path)])
    return cmd
