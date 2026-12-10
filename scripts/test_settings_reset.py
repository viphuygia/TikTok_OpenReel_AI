import io
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_settings_transfer as fixtures
from webapp import settings_reset as reset, settings_transfer as transfer


@unittest.skipUnless(shutil.which("git"), "Git is needed to recover stock settings")
class SettingsResetTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SettingsTransferTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.a, self.b = self.fixture.a, self.fixture.b
        shutil.copytree(self.a / "projects/hue_01", self.b / "projects/hue_01")
        shutil.copytree(self.a / "assets/insert_clips", self.b / "assets/insert_clips")
        self.fixture.write(self.b, "channel_profile.json", '{"channel_name":"Máy nhận cũ"}')
        self.fixture.write(self.b, "03_voice_clone/model/giong_mau.wav", "old B voice")
        self.fixture.write(self.b, "03_voice_clone/voices/custom.wav", "B custom voice")
        self.fixture.write(self.b, "03_voice_clone/model/model_last.pt", "installed weight")
        self.fixture.write(self.b, "global_banned_words.json", '["old word"]')
        self.fixture.write(self.b, "pipeline_queue_state.json", '[{"id":"old"}]')
        self.fixture.write(self.b, "06_assets_audio/bgm/custom_song.wav", "custom song")
        self.fixture.write(self.b, "06_assets_audio/bgm/stock_local.wav", "installed asset")

    def test_reset_keeps_recovery_files_then_accepts_the_original_archive(self):
        plan = reset.reset_plan(self.b)
        self.assertIn("hue_01", plan["projects"])
        backup = reset.apply_reset(self.b, plan["token"])
        self.assertEqual(self.b.parent, backup.parent.parent)
        self.assertEqual(reset.reset_receipt(self.b, plan["token"]), {"status": "complete", "backup": str(backup)})
        self.assertEqual(reset.reset_receipt(self.b, "0" * 64), {"status": "unknown"})
        prior = backup / "data"
        self.assertEqual((prior / "projects/hue_01/02_video_tho/source.mov").read_text(), "raw video")
        self.assertEqual((prior / "assets/insert_clips/intro.mp4").read_text(), "intro fixture")
        self.assertEqual((prior / "pipeline_queue_state.json").read_text(), '[{"id":"old"}]')
        self.assertEqual((prior / "03_voice_clone/model/giong_mau.wav").read_text(), "old B voice")
        self.assertEqual((prior / "06_assets_audio/bgm/custom_song.wav").read_text(), "custom song")
        self.assertTrue((backup / "HUONG_DAN_LAY_LAI.txt").exists())
        self.assertEqual((self.b / "06_assets_audio/bgm/stock_local.wav").read_text(), "installed asset")
        self.assertEqual((self.b / "03_voice_clone/model/model_last.pt").read_text(), "installed weight")
        self.assertEqual((self.b / "03_voice_clone/model/giong_mau.wav").read_text(), "stock voice")
        self.assertEqual(transfer.clean_install_reasons(self.b), [])
        self.assertEqual((self.a / "projects/hue_01/02_video_tho/source.mov").read_text(), "raw video")

        older = io.BytesIO()
        with ZipFile(self.fixture.package) as source, ZipFile(older, "w") as updated:
            for name in source.namelist():
                data = source.read(name)
                if name == transfer.MANIFEST:
                    manifest = json.loads(data)
                    manifest["revision"] = transfer.FIRST_TRANSFER_RELEASE
                    data = json.dumps(manifest).encode()
                updated.writestr(name, data)
        with ZipFile(older) as archive:
            self.assertTrue(transfer.preview_import(self.b, archive)["can_import"])
            transfer.import_archive(self.b, archive)
        self.assertEqual((self.b / "03_voice_clone/model/giong_mau.wav").read_text(), "own default voice")

    def test_reset_rejects_stale_preview_and_leaves_all_files_untouched(self):
        plan = reset.reset_plan(self.b)
        self.fixture.write(self.b, "projects/hue_01/02_video_tho/new.mov", "updated since preview")
        with self.assertRaisesRegex(transfer.TransferError, "đã thay đổi"):
            reset.apply_reset(self.b, plan["token"])
        self.assertEqual(reset.reset_receipt(self.b, plan["token"]), {"status": "unknown"})
        self.assertTrue((self.b / "projects/hue_01/02_video_tho/new.mov").exists())
        self.assertTrue((self.b / "channel_profile.json").exists())

    def test_reset_rolls_back_folder_and_voice_if_stock_restore_fails(self):
        plan = reset.reset_plan(self.b)
        original = os.replace

        def fail_when_restoring_stock(src, dst):
            if Path(dst) == self.b / "global_banned_words.json" and ".openreel-stock-" in str(src):
                raise PermissionError("fixture: restore locked")
            return original(src, dst)

        with patch.object(reset.os, "replace", side_effect=fail_when_restoring_stock):
            with self.assertRaisesRegex(transfer.TransferError, "đưa về chỗ cũ"):
                reset.apply_reset(self.b, plan["token"])
        self.assertEqual(reset.reset_receipt(self.b, plan["token"])["status"], "rolled_back")
        self.assertTrue((self.b / "projects/hue_01/02_video_tho/source.mov").exists())
        self.assertEqual((self.b / "03_voice_clone/model/giong_mau.wav").read_text(), "old B voice")
        self.assertEqual((self.b / "03_voice_clone/voices/custom.wav").read_text(), "B custom voice")
        self.assertEqual((self.b / "global_banned_words.json").read_text(), '["old word"]')
