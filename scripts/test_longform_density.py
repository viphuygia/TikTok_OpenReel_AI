import unittest
from unittest.mock import patch

import numpy as np

from narration_coverage import (
    detect_foreground_audio, foreground_phrases, measure_narration,
    original_speech_windows, schedule_dense, voice_rates,
)


class DensityTests(unittest.TestCase):
    def test_whole_timeline_shortfall_even_when_every_chapter_passes(self):
        from narration_coverage import needs_fill, fill_improves, flexible_budget, prune_narration
        row = {"index": 1, "coverage_pct": 71, "gaps": []}
        old = dict(target_basis="timeline", target_met=False, target_pct=65, timeline_pct=61.7,
                   flexible_target_pct=[65,80], placed_blocks=26, chapters=[row], broll_pct=71)
        self.assertTrue(needs_fill(old, row))
        self.assertFalse(needs_fill(dict(old, target_basis="broll"), row))
        new = dict(old, timeline_pct=66, target_met=True, placed_blocks=27)
        self.assertFalse(needs_fill(new, row))
        self.assertTrue(fill_improves(old, new))
        self.assertFalse(fill_improves(old, dict(new, missing_turns=[[1,1]])))
        self.assertFalse(fill_improves(old, dict(new, timeline_pct=60, broll_pct=80)))
        plan = {"chapters":[dict(index=1,start_sec=0,end_sec=120)], "main_window":[0,120],
                "target_duration_sec":120}
        self.assertGreater(flexible_budget(plan,"turbo",[],True,5.3)[1]["target_words"],
                           flexible_budget(plan,"turbo",[],True)[1]["target_words"])
        script = {"chapters":[{"index":1,"narration_blocks":[{},{}]}]}
        alignment = {"matches":[{"chapter":1,"line":2}], "contextual":[{"chapter":1,"line":1}],
                     "checked_lines":2}
        prune_narration(script, alignment, lambda ch,line,b: line == 1)
        self.assertEqual(alignment["checked_lines"], 1)
        self.assertEqual(alignment["matches"][0]["line"], 1)

    def test_leave_room_for_visual_turn_and_protected_audio(self):
        blocks = [dict(line=i,duration=2) for i in (1,2)]
        placed, _, conflict = schedule_dense(blocks, [(1,6,2)], {2:dict(shown_sec=5,end_sec=7)},
                                             0, 14, [(0,1)], prefer_visual=True)
        self.assertFalse(conflict)
        self.assertEqual(len(placed),2)
        self.assertGreaterEqual(placed[0][1],1)
        self.assertLessEqual(placed[1][1]+2,7.3)

    def test_flexible_v3_speaks_across_dialogue_except_explicit_overrides(self):
        from narration_coverage import flexible_budget, flexible_status

        shots = [{"abs_path": str(i), "timeline_start": i*20, "timeline_end": i*20+20,
                  "keep_original_speech": True, "speech_windows_tl": [[i*20, i*20+17]]}
                 for i in range(5)]
        plan = {"segments": shots, "main_window": [0, 100], "target_duration_sec": 100,
                "chapters": [{"index": 1, "start_sec": 0, "end_sec": 100}],
                "clip_rules": {"2": {"mode": "raw_full"}, "3": {"mode": "auto_duck"},
                               "4": {"mode": "lower"}}}
        self.assertEqual(len(original_speech_windows(plan, True)), 5)
        plan["flexible_audio_version"] = 3
        protected = original_speech_windows(plan, True)
        self.assertEqual(protected, [(40, 60), (60, 77)])
        budget = flexible_budget(plan, "turbo", protected, True)[1]
        self.assertGreater(budget["target_voice_sec"], 40)
        blocks = [{"line": i, "duration": 3} for i in range(1, 14)]
        placed, _, _ = schedule_dense(blocks, [], {}, 5, 95, protected)
        self.assertEqual(len(placed), len(blocks))
        self.assertTrue(all(t + length <= 40 or t >= 77 for _, t, length in placed))
        self.assertFalse(flexible_status([(0, 54)], 100, "turbo")["target_met"])
        self.assertTrue(flexible_status([(0, 50), (30, 56)], 100, "turbo")["target_met"])


    def test_flexible_uses_quiet_speech_but_keeps_long_cues_and_music(self):
        from narration_coverage import flexible_audio_background, flexible_quiet_voice

        voices = [[i, i + 1, "voice"] for i in range(6)] + [[6, 14, "melody"]]
        pcm = np.repeat([.1, .012, .012, .1, .1, .1], 16000).astype(np.float32)
        phrases = [{"start": 1.1, "end": 1.8, "text": "Bàn kia kìa."},
                   {"start": 2.3, "end": 3.5, "text": "Ông muốn kể chuyện hồi xưa."}]
        weak = flexible_quiet_voice(pcm, voices)
        self.assertEqual(weak, [[1, 2], [2, 3]])
        entry = {"foreground_v2": voices, "speech_segments": phrases, "flexible_quiet_voice_v1": weak}
        result = flexible_audio_background(entry)
        self.assertEqual(result["overlay_source_windows"], [[1, 2]])
        self.assertEqual(result["speech_segments"], phrases[1:])
        self.assertIn(voices[-1], result["foreground_v2"])
        self.assertEqual(entry["speech_segments"], phrases)

    def test_flexible_overlay_uses_final_timeline_and_excludes_protected_speech(self):
        from narration_coverage import measure_flexible_overlay

        plan = {"segments": [{"start": 20, "end": 26, "timeline_start": 9, "timeline_end": 15,
                              "overlay_source_windows": [[21, 24], [22, 25]]}]}
        measured = measure_flexible_overlay(plan, [(10, 11), (11, 13)], [(11, 12)], 20)
        self.assertEqual(measured, {"overlay_eligible_sec": 3, "overlay_used_sec": 2})

    def test_flexible_releases_short_responses_but_protects_nearby_dialogue(self):
        from narration_coverage import flexible_audio_background

        phrases = [{"start": a, "end": b, "text": word} for a, b, word in (
            (1, 1.6, "Ừ."), (3, 3.6, "Dạ."), (3.7, 6, "Chuyện hôm qua hay lắm."))]
        entry = {"foreground_v2": [[.9, 1.7, "voice"], [3, 5, "voice"], [7, 11, "voice"]],
                 "speech_segments": phrases}
        result = flexible_audio_background(entry)
        self.assertEqual(result["foreground_v2"], entry["foreground_v2"][1:])
        self.assertEqual(result["speech_segments"], phrases[1:])

    def test_quiet_chatter_requires_relative_volume_and_no_transcript(self):
        from narration_coverage import auto_duck_background, quiet_untranscribed_speech

        voices = [[i, i + 1, "voice"] for i in range(6)]
        pcm = np.repeat([.1, .01, .01, .1, .1, .1], 16000).astype(np.float32)
        phrases = [{"start": 2.3, "end": 3, "text": "Một lời thoại có nghĩa"}]
        quiet = quiet_untranscribed_speech(pcm, voices, phrases)
        self.assertEqual(quiet, [[1, 2]])
        result = auto_duck_background({"speech_segments": phrases, "foreground_v2": voices,
                                       "quiet_speech_v1": quiet})
        self.assertNotIn(voices[1], result["foreground_v2"])
        self.assertIn(voices[2], result["foreground_v2"])

    def test_yep_like_gap_reports_protected_speech_without_labeling_it_silent(self):
        from narration_coverage import narration_quality_flags

        flags = narration_quality_flags(dict(
            scripted_blocks=8, placed_blocks=7, timeline_sec=196.2, timeline_pct=10.7,
            target_pct=75, long_gaps=[dict(start_sec=79.82, end_sec=162.99, protected_sec=81.04)],
            chapters=[dict(index=3, eligible_sec=12, ai_sec=0)],
        ))
        self.assertEqual([row["code"] for row in flags], [
            "low_narration_share", "protected_original_audio", "chapter_without_narration"])
        self.assertEqual(narration_quality_flags({"scripted_blocks": 8, "placed_blocks": 0}),
                         [{"code": "no_narration_placed"}])

    def test_duckable_background_requires_audio_evidence(self):
        from narration_coverage import auto_duck_background
        phrases = [{"start": a, "end": b, "text": t} for a, b, t in (
            (0, 2, "host"), (3, 5, "distant crowd"), (7, 10, "music"), (11, 12, "unknown"))]
        entry = {"speech_segments": phrases,
                 "foreground_v2": [[0, 2, "voice"], [3, 5, "distant"], [6, 10, "melody"]]}
        result = auto_duck_background(entry)
        self.assertEqual(result["speech_segments"], [phrases[0], phrases[3]])
        self.assertEqual(result["foreground_v2"], [[0, 2, "voice"]])
        self.assertEqual(auto_duck_background({"speech_segments": phrases})["speech_segments"], phrases)

    def test_acting_and_gaps(self):
        from narration_coverage import apply_gap_suggestions
        row = dict(index=1,narration_blocks=[],start_sec=0,end_sec=60)
        script = dict(chapters=[row])
        text = "Tới sớm cho thong thả mà giờ chạy muốn hụt hơi"
        items = [dict(slot=i,text=t,emotion="amused",delivery="strong",visual_highlight="punchline")
                 for i,t in enumerate([text,text+"!"])]
        slots = [dict(slot=i,index=1,start_sec=i*20,end_sec=i*20+15) for i in range(2)]
        self.assertEqual(apply_gap_suggestions(script,items,slots,script),1)
        self.assertEqual(row["narration_blocks"][0]["emotion"],"amused")
        report = measure_narration([row],[(0,5),(50,60)],[(10,48)],{},60,1,1,True)
        self.assertEqual(report["long_gaps"],[dict(start_sec=5,end_sec=50,protected_sec=38)])


    def test_compact_contextual_line_frees_one_usable_gap(self):
        placed, _, _ = schedule_dense([dict(line=1, duration=2)], [(1, 1, 2)], {}, 0, 4, [])
        self.assertEqual(placed, [(1, 0, 2)])
        matched = {1: {"shown_sec": 1, "end_sec": 3}}
        placed, _, _ = schedule_dense([dict(line=1, duration=2)], [(1, 1, 2)], matched, 0, 4, [])
        self.assertEqual(placed, [(1, 1, 2)])

    def test_short_gap_and_whole_clip_coverage(self):
        report = measure_narration([dict(start_sec=0, end_sec=10)], [(0, 4)], [(6, 10)],
                                   {1: (0, 10)}, 10, 1, 1, True)
        self.assertEqual(report["timeline_pct"], 40)
        self.assertEqual(report["broll_pct"], 66.7)
        self.assertEqual(report["chapters"][0]["fill_windows"], [{"start_sec": 4, "end_sec": 6}])

    def test_dense_dialogue_avoids_raw_and_reserves_room_for_answers(self):
        blocks = [dict(line=i+1, duration=4, voice_slot=i%2, chapter_index=1,
                       word_count=16+4*(i%2)) for i in range(6)]
        raw = [(13, 17)]
        placed, _, _ = schedule_dense(blocks, [(1, 22, 4)], {}, 0, 30, raw)
        self.assertEqual([line for line, _, _ in placed], list(range(1, 7)))
        windows = [(a, a+d) for _, a, d in placed]
        self.assertTrue(all(b <= 13 or a >= 17 for a, b in windows))
        self.assertTrue(all(b <= c for (_, b), (c, _) in zip(windows, windows[1:])))
        report = measure_narration([dict(start_sec=0, end_sec=30)], windows,
                                   raw, {1: (0, 30)}, 30, 6, 6, True)
        self.assertTrue(report["target_met"])
        self.assertEqual(report["eligible_sec"], 26)
        self.assertEqual(voice_rates(blocks), {"A": 4, "B": 5})

    def test_never_cut_a_sentence_to_fit(self):
        blocks = [dict(line=i, duration=3) for i in range(3)]
        placed, _, rejected = schedule_dense(blocks, [], {}, 0, 10, [(4, 6)])
        self.assertEqual(placed, [(0, 0, 3), (1, 6, 3)])
        self.assertEqual(rejected, [2])

    def test_noise_flag_alone_does_not_lock_a_shot(self):
        plan = {"segments": [dict(has_speech=True, keep_original_speech=True,
                                  timeline_start=0, timeline_end=10)]}
        self.assertEqual(original_speech_windows(plan, True), [])

    def test_quiet_phrase_and_old_cache(self):
        phrases = [dict(start=6.5, end=16.01, text="Hội thoại")]
        entry = {"speech_segments": phrases}
        self.assertEqual(foreground_phrases(entry), phrases)
        entry["foreground_v1"] = [[14.748, 15.68, "voice"]]
        self.assertEqual(foreground_phrases(entry), phrases)

    @patch("faster_whisper.vad.get_speech_timestamps", return_value=[])
    def test_sustained_melody_vs_steady_engine(self, _vad):
        t = np.arange(128000)/16000
        def signal(freq):
            return (.2*np.sin(2*np.pi*freq*t)).astype(np.float32)
        self.assertEqual(detect_foreground_audio(signal(240)), [])
        melody = signal(240 + 60*(np.floor(t*2)%5))
        self.assertEqual(detect_foreground_audio(melody), [[0, 8, "melody"]])
