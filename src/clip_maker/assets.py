"""Asset catalog management, auto-scanning, recipe loading, and synthetic starter SFX."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile

DEFAULT_CATALOG_PATH = Path("assets/catalog.json")
DEFAULT_RECIPES_PATH = Path("templates/edit_recipes.json")

ASSET_SUBDIRS: dict[str, tuple[str, ...]] = {
    "sfx": (".wav", ".mp3", ".ogg", ".flac"),
    "music": (".mp3", ".wav", ".ogg", ".flac", ".m4a"),
    "overlays": (".mp4", ".mov", ".webm", ".png", ".gif"),
    "broll": (".mp4", ".mkv", ".mov", ".webm"),
}


def load_catalog(catalog_path: Path = DEFAULT_CATALOG_PATH) -> dict[str, dict[str, Any]]:
    """Load assets dictionary from assets/catalog.json."""
    path = Path(catalog_path)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    assets = data.get("assets", {})
    return assets if isinstance(assets, dict) else {}


def load_recipes(recipes_path: Path = DEFAULT_RECIPES_PATH) -> dict[str, dict[str, Any]]:
    """Load compositional editing recipes from templates/edit_recipes.json."""
    data = json.loads(Path(recipes_path).read_text(encoding="utf-8"))
    recipes = data.get("recipes")
    if not isinstance(recipes, dict) or not recipes:
        raise ValueError(f"Invalid or empty recipes file: {recipes_path}")
    return recipes


def resolve_asset_path(
    asset_ref: str,
    catalog: dict[str, dict[str, Any]],
) -> tuple[Path, dict[str, Any]]:
    """Resolve an asset key from catalog.json (or direct file path) into an existing Path."""
    if asset_ref in catalog:
        meta = catalog[asset_ref]
        resolved = Path(str(meta["path"]))
        if not resolved.is_file():
            raise FileNotFoundError(f"Catalog asset '{asset_ref}' missing on disk: {resolved}")
        return resolved, meta

    direct = Path(asset_ref)
    if direct.is_file():
        return direct, {"path": direct.as_posix()}

    raise KeyError(f"Asset '{asset_ref}' not found in catalog or on disk.")


def scan_assets_into_catalog(
    assets_root: Path = Path("assets"),
    catalog_path: Path = DEFAULT_CATALOG_PATH,
) -> dict[str, dict[str, Any]]:
    """Scan assets/{sfx,music,overlays,broll} and register any new user files into catalog.json."""
    catalog = load_catalog(catalog_path)
    known_paths = {Path(str(meta["path"])).as_posix() for meta in catalog.values()}

    for asset_type, extensions in ASSET_SUBDIRS.items():
        folder = Path(assets_root) / asset_type
        if not folder.is_dir():
            continue
        for file_path in sorted(folder.iterdir()):
            if not file_path.is_file() or file_path.suffix.lower() not in extensions:
                continue
            rel_posix = file_path.as_posix()
            if rel_posix in known_paths:
                continue

            slug = re.sub(r"[^a-zA-Z0-9_]+", "_", file_path.stem.lower()).strip("_")
            key = f"{asset_type}_{slug}"
            catalog[key] = {
                "type": asset_type,
                "path": rel_posix,
                "mood": "custom",
                "trigger": "user_defined",
                "default_volume_db": -26.0 if asset_type == "music" else -8.0,
                "description": f"Asset local ({asset_type}) adicionado pelo operador.",
            }
            known_paths.add(rel_posix)

    catalog_path = Path(catalog_path)
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(
        json.dumps({"version": "1.0", "assets": catalog}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return catalog


def _write_stereo_wav(path: Path, samples: np.ndarray, sample_rate: int = 48000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.max(np.abs(samples))) or 1.0
    normalized = np.clip(samples / peak * 0.9, -1.0, 1.0)
    stereo = np.stack([normalized, normalized], axis=1)
    pcm = (stereo * 32767.0).astype(np.int16)
    wavfile.write(str(path), sample_rate, pcm)
    return path


def generate_starter_sfx(sfx_dir: Path = Path("assets/sfx")) -> list[Path]:
    """Generate 4 clean synthetic starter SFX (pop, whoosh, boom, alert_beep) at 48kHz stereo."""
    sr = 48000
    created: list[Path] = []

    # 1. Pop: fast upward pitch chirp with exponential decay (0.14s)
    t_pop = np.linspace(0.0, 0.14, int(sr * 0.14), endpoint=False)
    freq_pop = np.linspace(240.0, 920.0, len(t_pop))
    phase_pop = 2.0 * np.pi * np.cumsum(freq_pop) / sr
    pop = np.sin(phase_pop) * np.exp(-t_pop * 28.0)
    created.append(_write_stereo_wav(sfx_dir / "pop.wav", pop, sr))

    # 2. Whoosh: band-shaped noise swell (0.38s)
    rng = np.random.default_rng(42)
    t_wh = np.linspace(0.0, 0.38, int(sr * 0.38), endpoint=False)
    noise = rng.standard_normal(len(t_wh))
    kernel = np.ones(40) / 40.0
    smooth_noise = np.convolve(noise, kernel, mode="same")
    env_wh = np.sin(np.pi * (t_wh / 0.38)) ** 2
    whoosh = smooth_noise * env_wh
    created.append(_write_stereo_wav(sfx_dir / "whoosh.wav", whoosh, sr))

    # 3. Boom: sub-bass pitch drop 110Hz -> 36Hz (0.65s)
    t_bm = np.linspace(0.0, 0.65, int(sr * 0.65), endpoint=False)
    freq_bm = 36.0 + 74.0 * np.exp(-t_bm * 10.0)
    phase_bm = 2.0 * np.pi * np.cumsum(freq_bm) / sr
    boom = np.tanh(1.8 * np.sin(phase_bm)) * np.exp(-t_bm * 4.5)
    created.append(_write_stereo_wav(sfx_dir / "boom.wav", boom, sr))

    # 4. Alert beep: crisp double tone (0.28s)
    t_al = np.linspace(0.0, 0.28, int(sr * 0.28), endpoint=False)
    tone1 = np.sin(2.0 * np.pi * 880.0 * t_al) * ((t_al < 0.11).astype(np.float64))
    tone2 = np.sin(2.0 * np.pi * 1175.0 * t_al) * ((t_al >= 0.14).astype(np.float64))
    env_al = np.exp(-np.mod(t_al, 0.14) * 14.0)
    alert = (tone1 + tone2) * env_al
    created.append(_write_stereo_wav(sfx_dir / "alert_beep.wav", alert, sr))

    return created
