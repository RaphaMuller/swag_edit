"""Deterministic FFmpeg clip rendering, creative recipes, SFX/overlays, .ass subtitles, and compilation."""

from src.clip_maker.assets import (
    generate_starter_sfx,
    load_catalog,
    load_recipes,
    resolve_asset_path,
    scan_assets_into_catalog,
)
from src.clip_maker.builder import (
    BgMusicTrack,
    OverlayCue,
    SfxCue,
    build_ffmpeg_command,
    load_presets,
)
from src.clip_maker.camera import CameraKeyframe, FxCue, build_camera_filter_chain
from src.clip_maker.compiler import compile_clips
from src.clip_maker.renderer import RenderReport, render_manifest, validate_output_clip
from src.clip_maker.subtitles import generate_ass_subtitle

__all__ = [
    "BgMusicTrack",
    "OverlayCue",
    "RenderReport",
    "SfxCue",
    "build_ffmpeg_command",
    "compile_clips",
    "generate_ass_subtitle",
    "generate_starter_sfx",
    "load_catalog",
    "load_presets",
    "load_recipes",
    "render_manifest",
    "resolve_asset_path",
    "scan_assets_into_catalog",
    "validate_output_clip",
]
