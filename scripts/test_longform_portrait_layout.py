import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import longform_vlog as vlog


class LongformPortraitLayoutTest(unittest.TestCase):
    def test_horizontal_layout_keeps_full_portrait_and_leaves_vertical_master_unchanged(self):
        ffmpeg = vlog.find_binary("ffmpeg")
        if not ffmpeg or not vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")

        def ff(*args):
            return subprocess.check_output([ffmpeg, "-v", "error", "-y", *args])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "portrait.mp4"
            landscape = root / "landscape.mp4"
            ff("-f", "lavfi", "-i", "color=red:s=180x320:r=30:d=1", "-f", "lavfi", "-i",
               "sine=frequency=440:duration=1", "-vf", "drawbox=y=210:w=iw:h=110:c=green:t=fill",
               "-c:v", "libx264", "-c:a", "aac", str(source))
            ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1", "-c:v", "libx264", str(landscape))
            plan = {"target_duration_sec": 2, "main_window": [0, 2], "segments": [
                {"abs_path": str(path), "source": path.name, "start": 0, "duration": 1,
                 "timeline_start": i, "timeline_end": i + 1, "chapter_index": 1}
                for i, path in enumerate([source, landscape])
            ]}

            def render(aspect, name, layout=None):
                out = root / f"{name}.mp4"
                config = dict(plan, aspect_ratio=aspect, target_resolution=[320, 180] if aspect == "16:9" else [180, 320])
                if layout is not None:
                    config["portrait_landscape_layout"] = layout
                with patch.object(vlog, "_detect_h264_encoder", return_value=("libx264", ["-preset", "ultrafast"])):
                    result = vlog.render_longform_ffmpeg_vlog(config, None, None, None, out,
                                                              keep_clip_audio=True, disable_vibe_filter=True)
                self.assertTrue(result["av_audit"]["ok"], result["av_audit"])
                return out

            def sample(clip, second, x, y):
                return ff("-ss", str(second), "-i", str(clip), "-vf", f"crop=2:2:{x}:{y}",
                          "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")[:3]

            auto = {"mode": "auto", "overrides": {}}
            override = {"mode": "auto", "overrides": {source.name: "center"}}
            wide_legacy = render("16:9", "wide_legacy")
            wide_fit = render("16:9", "wide_fit", auto)
            wide_center = render("16:9", "wide_center", override)
            side = sample(wide_fit, .5, 20, 90)
            self.assertLess(max(side), 60)
            self.assertGreater(sample(wide_fit, .5, 160, 154)[1], 100)
            self.assertGreater(sample(wide_center, .5, 20, 90)[0], 150)
            self.assertEqual(sample(wide_fit, 1.5, 100, 90), sample(wide_legacy, 1.5, 100, 90))

            vertical = render("9:16", "vertical")
            vertical_with_layout = render("9:16", "vertical_with_layout", override)
            self.assertEqual(ff("-i", str(vertical), "-f", "framemd5", "-"),
                             ff("-i", str(vertical_with_layout), "-f", "framemd5", "-"))


if __name__ == "__main__":
    unittest.main()
