import subprocess
import tempfile
import unittest
from pathlib import Path

import longform_vlog


class LongformMasterTailTest(unittest.TestCase):
    def test_narration_ending_early_preserves_trailer(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")

        def generate(*args):
            subprocess.run([ffmpeg, "-v", "error", "-y", *args], check=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            voice = root / "voice.wav"
            music = root / "music.wav"
            generate(
                "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4",
                "-c:v", "libx264", str(source),
            )
            generate("-f", "lavfi", "-i", "sine=frequency=400:duration=2", str(voice))
            generate("-f", "lavfi", "-i", "sine=frequency=800:duration=4", str(music))
            plan = {
                "segments": [{}],
                "target_resolution": [320, 180],
                "target_duration_sec": 4,
                "main_window": [0, 2],
                "trailer_window": [2, 4],
                "aspect_ratio": "16:9",
                "privacy_regions": [{
                    "aspect_ratio": "16:9", "start_sec": 1, "end_sec": 2,
                    "left": 0, "top": 0, "right": 0.6, "bottom": 0.6,
                }],
            }
            for bgm in (None, music):
                with self.subTest(with_music=bgm is not None):
                    base = root / "base.mp4"
                    base.write_bytes(source.read_bytes())
                    rendered = longform_vlog.render_longform_ffmpeg_vlog(
                        plan, voice, None, bgm, root / "final.mp4",
                        bgm_volume=0.32, disable_vibe_filter=True, reuse_base_video_path=base,
                    )
                    self.assertAlmostEqual(rendered["duration_sec"], 4, delta=0.1)
                    self.assertTrue(rendered["av_audit"]["ok"], rendered["av_audit"])
                    for second, hidden in [(0.5, False), (1.5, True), (2.5, False)]:
                        pixels = subprocess.check_output([
                            ffmpeg, "-v", "error", "-ss", str(second), "-i", str(root / "final.mp4"),
                            "-vf", "crop=64:64:32:32,format=gray", "-frames:v", "1", "-f", "rawvideo", "-",
                        ])
                        self.assertEqual(max(pixels) < 5, hidden)


if __name__ == "__main__":
    unittest.main()
