"""CLI entry point for the swag-clip-maker FFmpeg rendering engine."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.clip_maker.assets import (
    DEFAULT_CATALOG_PATH,
    DEFAULT_RECIPES_PATH,
    generate_starter_sfx,
    load_recipes,
    scan_assets_into_catalog,
)
from src.clip_maker.builder import DEFAULT_PRESETS_PATH, load_presets
from src.clip_maker.renderer import render_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swag-clip-maker",
        description="Render validated cut_manifest.json clips with presets, creative recipes, SFX, music, overlays, and NVENC.",
    )
    parser.add_argument(
        "manifest_path",
        type=Path,
        nargs="?",
        help="Path to the validated *_manifest.json file.",
    )
    parser.add_argument(
        "--preset",
        type=str,
        default=None,
        help="Override preset_selected from manifest (use --list-presets to inspect options).",
    )
    parser.add_argument(
        "--recipe",
        type=str,
        default=None,
        help="Apply an editing recipe from templates/edit_recipes.json (use --list-recipes to inspect).",
    )
    parser.add_argument(
        "--presets-file",
        type=Path,
        default=DEFAULT_PRESETS_PATH,
        help="Path to FFmpeg presets JSON (default: templates/ffmpeg_presets.json).",
    )
    parser.add_argument(
        "--recipes-file",
        type=Path,
        default=DEFAULT_RECIPES_PATH,
        help="Path to edit recipes JSON (default: templates/edit_recipes.json).",
    )
    parser.add_argument(
        "--catalog-file",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="Path to assets catalog JSON (default: assets/catalog.json).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/output"),
        help="Output directory for rendered clips (default: data/output).",
    )
    parser.add_argument(
        "--compile",
        action="store_true",
        help="Concatenate all valid rendered clips into a single compiled MP4.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print FFmpeg commands without executing rendering.",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="List all available export presets and exit.",
    )
    parser.add_argument(
        "--list-recipes",
        action="store_true",
        help="List all available creative editing recipes and exit.",
    )
    parser.add_argument(
        "--scan-assets",
        action="store_true",
        help="Scan assets/{sfx,music,overlays,broll} and update assets/catalog.json.",
    )
    parser.add_argument(
        "--init-starter-sfx",
        action="store_true",
        help="Generate synthetic starter SFX (pop, whoosh, boom, alert_beep) in assets/sfx/.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.init_starter_sfx:
        created = generate_starter_sfx()
        for path in created:
            print(f"[SFX] Generated: {path}")
        return 0

    if args.scan_assets:
        catalog = scan_assets_into_catalog(catalog_path=args.catalog_file)
        print(f"[CATALOG] {len(catalog)} assets indexed in {args.catalog_file}")
        for key, meta in catalog.items():
            print(f"  - {key} ({meta.get('type')}): {meta.get('path')}")
        return 0

    if args.list_presets:
        presets = load_presets(args.presets_file)
        for name, cfg in presets.items():
            print(f"- {name}: {cfg.get('description', '')}")
        return 0

    if args.list_recipes:
        recipes = load_recipes(args.recipes_file)
        for name, cfg in recipes.items():
            print(f"- {name} (preset: {cfg.get('base_preset')}): {cfg.get('description', '')}")
        return 0

    if not args.manifest_path:
        parser.error("manifest_path is required unless a utility flag (--list-*, --scan-assets, --init-starter-sfx) is used.")

    reports, compiled_path = render_manifest(
        manifest_path=args.manifest_path,
        presets_path=args.presets_file,
        recipes_path=args.recipes_file,
        catalog_path=args.catalog_file,
        output_dir=args.output_dir,
        preset_override=args.preset,
        recipe_override=args.recipe,
        dry_run=args.dry_run,
        compile_output=args.compile,
    )

    has_failures = False
    for report in reports:
        if args.dry_run:
            print(f"[DRY-RUN] {report.clip_id}: {report.error}")
            continue

        status = "OK" if report.valid else "FAIL"
        size_mb = report.size_bytes / (1024 * 1024)
        fallback_tag = " [CPU fallback]" if report.used_cpu_fallback else ""
        print(
            f"[{status}] {report.clip_id} -> {report.output_path} "
            f"({size_mb:.2f} MB, {report.actual_duration}s / {report.expected_duration}s){fallback_tag}"
        )
        if not report.valid:
            has_failures = True
            print(f"       Error: {report.error}")

    if compiled_path is not None:
        size_mb = compiled_path.stat().st_size / (1024 * 1024)
        print(f"[COMPILED] {compiled_path} ({size_mb:.2f} MB)")

    return 1 if has_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
