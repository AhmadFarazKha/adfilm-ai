# AdFilm AI 🎬

**Product brief in → cinematic ad campaign package out** — hook-first ad
script, timed shot list with camera/lighting language, voiceover script,
on-screen text plan, subtitle SRT, and render-job manifests for open
text-to-video backends (**Wan 2.2**, **LTX via ComfyUI**, hosted APIs).

Pure Python standard library. **Zero runtime dependencies.**

> **Honest scope:** AdFilm AI is the *directing / scripting layer*. It plans
> the film scene by scene; a GPU text-to-video backend renders the actual
> moving footage from the job manifests it emits. The demo video in
> `outputs/` is a clearly labelled **storyboard / pipeline walkthrough** —
> it is not AI-generated video, and no moving stills are passed off as
> generated footage anywhere in this project.

![Storyboard](outputs/storyboard.png)

![CLI output](outputs/cli_output.png)

## The problem

Open text-to-video models (Wan 2.2, LTX-Video) can render beautiful shots,
but a product ad is not one prompt — it is a hook in the first 3 seconds, a
problem, a reveal, one scene per selling point, a lifestyle payoff and a
CTA end card, all timed to a voiceover that actually fits the duration,
with consistent camera/lighting language and a seed per scene. Writing
that package by hand for every product, tone and aspect ratio is slow and
error-prone. AdFilm AI generates the whole package deterministically from
a small JSON brief, in milliseconds, on any laptop — the expensive GPU
step only runs once the plan is right.

## Features

- **Hook-first structure** — Hook → Problem → Reveal → one Benefit scene
  per selling point → Lifestyle payoff → CTA end card.
- **Exact timing** — scene durations are allocated by weight, rounded to
  0.5 s, and always sum exactly to the requested ad length (10–90 s).
- **Cinematography built in** — 5 tone profiles (cinematic, energetic,
  minimal, luxury, playful), each with camera moves, lighting, lens,
  colour grade and music direction.
- **Voiceover that fits** — script word count checked against a ~150 wpm
  narration budget for the chosen duration.
- **On-screen text plan** — short, bold, upper-case hook/benefit/CTA text
  per scene (rendered as graphics in post, never baked into generation).
- **Subtitle SRT** — one cue per scene, timed to the voiceover, wrapped
  at 42 characters.
- **Backend job manifests** — one render job per scene for Wan 2.2,
  LTX through ComfyUI (API-format node graphs), and a generic hosted
  text-to-video API, each with prompt, negative prompt, deterministic
  seed, size and frame count.
- **Deterministic** — the same brief always produces the same plan and
  the same seeds, so renders are reproducible.
- **Aspect ratios** — 16:9 (1280×720), 9:16 (720×1280), 1:1 (960×960),
  4:5 (864×1080).

## Architecture

```mermaid
flowchart LR
    A[Product brief JSON] --> B[Brief validation]
    B --> C[Planner: hook-first scenes<br/>timing, camera, lighting]
    C --> D[Campaign plan JSON]
    C --> E[Shot list Markdown]
    C --> F[Voiceover script]
    C --> G[Subtitles SRT]
    C --> H[Backend job manifests]
    H --> I[Wan 2.2 GPU render]
    H --> J[LTX via ComfyUI]
    H --> K[Hosted text-to-video API]
    I --> L[ffmpeg assembly:<br/>stitch + VO + music + subs]
    J --> L
    K --> L
    L --> M[Finished ad film]
```

## Measured results (sample brief, this repo)

Run on `examples/sample_brief.json` (AuraPods Pro wireless earbuds,
cinematic, 30 s, 16:9, 3 selling points) with
`python3 scripts/run_demo.py`:

| Metric | Measured |
|---|---|
| Scenes planned | 8 (hook, problem, reveal, 3 benefits, payoff, CTA) |
| Timeline | 0.0–30.0 s, contiguous, sums exactly to 30 s |
| Voiceover | 59 words / 75-word budget (~150 wpm) — fits |
| Plan + write all 5 package files | ~3–4 ms |
| Backend jobs emitted | 24 (8 scenes × Wan 2.2 / LTX-ComfyUI / hosted API) |
| Subtitle cues | 8, one per scene |
| Unit tests | **16 passed** (`python3 -m unittest discover -s tests -v`) |
| Demo walkthrough | `outputs/adfilm_demo.mp4` — 35.0 s, 1280×720, H.264 + AAC, ~528 KB (2.5 s title + 30 s of scene cards at real scene durations + 2.5 s end card) |
| Runtime dependencies | 0 (Python 3.10+ stdlib only) |

Generated artifacts live in `outputs/`: `campaign_plan.json`,
`shot_list.md`, `voiceover_script.txt`, `subtitles.srt`,
`backend_jobs.json`, `storyboard.png`, `cli_output.png`,
`adfilm_demo.mp4`.

## Setup

### Windows (PowerShell)

```powershell
git clone https://github.com/AhmadFarazKha/adfilm-ai.git
cd adfilm-ai
# No dependencies to install. Run straight from source:
$env:PYTHONPATH = "src"
python -m adfilm plan examples\sample_brief.json --out outputs
# Optional, for the demo media script only:
pip install Pillow   # plus ffmpeg on PATH
python scripts\run_demo.py
```

