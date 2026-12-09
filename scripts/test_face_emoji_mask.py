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


if __name__ == "__main__":
    unittest.main()
