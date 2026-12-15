"""AdFilm AI planner: product brief -> timed cinematic ad campaign plan.

This is the directing / scripting layer only. It writes the hook-first
script, shot list, voiceover and on-screen text plan that a GPU
text-to-video backend (Wan 2.2, LTX via ComfyUI, or a hosted API) then
renders. It does not generate video frames itself.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

ASPECT_RESOLUTIONS = {
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "1:1": (960, 960),
    "4:5": (864, 1080),
}

TONE_PROFILES = {
    "cinematic": {
        "camera": ["slow dolly-in", "tracking shot", "crane reveal", "slow orbit"],
        "lighting": "low-key cinematic lighting, soft rim light, gentle haze",
        "lens": "35mm anamorphic, shallow depth of field",
        "music": "slow-building cinematic strings with a soft pulse",
        "grade": "teal-and-amber film grade, lifted blacks",
    },
    "energetic": {
        "camera": ["fast push-in", "whip pan", "handheld tracking", "quick orbit"],
        "lighting": "bright high-key lighting, crisp daylight, vivid colour",
        "lens": "24mm wide, deep focus, punchy contrast",
        "music": "upbeat electronic beat, 120 BPM, driving bass",
        "grade": "saturated commercial grade, clean whites",
    },
    "minimal": {
        "camera": ["locked-off tripod", "very slow dolly-in", "static top-down"],
        "lighting": "soft diffused studio light, seamless backdrop, no shadows",
        "lens": "50mm prime, tack-sharp product focus",
        "music": "sparse piano with subtle ambient texture",
        "grade": "neutral clean grade, true-to-life colour",
    },
    "luxury": {
        "camera": ["slow macro glide", "elegant orbit", "slow crane-down"],
        "lighting": "dramatic chiaroscuro, golden practicals, dark backdrop",
        "lens": "85mm portrait, creamy bokeh",
        "music": "elegant solo cello over warm pads",
        "grade": "rich warm grade, deep shadows, golden highlights",
    },
    "playful": {
        "camera": ["bouncy handheld", "snap zoom", "playful orbit", "dutch-angle push"],
        "lighting": "bright pop lighting, colourful gels, sunny daylight",
        "lens": "28mm wide, lively perspective",
        "music": "cheerful ukulele and handclaps",
        "grade": "bright pastel grade, lifted saturation",
    },
}

NEGATIVE_PROMPT = (
    "watermark, on-screen text, subtitles, distorted hands, extra fingers, "
    "morphing logo, warped product, blurry, low quality, flickering, "
    "duplicate objects, deformed faces"
)

# Average narration pace used for the voiceover word budget (~150 wpm).
WORDS_PER_SECOND = 2.5


@dataclass
class Brief:
    product_name: str
    category: str
    audience: str
    selling_points: list[str]
    tone: str = "cinematic"
    duration_seconds: float = 30.0
    aspect_ratio: str = "16:9"
    call_to_action: str = "Order yours today"
    brand_colors: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "Brief":
        if not isinstance(data, dict):
            raise ValueError("Brief must be a JSON object.")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown brief field(s): {', '.join(sorted(unknown))}")
        brief = cls(**data)
        brief.validate()
        return brief

    @classmethod
    def from_json_file(cls, path: str | Path) -> "Brief":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def validate(self) -> None:
        for name in ("product_name", "category", "audience", "call_to_action"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"Brief field '{name}' must not be empty.")
        if not isinstance(self.selling_points, list) or not self.selling_points:
            raise ValueError("Brief needs at least one selling point.")
        if len(self.selling_points) > 5:
            raise ValueError("Keep it to at most 5 selling points per ad.")
        if any(not str(p).strip() for p in self.selling_points):
            raise ValueError("Selling points must not be empty strings.")
        if self.tone not in TONE_PROFILES:
            raise ValueError(
                f"tone must be one of {sorted(TONE_PROFILES)}, got {self.tone!r}."
            )
        if self.aspect_ratio not in ASPECT_RESOLUTIONS:
            raise ValueError(
                f"aspect_ratio must be one of {sorted(ASPECT_RESOLUTIONS)}, "
                f"got {self.aspect_ratio!r}."
            )
        if not 10 <= float(self.duration_seconds) <= 90:
            raise ValueError("duration_seconds must be between 10 and 90.")


@dataclass
class Scene:
    index: int
    kind: str  # hook | problem | reveal | benefit | lifestyle | cta
    title: str
    start_seconds: float
    end_seconds: float
    visual: str
    camera: str
    lighting: str
    lens: str
    voiceover: str
    on_screen_text: str
    video_prompt: str
    negative_prompt: str
    seed: int

    @property
    def duration_seconds(self) -> float:
        return round(self.end_seconds - self.start_seconds, 2)


def _seed(*parts: str) -> int:
    """Deterministic seed so the same brief always plans the same campaign."""
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 2_147_483_647


def _allocate(weights: list[float], total: float) -> list[float]:
    """Split `total` seconds by weight, rounded to 0.5s, summing exactly."""
    raw = [total * w / sum(weights) for w in weights]
    rounded = [max(2.0, round(r * 2) / 2) for r in raw]
    diff = round(total - sum(rounded), 2)
    # Absorb rounding drift into the longest scene, keeping it >= 2s.
    i = max(range(len(rounded)), key=lambda j: rounded[j])
    if rounded[i] + diff >= 2.0:
        rounded[i] = round(rounded[i] + diff, 2)
    else:  # pragma: no cover - only for very short ads
        rounded[-1] = round(rounded[-1] + diff, 2)
    return rounded


def _shorten(text: str, max_words: int) -> str:
    words = text.rstrip(".").split()
    return " ".join(words[:max_words])


def plan_campaign(brief: Brief) -> dict:
    """Build the full campaign package (as a JSON-serialisable dict)."""
    brief.validate()
    tone = TONE_PROFILES[brief.tone]
    width, height = ASPECT_RESOLUTIONS[brief.aspect_ratio]
    product = brief.product_name.strip()
    points = [p.strip().rstrip(".") for p in brief.selling_points]

    # Hook-first structure: hook -> problem -> reveal -> one scene per
    # selling point -> lifestyle payoff -> CTA end card.
    specs: list[tuple[str, str, float, str, str, str]] = [
        (
            "hook", "The Hook", 1.0,
            f"Extreme close-up on {product} in dramatic light; a hand reaches "
            f"in and the world around it falls silent.",
            f"What if {brief.category} finally felt effortless?",
            f"{_shorten(brief.category, 2).upper()} REIMAGINED",
        ),
        (
            "problem", "The Problem", 1.4,
            f"{brief.audience} struggling with the old way — frustrated, "
            f"distracted, losing time.",
            "You know the frustration. The old way slows you down.",
            "SOUND FAMILIAR?",
        ),
        (
            "reveal", "The Reveal", 1.4,
            f"{product} revealed hero-style on a clean surface, light sweeping "
            f"across its finish as the camera pushes in.",
            f"Meet {product}. Built for {brief.audience}.",
            product.upper(),
        ),
    ]
    for i, point in enumerate(points):
        specs.append((
            "benefit", f"Benefit {i + 1}", 1.6,
            f"In-use demonstration of {product}: {point[0].lower() + point[1:]}. "
            f"Real hands, real environment, visible result.",
            f"{point}.",
            _shorten(point, 4).upper(),
        ))
    specs += [
        (
            "lifestyle", "The Payoff", 1.3,
            f"{brief.audience} enjoying the result in everyday life, relaxed "
            f"and confident, {product} naturally in frame.",
            "This is what effortless feels like.",
            "FEEL THE DIFFERENCE",
        ),
        (
            "cta", "Call to Action", 1.1,
            f"End card: {product} centred on brand background, logo space "
            f"above, gentle light sweep, hold for readability.",
            f"{product}. {brief.call_to_action}.",
            brief.call_to_action.upper(),
        ),
    ]

    durations = _allocate([s[2] for s in specs], float(brief.duration_seconds))
    scenes: list[Scene] = []
    clock = 0.0
    for i, ((kind, title, _w, visual, vo, ost), dur) in enumerate(
        zip(specs, durations), start=1
    ):
        camera = tone["camera"][(i - 1) % len(tone["camera"])]
        prompt = (
            f"Cinematic commercial film shot, {visual} Camera: {camera}. "
            f"Lighting: {tone['lighting']}. Lens: {tone['lens']}. "
            f"Colour grade: {tone['grade']}. Product: {product} "
            f"({brief.category}), identical design in every shot. "
            f"Photorealistic, smooth natural motion, "
            f"{brief.aspect_ratio} framing."
        )
        scenes.append(Scene(
            index=i, kind=kind, title=title,
            start_seconds=round(clock, 2), end_seconds=round(clock + dur, 2),
            visual=visual, camera=camera, lighting=tone["lighting"],
            lens=tone["lens"], voiceover=vo, on_screen_text=ost,
            video_prompt=prompt, negative_prompt=NEGATIVE_PROMPT,
            seed=_seed(product, kind, str(i), visual),
        ))
        clock += dur

    vo_words = sum(len(s.voiceover.split()) for s in scenes)
    budget = int(float(brief.duration_seconds) * WORDS_PER_SECOND)
    return {
        "product_name": product,
        "category": brief.category,
        "audience": brief.audience,
        "tone": brief.tone,
        "duration_seconds": float(brief.duration_seconds),
        "aspect_ratio": brief.aspect_ratio,
        "resolution": {"width": width, "height": height},
        "call_to_action": brief.call_to_action,
        "brand_colors": brief.brand_colors,
        "music_direction": tone["music"],
        "colour_grade": tone["grade"],
        "voiceover_word_count": vo_words,
        "voiceover_word_budget": budget,
        "voiceover_fits": vo_words <= budget,
        "scene_count": len(scenes),
        "scenes": [asdict(s) | {"duration_seconds": s.duration_seconds}
                   for s in scenes],
        "honesty_note": (
            "AdFilm AI is the directing/scripting layer. It plans the film; "
            "a GPU text-to-video backend (see backend job manifests) renders "
            "the actual moving footage. Storyboard frames are planning "
            "visuals, not generated video."
        ),
    }


def shot_list_markdown(campaign: dict) -> str:
    lines = [
        f"# {campaign['product_name']} — Shot List",
        "",
        f"- **Audience:** {campaign['audience']}",
        f"- **Tone:** {campaign['tone']}  |  **Duration:** "
        f"{campaign['duration_seconds']:.0f}s  |  **Aspect:** "
        f"{campaign['aspect_ratio']} "
        f"({campaign['resolution']['width']}x{campaign['resolution']['height']})",
        f"- **Music:** {campaign['music_direction']}",
        f"- **Grade:** {campaign['colour_grade']}",
        "",
        "| # | Time | Shot | Camera | On-screen text |",
        "|---|------|------|--------|----------------|",
    ]
    for s in campaign["scenes"]:
        lines.append(
            f"| {s['index']} | {s['start_seconds']:.1f}–{s['end_seconds']:.1f}s "
            f"| {s['title']}: {s['visual']} | {s['camera']}, {s['lens']} "
            f"| {s['on_screen_text']} |"
        )
    lines += ["", "## Text-to-video prompts", ""]
    for s in campaign["scenes"]:
        lines += [
            f"### Scene {s['index']} — {s['title']} (seed {s['seed']})",
            "",
            f"**Prompt:** {s['video_prompt']}",
            "",
            f"**Negative:** {s['negative_prompt']}",
            "",
        ]
    return "\n".join(lines)


def voiceover_script(campaign: dict) -> str:
    lines = [
        f"{campaign['product_name']} — Voiceover Script",
        f"Tone: {campaign['tone']} | Duration: "
        f"{campaign['duration_seconds']:.0f}s | Words: "
        f"{campaign['voiceover_word_count']}/"
        f"{campaign['voiceover_word_budget']} budget (~150 wpm)",
        "",
    ]
    for s in campaign["scenes"]:
        lines.append(
            f"[{s['start_seconds']:05.1f}s–{s['end_seconds']:05.1f}s] "
            f"({s['title']}) {s['voiceover']}"
        )
    lines += ["", f"Music: {campaign['music_direction']}"]
    return "\n".join(lines) + "\n"
