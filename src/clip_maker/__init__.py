"""Deterministic FFmpeg clip rendering, .ass subtitles, and lossless compilation for swag_edit."""

from src.clip_maker.builder import build_ffmpeg_command, load_presets
from src.clip_maker.compiler import compile_clips
from src.clip_maker.renderer import RenderReport, render_manifest, validate_output_clip
from src.clip_maker.subtitles import generate_ass_subtitle

__all__ = [
    "RenderReport",
    "build_ffmpeg_command",
    "compile_clips",
    "generate_ass_subtitle",
    "load_presets",
    "render_manifest",
    "validate_output_clip",
]
