from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

# Standard 1920x1080 League of Legends bottom HUD (abilities + HP/MP + inventory + gold)
HUD_BOTTOM_CROP_1080P = (920, 220, 500, 860)


@dataclass(frozen=True)
class VisionResponse:
    data: dict[str, Any]
    model: str
    elapsed_sec: float


def _resolve_ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe:
            return exe
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("FFmpeg executable not found via imageio-ffmpeg or PATH.")


def extract_frame(
    video_path: str | Path,
    timestamp_sec: float,
    output_jpg: str | Path,
    scale: tuple[int, int] | None = (960, 540),
    crop: tuple[int, int, int, int] | None = None,
) -> Path:
    """Extract a single frame at `timestamp_sec` with optional crop (w, h, x, y) and scale (w, h)."""
    src = Path(video_path)
    if not src.is_file():
        raise FileNotFoundError(f"Video file not found: {src}")

    dst = Path(output_jpg)
    dst.parent.mkdir(parents=True, exist_ok=True)

    filters: list[str] = []
    if crop is not None:
        cw, ch, cx, cy = crop
        filters.append(f"crop={cw}:{ch}:{cx}:{cy}")
    if scale is not None:
        sw, sh = scale
        filters.append(f"scale={sw}:{sh}")

    ffmpeg_exe = _resolve_ffmpeg()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{timestamp_sec:.3f}",
        "-i",
        str(src),
    ]
    if filters:
        cmd.extend(["-vf", ",".join(filters)])
    cmd.extend(["-frames:v", "1", "-q:v", "3", str(dst)])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg frame extraction failed: {proc.stderr.strip()}")
    return dst


def ask_vision_json(
    image_paths: Sequence[str | Path],
    prompt: str,
    json_schema: dict[str, Any],
    model: str = "qwen2.5vl:7b",
    ollama_url: str = "http://127.0.0.1:11434/api/chat",
    temperature: float = 0.0,
    num_predict: int = 256,
    timeout: int = 120,
) -> VisionResponse:
    """Send 1 or more frames + prompt + strict JSON Schema to local Ollama VLM."""
    if not image_paths:
        raise ValueError("At least one image path is required.")

    encoded_images: list[str] = []
    for img in image_paths:
        p = Path(img)
        if not p.is_file():
            raise FileNotFoundError(f"Image file not found: {p}")
        encoded_images.append(base64.b64encode(p.read_bytes()).decode("ascii"))

    payload = {
        "model": model,
        "stream": False,
        "format": json_schema,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
        },
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": encoded_images,
            }
        ],
    }

    t0 = time.perf_counter()
    req = urllib.request.Request(
        ollama_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_resp = json.loads(resp.read().decode("utf-8"))
    elapsed = round(time.perf_counter() - t0, 2)

    content = raw_resp["message"]["content"]
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from vision model, got: {type(parsed).__name__}")

    return VisionResponse(data=parsed, model=model, elapsed_sec=elapsed)
