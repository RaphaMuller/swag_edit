"""Unit tests for FFmpeg command builder and post-render validation."""

from __future__ import annotations

from pathlib import Path

from src.clip_maker.assets import generate_starter_sfx, load_recipes, scan_assets_into_catalog
from src.clip_maker.builder import (
    BgMusicTrack,
    OverlayCue,
    SfxCue,
    build_ffmpeg_command,
    load_presets,
)
from src.clip_maker.camera import CameraKeyframe, FxCue
from src.clip_maker.compiler import compile_clips
from src.clip_maker.renderer import parse_duration_from_ffmpeg_stderr, validate_output_clip
from src.clip_maker.subtitles import (
    SubtitleCue,
    classify_subtitle_emotion,
    generate_ass_subtitle,
    generate_cued_ass_subtitle,
    generate_synced_ass_subtitle,
)


def test_build_youtube_highlight_command_uses_nvenc_and_loudnorm() -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/clip01.mp4"),
        timestamp_start=119.0,
        timestamp_end=130.5,
        preset_name="youtube_highlight_16_9",
        preset_cfg=presets["youtube_highlight_16_9"],
    )

    assert cmd[:8] == [
        "ffmpeg",
        "-y",
        "-ss",
        "119.000",
        "-t",
        "11.500",
        "-i",
        str(Path("D:/OBS/match.mp4")),
    ]
    assert "h264_nvenc" in cmd
    assert "-rc" in cmd and cmd[cmd.index("-rc") + 1] == "vbr"
    assert "-cq" in cmd and cmd[cmd.index("-cq") + 1] == "16"
    assert "-spatial-aq" in cmd and cmd[cmd.index("-spatial-aq") + 1] == "1"
    assert "-ar" in cmd and cmd[cmd.index("-ar") + 1] == "48000"
    assert "loudnorm=I=-14:LRA=7:TP=-1.5" in cmd[cmd.index("-af") + 1]


def test_build_shorts_vertical_command_applies_crop_and_scale() -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/clip01_shorts.mp4"),
        timestamp_start=10.0,
        timestamp_end=35.0,
        preset_name="shorts_vertical_9_16",
        preset_cfg=presets["shorts_vertical_9_16"],
    )

    vf = cmd[cmd.index("-vf") + 1]
    assert "crop=ih*(9/16):ih:(iw-ow)/2:0" in vf
    assert "scale=1080:1920" in vf


def test_build_lossless_copy_and_cpu_fallback() -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    copy_cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/raw.mp4"),
        timestamp_start=5.0,
        timestamp_end=20.0,
        preset_name="lossless_stream_copy",
        preset_cfg=presets["lossless_stream_copy"],
    )
    assert "-c" in copy_cmd and copy_cmd[copy_cmd.index("-c") + 1] == "copy"
    assert "-avoid_negative_ts" in copy_cmd

    fallback_cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/fallback.mp4"),
        timestamp_start=5.0,
        timestamp_end=20.0,
        preset_name="youtube_highlight_16_9",
        preset_cfg=presets["youtube_highlight_16_9"],
        use_cpu_fallback=True,
    )
    assert "libx264" in fallback_cmd
    assert "h264_nvenc" not in fallback_cmd


def test_build_clip_with_fade_appends_fade_out() -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/fade.mp4"),
        timestamp_start=100.0,
        timestamp_end=124.0,
        preset_name="clip_with_fade",
        preset_cfg=presets["clip_with_fade"],
    )
    vf = cmd[cmd.index("-vf") + 1]
    af = cmd[cmd.index("-af") + 1]
    assert "fade=t=out:st=23.5:d=0.5" in vf
    assert "afade=t=out:st=23.5:d=0.5" in af


def test_parse_duration_and_validate_missing_file(tmp_path: Path) -> None:
    sample_stderr = "  Duration: 00:00:24.96, start: 0.000000, bitrate: 8120 kb/s"
    assert parse_duration_from_ffmpeg_stderr(sample_stderr) == 24.96

    valid, size_bytes, actual_dur, error = validate_output_clip(
        output_path=tmp_path / "missing.mp4",
        expected_duration=10.0,
        ffmpeg_bin="ffmpeg",
    )
    assert valid is False
    assert size_bytes == 0
    assert actual_dur is None
    assert "missing" in error.lower()


def test_build_shorts_blur_bg_with_ass_subtitles(tmp_path: Path) -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    ass_path = generate_ass_subtitle(
        text="ai mordi o errado era pra eu ter comido o Ryze",
        clip_duration=12.0,
        output_ass_path=tmp_path / "clip03.ass",
        orientation="vertical",
    )
    ass_content = ass_path.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass_content
    assert "PlayResY: 1920" in ass_content
    assert "Dialogue: 0," in ass_content

    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/blur_sub.mp4"),
        timestamp_start=435.0,
        timestamp_end=447.0,
        preset_name="shorts_blur_bg_9_16",
        preset_cfg=presets["shorts_blur_bg_9_16"],
        subtitle_path=ass_path,
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "boxblur=20:5" in fc
    assert "[vout]ass=" in fc
    assert cmd[cmd.index("-map") + 1] == "[vsub]"


