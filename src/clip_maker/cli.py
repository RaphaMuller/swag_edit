"""CLI entry point for the swag-clip-maker FFmpeg rendering engine."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.clip_maker.builder import DEFAULT_PRESETS_PATH, load_presets
from src.clip_maker.renderer import render_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swag-clip-maker",
        description="Render validated cut_manifest.json clips with FFmpeg presets, NVENC, .ass subtitles, and optional compilation.",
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
        "--presets-file",
        type=Path,
        default=DEFAULT_PRESETS_PATH,
        help="Path to FFmpeg presets JSON (default: templates/ffmpeg_presets.json).",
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_presets:
        presets = load_presets(args.presets_file)
        for name, cfg in presets.items():
            print(f"- {name}: {cfg.get('description', '')}")
        return 0

    if not args.manifest_path:
        parser.error("manifest_path is required unless --list-presets is specified.")

    reports, compiled_path = render_manifest(
        manifest_path=args.manifest_path,
        presets_path=args.presets_file,
        output_dir=args.output_dir,
        preset_override=args.preset,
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
