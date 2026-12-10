import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from webapp import settings_transfer as transfer


@unittest.skipUnless(shutil.which("git"), "Git is needed to verify a clean checkout")
class SettingsTransferTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.a = self.root / "source"
        self.a.mkdir()
        self._git(self.a, "init", "-q")
        self.write(self.a, "03_voice_clone/model/giong_mau.wav", "stock voice")
        self.write(self.a, "03_voice_clone/voices/bundled.wav", "bundled voice")
        self.write(self.a, "global_banned_words.json", "[]")
        self.write(self.a, "scripts/script.py", "pass\n")
        self._git(self.a, "add", ".")
        self._git(self.a, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        self.b = self.root / "target"
        self._git(self.root, "clone", "-q", str(self.a), str(self.b))
        self.write(self.b, "projects/du_an_dau_tien/project.json", json.dumps({"id": "du_an_dau_tien", "name": "Dự án đầu tiên"}))
        (self.b / "projects/du_an_dau_tien/04_workspace").mkdir()
        self.write(self.a, "03_voice_clone/voices/huy.wav", "own voice")
        self.write(self.a, "03_voice_clone/voices/huy.txt", "Lời mẫu")
        self.write(self.a, "03_voice_clone/model/giong_mau.wav", "own default voice")
        self.write(self.a, "channel_profile.json", '{"channel_name":"Kênh A"}')
        self.write(self.a, "assets/insert_clips/intro.mp4", "intro fixture")
        self.write(self.a, "assets/insert_clips/meta.json", '{"intro.mp4":{"role":"opening","aspect_ratio":"9:16"}}')
        self.write(self.a, "projects/hue_01/project.json", '{"name":"Huế 1"}')
        self.write(self.a, "projects/hue_01/02_video_tho/source.mov", "raw video")
        self.write(self.a, "projects/hue_01/04_workspace/longform_config.json", json.dumps({
            "insert_opening_916": "intro.mp4", "series_name": "Huế", "series_ep_index": 1,
            "series_ep_total": 2, "trailer_enabled": True, "trailer_next_project_id": "hue_02",
        }))
        self.package = self.root / "transfer.zip"
        transfer.create_archive(self.a, self.package, {"ai_provider": "codex", "gemini_api_key": "must-not-export"},
                                {"openreel_autoscan_faces": True, "other": True}, {"voice_preset": "f5_profile:huy"})

    @staticmethod
    def _git(root, *args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    @staticmethod
    def write(root, rel, content):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_clean_import_and_copy_checklist(self):
        with ZipFile(self.package) as zip_file:
            preview = transfer.preview_import(self.b, zip_file)
            self.assertTrue(preview["can_import"], preview)
            guide = zip_file.read(transfer.GUIDE).decode("utf-8-sig")
            self.assertIn("hue_02", guide)
            self.assertIn("intro.mp4", guide)
            self.assertTrue(all("02_video_tho" not in n for n in zip_file.namelist()))
            transfer.import_archive(self.b, zip_file)
        self.assertEqual(transfer._json(self.b / transfer.AI_DEFAULTS), {"ai_provider": "codex"})
        self.assertEqual((self.b / "03_voice_clone/model/giong_mau.wav").read_text(), "own default voice")
        self.assertFalse((self.b / "projects/hue_01").exists())
        self.assertEqual(transfer.manual_status(self.b)["projects"][0]["status"], "missing")
        shutil.copytree(self.a / "projects/hue_01", self.b / "projects/hue_01")
        shutil.copytree(self.a / "assets/insert_clips", self.b / "assets/insert_clips")
        status = transfer.manual_status(self.b)
        self.assertIn("Nguồn trailer · hue_02", status["projects"][0]["missing"])
        self.write(self.b, "projects/hue_02/02_video_tho/next.mov", "next")
        status = transfer.manual_status(self.b)
        self.assertEqual(status["projects"][0]["status"], "present")
        self.assertTrue(all(a["status"] == "present" for a in status["assets"]))
        self.write(self.b, "assets/insert_clips/intro.mp4", "other fixture")
        self.assertEqual(next(a for a in transfer.manual_status(self.b)["assets"] if a["path"].endswith(".mp4"))["status"], "different")
        self.assertNotIn("other", transfer._json(self.b / transfer.RECEIPT)["browser"])

    def test_rejects_existing_settings_project_and_unsafe_archive(self):
        self.write(self.b, "channel_profile.json", '{"channel_name":"Máy B"}')
        self.write(self.b, "projects/my_existing/02_video_tho/keep.mov", "keep me")
        with ZipFile(self.package) as zip_file:
            self.assertIn("projects/my_existing", transfer.preview_import(self.b, zip_file)["reasons"])
            with self.assertRaises(transfer.TransferError):
                transfer.import_archive(self.b, zip_file)
        self.assertEqual((self.b / "projects/my_existing/02_video_tho/keep.mov").read_text(), "keep me")
        tampered = self.root / "tampered.zip"
        with ZipFile(self.package) as source, ZipFile(tampered, "w") as archive:
            for name in source.namelist():
                archive.writestr(name, source.read(name))
            archive.writestr("payload/../escape.txt", "escape")
        with ZipFile(tampered) as zip_file, self.assertRaises(transfer.TransferError):
            transfer.read_archive(zip_file)

    def test_failed_apply_restores_modified_default_and_removes_partial_files(self):
        original = os.replace

        def fail_at_receipt(src, dest):
            if Path(dest) == self.b / transfer.RECEIPT:
                raise PermissionError("fixture: final file locked")
            return original(src, dest)

        with ZipFile(self.package) as archive, patch.object(transfer.os, "replace", side_effect=fail_at_receipt):
            with self.assertRaises(PermissionError):
                transfer.import_archive(self.b, archive)
        self.assertEqual((self.b / "03_voice_clone/model/giong_mau.wav").read_text(), "stock voice")
        self.assertFalse((self.b / "channel_profile.json").exists())
        self.assertFalse((self.b / transfer.AI_DEFAULTS).exists())
        self.assertFalse((self.b / "03_voice_clone/voices/huy.wav").exists())
        self.assertEqual(transfer.clean_install_reasons(self.b), [])

    def test_bad_checksum_is_rejected_before_any_target_file_changes(self):
        tampered = self.root / "corrupt-payload.zip"
        with ZipFile(self.package) as source, ZipFile(tampered, "w") as archive:
            for name in source.namelist():
                original = source.read(name)
                archive.writestr(name, b"x" * len(original) if name.endswith("/huy.wav") else original)
        with ZipFile(tampered) as archive, self.assertRaisesRegex(transfer.TransferError, "sai dữ liệu"):
            transfer.import_archive(self.b, archive)
        self.assertEqual(transfer.clean_install_reasons(self.b), [])
        self.assertFalse((self.b / transfer.RECEIPT).exists())
