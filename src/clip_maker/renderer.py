"""FFmpeg clip renderer with NVENC fallback, recipes, SFX/music/overlays, .ass subtitles, and validation."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.audio_intel.extractor import resolve_ffmpeg_binary
from src.clip_maker.assets import (
    DEFAULT_CATALOG_PATH,
    DEFAULT_RECIPES_PATH,
    find_sticker_for_emotion,
    load_catalog,
    load_recipes,
    resolve_asset_path,
)
from src.clip_maker.builder import (
    DEFAULT_PRESETS_PATH,
    BgMusicTrack,
    OverlayCue,
    SfxCue,
    build_ffmpeg_command,
    load_presets,
)
from src.clip_maker.camera import CameraKeyframe, FxCue
from src.clip_maker.compiler import compile_clips
from src.clip_maker.subtitles import (
    SubtitleCue,
    generate_ass_subtitle,
    generate_cued_ass_subtitle,
    generate_synced_ass_subtitle,
)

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


def _resolve_cut_assets(
    cut: dict[str, Any],
    recipe_cfg: dict[str, Any] | None,
    catalog: dict[str, dict[str, Any]],
) -> tuple[list[SfxCue], BgMusicTrack | None, list[OverlayCue], Path | None, Path | None]:
    raw_sfx = list(recipe_cfg.get("default_sfx_cues", [])) if recipe_cfg else []
    raw_sfx.extend(cut.get("sfx_cues", []))

    sfx_cues: list[SfxCue] = []
    for item in raw_sfx:
        asset_path, meta = resolve_asset_path(str(item["asset"]), catalog)
        sfx_cues.append(
            SfxCue(
                path=asset_path,
                at_sec=float(item.get("at_sec", 0.0)),
                volume_db=float(item.get("volume_db", meta.get("default_volume_db", -8.0))),
            )
        )

    bg_music: BgMusicTrack | None = None
    raw_bg = cut.get("bg_music")
    if isinstance(raw_bg, dict) and raw_bg.get("asset"):
        bg_path, meta = resolve_asset_path(str(raw_bg["asset"]), catalog)
        default_vol = (
            recipe_cfg.get("default_bg_music_volume_db", -26.0) if recipe_cfg else -26.0
        )
        bg_music = BgMusicTrack(
            path=bg_path,
            volume_db=float(raw_bg.get("volume_db", meta.get("default_volume_db", default_vol))),
            fade_in_sec=float(raw_bg.get("fade_in_sec", 0.0)),
            cut_at_sec=float(raw_bg["cut_at_sec"]) if raw_bg.get("cut_at_sec") is not None else None,
            ducking=bool(raw_bg.get("ducking", False)),
        )

    overlays: list[OverlayCue] = []
    for item in cut.get("overlays", []):
        ov_path, _meta = resolve_asset_path(str(item["asset"]), catalog)
        overlays.append(
            OverlayCue(
                path=ov_path,
                at_sec=float(item.get("at_sec", 0.0)),
                duration_sec=float(item["duration_sec"]) if item.get("duration_sec") else None,
                chroma_key=str(item["chroma_key"]) if item.get("chroma_key") else None,
                position=str(item.get("position", "bottom_center")),
                scale_width=int(item.get("scale_width", 480)),
            )
        )

    split_broll_path: Path | None = None
    raw_broll = cut.get("split_broll")
    if raw_broll:
        split_broll_path, _meta = resolve_asset_path(str(raw_broll), catalog)

    top_splash_path: Path | None = None
    raw_splash = cut.get("top_splash")
    if raw_splash:
        top_splash_path, _meta = resolve_asset_path(str(raw_splash), catalog)

    return sfx_cues, bg_music, overlays, split_broll_path, top_splash_path


def _load_telemetry_words(manifest: dict[str, Any], manifest_path: Path) -> list[dict[str, Any]]:
    """Load word-level Whisper timestamps from telemetry_path or sibling *_telemetry.json."""
    raw_tel = manifest.get("telemetry_path")
    candidates: list[Path] = []
    if raw_tel:
        candidates.append(Path(str(raw_tel)))
    match_id = manifest.get("match_id")
    if match_id:
        candidates.append(manifest_path.parent / f"{match_id}_telemetry.json")

    for path in candidates:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        words: list[dict[str, Any]] = []
        for block in data.get("dialogue_blocks", []):
            words.extend(block.get("words", []))
        if words:
            return words
    return []


def render_manifest(
    manifest_path: Path,
    presets_path: Path = DEFAULT_PRESETS_PATH,
    recipes_path: Path = DEFAULT_RECIPES_PATH,
    catalog_path: Path = DEFAULT_CATALOG_PATH,
    output_dir: Path = Path("data/output"),
    cache_dir: Path = Path("data/cache"),
    preset_override: str | None = None,
    recipe_override: str | None = None,
    dry_run: bool = False,
    compile_output: bool = False,
) -> tuple[list[RenderReport], Path | None]:
    """Render all cuts defined in a validated cut_manifest.json."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    source_video = Path(manifest["source_video_path"])
    if not source_video.is_file():
        raise FileNotFoundError(f"Source video not found: {source_video}")

    presets = load_presets(presets_path)
    recipes = load_recipes(recipes_path) if Path(recipes_path).is_file() else {}
    catalog = load_catalog(catalog_path)
    telemetry_words = _load_telemetry_words(manifest, Path(manifest_path))

    ffmpeg_bin = resolve_ffmpeg_binary()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(cache_dir)

    reports: list[RenderReport] = []
    valid_clip_paths: list[Path] = []
    last_preset_name = preset_override or manifest.get("preset_selected", "youtube_highlight_16_9")

    for cut in manifest.get("cuts", []):
        clip_id = str(cut["clip_id"])
        ts_start = float(cut["timestamp_start"])
        ts_end = float(cut["timestamp_end"])
        expected_duration = round(ts_end - ts_start, 3)
        target_filename = str(cut["target_filename"])
        output_path = output_dir / target_filename

        recipe_name = recipe_override or cut.get("recipe") or manifest.get("recipe_selected")
        recipe_cfg: dict[str, Any] | None = None
        if recipe_name:
            if recipe_name not in recipes:
                available = ", ".join(sorted(recipes.keys()))
                raise ValueError(f"Unknown recipe '{recipe_name}'. Available: {available}")
            recipe_cfg = recipes[recipe_name]

        preset_name = (
            preset_override
            or (recipe_cfg.get("base_preset") if recipe_cfg else None)
            or manifest.get("preset_selected", "youtube_highlight_16_9")
        )
        if preset_name not in presets:
            available = ", ".join(sorted(presets.keys()))
            raise ValueError(f"Unknown preset '{preset_name}'. Available: {available}")
        last_preset_name = preset_name

        preset_cfg = presets[preset_name]
        is_stream_copy = preset_cfg.get("video_codec") == "copy"
        orientation = str(preset_cfg.get("orientation", "horizontal"))

        sfx_cues, bg_music, overlays, split_broll_path, top_splash_path = _resolve_cut_assets(
            cut=cut,
            recipe_cfg=recipe_cfg,
            catalog=catalog,
        )
        seam_title = str(cut["seam_title"]) if cut.get("seam_title") else None
        title_duration_sec = (
            float(cut["title_duration_sec"])
            if cut.get("title_duration_sec") is not None
            else None
        )
        crop_x_anchor = str(cut["crop_x_anchor"]) if cut.get("crop_x_anchor") else None
        camera_keyframes = [
            CameraKeyframe(
                t=float(kf["t"]),
                x=float(kf.get("x", 0.5)),
                y=float(kf.get("y", 0.5)),
                zoom=float(kf.get("zoom", 1.0)),
            )
            for kf in cut.get("camera_keyframes", [])
        ]
        fx_cues = [
            FxCue(
                type=str(fx["type"]),
                at_sec=float(fx["at_sec"]),
                duration_sec=float(fx.get("duration_sec", 0.35)),
                strength=float(fx.get("strength", 1.15)),
            )
            for fx in cut.get("fx_cues", [])
        ]

        raw_sub_cues = cut.get("subtitle_cues", [])
        should_burn_subs = bool(
            raw_sub_cues
            or cut.get("burn_subtitles", recipe_cfg.get("burn_subtitles", False) if recipe_cfg else False)
        )
        subtitle_path: Path | None = None
        if not is_stream_copy and should_burn_subs:
            sticker_cues = []
            if raw_sub_cues:
                cues = [
                    SubtitleCue(
                        start_sec=float(c["start_sec"]),
                        end_sec=float(c["end_sec"]),
                        text=str(c["text"]),
                        emotion=str(c["emotion"]) if c.get("emotion") else None,
                    )
                    for c in raw_sub_cues
                ]
                subtitle_path, sticker_cues = generate_cued_ass_subtitle(
                    cues=cues,
                    clip_duration=expected_duration,
                    output_ass_path=cache_dir / f"{clip_id}.ass",
                    orientation=orientation,
                )
            elif telemetry_words:
                subtitle_path, sticker_cues = generate_synced_ass_subtitle(
                    words=telemetry_words,
                    clip_start=ts_start,
                    clip_end=ts_end,
                    output_ass_path=cache_dir / f"{clip_id}.ass",
                    orientation=orientation,
                )
            elif str(cut.get("dialogue_highlight", "")).strip():
                subtitle_path = generate_ass_subtitle(
                    text=str(cut["dialogue_highlight"]),
                    clip_duration=expected_duration,
                    output_ass_path=cache_dir / f"{clip_id}.ass",
                    orientation=orientation,
                )

            # Attach up to 2 emotion stickers above subtitles when PNG assets exist
            attached_stickers = 0
            for cue in sticker_cues:
                if attached_stickers >= 2:
                    break
                sticker_file = find_sticker_for_emotion(cue.emotion, catalog)
                if sticker_file is not None:
                    overlays.append(
                        OverlayCue(
                            path=sticker_file,
                            at_sec=cue.start_sec,
                            duration_sec=max(0.5, cue.end_sec - cue.start_sec),
                            position="above_subtitle",
                            scale_width=170,
                        )
                    )
                    attached_stickers += 1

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
                sfx_cues=sfx_cues,
                bg_music=bg_music,
                overlays=overlays,
                split_broll_path=split_broll_path,
                top_splash_path=top_splash_path,
                seam_title=seam_title,
                title_duration_sec=title_duration_sec,
                crop_x_anchor=crop_x_anchor,
                camera_keyframes=camera_keyframes,
                fx_cues=fx_cues,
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
                    sfx_cues=sfx_cues,
                    bg_music=bg_music,
                    overlays=overlays,
                    split_broll_path=split_broll_path,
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
        compiled_target = output_dir / f"{match_id}_{last_preset_name}_compiled.mp4"
        compiled_path = compile_clips(
            clip_paths=valid_clip_paths,
            output_path=compiled_target,
            ffmpeg_bin=ffmpeg_bin,
        )

    return reports, compiled_path
