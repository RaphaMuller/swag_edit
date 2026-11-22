"""ASS subtitle generator for Shorts (9:16) and Desktop (16:9) clips."""

from __future__ import annotations

from pathlib import Path


def _format_ass_time(seconds: float) -> str:
    clamped = max(0.0, seconds)
    hours = int(clamped // 3600)
    minutes = int((clamped % 3600) // 60)
    secs = int(clamped % 60)
    centis = int(round((clamped - int(clamped)) * 100))
    if centis >= 100:
        secs += 1
        centis = 0
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _chunk_words(text: str, max_words_per_chunk: int = 4) -> list[str]:
    words = text.strip().split()
    if not words:
        return []
    return [
        " ".join(words[i : i + max_words_per_chunk])
        for i in range(0, len(words), max_words_per_chunk)
    ]


def generate_ass_subtitle(
    text: str,
    clip_duration: float,
    output_ass_path: Path,
    orientation: str = "vertical",
    start_offset_sec: float = 0.5,
) -> Path:
    """Generate a styled .ass subtitle file distributed across the clip duration.

    Uses safe margins for TikTok/YouTube Shorts UI when orientation == 'vertical'.
    """
    is_vertical = orientation == "vertical"
    play_res_x = 1080 if is_vertical else 1920
    play_res_y = 1920 if is_vertical else 1080
    font_size = 78 if is_vertical else 64
    margin_v = 420 if is_vertical else 90
    max_words = 3 if is_vertical else 6

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,Arial,{font_size},&H0000FFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    chunks = _chunk_words(text, max_words_per_chunk=max_words)
    lines: list[str] = []

    if chunks:
        usable_start = min(start_offset_sec, max(0.0, clip_duration - 1.0))
        usable_duration = max(0.5, clip_duration - usable_start - 0.3)
        slot = usable_duration / len(chunks)

        for idx, chunk in enumerate(chunks):
            seg_start = usable_start + idx * slot
            seg_end = min(clip_duration, seg_start + slot)
            escaped_text = chunk.upper().replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
            lines.append(
                f"Dialogue: 0,{_format_ass_time(seg_start)},{_format_ass_time(seg_end)},"
                f"Default,,0,0,0,,{escaped_text}"
            )

    output_ass_path = Path(output_ass_path)
    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_ass_path
