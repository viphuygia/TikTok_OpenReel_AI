import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from director_services import (  # noqa: E402
    DirectorPlanService,
    MediaIntelService,
    ProductionJobService,
    ProjectService,
    StyleService,
    resolve_safe_project_dir,
)


class DirectorServicesTests(unittest.TestCase):
    def _make_sample_project(self, root: Path, pid: str = "hue_trip_01") -> Path:
        proj = root / pid
        (proj / "02_video_tho").mkdir(parents=True, exist_ok=True)
        (proj / "04_workspace").mkdir(parents=True, exist_ok=True)
        (proj / "05_output").mkdir(parents=True, exist_ok=True)
        (proj / "project.json").write_text(json.dumps({"id": pid, "name": "Huế Tập 1"}), encoding="utf-8")
        (proj / "02_video_tho" / "clip01.mp4").write_bytes(b"mp4")
        (proj / "02_video_tho" / "day1").mkdir(exist_ok=True)
        (proj / "02_video_tho" / "day1" / "clip02.mov").write_bytes(b"mov")
        (proj / "04_workspace" / "brand_brief.json").write_text(
            json.dumps({"product_name": "Vlog Huế", "series_id": "hue_s1", "series_name": "Ký sự Huế", "is_longform": True}),
            encoding="utf-8",
        )
        return proj

    def test_resolve_safe_project_dir_blocks_traversal_and_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_sample_project(root, "valid_proj")
            resolved = resolve_safe_project_dir("valid_proj", root)
            self.assertEqual(resolved.name, "valid_proj")

            for bad in ("", ".", "..", "default", "../etc", "a/b", r"a\b", r"C:\Windows", "missing_proj"):
                with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                    resolve_safe_project_dir(bad, root)

    def test_project_service_list_and_brief(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "projects"
            repo = Path(td) / "repo"
            root.mkdir()
            repo.mkdir()
            (repo / "style_dna.json").write_text(json.dumps({"tone": "fun"}), encoding="utf-8")
            self._make_sample_project(root, "hue_trip_01")
            (root / ".hidden").mkdir()

            svc = ProjectService(projects_root=root, repo_root=repo)
            listed = svc.list_projects()
            self.assertEqual(listed["schema_version"], "1.0")
            self.assertEqual(len(listed["projects"]), 1)
            self.assertEqual(listed["projects"][0]["clip_count"], 2)
            self.assertEqual(listed["projects"][0]["series_id"], "hue_s1")

            brief = svc.get_project_brief("hue_trip_01")
            self.assertTrue(brief["style_dna_summary"]["present"])
            self.assertEqual(brief["series"]["series_name"], "Ký sự Huế")

    def test_media_intel_service_cache_hit_and_miss(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = self._make_sample_project(root, "proj_media")
            svc = MediaIntelService(projects_root=root)

            miss = svc.get_media_overview("proj_media")
            self.assertFalse(miss["cache_hit"])
            self.assertEqual(miss["scenes"], [])

            cache_payload = {
                "version": 1,
                "clips": {
                    "clip01.mp4|10|1": {
                        "clip_name": "clip01.mp4",
                        "duration_sec": 8.5,
                        "sharpness": 72.0,
                        "brightness": 120.0,
                        "is_trash": False,
                        "has_audio": True,
                        "speech_sec": 2.0,
                        "speech_segments": [{"start": 0.5, "end": 2.5, "text": "Chào mọi người"}],
                        "audio_profile_v1": {"rms_db": -18.2, "high_energy": True},
                    },
                    "clip_bad.mp4|5|1": {
                        "clip_name": "clip_bad.mp4",
                        "duration_sec": 1.0,
                        "is_trash": True,
                        "has_audio": False,
                    },
                },
            }
            (proj / "04_workspace" / "_media_intel_cache.json").write_text(json.dumps(cache_payload), encoding="utf-8")

            hit = svc.get_media_overview("proj_media", include_trash=False)
            self.assertTrue(hit["cache_hit"])
            self.assertEqual(hit["clip_count"], 1)
            self.assertEqual(hit["scenes"][0]["audio_profile_v1"]["rms_db"], -18.2)

            with_trash = svc.get_media_overview("proj_media", include_trash=True)
            self.assertEqual(with_trash["clip_count"], 2)

    def test_director_plan_validate_save_backup_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = self._make_sample_project(root, "proj_plan")
            svc = DirectorPlanService(projects_root=root)

            short_keep = proj / "04_workspace" / "director_plan.json"
            short_keep.write_text(json.dumps({"best_hook": "short_keep"}), encoding="utf-8")

            bad_clip = {"chapters": [{"title": "Intro", "clip_name": "khong_ton_tai.mp4", "narration": "Ok"}]}
            res_bad = svc.validate_director_plan("proj_plan", bad_clip)
            self.assertFalse(res_bad["valid"])
            self.assertTrue(any("khong_ton_tai.mp4" in e for e in res_bad["errors"]))

            good_v1 = {"title": "Sản phẩm tốt nhất", "chapters": [{"title": "Mở đầu", "clip_name": "clip01.mp4", "narration": "Đi chơi thôi"}]}
            res_good = svc.validate_director_plan("proj_plan", good_v1)
            self.assertTrue(res_good["valid"])
            self.assertTrue(res_good["warnings"])

            saved1 = svc.save_director_plan("proj_plan", good_v1, idempotency_key="req-001")
            self.assertTrue(saved1["saved"])
            self.assertFalse(saved1["replayed"])
            self.assertEqual(saved1["path_rel"], "04_workspace/mcp_director_plan.json")
            self.assertTrue((proj / "04_workspace" / "mcp_director_plan.json").exists())

            replay = svc.save_director_plan("proj_plan", good_v1, idempotency_key="req-001")
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["plan_id"], saved1["plan_id"])

            good_v2 = {"chapters": [{"title": "Tập mới", "clip_name": "day1/clip02.mov", "narration": "Tiếp tục"}]}
            saved2 = svc.save_director_plan("proj_plan", good_v2, idempotency_key="req-002")
            self.assertNotEqual(saved2["plan_id"], saved1["plan_id"])
            self.assertTrue((proj / "04_workspace" / "mcp_director_plan.prev.json").exists())
            self.assertEqual(json.loads(short_keep.read_text(encoding="utf-8")), {"best_hook": "short_keep"})

    def test_style_service_and_production_job_http_client(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "style_dna.json").write_text(json.dumps({"style": "genz"}), encoding="utf-8")
            caps = StyleService(repo_root=repo).list_capabilities()
            self.assertTrue(caps["style_dna_present"])
            self.assertIn("16:9", caps["aspect_ratios"])

        job_svc = ProductionJobService(base_url="http://127.0.0.1:8000")
        with patch("director_services.requests.get", return_value=SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"running": False, "pending": 0})):
            st = job_svc.get_pipeline_status()
            self.assertFalse(st["running"])


if __name__ == "__main__":
    unittest.main()
