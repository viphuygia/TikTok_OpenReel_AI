import pathlib
import re
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "webapp"))

import generate_audio_assets as gaa  # noqa: E402
import longform_vlog as lf  # noqa: E402
import webapp.app as web_app  # noqa: E402


class TestVibe3Upgrade(unittest.TestCase):
    def test_all_16_vibes_have_arc_bgm_sfx_and_lottie_groups(self):
        vibes = list(lf.VIBE_EDITING_PROFILES.keys())
        self.assertEqual(len(vibes), 16)
        for v in vibes:
            self.assertIn(v, lf.VIBE_STORY_ARCS, f"Missing arc for {v}")
            self.assertIn(v, lf.VIBE_BGM_POOLS, f"Missing BGM pool for {v}")
            self.assertIn(v, lf.VIBE_SFX_PROFILES, f"Missing SFX profile for {v}")
            self.assertIn(v, lf.VIBE_LOTTIE_GROUPS, f"Missing Lottie groups for {v}")
            ids = lf.get_vibe_lottie_ids(v, limit=52)
            self.assertGreaterEqual(len(ids), 35, f"Too few Lottie IDs for {v}")
            self.assertLessEqual(len(ids), 52, f"Too many Lottie IDs for {v}")

    def test_all_curated_lottie_stems_exist_on_disk_and_in_manifest(self):
        manifest_txt = (ROOT / "remotion_studio" / "src" / "components" / "lottieStickerManifest.ts").read_text(encoding="utf-8")
        manifest_set = set(re.findall(r"[0-9a-f_]{3,}", manifest_txt.lower()))
        self.assertGreaterEqual(len(lf.CURATED_LOTTIE_STICKERS), 100)
        self.assertNotIn("1f389", lf.CURATED_LOTTIE_STICKERS.values())
        for name, stem in lf.CURATED_LOTTIE_STICKERS.items():
            p = ROOT / "assets" / "lottie_stickers" / f"{stem}.json"
            self.assertTrue(p.is_file(), f"Missing Lottie file for {name}: {p}")
            self.assertIn(stem, manifest_set, f"Stem {stem} ({name}) missing from lottieStickerManifest.ts")

    def test_all_vibe_bgm_and_sfx_files_exist_on_disk(self):
        for vibe, tracks in lf.VIBE_BGM_POOLS.items():
            for fn in tracks:
                p = ROOT / "06_assets_audio" / "bgm" / fn
                self.assertTrue(p.is_file(), f"Missing BGM for {vibe}: {p}")
        sfx_map = gaa.ensure_audio_assets(force_soft=False)
        for vibe, prof in lf.VIBE_SFX_PROFILES.items():
            for key in prof["cycle"]:
                self.assertIn(key, sfx_map, f"Missing SFX key {key} for {vibe}")
                self.assertTrue(pathlib.Path(sfx_map[key]).is_file(), f"Missing SFX file for {key}")
        for frame_k, key in lf.PHOTO_CARD_SFX.items():
            self.assertIn(key, sfx_map, f"Missing photo card SFX {key} for {frame_k}")

    def test_compute_director_beat_time_bounds(self):
        self.assertEqual(lf.compute_director_beat_time(10.0, 11.8, "amused", "TOANG!"), 10.0)
        t_punch = lf.compute_director_beat_time(10.0, 14.0, "surprised", "Ủa alo?")
        self.assertGreater(t_punch, 10.0)
        self.assertLessEqual(t_punch, 13.15)
        t_calm = lf.compute_director_beat_time(20.0, 23.0, "neutral", "")
        self.assertGreaterEqual(t_calm, 20.0)
        self.assertLess(t_calm, 22.5)

    def test_resolve_photo_card_time_exif_match_and_fallback(self):
        import datetime as dt
        t0 = dt.datetime(2026, 12, 18, 15, 30).timestamp()
        plan = {"segments": [{"timeline_start": 20.0, "timeline_end": 26.0, "recorded_ts": t0}]}
        # Within 30 min -> snaps near segment midpoint (~21.5s)
        pc_match = {"timing_mode": "auto", "duration_sec": 3.0, "captured_at": "2026-12-18 15:35"}
        got = lf.resolve_photo_card_time(pc_match, 0, 1, [], 5.0, 100.0, 8.0, 94.0, [], plan=plan)
        self.assertAlmostEqual(got, 21.5, delta=1.0)
        # Missing/distant EXIF -> cleanly falls back to even spread (~51s)
        pc_far = {"timing_mode": "auto", "duration_sec": 3.0, "captured_at": "2025-01-01 08:00"}
        got_fb = lf.resolve_photo_card_time(pc_far, 0, 1, [], 5.0, 100.0, 8.0, 94.0, [], plan=plan)
        self.assertAlmostEqual(got_fb, 51.0, delta=1.0)

    def test_tab8_raw_images_listing_is_fast_and_lazy(self):
        proj_root = ROOT / "projects" / "2026_yep_opswat"
        if not (proj_root / "02_video_tho").is_dir():
            self.skipTest("Sample project not present")
        st = time.perf_counter()
        items = web_app._list_project_source_images(proj_root)
        elapsed = time.perf_counter() - st
        self.assertLess(elapsed, 1.5, f"Listing images too slow: {elapsed:.2f}s (eager HEIC conversion?)")
        self.assertGreater(len(items), 0)

    def test_end_to_end_wiring_for_sfx_mood_recorded_ts_captured_at_and_bgm_pool(self):
        norm = web_app._normalize_photo_cards([
            {"id": "p1", "filename": "a.jpg", "captured_at": "2026-12-18 15:35", "frame_style": "polaroid"}
        ])
        self.assertEqual(norm[0]["captured_at"], "2026-12-18 15:35")
        lf_src = (ROOT / "scripts" / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('blk_clean["sfx_mood"] = _blk_sfx_mood', lf_src)
        self.assertIn('"sfx_mood": str(blk.get("sfx_mood") or "")', lf_src)
        self.assertIn('"recorded_ts": float(c.get("recorded_ts") or 0.0)', lf_src)
        self.assertIn("PHOTO_CARD_SFX.get(", lf_src)
        self.assertIn("get_vibe_bgm_pool(", lf_src)


if __name__ == "__main__":
    unittest.main()
