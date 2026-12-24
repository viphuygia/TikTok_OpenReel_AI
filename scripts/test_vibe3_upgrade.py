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

    def test_photo_card_auto_frame_and_aspect_normalization(self):
        norm = web_app._normalize_photo_cards([
            {"id": "p1", "filename": "a.jpg", "aspect": 0.5625, "frame_style": "auto"},
            {"id": "p2", "filename": "b.jpg", "aspect": 99.0},
        ])
        self.assertEqual(norm[0]["frame_style"], "auto")
        self.assertAlmostEqual(norm[0]["aspect"], 0.5625, places=4)
        self.assertEqual(norm[1]["frame_style"], "auto")
        self.assertEqual(norm[1]["aspect"], 0.0)
        # Explicit style stays untouched
        self.assertEqual(lf.resolve_photo_card_frame({"frame_style": "wanted_card"}, 0, "pov_comedy"), "wanted_card")
        # Auto mode is deterministic and avoids consecutive repeats
        f0 = lf.resolve_photo_card_frame({"id": "1", "filename": "1.jpg", "frame_style": "auto"}, 0, "pov_comedy", "", 0.65, "seed")
        f1 = lf.resolve_photo_card_frame({"id": "1", "filename": "1.jpg", "frame_style": "auto"}, 0, "pov_comedy", f0, 0.65, "seed")
        self.assertIn(f0, lf.PHOTO_CARD_FRAMES)
        self.assertIn(f1, lf.PHOTO_CARD_FRAMES)
        self.assertNotEqual(f0, f1)
        self.assertEqual(f0, lf.resolve_photo_card_frame({"id": "1", "filename": "1.jpg", "frame_style": "auto"}, 0, "pov_comedy", "", 0.65, "seed"))

    def test_speaker_turn_side_blocked_allows_right_side_during_chapter_card(self):
        plan = {"target_duration_sec": 60.0, "main_window": [0.0, 60.0]}
        side_blk = [(5.5, 8.3, "left")]
        tw_short = lf._speaker_turn_sticker_windows(plan, [(6.0, 8.0, 0), (8.0, 10.5, 1)], [], side_blocked=side_blk)
        self.assertEqual(tw_short.get(0, []), [])
        self.assertTrue(tw_short.get(1), "Right-side speaker should still appear during left-anchored Chapter Card")
        tw_shift = lf._speaker_turn_sticker_windows(plan, [(6.0, 11.5, 0)], [], side_blocked=side_blk)
        self.assertTrue(tw_shift.get(0) and tw_shift[0][0][0] >= 8.4, "Opening left turn extending past card should shift, not vanish")

    def test_nonstop_pacing_bumped(self):
        prof = lf.PACING_PRESET_OVERRIDES["nonstop"]
        self.assertEqual(prof["blocks_per_chap"], 14)
        self.assertAlmostEqual(prof["word_multiplier"], 4.0)

    def test_fill_photo_card_aspects_and_cue_version(self):
        import tempfile
        from pathlib import Path as _P
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            p = _P(td) / "portrait.jpg"
            Image.new("RGB", (600, 900), (10, 20, 30)).save(p)
            filled = web_app._fill_photo_card_aspects([{"id": "x1", "filename": "portrait.jpg", "aspect": 0.0}], _P(td))
            self.assertAlmostEqual(filled[0]["aspect"], 600 / 900, places=3)
        app_src = (ROOT / "scripts" / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 48', app_src)

    def test_overlay_anti_clutter_wiring(self):
        lf_src = (ROOT / "scripts" / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("_dir_busy", lf_src)
        self.assertIn("[*card_blocked, *speaker_busy, *_dir_busy]", lf_src)
        self.assertIn("not _placed_this_cue", lf_src)
        self.assertIn("Auto-flip photo card to the opposite corner", lf_src)

    def test_skip_ranges_merge_filter_and_subtract(self):
        import source_audio as sa
        self.assertEqual(sa.merge_ranges([[5, 9], [7, 12], [1, 3]]), [[1.0, 3.0], [5.0, 12.0]])
        entry = {
            "speech_segments": [
                {"start": 1.0, "end": 3.0, "text": "giữ"},
                {"start": 8.0, "end": 11.0, "text": "bỏ"},
                {"start": 14.0, "end": 17.0, "text": "giữ 2"},
            ]
        }
        filtered = sa.filter_intel(entry, {"skip_ranges": [[9.0, 12.0]]})
        self.assertEqual([s["text"] for s in filtered["speech_segments"]], ["giữ", "giữ 2"])
        # Subtract middle, start, end, and drop sub-1.0s slivers
        self.assertEqual(lf._subtract_skip_ranges(0.0, 20.0, [[8.0, 12.0]]), [(0.0, 8.0), (12.0, 20.0)])
        self.assertEqual(lf._subtract_skip_ranges(0.0, 10.0, [[0.0, 2.0], [9.4, 10.0]], min_piece=1.0), [(2.0, 9.4)])
        self.assertEqual(lf._subtract_skip_ranges(0.0, 5.0, [[0.0, 4.5]], min_piece=1.0), [])

    def test_confetti_1f389_excluded_everywhere(self):
        self.assertNotIn("1f389", lf.CURATED_LOTTIE_STICKERS)
        self.assertFalse(any("1f389" in row[0] for row in lf._BUILTIN_REACTION_SEEDS))
        for new_f in ("ig_story", "ticket_pass", "magazine_quote", "dual_collage"):
            self.assertIn(new_f, lf.PHOTO_CARD_FRAMES)
            self.assertIn(new_f, lf.PHOTO_CARD_SFX)
        tsx_ov = (ROOT / "remotion_studio" / "src" / "templates" / "vlog" / "VlogStickerOverlay.tsx").read_text(encoding="utf-8")
        for new_f in ("ig_story", "ticket_pass", "magazine_quote", "dual_collage"):
            self.assertIn(f"frameKind === '{new_f}'", tsx_ov)

    def test_best_photos_mediapipe_microburst_and_opening_fixes(self):
        import best_photos as bp
        self.assertTrue(callable(bp._analyze_face_expression))
        bp_src = (ROOT / "scripts" / "best_photos.py").read_text(encoding="utf-8")
        self.assertIn("burst_r = max(3, min(8", bp_src)
        lf_src = (ROOT / "scripts" / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("SAU phần Hook/Intro 0-6s, KHÔNG đặt vào `overview_hook`", lf_src)
        self.assertIn("if t_ch_idx == 0:", lf_src)
        self.assertNotIn("pcm_1d, _ = _normalize_sentence_tempo_pcm", lf_src)
        import numpy as _np
        out_pcm = lf._normalize_sentence_tempo_pcm(_np.zeros(24000, dtype=_np.float32), 24000, "Một câu test ngắn gọn", target_wps=5.25)
        self.assertEqual(out_pcm.ndim, 1)
        html_src = (ROOT / "scripts" / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("setBpQuickPreset('best')", html_src)
        self.assertIn("importProjectPhotoCardFromRaw('05_output/best_photos/'", html_src)

    def test_scene_grounding_and_idiom_translation_prompts(self):
        lf_src = (ROOT / "scripts" / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("frames_per_chap = 6 if", lf_src)
        self.assertIn("CHỐT CHẶN VẬT THỂ & ĐỒ ĂN", lf_src)
        self.assertIn("KHÓA TÊN NHÂN VẬT", lf_src)
        self.assertIn("BÁM SÁT ĐỔI BỐI CẢNH", lf_src)
        sd_src = (ROOT / "scripts" / "style_dna.py").read_text(encoding="utf-8")
        self.assertIn("Translate idioms, slang, and jokes by MEANING", sd_src)

    def test_hook_formulas_emotion_range_and_fast_intro(self):
        self.assertEqual(len(lf.HOOK_FORMULAS), 4)
        self.assertEqual(len(lf.POV_ANGLES), 4)
        k1, _ = lf.pick_hook_formula("pov_comedy", "proj_a")
        k2, _ = lf.pick_hook_formula("pov_comedy", "proj_a")
        self.assertEqual(k1, k2)
        seen = {lf.pick_hook_formula("pov_comedy", f"s_{i}")[0] for i in range(16)}
        self.assertGreaterEqual(len(seen), 3)
        p_seen = {lf.pick_pov_angle("pov_comedy", f"p_{i}")[0] for i in range(16)}
        self.assertGreaterEqual(len(p_seen), 3)
        drops = lf._compute_punchline_bgm_drops(
            [{"at_sec": 20.0, "emotion": "surprised"}, {"at_sec": 42.0, "emotion": "dramatic"}, {"at_sec": 70.0, "sfx_mood": "vine_boom"}],
            [], 100.0, content_vibe="pov_comedy",
        )
        self.assertEqual(len(drops), 3)
        self.assertEqual(lf._compute_punchline_bgm_drops([{"at_sec": 20.0, "emotion": "surprised"}], [], 100.0, content_vibe="cinematic_deep"), [])
        lf_src = (ROOT / "scripts" / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('"magazine_photo", "kinetic_slam", "tabloid_stamp"', lf_src)
        self.assertIn("OPEN LOOP", lf_src)
        self.assertIn('"surprised": (0.98, 6.0)', lf_src)
        intro_src = (ROOT / "remotion_studio" / "src" / "templates" / "vlog" / "VlogIntro.tsx").read_text(encoding="utf-8")
        for l_name in ("kinetic_slam", "magazine_photo", "tabloid_stamp"):
            self.assertIn(f"effLayout === '{l_name}'", intro_src)
        # Ensure _intro_layout hashes script identity (not time.time_ns()) so 16:9 & 9:16 stay identical
        self.assertIn("_il_key = f\"{chapter_script.get('video_title')", lf_src)
        self.assertNotIn("_intro_pool[time.time_ns()", lf_src)
        # Explicit color palette still respected; rotate=True returns a valid harmonized pair
        self.assertEqual(lf.resolve_duo_color_palette("amber_coral", "pov_comedy", rotate=True), lf.DUO_COLOR_PALETTES["amber_coral"])
        self.assertIn(lf.resolve_duo_color_palette("auto", "pov_comedy", rotate=True), lf.DUO_COLOR_PALETTES.values())

    def test_new_speaker_badge_styles_wired(self):
        for s in ("voice_island", "discord_ring", "cutout_pop_card", "auto_mix"):
            self.assertIn(s, lf.SPEAKER_BADGE_STYLES)
            self.assertIn(s, lf.TURN_BASED_SPEAKER_BADGE_STYLES)
        tsx_src = (ROOT / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSpeakerBadge.tsx").read_text(encoding="utf-8")
        for s in ("voice_island", "discord_ring", "cutout_pop_card"):
            self.assertIn(f"badgeStyle === '{s}'", tsx_src)
        html_src = (ROOT / "scripts" / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        for s in ("voice_island", "discord_ring", "cutout_pop_card", "auto_mix", "speaker_pop_moments"):
            self.assertIn(f'value="{s}"', html_src)
        for old_s in ('value="arrow_handdrawn"', 'value="comic_dots"', 'value="peek_edge"'):
            self.assertNotIn(old_s, html_src)


if __name__ == "__main__":
    unittest.main()
