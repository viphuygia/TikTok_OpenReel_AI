import tempfile
import unittest
from pathlib import Path

from longform_vlog import (
    _select_speaker_pop_moments,
    _speaker_turn_sticker_windows,
    srt_to_ass_file,
)


class LongformSpeakerStickersTest(unittest.TestCase):
    def test_quiet_reply_lets_both_speakers_pop(self):
        plan = {"target_duration_sec": 220, "main_window": [0, 220]}
        turns = [
            [10, 12, 0], [12.2, 15, 1, "reaction"],
            [45, 47, 1], [47.2, 50, 0],
            [80, 82, 0], [82.2, 85, 1, "comeback"],
        ]
        pops = _select_speaker_pop_moments(plan, turns, [])
        self.assertEqual([pop["slot"] for pop in pops], [1, 0, 1])
        windows = _speaker_turn_sticker_windows(plan, turns, pops)
        self.assertIn([12.2, 12.57], windows[1])
        for start, stop in windows[0] + windows[1]:
            self.assertTrue(all(
                stop <= pop["start_sec"] or start >= pop["start_sec"] + pop["duration_sec"]
                for pop in pops
            ))

    def test_compact_subtitles_name_each_speaker_once_when_stickers_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "voice.srt"
            out = Path(tmp) / "voice.ass"
            src.write_text(
                "1\n00:00:01,000 --> 00:00:01,500\nXin chào\n\n"
                "2\n00:00:01,500 --> 00:00:02,000\nđây là Huế.\n\n"
                "3\n00:00:02,000 --> 00:00:03,000\nĐúng rồi.\n",
                encoding="utf-8",
            )
            for show_names in (False, True):
                with self.subTest(show_names=show_names):
                    srt_to_ass_file(
                        src, out, speaker_windows=[[1, 2, 0], [2, 3, 1]],
                        dialogue_cast={"A": {"name": "Huy"}, "B": {"name": "Vy"}},
                        show_inline_speaker_tag=show_names, compact_speaker_tags=True,
                    )
                    lines = [line for line in out.read_text(encoding="utf-8").splitlines()
                             if line.startswith("Dialogue:")]
                    self.assertEqual(len(lines), 3)
                    self.assertIn("Huy" if show_names else "●", lines[0])
                    self.assertIn("●", lines[1])
                    self.assertIn("Vy" if show_names else "●", lines[2])
                    self.assertNotIn("[Huy]", lines[0])
                    self.assertNotIn("[Vy]", lines[2])


if __name__ == "__main__":
    unittest.main()
