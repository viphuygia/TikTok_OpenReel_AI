from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

import longform_vlog as vlog
from narration_alignment import align_narration_to_frames, place_visually_anchored_turns


class NarrationAlignmentTest(unittest.TestCase):
    def test_vision_requires_visible_same_chapter_evidence_and_rechecks_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip.mp4"
            path.write_bytes(b"fixture")
            plan = {"segments": [
                {"chapter_index": c, "abs_path": str(path), "start": c, "timeline_start": 10 * c, "timeline_end": 10 * c + 6}
                for c in (1, 2)
            ]}
            script = {"chapters": [{"index": c, "narration_blocks": [{"text": f"Lời thoại {c}"}]} for c in (1, 2)]}
            old_chapters = deepcopy(script["chapters"])
            old_plan = deepcopy(plan)

            def sheets(frames, folder, *, max_sheets):
                return [{"path": folder / "test.jpg", "frame_ids": frames[0]["frame_id"]}]

            def vision(prompt, images):
                self.assertEqual(len(images), 2)
                return {"image_count": 2, "response": json.dumps({"lines": [
                    {"chapter": 1, "line": 1, "status": "matched", "frame_id": "C1S1"},
                    {"chapter": 2, "line": 1, "status": "matched", "frame_id": "C1S1"},
                ]})}

            report, changed = align_narration_to_frames(script, plan, sheets, vision, lambda: None)
            self.assertTrue(changed)
            self.assertEqual([m["frame_id"] for m in report["matches"]], ["C1S1"])
            self.assertEqual(report["review"][0]["chapter"], 2)
            self.assertEqual(script["chapters"], old_chapters)
            self.assertEqual(plan, old_plan)
            with patch.object(self, "fail", side_effect=AssertionError("Identical inputs should reuse review")) as never:
                _, changed = align_narration_to_frames(script, plan, sheets, never, lambda: None)
                never.assert_not_called()
            self.assertFalse(changed)

            script["chapters"][0]["narration_blocks"][0]["text"] = "New narration"
            updated, changed = align_narration_to_frames(
                script, plan, sheets, lambda *_: {"image_count": 0, "response": "{}"}, lambda: None,
            )
            self.assertTrue(changed)
            self.assertEqual(updated["status"], "unavailable")
            self.assertEqual(updated["matches"], [])

    def test_moves_only_the_confirmed_turn_and_keeps_original_speech(self):
        baseline = [(1, 3.0, 1.0), (2, 6.0, 1.5), (3, 13.0, 1.0)]
        matches = {2: {"shown_sec": 8.0, "end_sec": 12.5}}
        result, moved, rejected = place_visually_anchored_turns(baseline, matches, 0, 20, [(8.2, 9.0)])
        self.assertEqual(result, [(1, 3.0, 1.0), (2, 9.0, 1.5), (3, 13.0, 1.0)])
        self.assertEqual((moved, rejected), (1, []))
        result, moved, rejected = place_visually_anchored_turns(baseline, matches, 0, 20, [(8, 13)])
        self.assertEqual(result, baseline)
        self.assertEqual((moved, rejected), (0, [2]))

    def test_voice_and_captions_move_together_without_changing_rate_or_duration(self):
        if not vlog.find_binary("ffmpeg"):
            self.skipTest("FFmpeg is required")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            plan = {"target_duration_sec": 30, "main_window": [0, 30],
                    "chapters": [{"index": 1, "start_sec": 0, "end_sec": 30}], "segments": []}
            script = {"chapters": [{"index": 1, "narration_blocks": [
                {"text": "Đây là chiếc ly mới", "speaker": "A", "offset_ratio": 0.12},
                {"text": "Rồi mình cùng đi tiếp", "speaker": "B", "offset_ratio": 0.75},
            ]}]}
            calls = []

            def synth(text, output, voice, rate, pitch):
                calls.append((text, voice, rate, pitch))
                samples = np.sin(np.arange(24000) * 2 * np.pi * 420 / 24000) * 0.2
                sf.write(str(output), samples, 24000)
                return True

            def place(data, name):
                with patch.object(vlog, "_synth_edge_tts_wav", side_effect=synth), \
                        patch.object(vlog._ve, "load_whisper", side_effect=RuntimeError("fixture")), \
                        patch.object(vlog, "_mix_sfx_into_master_wav", return_value=0):
                    return vlog.build_longform_voice_and_srt(
                        data, plan, out / f"{name}.wav", out / f"{name}.srt", voice_preset="edge_hoaimy_koc",
                        secondary_voice_preset="edge_namminh_review", dual_voice_mode="dialogue", voice_rate_override="+10%",
                    )

            before = place(script, "before")
            old_calls = list(calls)
            calls.clear()
            before_st = before["audio_cues"]["speaker_windows"][0][0]
            script["narration_alignment"] = {"status": "checked", "checked_lines": 2,
                                             "matches": [{"chapter": 1, "line": 1, "shown_sec": 4.9, "end_sec": 6.25}], "review": []}
            after = place(script, "after")
            self.assertEqual(calls, old_calls)
            self.assertEqual(after["narration_alignment"]["moved_lines"], 1)
            self.assertNotEqual(before_st, after["audio_cues"]["speaker_windows"][0][0])
            new_st, new_end, _ = after["audio_cues"]["speaker_windows"][0]
            self.assertGreaterEqual(new_st, 5.1)
            self.assertLessEqual(new_end, 6.55)
            self.assertAlmostEqual(after["audio_cues"]["caption_sentences"][0][0], new_st, delta=0.15)
            self.assertEqual(before["audio_cues"]["speaker_windows"][1], after["audio_cues"]["speaker_windows"][1])
            self.assertEqual(sf.info(out / "before.wav").frames, sf.info(out / "after.wav").frames)
