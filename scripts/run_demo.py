#!/usr/bin/env python3
"""Run the AdFilm AI pipeline on the sample brief and build demo media.

Outputs (in outputs/): campaign package files, storyboard.png,
cli_output.png (real CLI text rendered as an image) and adfilm_demo.mp4.

HONESTY: the MP4 is a storyboard / pipeline walkthrough built from
planning cards with ffmpeg. It is NOT AI-generated video. A GPU
text-to-video backend (Wan 2.2, LTX via ComfyUI, hosted API) renders
the actual film from backend_jobs.json.

Demo-only dependencies: Pillow + ffmpeg. The adfilm package itself is
pure Python stdlib with zero runtime dependencies.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adfilm.cli import write_package  # noqa: E402
from adfilm.planner import Brief, plan_campaign  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

BG = (11, 16, 38)
CARD = (20, 28, 58)
ACCENT = (56, 189, 248)
TEXT = (248, 250, 252)
MUTED = (148, 163, 184)
LABEL = "Storyboard / pipeline demo - a GPU backend (Wan 2.2 / LTX) renders the final film"

_FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"),
              Path("C:/Windows/Fonts")]


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    names = (["DejaVuSansMono-Bold.ttf"] if mono and bold else
             ["DejaVuSansMono.ttf"] if mono else
             ["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"])
    for directory in _FONT_DIRS:
        for name in names:
            path = directory / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()  # type: ignore[return-value]


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def draw_wrapped(draw, text, xy, fnt, fill, max_width, line_gap=6, max_lines=None):
    x, y = xy
    lines = wrap(draw, text, fnt, max_width)
    if max_lines:
        lines = lines[:max_lines]
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + line_gap
    return y


def gradient(size, top=BG, bottom=(4, 7, 20)) -> Image.Image:
    img = Image.new("RGB", size, top)
    draw = ImageDraw.Draw(img)
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        draw.line([(0, y), (size[0], y)],
                  fill=tuple(int(top[i] + (bottom[i] - top[i]) * t)
                             for i in range(3)))
    return img


def storyboard_png(campaign: dict, path: Path) -> None:
    scenes = campaign["scenes"]
    cols = 4
    rows = (len(scenes) + cols - 1) // cols
    card_w, card_h, gap, header, footer = 380, 300, 18, 120, 56
    width = cols * card_w + (cols + 1) * gap
    height = header + rows * card_h + (rows + 1) * gap + footer
    img = gradient((width, height))
    draw = ImageDraw.Draw(img)
    draw.text((gap, 24), f"AdFilm AI - {campaign['product_name']} storyboard",
              font=font(34, bold=True), fill=TEXT)
    draw.text((gap, 72),
              f"{campaign['tone']} | {campaign['duration_seconds']:.0f}s | "
              f"{campaign['aspect_ratio']} | {campaign['scene_count']} scenes | "
              f"audience: {campaign['audience']}",
              font=font(19), fill=MUTED)
    for i, s in enumerate(scenes):
        x = gap + (i % cols) * (card_w + gap)
        y = header + gap + (i // cols) * (card_h + gap)
        draw.rounded_rectangle([x, y, x + card_w, y + card_h], 14,
                               fill=CARD, outline=ACCENT, width=2)
        draw.text((x + 16, y + 14),
                  f"SCENE {s['index']} - {s['kind'].upper()}",
                  font=font(17, bold=True), fill=ACCENT)
        draw.text((x + card_w - 118, y + 14),
                  f"{s['start_seconds']:.1f}-{s['end_seconds']:.1f}s",
                  font=font(17), fill=MUTED)
        draw.text((x + 16, y + 44), s["title"], font=font(24, bold=True),
                  fill=TEXT)
        yy = draw_wrapped(draw, s["visual"], (x + 16, y + 84), font(16),
                          TEXT, card_w - 32, max_lines=4)
        yy = draw_wrapped(draw, f"Camera: {s['camera']}", (x + 16, yy + 4),
                          font(15), MUTED, card_w - 32, max_lines=2)
        draw.rounded_rectangle([x + 16, y + card_h - 46,
                                x + card_w - 16, y + card_h - 14], 8,
                               fill=ACCENT)
        ost = s["on_screen_text"]
        size = 16
        while size > 10 and draw.textlength(
                ost, font=font(size, bold=True)) > card_w - 48:
            size -= 1
        tw = draw.textlength(ost, font=font(size, bold=True))
        draw.text((x + (card_w - tw) / 2, y + card_h - 40), ost,
                  font=font(size, bold=True), fill=BG)
    draw.text((gap, height - footer + 14), LABEL, font=font(18, bold=True),
              fill=ACCENT)
    img.save(path)


def cli_png(brief_path: Path, out_dir: Path, path: Path) -> str:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run(
        [sys.executable, "-m", "adfilm", "plan", str(brief_path),
         "--out", str(out_dir)],
        capture_output=True, text=True, env=env, check=True, cwd=ROOT,
    )
    # Show repo-relative paths so the screenshot reads cleanly anywhere.
    text = result.stdout.replace(str(ROOT) + "/", "").replace(
        str(out_dir), "outputs")
    lines = text.rstrip("\n").splitlines()
    fnt = font(19, mono=True)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    width = int(max(probe.textlength(line, font=fnt) for line in lines)) + 56
    height = len(lines) * 27 + 96
    img = gradient((width, height), top=(15, 23, 42), bottom=(2, 6, 23))
    draw = ImageDraw.Draw(img)
    for i, colour in enumerate([(248, 113, 113), (250, 204, 21),
                                (74, 222, 128)]):
        draw.ellipse([24 + i * 30, 20, 40 + i * 30, 36], fill=colour)
    draw.text((130, 17), "adfilm plan examples/sample_brief.json",
              font=font(17, mono=True), fill=MUTED)
    y = 60
    for line in lines:
        colour = ACCENT if line.startswith("AdFilm") else TEXT
        draw.text((28, y), line, font=fnt, fill=colour)
        y += 27
    img.save(path)
    return text


def scene_frame(campaign: dict, scene: dict | None, path: Path) -> None:
    img = gradient((1280, 720))
    draw = ImageDraw.Draw(img)
    draw.ellipse([980, -220, 1420, 220], outline=(30, 58, 95), width=3)
    draw.ellipse([1040, -160, 1360, 160], outline=(30, 58, 95), width=2)
    if scene is None:  # title / end card
        draw.text((80, 240), "AdFilm AI", font=font(84, bold=True), fill=TEXT)
        draw_wrapped(
            draw,
            f"{campaign['product_name']} - {campaign['duration_seconds']:.0f}s "
            f"{campaign['tone']} ad campaign, planned scene by scene for "
            f"Wan 2.2 / LTX text-to-video backends.",
            (80, 350), font(30), MUTED, 1040)
    else:
        draw.text((80, 56),
                  f"SCENE {scene['index']}/{campaign['scene_count']} - "
                  f"{scene['kind'].upper()}   "
                  f"{scene['start_seconds']:.1f}-{scene['end_seconds']:.1f}s",
                  font=font(26, bold=True), fill=ACCENT)
        draw.text((80, 104), scene["title"], font=font(56, bold=True),
                  fill=TEXT)
        y = draw_wrapped(draw, scene["visual"], (80, 196), font(30), TEXT,
                         1080, line_gap=10)
        y = draw_wrapped(draw, f"Camera: {scene['camera']} | {scene['lens']}",
                         (80, y + 18), font(24), MUTED, 1080)
        y = draw_wrapped(draw, f"Lighting: {scene['lighting']}",
                         (80, y + 6), font(24), MUTED, 1080)
        y = draw_wrapped(draw, f'Voiceover: "{scene["voiceover"]}"',
                         (80, y + 22), font(26), TEXT, 1080)
        draw.rounded_rectangle([80, 560, 80 + 24 +
                                draw.textlength(scene["on_screen_text"],
                                                font=font(26, bold=True)),
                                612], 10, fill=ACCENT)
        draw.text((92, 572), scene["on_screen_text"],
                  font=font(26, bold=True), fill=BG)
    draw.rectangle([0, 656, 1280, 720], fill=(2, 6, 23))
    draw.text((80, 676), LABEL, font=font(21, bold=True), fill=ACCENT)
    img.save(path)


def demo_mp4(campaign: dict, path: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        frames: list[tuple[Path, float]] = []
        title = tmpdir / "frame_title.png"
        scene_frame(campaign, None, title)
        frames.append((title, 2.5))
        for scene in campaign["scenes"]:
            frame = tmpdir / f"frame_{scene['index']:02d}.png"
            scene_frame(campaign, scene, frame)
            frames.append((frame, scene["duration_seconds"]))
        frames.append((title, 2.5))
        listing = tmpdir / "frames.txt"
        listing.write_text(
            "".join(f"file '{f}'\nduration {d}\n" for f, d in frames)
            + f"file '{frames[-1][0]}'\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
             "-vf", "fps=24,format=yuv420p", "-c:v", "libx264",
             "-preset", "medium", "-crf", "20", "-c:a", "aac",
             "-t", str(sum(d for _f, d in frames)), str(path)],
            check=True, capture_output=True, text=True,
        )


def main() -> int:
    brief_path = ROOT / "examples" / "sample_brief.json"
    out_dir = ROOT / "outputs"
    brief = Brief.from_json_file(brief_path)

    start = time.perf_counter()
    campaign = plan_campaign(brief)
    paths = write_package(campaign, out_dir)
    plan_ms = (time.perf_counter() - start) * 1000

    storyboard_png(campaign, out_dir / "storyboard.png")
    cli_text = cli_png(brief_path, out_dir, out_dir / "cli_output.png")
    demo_mp4(campaign, out_dir / "adfilm_demo.mp4")

    print(cli_text)
    print(f"plan+write: {plan_ms:.1f} ms | scenes: {campaign['scene_count']} "
          f"| voiceover {campaign['voiceover_word_count']}/"
          f"{campaign['voiceover_word_budget']} words")
    for path in [*paths, out_dir / "storyboard.png",
                 out_dir / "cli_output.png", out_dir / "adfilm_demo.mp4"]:
        print(f"  {path.relative_to(ROOT)}  ({path.stat().st_size:,} bytes)")
    print(json.dumps({"scene_count": campaign["scene_count"],
                      "plan_ms": round(plan_ms, 1)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
