import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        self.assertAlmostEqual(pops[0]["start_sec"], 12.2 + .35)
        self.assertIn([12.2, round(pops[0]["start_sec"] - .05, 3)], windows[1])
        for start, stop in windows[0] + windows[1]:
            self.assertTrue(all(
                stop <= pop["start_sec"] or start >= pop["start_sec"] + pop["duration_sec"]
                for pop in pops
            ))

    def test_marked_turn_can_pop_when_replies_are_far_apart(self):
        plan = {"target_duration_sec": 196, "main_window": [7, 196]}
        turns = [[22.79, 25.74, 0], [59.29, 61.35, 1, "punchline"], [76.23, 79.82, 0]]
        pops = _select_speaker_pop_moments(plan, turns, [])
        self.assertEqual([(event["slot"], event["motion"]) for event in pops], [(1, "punchline")])
        self.assertEqual(_select_speaker_pop_moments(plan, turns[:1], []), [])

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
                    # Compact speaker tags suppress inline speaker names when stickers/badges handle speaker identity
                    self.assertNotIn("Huy", lines[0])
                    self.assertNotIn("Huy", lines[1])
                    self.assertNotIn("Vy", lines[2])
                    self.assertTrue(all("●" not in line for line in lines))
                    self.assertNotIn("[Huy]", lines[0])
                    self.assertNotIn("[Vy]", lines[2])

    def test_bilingual_intro_reveals_translation_at_the_source_clause(self):
        source_cues = [
            ("00:00:00,317", "00:00:00,920", "Tưởng ra miền Trung"),
            ("00:00:00,920", "00:00:01,680", "nắng đẹp sống ảo,"),
            ("00:00:01,680", "00:00:02,460", "ai dè mưa Huế thử"),
            ("00:00:02,460", "00:00:03,100", "thách cả hai!"),
        ]
        opening = "I thought the Central region would be sunny and beautiful,"
        reply = "but who would have thought that the Hue rain would challenge both!"
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "voice.srt"
            out = Path(tmp) / "voice.ass"
            src.write_text("\n\n".join(
                f"{i}\n{start} --> {end}\n{text}"
                for i, (start, end, text) in enumerate(source_cues, 1)
            ), encoding="utf-8")
            for width, height in ((1920, 1080), (1080, 1920)):
                with self.subTest(width=width), patch(
                    "longform_vlog._sd.translate_srt_lines_to_english", return_value=[f"{opening} {reply}"] * 4,
                ) as translate:
                    srt_to_ass_file(src, out, width=width, height=height, subtitle_lang="bilingual")
                    english = [line.rsplit("}", 1)[-1] for line in out.read_text(encoding="utf-8").splitlines()
                               if line.startswith("Dialogue:")]
                    self.assertEqual(english, [opening, opening, reply, reply])
                    self.assertEqual(len(set(translate.call_args.args[0])), 1)


if __name__ == "__main__":
    unittest.main()
