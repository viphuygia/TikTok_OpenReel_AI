import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import face_privacy  # noqa: E402
import longform_vlog  # noqa: E402
import sticker_studio  # noqa: E402
import style_dna  # noqa: E402
import voice_engine  # noqa: E402


class SpeakerPersonaAndStickersTests(unittest.TestCase):
    def test_freeform_personality_does_not_rename_speakers(self):
        resolve = longform_vlog._resolve_explicit_speaker_names
        self.assertEqual(resolve("Bạn thân, thích cà khịa và chốt câu ngắn"), ("", ""))
        self.assertEqual(resolve("Vy (bà) & Huy (ông)"), ("Vy (bà)", "Huy (ông)"))
        self.assertEqual(resolve("Bạn thân, thích cà khịa", "Vy", "Huy"), ("Vy", "Huy"))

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
            self.assertEqual(res["kind"], "diecut")
            out_p = stk_dir / res["filename"]
            self.assertTrue(out_p.is_file())
            with Image.open(out_p) as rendered:
                self.assertEqual(rendered.mode, "RGBA")
                self.assertEqual(rendered.getpixel((0, 0))[3], 0)
                center_x, center_y = rendered.width // 2, rendered.height // 2
                border_pixels = [rendered.getpixel((cx, center_y)) for cx in range(0, center_x)]
                has_white_border = any(r > 235 and g > 235 and b > 235 and a > 200 for (r, g, b, a) in border_pixels)
                self.assertTrue(has_white_border)

            self.assertEqual(len(sticker_studio.list_custom_stickers(stk_dir)), 1)
            with self.assertRaises(ValueError):
                sticker_studio.delete_custom_sticker("../evil.png", stickers_dir=stk_dir)
            self.assertTrue(sticker_studio.delete_custom_sticker(res["filename"], stickers_dir=stk_dir))
            self.assertEqual(len(sticker_studio.list_custom_stickers(stk_dir)), 0)

    def test_hex_to_emoji_supports_underscores_and_zwj(self) -> None:
        self.assertEqual(sticker_studio._hex_to_emoji("1f4aa_1f3fb"), "\U0001f4aa\U0001f3fb")
        self.assertEqual(sticker_studio._hex_to_emoji("1f573_fe0f"), "\U0001f573\ufe0f")
        self.assertEqual(sticker_studio._hex_to_emoji("1f62e_200d_1f4a8"), "\U0001f62e\u200d\U0001f4a8")

    def test_categories_skin_tones_and_vietnamese_search(self) -> None:
        self.assertTrue(sticker_studio.is_skin_tone_variant("1f4aa_1f3fb"))
        self.assertFalse(sticker_studio.is_skin_tone_variant("1f602"))
        self.assertEqual(sticker_studio.classify_emoji_category("1f431"), "animals")
        self.assertEqual(sticker_studio.classify_emoji_category("1f602"), "faces")
        self.assertEqual(sticker_studio.classify_emoji_category("1f4aa_1f3fb"), "hands_people")
        self.assertEqual(sticker_studio.classify_emoji_category("1f35c"), "food")
        self.assertEqual(sticker_studio.classify_emoji_category("1f680"), "travel_nature")
        self.assertEqual(sticker_studio.classify_emoji_category("1f525"), "effects_other")

        with tempfile.TemporaryDirectory() as td:
            lot_dir = Path(td) / "lottie"
            anim_dir = Path(td) / "anim"
            lot_dir.mkdir()
            anim_dir.mkdir()
            for stem in ("1f431", "1f602", "1f4aa_1f3fb", "1f525"):
                (lot_dir / f"{stem}.json").write_text('{"v":"5.7.0","fr":30,"layers":[]}', encoding="utf-8")
            (anim_dir / "1f431.webp").write_bytes(b"RIFFdemo")

            all_items = sticker_studio.list_lottie_stickers(lot_dir, animated_dir=anim_dir, limit=100)
            self.assertEqual(len(all_items), 4)

            no_skin = sticker_studio.list_lottie_stickers(lot_dir, animated_dir=anim_dir, hide_skin_tones=True)
            self.assertEqual([it["stem"] for it in no_skin], ["1f431", "1f525", "1f602"])

            cats = sticker_studio.list_lottie_stickers(lot_dir, animated_dir=anim_dir, category="animals")
            self.assertEqual([it["stem"] for it in cats], ["1f431"])
            self.assertEqual(cats[0]["preview_webp"], "/assets/animated_stickers/1f431.webp")

            vn_search = sticker_studio.list_lottie_stickers(lot_dir, animated_dir=anim_dir, q="mèo")
            self.assertEqual([it["stem"] for it in vn_search], ["1f431"])

    def test_save_animated_sticker_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            stk_dir = Path(td)
            valid_lottie = json.dumps({"v": "5.7.4", "fr": 30, "ip": 0, "op": 60, "layers": []}).encode("utf-8")
            res_json = sticker_studio.save_animated_sticker(valid_lottie, "Meo Cute.json", stickers_dir=stk_dir)
            self.assertEqual(res_json["kind"], "lottie")
            self.assertTrue((stk_dir / res_json["filename"]).is_file())

            with self.assertRaises(ValueError):
                sticker_studio.save_animated_sticker(b'{"hello":"world"}', "bad.json", stickers_dir=stk_dir)
            with self.assertRaises(ValueError):
                sticker_studio.save_animated_sticker(b"abc", "bad.txt", stickers_dir=stk_dir)

            # Animated GIF (2 frames) with companion cleanup
            f1 = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
            f2 = Image.new("RGBA", (32, 32), (0, 255, 0, 255))
            gbuf = io.BytesIO()
            f1.save(gbuf, format="GIF", save_all=True, append_images=[f2], duration=80, loop=0)
            with mock.patch.object(sticker_studio, "_convert_animated_image_to_webm", return_value=False):
                res_gif = sticker_studio.save_animated_sticker(gbuf.getvalue(), "dance.gif", stickers_dir=stk_dir)
            self.assertEqual(res_gif["kind"], "animated")
            self.assertEqual(res_gif["frames"], 2)

            # Simulate companion webm created for render & verify delete cleans both
            companion = (stk_dir / res_gif["filename"]).with_suffix(".webm")
            companion.write_bytes(b"fake_webm")
            listed = sticker_studio.list_custom_stickers(stk_dir)
            self.assertEqual(len(listed), 2)
            self.assertTrue(all(not x["filename"].endswith(".webm") for x in listed))
            self.assertTrue(sticker_studio.delete_custom_sticker(res_gif["filename"], stickers_dir=stk_dir))
            self.assertFalse(companion.exists())

    def test_regenerate_lottie_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lot_dir = Path(td) / "lottie"
            lot_dir.mkdir()
            (lot_dir / "1f602.json").write_text("{}", encoding="utf-8")
            (lot_dir / "2728.json").write_text("{}", encoding="utf-8")
            manifest = Path(td) / "lottieStickerManifest.ts"
            count = sticker_studio.regenerate_lottie_manifest(lot_dir, manifest)
            self.assertEqual(count, 2)
            txt = manifest.read_text(encoding="utf-8")
            self.assertIn("AVAILABLE_LOTTIE_STEMS", txt)
            self.assertIn('"1f602"', txt)
            self.assertIn('"2728"', txt)

    def test_style_dna_does_not_leak_custom_speaker_stickers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            custom_dir = Path(td) / "custom"
            anim_dir = Path(td) / "anim"
            custom_dir.mkdir()
            anim_dir.mkdir()
            (custom_dir / "vy_face_secret.png").write_bytes(b"png")
            (anim_dir / "1f525.webp").write_bytes(b"webp")
            (anim_dir / "1f4aa_1f3fb.webp").write_bytes(b"webp")

            with mock.patch.object(style_dna, "DIR_ASSETS_CUSTOM_STICKERS", custom_dir), mock.patch.object(
                style_dna, "DIR_ASSETS_ANIMATED_STICKERS", anim_dir
            ):
                chosen = style_dna.resolve_animated_sticker_asset("🔥", 0)
                self.assertEqual(chosen, "assets/animated_stickers/1f525.webp")
                self.assertNotIn("vy_face_secret", chosen)
                chosen_skin = style_dna.resolve_animated_sticker_asset("\U0001f4aa\U0001f3fb", 0)
                self.assertEqual(chosen_skin, "assets/animated_stickers/1f4aa_1f3fb.webp")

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

    def test_sticker_effects_persistence_and_cleanup(self) -> None:
        img = Image.new("RGBA", (60, 60), (20, 120, 220, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        with tempfile.TemporaryDirectory() as td:
            stk_dir = Path(td)
            item = sticker_studio.create_diecut_sticker(buf.getvalue(), "Huy Face.png", stickers_dir=stk_dir)
            fname = item["filename"]
            self.assertEqual(sticker_studio.get_sticker_effect(fname, stickers_dir=stk_dir), "wiggle")
            saved = sticker_studio.set_sticker_effect(fname, "bounce_squash", stickers_dir=stk_dir)
            self.assertEqual(saved, "bounce_squash")
            self.assertEqual(sticker_studio.get_sticker_effect(fname, stickers_dir=stk_dir), "bounce_squash")
            listed = sticker_studio.list_custom_stickers(stk_dir)
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["effect"], "bounce_squash")
            with self.assertRaises(ValueError):
                sticker_studio.set_sticker_effect(fname, "invalid_fx", stickers_dir=stk_dir)
            self.assertTrue(sticker_studio.delete_custom_sticker(fname, stickers_dir=stk_dir))
            self.assertEqual(sticker_studio.load_sticker_effects(stk_dir), {})

    def test_speaker_turn_windows_duration_and_non_overlap(self) -> None:
        plan = {"target_duration_sec": 30.0, "main_window": (0.0, 30.0)}
        speaker_windows = [
            [1.0, 6.0, 0],
            [6.2, 8.0, 1],
            [8.02, 12.0, 0],
        ]
        wins = longform_vlog._speaker_turn_sticker_windows(plan, speaker_windows, pops=[])
        # Slot 0 first turn extends to ~2.85s (1.0 -> 3.85) instead of 1.15s
        self.assertGreaterEqual(wins[0][0][1] - wins[0][0][0], 2.8)
        # Slot 1 cuts cleanly before next turn at 8.02 (<= 7.96)
        self.assertLessEqual(wins[1][0][1], 7.96)

    def test_run_cancellable_subprocess_handles_large_output_and_timeout(self) -> None:
        import subprocess as _sp

        res = longform_vlog._run_cancellable_subprocess(
            [sys.executable, "-c", "print('X' * 120000)"],
            timeout=15,
        )
        self.assertEqual(res.returncode, 0)
        self.assertGreaterEqual(len(res.stdout), 120000)

        with self.assertRaises(_sp.TimeoutExpired):
            longform_vlog._run_cancellable_subprocess(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                timeout=5,
                stall_watch_path=Path("nonexistent_stall.mp4"),
                stall_timeout_sec=1,
            )

    def test_face_privacy_defaults_emoji_and_random_person(self) -> None:
        self.assertEqual(face_privacy.DEFAULT_FACE_PRIVACY_CONFIG["style"], "emoji")
        self.assertEqual(face_privacy.DEFAULT_FACE_PRIVACY_CONFIG["icon"], "random_person")
        norm_empty = face_privacy.normalize_face_config({})
        self.assertEqual(norm_empty["style"], "emoji")
        self.assertEqual(norm_empty["icon"], "random_person")

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            st0 = face_privacy.load_face_privacy_state(proj)
            self.assertFalse(st0["has_saved_config"])
            # Scan write without user customization keeps has_saved_config = False
            face_privacy._write_faces_json(proj, {**st0, "faces": [{"id": "f1"}]})
            st1 = face_privacy.load_face_privacy_state(proj)
            self.assertFalse(st1["has_saved_config"])
            # Explicit user save sets has_saved_config = True
            face_privacy.save_face_privacy_config(proj, {"enabled": True, "style": "emoji", "icon": "cat"})
            st2 = face_privacy.load_face_privacy_state(proj)
            self.assertTrue(st2["has_saved_config"])
            self.assertEqual(st2["config"]["icon"], "cat")

        with tempfile.TemporaryDirectory() as td2:
            legacy_proj = Path(td2)
            p_dir = legacy_proj / "04_workspace" / "face_privacy"
            p_dir.mkdir(parents=True)
            # Legacy customized faces.json (no config_customized field) still recognized
            (p_dir / "faces.json").write_text(
                json.dumps({"config": {"enabled": True, "mode": "keep_selected", "style": "emoji", "icon": "random_person"}}),
                encoding="utf-8",
            )
            st_legacy = face_privacy.load_face_privacy_state(legacy_proj)
            self.assertTrue(st_legacy["has_saved_config"])

    def test_load_output_full_config_flattens_face_privacy_fields(self) -> None:
        import webapp.app as web_app

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo_proj"
            (proj / "04_workspace").mkdir(parents=True)
            face_privacy.save_face_privacy_config(
                proj,
                {
                    "enabled": True,
                    "mode": "keep_selected",
                    "style": "emoji",
                    "icon": "random_person",
                    "selected_face_ids": ["face_01"],
                    "plate_blur_enabled": True,
                    "plate_blur_mode": "blur_selected",
                    "plate_blur_style": "solid",
                },
            )
            with mock.patch.object(web_app, "get_project_root", return_value=proj):
                res = web_app.api_load_output_full_config(project_id="demo_proj", output_name="VLOG_demo.mp4")
            cfg = res["config"]
            self.assertTrue(cfg["face_blur_enabled"])
            self.assertEqual(cfg["face_blur_mode"], "keep_selected")
            self.assertEqual(cfg["face_blur_style"], "emoji")
            self.assertEqual(cfg["face_blur_icon"], "random_person")
            self.assertEqual(cfg["face_blur_ids"], ["face_01"])
            self.assertTrue(cfg["plate_blur_enabled"])
            self.assertEqual(cfg["plate_blur_mode"], "blur_selected")
            self.assertEqual(cfg["plate_blur_style"], "solid")


if __name__ == "__main__":
    unittest.main()
