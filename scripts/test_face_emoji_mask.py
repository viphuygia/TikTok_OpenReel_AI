import unittest
from unittest.mock import patch

import cv2
import numpy as np

import face_privacy


class FaceEmojiMaskTest(unittest.TestCase):
    def test_only_sticker_pixels_change_at_every_face_size(self):
        source = np.random.default_rng(42).integers(0, 256, (120, 200, 3), dtype=np.uint8)
        sticker = np.zeros((40, 40, 4), dtype=np.uint8)
        sticker[4:-4, 4:-4] = (10, 20, 30, 255)
        for left, top, size in [(40, 20, 25), (50, 10, 100), (-15, 30, 100)]:
            with self.subTest(left=left, size=size):
                frame = source.copy()
                with patch.object(face_privacy, "_get_emoji_frames_bgra", return_value=([sticker], 30)):
                    face_privacy._apply_roi_mask(cv2, frame, [(left, top, left + size, top + size)], "emoji")
                # The transparent corner preserves the original image, even on close-ups.
                x = max(0, left)
                np.testing.assert_array_equal(frame[top, x], source[top, x])
                # This opaque point on a close-up lies outside the former width cap.
                x = left + int(size * 0.85)
                np.testing.assert_array_equal(frame[top + size // 2, x], [10, 20, 30])

    def test_v1188_masked_frame_boxes_preserve_and_interpolate_kps(self):
        kps_a = [[100.0, 100.0], [140.0, 100.0], [120.0, 120.0], [105.0, 140.0], [135.0, 140.0]]
        kps_b = [[120.0, 100.0], [160.0, 100.0], [140.0, 120.0], [125.0, 140.0], [155.0, 140.0]]
        kfs = [
            (0, [{"cx": 120.0, "cy": 120.0, "w": 80.0, "h": 90.0, "score": 0.9, "best_id": "face_01", "best_sim": 0.85, "kps": kps_a}]),
            (4, [{"cx": 140.0, "cy": 120.0, "w": 80.0, "h": 90.0, "score": 0.9, "best_id": "face_01", "best_sim": 0.85, "kps": kps_b}]),
        ]
        res = face_privacy._build_masked_frame_boxes(
            kfs,
            mode="blur_selected",
            selected_ids={"face_01"},
            padding=1.25,
            orig_w=640,
            orig_h=480,
            fps=30.0,
            total_frames=10,
            onnx_mode=True,
            default_style="ai_face_3d",
            default_face_model="virtual_girl_3d",
        )
        self.assertIn(2, res)
        box_mid = res[2][0]
        self.assertEqual(len(box_mid), 9)
        self.assertEqual(box_mid[5], "ai_face_3d")
        self.assertIsNotNone(box_mid[8])
        self.assertEqual(len(box_mid[8]), 5)
        self.assertAlmostEqual(box_mid[8][0][0], 110.0, places=1)
        self.assertAlmostEqual(box_mid[8][1][0], 150.0, places=1)

    def test_v1188_swap_face_hint_kps_and_relaxed_yaw_gate(self):
        import face_swap_3d as fs3d

        def _make_fake_swap_env(yaw_shift: float):
            frame = np.full((240, 240, 3), 120, dtype=np.uint8)
            box = (60, 60, 160, 170)  # 100x110
            # Eyes at x=90, 130 (eye_dist=40, eye_mid_x=110). yaw_asym = |yaw_shift| / 20.0
            hint_kps = [
                [90.0, 95.0],
                [130.0, 95.0],
                [110.0 + yaw_shift, 118.0],
                [94.0, 140.0],
                [126.0, 140.0],
            ]

            class _FakeSwapSess:
                def run(self, _out, feeds):
                    tgt = feeds["target"]
                    return [tgt.copy()]

            return frame, box, hint_kps, _FakeSwapSess()

        # Case 1: ROI detect returns None, natural 3/4 angle (yaw_asym = 0.95) succeeds via hint_kps
        frame1, box1, hint1, sess1 = _make_fake_swap_env(19.0)
        with (
            patch.object(fs3d, "_ensure_sessions", return_value=True),
            patch.object(fs3d, "_get_source_latent", return_value=np.zeros((1, 512), dtype=np.float32)),
            patch.object(fs3d, "_detect_best_kps", return_value=None),
            patch.object(fs3d, "_SWAPPER_SESS", sess1),
        ):
            ok1 = fs3d.swap_face_in_roi(cv2, frame1, box1, model_id="virtual_girl_3d", hint_kps=hint1)
        self.assertTrue(ok1)

        # Case 2: Extreme near-90° side profile (yaw_asym = 1.45) is still rejected
        frame2, box2, hint2, sess2 = _make_fake_swap_env(29.0)
        with (
            patch.object(fs3d, "_ensure_sessions", return_value=True),
            patch.object(fs3d, "_get_source_latent", return_value=np.zeros((1, 512), dtype=np.float32)),
            patch.object(fs3d, "_detect_best_kps", return_value=None),
            patch.object(fs3d, "_SWAPPER_SESS", sess2),
        ):
            ok2 = fs3d.swap_face_in_roi(cv2, frame2, box2, model_id="virtual_girl_3d", hint_kps=hint2)
        self.assertFalse(ok2)


if __name__ == "__main__":
    unittest.main()
