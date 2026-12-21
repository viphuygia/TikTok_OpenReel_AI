import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import longform_vlog
from source_audio import classify_audio, treatment_windows


class LongformMasterTailTest(unittest.TestCase):
    def test_flexible_ducks_original_audio_and_recovers_after_voice(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")
        import numpy as np

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, voice, output = (root / name for name in ("base.mp4", "voice.wav", "out.mp4"))
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=5",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
                            "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=900:duration=2",
                            "-af", "apad=whole_dur=5", str(voice)], check=True)
            plan = {"segments": [{"abs_path": str(source), "timeline_start": 0, "timeline_end": 5}],
                    "target_resolution": [320, 180], "target_duration_sec": 5, "aspect_ratio": "16:9"}
            result = longform_vlog.render_longform_ffmpeg_vlog(
                plan, voice, None, None, output, keep_clip_audio=True, clip_audio_mode="flexible",
                reuse_base_video_path=source,
            )
            self.assertTrue(result["av_audit"]["ok"], result["av_audit"])
            audio = np.frombuffer(subprocess.check_output([
                ffmpeg, "-v", "error", "-i", str(output), "-vn", "-ac", "1", "-ar", "8000",
                "-f", "f32le", "-"]), dtype="<f4")
            projection = np.exp(-2j * np.pi * 440 * np.arange(4000) / 8000)
            under_voice = abs(audio[8000:12000] @ projection)
            after_voice = abs(audio[28000:32000] @ projection)
            self.assertGreater(under_voice, .05 * after_voice)
            self.assertLess(under_voice, .85 * after_voice)

    def test_music_meter_reports_each_chapter(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "scene.mp4"
            music = root / "music.wav"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "color=c=blue:s=320x180:r=30:d=8", "-c:v", "libx264", str(src)], check=True)
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=8", str(music)], check=True)
            plan = {"segments": [{"abs_path": str(src), "start": 0, "duration": 8}],
                    "chapters": [{"index": 1, "start_sec": 0, "end_sec": 4},
                                 {"index": 2, "start_sec": 4, "end_sec": 8}],
                    "target_resolution": [320, 180], "target_duration_sec": 8, "aspect_ratio": "16:9"}
            result = longform_vlog.render_longform_ffmpeg_vlog(
                plan, None, None, music, root / "out.mp4", keep_clip_audio=False,
                bgm_volume=.2, disable_vibe_filter=True,
            )
            levels = result["audio_mix"]["bgm_chapters_after_duck"]
            self.assertEqual([row["chapter"] for row in levels], [1, 2])
            self.assertTrue(all(-75 < row["rms_dbfs"] < 0 for row in levels))

    def test_original_color_default_preserves_source_chroma_and_invalidates_vibe_cache(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")

        def chroma(clip):
            raw = subprocess.check_output([
                ffmpeg, "-v", "error", "-ss", "1", "-i", str(clip), "-frames:v", "1",
                "-pix_fmt", "yuv420p", "-f", "rawvideo", "-",
            ])
            self.assertEqual(len(raw), 320 * 180 * 3 // 2)
            return raw[-320 * 180 // 8]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source.mp4"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "color=c=red:s=320x180:r=30:d=2", "-c:v", "libx264", str(src)], check=True)
            plan = {"segments": [{"abs_path": str(src), "start": 0, "duration": 2}],
                    "target_resolution": [320, 180], "target_duration_sec": 2, "aspect_ratio": "16:9"}
            for name, options in (("vibe", {"disable_vibe_filter": False}), ("original", {})):
                base = root / f"{name}-base.mp4"
                longform_vlog.render_longform_ffmpeg_vlog(
                    plan, None, None, None, root / f"{name}.mp4", color_preset="natural",
                    resume_cache_dir=root / "cache", save_base_video_path=base, **options,
                )
                delta = abs(chroma(base) - chroma(src))
                if name == "original":
                    self.assertLessEqual(delta, 1)
                else:
                    self.assertGreater(delta, 1)

    def test_stationary_hum_with_speech_is_a_review_item(self):
        import numpy as np

        samples = 0.1 * np.sin(2 * np.pi * 60 * np.arange(8000 * 5) / 8000)
        clean = classify_audio(samples, [])
        self.assertEqual(len(clean), 1)
        self.assertEqual(treatment_windows({"marks": clean})[0]["action"], "notch")
        protected = classify_audio(samples, [(0, 5)])
        self.assertTrue(protected[0]["speech"])
        self.assertEqual(treatment_windows({"marks": protected}), [])

    def test_source_treatment_respects_clip_window_and_raw_audio_mode(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")
        import numpy as np

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source.mp4"
            subprocess.run([
                ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=5",
                "-f", "lavfi", "-i", "sine=frequency=600:duration=5", "-c:v", "libx264", "-c:a", "aac", str(src),
            ], check=True)
            plan = {"segments": [{"abs_path": str(src), "start": 1, "duration": 4}],
                    "target_resolution": [320, 180], "target_duration_sec": 4, "aspect_ratio": "16:9",
                    "source_audio_treatments": {str(src): [{"start": 2, "end": 4, "action": "lower"}]}}
            for mode in ("auto_duck", "raw_full"):
                base = root / f"{mode}-base.mp4"
                result = longform_vlog.render_longform_ffmpeg_vlog(
                    plan, None, None, None, root / f"{mode}.mp4", keep_clip_audio=True,
                    clip_audio_mode=mode, disable_vibe_filter=True, save_base_video_path=base,
                )
                self.assertTrue(result["av_audit"]["ok"])

                def amplitude(second):
                    data = subprocess.check_output([
                        ffmpeg, "-v", "error", "-ss", str(second), "-i", str(base),
                        "-t", "0.2", "-map", "0:a:0", "-f", "f32le", "-",
                    ])
                    return np.sqrt(np.mean(np.frombuffer(data, dtype="<f4") ** 2))

                if mode == "auto_duck":
                    self.assertLess(amplitude(1.4), amplitude(0.4) * 0.4)
                    self.assertAlmostEqual(amplitude(3.4), amplitude(0.4), delta=0.007)
                else:
                    self.assertAlmostEqual(amplitude(1.4), amplitude(0.4), delta=0.007)

    def test_contact_sheet_budget_keeps_later_chapters(self):
        from PIL import Image

        def extract_fixture(_clip, _duration, output, *, seek_sec=None):
            Image.new("RGB", (48, 32), "#728041").save(output, "JPEG")
            return True

        specs = [
            {"frame_id": f"C{chapter}F{frame}", "chapter_index": chapter}
            for chapter in range(1, 7) for frame in range(1, 5)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                longform_vlog, "_extract_clip_preview_frame_jpg", side_effect=extract_fixture):
            sheets = longform_vlog._build_batch_contact_sheets(specs, Path(tmp))
        self.assertEqual(len(sheets), 2)
        self.assertEqual({chapter for sheet in sheets for chapter in sheet["chapters"]}, set(range(1, 7)))
        self.assertEqual(sum(len(sheet["frame_ids"].split(",")) for sheet in sheets), 16)

    def test_vibes_keep_only_explicit_static_overlays(self):
        static_assets = {
            "retro_nostalgia": ("paper_texture_warm.png", 0.12),
            "daily_story": ("paper_texture_warm.png", 0.12),
            "detective_mystery": ("grid_hud_overlay.png", 0.15),
            "field_report": ("grid_hud_overlay.png", 0.15),
            "rpg_quest": ("grid_hud_overlay.png", 0.15),
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(longform_vlog, "PROJECT_ROOT", Path(tmp)):
            overlays = Path(tmp) / "assets" / "overlays"
            overlays.mkdir(parents=True)
            for asset in ("paper_texture_warm.png", "grid_hud_overlay.png", "light_leak_warm.mp4", "light_leak_cool.mp4"):
                (overlays / asset).touch()
            for vibe in {*longform_vlog.VIBE_EDITING_PROFILES, *static_assets, "unknown_vibe"}:
                with self.subTest(vibe=vibe):
                    asset, opacity = static_assets.get(vibe, (None, 0.0))
                    self.assertEqual(longform_vlog._resolve_vibe_overlay_asset(vibe), (overlays / asset if asset else None, opacity))

    def test_chapter_start_preserves_footage_color(self):
        ffmpeg = longform_vlog.find_binary("ffmpeg")
        if not ffmpeg or not longform_vlog.find_binary("ffprobe"):
            self.skipTest("FFmpeg and FFprobe are required")

        def pixel_at(path, second):
            return subprocess.check_output([
                ffmpeg, "-v", "error", "-ss", str(second), "-i", str(path),
                "-vf", "scale=1:1,format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-",
            ])

        for aspect, vibe, width, height, color in (
            ("9:16", "pov_comedy", 180, 320, "0x43A3BE"),
            ("16:9", "cinematic_deep", 320, 180, "0x965CBD"),
        ):
            with self.subTest(aspect=aspect, vibe=vibe), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                base, output = root / "base.mp4", root / "final.mp4"
                subprocess.run([
                    ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={width}x{height}:r=30:d=4",
                    "-f", "lavfi", "-i", "sine=frequency=400:duration=4", "-c:v", "libx264", "-c:a", "aac", str(base),
                ], check=True)
                plan = {
                    "segments": [{}],
                    "target_resolution": [width, height],
                    "target_duration_sec": 4,
                    "main_window": [0, 4],
                    "chapters": [{"start_sec": 0, "end_sec": 1}, {"start_sec": 1, "end_sec": 4}],
                    "aspect_ratio": aspect,
                }
                rendered = longform_vlog.render_longform_ffmpeg_vlog(
                    plan, None, None, None, output, keep_clip_audio=True,
                    content_vibe=vibe, reuse_base_video_path=base,
                )
                self.assertTrue(rendered["av_audit"]["ok"], rendered["av_audit"])
                for second in (0.6, 1.5, 3.2):
                    with self.subTest(second=second):
                        source_pixel = pixel_at(base, second)
                        rendered_pixel = pixel_at(output, second)
                        self.assertEqual(len(rendered_pixel), 3)
                        for source, actual in zip(source_pixel, rendered_pixel):
                            self.assertAlmostEqual(actual, source, delta=4)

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
