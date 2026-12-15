"""Render-job manifests for open / hosted text-to-video backends.

AdFilm AI never renders frames. These manifests are the hand-off contract:
one job per scene, with prompt, seed, size and timing, ready to submit to
Wan 2.2, LTX through ComfyUI, or a hosted text-to-video API. A GPU (local
or hosted) does the actual film rendering.
"""
from __future__ import annotations

FPS = 24

BACKEND_NOTES = {
    "wan22": {
        "model": "Wan2.2-TI2V-5B (or Wan2.2-T2V-A14B for higher quality)",
        "license": "Apache-2.0 (Wan-AI / Alibaba)",
        "hardware": "TI2V-5B runs on ~24 GB VRAM with offloading; "
                    "A14B wants 40-80 GB or a hosted GPU.",
        "notes": "Submit each job with the official Wan 2.2 inference "
                 "script / Diffusers pipeline; stitch scenes with ffmpeg.",
    },
    "ltx_comfyui": {
        "model": "LTX-Video (Lightricks) via ComfyUI",
        "license": "LTX-Video open weights licence (check model card); "
                   "ComfyUI is GPL-3.0",
        "hardware": "LTX is comparatively light: ~12-16 GB VRAM at 720p.",
        "notes": "Jobs are ComfyUI API-format node graphs; POST them to "
                 "http://127.0.0.1:8188/prompt on your ComfyUI instance.",
    },
    "hosted_api": {
        "model": "Any hosted text-to-video API (bring your own key)",
        "license": "Per provider terms",
        "hardware": "None locally; you pay per generated second.",
        "notes": "Generic payload shape — map field names to your "
                 "provider's API. No keys are stored by AdFilm AI.",
    },
}


def _frames(scene: dict) -> int:
    # Wan/LTX prefer frame counts of the form 4n+1.
    n = max(9, round(scene["duration_seconds"] * FPS))
    return n + ((1 - n) % 4)


def wan22_jobs(campaign: dict) -> list[dict]:
    w, h = campaign["resolution"]["width"], campaign["resolution"]["height"]
    return [{
        "job_id": f"scene-{s['index']:02d}-{s['kind']}",
        "backend": "wan22",
        "model": "Wan2.2-TI2V-5B",
        "task": "ti2v-5B",
        "prompt": s["video_prompt"],
        "negative_prompt": s["negative_prompt"],
        "size": f"{w}*{h}",
        "frame_num": _frames(s),
        "fps": FPS,
        "sample_steps": 30,
        "sample_guide_scale": 5.0,
        "seed": s["seed"],
        "output_file": f"scene_{s['index']:02d}.mp4",
        "timeline": {"start_seconds": s["start_seconds"],
                     "end_seconds": s["end_seconds"]},
    } for s in campaign["scenes"]]


def ltx_comfyui_jobs(campaign: dict) -> list[dict]:
    w, h = campaign["resolution"]["width"], campaign["resolution"]["height"]
    jobs = []
    for s in campaign["scenes"]:
        # Minimal ComfyUI API-format graph: checkpoint -> positive/negative
        # conditioning -> latent -> sampler -> decode -> save video.
        graph = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": "ltx-video.safetensors"}},
            "2": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": s["video_prompt"], "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": s["negative_prompt"], "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLTXVLatentVideo",
                  "inputs": {"width": w, "height": h,
                             "length": _frames(s), "batch_size": 1}},
            "5": {"class_type": "KSampler",
                  "inputs": {"seed": s["seed"], "steps": 30, "cfg": 3.0,
                             "sampler_name": "euler", "scheduler": "simple",
                             "denoise": 1.0, "model": ["1", 0],
                             "positive": ["2", 0], "negative": ["3", 0],
                             "latent_image": ["4", 0]}},
            "6": {"class_type": "VAEDecode",
                  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveAnimatedWEBP",
                  "inputs": {"images": ["6", 0], "fps": FPS,
                             "filename_prefix": f"scene_{s['index']:02d}"}},
        }
        jobs.append({
            "job_id": f"scene-{s['index']:02d}-{s['kind']}",
            "backend": "ltx_comfyui",
            "submit_to": "POST http://127.0.0.1:8188/prompt",
            "prompt_graph": graph,
            "timeline": {"start_seconds": s["start_seconds"],
                         "end_seconds": s["end_seconds"]},
        })
    return jobs


def hosted_api_jobs(campaign: dict) -> list[dict]:
    return [{
        "job_id": f"scene-{s['index']:02d}-{s['kind']}",
        "backend": "hosted_api",
        "endpoint": "https://YOUR-PROVIDER.example/v1/text-to-video",
        "method": "POST",
        "payload": {
            "prompt": s["video_prompt"],
            "negative_prompt": s["negative_prompt"],
            "duration_seconds": s["duration_seconds"],
            "aspect_ratio": campaign["aspect_ratio"],
            "seed": s["seed"],
        },
        "timeline": {"start_seconds": s["start_seconds"],
                     "end_seconds": s["end_seconds"]},
    } for s in campaign["scenes"]]


BUILDERS = {
    "wan22": wan22_jobs,
    "ltx_comfyui": ltx_comfyui_jobs,
    "hosted_api": hosted_api_jobs,
}


def build_manifests(campaign: dict) -> dict:
    """All backend manifests plus honest hardware/licence notes."""
    return {
        "product_name": campaign["product_name"],
        "scene_count": campaign["scene_count"],
        "assembly": (
            "Render one clip per scene on your chosen backend, then stitch "
            "in timeline order (ffmpeg concat), lay the voiceover + music "
            "underneath, and burn or side-load subtitles.srt."
        ),
        "backends": {
            name: {"notes": BACKEND_NOTES[name], "jobs": builder(campaign)}
            for name, builder in BUILDERS.items()
        },
    }
