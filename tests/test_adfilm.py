"""Stdlib unittest suite: python3 -m unittest discover -s tests -v"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from adfilm.backends import build_manifests  # noqa: E402
from adfilm.cli import OUTPUT_FILES, main, write_package  # noqa: E402
from adfilm.planner import Brief, plan_campaign  # noqa: E402
from adfilm.subtitles import build_srt, srt_timestamp  # noqa: E402

SAMPLE = {
    "product_name": "AuraPods Pro",
    "category": "wireless earbuds",
    "audience": "busy commuters",
    "selling_points": ["Adaptive noise cancelling", "40 hours of battery"],
    "tone": "cinematic",
    "duration_seconds": 30,
    "aspect_ratio": "16:9",
    "call_to_action": "Order yours today",
}


def campaign(**overrides):
    return plan_campaign(Brief.from_dict({**SAMPLE, **overrides}))


class BriefValidationTests(unittest.TestCase):
    def test_valid_brief_plans(self):
        self.assertEqual(campaign()["product_name"], "AuraPods Pro")

    def test_rejects_bad_tone_aspect_duration_and_points(self):
        for bad in ({"tone": "spooky"}, {"aspect_ratio": "3:2"},
                    {"duration_seconds": 5}, {"duration_seconds": 120},
                    {"selling_points": []},
                    {"selling_points": ["x"] * 6},
                    {"product_name": "  "}, {"unknown_field": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                Brief.from_dict({**SAMPLE, **bad})


class PlannerTests(unittest.TestCase):
    def test_hook_first_cta_last_and_benefit_per_point(self):
        kinds = [s["kind"] for s in campaign()["scenes"]]
        self.assertEqual(kinds[0], "hook")
        self.assertEqual(kinds[-1], "cta")
        self.assertEqual(kinds.count("benefit"), 2)

    def test_timeline_is_contiguous_and_sums_to_duration(self):
        scenes = campaign(duration_seconds=45)["scenes"]
        self.assertEqual(scenes[0]["start_seconds"], 0.0)
        for prev, nxt in zip(scenes, scenes[1:]):
            self.assertEqual(prev["end_seconds"], nxt["start_seconds"])
        self.assertAlmostEqual(scenes[-1]["end_seconds"], 45.0)
        self.assertTrue(all(s["duration_seconds"] >= 2.0 for s in scenes))

    def test_every_scene_has_prompt_camera_and_text(self):
        for s in campaign()["scenes"]:
            self.assertIn("AuraPods Pro", s["video_prompt"] + s["visual"])
            self.assertTrue(s["camera"] and s["lighting"] and s["lens"])
            self.assertTrue(s["on_screen_text"].isupper())
            self.assertIn("watermark", s["negative_prompt"])

    def test_voiceover_fits_word_budget(self):
        c = campaign()
        self.assertTrue(c["voiceover_fits"])
        self.assertLessEqual(c["voiceover_word_count"],
                             c["voiceover_word_budget"])

    def test_deterministic_seeds(self):
        a = [s["seed"] for s in campaign()["scenes"]]
        b = [s["seed"] for s in campaign()["scenes"]]
        self.assertEqual(a, b)
        self.assertEqual(len(set(a)), len(a))

    def test_aspect_resolution_mapping(self):
        c = campaign(aspect_ratio="9:16")
        self.assertEqual(c["resolution"], {"width": 720, "height": 1280})


class SubtitleTests(unittest.TestCase):
    def test_srt_timestamp_format(self):
        self.assertEqual(srt_timestamp(0), "00:00:00,000")
        self.assertEqual(srt_timestamp(61.5), "00:01:01,500")
        self.assertEqual(srt_timestamp(3600), "01:00:00,000")

    def test_srt_one_cue_per_scene_in_order(self):
        c = campaign()
        srt = build_srt(c)
        self.assertEqual(srt.count("-->"), c["scene_count"])
        self.assertIn("00:00:00,000 -->", srt)
        self.assertTrue(all(len(line) <= 42
                            for line in srt.splitlines()
                            if "-->" not in line and not line.isdigit()))


class BackendTests(unittest.TestCase):
    def test_manifests_cover_every_scene_for_each_backend(self):
        c = campaign()
        manifests = build_manifests(c)
        self.assertEqual(set(manifests["backends"]),
                         {"wan22", "ltx_comfyui", "hosted_api"})
        for backend in manifests["backends"].values():
            self.assertEqual(len(backend["jobs"]), c["scene_count"])
            self.assertTrue(backend["notes"]["license"])

    def test_wan_jobs_have_valid_frame_counts_and_size(self):
        jobs = build_manifests(campaign())["backends"]["wan22"]["jobs"]
        for job in jobs:
            self.assertEqual(job["size"], "1280*720")
            self.assertEqual((job["frame_num"] - 1) % 4, 0)
            self.assertTrue(job["prompt"] and job["seed"])

    def test_comfyui_graph_is_wired(self):
        job = build_manifests(campaign())["backends"]["ltx_comfyui"]["jobs"][0]
        graph = job["prompt_graph"]
        self.assertEqual(graph["5"]["class_type"], "KSampler")
        self.assertEqual(graph["5"]["inputs"]["positive"], ["2", 0])
        self.assertIn("8188", job["submit_to"])


class CliTests(unittest.TestCase):
    def test_write_package_writes_all_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(campaign(), tmp)
            self.assertEqual([p.name for p in paths], list(OUTPUT_FILES))
            plan = json.loads((Path(tmp) / "campaign_plan.json")
                              .read_text(encoding="utf-8"))
            self.assertEqual(plan["scene_count"], len(plan["scenes"]))

    def test_cli_plan_and_validate_exit_zero(self):
        root = Path(__file__).resolve().parents[1]
        brief = str(root / "examples" / "sample_brief.json")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["validate", brief]), 0)
            self.assertEqual(main(["plan", brief, "--out", tmp]), 0)
            self.assertTrue((Path(tmp) / "subtitles.srt").exists())

    def test_cli_rejects_missing_brief(self):
        self.assertEqual(main(["plan", "/nonexistent/brief.json"]), 2)


if __name__ == "__main__":
    unittest.main()