def test_build_desktop_presets_discord_and_1440p() -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    discord_cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/discord.mp4"),
        timestamp_start=10.0,
        timestamp_end=25.0,
        preset_name="desktop_discord_10mb",
        preset_cfg=presets["desktop_discord_10mb"],
    )
    assert "-b:v" in discord_cmd and discord_cmd[discord_cmd.index("-b:v") + 1] == "2500k"
    assert "-maxrate" in discord_cmd and discord_cmd[discord_cmd.index("-maxrate") + 1] == "3000k"

    vp9_cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=Path("data/output/1440p.mp4"),
        timestamp_start=10.0,
        timestamp_end=25.0,
        preset_name="youtube_1440p_vp9_16_9",
        preset_cfg=presets["youtube_1440p_vp9_16_9"],
    )
    assert "scale=2560:1440:flags=lanczos" in vp9_cmd[vp9_cmd.index("-vf") + 1]


def test_compile_clips_raises_on_empty_input(tmp_path: Path) -> None:
    try:
        compile_clips([], tmp_path / "out.mp4", ffmpeg_bin="ffmpeg")
    except ValueError as exc:
        assert "No valid rendered clips" in str(exc)
    else:
        raise AssertionError("Expected ValueError for empty clip list")


def test_build_multi_input_sfx_music_overlay_and_split_broll(tmp_path: Path) -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=tmp_path / "full_edit.mp4",
        timestamp_start=100.0,
        timestamp_end=120.0,
        preset_name="shorts_vertical_9_16",
        preset_cfg=presets["shorts_vertical_9_16"],
        sfx_cues=[SfxCue(path=Path("assets/sfx/boom.wav"), at_sec=5.5, volume_db=-6.0)],
        bg_music=BgMusicTrack(path=Path("assets/music/lofi.mp3"), volume_db=-26.0),
        overlays=[
            OverlayCue(
                path=Path("assets/overlays/meme.mp4"),
                at_sec=5.0,
                duration_sec=2.5,
                chroma_key="0x00ff00",
                position="bottom_center",
                scale_width=480,
            )
        ],
        split_broll_path=Path("assets/broll/parkour.mp4"),
    )

    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "vstack=inputs=2[vcurr]" in fc
    assert "colorkey=0x00ff00:0.25:0.1" in fc
    assert "adelay=5500|5500,volume=-6.0dB" in fc
    assert "volume=-26.0dB,atrim=0:20.000" in fc
    assert "amix=inputs=3:duration=first:dropout_transition=0:normalize=0[aout]" in fc


def test_starter_sfx_generation_and_catalog_scan(tmp_path: Path) -> None:
    sfx_dir = tmp_path / "assets" / "sfx"
    created = generate_starter_sfx(sfx_dir=sfx_dir)
    assert len(created) == 4
    assert all(p.is_file() and p.stat().st_size > 1000 for p in created)

    catalog = scan_assets_into_catalog(
        assets_root=tmp_path / "assets",
        catalog_path=tmp_path / "assets" / "catalog.json",
    )
    assert "sfx_pop" in catalog
    assert "sfx_boom" in catalog

    recipes = load_recipes(Path("templates/edit_recipes.json"))
    assert "shorts_banter_podcast" in recipes
    assert "shorts_split_retention" in recipes


def test_build_shorts_splash_35_65_with_welcome_title_and_3act_music(tmp_path: Path) -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=tmp_path / "outplay_35_65.mp4",
        timestamp_start=427.5,
        timestamp_end=472.0,
        preset_name="shorts_splash_35_65",
        preset_cfg=presets["shorts_splash_35_65"],
        top_splash_path=Path("assets/overlays/tahm.png"),
        seam_title="Era pra Comer o Ryze",
        title_duration_sec=4.5,
        bg_music=BgMusicTrack(
            path=Path("assets/music/hype.mp3"),
            volume_db=-22.0,
            fade_in_sec=3.0,
            cut_at_sec=24.5,
        ),
        sfx_cues=[SfxCue(path=Path("assets/sfx/boom.wav"), at_sec=24.5, volume_db=-6.0)],
    )

    assert "-loop" in cmd
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "crop=1080:672" in fc
    assert "crop=iw:ih*0.86:0:0" in fc
    assert "drawtext=font=Arial:text='Era pra Comer o Ryze'" in fc
    assert "enable='between(t,0,4.50)'" in fc
    assert "atrim=0:44.500,asetpts=PTS-STARTPTS,afade=t=in:st=0:d=3.000,volume=0:enable='gt(t,24.500)'[abg]" in fc
    assert "adelay=24500|24500,volume=-6.0dB" in fc


