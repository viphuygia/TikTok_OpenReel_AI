from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
WEBAPP_DIR = SCRIPTS_DIR / "webapp"
for _p in (str(SCRIPTS_DIR), str(WEBAPP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import face_privacy
import video_qa


def _make_synthetic_mp4(out_mp4: Path, *, duration_sec: float = 3.0, with_audio: bool = True) -> bool:
    ffmpeg = video_qa.find_media_binary("ffmpeg")
    if not ffmpeg:
        return False
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={duration_sec}:size=640x360:rate=15",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration_sec}"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "64k"])
    cmd.append(str(out_mp4))
    proc = subprocess.run(cmd, capture_output=True, timeout=30)
    return proc.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 1024


class TestVideoQA(unittest.TestCase):
    def test_gate1_script_blockers_and_warnings(self) -> None:
        # Empty script blocks with rewrite_script
        res_empty = video_qa.evaluate_gate1_script({"chapters": []})
        self.assertEqual(res_empty["status"], "BLOCK")
        self.assertEqual(res_empty["issues"][0]["retry_action"], "rewrite_script")
        self.assertIn("chapter", res_empty["issues"][0]["target_ref"])

        # Banned word + prompt leak + missing dialogue speaker B
        bad_script = {
            "chapters": [
                {
                    "index": 1,
                    "narration_blocks": [
                        {"speaker": "A", "text": "Hôm nay đi ăn ngon tuyệt vời luôn nha cả nhà ơi."},
                        {"speaker": "A", "text": "Authentic Southern Vietnamese Saigon accent siêu đỉnh."},
                    ],
                },
                {
                    "index": 2,
                    "narration_blocks": [
                        {"speaker": "A", "text": "Đoạn này dính từ camxoa không được phép lên sóng đâu."},
                    ],
                },
            ]
        }
        res_bad = video_qa.evaluate_gate1_script(
            bad_script,
            banned_words=["camxoa"],
            dual_voice_mode="dialogue",
            secondary_voice_preset="gemini_puck_nam_vui",
        )
        self.assertEqual(res_bad["status"], "BLOCK")
        codes = {i["code"] for i in res_bad["issues"]}
        self.assertIn("SCRIPT_PROMPT_LEAK", codes)
        self.assertIn("SCRIPT_BANNED_WORD", codes)
        self.assertIn("SCRIPT_MISSING_SECOND_SPEAKER", codes)
        bw_issue = next(i for i in res_bad["issues"] if i["code"] == "SCRIPT_BANNED_WORD")
        self.assertEqual(bw_issue["target_ref"]["chapter"], 2)
        self.assertEqual(bw_issue["target_ref"]["line"], 1)
        self.assertEqual(bw_issue["retry_action"], "rewrite_script")

        # Unsupported emotion tag on vietvoice -> WARN only
        warn_script = {
            "chapters": [
                {
                    "index": 1,
                    "narration_blocks": [
                        {"speaker": "A", "text": "[cười] Hôm nay trời đẹp quá trời luôn nè bạn ơi."},
                        {"speaker": "B", "text": "Đúng rồi đó, ra công viên dạo mát thôi nào bạn."},
                    ],
                }
            ]
        }
        res_warn = video_qa.evaluate_gate1_script(
            warn_script,
            dual_voice_mode="dialogue",
            secondary_voice_preset="vietvoice_nam_trung_nien",
            tts_engines={"A": "vietvoice_tts", "B": "vietvoice_tts"},
        )
        self.assertEqual(res_warn["status"], "WARN")
        self.assertEqual(res_warn["issues"][0]["code"], "SCRIPT_UNSUPPORTED_EMOTION_TAG")

    def test_gate2_exact_fallback_metadata_and_relative_f0_warn_only(self) -> None:
        # 1) Gemini -> Edge fallback in real metadata MUST BLOCK and flag rpd_exhausted
        fb_tel = {
            "fallback_counts": {"gemini_to_edge": 2, "vieneu_to_f5": 0, "vietvoice_to_edge": 0},
            "voice_engine_counts": {"gemini": 5, "edge": 2},
            "line_records": [
                {"chapter": 1, "line": 1, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 205.0},
                {"chapter": 1, "line": 2, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "edge_tts", "actual_voice_id": "edge:vi-VN-HoaiMyNeural", "rpd_exhausted": True, "start_sec": 4.2, "f0_hz": 210.0},
            ],
            "rpd_exhausted": True,
        }
        g2_fb = video_qa.evaluate_gate2_voice(fb_tel, speaker_voices={"A": "gemini_leda_nu_tre"})
        self.assertEqual(g2_fb["status"], "BLOCK")
        self.assertTrue(g2_fb["metrics"]["rpd_exhausted"])
        fb_issue = next(i for i in g2_fb["issues"] if i["code"] == "TTS_FALLBACK_EDGE")
        self.assertEqual(fb_issue["target_ref"]["chapter"], 1)
        self.assertEqual(fb_issue["target_ref"]["line"], 2)
        self.assertEqual(fb_issue["retry_action"], "manual_review")

        # 2) Relative F0 check: high emotion (excited/surprised/dramatic) has widened tolerance (45%) -> NO false positive
        #    normal emotion exceeding 28% -> WARN ONLY (NEVER BLOCK)
        f0_tel = {
            "fallback_counts": {"gemini_to_edge": 0, "vieneu_to_f5": 0, "vietvoice_to_edge": 0},
            "voice_engine_counts": {"gemini": 5},
            "line_records": [
                {"chapter": 1, "line": 1, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 180.0},
                {"chapter": 1, "line": 2, "speaker": "A", "emotion": "chill", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 182.0},
                {"chapter": 1, "line": 3, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 178.0},
                # +36% on excited -> within 45% tolerance -> NO warning!
                {"chapter": 1, "line": 4, "speaker": "A", "emotion": "excited", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 245.0, "start_sec": 12.0},
                # +36% on dramatic -> within 45% tolerance -> NO warning!
                {"chapter": 1, "line": 5, "speaker": "A", "emotion": "dramatic", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 245.0, "start_sec": 16.0},
            ],
        }
        g2_emo_ok = video_qa.evaluate_gate2_voice(f0_tel)
        self.assertEqual(g2_emo_ok["status"], "PASS")
        self.assertEqual(g2_emo_ok["metrics"]["f0_warn_count"], 0)

        # Now add a neutral line at +36% (245Hz vs median ~182Hz) -> strictly WARN, never BLOCK
        f0_tel["line_records"].append(
            {"chapter": 2, "line": 3, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Leda", "f0_hz": 250.0, "start_sec": 24.5}
        )
        g2_f0_warn = video_qa.evaluate_gate2_voice(f0_tel)
        self.assertEqual(g2_f0_warn["status"], "WARN")
        self.assertEqual(g2_f0_warn["metrics"]["f0_warn_count"], 1)
        f0_iss = g2_f0_warn["issues"][0]
        self.assertEqual(f0_iss["severity"], "WARN")
        self.assertEqual(f0_iss["code"], "VOICE_F0_DRIFT_WARN")
        self.assertEqual(f0_iss["target_ref"]["chapter"], 2)
        self.assertEqual(f0_iss["target_ref"]["line"], 3)
        self.assertEqual(f0_iss["retry_action"], "resynth_line")

    def test_estimate_pcm_f0_hz_accuracy(self) -> None:
        sr = 24000
        t = np.arange(int(sr * 0.6), dtype=np.float32) / float(sr)
        sig_150 = 0.5 * np.sin(2.0 * math.pi * 150.0 * t)
        sig_230 = 0.5 * np.sin(2.0 * math.pi * 230.0 * t)
        f1 = video_qa.estimate_pcm_f0_hz(sig_150, sr)
        f2 = video_qa.estimate_pcm_f0_hz(sig_230, sr)
        self.assertIsNotNone(f1)
        self.assertIsNotNone(f2)
        self.assertAlmostEqual(f1, 150.0, delta=3.0)
        self.assertAlmostEqual(f2, 230.0, delta=3.0)
        self.assertIsNone(video_qa.estimate_pcm_f0_hz(np.zeros(4000, dtype=np.float32), sr))

    def test_gate3_privacy_ratio_on_face_frames_flicker_and_streak(self) -> None:
        # Video has 1000 total frames, only 20 frames have faces, 10 of those fell back to gaussian.
        # Ratio MUST be 10/20 = 0.50 (BLOCK), NOT 10/1000 = 0.01!
        seg_telemetry = [
            {
                "clip_id": "seg_0003:IMG_1234.MOV",
                "total_frames": 1000,
                "fps": 30.0,
                "face_detected_frames": 20,
                "ai_face_3d_requested_frames": 20,
                "ai_face_3d_success_frames": 10,
                "gaussian_fallback_frames": 10,
                "flicker_transitions": 9,
                "max_blur_streak_frames": 80,
                "max_blur_streak_sec": 2.67,
                "timeline_start": 14.5,
            }
        ]
        g3 = video_qa.evaluate_gate3_privacy(
            seg_telemetry,
            face_blur_enabled=True,
            face_blur_style="ai_face_3d",
        )
        self.assertEqual(g3["status"], "BLOCK")
        self.assertAlmostEqual(g3["metrics"]["blur_ratio_on_face_frames"], 0.5, places=4)
        codes = {i["code"] for i in g3["issues"]}
        self.assertIn("PRIVACY_BLUR_RATIO_HIGH", codes)
        self.assertIn("PRIVACY_FLICKER_HIGH", codes)
        self.assertIn("PRIVACY_LONG_BLUR_STREAK", codes)
        for iss in g3["issues"]:
            self.assertEqual(iss["target_ref"]["clip_id"], "seg_0003:IMG_1234.MOV")
            self.assertEqual(iss["retry_action"], "rerender_segment")

    def test_face_privacy_apply_roi_mask_records_exact_frame_stats(self) -> None:
        import cv2

        frame = np.full((120, 120, 3), 120, dtype=np.uint8)
        boxes = [(20, 20, 80, 80, "cool", "ai_face_3d", "virtual_girl_3d", False, None)]
        st_ok: dict[str, int] = {}
        st_fb: dict[str, int] = {}
        fake_mod = mock.MagicMock()
        fake_mod.swap_face_in_roi.side_effect = [True, False]
        with mock.patch.dict(sys.modules, {"face_swap_3d": fake_mod}):
            face_privacy._apply_roi_mask(cv2, frame.copy(), boxes, "ai_face_3d", frame_idx=0, frame_stats=st_ok)
            face_privacy._apply_roi_mask(cv2, frame.copy(), boxes, "ai_face_3d", frame_idx=1, frame_stats=st_fb)
        self.assertEqual(st_ok.get("valid_boxes"), 1)
        self.assertEqual(st_ok.get("ai_3d_ok"), 1)
        self.assertEqual(st_ok.get("gauss_fallback", 0), 0)
        self.assertEqual(st_fb.get("valid_boxes"), 1)
        self.assertEqual(st_fb.get("gauss_fallback"), 1)

    def test_contact_sheet_timestamps_cache_and_local_only_privacy_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo_proj"
            out_dir = proj / "05_output"
            out_dir.mkdir(parents=True, exist_ok=True)
            mp4 = out_dir / "VLOG_masked_test.mp4"
            if not _make_synthetic_mp4(mp4, duration_sec=3.0, with_audio=True):
                self.skipTest("FFmpeg not available to generate synthetic test MP4")

            calls: list[dict[str, object]] = []

            def _spy_ai(prompt: str, *, images=(), local_only: bool = False):
                calls.append({"images": list(images), "local_only": local_only, "prompt": prompt})
                return {
                    "provider": "codex_cli",
                    "model": "test-model",
                    "response": json.dumps(
                        {
                            "verdict": "PASS",
                            "score": 91,
                            "summary": "Video sắc nét, che mặt sạch và phụ đề rõ.",
                            "highlights": ["Nhịp dựng đều", "Che mặt ổn định"],
                            "issues": [],
                        }
                    ),
                }

            # 1) local_only=True MUST send ZERO images
            rep_local = video_qa.run_full_video_qa(
                video_path=mp4,
                project_root=proj,
                project_id="demo_proj",
                local_only=True,
                run_critic=True,
                ai_caller=_spy_ai,
                grid="3x3",
                force=True,
            )
            self.assertEqual(rep_local["mode"], "local_only")
            self.assertEqual(rep_local["rubric_version"], video_qa.QA_RUBRIC_VERSION)
            self.assertTrue(len(rep_local["input_hash"]) == 64)
            self.assertFalse(rep_local["ai_critic"]["sent_images"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["images"], [])

            # Cache hit check: running again with same args must NOT call AI again
            rep_cached = video_qa.run_full_video_qa(
                video_path=mp4,
                project_root=proj,
                project_id="demo_proj",
                local_only=True,
                run_critic=True,
                ai_caller=_spy_ai,
                grid="3x3",
                force=False,
            )
            self.assertTrue(rep_cached["cache_hit"])
            self.assertEqual(len(calls), 1)

            # 2) local_only=False MUST generate masked contact sheet with timestamps & send 1 image
            rep_mm = video_qa.run_full_video_qa(
                video_path=mp4,
                project_root=proj,
                project_id="demo_proj",
                local_only=False,
                run_critic=True,
                ai_caller=_spy_ai,
                grid="3x3",
                force=False,
            )
            self.assertFalse(rep_mm["cache_hit"])
            self.assertEqual(rep_mm["mode"], "multimodal")
            self.assertTrue(rep_mm["ai_critic"]["sent_images"])
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(calls[1]["images"]), 1)
            cs = rep_mm["contact_sheet"]
            self.assertIsNotNone(cs)
            self.assertTrue(cs["masked_source"])
            self.assertEqual(cs["grid"], "3x3")
            self.assertEqual(cs["frame_count"], 9)
            self.assertTrue(Path(cs["path"]).is_file())
            self.assertGreater(Path(cs["path"]).stat().st_size, 4000)

    def test_queue_batch_stop_on_blocker_isolates_job_continues_batch_and_override(self) -> None:
        import app as webapp_app

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hist_file = root / "pipeline_job_history.json"
            hist_bak = root / "pipeline_job_history.bak.json"
            queue_file = root / "pipeline_queue_state.json"
            queue_bak = root / "pipeline_queue_state.bak.json"
            executed: list[str] = []

            def _fake_single(req, project_id=None):
                executed.append(str(project_id))
                if project_id == "proj_1":
                    raise webapp_app.PipelineGateBlockedError(
                        "GATE_2_VOICE",
                        "[BLOCKED_AT_GATE_2] Gemini hết RPD -> fallback Edge",
                        qa_report={
                            "schema_version": video_qa.QA_SCHEMA_VERSION,
                            "rubric_version": video_qa.QA_RUBRIC_VERSION,
                            "input_hash": "a" * 64,
                            "overall_status": "BLOCK",
                            "blocked_gate": "GATE_2_VOICE",
                            "blocked_status": "BLOCKED_AT_GATE_2",
                            "rpd_exhausted": True,
                            "scores": {"overall": 40},
                            "issues": [
                                video_qa.make_issue(
                                    "G2_RPD",
                                    "GATE_2_VOICE",
                                    "BLOCK",
                                    "TTS_FALLBACK_EDGE",
                                    "Gemini hết RPD",
                                    target_ref=video_qa.make_target_ref(chapter=1, line=1, speaker="A"),
                                    retry_action="manual_review",
                                    details={"rpd_exhausted": True},
                                )
                            ],
                        },
                        rpd_exhausted=True,
                    )
                webapp_app._update_pipeline(error="", message=f"OK {project_id}", result={"ok": True})

            jobs = [
                {"id": "j1", "project_id": "proj_1", "project_name": "Proj 1", "req": webapp_app.OneClickPipelineReq(pipeline_category="long_vlog", qa_gate_mode="stop_on_blocker")},
                {"id": "j2", "project_id": "proj_2", "project_name": "Proj 2", "req": webapp_app.OneClickPipelineReq(pipeline_category="long_vlog", qa_gate_mode="stop_on_blocker")},
                {"id": "j3", "project_id": "proj_3", "project_name": "Proj 3", "req": webapp_app.OneClickPipelineReq(pipeline_category="long_vlog", qa_gate_mode="stop_on_blocker")},
            ]

            with (
                mock.patch.object(webapp_app, "FILE_PIPELINE_JOB_HISTORY", hist_file),
                mock.patch.object(webapp_app, "FILE_PIPELINE_JOB_HISTORY_BACKUP", hist_bak),
                mock.patch.object(webapp_app, "FILE_PIPELINE_QUEUE_STATE", queue_file),
                mock.patch.object(webapp_app, "FILE_PIPELINE_QUEUE_STATE_BACKUP", queue_bak),
                mock.patch.object(webapp_app, "LIVE_PIPELINE_QUEUE", list(jobs)),
                mock.patch.object(webapp_app, "ACTIVE_PIPELINE_JOB_ITEM", None),
                mock.patch.object(webapp_app, "pm_set_active_project"),
                mock.patch.object(webapp_app, "refresh_app_project_paths"),
                mock.patch.object(webapp_app, "_preflight_job"),
                mock.patch.object(webapp_app, "_run_single_project_pipeline", side_effect=_fake_single),
            ):
                webapp_app._attention_jobs.cache_clear()
                webapp_app._run_pipeline_worker()

                # Batch MUST execute all 3 projects; proj_1 runs ONCE (zero auto-retry on 429 RPD)
                self.assertEqual(executed, ["proj_1", "proj_2", "proj_3"])
                self.assertEqual(len(webapp_app.LIVE_PIPELINE_QUEUE), 0)
                self.assertFalse(webapp_app.PIPELINE_STATE["stopped"])

                hist = json.loads(hist_file.read_text(encoding="utf-8"))
                by_pid = {row["project_id"]: row for row in hist}
                self.assertEqual(by_pid["proj_1"]["status"], "BLOCKED_AT_GATE_2")
                self.assertTrue(by_pid["proj_1"]["rpd_exhausted"])
                self.assertEqual(by_pid["proj_2"]["status"], "done")
                self.assertEqual(by_pid["proj_3"]["status"], "done")

                # Attention jobs MUST surface BLOCKED_AT_GATE_2
                webapp_app._attention_jobs.cache_clear()
                att, _ = webapp_app._attention_jobs(1, 1)
                self.assertEqual(len(att), 1)
                self.assertEqual(att[0]["status"], "BLOCKED_AT_GATE_2")
                self.assertEqual(att[0]["blocked_gate"], "GATE_2_VOICE")
                self.assertTrue(att[0]["rpd_exhausted"])

                # Override requeue MUST attach GATE_2_VOICE into qa_override_gates & resume_from_checkpoint=True
                log_id_1 = by_pid["proj_1"]["log_id"]
                requeue_res = webapp_app.api_pipeline_history_requeue(
                    log_id_1,
                    {"recover_error": True, "override_qa_gate": "GATE_2_VOICE", "start_now": False},
                )
                self.assertTrue(requeue_res["ok"])
                self.assertEqual(len(webapp_app.LIVE_PIPELINE_QUEUE), 1)
                requeued_req = webapp_app.LIVE_PIPELINE_QUEUE[0]["req"]
                self.assertIn("GATE_2_VOICE", requeued_req.qa_override_gates)
                self.assertTrue(requeued_req.resume_from_checkpoint)

    def test_req_for_project_and_ai_review_api_isolated(self) -> None:
        import app as webapp_app

        base_req = webapp_app.OneClickPipelineReq(
            pipeline_category="long_vlog",
            project_ids=["p1"],
            project_configs={
                "p1": {
                    "qa_gate_mode": "warn_only",
                    "qa_local_only": True,
                    "qa_override_gates": ["GATE_2_VOICE"],
                }
            },
        )
        resolved = webapp_app._req_for_project(base_req, "p1", False)
        self.assertEqual(resolved.qa_gate_mode, "warn_only")
        self.assertTrue(resolved.qa_local_only)
        self.assertEqual(resolved.qa_override_gates, ["GATE_2_VOICE"])

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "p_iso"
            (proj / "05_output").mkdir(parents=True, exist_ok=True)
            (proj / "04_workspace").mkdir(parents=True, exist_ok=True)
            mp4 = proj / "05_output" / "VLOG_api_test.mp4"
            if not _make_synthetic_mp4(mp4, duration_sec=2.5, with_audio=True):
                self.skipTest("FFmpeg not available")

            with (
                mock.patch.object(webapp_app, "_series_project_path", return_value=proj),
                mock.patch.object(webapp_app, "_make_qa_ai_critic_caller", return_value=None),
            ):
                post_res = webapp_app.api_run_output_ai_review(
                    webapp_app.OutputAiReviewReq(
                        project_id="p_iso",
                        name=mp4.name,
                        local_only=True,
                        run_critic=False,
                        grid="3x3",
                        force=True,
                    )
                )
                self.assertTrue(post_res["ok"])
                self.assertEqual(post_res["report"]["overall_status"], "PASS")
                self.assertTrue(post_res["contact_sheet_url"].startswith("/api/outputs/qa-contact-sheet?"))

                get_res = webapp_app.api_get_output_ai_review(project_id="p_iso", name=mp4.name)
                self.assertTrue(get_res["exists"])
                self.assertEqual(get_res["report"]["input_hash"], post_res["report"]["input_hash"])

                cs_resp = webapp_app.api_get_output_qa_contact_sheet(project_id="p_iso", name=mp4.name)
                self.assertEqual(cs_resp.media_type, "image/jpeg")
                self.assertTrue(Path(cs_resp.path).is_file())

    def test_gate2_vieneu_clone_no_false_positive_and_gate3_aggregate_and_gate5_parse_warn(self) -> None:
        # 1) Intentional f5_tts + expressive_voice_mode='vieneu' -> actual_engine='vieneu_clone' MUST NOT BLOCK
        tel_vieneu_clone = {
            "fallback_counts": {"gemini_to_edge": 0, "vieneu_to_f5": 0, "vietvoice_to_edge": 0, "vieneu_to_edge": 0},
            "voice_engine_counts": {"vieneu": 3},
            "line_records": [
                {"chapter": 1, "line": 1, "speaker": "A", "emotion": "neutral", "requested_engine": "f5_tts", "actual_engine": "vieneu_clone", "actual_voice_id": "f5_clone_default", "f0_hz": 185.0},
                {"chapter": 1, "line": 2, "speaker": "A", "emotion": "neutral", "requested_engine": "f5_tts", "actual_engine": "vieneu_clone", "actual_voice_id": "f5_clone_default", "f0_hz": 188.0},
                {"chapter": 1, "line": 3, "speaker": "A", "emotion": "neutral", "requested_engine": "f5_tts", "actual_engine": "f5_tts", "actual_voice_id": "f5_clone_default", "f0_hz": 184.0},
            ],
        }
        g2_clone = video_qa.evaluate_gate2_voice(tel_vieneu_clone, speaker_voices={"A": "f5_clone_default"})
        self.assertEqual(g2_clone["status"], "PASS", msg=f"Unexpected issues: {g2_clone['issues']}")

        # 2) Gate 3 aggregate check: 10 short clips with 8 face frames each, 100% Gaussian blur fallback -> MUST BLOCK
        short_segs = [
            {
                "clip_id": f"seg_{i:04d}:clip_{i}.mp4",
                "total_frames": 90,
                "fps": 30.0,
                "face_detected_frames": 8,
                "ai_face_3d_requested_frames": 8,
                "ai_face_3d_success_frames": 0,
                "gaussian_fallback_frames": 8,
                "flicker_transitions": 0,
                "max_blur_streak_frames": 8,
                "max_blur_streak_sec": 0.27,
                "timeline_start": float(i * 3.0),
            }
            for i in range(10)
        ]
        g3_agg = video_qa.evaluate_gate3_privacy(short_segs, face_blur_enabled=True, face_blur_style="ai_face_3d")
        self.assertEqual(g3_agg["status"], "BLOCK")
        self.assertAlmostEqual(g3_agg["metrics"]["blur_ratio_on_face_frames"], 1.0, places=4)
        self.assertIn("PRIVACY_BLUR_RATIO_HIGH", {i["code"] for i in g3_agg["issues"]})

        # 3) Gate 5 malformed non-JSON LLM output MUST WARN (CRITIC_PARSE_ERROR), NEVER silently PASS
        g5, cmeta = video_qa.evaluate_gate5_critic(
            {"video_name": "demo.mp4", "gates_summary": {}},
            local_only=True,
            run_critic=True,
            ai_caller=lambda prompt, images=(), local_only=False: {
                "provider": "codex_cli",
                "model": "test",
                "response": "Xin lỗi, tôi thấy phụ đề hơi lệch nhưng không xuất JSON được.",
            },
        )
        self.assertEqual(g5["status"], "WARN")
        self.assertEqual(cmeta["verdict"], "WARN")
        self.assertEqual(g5["issues"][0]["code"], "CRITIC_PARSE_ERROR")
        self.assertEqual(cmeta["raw_error"], "JSON parse failed")

    def test_readonly_get_no_mkdir_defaults_persistence_and_invalid_gate_mode_sanitized(self) -> None:
        import app as webapp_app

        # Invalid qa_gate_mode in project_configs MUST be sanitized to stop_on_blocker
        bad_req = webapp_app.OneClickPipelineReq(
            pipeline_category="long_vlog",
            project_ids=["p1"],
            project_configs={"p1": {"qa_gate_mode": "not_a_real_mode", "qa_local_only": True}},
        )
        resolved = webapp_app._req_for_project(bad_req, "p1", False)
        self.assertEqual(resolved.qa_gate_mode, "stop_on_blocker")
        self.assertTrue(resolved.qa_local_only)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            defaults_p = root / "pipeline_defaults.json"
            proj = root / "p_ro"
            (proj / "05_output").mkdir(parents=True, exist_ok=True)
            mp4 = proj / "05_output" / "VLOG_ro.mp4"
            mp4.write_bytes(b"\x00" * 2048)

            # Pipeline defaults MUST persist qa_gate_mode & qa_local_only
            with mock.patch.object(webapp_app, "FILE_GLOBAL_PIPELINE_DEFAULTS", defaults_p):
                save_res = webapp_app.api_save_pipeline_defaults(
                    {"qa_gate_mode": "warn_only", "qa_local_only": True, "pipeline_category": "long_vlog"}
                )
                self.assertEqual(save_res["defaults"]["qa_gate_mode"], "warn_only")
                self.assertTrue(save_res["defaults"]["qa_local_only"])
                loaded = webapp_app.api_get_pipeline_defaults()["defaults"]
                self.assertEqual(loaded["qa_gate_mode"], "warn_only")
                self.assertTrue(loaded["qa_local_only"])

            # Read-only GET /api/outputs/ai-review MUST NOT create _qa_reports/ directory on disk
            with mock.patch.object(webapp_app, "_series_project_path", return_value=proj):
                get_res = webapp_app.api_get_output_ai_review(project_id="p_ro", name=mp4.name)
                self.assertFalse(get_res["exists"])
                self.assertFalse((proj / "04_workspace" / "_qa_reports").exists())

    def test_longform_gemini_block_fallback_to_edge_propagates_to_gate2(self) -> None:
        import longform_vlog as lf
        import soundfile as sf
        import voice_engine as ve

        sr = 24000
        t = np.arange(int(sr * 1.0), dtype=np.float32) / float(sr)
        fake_wav_pcm = (0.3 * np.sin(2.0 * math.pi * 200.0 * t)).astype(np.float32)

        def _fake_edge(text, out_wav, *args, **kwargs):
            sf.write(str(out_wav), fake_wav_pcm, sr)
            return True

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_wav = root / "voice.wav"
            out_srt = root / "voice.srt"
            plan = {
                "target_duration_sec": 12.0,
                "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 12.0}],
                "segments": [],
            }
            chapter_script = {
                "video_title": "Test Gemini Fallback",
                "chapters": [
                    {
                        "index": 1,
                        "narration_blocks": [
                            {"speaker": "A", "emotion": "neutral", "text": "Hôm nay trời đẹp quá trời luôn nè mọi người ơi."},
                        ],
                    }
                ],
            }
            with (
                mock.patch.object(ve, "synth_gemini_tts_wav", return_value=False),
                mock.patch.object(ve, "synth_gemini_tts_batch_wav", return_value=None, create=True),
                mock.patch.object(ve, "is_gemini_tts_all_rpd_exhausted", return_value=True),
                mock.patch.object(lf, "_synth_edge_tts_wav", side_effect=_fake_edge),
            ):
                voice_res = lf.build_longform_voice_and_srt(
                    chapter_script=chapter_script,
                    plan=plan,
                    out_wav_path=out_wav,
                    out_srt_path=out_srt,
                    voice_preset="gemini_kore_nu_lanh",
                    sentence_cache={},
                )
            # Consumer check: line_records MUST record actual_engine='edge_tts' and rpd_exhausted=True
            lrecs = voice_res.get("line_records") or []
            self.assertEqual(len(lrecs), 1)
            self.assertEqual(lrecs[0]["requested_engine"], "gemini_tts")
            self.assertEqual(lrecs[0]["actual_engine"], "edge_tts")
            self.assertTrue(lrecs[0]["rpd_exhausted"])
            self.assertEqual(lrecs[0]["chapter"], 1)
            self.assertEqual(lrecs[0]["line"], 1)

            # End-to-end through Gate 2 consumer
            g2 = video_qa.evaluate_gate2_voice(voice_res, speaker_voices={"A": "gemini_kore_nu_lanh"})
            self.assertEqual(g2["status"], "BLOCK")
            self.assertTrue(g2["metrics"]["rpd_exhausted"])
            fb_iss = next(i for i in g2["issues"] if i["code"] == "TTS_FALLBACK_EDGE")
            self.assertEqual(fb_iss["target_ref"]["chapter"], 1)
            self.assertEqual(fb_iss["target_ref"]["line"], 1)
            self.assertEqual(fb_iss["retry_action"], "manual_review")

    def test_v1193_tag_stripping_srt_leak_blocker_timing_warn_and_summary(self):
        import base64
        import httpx
        import voice_engine as ve

        # 1. strip_vieneu_emotion_tags removes [thì thầm], [ngạc nhiên], [cười], [thở dài], [hắng giọng], [whispering]
        raw = "[thì thầm] Mà hết cười, [ngạc nhiên] ủa alo? [cười nhẹ] vui ghê [SFX:pop] [whispering] ok!"
        cleaned = ve.strip_vieneu_emotion_tags(raw)
        self.assertNotIn("[thì thầm]", cleaned)
        self.assertNotIn("[ngạc nhiên]", cleaned)
        self.assertNotIn("[cười nhẹ]", cleaned)
        self.assertNotIn("[whispering]", cleaned)
        self.assertIn("[SFX:pop]", cleaned)
        self.assertIn("Mà hết cười", cleaned)

        # 2. synth_gemini_tts_wav strips Vietnamese bracket tags from parts[0].text while keeping emotion in style
        seen_payloads: list[dict] = []
        fake_pcm = (b"\x00\x00" * 4800)

        class _FakeResp:
            status_code = 200
            headers: dict = {}

            def json(self):
                return {
                    "candidates": [{
                        "content": {
                            "parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(fake_pcm).decode("ascii")}}]
                        }
                    }]
                }

        def _fake_post(_self, _url, **kw):
            seen_payloads.append(kw.get("json") or {})
            return _FakeResp()

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cdir = td_p / "gc"
            cdir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(ve, "GEMINI_TTS_CACHE_DIR", cdir),
                mock.patch.object(ve, "GEMINI_TTS_USAGE_FILE", td_p / "usage.json"),
                mock.patch.object(ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(httpx.Client, "post", new=_fake_post),
            ):
                ok = ve.synth_gemini_tts_wav(
                    "[thì thầm] Mà hết cười rần rần.",
                    td_p / "out.wav",
                    voice_name="Leda",
                    emotion="whisper",
                    accent="south",
                    gender="female",
                )
            self.assertTrue(ok)
            self.assertTrue(seen_payloads)
            part = seen_payloads[0]["contents"][0]["parts"][0]
            self.assertNotIn("[thì thầm]", part["text"])
            self.assertIn("Mà hết cười", part["text"])
            self.assertIn("whisper", json.dumps(seen_payloads[0]).lower())

        # 3. Gate 4 blocks SRT emotion tag leak & passes clean SRT
        with tempfile.TemporaryDirectory() as td:
            bad_srt = Path(td) / "bad.srt"
            bad_srt.write_text("1\n00:01:56,000 --> 00:01:59,000\n[thì thầm] Mà hết cười\n", encoding="utf-8")
            g4_bad = video_qa.evaluate_gate4_media(None, srt_path=bad_srt, mute_voice=False)
            self.assertEqual(g4_bad["status"], "BLOCK")
            leak_iss = next(i for i in g4_bad["issues"] if i["code"] == "SRT_EMOTION_TAG_LEAK")
            self.assertAlmostEqual(leak_iss["timestamp_sec"], 116.0, places=1)

            good_srt = Path(td) / "good.srt"
            good_srt.write_text("1\n00:01:56,000 --> 00:01:59,000\nMà hết cười\n", encoding="utf-8")
            g4_good = video_qa.evaluate_gate4_media(None, srt_path=good_srt, mute_voice=False)
            self.assertEqual(g4_good["status"], "PASS")

        # 4. Gate 2 warns when >= 15% (>= 5) turns dropped by timing_conflict
        g2_tc = video_qa.evaluate_gate2_voice({
            "narration_coverage": {
                "speakers": {"A": {"sentences": 10}, "B": {"sentences": 10}},
                "missing_turn_reasons": [
                    {"chapter": 1, "line": i, "speaker": "A", "reason": "timing_conflict"}
                    for i in range(11, 17)
                ],
            }
        })
        self.assertEqual(g2_tc["status"], "WARN")
        self.assertTrue(any(i["code"] == "VOICE_TIMING_CONFLICT_HIGH" for i in g2_tc["issues"]))

        # 5. summarize_qa_report exposes critic fields and top_issue
        rep = {
            "overall_status": "WARN",
            "scores": {"overall": 88},
            "gates": {"gate_5_critic": {"status": "WARN", "score": 82, "summary": "Nhịp vui nhưng câu chốt Ch2 hơi vội."}},
            "issues": [{"severity": "WARN", "message": "Có 6 lượt timing_conflict."}],
        }
        qsum = video_qa.summarize_qa_report(rep)
        self.assertEqual(qsum["critic_status"], "WARN")
        self.assertEqual(qsum["critic_score"], 82)
        self.assertIn("Ch2 hơi vội", qsum["critic_summary"])
        self.assertIn("timing_conflict", qsum["top_issue"])

    def test_v1194_pacing_dominance_opening_drag_and_critic_prompt(self) -> None:
        # 1. Single clip dominating 27.5% across 12 sources with 14 consecutive shots -> BLOCK
        segs = [
            {"source": "IMG_0149.MOV", "duration": 2.4, "timeline_start": i * 2.4, "timeline_end": (i + 1) * 2.4}
            for i in range(14)
        ] + [
            {"source": f"clip_{j:02d}.mp4", "duration": 8.0, "timeline_start": 33.6 + j * 8.0, "timeline_end": 33.6 + (j + 1) * 8.0}
            for j in range(11)
        ]
        plan = {
            "segments": segs,
            "golden_moments": [
                {"source": "DJI_1.MP4", "tl_start": 5.0, "tl_end": 12.5, "duration_sec": 7.5, "has_melody": False, "transcript": "Đi kì không"},
                {"source": "IMG_0149.MOV", "tl_start": 18.0, "tl_end": 25.5, "duration_sec": 7.5, "has_melody": False, "transcript": "Bà anh đi"},
            ],
        }
        cov = {
            "chapters": [{"index": 1, "eligible_sec": 24.2, "ai_sec": 20.1, "raw_speech_excluded_sec": 15.0, "coverage_pct": 83.1}],
            "missing_turns": [[1, 3], [1, 5], [1, 7]],
            "missing_turn_reasons": [
                {"chapter": 1, "line": 3, "speaker": "A", "reason": "timing_conflict"},
                {"chapter": 1, "line": 5, "speaker": "B", "reason": "timing_conflict"},
                {"chapter": 1, "line": 7, "speaker": "A", "reason": "tts_failed"},
            ],
            "line_records": [{"start_sec": 0.5, "duration_sec": 2.0}, {"start_sec": 26.0, "duration_sec": 3.0}],
        }
        pacing = video_qa.analyze_plan_pacing_metrics(plan, cov)
        self.assertEqual(pacing["unique_sources"], 12)
        self.assertEqual(pacing["clip_dominance"][0]["source"], "IMG_0149.MOV")
        self.assertGreaterEqual(pacing["clip_dominance"][0]["share_pct"], 26.0)
        self.assertEqual(pacing["clip_dominance"][0]["max_consecutive_shots"], 14)
        self.assertEqual(pacing["opening_35s_golden_sec"], 15.0)
        self.assertEqual(pacing["ch1_timing_conflicts"], 2)

        g1 = video_qa.evaluate_gate1_script(
            script_text="Đây là một kịch bản kiểm thử đầy đủ dài hơn năm từ để qua kiểm tra rỗng.",
            target_duration_sec=120.0,
            plan_pacing=pacing,
        )
        self.assertEqual(g1["status"], "BLOCK")
        dom_issue = next((i for i in g1["issues"] if i["code"] == "SINGLE_CLIP_DOMINANCE"), None)
        drag_issue = next((i for i in g1["issues"] if i["code"] == "OPENING_DRAG_SILENCE"), None)
        self.assertIsNotNone(dom_issue)
        self.assertEqual(dom_issue["retry_action"], "rerender_segment")
        self.assertIsNotNone(drag_issue)
        self.assertEqual(drag_issue["retry_action"], "rewrite_script")

        # 2. Critic prompt embeds clip_dominance, golden_moments, chapter_coverage, and rubric rules
        prompt = video_qa._build_critic_prompt(
            {"video_name": "test.mp4", "content_vibe": "pov_comedy", "plan_pacing": pacing},
            local_only=False,
            contact_sheet_info={"timestamps_sec": [0.8, 12.0, 24.0]},
        )
        self.assertIn("clip_dominance", prompt)
        self.assertIn("IMG_0149.MOV", prompt)
        self.assertIn("golden_moments", prompt)
        self.assertIn("chapter_coverage", prompt)
        self.assertIn("opening_35s", prompt)
        self.assertIn("Lặp góc quay", prompt)

    def test_v1195_auto_heal_policy_rpd_guard_and_max_one_pass(self) -> None:
        # 1. Hard guard: NEVER heal when heal_used >= max_heals
        g1_block = {
            "gate": "GATE_1_SCRIPT",
            "status": "BLOCK",
            "summary": "Clip dominant",
            "issues": [{"severity": "BLOCK", "code": "SINGLE_CLIP_DOMINANCE", "retry_action": "rerender_segment"}],
        }
        self.assertIsNotNone(video_qa.plan_auto_heal_action(g1_block, heal_used=0))
        self.assertIsNone(video_qa.plan_auto_heal_action(g1_block, heal_used=1))

        # 2. Hard guard: NEVER heal on 429 RPD exhausted (single gate or full report)
        g2_rpd = {
            "gate": "GATE_2_VOICE",
            "status": "BLOCK",
            "summary": "Gemini fallback",
            "metrics": {"rpd_exhausted": True},
            "issues": [{"severity": "BLOCK", "code": "VOICE_FALLBACK_EDGE", "details": {"rpd_exhausted": True}}],
        }
        self.assertIsNone(video_qa.plan_auto_heal_action(g2_rpd, heal_used=0))
        full_rpd = {"gates": {"gate_2_voice": g2_rpd}, "issues": g2_rpd["issues"], "rpd_exhausted": True}
        self.assertIsNone(video_qa.plan_auto_heal_action(full_rpd, heal_used=0))

        # 3. Non-RPD Gate 2 blocker can heal once
        g2_transient = {
            "gate": "GATE_2_VOICE",
            "status": "BLOCK",
            "summary": "TTS transient failed",
            "metrics": {"rpd_exhausted": False},
            "issues": [{"severity": "BLOCK", "code": "VOICE_SYNTH_FAILED"}],
        }
        act_g2 = video_qa.plan_auto_heal_action(g2_transient, heal_used=0)
        self.assertEqual(act_g2["stage"], "voice")
        self.assertEqual(act_g2["action"], "resynth_voice")

        # 4. Low Gate 5 critic score with actionable issue triggers targeted post-render heal
        full_low_critic = {
            "gates": {"gate_4_media": {"status": "PASS"}, "gate_5_critic": {"status": "WARN", "score": 68}},
            "ai_critic": {"used": True, "score": 68, "summary": "Khúc đầu lặp và trì."},
            "issues": [
                {
                    "severity": "WARN",
                    "code": "CRITIC_PACING_ISSUE",
                    "message": "30s đầu lặp cảnh tĩnh và hơi trì.",
                    "retry_action": "rewrite_script",
                }
            ],
        }
        act_post = video_qa.plan_auto_heal_action(full_low_critic, heal_used=0)
        self.assertEqual(act_post["stage"], "post_render")
        self.assertEqual(act_post["action"], "rewrite_script")
        self.assertTrue(act_post["tighten_clip_cap"])
        self.assertTrue(act_post["disable_golden_moments"])

        # 5. _req_for_project accepts auto_heal and still sanitizes invalid strings
        from webapp import app as webapp_app

        req_ok = webapp_app._req_for_project(
            webapp_app.OneClickPipelineReq(project_ids=["p1"], project_configs={"p1": {"qa_gate_mode": "auto_heal"}}),
            "p1",
            False,
        )
        self.assertEqual(req_ok.qa_gate_mode, "auto_heal")
        req_bad = webapp_app._req_for_project(
            webapp_app.OneClickPipelineReq(project_ids=["p1"], project_configs={"p1": {"qa_gate_mode": "bogus"}}),
            "p1",
            False,
        )
        self.assertEqual(req_bad.qa_gate_mode, "stop_on_blocker")

    def test_v1197_mihu_agent_rubric_v3_ae_checks_and_focus_timestamps(self) -> None:
        self.assertEqual(video_qa.QA_RUBRIC_VERSION, "qa_rubric_v3")
        # 1. Gate 4 flags truncated Vietnamese AE headline & off-subject portrait-in-16:9 spotlight
        ae_evs = [
            {"kind": "mag_cover", "start_sec": 20.0, "end_sec": 21.7, "mid_sec": 20.85, "headline": "TƯỞNG ĐÂU TOÀN NHÂN", "source_portrait": False},
            {"kind": "spotlight", "start_sec": 64.0, "end_sec": 65.8, "mid_sec": 64.9, "headline": "GỒNG NÉT", "track_x_range": [18.5, 22.0], "source_portrait": True},
        ]
        g4 = video_qa.evaluate_gate4_media(
            None,
            av_audit={"video_dur": 120.0, "audio_dur": 120.0, "av_drift_sec": 0.02},
            ae_overlay_events=ae_evs,
            aspect_ratio="16:9",
        )
        codes = {i["code"] for i in g4["issues"]}
        self.assertIn("AE_HEADLINE_TRUNCATED", codes)
        self.assertIn("AE_SPOTLIGHT_OFF_SUBJECT", codes)

        # 2. Critic prompt identifies as MiHu Agent & explicitly forbids false golden_moments=[] penalty
        prompt = video_qa._build_critic_prompt(
            {"video_name": "yep.mp4", "content_vibe": "pov_comedy", "ae_overlay_events": ae_evs},
            local_only=False,
            contact_sheet_info={"timestamps_sec": [20.85, 64.9]},
        )
        self.assertIn("MiHu Agent", prompt)
        self.assertIn("golden_moments = []", prompt)
        self.assertIn("TUYỆT ĐỐI KHÔNG chê thiếu Golden Moment", prompt)
        self.assertIn("dual_collage", prompt)

        # 3. run_full_video_qa injects AE event mid_sec into contact sheet focus_timestamps_sec
        captured_focus: list[float] = []

        def _fake_cs(vp, out_p, *, grid="4x3", focus_timestamps_sec=None, **kw):
            captured_focus.extend(focus_timestamps_sec or [])
            return {"path": str(out_p), "grid": grid, "frame_count": 12, "timestamps_sec": list(focus_timestamps_sec or [])}

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mp4 = root / "05_output" / "yep_test.mp4"
            mp4.parent.mkdir(parents=True, exist_ok=True)
            mp4.write_bytes(b"\x00" * 1024)
            with (
                mock.patch.object(video_qa, "build_contact_sheet", side_effect=_fake_cs),
                mock.patch.object(video_qa, "probe_video_streams", return_value={"exists": True, "size_bytes": 20480, "duration_sec": 120.0, "width": 1920, "height": 1080, "fps": 30.0, "has_video": True, "has_audio": True}),
                mock.patch.object(video_qa, "measure_audio_loudness", return_value={"mean_volume_db": -16.0, "max_volume_db": -1.0}),
            ):
                video_qa.run_full_video_qa(
                    video_path=mp4,
                    project_root=root,
                    render_meta={
                        "aspect_ratio": "16:9",
                        "mute_voice": True,
                        "ae_overlay_events": [
                            {"kind": "spotlight", "mid_sec": 64.9, "headline": "GỒNG NÉT", "source_portrait": True, "track_x_range": [45.0, 52.0]},
                            {"kind": "mag_cover", "mid_sec": 20.85, "headline": "TƯỞNG ĐÂU TOÀN NHÂN VIÊN", "source_portrait": False},
                        ],
                    },
                    run_critic=False,
                    force=True,
                )
        self.assertIn(64.9, captured_focus)
        self.assertIn(20.85, captured_focus)


if __name__ == "__main__":
    unittest.main()
