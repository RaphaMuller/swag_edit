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
    "stickers": (".png", ".webp", ".gif"),
}

EMOTION_TO_STICKER_CATEGORIES: dict[str, tuple[str, ...]] = {
    "ErroSusto": ("susto_erro",),
    "Felicidade": ("felicidade", "risada"),
    "Tristeza": ("tristeza",),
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


CATEGORY_DEFAULTS: dict[str, dict[str, Any]] = {
    "hit_forte": {
        "mood": "heavy_impact",
        "trigger": "burst_dano_alto_oneshot_kill_pesada",
        "default_volume_db": -6.0,
    },
    "hit_fraco": {
        "mood": "light_tap",
        "trigger": "cutucada_dano_baixo_farm_pop_leve",
        "default_volume_db": -9.0,
    },
    "falha_comedia": {
        "mood": "fail_comedy",
        "trigger": "fake_outplay_erro_feio_ult_perdida_morte_besta",
        "default_volume_db": -6.0,
    },
    "reacao_meme": {
        "mood": "reaction_meme",
        "trigger": "susto_grito_fala_suspeita_panico_risada",
        "default_volume_db": -7.0,
    },
    "alerta_transicao": {
        "mood": "transition_alert",
        "trigger": "inicio_de_corte_gank_alerta_mudanca_cena",
        "default_volume_db": -10.0,
    },
    "outplay_hype": {
        "mood": "hype_buildup",
        "trigger": "buildup_outplay_aura_comemoracao",
        "default_volume_db": -22.0,
    },
    "resenha_lofi": {
        "mood": "chill_banter",
        "trigger": "conversa_amigos_podcast_resenha",
        "default_volume_db": -26.0,
    },
    "felicidade": {
        "mood": "happy_sticker",
        "trigger": "legenda_felicidade_kill_comemoracao",
        "default_volume_db": 0.0,
    },
    "tristeza": {
        "mood": "sad_sticker",
        "trigger": "legenda_tristeza_fail_lamento",
        "default_volume_db": 0.0,
    },
    "susto_erro": {
        "mood": "shock_error_sticker",
        "trigger": "legenda_erro_susto_morte",
        "default_volume_db": 0.0,
    },
    "risada": {
        "mood": "laugh_sticker",
        "trigger": "legenda_risada_piada",
        "default_volume_db": 0.0,
    },
}


def find_sticker_for_emotion(
    emotion: str,
    catalog: dict[str, dict[str, Any]],
) -> Path | None:
    """Return the first available PNG/WebP sticker path matching a subtitle emotion style."""
    categories = EMOTION_TO_STICKER_CATEGORIES.get(emotion, ())
    for cat in categories:
        for meta in catalog.values():
            if meta.get("type") == "stickers" and meta.get("category") == cat:
                candidate = Path(str(meta.get("path", "")))
                if candidate.is_file():
                    return candidate
    return None


def scan_assets_into_catalog(
    assets_root: Path = Path("assets"),
    catalog_path: Path = DEFAULT_CATALOG_PATH,
) -> dict[str, dict[str, Any]]:
    """Recursively scan assets/{sfx,music,overlays,broll} and index files by subfolder category."""
    catalog = load_catalog(catalog_path)
    # Remove stale entries whose files no longer exist on disk
    catalog = {
        key: meta
        for key, meta in catalog.items()
        if Path(str(meta.get("path", ""))).is_file()
    }
    known_paths = {Path(str(meta["path"])).as_posix() for meta in catalog.values()}

    root_path = Path(assets_root)
    for asset_type, extensions in ASSET_SUBDIRS.items():
        folder = root_path / asset_type
        if not folder.is_dir():
            continue
        for file_path in sorted(folder.rglob("*")):
            if not file_path.is_file() or file_path.suffix.lower() not in extensions:
                continue
            rel_posix = file_path.as_posix()
            if rel_posix in known_paths:
                continue

            rel_parts = file_path.relative_to(folder).parts
            category = rel_parts[0] if len(rel_parts) > 1 else "geral"
            cat_defaults = CATEGORY_DEFAULTS.get(category, {})

            slug = re.sub(r"[^a-zA-Z0-9_]+", "_", file_path.stem.lower()).strip("_")
            key = f"{asset_type}_{slug}"
            catalog[key] = {
                "type": asset_type,
                "category": category,
                "path": rel_posix,
                "mood": cat_defaults.get("mood", "custom"),
                "trigger": cat_defaults.get("trigger", "user_defined"),
                "default_volume_db": cat_defaults.get(
                    "default_volume_db", -26.0 if asset_type == "music" else -8.0
                ),
                "description": f"Asset ({asset_type}/{category}): {file_path.stem}",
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
    created.append(_write_stereo_wav(sfx_dir / "hit_fraco" / "pop.wav", pop, sr))

    # 2. Whoosh: band-shaped noise swell (0.38s)
    rng = np.random.default_rng(42)
    t_wh = np.linspace(0.0, 0.38, int(sr * 0.38), endpoint=False)
    noise = rng.standard_normal(len(t_wh))
    kernel = np.ones(40) / 40.0
    smooth_noise = np.convolve(noise, kernel, mode="same")
    env_wh = np.sin(np.pi * (t_wh / 0.38)) ** 2
    whoosh = smooth_noise * env_wh
    created.append(_write_stereo_wav(sfx_dir / "alerta_transicao" / "whoosh.wav", whoosh, sr))

    # 3. Boom: sub-bass pitch drop 110Hz -> 36Hz (0.65s)
    t_bm = np.linspace(0.0, 0.65, int(sr * 0.65), endpoint=False)
    freq_bm = 36.0 + 74.0 * np.exp(-t_bm * 10.0)
    phase_bm = 2.0 * np.pi * np.cumsum(freq_bm) / sr
    boom = np.tanh(1.8 * np.sin(phase_bm)) * np.exp(-t_bm * 4.5)
    created.append(_write_stereo_wav(sfx_dir / "hit_forte" / "boom.wav", boom, sr))

    # 4. Alert beep: crisp double tone (0.28s)
    t_al = np.linspace(0.0, 0.28, int(sr * 0.28), endpoint=False)
    tone1 = np.sin(2.0 * np.pi * 880.0 * t_al) * ((t_al < 0.11).astype(np.float64))
    tone2 = np.sin(2.0 * np.pi * 1175.0 * t_al) * ((t_al >= 0.14).astype(np.float64))
    env_al = np.exp(-np.mod(t_al, 0.14) * 14.0)
    alert = (tone1 + tone2) * env_al
    created.append(_write_stereo_wav(sfx_dir / "alerta_transicao" / "alert_beep.wav", alert, sr))

    return created
