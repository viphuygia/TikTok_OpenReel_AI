import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

import gpu_runtime as runtime
import gpu_video
import longform_vlog as vlog
import voice_engine


class GpuRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(patch.dict(runtime.STATE))
        self.enterContext(patch.dict(runtime.DEVICES))
        self.enterContext(patch.dict(runtime.LAYERS, clear=True))
        self.enterContext(patch.object(sys, "path", sys.path.copy()))

    def test_native_no_install(self):
        with patch.object(runtime, "_run", return_value=True) as run:
            self.assertFalse(runtime._prepare(self.home, "voice", [], ""))
            self.assertEqual(run.call_count, 1)
            self.assertFalse(runtime.LAYERS)

    def test_isolated_install_only_after_validation(self):
        env = os.environ.get("PYTHONPATH")
        def simulate(args, *rest):
            if "--target" in args:
                self.assertIn("--no-deps", args)
                Path(args[args.index("--target")+1]).mkdir()
                return True
            return bool(args[-1])
        with patch.dict(sys.modules), patch.object(runtime, "_run", side_effect=simulate):
            sys.modules.pop("torch", None)
            self.assertFalse(runtime._prepare(self.home, "voice", [], ""))
            self.assertIn(runtime.LAYERS["voice"], runtime.child_env()["PYTHONPATH"])
            self.assertEqual(os.environ.get("PYTHONPATH"), env)
            self.assertEqual(sys.path[0], runtime.LAYERS["voice"])

    def test_bad_cuda_never_published(self):
        with patch.dict(sys.modules), patch.object(runtime, "_run", side_effect=[False, False, True, False]):
            sys.modules.pop("torch", None)
            self.assertTrue(runtime._prepare(self.home, "voice", [], ""))
            self.assertFalse(runtime.LAYERS)
            self.assertFalse((self.home / "voice.json").exists())

    def test_resume_is_per_request_and_voice(self):
        first = vlog.voice_checkpoint_dir(self.home, "job1", False)
        self.assertEqual(first, vlog.voice_checkpoint_dir(self.home, "job1", True))
        self.assertNotEqual(first, vlog.voice_checkpoint_dir(self.home, "job2", True))
        ref = self.home / "ref.wav"
        ref.write_bytes(b"voice-A")
        with patch.object(voice_engine, "DEFAULT_MODEL_CKPT", ref), patch.object(voice_engine, "DEFAULT_VOCAB_FILE", ref):
            key = vlog._sentence_file(first, ref, ["a", 42])
            self.assertNotEqual(key, vlog._sentence_file(first, ref, ["b", 42]))
            ref.write_bytes(b"voice-B")
            self.assertNotEqual(key, vlog._sentence_file(first, ref, ["a", 42]))
        key.write_bytes(b"test")
        self.assertNotEqual(first, vlog.voice_checkpoint_dir(self.home, "job1", False))
        self.assertFalse(key.exists())

    def test_late_whisper_error_no_duplicate_text(self):
        def broken():
            yield "partial"
            raise RuntimeError("cuda error")
        model = Mock(spec=["transcribe", "model", "_openreel_size"])
        model.model.device = "cuda"
        model.transcribe.return_value = broken(), None
        cpu = Mock()
        cpu.transcribe.return_value = ["complete"], None
        with patch.dict(sys.modules, {"faster_whisper": Mock(WhisperModel=Mock(return_value=cpu))}):
            self.assertEqual(voice_engine.transcribe_checked(model, "speech")[0], ["complete"])

    def test_ffmpeg_fallback_and_portrait(self):
        cmd = ["ffmpeg","-i","src","-vf","old","-c:v","h264_nvenc"]
        with patch.object(gpu_video, "dimensions", return_value=None):
            self.assertIsNone(gpu_video.review_command(cmd, "", ""))
        with patch.object(gpu_video, "dimensions", return_value=(1080,1920)):
            self.assertIn("scale_cuda=480:854:interp_algo=lanczos", gpu_video.review_command(cmd, "", ""))
            self.assertIsNone(gpu_video.cut_command(cmd, "", "", 3840, 2160))
        self.assertEqual(cmd[4], "old")
        self.assertIsNone(gpu_video.overlay_command(cmd, 3, {"effective_mode":"eco"}))
