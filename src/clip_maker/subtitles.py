"""Dynamic ASS subtitle generator with Whisper word-level sync, emotion styles, pop animations, and sticker cues."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ERRO_SUSTO_PATTERN = re.compile(
    r"\b(errei|errado|morri|ferrou|caralho|merda|socorro|tira|perdi|mentira|cuidado|ai)\b",
    re.IGNORECASE,
)
FELICIDADE_PATTERN = re.compile(
    r"\b(boa|peguei|matei|ganhei|lindo|amassei|perfeito|quadra|penta|k{3,}|haha)\b",
    re.IGNORECASE,
)
TRISTEZA_PATTERN = re.compile(
    r"\b(era pra|n[aã]o deu|triste|foi mal|desculpa|chorei|rip|f\b)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SubtitleStickerCue:
    """Reaction sticker cue aligned to an emotional subtitle chunk."""

    emotion: str  # "ErroSusto" | "Felicidade" | "Tristeza"
    start_sec: float
    end_sec: float


@dataclass(frozen=True)
class SubtitleCue:
    """Explicit climax-only subtitle window (0% hallucination, clean during multi-voice Discord calls)."""

    start_sec: float
    end_sec: float
    text: str
    emotion: str | None = None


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


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def classify_subtitle_emotion(text: str, explicit_emotion: str | None = None) -> str:
    """Classify a subtitle chunk into one of the 4 ASS styles: Normal, ErroSusto, Felicidade, Tristeza."""
    if explicit_emotion:
        mapping = {
            "normal": "Normal",
            "erro": "ErroSusto",
            "erro_susto": "ErroSusto",
            "susto": "ErroSusto",
            "felicidade": "Felicidade",
            "hype": "Felicidade",
            "risada": "Felicidade",
            "tristeza": "Tristeza",
            "fail": "Tristeza",
        }
        return mapping.get(explicit_emotion.lower(), "Normal")

    if ERRO_SUSTO_PATTERN.search(text):
        return "ErroSusto"
    if TRISTEZA_PATTERN.search(text):
        return "Tristeza"
    if FELICIDADE_PATTERN.search(text):
        return "Felicidade"
    return "Normal"


def _build_ass_header(orientation: str) -> str:
    is_vertical = orientation == "vertical"
    play_res_x = 1080 if is_vertical else 1920
    play_res_y = 1920 if is_vertical else 1080
    base_size = 76 if is_vertical else 62
    erro_size = int(round(base_size * 1.15))
    margin_v = 420 if is_vertical else 90

    return (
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
        f"Style: Normal,Arial,{base_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{margin_v},1\n"
        f"Style: ErroSusto,Arial,{erro_size},&H003B3BFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,6,3,2,60,60,{margin_v},1\n"
        f"Style: Felicidade,Arial,{base_size},&H0055FF55,&H0000FFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{margin_v},1\n"
        f"Style: Tristeza,Arial,{base_size},&H00FFAA66,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )


def _animation_tag(style_name: str) -> str:
    if style_name == "ErroSusto":
        return r"{\fscx80\fscy80\t(0,70,\fscx108\fscy108)\t(70,140,\fscx100\fscy100)\fad(50,60)}"
    if style_name == "Tristeza":
        return r"{\fad(120,120)}"
    return r"{\fscx85\fscy85\t(0,80,\fscx100\fscy100)\fad(60,60)}"


def _chunk_words(text: str, max_words_per_chunk: int = 3) -> list[str]:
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
    """Fallback .ass generator when word-level Whisper timestamps are unavailable."""
    is_vertical = orientation == "vertical"
    max_words = 3 if is_vertical else 6
    header = _build_ass_header(orientation)

    chunks = _chunk_words(text, max_words_per_chunk=max_words)
    lines: list[str] = []

    if chunks:
        usable_start = min(start_offset_sec, max(0.0, clip_duration - 1.0))
        usable_duration = max(0.5, clip_duration - usable_start - 0.3)
        slot = usable_duration / len(chunks)

        for idx, chunk in enumerate(chunks):
            seg_start = usable_start + idx * slot
            seg_end = min(clip_duration, seg_start + slot)
            style = classify_subtitle_emotion(chunk)
            anim = _animation_tag(style)
            escaped_text = _escape_ass(chunk.upper())
            lines.append(
                f"Dialogue: 0,{_format_ass_time(seg_start)},{_format_ass_time(seg_end)},"
                f"{style},,0,0,0,,{anim}{escaped_text}"
            )

    output_ass_path = Path(output_ass_path)
    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_ass_path


def generate_synced_ass_subtitle(
    words: list[dict[str, Any]],
    clip_start: float,
    clip_end: float,
    output_ass_path: Path,
    orientation: str = "vertical",
    silence_split_sec: float = 0.7,
) -> tuple[Path, list[SubtitleStickerCue]]:
    """Generate word-synced .ass subtitles with active-word yellow highlight, emotion colors, and sticker cues."""
    is_vertical = orientation == "vertical"
    max_words = 3 if is_vertical else 6
    clip_duration = max(0.1, clip_end - clip_start)

    rel_words: list[tuple[float, float, str]] = []
    for item in words:
        w_start = float(item["start"])
        w_end = float(item["end"])
        w_text = str(item["word"]).strip()
        if not w_text or w_end <= clip_start or w_start >= clip_end:
            continue
        rel_start = max(0.0, w_start - clip_start)
        rel_end = min(clip_duration, max(rel_start + 0.08, w_end - clip_start))
        rel_words.append((rel_start, rel_end, w_text))

    # Group into tight readable chunks, splitting on natural silences
    chunks: list[list[tuple[float, float, str]]] = []
    current: list[tuple[float, float, str]] = []
    for entry in rel_words:
        if current:
            gap = entry[0] - current[-1][1]
            if gap > silence_split_sec or len(current) >= max_words:
                chunks.append(current)
                current = []
        current.append(entry)
    if current:
        chunks.append(current)

    header = _build_ass_header(orientation)
    lines: list[str] = []
    sticker_cues: list[SubtitleStickerCue] = []

    for chunk in chunks:
        chunk_text = " ".join(w[2] for w in chunk)
        style = classify_subtitle_emotion(chunk_text)
        chunk_start = chunk[0][0]
        chunk_end = chunk[-1][1]

        if style in {"ErroSusto", "Felicidade", "Tristeza"}:
            sticker_cues.append(
                SubtitleStickerCue(
                    emotion=style,
                    start_sec=chunk_start,
                    end_sec=min(clip_duration, chunk_end + 0.3),
                )
            )

        if style == "Normal":
            # Active-word yellow highlight (CapCut/TikTok style)
            for active_idx, (w_start, w_end, _word) in enumerate(chunk):
                rendered_parts = []
                for idx, (_s, _e, token) in enumerate(chunk):
                    safe = _escape_ass(token.upper())
                    if idx == active_idx:
                        rendered_parts.append(r"{\c&H0000FFFF&}" + safe + r"{\c&H00FFFFFF&}")
                    else:
                        rendered_parts.append(safe)
                anim = _animation_tag("Normal") if active_idx == 0 else ""
                lines.append(
                    f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},"
                    f"Normal,,0,0,0,,{anim}{' '.join(rendered_parts)}"
                )
        else:
            anim = _animation_tag(style)
            escaped = _escape_ass(chunk_text.upper())
            lines.append(
                f"Dialogue: 0,{_format_ass_time(chunk_start)},{_format_ass_time(chunk_end)},"
                f"{style},,0,0,0,,{anim}{escaped}"
            )

    output_ass_path = Path(output_ass_path)
    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_ass_path, sticker_cues


def generate_cued_ass_subtitle(
    cues: list[SubtitleCue],
    clip_duration: float,
    output_ass_path: Path,
    orientation: str = "vertical",
) -> tuple[Path, list[SubtitleStickerCue]]:
    """Generate climax-only .ass subtitles strictly at curated timestamps (zero chatter clutter)."""
    header = _build_ass_header(orientation)
    lines: list[str] = []
    sticker_cues: list[SubtitleStickerCue] = []

    for cue in cues:
        text = cue.text.strip()
        if not text:
            continue
        start = max(0.0, cue.start_sec)
        end = min(clip_duration, max(start + 0.3, cue.end_sec))
        style = classify_subtitle_emotion(text, explicit_emotion=cue.emotion)
        anim = _animation_tag(style)
        escaped = _escape_ass(text.upper())
        lines.append(
            f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},"
            f"{style},,0,0,0,,{anim}{escaped}"
        )
        if style in {"ErroSusto", "Felicidade", "Tristeza"}:
            sticker_cues.append(
                SubtitleStickerCue(
                    emotion=style,
                    start_sec=start,
                    end_sec=min(clip_duration, end + 0.25),
                )
            )

    output_ass_path = Path(output_ass_path)
    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return output_ass_path, sticker_cues
