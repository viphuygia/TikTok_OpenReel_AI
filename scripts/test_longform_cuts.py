import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import longform_vlog as vlog
import vlog_cuts


class VlogCutsTest(unittest.TestCase):
    def test_linked_turbo_retains_vibe_shot_preferences(self):
        comedy = vlog.get_vibe_editing_profile("pov_comedy", "turbo")
        trend = vlog.get_vibe_editing_profile("creative_internet", "turbo")
        self.assertNotEqual(vlog_cuts.shot_seconds("linked", comedy),
                            vlog_cuts.shot_seconds("linked", trend))
        for profile in (comedy, trend):
            self.assertEqual(vlog_cuts.shot_seconds("slow", profile), 7.0)
            self.assertGreaterEqual(profile["sentence_pause_sec"], 0.15)
            self.assertLessEqual(profile["sentence_pause_sec"], 0.22)
            self.assertGreaterEqual(profile["word_multiplier"], 1.9)

    def test_overview_sfx_mixes_in_normal_and_flash_modes(self):
        import numpy as np

        segments = [{"is_overview": True, "timeline_start": t} for t in (0, 1, 2)]
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "master.wav"
            effect = Path(tmp) / "effect.wav"
            sr = 8000
            vlog.sf.write(effect, np.ones(sr // 3) * .25, sr)
            for flash in (False, True):
                events = vlog._overview_sfx([0, 4], segments, flash, "pov_comedy")
                for level in ("off", "subtle", "balanced"):
                    with self.subTest(flash=flash, level=level):
                        vlog.sf.write(master, np.zeros(sr * 6), sr)
                        filtered = vlog._filter_longform_sfx(events, [(1., 1.5)], 6., level)
                        assets = {event["sfx"]: effect for event in events}
                        with patch("generate_audio_assets.ensure_audio_assets", return_value=assets):
                            mixed = vlog._mix_sfx_into_master_wav(master, filtered)
                        samples, _ = vlog.sf.read(master)
                        if level == "off":
                            self.assertEqual(mixed, 0)
                            self.assertFalse(samples.any())
                        else:
                            self.assertGreaterEqual(mixed, 2)
                            self.assertTrue(samples.any())
                            self.assertFalse(samples[sr:sr * 3 // 2].any())
                            self.assertEqual(filtered[0]["sfx"], "whoosh")

    def test_remix_reuses_clean_narration_and_can_turn_effects_off(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as tmp:
            clean, mixed, effect = (Path(tmp) / name for name in ("clean.wav", "mixed.wav", "effect.wav"))
            sr = 8000
            vlog.sf.write(clean, np.ones(sr * 3) * .1, sr)
            vlog.sf.write(effect, np.ones(sr // 3) * .25, sr)
            cue = {"caption_sentences": [[0, .5, "test narration"]]}
            recipe = {"events": [{"time_sec": 1., "sfx": "pop", "gain": .5}],
                      "protected": [(0., .5)], "duration": 3., "extra_punch_times": []}
            clean_bytes = clean.read_bytes()
            with patch("generate_audio_assets.ensure_audio_assets", return_value={"pop": effect}):
                cues, count = vlog.remix_longform_sfx(clean, mixed, recipe, "balanced", cue)
                self.assertEqual(count, 1)
                self.assertTrue(cues["punch_zooms"])
                self.assertNotEqual(mixed.read_bytes(), clean_bytes)
                self.assertEqual(clean.read_bytes(), clean_bytes)
                cues, count = vlog.remix_longform_sfx(clean, mixed, recipe, "off", cues)
                self.assertEqual(count, 0)
                self.assertFalse(cues["punch_zooms"])
                self.assertEqual(cues["caption_sentences"], cue["caption_sentences"])
                self.assertEqual(mixed.read_bytes(), clean_bytes)

    def test_static_angle_and_dialogue(self):
        import numpy as np
        frames = np.zeros((900,160),dtype=np.uint8)
        frames[500:] = 150
        shots = [(20,2),(60,2),(90,2),(510,2),(700,2)]
        selected = vlog_cuts.diverse_shots(frames,shots,[dict(start=60,end=62),dict(start=90,end=92)])
        self.assertEqual(selected,[(60,2),(90,2),(700,2)])
        self.assertFalse(vlog_cuts.source_warning(600))
        self.assertTrue(vlog_cuts.source_warning(601))
        self.assertTrue(vlog_cuts.source_warning(450,1000))

    def test_source_budget_and_auto(self):
        import numpy as np
        clips = [dict(abs_path=name,rel_path=name,duration_sec=900,order=i) for i,name in enumerate(("a","b"),1)]
        with patch.object(vlog,"analyze_project_media_intel",return_value={}), patch.object(
                vlog,"_snap_segments_to_speech_pauses"), patch.object(vlog_cuts,"source_samples",
                return_value=np.full((900,160),110,dtype=np.uint8)):
            for mode in ("auto","proportional","15"):
                clips[0]["clip_rule"] = dict(cut=mode)
                clips[1]["clip_rule"] = dict(cut="proportional")
                plan = vlog.build_longform_timeline_plan(clips,target_duration_sec=180,overview_enabled=False)
                first = [s for s in plan["segments"] if s["source"]=="a"]
                if mode == "auto":
                    self.assertEqual(len(first),1)
                elif mode == "15":
                    self.assertLessEqual(sum(s["duration"] for s in first),15.01)
                else:
                    self.assertGreater(len(first),5)

    def test_close_duration_budget_and_no_padding(self):
        clips = [dict(abs_path=f"clip{i}", rel_path=f"clip{i}", order=i, duration_sec=8)
                 for i in range(1, 81)]
        with patch.object(vlog, "analyze_project_media_intel", return_value={}), patch.object(
                vlog, "_snap_segments_to_speech_pauses"), patch.object(vlog, "_pick_best_visual_start",
                                                                     side_effect=lambda path, start, end, duration: start):
            close = vlog.build_longform_timeline_plan(clips, 120, close_duration=True, external_insert_sec=8)
            old = vlog.build_longform_timeline_plan(clips, 120)
            short = vlog.build_longform_timeline_plan(clips[:3], 120, close_duration=True)
            autofit = vlog.build_longform_timeline_plan(clips[:3], 120, auto_fit_duration=True, close_duration=True)
        self.assertEqual(close["requested_total_sec"], 120)
        self.assertLessEqual(abs(close["target_duration_sec"] + 8 - 120), 10)
        indices = {shot["clip_order"] for shot in close["segments"]}
        for start in range(1, 81, 10):
            self.assertTrue(indices.intersection(range(start, start + 10)), f"Mất đoạn từ clip {start}")
        self.assertGreater(old["target_duration_sec"], 130)
        self.assertLessEqual(short["target_duration_sec"], 24)
        self.assertIsNone(autofit["requested_total_sec"])
        self.assertEqual([x["clip_order"] for x in close["segments"]],
                         sorted(x["clip_order"] for x in close["segments"]))

    def test_single_45_minute_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.mp4"
            subprocess.run([vlog.find_binary("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=96x54:rate=1:duration=2700", "-g", "2",
                            "-c:v", "libx264", "-preset", "ultrafast", str(path)], check=True)
            clip = dict(abs_path=str(path), rel_path=path.name, duration_sec=2700, order=1)
            with patch.object(vlog, "analyze_project_media_intel", return_value={}):
                plan = vlog.build_longform_timeline_plan([clip], target_duration_sec=600,
                    target_shot_sec=2.1, overview_enabled=False, cache_dir=Path(tmp))
            shots = plan["segments"]
            self.assertGreater(len(shots), 16)
            self.assertGreater(shots[-1]["end"], 2650)
            self.assertAlmostEqual(sum(s["duration"] for s in shots), 600, delta=3)
            self.assertTrue(all(a["end"] <= b["start"] for a,b in zip(shots, shots[1:])))
            with patch.object(vlog_cuts, "samples", side_effect=AssertionError):
                self.assertGreater(len(vlog_cuts.source_samples(path, tmp, "ffmpeg", None)), 2600)

    def test_hold_preserves_chapter_and_original_speech(self):
        shots = [dict(start=0, end=3, duration=3, timeline_start=3*i, timeline_end=3*i+3,
                      chapter_index=1, hold_room=1) for i in range(2)]
        shots[1]["has_speech"] = True
        self.assertFalse(vlog_cuts.hold_shot(shots, 0, 1))
        shots[1]["has_speech"] = False
        report = {"visual_holds": [[1, 1, 3, 1]]}
        vlog_cuts.align_picture({"segments": shots}, report, [{"shown_sec": 3.5}])
        self.assertEqual(shots[0]["duration"], 3)
        vlog_cuts.align_picture({"segments": shots}, report, [])
        self.assertEqual([s["duration"] for s in shots], [4, 2])
        self.assertEqual(shots[0]["timeline_end"], shots[1]["timeline_start"])
        self.assertEqual(shots[1]["timeline_end"], 6)

    def test_director_chooses_only_offered_b_roll(self):
        shot = dict(start=1, end=4, duration=3, clip_duration_sec=15, timeline_start=0,
                    timeline_end=3, abs_path="a.mp4", chapter_index=1, hold_room=6)
        dialogue = dict(shot, has_speech=True)
        with patch.object(vlog, "_build_batch_contact_sheets", return_value=[
                dict(frame_ids="P1A, P1B", path=Path("sheet.jpg"))]):
            count = vlog.choose_story_shots({"segments": [shot, dialogue]}, "", "movie_recap",
                lambda *_: {"response": '{"use_b":[1,1,2,99]}'}, lambda: None)
        self.assertEqual(count, 1)
        self.assertEqual((shot["start"], shot["end"], dialogue["start"]), (4, 7, 1))