### Linux / macOS

```bash
git clone https://github.com/AhmadFarazKha/adfilm-ai.git
cd adfilm-ai
PYTHONPATH=src python3 -m adfilm plan examples/sample_brief.json --out outputs
# Optional, for the demo media script only: Pillow + ffmpeg
python3 scripts/run_demo.py
```

Or install it properly (`pip install .`) and use the `adfilm` command.

## Usage

Write a brief:

```json
{
  "product_name": "AuraPods Pro",
  "category": "wireless earbuds",
  "audience": "busy commuters and remote workers",
  "selling_points": [
    "Adaptive noise cancelling that silences the city",
    "40 hours of battery with the charging case",
    "Studio-clear calls with AI voice isolation"
  ],
  "tone": "cinematic",
  "duration_seconds": 30,
  "aspect_ratio": "16:9",
  "call_to_action": "Order yours today",
  "brand_colors": ["#0B1026", "#38BDF8", "#F8FAFC"]
}
```

Then:

```bash
PYTHONPATH=src python3 -m adfilm validate examples/sample_brief.json
PYTHONPATH=src python3 -m adfilm plan examples/sample_brief.json --out outputs
```

Or from Python:

```python
from adfilm import Brief, plan_campaign

campaign = plan_campaign(Brief.from_json_file("examples/sample_brief.json"))
for scene in campaign["scenes"]:
    print(scene["index"], scene["title"], scene["video_prompt"])
```

## Rendering the actual film (backends)

`outputs/backend_jobs.json` contains one job per scene per backend:

- **Wan 2.2** (Wan-AI / Alibaba, **Apache-2.0**) — jobs target
  `Wan2.2-TI2V-5B` (runs on ~24 GB VRAM with offloading; the larger
  `Wan2.2-T2V-A14B` wants 40–80 GB or a hosted GPU). Frame counts follow
  the 4n+1 convention at 24 fps. Submit each job with the official Wan 2.2
  inference script or the Diffusers pipeline.
- **LTX-Video via ComfyUI** — LTX-Video weights by Lightricks (check the
  model card licence before commercial use); **ComfyUI is GPL-3.0**. Jobs
  are ComfyUI API-format node graphs — POST them to
  `http://127.0.0.1:8188/prompt`. LTX is comparatively light
  (~12–16 GB VRAM at 720p). Adjust the checkpoint filename and the save
  node to match your ComfyUI install.
- **Hosted API** — a generic payload shape for any hosted text-to-video
  provider; map the field names to your provider and bring your own key.
  AdFilm AI stores no keys.

Assembly: render one clip per scene, stitch in timeline order with
ffmpeg concat, lay voiceover + music underneath, and burn in or
side-load `subtitles.srt`. On-screen text should be added as motion
graphics in post — current video models still mangle rendered text,
which is why every prompt carries it in the negative prompt.

## Tests

```bash
python3 -m unittest discover -s tests -v
# Ran 16 tests ... OK
```

Stdlib `unittest` only — no pytest required. Coverage includes brief
validation, hook/CTA structure, exact timeline arithmetic, voiceover
budget, deterministic seeds, SRT formatting, backend manifest wiring
(including the ComfyUI graph), and CLI end-to-end behaviour.

## Limitations

- **It does not render video.** Without a GPU backend (local or hosted)
  you get the complete plan, not footage. That separation is deliberate:
  planning is free and instant; rendering is the expensive step.
- Script and shot language are template-driven per tone — a strong,
  consistent first draft for a director to refine, not a replacement for
  human creative judgement on a flagship brand film.
- Product consistency across generated scenes depends on the backend;
  prompts anchor the product name/design and reuse seeds, but true
  character/product lock still needs reference-image workflows
  (image-to-video) on the render side.
- Voiceover is a timed script, not synthesized audio; pair it with a TTS
  or voice actor. Music is direction text, not a generated track.
- The ComfyUI graph is a minimal, standard LTX graph; node names can
  differ between ComfyUI/LTX versions — verify against your install.

## Roadmap

- Image-to-video jobs (product hero image as first frame) for stronger
  product consistency.
- Optional LLM polish pass for voiceover lines, with the deterministic
  planner as fallback.
- Direct ComfyUI submission + polling, and an ffmpeg assembly command.
- A/B variants: multiple hooks per brief, ranked by structure.
- TTS voiceover generation aligned to the SRT timing.

## Credits & licences

- **AdFilm AI** — MIT, © 2026 Ahmad Faraz Khan.
- **Wan 2.2** — Wan-AI / Alibaba, Apache-2.0 (referenced as a render
  backend; no Wan code or weights are included here).
- **LTX-Video** — Lightricks (referenced; check model-card licence).
- **ComfyUI** — GPL-3.0 (referenced; not bundled).
- Demo media generated with Pillow and ffmpeg from AdFilm AI's own
  planning output. Sample product "AuraPods Pro" is fictional.

## Author

**Ahmad Faraz Khan** — AI Engineer.
GitHub: [@AhmadFarazKha](https://github.com/AhmadFarazKha)
