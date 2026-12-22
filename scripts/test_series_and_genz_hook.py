import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import longform_vlog as vlog
from webapp import app as web_app


class SeriesAndGenzHookTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.projects_dir = Path(self.temp.name) / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _make_ep(self, pid: str, cfg: dict, chapters: dict | None = None) -> Path:
        root = self.projects_dir / pid
        ws = root / "04_workspace"
        ws.mkdir(parents=True, exist_ok=True)
        (root / "project.json").write_text(json.dumps({"id": pid, "name": pid}), encoding="utf-8")
        (ws / "longform_config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        if chapters is not None:
            (ws / "longform_chapters.json").write_text(json.dumps(chapters, ensure_ascii=False), encoding="utf-8")
        return root

    def test_resolve_series_identity_inherits_ep1_rendered_visual_direction(self):
        self._make_ep(
            "trip_01",
            {
                "series_name": "Phú Quý",
                "series_ep_index": 1,
                "series_ep_total": 2,
                "title_style": "auto",
                "subtitle_style": "auto",
                "color_palette": "auto",
            },
            chapters={
                "visual_direction": {
                    "title_style": "frameless_cinematic",
                    "subtitle_style": "highlight_bold",
                    "color_palette": "gold_cyan",
                    "accent_color": "#FACC15",
                    "secondary_accent_color": "#38BDF8",
                }
            },
        )
        ep2_cfg = {
            "series_name": "Phú Quý",
            "series_ep_index": 2,
            "series_ep_total": 2,
            "title_style": "auto",
        }
        self._make_ep("trip_02", ep2_cfg)

        with patch.object(web_app, "PROJECTS_DIR", self.projects_dir):
            identity = web_app._resolve_series_identity("Phú Quý", "trip_02", ep2_cfg)

        self.assertEqual(identity["title_style"], "frameless_cinematic")
        self.assertEqual(identity["subtitle_style"], "highlight_bold")
        self.assertEqual(identity["color_palette"], "gold_cyan")
        self.assertEqual(identity["accent_color"], "#FACC15")
        self.assertEqual(identity["secondary_accent_color"], "#38BDF8")

    def test_genz_series_prompt_locks_title_style_and_forbids_ep_prefix(self):
        captured_prompts: list[str] = []

        def fake_cli(prompt: str, images: tuple[Path, ...]):
            captured_prompts.append(prompt)
            return {
                "response": json.dumps({
                    "video_title": "RA BÈ LẶN SAN HÔ CỰC ĐÃ",
                    "video_subtitle": "Sáng nắng đẹp mà xuống nước mới thấy bất ngờ",
                    "outro_title": "CẢM ƠN BẠN ĐÃ ĐỒNG HÀNH!",
                    "outro_subtitle": "Hẹn gặp ở chặng tiếp theo",
                    "outro_cta": "Theo dõi nhé!",
                    "hook_headline": "TƯỞNG ÊM AI NGỜ...",
                    "overview_hook": "Tưởng ra bè thư giãn thôi, ai ngờ sóng đánh ướt hết.",
                    "visual_direction": {
                        "title_style": "adventure_bold",
                        "subtitle_style": "editorial_clean",
                        "accent_color": "#22C55E",
                    },
                    "chapters": [
                        {
                            "index": 1,
                            "chapter_title": "RA BÈ SAN HÔ",
                            "chapter_subtitle": "Nước trong thấy đáy",
                            "narration_blocks": [
                                {"speaker": "A", "text": "Tưởng ra bè ngồi chill thôi, ai ngờ nhảy xuống nước mát rượi.", "offset_ratio": 0.2},
                            ],
                        }
                    ],
                }, ensure_ascii=False),
                "image_count": 1,
            }

        plan = {
            "target_duration_sec": 120.0,
            "main_window": [0.0, 120.0],
            "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 120.0, "clip_names": ["c1.mp4"]}],
            "segments": [
                {"abs_path": "", "source": "c1.mp4", "start": 0.0, "end": 5.0, "duration": 5.0,
                 "timeline_start": 0.0, "timeline_end": 5.0, "chapter_index": 1}
            ],
        }
        with patch.object(vlog, "_build_batch_contact_sheets", return_value=[]):
            script = vlog.generate_longform_chapter_script(
                plan=plan,
                ordered_clips=[{"order": 1, "name": "c1.mp4", "abs_path": "", "rel_path": "c1.mp4", "duration_sec": 5.0}],
                topic_note="Lặn san hô ở Phú Quý",
                content_vibe="vlog_genz",
                preferred_title_style="frameless_cinematic",
                preferred_subtitle_style="highlight_bold",
                preferred_color_palette="gold_cyan",
                overview_enabled=True,
                prev_project_title="TỪ PHAN THIẾT RA ĐẢO PHÚ QUÝ",
                series_name="Phú Quý",
                series_ep_index=2,
                series_ep_total=2,
                show_series_badge=True,
                cli_vision_caller=fake_cli,
                dialogue_mode=True,
                speaker_a_name="Adam",
                speaker_b_name="Vy",
                dialogue_persona=("Hai người bình luận như bạn thân. " * 5) + "Vy nói câu chốt ở cuối.",
                sfx_level="off",
            )

        self.assertTrue(captured_prompts)
        prompt = captured_prompts[0]
        self.assertIn("Vy nói câu chốt ở cuối.", prompt)
        self.assertIn("SFX TẮT", prompt)
        self.assertIn("HOOK 3–5 GIÂY ĐẦU", prompt)
        self.assertIn("CHUẨN TIÊU ĐỀ SERIES", prompt)
        self.assertIn("TUYỆT ĐỐI KHÔNG viết lặp lại 'TẬP 1:', 'TẬP 2:'", prompt)
        # Even though AI JSON suggested adventure_bold, preferred Series style must win.
        self.assertEqual(script["visual_direction"]["title_style"], "frameless_cinematic")
        self.assertEqual(script["visual_direction"]["subtitle_style"], "highlight_bold")

    def test_vlog_genz_badge_and_hook_png_use_unified_yellow_accent(self):
        out_dir = Path(self.temp.name) / "pngs"
        out_dir.mkdir(parents=True, exist_ok=True)
        card = vlog._render_vibe_badge_png(
            out_dir / "card.png",
            title="01 TEST",
            subtitle="Sub",
            content_vibe="vlog_genz",
            accent_color="#FACC15",
        )
        hook = vlog._render_boxless_hook_png(
            out_dir / "hook.png",
            title="KÈO NÀY BẤT NGỜ",
            subtitle="Sub",
            content_vibe="vlog_genz",
            accent_color="#FACC15",
        )
        self.assertIsNotNone(card)
        self.assertIsNotNone(hook)
        src = Path(vlog.__file__).read_text(encoding="utf-8")
        # Both badge and boxless hook maps should use #FACC15 instead of #22C55E for vlog_genz
        self.assertNotIn('"vlog_genz": "#22C55E"', src)

    def test_series_save_links_persists_vlog_title_and_extended_identity(self):
        self._make_ep("ep1", {})
        self._make_ep("ep2", {})
        req = web_app.SeriesSaveLinksReq(
            shared_brief="Chuyến đi Phú Quý",
            series_name="Phú Quý 2026",
            show_series_badge=True,
            sync_identity=True,
            identity_cfg={
                "voice_preset": "f5_hoaimy_local",
                "secondary_voice_preset": "f5_namminh_local",
                "dual_voice_mode": "dialogue",
                "dialogue_persona": "Huy & Vy",
                "speaker_badge_style": "speaker_pop_moments",
                "content_vibe": "vlog_genz",
                "title_style": "frameless_cinematic",
                "subtitle_style": "highlight_bold",
                "color_palette": "gold_cyan",
                "target_duration_sec": 300.0,
                "auto_fit_duration": False,
                "quality_preset": "4k",
                "aspect_ratio": "both",
                "pacing_preset": "turbo",
                "cut_pace": "fast",
                "subtitle_lang": "bilingual",
                "disable_vibe_filter": True,
            },
            episodes=[
                web_app.SeriesEpisodeSaveInput(project_id="ep1", vlog_title="RA TÀU SÁNG SỚM", episode_brief="Tập 1"),
                web_app.SeriesEpisodeSaveInput(project_id="ep2", vlog_title="LẶN BIỂN CỰC ĐÃ", episode_brief="Tập 2"),
            ],
        )
        with patch.object(web_app, "get_project_root", side_effect=lambda pid: self.projects_dir / pid):
            res = web_app.api_series_save_links(req)
        self.assertEqual(res["count"], 2)
        ep2_cfg = json.loads((self.projects_dir / "ep2" / "04_workspace" / "longform_config.json").read_text(encoding="utf-8"))
        self.assertEqual(ep2_cfg["vlog_title"], "LẶN BIỂN CỰC ĐÃ")
        self.assertEqual(ep2_cfg["color_palette"], "gold_cyan")
        self.assertEqual(ep2_cfg["secondary_voice_preset"], "f5_namminh_local")
        self.assertEqual(ep2_cfg["dual_voice_mode"], "dialogue")
        self.assertEqual(ep2_cfg["speaker_badge_style"], "speaker_pop_moments")
        self.assertEqual(ep2_cfg["target_duration_sec"], 300.0)
        self.assertFalse(ep2_cfg["auto_fit_duration"])
        self.assertEqual(ep2_cfg["quality_preset"], "4k")
        self.assertEqual(ep2_cfg["aspect_ratio"], "both")
        self.assertEqual(ep2_cfg["pacing_preset"], "turbo")
        self.assertEqual(ep2_cfg["subtitle_lang"], "bilingual")

    def test_series_analyze_link_generates_uniform_titles_and_series_name(self):
        self._make_ep("ep1", {"product_note": "Ngày 1 ra cảng"})
        self._make_ep("ep2", {"product_note": "Ngày 2 lặn san hô"})
        seen_prompts: list[str] = []

        def fake_cli(prompt: str, **kwargs):
            seen_prompts.append(prompt)
            return {
                "provider": "codex_cli",
                "response": json.dumps({
                    "series_name": "PHÚ QUÝ RỰC RỠ",
                    "overall_review": "Mạch 2 tập rõ ràng.",
                    "episodes": [
                        {
                            "project_id": "ep1",
                            "vlog_title": "RA CẢNG SÁNG SỚM GẶP SÓNG",
                            "episode_brief": "Khởi hành ra đảo.",
                            "episode_focus_note": "Giữ năng lượng mở đầu.",
                            "prev_recap_hook": "",
                            "trailer_hook": "Ra tới đảo mới thấy bất ngờ.",
                        },
                        {
                            "project_id": "ep2",
                            "vlog_title": "LẶN BIỂN NGẮM SAN HÔ CỰC ĐÃ",
                            "episode_brief": "Đi bè lặn biển.",
                            "episode_focus_note": "Tránh lặp cảnh ăn sáng.",
                            "prev_recap_hook": "Đặt chân lên đảo xong, hôm nay tụi mình ra bè.",
                            "trailer_hook": "",
                        },
                    ],
                }, ensure_ascii=False),
            }

        req = web_app.SeriesAnalyzeReq(
            shared_brief="Chuyến đi Phú Quý 2 ngày",
            episodes=[
                web_app.SeriesEpisodeInput(project_id="ep1", note=""),
                web_app.SeriesEpisodeInput(project_id="ep2", note=""),
            ],
        )
        with patch.object(web_app, "get_project_root", side_effect=lambda pid: self.projects_dir / pid), \
             patch.object(web_app, "_ai_cli_available", return_value=True), \
             patch.object(web_app, "_call_configured_cli", side_effect=fake_cli):
            res = web_app.api_series_analyze_link(req)

        self.assertTrue(seen_prompts)
        self.assertIn("vlog_title", seen_prompts[0])
        self.assertIn("TUYỆT ĐỐI KHÔNG viết lặp 'TẬP 1:'", seen_prompts[0])
        self.assertEqual(res["series_name"], "PHÚ QUÝ RỰC RỠ")
        self.assertEqual([ep["vlog_title"] for ep in res["episodes"]], [
            "RA CẢNG SÁNG SỚM GẶP SÓNG",
            "LẶN BIỂN NGẮM SAN HÔ CỰC ĐÃ",
        ])


if __name__ == "__main__":
    unittest.main()
