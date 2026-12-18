import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import sticker_background as bg
import sticker_studio as studio


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        bg._masks.clear()
        self.addCleanup(bg._masks.clear)
        self.segment = self.enterContext(patch.object(bg, "_segment", side_effect=AssertionError))
        self.img = Image.new("RGBA", (256, 256), "white")
        draw = ImageDraw.Draw(self.img)
        draw.ellipse((30, 30, 225, 225), fill="brown")
        draw.rectangle((90, 90, 160, 160), fill="white")

    def test_alpha_and_keep_never_run_model(self):
        self.img.putpixel((0, 0), (1, 2, 3, 127))
        before = self.img.tobytes()
        for mode, method in [("auto", "alpha"), ("keep", "keep")]:
            result, info = bg.cutout(self.img, mode)
            self.assertEqual(info["method"], method)
            self.assertEqual(result.tobytes(), before)
        self.segment.assert_not_called()

    def test_jpeg_white_center_preserved_and_cache(self):
        buf = io.BytesIO()
        self.img.convert("RGB").save(buf, "JPEG", quality=80)
        src = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
        result, info = bg.cutout(src.copy())
        self.assertEqual(info["method"], "solid")
        self.assertEqual(result.getpixel((2, 2))[3], 0)
        self.assertEqual(result.getpixel((128, 128))[3], 255)
        self.assertTrue(bg.cutout(src.copy())[1]["cache_hit"])
        self.segment.assert_not_called()

    def test_auto_retries_at_risk_face_then_refuses_bad_mask(self):
        self.segment.side_effect = None
        self.segment.return_value = np.pad(np.full((200, 200), 255, np.uint8), 28)
        with patch.object(bg, "_faces", side_effect=["at_risk", "passed"]):
            self.assertEqual(bg.cutout(self.img.copy())[1]["method"], "ai")
        with patch.object(bg, "_faces", return_value="at_risk"):
            with self.assertRaises(bg.CutoutError):
                bg.cutout(self.img, "ai")

    def test_uncertain_or_missing_model_no_file(self):
        buf = io.BytesIO()
        self.img.save(buf, "PNG")
        with tempfile.TemporaryDirectory() as folder:
            for error in [None, OSError()]:
                self.segment.side_effect = error
                self.segment.return_value = np.zeros((256, 256), np.uint8)
                with self.assertRaises(bg.CutoutError):
                    studio.create_diecut_sticker(buf.getvalue(), stickers_dir=folder, background_mode="ai")
                self.assertFalse(list(Path(folder).iterdir()))

    def test_empty_and_invalid_options(self):
        with self.assertRaises(bg.CutoutError):
            bg.cutout(Image.new("RGBA", (20, 20)))
        for args in [("online", "auto"), ("auto", None)]:
            with self.assertRaises(bg.CutoutError):
                bg.validate(*args)

    def test_invalid_model_download_not_installed(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(bg, "_MODEL", Path(folder)/"model.onnx"), patch.object(
                    bg.urllib.request, "urlopen", return_value=io.BytesIO(b"bad")):
                with self.assertRaises(ValueError):
                    bg._verified_model()
            self.assertFalse(list(Path(folder).iterdir()))
