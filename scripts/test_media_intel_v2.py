import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import director_services  # noqa: E402
import longform_vlog  # noqa: E402


class MediaIntelV2Tests(unittest.TestCase):
    def test_compute_audio_energy_profile_signals(self) -> None:
        empty_prof = longform_vlog.compute_audio_energy_profile(np.array([], dtype=np.float32))
        self.assertEqual(empty_prof["silence_ratio"], 1.0)
        self.assertFalse(empty_prof["high_energy"])
        self.assertFalse(math.isnan(empty_prof["rms_db"]))

        silent_prof = longform_vlog.compute_audio_energy_profile(np.zeros(16000, dtype=np.float32), sample_rate=16000)
        self.assertEqual(silent_prof["silence_ratio"], 1.0)
        self.assertFalse(silent_prof["high_energy"])

        t = np.linspace(0.0, 1.0, 16000, endpoint=False, dtype=np.float32)
        loud = 0.5 * np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32)
        loud_prof = longform_vlog.compute_audio_energy_profile(loud, sample_rate=16000)
        self.assertEqual(loud_prof["silence_ratio"], 0.0)
        self.assertTrue(loud_prof["high_energy"])
        self.assertGreater(loud_prof["rms_db"], -15.0)

        half = np.concatenate([np.zeros(8000, dtype=np.float32), loud[:8000]])
        half_prof = longform_vlog.compute_audio_energy_profile(half, sample_rate=16000)
        self.assertGreaterEqual(half_prof["silence_ratio"], 0.45)
        self.assertLessEqual(half_prof["silence_ratio"], 0.55)

    def test_v1_cache_backward_compatible_without_retranscribe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clip = root / "clip01.mp4"
            clip.write_bytes(b"fake_video")
            st = clip.stat()
            ws = root / "04_workspace"
            ws.mkdir()
            cache_key = f"clip01.mp4|{st.st_size}|{st.st_mtime_ns}"
            (ws / "_media_intel_cache.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "clips": {
                            cache_key: {
                                "clip_name": "clip01.mp4",
                                "duration_sec": 6.0,
                                "sharpness": 80.0,
                                "brightness": 115.0,
                                "is_trash": False,
                                "has_audio": True,
                                "speech_segments": [{"start": 0.0, "end": 1.5, "text": "Xin chào"}],
                                "speech_sec": 1.5,
                                "foreground_v2": {"regions": []},
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            with patch("longform_vlog.find_binary", side_effect=AssertionError("Should not invoke ffmpeg/ffprobe")):
                res = longform_vlog.analyze_project_media_intel(
                    [{"abs_path": str(clip), "rel_path": "clip01.mp4", "duration_sec": 6.0}],
                    cache_dir=ws,
                )
            self.assertIn(str(clip), res)
            self.assertEqual(res[str(clip)]["speech_sec"], 1.5)

    def test_build_scene_inspection_sheet_and_service(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "proj_inspect"
            (proj / "02_video_tho").mkdir(parents=True)
            (proj / "04_workspace").mkdir(parents=True)
            clip = proj / "02_video_tho" / "hook.mp4"
            clip.write_bytes(b"mp4")

            def fake_extract(_abs_path, _dur, out_jpg, seek_sec=None):
                Image.new("RGB", (80, 45), (30, 120, 200)).save(str(out_jpg), format="JPEG")
                return True

            svc = director_services.MediaIntelService(projects_root=root)
            with patch("longform_vlog._extract_clip_preview_frame_jpg", side_effect=fake_extract):
                out = svc.build_scene_inspection("proj_inspect", "hook.mp4", sample_fractions=(0.1, 0.5, 0.9))

            self.assertTrue(Path(out["image_path"]).exists())
            self.assertEqual(len(out["frames"]), 3)
            self.assertEqual(out["frames"][0]["frame_id"], "T1")

            with self.assertRaises(ValueError):
                svc.build_scene_inspection("proj_inspect", "../evil.mp4")


if __name__ == "__main__":
    unittest.main()
