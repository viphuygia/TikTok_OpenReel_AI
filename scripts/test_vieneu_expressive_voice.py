import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "webapp"))

import voice_engine as ve  # noqa: E402
import webapp.app as web_app  # noqa: E402
from mcp_server import catalog as mcp_cat, managed as mcp_managed  # noqa: E402


class TestVieNeuExpressiveVoice(unittest.TestCase):
    def test_strip_vieneu_emotion_tags_keeps_clean_subtitles(self):
        raw = "Ủa alo mấy con vợ ơi [cười]! Nghe xong muốn xỉu luôn [thở dài]. [hắng giọng] Bắt đầu thôi."
        clean = ve.strip_vieneu_emotion_tags(raw)
        self.assertEqual(clean, "Ủa alo mấy con vợ ơi! Nghe xong muốn xỉu luôn. Bắt đầu thôi.")
        self.assertNotIn("[", clean)
        self.assertNotIn("]", clean)

    def test_req_for_project_and_mcp_sync_expressive_voice_mode(self):
        req_default = web_app.OneClickPipelineReq(project_id="demo_proj", pipeline_category="long_vlog")
        self.assertEqual(req_default.expressive_voice_mode, "vieneu")
        req = web_app.OneClickPipelineReq(
            project_id="demo_proj",
            pipeline_category="long_vlog",
            expressive_voice_mode="off",
            project_configs={"demo_proj": {"expressive_voice_mode": "vieneu", "sticker_density": "meme", "sfx_level": "balanced"}},
        )
        eff = web_app._req_for_project(req, "demo_proj", False)
        self.assertEqual(eff.expressive_voice_mode, "vieneu")
        self.assertEqual(eff.sticker_density, "meme")
        self.assertEqual(eff.sfx_level, "balanced")
        self.assertIn("expressive_voice_mode", mcp_cat.SAFE)
        self.assertIn("expressive_voice_mode", mcp_managed.FIELDS)
        self.assertEqual(mcp_managed.OPTIONS["expressive_voice_mode"]["enum"], ["off", "vieneu"])

    def test_saved_lf_cfg_persists_full_project_settings(self):
        app_src = (ROOT / "scripts" / "webapp" / "app.py").read_text(encoding="utf-8")
        marker = "saved_lf_cfg = {"
        idx = app_src.find(marker)
        self.assertNotEqual(idx, -1)
        snippet = app_src[idx:idx + 6000]
        for key in (
            '"title_style"', '"subtitle_style"', '"subtitle_lang"',
            '"sfx_level"', '"transition_level"', '"sticker_density"',
            '"sticker_style"', '"sticker_reactions"', '"bgm_track"',
            '"bgm_volume"', '"enable_motion_zoom"', '"disable_vibe_filter"',
            '"allow_ai_overlap"', '"mute_voice"', '"hide_subtitles"',
            '"disclaimer_enabled"', '"disclaimer_text"', '"raw_speech_pops"',
            '"expressive_voice_mode"',
        ):
            self.assertIn(key, snippet, f"Missing {key} in saved_lf_cfg")


if __name__ == "__main__":
    unittest.main()
