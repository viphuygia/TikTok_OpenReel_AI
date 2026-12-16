import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import longform_vlog  # noqa: E402
import sticker_studio  # noqa: E402
import voice_engine  # noqa: E402


class SpeakerPersonaAndStickersTests(unittest.TestCase):
    def test_enforce_speaker_cast_order_auto_swaps_inverted_ai_cast(self) -> None:
        chapters = [
            {
                "index": 1,
                "narration_blocks": [
                    {"speaker": "A", "text": "Huy nói câu 1"},
                    {"speaker": "B", "text": "Vy đáp câu 2"},
                    {"speaker": "A", "text": "Huy hỏi tiếp"},
                ],
            }
        ]
        cast = {
            "A": {"name": "Huy", "emoji": "🧢"},
            "B": {"name": "Vy", "emoji": "✨"},
        }
        swapped = longform_vlog._enforce_speaker_cast_order(chapters, cast, "Vy (bà)", "Huy (ông)")
        self.assertTrue(swapped)
        self.assertEqual(cast["A"]["name"], "Vy")
        self.assertEqual(cast["B"]["name"], "Huy")
        self.assertEqual(cast["A"]["emoji"], "✨")
        self.assertEqual(cast["B"]["emoji"], "🧢")
        self.assertEqual([b["speaker"] for b in chapters[0]["narration_blocks"]], ["B", "A", "B"])

    def test_enforce_speaker_cast_order_keeps_correct_order(self) -> None:
        chapters = [{"index": 1, "narration_blocks": [{"speaker": "A", "text": "Vy mở lời"}, {"speaker": "B", "text": "Huy đáp"}]}]
        cast = {"A": {"name": "Vy", "emoji": "✨"}, "B": {"name": "Huy", "emoji": "🧢"}}
        swapped = longform_vlog._enforce_speaker_cast_order(chapters, cast, "Vy (bà)", "Huy (ông)")
        self.assertFalse(swapped)
        self.assertEqual([b["speaker"] for b in chapters[0]["narration_blocks"]], ["A", "B"])

    def test_create_diecut_sticker_adds_white_outline_and_rejects_traversal(self) -> None:
        img = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
        for x in range(35, 85):
            for y in range(35, 85):
                img.putpixel((x, y), (220, 60, 60, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")

        with tempfile.TemporaryDirectory() as td:
            stk_dir = Path(td)
            res = sticker_studio.create_diecut_sticker(buf.getvalue(), "Vy Cười.png", stickers_dir=stk_dir, border_px=10)
            self.assertTrue(res["id"].startswith("custom:"))
            out_p = stk_dir / res["filename"]
            self.assertTrue(out_p.is_file())
            with Image.open(out_p) as rendered:
                self.assertEqual(rendered.mode, "RGBA")
                # Corners remain transparent while border pixels near subject are white opaque
                self.assertEqual(rendered.getpixel((0, 0))[3], 0)
                center_x, center_y = rendered.width // 2, rendered.height // 2
                # Look outward from center to find white border pixel (>240 RGB, opaque alpha)
                border_pixels = [
                    rendered.getpixel((cx, center_y))
                    for cx in range(0, center_x)
                ]
                has_white_border = any(r > 235 and g > 235 and b > 235 and a > 200 for (r, g, b, a) in border_pixels)
                self.assertTrue(has_white_border)

            self.assertEqual(len(sticker_studio.list_custom_stickers(stk_dir)), 1)
            with self.assertRaises(ValueError):
                sticker_studio.delete_custom_sticker("../evil.png", stickers_dir=stk_dir)
            self.assertTrue(sticker_studio.delete_custom_sticker(res["filename"], stickers_dir=stk_dir))
            self.assertEqual(len(sticker_studio.list_custom_stickers(stk_dir)), 0)

    def test_voice_persona_persistence_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "voice_personas.json"
            saved = voice_engine.save_voice_persona(
                "f5_profile:voice_20261206_111032",
                speaker_name="Vy (bà)",
                default_sticker="custom:vy_smile.png",
                personas_file=fp,
            )
            self.assertIn("voice_20261206_111032", saved)
            loaded = voice_engine.load_voice_personas(fp)
            self.assertEqual(loaded["voice_20261206_111032"]["speaker_name"], "Vy (bà)")
            self.assertEqual(loaded["voice_20261206_111032"]["default_sticker"], "custom:vy_smile.png")


if __name__ == "__main__":
    unittest.main()
