"""Command-line interface: brief JSON in, campaign package out."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__
from .backends import build_manifests
from .planner import Brief, plan_campaign, shot_list_markdown, voiceover_script
from .subtitles import build_srt

OUTPUT_FILES = (
    "campaign_plan.json",
    "shot_list.md",
    "voiceover_script.txt",
    "subtitles.srt",
    "backend_jobs.json",
)


def write_package(campaign: dict, out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    contents = {
        "campaign_plan.json": json.dumps(campaign, indent=2) + "\n",
        "shot_list.md": shot_list_markdown(campaign) + "\n",
        "voiceover_script.txt": voiceover_script(campaign),
        "subtitles.srt": build_srt(campaign),
        "backend_jobs.json": json.dumps(build_manifests(campaign), indent=2) + "\n",
    }
    paths = []
    for name in OUTPUT_FILES:
        path = out / name
        path.write_text(contents[name], encoding="utf-8")
        paths.append(path)
    return paths


def _print_summary(campaign: dict, elapsed_ms: float) -> None:
    print(f"AdFilm AI v{__version__} — campaign plan")
    print(f"Product : {campaign['product_name']} ({campaign['category']})")
    print(f"Audience: {campaign['audience']}")
    print(f"Tone    : {campaign['tone']} | "
          f"{campaign['duration_seconds']:.0f}s | "
          f"{campaign['aspect_ratio']} "
          f"{campaign['resolution']['width']}x{campaign['resolution']['height']}")
    print(f"Scenes  : {campaign['scene_count']} | voiceover "
          f"{campaign['voiceover_word_count']}/"
          f"{campaign['voiceover_word_budget']} words | "
          f"planned in {elapsed_ms:.1f} ms")
    print()
    print(f"{'#':<3}{'Time':<14}{'Shot':<16}On-screen text")
    print("-" * 64)
    for s in campaign["scenes"]:
        span = f"{s['start_seconds']:.1f}-{s['end_seconds']:.1f}s"
        print(f"{s['index']:<3}{span:<14}"
              f"{s['title']:<16}{s['on_screen_text']}")
    print()
    print("Next step: render each scene on a GPU backend "
          "(Wan 2.2 / LTX via ComfyUI / hosted API) using backend_jobs.json.")
    print("AdFilm AI plans the film; the GPU backend renders the footage.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adfilm",
        description="Turn a product brief into a cinematic ad campaign "
                    "package for open text-to-video backends.",
    )
    parser.add_argument("--version", action="version",
                        version=f"adfilm {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", help="Plan a campaign from a brief JSON")
    p_plan.add_argument("brief", help="Path to product brief JSON")
    p_plan.add_argument("--out", default="outputs",
                        help="Output directory (default: outputs)")

    p_val = sub.add_parser("validate", help="Validate a brief JSON only")
    p_val.add_argument("brief", help="Path to product brief JSON")

    args = parser.parse_args(argv)
    try:
        brief = Brief.from_json_file(args.brief)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "validate":
        print(f"OK: '{brief.product_name}' brief is valid "
              f"({brief.tone}, {brief.duration_seconds:.0f}s, "
              f"{brief.aspect_ratio}, {len(brief.selling_points)} "
              f"selling points).")
        return 0

    start = time.perf_counter()
    campaign = plan_campaign(brief)
    paths = write_package(campaign, args.out)
    elapsed_ms = (time.perf_counter() - start) * 1000
    _print_summary(campaign, elapsed_ms)
    print()
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
