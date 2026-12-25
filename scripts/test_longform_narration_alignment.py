from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

import longform_vlog as vlog
from narration_alignment import align_narration_to_frames, place_visually_anchored_turns, review_added_narration
from narration_coverage import apply_gap_suggestions, is_empty_commentary, measure_narration, original_speech_windows, prune_narration


class NarrationAlignmentTest(unittest.TestCase):
    def test_dense_discussion_survives_when_a_visual_fill_fails_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "source.mp4"
            clip.touch()
            plan = {"chapters": [{"index": 1, "start_sec": 0, "end_sec": 28}],
                    "segments": [{"chapter_index": 1, "abs_path": str(clip), "timeline_start": 0, "timeline_end": 6}]}
            script = {"chapters": [{"index": 1, "narration_blocks": [
                {"text": "Từ cảng Phan Thiết, cả nhà đón tàu.", "offset_ratio": 0.05}
            ]}]}
            slots = [{"slot": n, "index": 1, "start_sec": start, "end_sec": start + 6}
                     for n, start in enumerate((7, 14, 21), 1)]
            suggestions = [
                {"slot": 1, "kind": "visual", "text": "Đây là lúc chiếc thuyền rời bến."},
                {"slot": 2, "kind": "contextual", "text": "Nếu chỉ được mang một món lên đảo, em chọn gì?"},
                {"slot": 3, "kind": "contextual", "text": "Rõ ghê. Mới đổi góc, tôi thấy mỗi màu trắng.[SFX:boing]"},
            ]
            self.assertTrue(is_empty_commentary(suggestions[2]["text"]))
            self.assertEqual(apply_gap_suggestions(script, suggestions, slots, plan), 2)
            report, _ = align_narration_to_frames(
                script, plan,
                lambda frames, path, **kw: [{"path": path / "frame.jpg", "frame_ids": "C1S1"}],
                lambda *_: {"image_count": 1, "response": json.dumps({"lines": [
                    {"chapter": 1, "line": 1, "status": "matched", "frame_id": "C1S1"},
                    {"chapter": 1, "line": 2, "status": "matched", "frame_id": "C1S1"},
                    {"chapter": 1, "line": 3, "status": "general"},
                ]})},
                lambda: None,
            )
            self.assertEqual([match["line"] for match in report["matches"]], [1])
            self.assertEqual(report["review"][0]["line"], 2)
            self.assertEqual(report["contextual"], [{"chapter": 1, "line": 3}])
            self.assertEqual(prune_narration(script, report, lambda _, line, __: line == 2), 1)
            self.assertEqual(report["contextual"], [{"chapter": 1, "line": 2}])
            self.assertEqual(script["chapters"][0]["narration_blocks"][1]["text"], suggestions[1]["text"])
            self.assertNotIn("key", report)

    def test_incremental_alignment_sends_only_new_lines_and_preserves_previous_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "clip.mp4"
            source.touch()
            script = {"chapters": [
                {"index": idx, "narration_blocks": [{"text": f"Câu {line} chương {idx}"} for line in range(1, 5)]}
                for idx in range(1, 7)
            ]}
            plan = {"segments": [
                {"chapter_index": idx, "abs_path": str(source), "timeline_start": idx * 10, "timeline_end": idx * 10 + 8}
                for idx in range(1, 7)
            ]}
            def sheets(frames, folder, **kwargs):
                return [{"path": folder / "frames.jpg", "frame_ids": frames[0]["frame_id"]}]

            prompts = []
            def vision(prompt, images):
                data = json.loads(prompt.split("\n")[-1])
                prompts.append((data, len(images)))
                return {"image_count": len(images), "response": json.dumps({"lines": [
                    {"chapter": int(idx), "line": row["line"], "status": "general"}
                    for idx, rows in data["chapters"].items() for row in rows
                ]})}

            previous, _ = align_narration_to_frames(script, plan, sheets, vision, lambda: None)
            self.assertEqual(len(prompts), 3)
            self.assertEqual(previous["checked_lines"], 24)
            cache_hits = []
            align_narration_to_frames(script, plan, sheets, vision, lambda: None, on_cache_hit=lambda: cache_hits.append(True))
            self.assertEqual(cache_hits, [True])
            self.assertEqual(len(prompts), 3)

            original = deepcopy(previous)
            report, _ = align_narration_to_frames(script, plan, sheets, vision, lambda: None, positions={(5, 3)})
            self.assertEqual(len(prompts), 4)
            data, image_count = prompts[-1]
            self.assertEqual(image_count, 1)
            self.assertEqual(list(data["chapters"]), ["5"])
            self.assertEqual([row["line"] for row in data["chapters"]["5"]], [3])
            self.assertEqual([row["line"] for row in data["context_only"]["5"]], [2, 4])
            self.assertEqual(report["contextual"], [{"chapter": 5, "line": 3}])
            self.assertEqual(script["narration_alignment"], original)

    def test_added_narration_checks_only_unresolved_lines_once(self):
        approved = {"chapter": 1, "line": 1}
        rejected = {"chapter": 1, "line": 2}
        recovered = {"chapter": 1, "line": 3}
        requests = []

        def review(positions, retry):
            requests.append((positions, retry))
            if retry:
                return {"matches": [], "review": [], "contextual": [recovered]}
            return {"matches": [approved], "review": [rejected], "contextual": []}

        merged, remaining = review_added_narration({(1, i) for i in range(1, 5)}, review)
        self.assertEqual(requests, [({(1, 1), (1, 2), (1, 3), (1, 4)}, False), ({(1, 3), (1, 4)}, True)])
        self.assertEqual(remaining, {(1, 4)})
        self.assertEqual(merged, {"matches": [approved], "review": [rejected], "contextual": [recovered]})

        with patch.object(self, "fail", return_value={"matches": [], "review": [rejected], "contextual": []}) as complete:
            _, remaining = review_added_narration({(1, 2)}, complete)
            complete.assert_called_once_with({(1, 2)}, False)
            self.assertFalse(remaining)

    def test_failed_batch_or_invalid_frame_is_not_a_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            source.touch()
            script = {"chapters": [
                {"index": idx, "narration_blocks": [{"text": f"Câu mới chương {idx}"}]}
                for idx in (1, 2, 3)
            ]}
            plan = {"segments": [
                {"chapter_index": idx, "abs_path": str(source), "timeline_start": idx * 10,
                 "timeline_end": idx * 10 + 8} for idx in (1, 2, 3)
            ]}
            requests = []

            def sheets(frames, folder, **kwargs):
                return [{"path": folder / "frames.jpg", "frame_ids": frames[0]["frame_id"]}]

            def review(positions, retry):
                requests.append((positions, retry))

                def vision(prompt, images):
                    data = json.loads(prompt.splitlines()[-1])
                    if not retry and "1" in data["chapters"]:
                        raise RuntimeError("mock timeout")
                    return {"image_count": len(images), "response": json.dumps({"lines": [
                        {"chapter": int(idx), "line": 1,
                         "status": "general" if retry else "matched", "frame_id": "missing"}
                        for idx in data["chapters"]
                    ]})}

                report, _ = align_narration_to_frames(script, plan, sheets, vision, lambda: None, positions=positions)
                return report

            positions = {(1, 1), (2, 1), (3, 1)}
            merged, remaining = review_added_narration(positions, review)
            self.assertEqual(requests, [(positions, False), (positions, True)])
            self.assertFalse(merged["review"])
            self.assertEqual(len(merged["contextual"]), 3)
            self.assertFalse(remaining)

    def test_overview_moves_protected_speech_with_its_clip(self):
        clips = [{"abs_path": "garden.mp4", "rel_path": "garden.mp4", "duration_sec": 110, "order": 1}]
        intel = {"garden.mp4": {"speech_segments": [{"start": 1, "end": 104, "text": "Lời hiện trường"}]}}
        with patch.object(vlog, "analyze_project_media_intel", return_value=intel):
            plan = vlog.build_longform_timeline_plan(clips, 100, overview_enabled=True, overview_duration_sec=5)
        self.assertEqual(plan["overview_window"], [0, 5])
        speech = original_speech_windows(plan, True)
        self.assertTrue(speech)
        for seg in plan["segments"]:
            for left, right in seg.get("speech_windows_tl", []):
                self.assertLessEqual(seg["timeline_start"], left)
                self.assertLessEqual(right, seg["timeline_end"])
        self.assertGreaterEqual(min(left for left, _ in speech), 5)
        self.assertEqual(original_speech_windows(plan, False), [])

    def test_dense_report_exposes_shorter_slots_without_counting_raw_speech(self):
        chapters = [{"index": 1, "start_sec": 0, "end_sec": 15}]
        coverage = measure_narration(chapters, [(1, 3), (9, 10)], [(4, 8)], {}, 15, 2, 2, True)
        self.assertEqual(coverage["eligible_sec"], 11)
        self.assertEqual(coverage["broll_ai_sec"], 3)
        self.assertEqual(coverage["broll_pct"], 27.3)
        self.assertEqual(coverage["chapters"][0]["gaps"], [])
        self.assertIn({"start_sec": 10, "end_sec": 15}, coverage["chapters"][0]["fill_windows"])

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

    def test_flexible_single_f5_teaser_with_local_stub(self):
        from unittest.mock import Mock
        if not vlog.find_binary("ffmpeg"):
            self.skipTest("FFmpeg is required")
        model = Mock()
        model.infer.return_value = (.2*np.sin(np.arange(24000)*.11), 24000, None)
        plan = {"target_duration_sec": 30, "main_window": [5, 30], "flexible_audio_version": 3,
                "overview_window":[0,5], "chapters":[{"index":1,"start_sec":5,"end_sec":30}], "segments":[]}
        script = {"overview_hook":"Cả nhà đi tiệc", "chapters":[{"index":1,
                  "narration_blocks":[{"text":"Đi cùng nhau nào"}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            ref = out/"sample.wav"
            ref.with_suffix(".txt").write_text("Xin chào.", encoding="utf-8")
            with patch.multiple(vlog._ve, resolve_voice_preset=Mock(return_value={"tts_engine":"f5_tts"}),
                     acting_refs=Mock(return_value={}), find_ref_audio=Mock(return_value=ref),
                     normalize_reference_audio=Mock(return_value=(ref,False)), get_cached_f5_model=Mock(return_value=model),
                     release_f5_if_needed=Mock(), load_whisper=Mock(side_effect=RuntimeError("fixture"))), \
                    patch.object(vlog, "_synth_edge_tts_wav", side_effect=AssertionError("unexpected fallback")), \
                    patch.object(vlog, "_mix_sfx_into_master_wav", return_value=0):
                result = vlog.build_longform_voice_and_srt(script,plan,out/"voice.wav",out/"voice.srt",
                                                           voice_preset="f5_test",pacing_preset="turbo")
            self.assertEqual(model.infer.call_count,2)
            self.assertEqual(result["placed_blocks"],2)
            self.assertEqual(result["narration_coverage"]["missing_turns"],[])

    def test_flexible_teasers_and_chapter_go_through_voice_and_subtitles(self):
        if not vlog.find_binary("ffmpeg"):
            self.skipTest("FFmpeg is required")
        plan = {"target_duration_sec": 36, "main_window": [5, 31], "flexible_audio_version": 3,
                "overview_window": [0, 5], "overview_mode": "trailer_montage", "trailer_window": [31, 36],
                "chapters": [{"index": 1, "start_sec": 5, "end_sec": 31}], "segments": []}
        script = {"overview_hook": "Cả nhà đi tiệc", "trailer_hook": "Hẹn gặp lần sau",
                  "chapters": [{"index": 1, "narration_blocks": [
                      {"text": "Chờ mãi mới tới", "speaker": "A"},
                      {"text": "Đói bụng quá rồi", "speaker": "B"}]}]}
        def synth(text, output, *args):
            sf.write(str(output), .2*np.sin(np.arange(24000)*.11), 24000)
            return True
        with tempfile.TemporaryDirectory() as tmp, patch.object(vlog, "_synth_edge_tts_wav", side_effect=synth), \
                patch.object(vlog._ve, "load_whisper", side_effect=RuntimeError("fixture")), \
                patch.object(vlog, "_mix_sfx_into_master_wav", return_value=0):
            out = Path(tmp)
            def build():
                return vlog.build_longform_voice_and_srt(
                    script, plan, out/"voice.wav", out/"voice.srt", pacing_preset="turbo",
                    secondary_voice_preset="edge_namminh_review", dual_voice_mode="dialogue")
            result = build()
            self.assertEqual(result["placed_blocks"], 4)
            self.assertEqual(result["narration_coverage"]["missing_turns"], [])
            cues = result["audio_cues"]["speaker_windows"]
            self.assertEqual([cue[2] for cue in cues], [0, 0, 1, 0])
            self.assertLessEqual(cues[0][1], 5)
            self.assertGreaterEqual(cues[-1][0], 31)
            captions = (out/"voice.srt").read_text(encoding="utf-8-sig")
            for key in ("overview_hook", "trailer_hook"):
                self.assertIn(script[key], captions)
            plan.update(overview_mode="flash_cut", trailer_window=[35.4, 36])
            result = build()
            self.assertEqual(result["narration_coverage"]["missing_turns"], [[999, 1]])
            self.assertEqual(result["placed_blocks"], 3)
            script["chapters"][0]["index"] = 999
            with self.assertRaises(ValueError):
                build()

    def test_group_dialogue_keeps_four_speakers_in_flexible_audio_and_cues(self):
        plan = {"target_duration_sec": 30, "main_window": [0, 30], "flexible_audio_version": 3,
                "chapters": [{"index": 1, "start_sec": 0, "end_sec": 30}], "segments": []}
        script = {"dialogue_guests": [
            {"name": "An", "voice_preset": "edge_hoaimy_story"},
            {"name": "Bình", "voice_preset": "edge_namminh_warm"},
        ], "chapters": [{"index": 1, "narration_blocks": [
            {"speaker": slot, "text": line}
            for slot, line in zip("ACDB", ("Đến rồi.", "Ủa?", "Khoan đã.", "Mọi người chờ mình với."))
        ]}]}

        def synth(text, output, *args):
            sf.write(str(output), .2 * np.sin(np.arange(24000) * .11), 24000)
            return True

        with tempfile.TemporaryDirectory() as tmp, patch.object(vlog, "_synth_edge_tts_wav", side_effect=synth), \
                patch.object(vlog._ve, "load_whisper", side_effect=RuntimeError("fixture")):
            out = Path(tmp)
            result = vlog.build_longform_voice_and_srt(
                script, plan, out / "voice.wav", out / "voice.srt",
                secondary_voice_preset="edge_namminh_review", dual_voice_mode="dialogue",
                pacing_preset="turbo", sfx_level="off",
            )
        self.assertEqual([row[2] for row in result["audio_cues"]["speaker_windows"]], [0, 2, 3, 1])
        self.assertEqual(result["narration_coverage"]["missing_turns"], [])
        self.assertEqual(result["narration_coverage"]["speakers"]["D"]["sentences"], 1)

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

            def synth(text, output, voice, rate, pitch, **_kw):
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
                        expressive_voice_mode="off",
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
            b_win = before["audio_cues"]["speaker_windows"][1]
            a_win = after["audio_cues"]["speaker_windows"][1]
            self.assertEqual(b_win[2], a_win[2])
            self.assertAlmostEqual(b_win[0], a_win[0], delta=0.25)
            self.assertAlmostEqual(b_win[1], a_win[1], delta=0.25)
            self.assertEqual(sf.info(out / "before.wav").frames, sf.info(out / "after.wav").frames)

            slot = {"slot": 1, "index": 1, "start_sec": 10, "end_sec": 14}
            self.assertEqual(apply_gap_suggestions(
                script, [{"slot": 1, "speaker": "A", "text": "Chiếc ly xanh trên bàn"}], [slot], plan,
            ), 1)
            filled = place(script, "filled")
            new_windows = filled["audio_cues"]["speaker_windows"]
            old_windows = after["audio_cues"]["speaker_windows"]
            self.assertTrue(all(
                any(nw[2] == ow[2] and abs(nw[0] - ow[0]) <= 0.35 for nw in new_windows)
                for ow in old_windows
            ))
            extra = [window for window in new_windows if window not in old_windows]
            self.assertEqual(len(extra), 1)
            self.assertGreaterEqual(extra[0][0], 10)
            self.assertLessEqual(extra[0][1], 14)
