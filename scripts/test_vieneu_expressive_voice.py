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
        req = web_app.OneClickPipelineReq(
            project_id="demo_proj",
            pipeline_category="long_vlog",
            expressive_voice_mode="off",
            project_configs={"demo_proj": {"expressive_voice_mode": "vieneu"}},
        )
        eff = web_app._req_for_project(req, "demo_proj", False)
        self.assertEqual(eff.expressive_voice_mode, "vieneu")
        self.assertIn("expressive_voice_mode", mcp_cat.SAFE)
        self.assertIn("expressive_voice_mode", mcp_managed.FIELDS)
        self.assertEqual(mcp_managed.OPTIONS["expressive_voice_mode"]["enum"], ["off", "vieneu"])


if __name__ == "__main__":
    unittest.main()