def test_build_fluid_camera_keyframes_fx_and_sidechain_ducking(tmp_path: Path) -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=tmp_path / "pan_cho.mp4",
        timestamp_start=427.5,
        timestamp_end=472.0,
        preset_name="shorts_splash_35_65",
        preset_cfg=presets["shorts_splash_35_65"],
        camera_keyframes=[
            CameraKeyframe(t=0.0, x=0.45, y=0.50, zoom=1.0),
            CameraKeyframe(t=22.0, x=0.85, y=0.50, zoom=1.15),
        ],
        fx_cues=[
            FxCue(type="screen_shake", at_sec=24.5, duration_sec=0.35, strength=1.18),
            FxCue(type="bw_flash", at_sec=24.5, duration_sec=1.2),
        ],
        bg_music=BgMusicTrack(
            path=Path("assets/music/outplay_hype/aura-2.mp3"),
            volume_db=-22.0,
            fade_in_sec=2.5,
            cut_at_sec=24.5,
            ducking=True,
        ),
    )

    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "if(lt(t,22.000)" in fc
    assert "sin((t-24.500)*65)" in fc
    assert "hue=s=0:enable='between(t,24.500,25.700)'" in fc
    assert "asplit=2[a0_main][a0_sc]" in fc
    assert "sidechaincompress=threshold=0.03:ratio=6" in fc


def test_synced_ass_subtitles_emotion_styles_and_sticker_cues(tmp_path: Path) -> None:
    assert classify_subtitle_emotion("ai mordi o errado") == "ErroSusto"
    assert classify_subtitle_emotion("boa peguei todo mundo") == "Felicidade"
    assert classify_subtitle_emotion("era pra ter comido") == "Tristeza"
    assert classify_subtitle_emotion("vamos puxar o meio") == "Normal"

    words = [
        {"start": 100.2, "end": 100.5, "word": "vamos"},
        {"start": 100.6, "end": 101.0, "word": "puxar"},
        {"start": 103.0, "end": 103.3, "word": "ai"},
        {"start": 103.4, "end": 103.8, "word": "errei"},
        {"start": 103.9, "end": 104.3, "word": "feio"},
        {"start": 106.0, "end": 106.4, "word": "boa"},
        {"start": 106.5, "end": 107.0, "word": "matei"},
    ]

    ass_path, sticker_cues = generate_synced_ass_subtitle(
        words=words,
        clip_start=100.0,
        clip_end=110.0,
        output_ass_path=tmp_path / "synced.ass",
        orientation="vertical",
    )
    content = ass_path.read_text(encoding="utf-8")

    assert "Style: Normal," in content
    assert "Style: ErroSusto," in content
    assert "Style: Felicidade," in content
    assert "Style: Tristeza," in content
    assert r"{\c&H0000FFFF&}VAMOS{\c&H00FFFFFF&}" in content
    assert "ErroSusto,,0,0,0,," in content
    assert "Felicidade,,0,0,0,," in content
    assert [c.emotion for c in sticker_cues] == ["ErroSusto", "Felicidade"]


def test_wide_focus_dynamic_zoom_and_climax_only_cued_subtitles(tmp_path: Path) -> None:
    presets = load_presets(Path("templates/ffmpeg_presets.json"))
    cmd = build_ffmpeg_command(
        ffmpeg_bin="ffmpeg",
        source_video=Path("D:/OBS/match.mp4"),
        output_path=tmp_path / "wide_zoom.mp4",
        timestamp_start=438.0,
        timestamp_end=468.0,
        preset_name="shorts_wide_focus_9_16",
        preset_cfg=presets["shorts_wide_focus_9_16"],
        camera_keyframes=[
            CameraKeyframe(t=0.0, x=0.45, y=0.50, zoom=1.0),
            CameraKeyframe(t=15.5, x=0.45, y=0.50, zoom=1.0),
            CameraKeyframe(t=16.5, x=0.90, y=0.50, zoom=1.45),
            CameraKeyframe(t=19.0, x=0.45, y=0.50, zoom=1.0),
        ],
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "zoompan=z='" in fc
    assert ":d=1:s=1080x1080:fps=60" in fc
    assert "boxblur=24:6,eq=brightness=-0.30[vbg]" in fc

    ass_path, cues = generate_cued_ass_subtitle(
        cues=[
            SubtitleCue(
                start_sec=15.0,
                end_sec=18.5,
                text="Eu, eu, eu... Ah, mordi o errado!",
                emotion="erro_susto",
            )
        ],
        clip_duration=30.0,
        output_ass_path=tmp_path / "climax.ass",
        orientation="vertical",
    )
    content = ass_path.read_text(encoding="utf-8")
    assert "EU, EU, EU... AH, MORDI O ERRADO!" in content
    assert content.count("Dialogue: 0,") == 1
    assert len(cues) == 1 and cues[0].emotion == "ErroSusto"
