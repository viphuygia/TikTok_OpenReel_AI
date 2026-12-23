import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "webapp"))

import longform_vlog as lf  # noqa: E402
import webapp.app as web_app  # noqa: E402


class TestRawSpeechPops(unittest.TestCase):
    def test_clean_filter_rejects_yep_whisper_noise_and_keeps_good_quotes(self):
        banned = ["từ cấm"]
        noisy_samples = [
            "Xong quý em, thịt",
            "Xong, cho cho đúc quý",
            "Một ils luôn trời ơi nó nét",
            "Nè, đẹp đếp mửa chạy cho chị tàn",
            "ổng giảm hoang giảm gì sao?",
            "ổng giảm gì quá trời tìa",
            "Câu này chứa từ cấm nha!",
            "a",
            "123 456",
            "Đây là một câu rất dài vượt quá bảy từ rồi nè bạn ơi",
        ]
        for s in noisy_samples:
            ok, score, _ = lf._is_clean_raw_quote(s, banned)
            self.assertFalse(ok, f"Expected noisy sample to be rejected: {s!r} (score={score})")

        good_samples = [
            "Trời ơi nét quá!",
            "Khoan đã!",
            "Chạy lẹ đi!",
            "Đỉnh quá vậy?",
            "Căng quá trời!",
        ]
        for s in good_samples:
            ok, score, disp = lf._is_clean_raw_quote(s, banned)
            self.assertTrue(ok, f"Expected good sample to pass: {s!r}")
            self.assertGreaterEqual(score, 2.0, f"Expected high score for {s!r}, got {score}")
            self.assertTrue(disp)

    def test_relative_timeline_mapping_after_overview_shift_and_muted_filter(self):
        # Simulate timeline_start shifted forward by +5.0s after Overview insertion
        plan = {
            "segments": [
                {
                    "is_overview": True,
                    "timeline_start": 0.0,
                    "timeline_end": 5.0,
                    "speech_items": [
                        {"rel_start": 0.5, "rel_end": 1.8, "text": "Trời ơi đỉnh quá!", "full": True},
                    ],
                },
                {
                    "timeline_start": 10.0,
                    "timeline_end": 22.0,
                    "muted": False,
                    "speech_items": [
                        {"rel_start": 1.5, "rel_end": 2.9, "text": "Trời ơi nét quá!", "full": True},
                        {"rel_start": 4.0, "rel_end": 5.2, "text": "Khoan đã!", "full": False},
                    ],
                },
                {
                    "timeline_start": 26.0,
                    "timeline_end": 35.0,
                    "muted": True,
                    "speech_items": [
                        {"rel_start": 1.0, "rel_end": 2.4, "text": "Chạy lẹ đi!", "full": True},
                    ],
                },
            ]
        }
        self.assertEqual(lf._extract_raw_speech_pop_candidates(plan, clip_audio_mode="off", banned_words=[]), [])
        cands = lf._extract_raw_speech_pop_candidates(plan, clip_audio_mode="auto_duck", banned_words=[])
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["text"], "Trời ơi nét quá!")
        self.assertAlmostEqual(cands[0]["at_sec"], 11.5, places=2)

    def test_scheduler_respects_modes_gaps_blocked_and_ai_picks(self):
        plan = {
            "segments": [
                {
                    "timeline_start": 8.0,
                    "timeline_end": 110.0,
                    "speech_items": [
                        {"rel_start": 2.0, "rel_end": 3.2, "text": "Trời ơi nét quá!", "full": True},   # 10s
                        {"rel_start": 7.0, "rel_end": 8.2, "text": "Khoan đã!", "full": True},         # 15s (gap 5s)
                        {"rel_start": 14.0, "rel_end": 15.2, "text": "Chạy lẹ đi!", "full": True},     # 22s (gap 12s)
                        {"rel_start": 24.0, "rel_end": 25.2, "text": "Căng quá trời!", "full": True},  # 32s (blocked)
                        {"rel_start": 32.0, "rel_end": 33.2, "text": "Đỉnh quá vậy?", "full": True},   # 40s
                        {"rel_start": 44.0, "rel_end": 45.2, "text": "Hết cứu rồi!", "full": True},    # 52s
                    ],
                }
            ]
        }
        # off -> 0
        evs_off, _ = lf._select_raw_speech_pop_events(
            plan, mode="off", total_dur=120.0, main_st=5.0, main_en=115.0, banned_words=[]
        )
        self.assertEqual(evs_off, [])

        # serious vibe -> 0
        evs_serious, _ = lf._select_raw_speech_pop_events(
            plan, mode="rich", vibe="đám giỗ gia đình", total_dur=120.0, main_st=5.0, main_en=115.0, banned_words=[]
        )
        self.assertEqual(evs_serious, [])

        # auto -> gap >= 12s, skips blocked window (31..35)
        evs_auto, cand_n = lf._select_raw_speech_pop_events(
            plan,
            mode="auto",
            blocked=[(31.0, 35.0)],
            total_dur=120.0,
            main_st=5.0,
            main_en=115.0,
            banned_words=[],
        )
        self.assertEqual(cand_n, 6)
        self.assertGreaterEqual(len(evs_auto), 2)
        self.assertLessEqual(len(evs_auto), 4)
        self.assertTrue(all(not (ev["at_sec"] < 35.35 and ev["at_sec"] + ev["duration_sec"] > 30.65) for ev in evs_auto))
        for i in range(1, len(evs_auto)):
            self.assertGreaterEqual(evs_auto[i]["at_sec"] - evs_auto[i - 1]["at_sec"], 12.0)

        # rich -> shorter gap >= 8s, prioritizes ai_picks
        evs_rich, _ = lf._select_raw_speech_pop_events(
            plan,
            mode="rich",
            blocked=[(31.0, 35.0)],
            total_dur=120.0,
            main_st=5.0,
            main_en=115.0,
            ai_picks=["Khoan đã!"],
            banned_words=[],
        )
        self.assertIn("Khoan đã!", [e["text"] for e in evs_rich])
        for i in range(1, len(evs_rich)):
            self.assertGreaterEqual(evs_rich[i]["at_sec"] - evs_rich[i - 1]["at_sec"], 8.0)
        allowed_zones = {"top-left", "top-right", "mid-left", "mid-right", "top-center", "lower-mid-right"}
        for ev in evs_rich:
            self.assertIn(ev["position"], allowed_zones)
            self.assertFalse(ev["position"].startswith("bottom-"))

    def test_render_vlog_remotion_overlays_emits_raw_quote_pop_props_and_fail_soft(self):
        captured = []

        def fake_subproc(cmd, **kwargs):
            # cmd = [npx, "remotion", "render", entry_arg, comp_id, out_path, --props=...]
            props_arg = next((a for a in cmd if str(a).startswith("--props=")), "")
            comp_name = cmd[4]
            out_path = Path(cmd[5])
            if props_arg:
                import json
                props = json.loads(Path(props_arg.split("=", 1)[1]).read_text(encoding="utf-8"))
                captured.append((comp_name, out_path.name, props))
            out_path.write_bytes(b"0" * 1200)
            class _P:
                returncode = 0
                stderr = ""
                stdout = ""
            return _P()

        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            plan = {
                "target_duration_sec": 60.0,
                "main_window": [0.0, 60.0],
                "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 60.0}],
                "segments": [
                    {
                        "timeline_start": 10.0,
                        "timeline_end": 50.0,
                        "speech_items": [
                            {"rel_start": 8.0, "rel_end": 9.3, "text": "Trời ơi nét quá!", "full": True},
                        ],
                    }
                ],
            }
            ch_script = {
                "video_title": "Test",
                "visual_direction": {"content_vibe": "pov_comedy", "title_style": "comic_pop", "accent_color": "#F59E0B"},
                "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 60.0, "chapter_title": "Mở màn", "narration_blocks": []}],
            }
            stats = {}
            with (
                patch.object(lf, "_find_remotion_tools", return_value=("npx", "")),
                patch.object(lf, "_sync_lottie_stickers_to_remotion_public", return_value=None),
                patch.object(lf, "_load_global_banned_words_list", return_value=[]),
                patch.object(lf, "_run_cancellable_subprocess", side_effect=fake_subproc),
                patch("subprocess.run") as mock_bundle,
            ):
                mock_bundle.return_value.returncode = 1
                lf.render_vlog_remotion_overlays(
                    plan=plan,
                    chapter_script=ch_script,
                    out_dir=out_dir,
                    aspect_ratio="9:16",
                    sticker_density="off",
                    raw_speech_pops="auto",
                    clip_audio_mode="flexible",
                    raw_speech_pops_stats=stats,
                )
        raw_calls = [(c, n, p) for c, n, p in captured if p.get("variant") == "raw_quote_pop"]
        self.assertEqual(len(raw_calls), 1)
        comp_id, out_name, props = raw_calls[0]
        self.assertEqual(comp_id, "VlogStickerOverlay")
        self.assertTrue(out_name.startswith("raw_quote_"))
        self.assertEqual(props["ui_v"], 10)
        self.assertFalse(props["showArrow"])
        self.assertIn(props["position"], {"top-left", "top-right", "mid-left", "mid-right", "top-center", "lower-mid-right"})
        self.assertEqual(stats.get("rendered"), 1)
        self.assertEqual(stats.get("candidates"), 1)

    def test_req_for_project_preserves_raw_speech_pops(self):
        req = web_app.OneClickPipelineReq(
            project_id="demo_proj",
            pipeline_category="long_vlog",
            raw_speech_pops="auto",
            project_configs={"demo_proj": {"raw_speech_pops": "rich"}},
        )
        eff = web_app._req_for_project(req, "demo_proj", False)
        self.assertEqual(eff.raw_speech_pops, "rich")


if __name__ == "__main__":
    unittest.main()
