import unittest
from unittest.mock import patch

import longform_vlog as vlog


class SeriesTrailerTest(unittest.TestCase):
    def setUp(self):
        self.clips = [
            {"rel_path": f"scene-{i}.mp4", "abs_path": f"next-episode/scene-{i}.mp4", "duration_sec": 12.0}
            for i in range(8)
        ]

    def test_one_pinned_clip_opens_and_two_pins_define_the_order(self):
        first, second = self.clips[6]["rel_path"], self.clips[2]["rel_path"]
        with patch.object(vlog, "_score_segment_visual_quality", return_value=75):
            automatic = vlog.select_series_trailer_shots(self.clips, [])
            pinned = vlog.select_series_trailer_shots(self.clips, [first])
        ordered = vlog.select_series_trailer_shots(self.clips, [first, first, second])

        self.assertEqual(automatic[0]["rel_path"], self.clips[0]["rel_path"])
        self.assertEqual(pinned[0]["rel_path"], first)
        self.assertEqual(len({c["rel_path"] for c in pinned}), 3)
        self.assertEqual([c["rel_path"] for c in ordered], [first, second])
        self.assertAlmostEqual(sum(c["trailer_span_sec"] for c in pinned), 6.0)

    def test_one_available_clip_is_used_once_and_dark_clips_are_skipped(self):
        with patch.object(vlog, "_score_segment_visual_quality", return_value=10):
            self.assertEqual(vlog.select_series_trailer_shots(self.clips, []), [])
        with patch.object(vlog, "_score_segment_visual_quality", return_value=75):
            result = vlog.select_series_trailer_shots(self.clips[:1], [])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["trailer_span_sec"], 6.0)

    def test_tail_review_trims_source_and_rebases_trailer(self):
        plan = {
            "target_duration_sec": 26.0,
            "main_window": [0, 20],
            "trailer_window": [20, 26],
            "segments": [
                {"abs_path": "main.mp4", "start": 5, "duration": 20, "timeline_start": 0, "timeline_end": 20, "chapter_index": 1},
                {"abs_path": "next.mp4", "start": 3, "duration": 6, "timeline_start": 20, "timeline_end": 26, "chapter_index": 999, "is_trailer": True},
            ],
        }
        draft, script, _ = vlog.build_selective_draft_plan(
            plan, {"trailer_hook": "Tối nay ở Đà Nẵng có gì?"},
            {"tail_review": True, "chapters": "all", "include_overview": False},
        )
        self.assertEqual(draft["target_duration_sec"], 10.0)
        self.assertEqual(draft["trailer_window"], [4, 10])
        self.assertEqual(draft["segments"][0]["start"], 21.0)
        self.assertEqual(plan["segments"][0]["start"], 5)
        self.assertEqual(script["trailer_hook"], "Tối nay ở Đà Nẵng có gì?")


if __name__ == "__main__":
    unittest.main()
