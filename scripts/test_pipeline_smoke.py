"""Fast Shift-Left smoke tests covering end-to-end config, queue, retry, and static AST checks.

Run before every commit:
    .\\03_voice_clone\\venv\\Scripts\\python.exe -m unittest scripts/test_pipeline_smoke.py -v
"""
from __future__ import annotations

import ast
import builtins
import inspect
import pathlib
import sys
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import longform_vlog as lf
from mcp_server import catalog, intent
from webapp import app as webapp_app


class PipelineSmokeTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest import mock
        import project_manager as _pm
        import voice_engine as _ve

        self._tts_usage_td = tempfile.TemporaryDirectory()
        self._tts_usage_patch = mock.patch.object(
            _ve, "GEMINI_TTS_USAGE_FILE", pathlib.Path(self._tts_usage_td.name) / "gemini_tts_usage.json"
        )
        self._tts_usage_patch.start()
        self.addCleanup(self._tts_usage_patch.stop)
        self.addCleanup(self._tts_usage_td.cleanup)

        # Hard sandbox: isolate project_manager & webapp_app from real projects/ and active_project.json
        self._projects_td = tempfile.TemporaryDirectory()
        fake_projects_dir = pathlib.Path(self._projects_td.name) / "projects"
        fake_projects_dir.mkdir(parents=True, exist_ok=True)
        fake_active_file = pathlib.Path(self._projects_td.name) / "active_project.json"
        self._pm_projects_patch = mock.patch.object(_pm, "PROJECTS_DIR", fake_projects_dir)
        self._pm_active_patch = mock.patch.object(_pm, "ACTIVE_PROJECT_FILE", fake_active_file)
        self._pm_projects_patch.start()
        self._pm_active_patch.start()
        self.addCleanup(self._pm_projects_patch.stop)
        self.addCleanup(self._pm_active_patch.stop)
        if hasattr(webapp_app, "PROJECTS_DIR"):
            self._app_projects_patch = mock.patch.object(webapp_app, "PROJECTS_DIR", fake_projects_dir)
            self._app_projects_patch.start()
            self.addCleanup(self._app_projects_patch.stop)
        self.addCleanup(self._projects_td.cleanup)

    def test_req_for_project_keeps_dialogue_guests_typed(self):
        base = webapp_app.OneClickPipelineReq(pipeline_category="long_vlog")
        guest_payload = [
            {
                "name": "Khanh",
                "voice_preset": "edge_hoaimy_koc",
                "personality": "Hai tinh, noi ngan",
                "sticker": "",
            }
        ]
        # 1. Normal list[dict] from frontend project_configs
        merged = webapp_app._req_for_project(
            base.model_copy(
                update={
                    "project_configs": {
                        "demo_proj": {
                            "dialogue_guests": guest_payload,
                            "speaker_a_personality": "Adam Viral",
                            "speaker_b_personality": "Ca khia duyen",
                            "face_blur_icon": "random_person",
                            "allow_ai_overlap": False,
                            "enable_motion_zoom": False,
                        }
                    }
                }
            ),
            "demo_proj",
            multi_projects=True,
        )
        self.assertEqual(len(merged.dialogue_guests), 1)
        self.assertIsInstance(merged.dialogue_guests[0], webapp_app.DialogueGuest)
        self.assertEqual(merged.dialogue_guests[0].model_dump()["name"], "Khanh")
        self.assertEqual(merged.speaker_a_personality, "Adam Viral")
        self.assertEqual(merged.speaker_b_personality, "Ca khia duyen")
        self.assertEqual(merged.face_blur_icon, "random_person")
        self.assertFalse(merged.allow_ai_overlap)
        self.assertFalse(merged.enable_motion_zoom)

        # 2. Legacy stringified list (previously corrupted by str_fields) must also recover cleanly
        recovered = webapp_app._parse_dialogue_guests(str(guest_payload))
        self.assertEqual(len(recovered), 1)
        self.assertIsInstance(recovered[0], webapp_app.DialogueGuest)
        self.assertEqual(recovered[0].voice_preset, "edge_hoaimy_koc")

    def test_vibe_pacing_stays_distinct_under_turbo(self):
        cin = lf.get_vibe_editing_profile("cinematic_deep", "turbo")
        com = lf.get_vibe_editing_profile("pov_comedy", "turbo")
        pod = lf.get_vibe_editing_profile("couple_podcast", "turbo")
        self.assertGreater(cin["shot_sec"], com["shot_sec"])
        self.assertGreater(cin["sentence_pause_sec"], com["sentence_pause_sec"])
        self.assertGreater(pod["shot_sec"], com["shot_sec"])

    def test_zoom_and_overlap_defaults_are_safe(self):
        req = webapp_app.OneClickPipelineReq()
        self.assertFalse(req.enable_motion_zoom)
        self.assertFalse(req.allow_ai_overlap)
        sig = inspect.signature(lf.build_longform_voice_and_srt)
        self.assertIs(sig.parameters["allow_ai_overlap"].default, False)
        src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('if enable_motion_zoom else []', src)
        self.assertIn("_auto_broll_zoom = False", src)
        for field in ("speaker_a_personality", "speaker_b_personality", "allow_ai_overlap", "enable_motion_zoom"):
            self.assertIn(field, intent.EXTRA)
            self.assertIn(field, str(catalog.__dict__))

    def test_quality_gate_reports_speakers_and_warnings(self):
        qg = webapp_app._build_longform_quality_gate(
            req_vibe="pov_comedy",
            eff_vibe="pov_comedy",
            pacing="turbo",
            req_audio_mode="flexible",
            eff_audio_mode="flexible",
            mute_voice=False,
            narration_coverage={"turns_total": 10, "turns_placed": 9, "timeline_pct": 65.0, "target_basis": "timeline"},
            audio_cues=[{"speaker": "A"}] * 5 + [{"speaker": "B"}] * 3 + [{"speaker": "C"}],
            audio_mix={"sfx_count": 0},
            sfx_requested="auto",
            stickers_actual=4,
        )
        self.assertEqual(qg["speaker_counts"], {"A": 5, "B": 3, "C": 1})
        self.assertEqual(qg["turns_dropped"], 1)
        self.assertEqual(qg["cast_count"], 3)
        self.assertGreaterEqual(len(qg["warnings"]), 2)

    def test_pipeline_does_not_overwrite_project_faces_json(self):
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        # save_face_privacy_config must only be called from user-initiated API endpoints, never pipeline runs
        self.assertNotIn("_fp.save_face_privacy_config(", app_src[app_src.find("def _run_longform_pipeline"):app_src.find("def _run_one_click_pipeline")])
        self.assertNotIn("_fp_short.save_face_privacy_config(", app_src)

    def test_app_py_has_no_undefined_ffmpeg_or_resolve_calls(self):
        app_path = SCRIPTS_DIR / "webapp" / "app.py"
        tree = ast.parse(app_path.read_text(encoding="utf-8"), filename=str(app_path))
        defined = set(dir(builtins))

        def _collect(nodes):
            for node in nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    defined.add(node.name)
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            defined.add(t.id)
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    defined.add(node.target.id)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    for a in node.names:
                        defined.add(a.asname or a.name.split(".")[0])
                elif isinstance(node, (ast.If, ast.Try, ast.With)):
                    for attr in ("body", "orelse", "handlers", "finalbody"):
                        val = getattr(node, attr, None)
                        if not val:
                            continue
                        if attr == "handlers":
                            for h in val:
                                if h.name:
                                    defined.add(h.name)
                                _collect(h.body)
                        else:
                            _collect(val)

        # Include nested local defs too so valid nested helpers aren't flagged.
        _collect(tree.body)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defined.add(node.name)

        bad = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                if name not in defined and any(k in name.lower() for k in ("ffmpeg", "ffprobe", "resolve_", "find_")):
                    bad.append((node.lineno, name))
        self.assertEqual(bad, [], f"Undefined helper calls in app.py: {bad}")

    def test_clip_words_preserves_vietnamese_words(self):
        out = lf._clip_words("YEP VINHOMES: HỨA NGỦ SỚM MÀ LẠC XUYÊN ĐÊM", 40)
        self.assertNotIn("XUYÊN ĐÊ", out if not out.endswith("ĐÊM") else "")
        self.assertLessEqual(len(out), 40)
        self.assertEqual(
            lf._clip_words("YEP VINHOMES: HỨA NGỦ SỚM MÀ LẠC XUYÊN ĐÊM", 54),
            "YEP VINHOMES: HỨA NGỦ SỚM MÀ LẠC XUYÊN ĐÊM",
        )

    def test_dialogue_cast_balance_lifecycle_and_mcp(self):
        from mcp_server import managed

        self.assertEqual(managed.ENUMS.get("dialogue_cast_balance"), ["hosts_guests", "even"])
        self.assertIn("dialogue_cast_balance", catalog.SAFE)
        self.assertIn("dialogue_cast_balance", webapp_app.PIPELINE_DEFAULT_KEYS)
        req = webapp_app.OneClickPipelineReq(
            project_id="proj_a",
            pipeline_category="long_vlog",
            dual_voice_mode="dialogue",
            dialogue_cast_balance="hosts_guests",
            project_configs={"proj_a": {"dialogue_cast_balance": "even"}},
        )
        out = webapp_app._req_for_project(req, "proj_a", True)
        self.assertEqual(out.dialogue_cast_balance, "even")

    def test_quality_gate_warns_zero_speaker_with_reason(self):
        report = webapp_app._build_longform_quality_gate(
            req_vibe="pov_comedy",
            eff_vibe="pov_comedy",
            pacing="turbo",
            req_audio_mode="flexible",
            eff_audio_mode="flexible",
            mute_voice=False,
            narration_coverage={
                "turns_total": 10,
                "turns_placed": 8,
                "speakers": {
                    "A": {"sentences": 4, "seconds": 10.0},
                    "B": {"sentences": 4, "seconds": 10.0},
                    "C": {"sentences": 0, "seconds": 0.0},
                },
                "missing_turn_reasons": [
                    {"chapter": 1, "line": 7, "speaker": "C", "reason": "tts_failed"},
                    {"chapter": 2, "line": 9, "speaker": "C", "reason": "tts_failed"},
                ],
            },
            audio_cues=[{"speaker": "A"}, {"speaker": "B"}],
            audio_mix={"sfx_count": 2},
            sfx_requested="balanced",
            stickers_actual=4,
        )
        self.assertTrue(
            any("C" in w and "tts_failed" in w for w in report["warnings"]),
            f"Expected warning for missing speaker C: {report['warnings']}",
        )
        self.assertEqual(len(report["missing_turn_reasons"]), 2)

    def test_speaker_pop_moments_density_for_two_minutes(self):
        plan = {
            "target_duration_sec": 127.0,
            "main_window": [7.0, 127.0],
            "chapters": [{"start_sec": 7.0}, {"start_sec": 49.4}, {"start_sec": 89.9}],
        }
        windows = [
            [15.0, 18.0, 0, ""],
            [18.4, 21.0, 1, "comeback"],
            [35.0, 38.0, 0, ""],
            [38.3, 41.0, 1, "punchline"],
            [60.0, 63.0, 0, ""],
            [63.4, 66.0, 1, "reaction"],
            [100.0, 103.0, 0, ""],
            [103.3, 106.0, 1, "punchline"],
        ]
        pops = lf._select_speaker_pop_moments(plan, windows, [])
        self.assertGreaterEqual(len(pops), 3, f"Expected >= 3 pops on 127s video, got {pops}")

    def test_prerender_gate_blocks_edge_tts_opening_loss_and_long_gap(self):
        cov = {
            "speakers": {
                "A": {"sentences": 1, "seconds": 3.88},
                "B": {"sentences": 7, "seconds": 24.33},
                "C": {"sentences": 7, "seconds": 17.55},
                "D": {"sentences": 6, "seconds": 22.62},
            },
            "missing_turn_reasons": [
                {"chapter": 0, "line": 1, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 1, "line": 1, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 1, "line": 9, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 2, "line": 2, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 2, "line": 6, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 3, "line": 1, "speaker": "A", "reason": "tts_failed"},
                {"chapter": 3, "line": 5, "speaker": "A", "reason": "tts_failed"},
            ],
            "long_gaps": [{"start_sec": 0.0, "end_sec": 21.34, "protected_sec": 0.0}],
        }
        errs = webapp_app._check_longform_prerender_gate(
            cov, mute_voice=False, speaker_voices={"A": "edge_hoaimy_koc"}
        )
        self.assertTrue(any("Hook" in e and "edge_hoaimy_koc" in e for e in errs), errs)
        self.assertTrue(any("7/8" in e for e in errs), errs)
        self.assertTrue(any("0.0s → 21.3s" in e for e in errs), errs)

        # Clean run passes gate with zero errors
        clean_cov = {
            "speakers": {"A": {"sentences": 7, "seconds": 20.0}, "B": {"sentences": 7, "seconds": 20.0}},
            "missing_turn_reasons": [],
            "long_gaps": [{"start_sec": 0.0, "end_sec": 3.5, "protected_sec": 0.0}],
        }
        self.assertEqual(webapp_app._check_longform_prerender_gate(clean_cov, mute_voice=False), [])

    def test_quality_gate_warns_partial_tts_failed_and_long_gap(self):
        report = webapp_app._build_longform_quality_gate(
            req_vibe="pov_comedy",
            eff_vibe="pov_comedy",
            pacing="turbo",
            req_audio_mode="flexible",
            eff_audio_mode="flexible",
            mute_voice=False,
            narration_coverage={
                "turns_total": 8,
                "turns_placed": 1,
                "speakers": {"A": {"sentences": 1, "seconds": 3.88}},
                "missing_turn_reasons": [
                    {"chapter": 0, "line": 1, "speaker": "A", "reason": "tts_failed"},
                    {"chapter": 1, "line": 1, "speaker": "A", "reason": "tts_failed"},
                ],
                "long_gaps": [{"start_sec": 0.0, "end_sec": 21.34, "protected_sec": 0.0}],
            },
            audio_cues=[{"speaker": "A"}],
            audio_mix={"sfx_count": 2},
            sfx_requested="auto",
            stickers_actual=4,
        )
        self.assertTrue(any("tts_failed" in w and "2/3" in w for w in report["warnings"]), report["warnings"])
        self.assertTrue(any("21.3" in w for w in report["warnings"]), report["warnings"])

    def test_guest_mode_keeps_same_gender_f5_fallback_enabled(self):
        src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        marker = 'fb_pair = _ensure_f5_model_and_ref(s_cfg["hybrid_f5_ref"])'
        idx = src.find(marker)
        self.assertGreater(idx, 0)
        window = src[max(0, idx - 220) : idx]
        self.assertNotIn("if guests:\n            return False", window)
        self.assertIn("if slot_idx != 0 and not guests:", src)

    def test_f5_ref_wps_speed_factor_balances_slow_and_fast_samples(self):
        import tempfile, wave
        with tempfile.TemporaryDirectory() as d:
            dp = pathlib.Path(d)
            for name, words, expected_op in [("slow", 27, ">"), ("fast", 69, "<"), ("ideal", 48, "near")]:
                wp = dp / f"{name}.wav"
                tp = dp / f"{name}.txt"
                with wave.open(str(wp), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(b"\x00\x00" * (24000 * 12))
                tp.write_text(" ".join(["chào"] * words), encoding="utf-8")
                f = lf._calc_f5_ref_wps_speed_factor(wp, target_wps=4.0)
                if expected_op == ">":
                    self.assertGreater(f, 1.2, f"slow sample should speed up, got {f}")
                elif expected_op == "<":
                    self.assertLess(f, 0.9, f"fast sample should slow down, got {f}")
                else:
                    self.assertAlmostEqual(f, 1.0, delta=0.05)
        self.assertEqual(lf._calc_f5_ref_wps_speed_factor(None), 1.0)

    def test_quality_gate_warns_speaker_speed_skew(self):
        report = webapp_app._build_longform_quality_gate(
            req_vibe="pov_comedy",
            eff_vibe="pov_comedy",
            pacing="turbo",
            req_audio_mode="flexible",
            eff_audio_mode="flexible",
            mute_voice=False,
            narration_coverage={
                "turns_total": 13,
                "turns_placed": 13,
                "speakers": {
                    "A": {"sentences": 7, "seconds": 19.25},
                    "D": {"sentences": 6, "seconds": 32.19},
                },
                "missing_turn_reasons": [],
            },
            audio_cues=[{"speaker": "A"}, {"speaker": "D"}],
            audio_mix={"sfx_count": 4},
            sfx_requested="auto",
            stickers_actual=5,
        )
        self.assertTrue(any("Lệch nhịp giọng" in w and "D" in w for w in report["warnings"]), report["warnings"])

    def test_saved_lf_cfg_persists_voice_preset(self):
        src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        marker = '"secondary_voice_preset": str(getattr(req, "secondary_voice_preset", "") or ""),'
        idx = src.find(marker)
        self.assertGreater(idx, 0)
        window = src[max(0, idx - 160) : idx + len(marker)]
        self.assertIn('"voice_preset": str(getattr(req, "voice_preset", "") or ""),', window)

    def test_series_sync_keys_split_style_and_cast_safely(self):
        style_k = set(webapp_app.SERIES_STYLE_KEYS)
        cast_k = set(webapp_app.SERIES_CAST_KEYS)
        self.assertEqual(style_k & cast_k, set(), "Style and cast keys must be disjoint")
        self.assertIn("content_vibe", style_k)
        self.assertIn("voice_preset", cast_k)
        self.assertIn("dialogue_guests", cast_k)
        self.assertNotIn("voice_preset", style_k)
        for protected in ("product_note", "vlog_title", "ordered_clips", "face_blur_enabled", "plate_blur_enabled"):
            self.assertNotIn(protected, style_k | cast_k)
        self.assertFalse(webapp_app.SeriesSaveLinksReq().sync_cast)

    def test_normalize_sentence_tempo_pcm_respects_bounds(self):
        import numpy as np
        sr = 24000
        # Short exclamation (1-2 words) is untouched; 3+ word comebacks now normalize
        short = np.zeros(sr * 2, dtype=np.float32)
        self.assertIs(lf._normalize_sentence_tempo_pcm(short, sr, "Ủa hả"), short)
        # Ideal speed (~4.4 wps: 9 words in 2.0s) is untouched
        ideal = np.zeros(sr * 2, dtype=np.float32)
        self.assertIs(lf._normalize_sentence_tempo_pcm(ideal, sr, "một hai ba bốn năm sáu bảy tám chín"), ideal)
        # Slow speech (6 words in 3.0s = 2.0 wps) speeds up cleanly with pitch-preserving atempo
        slow = np.sin(np.linspace(0, 440 * 2 * np.pi * 3.0, sr * 3, dtype=np.float32)) * 0.2
        out = lf._normalize_sentence_tempo_pcm(slow, sr, "một hai ba bốn năm sáu")
        self.assertLess(len(out), len(slow) * 0.85, f"Expected speedup, got {len(out)}/{len(slow)}")

    def test_opening_catchphrase_and_pov_comedy_tuning(self):
        # Catchphrase stays strictly per-project (not overwritten by Series Style or Cast sync)
        self.assertNotIn("opening_catchphrase", webapp_app.SERIES_STYLE_KEYS)
        self.assertNotIn("opening_catchphrase", webapp_app.SERIES_CAST_KEYS)
        self.assertIn("opening_catchphrase", catalog.SAFE)
        req = webapp_app.OneClickPipelineReq(
            project_id="proj_a",
            pipeline_category="long_vlog",
            opening_catchphrase="",
            project_configs={"proj_a": {"opening_catchphrase": "Chào mấy con vợ!"}},
        )
        out = webapp_app._req_for_project(req, "proj_a", True)
        self.assertEqual(out.opening_catchphrase, "Chào mấy con vợ!")
        # pov_comedy gentle pause & rate tuning
        prof = lf.VIBE_EDITING_PROFILES["pov_comedy"]
        self.assertEqual(prof["sentence_pause_sec"], 0.28)
        self.assertEqual(prof["voice_rate_offset"], "+3%")

    def test_builtin_reaction_library_and_deadpan_warning_guard(self):
        lib = lf.reaction_library("auto", sticker_inventory=[])
        self.assertGreaterEqual(len(lib), 5, f"Expected built-in animated stickers, got {len(lib)}")
        self.assertTrue(all(item["reaction"]["enabled"] for item in lib))
        # End-to-end _context_cues check (catches triggers/avoid list vs str mismatch)
        cues_out = lf._context_cues(
            [], {"chapter_title": "Tăng hai", "chapter_subtitle": "", "narration_blocks": []},
            10.0, 60.0, "rich",
            [[18.0, 21.0, "Cả bàn cười xỉu vì quá đỉnh luôn"]],
            lib, [], {}, "pov_comedy",
        )
        self.assertTrue(any(c.get("reactionSrc") for c in cues_out), f"Expected reaction cue in {cues_out}")
        # Blind round-robin fallback is intentionally disabled: neutral sentences without matching cues must not spawn random stickers
        meme_out_neutral = lf._context_cues(
            [], {"chapter_title": "Tăng hai", "chapter_subtitle": "", "narration_blocks": []},
            0.0, 50.0, "meme",
            [[8.0, 10.0, "một câu bình thường"], [18.0, 20.0, "câu thứ hai"]],
            lib, [], {}, "pov_comedy",
        )
        self.assertEqual([c for c in meme_out_neutral if c.get("reactionSrc")], [])
        # Sentences with real emotional cues spawn multiple distinct reactions across different zones
        meme_out = lf._context_cues(
            [], {"chapter_title": "Tăng hai", "chapter_subtitle": "", "narration_blocks": []},
            0.0, 50.0, "meme",
            [[8.0, 10.0, "Cả bàn cười xỉu luôn"], [18.0, 20.0, "Trời ơi bất ngờ quá đỉnh"], [28.0, 30.0, "Mlem ngon hết nước chấm"]],
            lib, [], {}, "pov_comedy",
        )
        meme_reacts = [c for c in meme_out if c.get("reactionSrc")]
        self.assertGreaterEqual(len(meme_reacts), 2, meme_out)
        self.assertGreaterEqual(len({c.get("position") for c in meme_reacts}), 2, meme_reacts)
        # All 29 curated Lottie JSON stems must exist on disk, and nonstop target must be (78, 92)
        import narration_coverage as nc
        import pathlib as _pl
        from mcp_server import managed as mcp_managed
        self.assertEqual(nc.flexible_target("nonstop"), (78, 92))
        self.assertIn("nonstop", mcp_managed.OPTIONS["pacing_preset"]["enum"])
        app_src = _pl.Path(__file__).resolve().parent.parent.joinpath("scripts", "webapp", "app.py").read_text(encoding="utf-8")
        self.assertIn('("auto", "chill", "balanced", "fast", "turbo", "nonstop")', app_src)
        self.assertGreaterEqual(len(lf.CURATED_LOTTIE_STICKERS), 100)
        for sid, stem in lf.CURATED_LOTTIE_STICKERS.items():
            p_json = _pl.Path(__file__).resolve().parent.parent / "assets" / "lottie_stickers" / f"{stem}.json"
            self.assertTrue(p_json.is_file(), f"Missing Lottie JSON for {sid}: {p_json}")
        # Short deadpan lines (1.55s/sent) must not trigger false speed-skew warning
        report = webapp_app._build_longform_quality_gate(
            req_vibe="pov_comedy",
            eff_vibe="pov_comedy",
            pacing="turbo",
            req_audio_mode="flexible",
            eff_audio_mode="flexible",
            mute_voice=False,
            narration_coverage={
                "turns_total": 15,
                "turns_placed": 15,
                "speakers": {
                    "A": {"sentences": 7, "seconds": 24.42},
                    "D": {"sentences": 8, "seconds": 12.44},
                },
                "missing_turn_reasons": [],
            },
            audio_cues=[{"speaker": "A"}, {"speaker": "D"}],
            audio_mix={"sfx_count": 5},
            sfx_requested="auto",
            stickers_actual=5,
        )
        self.assertFalse(any("Lệch nhịp giọng" in w for w in report["warnings"]), report["warnings"])

    def test_probe_media_cache_voice_sources_flag_and_smart_gzip(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as tmp:
            wav_p = Path(tmp) / "sample.wav"
            wav_p.write_bytes(b"RIFF0000WAVEfmt ")
            with patch.object(webapp_app.subprocess, "run") as mock_run:
                mock_run.return_value = type("R", (), {"stdout": '{"format":{"duration":"2.5"},"streams":[]}', "returncode": 0})()
                first = webapp_app.probe_media(wav_p)
                second = webapp_app.probe_media(wav_p)
                self.assertEqual(first["duration_sec"], 2.5)
                self.assertEqual(second["duration_sec"], 2.5)
                self.assertEqual(mock_run.call_count, 1)

        with patch.object(webapp_app, "list_media_in_dir", side_effect=AssertionError("should not scan raw dir")), \
             patch.object(webapp_app, "get_voice_status_payload", return_value={"exists": True, "profiles": []}):
            res = webapp_app.api_voice_status(include_sources=False)
            self.assertEqual(res["sources"], [])
            self.assertEqual(res["save_dirs"], [])

        client = TestClient(webapp_app.app)
        resp = client.get("/", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("content-encoding"), "gzip")
        self.assertLess(int(resp.headers.get("content-length") or 9999999), 500_000)

    def test_image_thumb_resizes_large_image_and_sets_cache_control(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import numpy as np
        from PIL import Image
        from fastapi.testclient import TestClient

        with tempfile.TemporaryDirectory() as tmp:
            proj_root = Path(tmp) / "proj_demo"
            raw_dir = proj_root / "02_video_tho"
            raw_dir.mkdir(parents=True)
            big_img = raw_dir / "big_photo.jpg"
            rng = np.random.default_rng(42)
            arr = rng.integers(0, 255, size=(1600, 1200, 3), dtype=np.uint8)
            Image.fromarray(arr).save(big_img, format="JPEG", quality=98)
            self.assertGreater(big_img.stat().st_size, 250_000)

            client = TestClient(webapp_app.app)
            with patch.object(webapp_app, "get_project_root", return_value=proj_root):
                resp = client.get("/api/projects/proj_demo/image-thumb?rel_path=02_video_tho/big_photo.jpg")
                self.assertEqual(resp.status_code, 200)
                self.assertIn("max-age=3600", resp.headers.get("cache-control", ""))
                self.assertLess(len(resp.content), big_img.stat().st_size // 3)
                resp_full = client.get("/api/projects/proj_demo/image-thumb?rel_path=02_video_tho/big_photo.jpg&full=1")
                self.assertEqual(resp_full.status_code, 200)
                self.assertEqual(len(resp_full.content), big_img.stat().st_size)

    def test_prune_stale_thumb_caches_removes_old_tmps_and_caps_thumbs(self):
        import os
        import tempfile
        import time
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            projs = Path(tmp) / "projects"
            p1 = projs / "demo_p1"
            out_dir = p1 / "05_output"
            thumb_dir = p1 / "04_workspace" / "_raw_thumbs"
            out_dir.mkdir(parents=True)
            thumb_dir.mkdir(parents=True)

            old_t = time.time() - 20 * 86400
            stale_part = out_dir / "broken.part.mp4"
            real_mp4 = out_dir / "real_video.mp4"
            stale_part.write_bytes(b"part")
            real_mp4.write_bytes(b"real")
            os.utime(stale_part, (old_t, old_t))
            os.utime(real_mp4, (old_t, old_t))

            stale_tmp = thumb_dir / "x.tmp.jpg"
            stale_tmp.write_bytes(b"tmp")
            os.utime(stale_tmp, (old_t, old_t))

            for i in range(5):
                f = thumb_dir / f"t_{i}.jpg"
                f.write_bytes(b"jpg")
                if i < 3:
                    os.utime(f, (old_t - i * 10, old_t - i * 10))

            res = webapp_app._prune_stale_thumb_caches(projects_dir=projs, max_age_days=14, max_files_per_proj=2)
            self.assertEqual(res["removed_tmp"], 2)
            self.assertEqual(res["removed_thumbs"], 3)
            self.assertTrue(real_mp4.exists())
            self.assertFalse(stale_part.exists())
            self.assertFalse(stale_tmp.exists())
            self.assertEqual(len(list(thumb_dir.glob("*.jpg"))), 2)

    def test_remotion_link_or_copy_replaces_existing_without_error(self):
        import tempfile
        from pathlib import Path
        import remotion_renderer as rr

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "clip.mp4"
            dst = Path(tmp) / "pub_clip.mp4"
            src.write_bytes(b"video-bytes-v1")
            dst.write_bytes(b"old-stale-bytes")
            rr._link_or_copy(src, dst)
            self.assertEqual(dst.read_bytes(), b"video-bytes-v1")

    def test_short_vlog_60s_and_90s_duration_and_chapter_planning(self):
        from unittest.mock import patch
        import longform_vlog as lf

        clips = [
            {
                "order": i + 1,
                "abs_path": f"fake_{i}.mp4",
                "rel_path": f"fake_{i}.mp4",
                "name": f"fake_{i}.mp4",
                "duration_sec": 20.0,
                "width": 1080,
                "height": 1920,
            }
            for i in range(6)
        ]
        with patch.object(lf, "analyze_project_media_intel", return_value={}):
            plan60 = lf.build_longform_timeline_plan(clips, target_duration_sec=60.0, close_duration=True)
            plan90 = lf.build_longform_timeline_plan(clips, target_duration_sec=90.0, close_duration=True)
        self.assertLessEqual(plan60["target_duration_sec"], 65.0)
        self.assertEqual(len(plan60["chapters"]), 2)
        self.assertGreaterEqual(plan90["target_duration_sec"], 80.0)
        self.assertLessEqual(plan90["target_duration_sec"], 95.0)
        self.assertIn(len(plan90["chapters"]), (2, 3))

    def test_affiliate_shop_vibes_and_planner_prompt_include_cart_hooks(self):
        import style_dna as sd

        for vid in ("shop_truth_bomb", "shop_result_first"):
            meta = sd.get_content_vibe_meta(vid)
            self.assertTrue(meta.get("is_shop"), vid)
            self.assertFalse(meta.get("is_vlog"), vid)
            self.assertIn("giỏ hàng", meta.get("cta_default", "").lower())

        prompt = webapp_app._build_three_option_planner_prompt(
            brief={"brand": "TestBrand", "product_name": "Son dưỡng", "usps": "Dưỡng ẩm môi"},
            raw_meta_lines="clip1.mp4 (10s)",
            product_note="",
            style_guide="",
            frames_summary="Cận cảnh sản phẩm",
            target_dur=30.0,
            preserve_clips=False,
            short_content_mode="brand_brief",
            content_vibe="shop_truth_bomb",
        )
        self.assertIn("SCROLL-STOPPING HOOK", prompt)
        self.assertIn("giỏ hàng góc trái màn hình", prompt.lower())

    def test_single_edge_voice_overview_no_fast_vibe_unbound_and_no_opening_gap(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import numpy as np
        import soundfile as sf
        import longform_vlog as lf

        plan = {
            "target_duration_sec": 47.0,
            "overview_window": [0.0, 4.0],
            "main_window": [5.0, 47.0],
            "chapters": [{"index": 1, "start_sec": 5.0, "end_sec": 47.0}],
            "segments": [],
        }
        script = {
            "overview_hook": "Tưởng đi chơi nhẹ nhàng ai ngờ gặp biến lớn.",
            "chapters": [
                {
                    "index": 1,
                    "narration_blocks": [
                        {"speaker": "A", "offset_ratio": 0.30, "text": "Mở đầu chương một bắt đầu ngay đây."},
                        {"speaker": "A", "offset_ratio": 0.55, "text": "Tiếp tục câu thứ hai thật tự nhiên."},
                    ],
                }
            ],
        }

        def synth(text, output, voice, rate, pitch, **_kw):
            samples = np.sin(np.arange(24000) * 2 * np.pi * 440 / 24000) * 0.2
            sf.write(str(output), samples, 24000)
            return True

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(lf, "_synth_edge_tts_wav", side_effect=synth), \
             patch.object(lf._ve, "load_whisper", side_effect=RuntimeError("fixture")), \
             patch.object(lf, "_mix_sfx_into_master_wav", return_value=0):
            out = Path(tmp)
            res = lf.build_longform_voice_and_srt(
                script,
                plan,
                out / "voice.wav",
                out / "voice.srt",
                voice_preset="edge_hoaimy_koc",
                secondary_voice_preset="",
                expressive_voice_mode="off",
                pacing_preset="turbo",
                content_vibe="pov_comedy",
                sfx_level="off",
            )
        wins = res["audio_cues"]["speaker_windows"]
        self.assertGreaterEqual(len(wins), 2)
        # First chapter window starts at 5.0 + 4.4 = 9.4s (intro title reserve); clamp keeps opening turn <= 11.5s and gap < 12s
        self.assertLessEqual(wins[1][0], 11.5, wins)
        self.assertLess(wins[1][0] - wins[0][1], 12.0, wins)

    def test_short_creative_pack_and_conversion_audit_appends_missing_cart_cta(self):
        import style_dna as sd

        pack = sd.pick_short_creative_pack("shop_truth_bomb", seed="fixed-1")
        self.assertEqual(len(pack), 3)
        self.assertEqual(len({k for k, _ in pack}), 3)

        audit = sd.audit_short_conversion_script(
            "Xin chào mọi người hôm nay mình review sản phẩm này rất tốt.",
            "Xin chào mọi người hôm nay mình review sản phẩm này rất tốt.",
            {"brand": "GlowLab", "product_name": "Son dưỡng"},
            is_shop=True,
            content_vibe="shop_truth_bomb",
        )
        self.assertFalse(audit["has_strong_hook"])
        self.assertFalse(audit["mentions_product"])
        self.assertFalse(audit["has_cart_cta"])
        self.assertLess(audit["score"], 50)
        self.assertIn("giỏ hàng", audit["patched_display"].lower())
        self.assertIn("giỏ hàng", audit["patched_text"].lower())

        ok_audit = sd.audit_short_conversion_script(
            "Đừng vội mua Son dưỡng GlowLab trước khi test độ ẩm. Bấm giỏ hàng góc trái nha.",
            "Đừng vội mua son dưỡng trước khi test độ ẩm. Bấm giỏ hàng góc trái nha.",
            {"brand": "GlowLab", "product_name": "Son dưỡng"},
            is_shop=True,
            content_vibe="shop_truth_bomb",
        )
        self.assertTrue(ok_audit["has_strong_hook"])
        self.assertTrue(ok_audit["mentions_product"])
        self.assertTrue(ok_audit["has_cart_cta"])
        self.assertEqual(ok_audit["score"], 100)

    def test_enrich_short_sticker_events_matches_vietnamese_keywords_with_spacing(self):
        import remotion_renderer as rr

        words = [
            {"word": "đừng", "start": 1.6, "end": 1.9},
            {"word": "mua", "start": 2.0, "end": 2.2},
            {"word": "nếu", "start": 2.5, "end": 2.7},
            {"word": "quá", "start": 5.2, "end": 5.5},
            {"word": "đẹp", "start": 5.6, "end": 5.9},
            {"word": "và", "start": 6.1, "end": 6.3},
            {"word": "giỏ", "start": 10.2, "end": 10.5},
            {"word": "hàng", "start": 10.5, "end": 10.8},
        ]
        events = rr._enrich_short_sticker_events(words, [], duration_sec=15.0, is_shop=True, max_events=6)
        self.assertGreaterEqual(len(events), 3)
        starts = [e["start"] for e in events]
        for a, b in zip(starts, starts[1:]):
            self.assertGreaterEqual(b - a, 2.8)
        stems = [e["stickerAsset"] for e in events]
        self.assertIn("assets/lottie_stickers/1f6d2.json", stems)
        self.assertIn("assets/lottie_stickers/2728.json", stems)

    def test_longform_hook_and_pov_anti_repeat_rotation(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import longform_vlog as lf

        with tempfile.TemporaryDirectory() as tmp:
            hist_p = Path(tmp) / "hist.json"
            with patch.object(lf, "_CREATIVE_HISTORY_PATH", hist_p):
                seen_hooks = [lf.pick_hook_formula("pov_comedy")[0] for _ in range(3)]
                seen_povs = [lf.pick_pov_angle("pov_comedy")[0] for _ in range(4)]
        self.assertEqual(len(set(seen_hooks)), 3, seen_hooks)
        self.assertNotIn("ranking", seen_hooks)
        self.assertEqual(len(set(seen_povs)), 4, seen_povs)

    def test_all_24_vibes_synced_with_hooks_and_ui(self):
        import re
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import style_dna as sd

        sd_vibes = sd.CONTENT_VIBE_PRESETS
        self.assertEqual(len(sd_vibes), 24)
        for vid, meta in sd_vibes.items():
            self.assertTrue(str(meta.get("hook_3s") or "").strip(), f"Missing hook_3s for {vid}")
            self.assertTrue(str(meta.get("retention_rule") or "").strip(), f"Missing retention_rule for {vid}")

        vlog_vibes = {k for k, v in sd_vibes.items() if v.get("is_vlog")}
        shop_vibes = {k for k, v in sd_vibes.items() if v.get("is_shop")}
        self.assertEqual(len(vlog_vibes), 16)
        self.assertEqual(len(shop_vibes), 7)

        for tbl_name in ("VIBE_STORY_ARCS", "VIBE_BGM_POOLS", "VIBE_SFX_PROFILES", "VIBE_HOOK_POOL", "VIBE_LOTTIE_GROUPS", "VIBE_DUO_PALETTES", "VIBE_EDITING_PROFILES"):
            tbl = getattr(lf, tbl_name)
            self.assertEqual(set(tbl.keys()), vlog_vibes, f"Mismatch in lf.{tbl_name}")

        hook_ids = {h[0] for h in lf.HOOK_FORMULAS}
        self.assertGreaterEqual(len(hook_ids), 8)
        for vid, pool in lf.VIBE_HOOK_POOL.items():
            self.assertGreaterEqual(len(pool), 3, vid)
            self.assertTrue(set(pool).issubset(hook_ids), f"Invalid hook in {vid}: {pool}")

        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        sel_m = re.search(r'<select id="auto-content-vibe"[^>]*>(.*?)</select>', html, re.S)
        self.assertIsNotNone(sel_m)
        ui_vibes = set(re.findall(r'value="([a-z0-9_]+)"', sel_m.group(1)))
        self.assertEqual(ui_vibes, set(sd_vibes.keys()))

        sugg_m = re.search(r'const shortStyleSuggestions = \{(.*?)\};', html, re.S)
        self.assertIsNotNone(sugg_m)
        for sv in shop_vibes:
            self.assertIn(f"{sv}:", sugg_m.group(1), f"Missing {sv} in shortStyleSuggestions")

        lbl_m = re.search(r'function galleryVibeShortLabel.*?const shortMap = \{(.*?)\};', html, re.S)
        self.assertIsNotNone(lbl_m)
        for vid in sd_vibes:
            self.assertIn(f"{vid}:", lbl_m.group(1), f"Missing {vid} in galleryVibeShortLabel")

        with tempfile.TemporaryDirectory() as tmp:
            hist_p = Path(tmp) / "hist.json"
            with patch.object(lf, "_CREATIVE_HISTORY_PATH", hist_p):
                h1 = lf.pick_hook_formula("cinematic_deep")[0]
                h2 = lf.pick_hook_formula("cinematic_deep")[0]
        self.assertIn(h1, lf.VIBE_HOOK_POOL["cinematic_deep"])
        self.assertIn(h2, lf.VIBE_HOOK_POOL["cinematic_deep"])
        self.assertNotEqual(h1, h2)

    def test_core_vibes_visual_signatures_and_platform_policy_guard(self):
        import re
        import style_dna as sd

        sd_vibes = sd.CONTENT_VIBE_PRESETS
        core_vibes = [k for k, v in sd_vibes.items() if v.get("core")]
        archived_vibes = [k for k, v in sd_vibes.items() if not v.get("core")]
        self.assertEqual(len(core_vibes), 15, core_vibes)
        self.assertEqual(len(archived_vibes), 9, archived_vibes)

        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        sel_m = re.search(r'<select id="auto-content-vibe"[^>]*>(.*?)</select>', html, re.S)
        self.assertIsNotNone(sel_m)
        for av in archived_vibes:
            self.assertRegex(sel_m.group(1), rf'value="{av}"[^>]*data-vibe-archived="1"')

        vlog_vibes = {k for k, v in sd_vibes.items() if v.get("is_vlog")}
        self.assertEqual(set(lf.VIBE_VISUAL_SIGNATURES.keys()), vlog_vibes)
        self.assertTrue(lf.VIBE_VISUAL_SIGNATURES["cinematic_deep"]["suppress_pop_text"])
        self.assertEqual(lf.VIBE_VISUAL_SIGNATURES["cinematic_deep"]["max_bgm_drops"], 0)
        self.assertEqual(lf.VIBE_VISUAL_SIGNATURES["pov_comedy"]["max_bgm_drops"], 3)
        self.assertEqual(
            lf._compute_punchline_bgm_drops(
                [{"at_sec": 12.0, "emotion": "dramatic"}],
                [{"time_sec": 12.0, "sfx": "vine_boom"}],
                60.0,
                content_vibe="cinematic_deep",
            ),
            [],
        )

        risky = sd.audit_short_conversion_script(
            "Dầu gội trị dứt điểm gàu, rẻ nhất thị trường, mua trên Shopee ngay!",
            "Dầu gội trị dứt điểm gàu rẻ nhất thị trường mua trên Shopee ngay!",
            {"brand": "Test", "product_name": "Dầu gội"},
            is_shop=True,
            content_vibe="shop_truth_bomb",
        )
        self.assertFalse(risky["platform_ready"])
        self.assertGreaterEqual(len(risky["policy_risks"]), 3)

    def test_new_viral_sfx_product_card_and_performance_feedback(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import generate_audio_assets as gaa
        import performance_loop as pl
        import remotion_renderer as rr
        import style_dna as sd

        # 1. 3 new viral SFX exist on disk
        assets = gaa.ensure_audio_assets(force_soft=False)
        for key in ("cash_register", "tape_rewind", "whoosh_impact"):
            self.assertIn(key, assets)
            self.assertTrue(assets[key].is_file() and assets[key].stat().st_size > 1000, f"Missing SFX {key}")

        # 2. ProductProofCard builds for shop & disables for story/vlog
        shop_card = rr._build_product_proof_card(
            {"brand": "GlowLab", "product_name": "Son dưỡng", "key_selling_points": ["Ẩm mượt 8 giờ", "Không bết dính"]},
            is_story_or_vlog=False,
            total_duration=28.0,
            content_vibe="shop_truth_bomb",
        )
        self.assertTrue(shop_card["enabled"])
        self.assertEqual(len(shop_card["usps"]), 2)
        self.assertGreater(shop_card["startSec"], 4.0)
        self.assertLess(shop_card["endSec"], 24.0)

        vlog_card = rr._build_product_proof_card(
            {"brand": "GlowLab", "product_name": "Son dưỡng", "key_selling_points": ["Ẩm mượt"]},
            is_story_or_vlog=True,
            total_duration=28.0,
            content_vibe="pov_comedy",
        )
        self.assertFalse(vlog_card["enabled"])

        # 3. Performance loop promotes winning hook in short creative pack
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(pl, "PERF_LOG_PATH", Path(tmp) / "perf.json"):
                rec = pl.record_performance({
                    "output_name": "win.mp4",
                    "platform": "tiktok_shop",
                    "vibe": "shop_truth_bomb",
                    "hook_formula": "live_test",
                    "views": 50000,
                    "avg_watch_sec": 22.0,
                    "duration_sec": 30.0,
                    "ctr_pct": 7.5,
                    "orders": 18,
                })
                self.assertGreater(rec["score"], 75.0)
                pack = sd.pick_short_creative_pack("shop_truth_bomb", seed="fixed-seed")
                self.assertEqual(pack[0][0], "live_test")

    def test_channel_identities_ambient_blur_and_tight_windows(self):
        import narration_coverage as nc
        import style_dna as sd

        core_shop = [k for k, v in sd.CONTENT_VIBE_PRESETS.items() if v.get("is_shop") and v.get("core")]
        self.assertEqual(len(core_shop), 5)
        themes = set()
        accents = set()
        for sv in core_shop:
            ident = sd.get_short_vibe_channel_identity(sv)
            self.assertTrue(ident.get("visual_theme"), sv)
            self.assertTrue(ident.get("accent"), sv)
            self.assertTrue(ident.get("badge"), sv)
            themes.add(ident["visual_theme"])
            accents.add(ident["accent"])
        self.assertEqual(len(themes), 5, f"Duplicate themes: {themes}")
        self.assertEqual(len(accents), 5, f"Duplicate accents: {accents}")

        vlog_vibes = {k for k, v in sd.CONTENT_VIBE_PRESETS.items() if v.get("is_vlog")}
        for vv in vlog_vibes:
            sig = lf.VIBE_VISUAL_SIGNATURES[vv]
            self.assertTrue(sig.get("intro_pool"), vv)
            self.assertEqual(len(sig.get("duo_palette") or ()), 2, vv)
        self.assertTrue(lf.VIBE_VISUAL_SIGNATURES["couple_podcast"]["suppress_pop_text"])

        wins = nc.narration_windows([{"start_sec": 0.0, "end_sec": 60.0}], (0.0, 60.0), True)
        self.assertAlmostEqual(wins[1][0], 2.3, places=1)
        self.assertAlmostEqual(wins[1][1], 56.5, places=1)

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("scale=320:-2,gblur=sigma=18", lf_src)
        self.assertIn("eq=brightness=-0.16:saturation=0.80[bg2]", lf_src)

    def test_creative_unlock_all_assets_and_vlog_sticker_enrichment(self):
        import remotion_renderer as rr

        project_root = SCRIPTS_DIR.parent
        bgm_dir = project_root / "06_assets_audio" / "bgm"
        bgm_files = {p.name for p in bgm_dir.glob("*.wav")}
        used_bgm = {fn for pool in lf.VIBE_BGM_POOLS.values() for fn in pool}
        missing_bgm = sorted(bgm_files - used_bgm)
        self.assertEqual(missing_bgm, [], f"Unused BGM files on disk: {missing_bgm}")

        sfx_dir = project_root / "06_assets_audio"
        sfx_keys = {p.stem[4:] for p in sfx_dir.glob("sfx_*.wav")}
        used_sfx = {s for prof in lf.VIBE_SFX_PROFILES.values() for s in prof.get("cycle", ())}
        missing_sfx = sorted(sfx_keys - used_sfx)
        self.assertEqual(missing_sfx, [], f"Unused SFX files on disk: {missing_sfx}")

        lottie_dir = project_root / "assets" / "lottie_stickers"
        self.assertGreaterEqual(len(rr._SHORT_STICKER_KW_RULES), 20)
        for _kws, stem, _em in rr._SHORT_STICKER_KW_RULES:
            self.assertTrue((lottie_dir / f"{stem}.json").is_file(), f"Missing short Lottie stem: {stem}")
        for _kws, stem, _sid in lf._VLOG_LOTTIE_KW_RULES:
            self.assertTrue((lottie_dir / f"{stem}.json").is_file(), f"Missing vlog Lottie stem: {stem}")

        sample_caps = [
            (3.0, 5.5, "Thật sự mắc cười muốn bể kèo luôn"),
            (9.0, 11.5, "Khoan đã sao hôm nay rén quá vậy"),
            (16.0, 18.5, "Đỉnh nóc kịch trần không thể tin được"),
        ]
        enriched = lf._enrich_vlog_director_cues([], sample_caps, "pov_comedy", min_gap_sec=2.5)
        self.assertGreaterEqual(len(enriched), 3)
        for c in enriched:
            self.assertTrue((lottie_dir / f"{c['stem']}.json").is_file(), c)

        self.assertEqual(lf._enrich_vlog_director_cues([], sample_caps, "cinematic_deep"), [])
        self.assertEqual(lf._enrich_vlog_director_cues([], sample_caps, "couple_podcast"), [])
        self.assertGreaterEqual(lf.VIBE_VISUAL_SIGNATURES["pov_comedy"]["max_dir_stickers"], 24)

    def test_showrunner_vibe_bibles_camera_fx_and_channel_hud(self):
        import remotion_renderer as rr
        import style_dna as sd

        core_vibes = [k for k, v in sd.CONTENT_VIBE_PRESETS.items() if v.get("core")]
        self.assertEqual(len(core_vibes), 15)
        all_vibes = set(sd.CONTENT_VIBE_PRESETS.keys())
        self.assertTrue(all_vibes.issubset(set(sd.VIBE_SHOWRUNNER_BIBLES.keys())))

        valid_hook_styles = {
            "meme_pop", "case_file", "cinema_trailer", "debate_vs",
            "foodie_guide", "travel_stamp", "a24_minimal", "podcast_warm",
        }
        core_hud_tags = set()
        for cv in core_vibes:
            bible = sd.get_vibe_showrunner_bible(cv)
            self.assertTrue(bible.get("channel_archetype"), cv)
            self.assertEqual(len(bible.get("salt_mechanics") or ()), 3, cv)
            self.assertGreaterEqual(len(bible.get("forbidden_cliches") or ()), 2, cv)
            self.assertIn(bible.get("hook_style"), valid_hook_styles, cv)
            hud = str(bible.get("default_hud_tag") or "").strip()
            self.assertTrue(hud, cv)
            core_hud_tags.add(hud)
        self.assertEqual(len(core_hud_tags), 15, f"Duplicate HUD tags: {core_hud_tags}")

        p_pov = sd.format_vibe_showrunner_prompt_block("pov_comedy")
        p_shop = sd.format_vibe_showrunner_prompt_block("shop_truth_bomb")
        self.assertIn("Tự tin rồi tự vả", p_pov)
        self.assertIn("CHECK SỰ THẬT", p_shop)

        self.assertTrue(sd.get_vibe_showrunner_bible("cinematic_deep")["cinema_bars"])
        self.assertTrue(sd.get_vibe_showrunner_bible("movie_recap")["cinema_bars"])
        self.assertFalse(sd.get_vibe_showrunner_bible("pov_comedy")["cinema_bars"])

        # Diversified Vlog subtitle defaults
        self.assertEqual(lf.VIBE_EDITING_PROFILES["vlog_genz"]["subtitle_style"], "mint_nature")
        self.assertEqual(lf.VIBE_EDITING_PROFILES["detective_mystery"]["subtitle_style"], "cinema_box")
        self.assertEqual(lf.VIBE_EDITING_PROFILES["couple_podcast"]["subtitle_style"], "editorial_clean")
        self.assertEqual(lf.VIBE_EDITING_PROFILES["pov_comedy"]["subtitle_style"], "highlight_bold")

        # Master FFmpeg filter hooks + safe quoting check
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("hue=s=0:enable='{_bw_expr}'", lf_src)
        self.assertIn("eq=brightness=0.28:enable='{_fl_expr}'", lf_src)
        self.assertIn("dramatic_bw_wins", lf_src)
        self.assertIn("flash_impact_wins", lf_src)
        self.assertIn("lt(mod(t,1.2),0.75)*gte(t,", lf_src)

        # Remotion VlogHookTitle handles all 8 vibe styles
        ht_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog" / "VlogHookTitle.tsx").read_text(encoding="utf-8")
        for st_name in valid_hook_styles:
            self.assertIn(f"'{st_name}'", ht_src)

        # Short ProductProofCard honors sanitized AI overrides
        card = rr._build_product_proof_card(
            {"brand": "GlowLab", "product_name": "Son dưỡng", "key_selling_points": ["Mặc định"]},
            is_story_or_vlog=False,
            total_duration=28.0,
            content_vibe="shop_truth_bomb",
            banned_list=["thần thánh"],
            ai_proof_usps=["Ẩm mượt thần thánh", "Không bết dính"],
            ai_proof_badge="CHECK THẬT",
        )
        self.assertTrue(card["enabled"])
        self.assertEqual(card["badge"], "CHECK THẬT")
        self.assertNotIn("thần thánh", " ".join(card["usps"]).lower())
        self.assertEqual(len(card["usps"]), 2)

    def test_voice_doctor_audit_optimize_restore_and_visual_upgrades(self):
        import numpy as np
        import soundfile as sf
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import voice_doctor as vd
        import voice_engine as ve

        sr = 24000
        t = np.linspace(0, 7.0, int(sr * 7.0), endpoint=False, dtype=np.float32)
        rng = np.random.default_rng(42)
        # Quiet voice-like signal with 0.8s leading silence, mid-pause, trailing silence + noise floor
        sig = np.zeros_like(t)
        speech_mask = ((t >= 0.8) & (t <= 3.3)) | ((t >= 3.6) & (t <= 6.2))
        sig[speech_mask] = 0.04 * (np.sin(2 * np.pi * 220 * t[speech_mask]) + 0.5 * np.sin(2 * np.pi * 440 * t[speech_mask]))
        sig += rng.normal(0.0, 0.002, size=sig.shape).astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            wav_p = tmp_p / "sample_test.wav"
            txt_p = tmp_p / "sample_test.txt"
            sf.write(str(wav_p), sig, sr)
            txt_p.write_text("  [excited] xin chào cả nhà hôm nay đi chơi vui lắm  ", encoding="utf-8")

            with patch.object(vd, "BACKUP_DIR", tmp_p / "_orig_backup"), patch.object(vd, "AUDIT_CACHE_PATH", tmp_p / "audit_cache.json"):
                before = vd.audit_voice_sample(wav_p, txt_p, force_refresh=True)
                self.assertLess(before["lufs"], -20.0)
                self.assertGreater(before["leading_silence_sec"], 0.45)
                self.assertTrue(len(before["issues"]) >= 2)

                opt = vd.optimize_voice_sample(wav_p, txt_p)
                self.assertTrue(opt["ok"])
                self.assertTrue(opt["after"]["has_backup"])
                self.assertGreater(opt["after"]["lufs"], before["lufs"] + 4.0)
                self.assertLess(opt["after"]["leading_silence_sec"], 0.35)
                self.assertEqual(opt["ref_text"], "Xin chào cả nhà hôm nay đi chơi vui lắm.")
                self.assertGreater(opt["after"]["score"], before["score"])

                rest = vd.restore_voice_sample(wav_p, txt_p)
                self.assertTrue(rest["ok"])
                self.assertLess(rest["audit"]["lufs"], -20.0)

        # Extended emotion tags stripped cleanly so TTS never speaks them literally
        stripped = ve.strip_vieneu_emotion_tags("[gasps] Hả?! [chuckles] Mắc cười [whispering] suỵt nhé [smacks lips] ngon!")
        for bad in ("[gasps]", "[chuckles]", "[whispering]", "[smacks lips]"):
            self.assertNotIn(bad, stripped)

        # Remotion visual upgrades present
        repo = SCRIPTS_DIR.parent
        intro_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogIntro.tsx").read_text(encoding="utf-8")
        spk_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSpeakerBadge.tsx").read_text(encoding="utf-8")
        sub_src = (repo / "remotion_studio" / "src" / "components" / "KaraokeSubtitles.tsx").read_text(encoding="utf-8")
        self.assertIn("kinetic_grid_meme", intro_src)
        self.assertIn("drop-shadow(2.5px 0 0 #FFFFFF)", spk_src)
        self.assertIn("isPowerWord", sub_src)

    def test_golden_moment_finder_must_keep_and_vietnamese_hud(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import golden_moments as gm
        import style_dna as sd
        from webapp.app import OneClickPipelineReq

        # 1. Exact user scenario: bác gái nói không nhậu nữa, sau bác trai hát đáp trả
        clips = [
            {"order": 1, "rel_path": "tiec_01.mp4", "abs_path": "/tmp/tiec_01.mp4", "duration_sec": 30.0},
            {"order": 2, "rel_path": "hap_hon_02.mp4", "abs_path": "/tmp/hap_hon_02.mp4", "duration_sec": 60.0},
        ]
        intel = {
            "/tmp/tiec_01.mp4": {
                "speech_segments": [{"start": 2.0, "end": 5.0, "text": "mọi người ngồi vào bàn ăn cơm vui vẻ nha"}],
                "foreground_v2": [[2.0, 5.0, "voice"]],
            },
            "/tmp/hap_hon_02.mp4": {
                "speech_segments": [
                    {"start": 18.0, "end": 22.0, "text": "bác gái nói từ nay bác trai không nhậu nữa nghe chưa"},
                ],
                "foreground_v2": [
                    [18.0, 22.0, "voice"],
                    [22.8, 28.5, "melody"],
                ],
            },
        }
        note = "Project hấp hôn, có đoạn bác gái nói bác trai không nhậu nữa, sau bác trai hát đáp trả."
        found = gm.find_golden_moments(clips, intel, note)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["rel_path"], "hap_hon_02.mp4")
        self.assertTrue(found[0]["must_keep"])
        self.assertTrue(found[0]["has_melody"])
        self.assertGreaterEqual(found[0]["end_sec"], 28.0)

        # 2. build_longform_timeline_plan injects & protects must_keep_golden even with tight duration
        with patch.object(lf, "analyze_project_media_intel", return_value=intel), \
             patch.object(lf, "_snap_segments_to_speech_pauses", return_value=None), \
             patch.object(lf, "_pick_best_visual_start", side_effect=lambda p, a, b, d: a):
            plan = lf.build_longform_timeline_plan(
                clips,
                target_duration_sec=55.0,
                close_duration=True,
                topic_note=note,
            )
        self.assertTrue(plan.get("golden_moments"))
        self.assertTrue(any(s.get("must_keep_golden") for s in plan["segments"]))

        # 3. Accented Vietnamese HUD tag + BeVietnamPro-Black priority
        self.assertEqual(sd.get_vibe_showrunner_bible("pov_comedy")["default_hud_tag"], "POV · HỘI BẠN")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        idx_bvp = lf_src.find('PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf"')
        idx_osw = lf_src.find('PROJECT_ROOT / "assets" / "fonts" / "Oswald-Bold.ttf"')
        self.assertGreater(idx_bvp, 0)
        self.assertLess(idx_bvp, idx_osw)

        # 4. Tightened cake rule won't trigger 1f382 (🎂) on hair styling ("uốn tóc ăn ảnh")
        caps_hair = [(5.0, 7.5, "uốn tóc ăn ảnh quá chừng luôn")]
        enr_hair = lf._enrich_vlog_director_cues([], caps_hair, "pov_comedy")
        self.assertTrue(all(c["stem"] != "1f382" for c in enr_hair))
        self.assertTrue(any(c["stem"] == "2728" for c in enr_hair))
        caps_cake = [(5.0, 7.5, "cắt bánh kem sinh nhật cùng cả nhà")]
        enr_cake = lf._enrich_vlog_director_cues([], caps_cake, "pov_comedy")
        self.assertTrue(any(c["stem"] == "1f382" for c in enr_cake))

        # 5. auto_render_360p defaults to True for every caller (UI / API / MCP)
        self.assertTrue(OneClickPipelineReq().auto_render_360p)

    def test_title_motion_overhaul_and_no_double_intro_flash(self):
        repo = SCRIPTS_DIR.parent
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ht_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogHookTitle.tsx").read_text(encoding="utf-8")
        cc_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogChapterCard.tsx").read_text(encoding="utf-8")

        self.assertIn("_eff_skip_intro = bool(skip_intro_overlay) or _has_ov_hook", lf_src)
        self.assertIn("titleWords", ht_src)
        self.assertIn("strokeDashoffset", ht_src)
        self.assertIn("a24Blur", ht_src)
        self.assertIn("clipPath:", cc_src)
        self.assertIn("backdropFilter:", cc_src)
        self.assertIn("top: isLandscape ? 82 : 148", cc_src)

    def test_breakthrough_stakes_tracker_rgb_glitch_and_social_toast(self):
        repo = SCRIPTS_DIR.parent
        st_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogStakesTracker.tsx").read_text(encoding="utf-8")
        root_src = (repo / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")
        stk_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogStickerOverlay.tsx").read_text(encoding="utf-8")
        types_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "types.ts").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")

        self.assertIn("VlogStakesTracker", st_src)
        self.assertIn('id="VlogStakesTracker"', root_src)
        self.assertEqual(types_src.count("export type VlogStakesTrackerProps"), 1)
        self.assertIn("'social_toast'", types_src)
        self.assertIn("variant === 'social_toast'", stk_src)
        self.assertIn("VIBE_STAKES_TRACKERS", lf_src)
        self.assertIn("rgb_glitch_wins", lf_src)
        self.assertIn("rgbashift=rh=-8:bh=8:gv=2:enable='{_rg_expr}'", lf_src)
        self.assertIn('"VlogStakesTracker"', lf_src)
        self.assertIn("pov_comedy", lf.VIBE_STAKES_TRACKERS)
        self.assertIn("detective_mystery", lf.VIBE_STAKES_TRACKERS)
        # Opt-in gating & crash guards (cue_version 56)
        self.assertIn('bool(vd.get("enable_extra_overlays"))', lf_src)
        self.assertIn('bool(cues_dict.get("enable_channel_hud"))', lf_src)
        self.assertIn("disable_flash_shake: bool = False", lf_src)
        self.assertIn("toastExitStart", stk_src)
        self.assertIn("exitStart", stk_src)
        self.assertIn("if (bool(disable_vibe_filter) or bool(disable_flash_shake))", lf_src)
        # Distinct title_angle for all 9 core vlog vibes
        import style_dna as sd
        core9 = (
            "pov_comedy", "vlog_genz", "couple_debate", "couple_podcast",
            "detective_mystery", "movie_recap", "food_cafe", "travel_vlog", "cinematic_deep",
        )
        angles = {sd.get_vibe_showrunner_bible(v).get("title_angle", "") for v in core9}
        self.assertEqual(len(angles), 9)
        self.assertTrue(all(angles))
        self.assertIn("Góc tiêu đề bắt buộc", sd.format_vibe_showrunner_prompt_block("food_cafe"))
        # Opt-in overlay lifecycle defaults False & round-trips through _req_for_project
        self.assertIn("enable_extra_overlays", webapp_app.PIPELINE_DEFAULT_KEYS)
        self.assertIn("enable_channel_hud", webapp_app.PIPELINE_DEFAULT_KEYS)
        base_req = webapp_app.OneClickPipelineReq(
            project_id="proj_ov",
            pipeline_category="long_vlog",
            project_configs={"proj_ov": {"enable_extra_overlays": True, "enable_channel_hud": True}},
        )
        self.assertFalse(base_req.enable_extra_overlays)
        self.assertFalse(base_req.enable_channel_hud)
        ov_req = webapp_app._req_for_project(base_req, "proj_ov", True)
        self.assertIs(ov_req.enable_extra_overlays, True)
        self.assertIs(ov_req.enable_channel_hud, True)

    def test_hook_first_climax_pacing_3act_prompt_and_bgm_drops_v57(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn("3-ACT VIRAL RETENTION ARCHITECTURE", lf_src)
        self.assertIn("Callback Payoff 8 giây cuối", lf_src)
        self.assertIn("is_climax_hook", lf_src)
        self.assertIn("_escalated_climax", lf_src)
        self.assertIn("_ov_end_dip", lf_src)
        self.assertIn("_sfx_drops_added", lf_src)
        self.assertIn('"cue_version": 96', app_src)

    def test_voice_director_4tier_delivery_and_ai_directed_opening_v58(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("AI-DIRECTED OPENING", lf_src)
        self.assertIn("KHÔNG ÉP NGUYÊN VĂN", lf_src)
        self.assertIn("TỰ DO BỎ QUA HOÀN TOÀN", lf_src)
        self.assertIn('blk.get("delivery") in ("fast","soft","strong")', lf_src)
        self.assertIn("target_wps=5.85", lf_src)
        self.assertIn("target_wps=4.40", lf_src)
        self.assertIn("_energetic_voice_vibe", lf_src)
        self.assertIn("min(pause_sec, 0.12)", lf_src)
        # Regression: _escalated_climax must read chapter 'index' (not overwrite Ch2/Ch3 with Ch1)
        self.assertIn('int(_ch.get("index") or _ch.get("chapter_index") or 1)', lf_src)

    def test_condensed_60s_high_taste_anti_cringe_v59(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("ANTI-CRINGE", lf_src)
        self.assertIn("CẤM tả lại đồ vật hiển nhiên trong hình", lf_src)
        self.assertIn("CHẾ ĐỘ CÔ ĐỌNG 1 PHÚT (<= 68s)", lf_src)
        self.assertIn("deadpan", lf_src)
        self.assertNotIn("câu hỏi chia phe bám chi tiết THẬT", lf_src)
        # Photo cards editorial sampling on <= 68s videos
        cards10 = [{"filename": f"p{i}.jpg"} for i in range(10)]
        sampled_60 = lf._select_condensed_photo_cards(cards10, 60.0)
        self.assertEqual([c["filename"] for c in sampled_60], ["p0.jpg", "p3.jpg", "p6.jpg", "p9.jpg"])
        sampled_95 = lf._select_condensed_photo_cards(cards10, 95.0)
        self.assertEqual(len(sampled_95), 8)
        self.assertEqual(lf._select_condensed_photo_cards([], 60.0), [])
        # Tight overlay caps wired for <= 68s
        self.assertIn("if total_dur <= 68.0:", lf_src)
        self.assertIn("_dir_pop_cap = min(_dir_pop_cap, 4)", lf_src)
        self.assertIn("_special_fx_cap = min(_special_fx_cap, 4)", lf_src)

    def test_context_rich_faster_tempo_and_3ch_sweetspot_v60(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("CONTEXT-FIRST STORYTELLING", lf_src)
        self.assertIn("CẤM dồn quá 45% số câu vào chặng chuẩn bị đầu tiên", lf_src)
        self.assertIn("min_wps=5.45, max_wps=6.40, target_wps=5.85", lf_src)
        self.assertIn("min_wps=5.10, max_wps=6.05, target_wps=5.45", lf_src)
        self.assertIn("if actual_total <= 68.0:", lf_src)

    def test_comedy_punchup_pass_punch_zoom_and_no_ranking_v61(self):
        import json as _json
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertNotIn("ranking", lf.VIBE_HOOK_POOL["pov_comedy"])
        self.assertIn("if enable_motion_zoom else []", lf_src)
        self.assertIn("_is_comedy_drop = _vibe_drop_k in (\"pov_comedy\", \"couple_debate\")", lf_src)

        draft_chs = [
            {
                "index": 1,
                "narration_blocks": [
                    {"speaker": "A", "offset_ratio": 0.1, "frame_id": "F01", "text": "Hội mình tới phòng chuẩn bị từ 14h."},
                    {"speaker": "B", "offset_ratio": 0.5, "frame_id": "F02", "text": "Lúc đó ai cũng muốn lịch sự."},
                ],
            }
        ]
        cast = {"A": {"name": "Như 3H"}, "B": {"name": "Bé Tuyên"}, "C": {"name": "HyHy"}}

        def _mock_ok(_prompt):
            return _json.dumps({
                "video_title": "Hứa Lịch Sự Tới 18h",
                "overview_hook": "18h làm hoa hậu, 1h sáng làm chứng nhân.",
                "chapters": [
                    {
                        "index": 1,
                        "narration_blocks": [
                            {"speaker": "A", "offset_ratio": 0.08, "frame_id": "F01", "delivery": "fast", "sfx_mood": "vine_boom", "camera_fx": "punch_zoom", "text": "Tuyên bố giữ nết tới khuya nha."},
                            {"speaker": "B", "offset_ratio": 0.35, "frame_id": "F99", "delivery": "strong", "text": "Mặt tỉnh bơ mà tay cầm ly từ sớm."},
                            {"speaker": "C", "offset_ratio": 0.65, "frame_id": "F02", "delivery": "fast", "text": "Chưa tới tiệc đã rớt phong độ rồi."},
                            {"speaker": "Z", "offset_ratio": 0.85, "text": "Chứa từ cấm nè."},
                        ],
                    }
                ],
            }, ensure_ascii=False)

        ok, t, h, chs = lf._punch_up_comedy_script(
            video_title="Bản nháp",
            overview_hook="Mở đầu cũ",
            chapters=draft_chs,
            dialogue_cast=cast,
            content_vibe="pov_comedy",
            topic_note="YEP Vinhomes Landmark 81",
            text_caller=_mock_ok,
            banned_words=("từ cấm",),
        )
        self.assertTrue(ok)
        self.assertEqual(t, "Hứa Lịch Sự Tới 18h")
        self.assertEqual(h, "18h làm hoa hậu, 1h sáng làm chứng nhân.")
        blks = chs[0]["narration_blocks"]
        self.assertEqual(len(blks), 3)  # banned word line dropped
        self.assertEqual(blks[0]["frame_id"], "F01")
        self.assertEqual(blks[0]["camera_fx"], "punch_zoom")
        self.assertNotIn("frame_id", blks[1])  # invalid F99 stripped
        self.assertEqual(blks[2]["speaker"], "C")  # guest voice preserved

        # Fail-soft on malformed JSON
        ok_bad, t_bad, h_bad, chs_bad = lf._punch_up_comedy_script(
            video_title="Gốc",
            overview_hook="Hook gốc",
            chapters=draft_chs,
            dialogue_cast=cast,
            content_vibe="pov_comedy",
            topic_note="YEP",
            text_caller=lambda _p: "not valid json {{{",
        )
        self.assertFalse(ok_bad)
        self.assertEqual(t_bad, "Gốc")
        self.assertEqual(h_bad, "Hook gốc")
        self.assertEqual(chs_bad, draft_chs)

    def test_spoken_saigon_comedy_emotion_and_3word_tempo_v62(self):
        import json as _json
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("VĂN NÓI SÀI GÒN ĐỜI THẬT", lf_src)
        self.assertIn("if words < 3 or sr <= 0:", lf_src)
        captured_prompts = []

        def _mock_emo(prompt):
            captured_prompts.append(prompt)
            return _json.dumps({
                "video_title": "Ủa Alo Sao Tới Sáng Luôn",
                "overview_hook": "Bày đặt thề ngủ sớm nè.",
                "chapters": [
                    {
                        "index": 1,
                        "narration_blocks": [
                            {"speaker": "A", "offset_ratio": 0.9, "frame_id": "F01", "delivery": "fast", "emotion": "excited", "text": "Ủa alo hồi chiều ai thề ngủ sớm?"},
                            {"speaker": "B", "offset_ratio": 0.2, "frame_id": "F02", "delivery": "normal", "emotion": "invalid_emo", "text": "Thôi xin, tui quên mất rồi."},
                        ],
                    }
                ],
            }, ensure_ascii=False)

        ok, _t, _h, chs = lf._punch_up_comedy_script(
            video_title="Nháp",
            overview_hook="Hook",
            chapters=[{"index": 1, "narration_blocks": [{"speaker": "A", "offset_ratio": 0.12, "frame_id": "F01", "emotion": "sigh", "text": "Câu nháp 1"}, {"speaker": "B", "offset_ratio": 0.64, "frame_id": "F02", "text": "Câu nháp 2"}]}],
            dialogue_cast={"A": {"name": "Như 3H"}, "B": {"name": "Bé Tuyên"}},
            content_vibe="pov_comedy",
            topic_note="YEP",
            text_caller=_mock_emo,
        )
        self.assertTrue(ok)
        self.assertIn("VĂN NÓI SÀI GÒN", captured_prompts[0])
        self.assertIn("Contrast Humor", captured_prompts[0])
        self.assertEqual(chs[0]["narration_blocks"][0]["emotion"], "excited")
        self.assertEqual(chs[0]["narration_blocks"][1]["emotion"], "amused")
        # Frame-locked offset_ratio stays glued to the original frame_id timestamp
        self.assertAlmostEqual(chs[0]["narration_blocks"][0]["offset_ratio"], 0.12, places=3)
        self.assertAlmostEqual(chs[0]["narration_blocks"][1]["offset_ratio"], 0.64, places=3)

    def test_face_hook_clean_vieneu_frame_lock_and_zero_overlay_v63(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertEqual(lf._score_frame_has_face("/nonexistent/video.mp4", 1.0), 0.0)
        self.assertIn("bonus_face = _score_frame_has_face", lf_src)
        self.assertIn("if fid and fid in orig_fid_offsets:", lf_src)
        self.assertIn(r"hắng\s+giọng|hang\s+giong", lf_src)
        self.assertNotIn('s_speak_emo = f"{s_speak_emo.rstrip(\'.!?\')} [cười]."', lf_src)
        self.assertIn("_skip_generic_outro", lf_src)
        base_req = webapp_app.OneClickPipelineReq(
            project_id="proj_z",
            pipeline_category="long_vlog",
            project_configs={"proj_z": {"disable_photo_cards": True}},
        )
        self.assertFalse(base_req.disable_photo_cards)
        self.assertTrue(webapp_app._req_for_project(base_req, "proj_z", True).disable_photo_cards)
        self.assertIn("if bool(getattr(req, \"disable_photo_cards\", False)):", app_src)

    def test_speaker_badge_overhaul_4_comedy_sfx_and_fewshot_punchup_v64(self):
        repo = SCRIPTS_DIR.parent
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        sb_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSpeakerBadge.tsx").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertEqual(webapp_app.OneClickPipelineReq().speaker_badge_style, "auto_mix")
        self.assertIn("avatar_dock", lf.SPEAKER_BADGE_STYLES)
        self.assertIn("badgeStyle === 'avatar_dock'", sb_src)
        self.assertIn('"ui_v": 11', lf_src)
        self.assertIn("FEW-SHOT", lf_src)
        for sfx_k in ("sad_trombone", "rimshot", "bruh_drop", "gasp_pop"):
            p = repo / "06_assets_audio" / f"sfx_{sfx_k}.wav"
            self.assertTrue(p.is_file() and p.stat().st_size > 1000, f"Missing {p}")
            self.assertIn(sfx_k, lf.VIBE_SFX_PROFILES["pov_comedy"]["cycle"])

    def test_comedy_breakthrough_zero_lag_hook_fit_snap_zoom_v65(self):
        repo = SCRIPTS_DIR.parent
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        sb_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSpeakerBadge.tsx").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn('"ui_v": 11', lf_src)
        # Zero-lag seamless loop: voice_island & avatar_dock stay at opacity: 1 (no enter/exit fade stutter)
        vi_blk = sb_src.split("if (badgeStyle === 'voice_island')")[1].split("if (badgeStyle === 'avatar_dock')")[0]
        ad_blk = sb_src.split("if (badgeStyle === 'avatar_dock')")[1].split("if (badgeStyle === 'discord_ring')")[0]
        self.assertNotIn("exitP", vi_blk)
        self.assertNotIn("exitP", ad_blk)
        # Hybrid auto_mix enables Edge Peek punch moments alongside base pill/dock
        self.assertIn("use_punch_moments = _is_hybrid_mix", lf_src)
        self.assertGreaterEqual(lf.VIBE_SFX_PROFILES["pov_comedy"]["max_gain"], 0.40)
        # Bulletproof 00:00 hook cap + comedic 1.22x snap-zoom + deadpan tempo contrast
        self.assertIn('.split()[:12]', lf_src)
        self.assertIn("_ov_budget = max(1.5, _ov_win_dur - 0.20)", lf_src)
        self.assertIn("min(1.10,1+0.10*min(1,it/0.32))", lf_src)
        self.assertIn("{zoom_expr if has_punch else ''}", lf_src)
        self.assertIn("_is_deadpan_spk", lf_src)

    def test_v96_batch_remotion_parallel_align_pwa_header_and_fx_tier(self):
        repo = SCRIPTS_DIR.parent
        batch_mjs = repo / "remotion_studio" / "scripts" / "batch_render.mjs"
        self.assertTrue(batch_mjs.is_file())
        bm_src = batch_mjs.read_text(encoding="utf-8")
        self.assertIn("openBrowser", bm_src)
        self.assertIn("BATCH_RESULT:", bm_src)
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("def _render_remotion_batch(", lf_src)
        self.assertIn("def _cleanup_stale_remotion_tmp(", lf_src)
        align_src = (SCRIPTS_DIR / "narration_alignment.py").read_text(encoding="utf-8")
        self.assertIn("ThreadPoolExecutor(max_workers=2)", align_src)
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="auto-fx-tier"', ui_src)
        self.assertIn("function applyAutoFxTier(", ui_src)
        self.assertIn("body > header .mobile-scroll-row { background: #09090b !important;", ui_src)

    def test_v95_sharpness_gate_pillarbox_roi_and_voice_snap(self):
        import face_privacy as fp
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        # 1. Pillarbox ROI drops detections inside blurred 16:9 sidebars
        kfs_roi = [
            (0, [{"cx": 1650.0, "cy": 540.0, "w": 120.0, "h": 120.0, "score": 0.9, "best_id": None, "best_sim": 0.0, "lap_var": 80.0}]),
            (5, [{"cx": 1650.0, "cy": 540.0, "w": 120.0, "h": 120.0, "score": 0.9, "best_id": None, "best_sim": 0.0, "lap_var": 80.0}]),
        ]
        boxes_roi = fp._build_masked_frame_boxes(
            kfs_roi, mode="blur_all", selected_ids=set(), padding=1.25,
            orig_w=1920, orig_h=1080, fps=30.0, total_frames=30, onnx_mode=True,
            active_roi_norm=(0.34, 0.0, 0.66, 1.0),
        )
        self.assertEqual(boxes_roi, {})
        # 2. Blurry unmatched bystander skipped in blur_all, while selected VIP is KEPT even when blurry
        kfs_blur = [
            (0, [{"cx": 960.0, "cy": 400.0, "w": 90.0, "h": 90.0, "score": 0.72, "best_id": None, "best_sim": 0.0, "lap_var": 8.0}]),
            (5, [{"cx": 960.0, "cy": 400.0, "w": 90.0, "h": 90.0, "score": 0.72, "best_id": None, "best_sim": 0.0, "lap_var": 8.0}]),
        ]
        boxes_bg = fp._build_masked_frame_boxes(
            kfs_blur, mode="blur_all", selected_ids={"face_01"}, padding=1.25,
            orig_w=1920, orig_h=1080, fps=30.0, total_frames=30, onnx_mode=True,
        )
        self.assertEqual(boxes_bg, {})
        kfs_vip = [
            (0, [{"cx": 960.0, "cy": 400.0, "w": 90.0, "h": 90.0, "score": 0.72, "best_id": "face_01", "best_sim": 0.60, "lap_var": 8.0}]),
            (5, [{"cx": 960.0, "cy": 400.0, "w": 90.0, "h": 90.0, "score": 0.72, "best_id": "face_01", "best_sim": 0.60, "lap_var": 8.0}]),
        ]
        boxes_vip = fp._build_masked_frame_boxes(
            kfs_vip, mode="blur_all", selected_ids={"face_01"}, padding=1.25,
            orig_w=1920, orig_h=1080, fps=30.0, total_frames=30, onnx_mode=True,
        )
        self.assertTrue(len(boxes_vip) > 0)
        # 3. Script density & snappy voiceover guards
        self.assertIn("act_w < int(tgt_w * 0.90)", lf_src)
        self.assertIn("min_gap = 0.13 if tight_mode", lf_src)
        self.assertIn('seg_fp_cfg["active_roi_norm"] = seg_active_roi', lf_src)

    def test_v94_hook_voice_typo_priority_and_social_publisher(self):
        repo = SCRIPTS_DIR.parent
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        mihu_src = (repo / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeMiHuBrandIntro.tsx").read_text(encoding="utf-8")
        # 1. Script hook + monotonic offset_ratio guard + expanded punchup vibes + final chapter retry
        self.assertIn("OPEN-LOOP RETENTION ARCHITECTURE (v94)", lf_src)
        self.assertIn("cand_off >= prev_off + 0.03", lf_src)
        self.assertIn('"detective_mystery"', lf_src.split("_punchup_vibes = ")[1].split("\n")[0])
        self.assertIn("_scales = (0.62, 0.35)", lf_src)
        # 2. Expressive Studio Voice 2.0 prosody widening & vocal micro-dynamics
        self.assertGreaterEqual(lf._EMOTION_PROSODY_MAP["excited"][0], 10)
        self.assertLessEqual(lf._EMOTION_PROSODY_MAP["dramatic"][1], -5)
        self.assertIn("np.tanh(pcm_1d.astype(np.float32) * 1.16)", lf_src)
        # 3. AutoSub Typo v2 & 3D Props run BEFORE legacy cutout loop (no slot starvation)
        typo_pos = lf_src.index("f\"ae_typo_v2_{_typo_subs_rendered + 1:02d}.webm\"")
        cutout_pos = lf_src.index("# Vibe-seeded rotation across 15 distinct AE cutout styles")
        prop3d_pos = lf_src.index("f\"ae_3d_prop_{_props_3d_rendered + 1:02d}.webm\"")
        self.assertLess(typo_pos, cutout_pos)
        self.assertLess(prop3d_pos, cutout_pos)
        self.assertLess(lf_src.index("def _find_free_ae_slot("), lf_src.index("# v94 PRIORITY:"))
        self.assertIn("[AE Motion v120]", lf_src)
        # AST guard: no function in longform_vlog.py may assign local '_sd' (shadows module-level import style_dna as _sd)
        import ast as _ast
        _tree = _ast.parse(lf_src)
        _sd_shadowers = []
        for _fn in _ast.walk(_tree):
            if isinstance(_fn, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                for _n in _ast.walk(_fn):
                    if isinstance(_n, _ast.Name) and isinstance(_n.ctx, _ast.Store) and _n.id == "_sd":
                        _sd_shadowers.append((_fn.name, getattr(_n, "lineno", 0)))
        self.assertEqual(_sd_shadowers, [], f"Local '_sd' shadows style_dna: {_sd_shadowers}")
        # Guest empty speaker fallback
        self.assertIn("elif guests and not raw_spk:", lf_src)
        # 4. Minimalist mihustudio corner signature (only when showBrandMark === true)
        self.assertIn("mihustudio", mihu_src)
        self.assertNotIn("brandName.toUpperCase()", mihu_src)
        # 5. Social publisher readiness & package builder (no secrets leaked)
        import social_publisher as sp
        from fastapi.testclient import TestClient
        client = TestClient(webapp_app.app)
        r_pub = client.get("/api/publish/status")
        self.assertEqual(r_pub.status_code, 200)
        st = r_pub.json()
        self.assertTrue(st["ok"])
        self.assertEqual(st["youtube"]["default_privacy"], "private")
        self.assertEqual(st["tiktok"]["default_privacy"], "SELF_ONLY")
        pkg = sp.build_publish_package(repo / "projects" / "2026_yep_opswat")
        self.assertTrue(pkg["ok"])
        self.assertLessEqual(len(pkg["youtube"]["snippet"]["title"]), 100)
        self.assertLessEqual(len(pkg["tiktok"]["title"]), 150)

    def test_viral_hook_60s_studio_voice_and_asset_unlock_v66(self):
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        # Studio Broadcast Voice EQ & De-esser
        self.assertIn("equalizer=f=220:t=q:w=1.2:g=1.8", lf.STUDIO_VOICE_MASTER_AF)
        self.assertIn("equalizer=f=3100:t=q:w=1.3:g=1.4", lf.STUDIO_VOICE_MASTER_AF)
        self.assertIn("equalizer=f=6800:t=q:w=1.6:g=-2.4", lf.STUDIO_VOICE_MASTER_AF)
        self.assertIn("alimiter=limit=0.86", lf.STUDIO_VOICE_MASTER_AF)
        self.assertIn("STUDIO_VOICE_MASTER_AF.format(eq_prefix=eq_prefix)", lf_src)
        # Canonical 60s viral hook preset unlocks stickers, photo cards, overlays, zoom
        ov = lf.build_viral_60s_hook_overrides()
        self.assertEqual(ov["target_duration_sec"], 60.0)
        self.assertEqual(ov["sticker_density"], "meme")
        self.assertEqual(ov["sticker_reactions"], "auto")
        self.assertEqual(ov["raw_speech_pops"], "rich")
        self.assertTrue(ov["enable_extra_overlays"])
        self.assertFalse(ov["disable_photo_cards"])
        self.assertTrue(ov["enable_motion_zoom"])
        # cue_version bumped & actionable dead-air hint wired
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("Bùng Nổ 60s Hook", app_src)
        # 1-click dashboard preset button & handler wired
        self.assertIn("applyViral60sHookPreset", ui_src)
        self.assertIn('id="btn-viral-60s-preset"', ui_src)

    def test_ae_motion_popout_face_track_prosody_4color_and_sfx_unlock_v67(self) -> None:
        import numpy as np
        import ae_motion_fx as ae
        import longform_vlog as lf

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        sd_src = (SCRIPTS_DIR / "style_dna.py").read_text(encoding="utf-8")
        remotion_dir = SCRIPTS_DIR.parent / "remotion_studio" / "src"
        root_src = (remotion_dir / "Root.tsx").read_text(encoding="utf-8")
        types_src = (remotion_dir / "templates" / "vlog" / "types.ts").read_text(encoding="utf-8")
        stk_src = (remotion_dir / "templates" / "vlog" / "VlogStickerOverlay.tsx").read_text(encoding="utf-8")
        pop_src = (remotion_dir / "templates" / "vlog" / "VlogSubjectPopout.tsx").read_text(encoding="utf-8")

        # 1. cue_version 67 bumped
        self.assertIn('"cue_version": 96', app_src)
        # 2. ae_motion_fx exports & fail-soft guards
        self.assertTrue(callable(ae.extract_subject_popout_assets))
        self.assertTrue(callable(ae.track_face_callout_keyframes))
        self.assertEqual(ae.extract_subject_popout_assets({}, None, SCRIPTS_DIR, content_vibe="cinematic_deep"), [])
        self.assertEqual(ae.track_face_callout_keyframes("", 0.0, 2.0), [])
        # 3. Remotion AE components registered
        self.assertIn('id="VlogSubjectPopout"', root_src)
        self.assertIn("export type VlogSubjectPopoutProps", types_src)
        self.assertIn("'face_callout'", types_src)
        self.assertIn("variant === 'face_callout'", stk_src)
        self.assertIn("trackPoints", stk_src)
        self.assertIn("VlogSubjectPopout", pop_src)
        self.assertIn("FRAME FREEZE", pop_src)
        # 4. Prosody pitch modulation returns valid PCM (short input passthrough, neutral passthrough, excited mod)
        sr = 24000
        t = np.linspace(0, 0.35, int(sr * 0.35), endpoint=False, dtype=np.float32)
        sine = (0.25 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        self.assertIs(lf._apply_emotion_prosody_pcm(sine, sr, "neutral"), sine)
        out_exc = lf._apply_emotion_prosody_pcm(sine, sr, "excited")
        self.assertGreaterEqual(len(out_exc), 300)
        out_dead = lf._apply_emotion_prosody_pcm(sine, sr, "neutral", is_deadpan=True)
        self.assertGreaterEqual(len(out_dead), 300)
        # 5. All 28 SFX unlocked + tighter 60s comedy spacing
        for sfx_name in ("sad_trombone", "rimshot", "bruh_drop", "gasp_pop", "cash_register", "tape_rewind", "whoosh_impact"):
            self.assertIn(f'"{sfx_name}"', lf_src)
        self.assertIn("_sfx_min_gap = 1.2 if (total_dur <= 68.0 and not _dc_calm) else 1.8", lf_src)
        # 6. Rapid 3s beat-sync hook + 4-color cast identity
        self.assertIn("_is_rapid_hook_vibe", lf_src)
        self.assertIn('"#34D399", "#FB7185"', lf_src)
        self.assertIn("_cast_colors[slot % 4]", lf_src)
        # 7. Slang-aware bilingual glossary
        for slang in ("hết cứu", "tới công chuyện", "báo thủ", "đỉnh nóc kịch trần"):
            self.assertIn(slang, sd_src)

    def test_v68_ae_segments_frameless_big_characters_safe_zoom_and_no_dark_outro(self) -> None:
        import ae_motion_fx as ae

        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        sd_src = (SCRIPTS_DIR / "style_dna.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        spk_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSpeakerBadge.tsx").read_text(encoding="utf-8")

        # 1. cue_version 68
        self.assertIn('"cue_version": 96', app_src)
        # 2. AE reads plan["segments"] or plan["clips"] and target_duration_sec
        self.assertIn('.get("segments") or (plan or {}).get("clips")', ae_src)
        self.assertIn('.get("target_duration_sec")', ae_src)
        self.assertIn('.get("segments") or (plan or {}).get("clips")', lf_src)
        self.assertIn("def _find_free_ae_slot(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)
        # 3. Big frameless cutouts (no circular avatar_dock crop) + higher edge peek cap
        self.assertIn("const visualSz = isLandscape ? 230 : 185;", spk_src)
        self.assertIn("const faceSz = isLandscape ? 210 : 172;", spk_src)
        self.assertIn("isLandscape ? 0.31 : 0.29", spk_src)
        self.assertIn('_resolved_badge = "voice_island"', lf_src)
        self.assertIn("limit = max(5, min(9, math.ceil((high - low) / 10)))", lf_src)
        self.assertIn(">= 7.5", lf_src)
        # 4. Safe comedy zoom (no continuous Ken Burns, punch-zoom capped at 1.10)
        self.assertIn('not in ("pov_comedy", "vlog_genz", "couple_debate")', lf_src)
        self.assertIn("min(1.10,1+0.10*min(1,it/0.32))", lf_src)
        # 5. Dark generic VlogOutro skipped on pov_comedy even with extra overlays
        self.assertNotIn('and not bool(vd.get("enable_extra_overlays"))', lf_src)
        # 6. Fresh bilingual cache v2
        self.assertIn("en_subs_cache_v5.json", sd_src)
        # 7. Fail-soft guard still works on empty segments
        self.assertEqual(ae.extract_subject_popout_assets({"segments": []}, None, SCRIPTS_DIR), [])

    def test_v69_closeup_popout_display_name_strip_true_zero_zoom_and_no_double_badge(self) -> None:
        import ae_motion_fx as ae
        import longform_vlog as lf

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. Parenthetical persona note stripped on video display ONLY
        self.assertEqual(lf._display_speaker_name("Bé Khánh (em trai hàng xóm)"), "Bé Khánh")
        self.assertEqual(lf._display_speaker_name("Vy (bà)"), "Vy")
        self.assertEqual(lf._display_speaker_name("Huy"), "Huy")
        self.assertIn('id="speaker-paren-hint"', html_src)
        # 2. True zero-zoom when enable_motion_zoom=False
        self.assertIn("if enable_motion_zoom else []", lf_src)
        self.assertNotIn("punch_zoom_on_sfx\"))) else []", lf_src)
        # 3. Close-up face prominence scoring & max_popouts=4 request
        self.assertIn("def _measure_face_prominence", ae_src)
        self.assertIn("face_ratio * 2400.0", ae_src)
        self.assertIn("max_popouts=_req_popouts", lf_src)
        # 4. Double-badge collision guard uses interval subtraction
        self.assertIn("_subtract_intervals", lf_src)
        self.assertIn("pop_start - 0.35, pop_end + 0.20", lf_src)

    def test_v70_full_turn_speaker_badge_guaranteed_ae_popouts_and_slang_gtx(self) -> None:
        import ae_motion_fx as ae
        import longform_vlog as lf
        import style_dna as sd

        # 1. Full-turn speaker badge keeps opening turn & merges consecutive same-speaker sentences without 2.85s cap
        plan = {"target_duration_sec": 30.0, "main_window": [3.2, 30.0]}
        sw = [
            [0.2, 2.8, 0],   # opening turn during overview_window MUST be kept!
            [3.5, 5.2, 1],
            [5.6, 8.9, 1],   # same speaker, gap 0.4s -> merged [3.5, 8.9] = 5.4s (> 2.85s!)
            [9.2, 13.5, 0],
        ]
        # Chapter card on left from 9.2..11.2 -> slot 0 MUST still appear right after at 11.28..13.5!
        res = lf._speaker_turn_sticker_windows(plan, sw, [], side_blocked=[(9.2, 11.2, "left")])
        self.assertTrue(res[0], "Opening turn should be kept")
        self.assertAlmostEqual(res[0][0][0], 0.2, places=2)
        self.assertAlmostEqual(res[0][0][1], 2.8, places=2)
        self.assertAlmostEqual(res[1][0][0], 3.5, places=2)
        self.assertAlmostEqual(res[1][0][1], 8.9, places=2)
        self.assertAlmostEqual(res[0][1][0], 11.28, places=2)
        self.assertAlmostEqual(res[0][1][1], 13.5, places=2)
        # 2. Pop subtraction keeps slice before and after without dropping whole turn
        res_pop = lf._speaker_turn_sticker_windows(
            plan, [[3.5, 11.0, 0]], [{"start_sec": 6.0, "duration_sec": 1.5}],
        )
        self.assertEqual(len(res_pop[0]), 2)
        self.assertAlmostEqual(res_pop[0][0][1], 5.65, places=2)
        self.assertAlmostEqual(res_pop[0][1][0], 7.70, places=2)
        # 3. blocked_windows param accepted by extract_subject_popout_assets
        import inspect
        self.assertIn("blocked_windows", inspect.signature(ae.extract_subject_popout_assets).parameters)
        # 4. Pre-GTX slang normalization handles TikTok Vietnamese idioms cleanly
        norm = sd._apply_slang_pre_gtx("Khuya tới công chuyện, cầm kẹp mái giữ nết nha!")
        self.assertIn("trouble incoming", norm)
        self.assertIn("hair clip", norm)
        self.assertIn("stay classy", norm)

    def test_v71_ae_motion_suite_5_effects_heartfelt_arc_and_full_clip_speakers(self) -> None:
        import ae_motion_fx as ae
        import style_dna as sd

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        rem = SCRIPTS_DIR.parent / "remotion_studio" / "src"
        root_src = (rem / "Root.tsx").read_text(encoding="utf-8")
        types_src = (rem / "templates" / "vlog" / "types.ts").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. All 5 AE compositions registered & present
        for comp in ("VlogSubjectPopout", "VlogAeSplitCutout", "VlogAeSpotlight", "VlogAeKineticQuote"):
            self.assertIn(f'id="{comp}"', root_src)
            self.assertTrue((rem / "templates" / "vlog" / f"{comp}.tsx").is_file(), f"Missing {comp}.tsx")
        self.assertIn("VlogAeSplitCutoutProps", types_src)
        self.assertIn("VlogAeSpotlightProps", types_src)
        self.assertIn("VlogAeKineticQuoteProps", types_src)
        # 2. Unique headlines across cutouts via caption_sentences + used_headlines
        used: set[str] = set()
        caps = [[18.0, 20.5, "Cả đám đang dặm phấn gấp gáp"], [32.0, 34.5, "Lên đồ cháy hết nấc"]]
        h1 = ae._pick_headline_for_time({}, 18.5, 0, caption_sentences=caps, used_headlines=used)
        h2 = ae._pick_headline_for_time({}, 32.5, 1, caption_sentences=caps, used_headlines=used)
        h3 = ae._pick_headline_for_time({}, 18.5, 2, caption_sentences=caps, used_headlines=used)
        self.assertNotEqual(h1, h2)
        self.assertNotEqual(h1, h3)
        self.assertNotEqual(h2, h3)
        # 3. All 5 counters logged in director_stats + heartfelt arc prompt
        self.assertIn("split_cutouts_rendered", lf_src)
        self.assertIn("spotlights_rendered", lf_src)
        self.assertIn("kinetic_quotes_rendered", lf_src)
        self.assertIn("CƯỜI 75% – THẤM 20% – CHỐT DUYÊN 5%", lf_src)
        self.assertIn("78%–88%", lf_src)
        # 4. Slang pre-GTX includes sập kèo / lật kèo
        self.assertIn("deal collapsed", sd._apply_slang_pre_gtx("Sập kèo giữ nết rồi"))
        self.assertIn("plot twist", sd._apply_slang_pre_gtx("pha lật kèo quá gắt"))

    def test_v72_yunet_face_engine_aesthetic_priority_and_7_moment_ae_suite(self) -> None:
        import ae_motion_fx as ae
        import style_dna as sd

        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. YuNet ONNX engine + aesthetic vibrancy scoring
        self.assertIn("face_detection_yunet_2023mar.onnx", ae_src)
        self.assertIn("def _detect_faces_yunet", ae_src)
        self.assertIn("def _measure_vibrancy", ae_src)
        self.assertIn("sat * 140.0", ae_src)
        self.assertTrue(callable(ae._detect_faces_yunet))
        # 2. AE Motion Suite (3e-AE) runs BEFORE photo_cards (3e)
        self.assertLess(lf_src.index("# 3e-AE. After-Effects + Three.js 3D Motion Suite FIRST"), lf_src.index("# 3e. Manual per-project photo cards"))
        self.assertIn("max_popouts=_req_popouts", lf_src)
        self.assertIn("_spotlights_rendered < _spot_max_ae", lf_src)
        self.assertIn("_face_callouts_rendered >= _fc_max_ae", lf_src)
        self.assertIn("def _find_free_ae_slot(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)
        # 3. Remaining slang fixes
        self.assertIn("feels so good", sd._apply_slang_pre_gtx("Ngồi nghe nhau kể đã ghê"))
        self.assertIn("is for real", sd._apply_slang_pre_gtx("Thương nhau là thiệt"))

    def test_v73_4_verified_cutouts_magazine_cover_anti_empty_spotlight_and_opswat_phonetic(self) -> None:
        import longform_vlog as lf

        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        rem = SCRIPTS_DIR.parent / "remotion_studio" / "src"
        root_src = (rem / "Root.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. 6th AE component VlogAeMagazineCover registered
        self.assertIn('id="VlogAeMagazineCover"', root_src)
        self.assertTrue((rem / "templates" / "vlog" / "VlogAeMagazineCover.tsx").is_file())
        self.assertIn("mag_covers_rendered", lf_src)
        # 2. Multi-timestamp best-frame picking + anti-back-of-shirt + anti-empty-spotlight
        self.assertIn("for frac in (0.25, 0.50, 0.75):", ae_src)
        self.assertIn("cov > 0.62", ae_src)
        self.assertIn("face_alpha < min_face_alpha", ae_src)
        self.assertIn("CUTOUT_UNCERTAIN", ae_src)
        self.assertIn("score_thresh=0.44", ae_src)
        self.assertIn("int(n_steps * 0.55)", ae_src)
        # 3. OPSWAT phonetic override keeps display subtitle intact
        self.assertEqual(lf._apply_phonetic_overrides("Tiệc OPSWAT tối nay", []), "Tiệc Óp-goát tối nay")

    def test_v74_90s_ae_5_cutout_scaling_and_no_recap_kinetic_title(self) -> None:
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. No-recap opening title upgrades classic -> kinetic_slam (2.4s) & trims intro speaker block to 1.2s
        self.assertIn('else (2.4 if not _has_ov_hook else 2.0) if _intro_layout == "kinetic_slam"', lf_src)
        self.assertIn("min(1.2, intro_end)", lf_src)
        # 2. 90s scaling: varied front-face cutouts (v120 15-style suite) + spotlights + face callouts + kinetic quote
        self.assertIn('else (7 if total_dur >= 110.0 else (6 if total_dur >= 75.0 else 4))', lf_src)
        self.assertIn("((max(8, _cutout_cap + 2) if total_dur >= 75.0 else max(6, _cutout_cap + 1)) if _want_mid_ae else 3)", lf_src)
        self.assertIn('"ripped_paper"', lf_src)
        self.assertIn('"neon_hud"', lf_src)
        self.assertIn('"vhs_rewind"', lf_src)
        self.assertIn("def _find_free_ae_slot(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)

    def test_ae_motion_v75_orientation_safe_and_film_freeze(self) -> None:
        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        rem = SCRIPTS_DIR.parent / "remotion_studio" / "src"
        root_src = (rem / "Root.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. Edge-clip face guard & metadata in ae_motion_fx.py
        self.assertIn("face_cy > 80.0 or face_cy < 8.0", ae_src)
        self.assertIn('"face_cx": round(face_cx, 1)', ae_src)
        self.assertIn('"face_cy": round(face_cy, 1)', ae_src)
        self.assertIn(") < 0.24:", ae_src)
        # 2. 2 new pro AE components registered in Root.tsx
        self.assertIn('id="VlogAeFilmFreeze"', root_src)
        self.assertIn('id="VlogAeCinematicLowerThird"', root_src)
        self.assertTrue((rem / "templates" / "vlog" / "VlogAeFilmFreeze.tsx").is_file())
        self.assertTrue((rem / "templates" / "vlog" / "VlogAeCinematicLowerThird.tsx").is_file())
        # 3. Orientation-safe contain framing in all 4 cutout templates
        for fname in (
            "VlogSubjectPopout.tsx",
            "VlogAeSplitCutout.tsx",
            "VlogAeMagazineCover.tsx",
            "VlogAeFilmFreeze.tsx",
        ):
            src = (rem / "templates" / "vlog" / fname).read_text(encoding="utf-8")
            self.assertIn("orientationMismatch", src, fname)
            self.assertIn("objectFit: 'contain'", src, fname)
            self.assertIn("sourceAspect", src, fname)
        # 4. longform_vlog.py passes sourceAspect, logs v75, and guards 90s narration coverage
        self.assertIn('"sourceAspect": _src_aspect_ae', lf_src)
        self.assertIn("film_freezes_rendered", lf_src)
        self.assertIn("lower_thirds_rendered", lf_src)
        self.assertIn("total_dur >= 70.0", lf_src)
        self.assertIn("def _find_free_ae_slot(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)

    def test_v76_edge_rate_bilingual_sync_narration_budget_and_10_ae_suite(self) -> None:
        from narration_coverage import flexible_budget

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        rem = SCRIPTS_DIR.parent / "remotion_studio" / "src"
        root_src = (rem / "Root.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. Edge TTS native speed boosted for fast vibes instead of hardcoded -5%
        self.assertEqual(lf._vlog_edge_rate("+12%", fast_mode=True), "+14%")
        self.assertEqual(lf._vlog_edge_rate("+18%", fast_mode=True), "+18%")
        self.assertEqual(lf._vlog_edge_rate("+0%", fast_mode=False), "-2%")
        self.assertEqual(lf._vlog_edge_rate("+0%", override_rate="+16%", fast_mode=True), "+16%")
        # 2. English subtitle beats split proportionally per Vietnamese chunk (no full-sentence repeat)
        beats = lf._fit_english_caption_beats(
            [(0.0, 1.0, "Tóc tỉa từng sợi"), (1.0, 2.0, "mặt y chang sắp"), (2.0, 3.0, "lên nhận bằng khen")],
            "Her hair is trimmed, her face looks like she is getting an award",
            34,
        )
        self.assertEqual(len(beats), 3)
        self.assertEqual(len(set(beats)), 3)
        for b in beats:
            self.assertLessEqual(len(b), 34)
        # 3. Tight comedy budget targets snappy banter turns (>= 10 for 25s chapter)
        plan = {
            "target_duration_sec": 90.0,
            "main_window": [0.0, 90.0],
            "chapters": [
                {"index": 1, "start_sec": 0.0, "end_sec": 30.0},
                {"index": 2, "start_sec": 30.0, "end_sec": 60.0},
                {"index": 3, "start_sec": 60.0, "end_sec": 90.0},
            ],
        }
        b_tight = flexible_budget(plan, "nonstop", [], True, 4.65)
        self.assertGreaterEqual(b_tight[1]["target_turns"], 8)
        # 4. datetime.now() removed from AE block, time.strftime used, 2 new AE components registered
        self.assertIn('time.strftime("%b %Y").upper()', lf_src)
        self.assertNotIn("datetime.now().strftime", lf_src)
        self.assertIn('id="VlogAeFlashCompare"', root_src)
        self.assertIn('id="VlogAeStatCounter"', root_src)
        self.assertTrue((rem / "templates" / "vlog" / "VlogAeFlashCompare.tsx").is_file())
        self.assertTrue((rem / "templates" / "vlog" / "VlogAeStatCounter.tsx").is_file())
        self.assertIn("def _find_free_ae_slot(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)


    def test_pwa_manifest_sw_and_clean_modal_header(self) -> None:
        import json

        static_dir = SCRIPTS_DIR / "webapp" / "static"
        manifest_p = static_dir / "manifest.webmanifest"
        sw_p = static_dir / "sw.js"
        pwa_dir = static_dir / "pwa"
        self.assertTrue(manifest_p.is_file())
        self.assertTrue(sw_p.is_file())
        for icon in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon-180.png"):
            self.assertTrue((pwa_dir / icon).is_file(), icon)

        manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("display"), "standalone")
        self.assertEqual(manifest.get("start_url"), "/")
        sw_src = sw_p.read_text(encoding="utf-8")
        for bypass in ("'/api/'", "'/05_output/'", "req.headers.get('range')"):
            self.assertIn(bypass, sw_src)

        ui_src = (static_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', ui_src)
        self.assertIn('viewport-fit=cover', ui_src)
        self.assertIn('apple-mobile-web-app-capable', ui_src)
        self.assertIn('id="pwa-bottom-nav"', ui_src)
        self.assertIn('id="pwa-status-bar-shield"', ui_src)
        self.assertIn('--pwa-sat:', ui_src)
        self.assertIn('--pwa-sab:', ui_src)
        self.assertIn('max-height: calc(100dvh - var(--pwa-sat) - var(--pwa-sab) - 1rem)', ui_src)
        # Button moved OUT of modal header INTO #longform-config-box
        lf_box_idx = ui_src.find('id="longform-config-box"')
        btn_idx = ui_src.find('id="btn-viral-60s-preset"')
        self.assertGreater(lf_box_idx, 0)
        self.assertGreater(btn_idx, lf_box_idx)
        self.assertIn("setAndFire('chk-longform-motion-zoom', false, true);", ui_src)
        self.assertIn("setAndFire('auto-cut-pace', 'fast');", ui_src)
        self.assertIn("function _isIosStandalonePwa()", ui_src)
        self.assertIn("pwa-share-ready-bar", ui_src)
        self.assertIn("a.target = '_blank';", ui_src)

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('@app.get("/manifest.webmanifest")', app_src)
        self.assertIn('@app.get("/sw.js")', app_src)

    def test_local_https_cert_and_mobile_notifications(self) -> None:
        from pathlib import Path
        import tempfile
        from unittest import mock
        import local_https as lhttps
        import webapp.app as wapp

        # 1. Generate valid Root CA + 395-day SAN leaf cert in temp dir
        with tempfile.TemporaryDirectory(prefix="openreel-tls-") as td:
            info = lhttps.ensure_local_https_certs(lan_ip="192.168.0.6", cert_dir=Path(td))
            self.assertTrue(info["ok"])
            self.assertTrue(info["refreshed"])
            self.assertTrue(Path(info["root_ca_path"]).is_file())
            self.assertTrue(Path(info["cert_path"]).is_file())
            self.assertTrue(Path(info["key_path"]).is_file())
            self.assertTrue(lhttps._cert_covers_ip_and_valid(Path(info["cert_path"]), "192.168.0.6"))
            # Reuse existing valid cert
            info2 = lhttps.ensure_local_https_certs(lan_ip="192.168.0.6", cert_dir=Path(td))
            self.assertFalse(info2["refreshed"])

        # 2. Empty notification config is a clean no-op
        noop = wapp._send_mobile_notification("T", "M", cfg={})
        self.assertEqual(noop["sent_channels"], [])
        self.assertEqual(noop["errors"], [])

        # 3. Mocked dispatch sends to both ntfy and Telegram
        fake_resp = mock.MagicMock()
        fake_resp.status = 200
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False
        with mock.patch("urllib.request.urlopen", return_value=fake_resp) as m_open:
            res = wapp._send_mobile_notification(
                "Xong",
                "Video đã xuất",
                cfg={
                    "ntfy_topic": "openreel-test",
                    "ntfy_server": "https://ntfy.sh",
                    "telegram_bot_token": "123:abc",
                    "telegram_chat_id": "456",
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(sorted(res["sent_channels"]), ["ntfy", "telegram"])
            self.assertEqual(m_open.call_count, 2)

        # 4. UI wires both cards cleanly
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="notif-ntfy-topic"', ui_src)
        self.assertIn('/api/system/https-root-ca', ui_src)
        self.assertIn('initLocalHttpsCert()', ui_src)

    def test_v78_ai_face_3d_hdr_tonemap_and_by_chapter_speaker_names(self) -> None:
        import face_privacy as fp
        import face_swap_3d as fs

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. ai_face_3d style + legacy face_model maps cleanly to virtual_girl_3d (v113 2-model 3D virtual catalog)
        cfg = fp.normalize_face_config({"enabled": True, "style": "ai_face_3d", "face_model": "pixar_girl_chic"})
        self.assertEqual(cfg["style"], "ai_face_3d")
        self.assertEqual(cfg["face_model"], "virtual_girl_3d")
        # 2. All preset portrait images in catalog exist on disk
        for mid, meta in fs.FACE_MODEL_CATALOG.items():
            self.assertTrue((fs.FACE_MODELS_ASSET_DIR / meta["file"]).is_file(), mid)
        # 3. UI wires both modal and Tab 1 selects & preview wraps
        for tok in ('value="ai_face_3d"', 'id="face-blur-model"', 'id="wrap-face-blur-model"', 'id="tab1-face-model"', 'id="wrap-tab1-face-model"'):
            self.assertIn(tok, ui_src)
        # 4. HDR Hable tonemap in ae_motion_fx.py & speaker_a/b_name fallback before Dẫn A/B in longform_vlog.py
        self.assertIn("def _is_hdr_video(", ae_src)
        self.assertIn("tonemap=hable", ae_src)
        self.assertIn('vd.get("speaker_a_name") or chapter_script.get("speaker_a_name")', lf_src)
        self.assertIn('vd.get("speaker_b_name") or chapter_script.get("speaker_b_name")', lf_src)

    def test_fast_cut_pace_and_golden_cap_v79(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        import golden_moments as gm
        import longform_vlog as lf

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)

        clips = [
            {
                "order": i + 1,
                "rel_path": f"clip_{i + 1:02d}.mp4",
                "abs_path": str(Path(f"C:/tmp/fake_v79/clip_{i + 1:02d}.mp4")),
                "duration_sec": 25.0,
                "recorded_ts": 1700000000.0 + i * 60.0,
                "width": 1080,
                "height": 1920,
            }
            for i in range(40)
        ]

        fake_intel = {
            clips[20]["abs_path"]: {
                "speech_segments": [{"start": 4.0, "end": 18.0, "text": "đoạn hay nhất"}]
            }
        }

        def _fake_golden(ordered_clips, intel_by_path, topic_note, max_moments=2, ai_selector_fn=None):
            return [
                {
                    "abs_path": ordered_clips[20]["abs_path"],
                    "start_sec": 4.0,
                    "end_sec": 18.0,  # 14.0s unbroken golden moment
                    "reason": "test_golden_cap",
                    "transcript": "đoạn hay nhất",
                    "has_melody": False,
                }
            ]

        with (
            patch.object(lf, "analyze_project_media_intel", return_value=fake_intel),
            patch.object(lf, "_snap_segments_to_speech_pauses", return_value=None),
            patch.object(lf, "_pick_best_visual_start", side_effect=lambda p, lo, hi, d: lo),
            patch.object(gm, "find_golden_moments", side_effect=_fake_golden),
        ):
            plan_fast = lf.build_longform_timeline_plan(
                ordered_clips=clips,
                target_duration_sec=90.0,
                target_shot_sec=2.5,
                overview_enabled=False,
                topic_note="đoạn hay nhất",
            )
            fast_segs = plan_fast["segments"]
            non_golden_fast = [s for s in fast_segs if not s.get("must_keep_golden")]
            golden_fast = [s for s in fast_segs if s.get("must_keep_golden")]
            avg_fast = sum(float(s["duration"]) for s in non_golden_fast) / max(1, len(non_golden_fast))
            self.assertLess(avg_fast, 2.6, f"Expected fast avg < 2.6s, got {avg_fast:.2f}s")
            self.assertEqual(len(golden_fast), 1, "Expected 1 injected golden segment")
            self.assertLessEqual(float(golden_fast[0]["duration"]), 7.5, f"Golden not capped: {golden_fast[0]['duration']}s")

            plan_bal = lf.build_longform_timeline_plan(
                ordered_clips=clips,
                target_duration_sec=90.0,
                target_shot_sec=4.5,
                overview_enabled=False,
            )
            bal_segs = plan_bal["segments"]
            avg_bal = sum(float(s["duration"]) for s in bal_segs) / max(1, len(bal_segs))
            self.assertGreaterEqual(avg_bal, 3.0, f"Expected balanced avg >= 3.0s, got {avg_bal:.2f}s")

    def test_per_person_face_overrides_and_plate_mask_v80(self) -> None:
        import cv2
        import numpy as np
        import face_privacy as fp

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("setFacePersonOverride", ui_src)
        self.assertIn("data-face-override-id", ui_src)
        self.assertIn("onFaceBrushChange", ui_src)
        self.assertIn("applyFaceBrushToAllMasked", ui_src)
        self.assertIn('id="tab1-face-brush"', ui_src)
        self.assertIn('id="modal-face-brush"', ui_src)

        # 1. normalize_face_config keeps valid per-person overrides and drops invalid entries
        cfg = fp.normalize_face_config(
            {
                "enabled": True,
                "style": "emoji",
                "face_overrides": {
                    "person_1": {"style": "ai_face_3d", "face_model": "virtual_girl_3d"},
                    "person_2": {"style": "emoji", "icon": "cool"},
                    "person_3": {"style": "gaussian"},
                    "bad_person": {"style": "invalid_style"},
                    "": {"style": "pixelate"},
                },
            }
        )
        self.assertEqual(
            cfg["face_overrides"],
            {
                "person_1": {"style": "ai_face_3d", "face_model": "virtual_girl_3d"},
                "person_2": {"style": "emoji", "icon": "cool"},
                "person_3": {"style": "gaussian"},
            },
        )

        # 2. _build_masked_frame_boxes assigns distinct (icon, style, model) per person in the SAME frame
        keyframes = [
            (
                0,
                [
                    {"cx": 100.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_1", "best_sim": 0.9},
                    {"cx": 300.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_2", "best_sim": 0.9},
                    {"cx": 500.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_3", "best_sim": 0.9},
                ],
            ),
            (
                3,
                [
                    {"cx": 102.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_1", "best_sim": 0.9},
                    {"cx": 302.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_2", "best_sim": 0.9},
                    {"cx": 502.0, "cy": 100.0, "w": 60.0, "h": 70.0, "best_id": "person_3", "best_sim": 0.9},
                ],
            ),
        ]
        fboxes = fp._build_masked_frame_boxes(
            keyframes,
            mode="blur_selected",
            selected_ids={"person_1", "person_2", "person_3"},
            padding=1.25,
            orig_w=640,
            orig_h=480,
            fps=30.0,
            total_frames=10,
            onnx_mode=True,
            icon_mode="random_person",
            hold_sec=0.2,
            face_overrides=cfg["face_overrides"],
            default_style="pixelate",
            default_face_model="real_girl_korean",
        )
        self.assertIn(0, fboxes)
        by_x = {b[0] // 200: b for b in fboxes[0]}
        self.assertEqual((by_x[0][5], by_x[0][6]), ("ai_face_3d", "virtual_girl_3d"))
        self.assertEqual((by_x[1][4], by_x[1][5]), ("cool", "emoji"))
        self.assertEqual(by_x[2][5], "gaussian")

        # 3. _apply_plate_mask runs cleanly without NameError from stray ai_face_3d block
        dummy = np.full((120, 200, 3), 120, dtype=np.uint8)
        fp._apply_plate_mask(cv2, dummy, [(20, 20, 100, 60)], "pixelate")
        fp._apply_plate_mask(cv2, dummy, [(20, 20, 100, 60)], "gaussian")
        fp._apply_plate_mask(cv2, dummy, [(20, 20, 100, 60)], "solid")

    def test_zero_conflict_squeeze_ai_auto_director_and_cut_sync_v81(self) -> None:
        import narration_coverage as nc
        import vlog_cuts as vc

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. Zero-Conflict Fit rescues a turn that misses a tight gap by ~15% instead of rejecting it
        blocks = [
            {"line": 1, "duration": 2.0},
            {"line": 2, "duration": 2.2},  # misses remaining ~1.92s gap by ~15%
        ]
        baseline = [(1, 0.0, 2.0), (2, 2.1, 2.2)]
        placed, _, rejected = nc.schedule_dense(blocks, baseline, {}, 0.0, 4.0, [])
        self.assertEqual(rejected, [], f"Expected 0 rejected turns, got {rejected}")
        self.assertEqual(len(placed), 2)
        self.assertLessEqual(placed[1][1] + placed[1][2], 4.001)

        # 2. Smart cut-pace sync: linked caps at 2.5s under nonstop/turbo
        self.assertEqual(vc.shot_seconds("linked", {"shot_sec": 4.2, "pacing_preset": "nonstop"}), 2.5)
        self.assertEqual(vc.shot_seconds("linked", {"shot_sec": 4.2, "pacing_preset": "turbo"}), 2.5)
        self.assertEqual(vc.shot_seconds("linked", {"shot_sec": 4.2, "pacing_preset": "balanced"}), 4.2)

        # 3. AI Showrunner 2.0 unlocked for ai_auto
        self.assertIn("ai_auto_director: bool = False", lf_src)
        self.assertIn('dmode in ("dialogue", "ai_auto")', lf_src)
        self.assertIn('ai_auto_director=bool', app_src)

        # 4. Clean dual-voice dropdown keeps only dialogue & ai_auto
        sel_start = ui_src.index('id="auto-dual-voice-mode"')
        sel_end = ui_src.index('</select>', sel_start)
        sel_html = ui_src[sel_start:sel_end]
        self.assertIn('value="dialogue"', sel_html)
        self.assertIn('value="ai_auto"', sel_html)
        self.assertNotIn('value="by_chapter"', sel_html)
        self.assertNotIn('value="alternate_block"', sel_html)

    def test_ae_head_safe_new_styles_and_hook_intro_v82(self) -> None:
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        rem_dir = SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog"
        root_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn('value="ae_hook_intro"', ui_src)
        self.assertIn('"ae_hook_intro"', lf_src)

        # 1. All 3 new AE compositions exist and are registered in Root.tsx
        for comp in ("VlogAePolaroidScatter", "VlogAeGlitchWhipTitle", "VlogAeHookIntro"):
            self.assertTrue((rem_dir / f"{comp}.tsx").is_file(), f"Missing {comp}.tsx")
            self.assertIn(f'id="{comp}"', root_src)

        # 2. Head-safe faceCy typography guard wired in all 4 cutout components & Python props
        for comp in ("VlogSubjectPopout", "VlogAeMagazineCover", "VlogAeFilmFreeze", "VlogAeSplitCutout"):
            src = (rem_dir / f"{comp}.tsx").read_text(encoding="utf-8")
            self.assertIn("faceCy", src, f"{comp} missing faceCy prop")
            self.assertIn("headBlocksTop", src, f"{comp} missing headBlocksTop guard")
        self.assertIn('"faceCy": _face_cy_ae', lf_src)

        # 3. Vibe-aware stat counter labels replace hardcoded party text
        self.assertIn("ĐỘ CHỊU CHƠI", lf_src)
        self.assertIn("ĐỘ NGON THẬT", lf_src)
        self.assertIn("ĐỘ ĂN Ý", lf_src)

    def test_v83_ae_face_privacy_anti_drop_tracking_and_10_models(self) -> None:
        import face_privacy as fp
        import face_swap_3d as fs

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        ui_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("face_mask_fn", ae_src)
        self.assertIn("mask_single_rgb_frame_for_project", lf_src)
        self.assertIn("face_privacy_cfg=_req_face_privacy_dict(req)", app_src)

        # 1. Slim 2-model photorealistic catalog (v108): 1 best female + 1 best male
        self.assertEqual(len(fs.FACE_MODEL_CATALOG), 2)
        self.assertEqual(set(fs.FACE_MODEL_CATALOG.keys()), set(fp.VALID_FACE_MODELS))
        for mid, meta in fs.FACE_MODEL_CATALOG.items():
            self.assertTrue((fs.FACE_MODELS_ASSET_DIR / meta["file"]).is_file(), mid)
            self.assertIn(f'value="{mid}"', ui_src, f"Missing {mid} in index.html")

        # 2. Sticky whole-track consensus keeps masked person masked across a 1.5s head-turn gap (best_id=None)
        keyframes = [
            (0, [{"cx": 120.0, "cy": 120.0, "w": 64.0, "h": 72.0, "best_id": "face_01", "best_sim": 0.60}]),
            (3, [{"cx": 122.0, "cy": 121.0, "w": 64.0, "h": 72.0, "best_id": "face_01", "best_sim": 0.58}]),
            (25, [{"cx": 130.0, "cy": 122.0, "w": 64.0, "h": 72.0, "best_id": None, "best_sim": 0.12}]),
            (45, [{"cx": 134.0, "cy": 120.0, "w": 64.0, "h": 72.0, "best_id": None, "best_sim": 0.10}]),
            (60, [{"cx": 136.0, "cy": 119.0, "w": 64.0, "h": 72.0, "best_id": "face_01", "best_sim": 0.55}]),
        ]
        fboxes = fp._build_masked_frame_boxes(
            keyframes,
            mode="blur_selected",
            selected_ids={"face_01"},
            padding=1.25,
            orig_w=640,
            orig_h=480,
            fps=30.0,
            total_frames=65,
            onnx_mode=True,
            icon_mode="random_person",
            hold_sec=0.65,
            face_overrides={"face_01": {"style": "ai_face_3d", "face_model": "real_girl_korean"}},
            default_style="emoji",
            default_face_model="real_girl_korean",
        )
        # Must remain masked continuously across frames 25 and 45 (no mid-clip leak!)
        self.assertIn(25, fboxes)
        self.assertIn(45, fboxes)
        self.assertEqual((fboxes[25][0][5], fboxes[25][0][6]), ("ai_face_3d", "real_girl_korean"))

    def test_v84_punchup_density_lock_and_underdense_expander(self) -> None:
        import json
        import longform_vlog as lf

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)

        def _make_dense_chapters(n_blocks: int = 11, words_each: int = 12) -> list[dict]:
            txt = " ".join(["cười"] * words_each)
            return [
                {
                    "index": ci,
                    "narration_blocks": [
                        {"speaker": "A" if bi % 2 == 0 else "B", "offset_ratio": round(bi / n_blocks, 2), "frame_id": f"F{bi+1:02d}", "text": f"Ch{ci} câu {bi} {txt}"}
                        for bi in range(n_blocks)
                    ],
                }
                for ci in (1, 2, 3)
            ]

        dense_chs = _make_dense_chapters(11, 10)  # 33 blocks, ~429 words
        captured_prompts: list[str] = []

        # 1. Mock LLM mimics the exact pov_comedy bug: shrinks 33 blocks -> 21 blocks (~252w)
        def _shrinking_caller(prompt: str) -> str:
            captured_prompts.append(prompt)
            shrunk = _make_dense_chapters(7, 9)
            return json.dumps({"video_title": "Test", "overview_hook": "Hook", "chapters": shrunk}, ensure_ascii=False)

        ok_s, _, _, res_s = lf._punch_up_comedy_script(
            video_title="Orig", overview_hook="Orig hook", chapters=dense_chs,
            dialogue_cast={"A": {"name": "A"}, "B": {"name": "B"}},
            content_vibe="pov_comedy", topic_note="test", text_caller=_shrinking_caller,
        )
        self.assertFalse(ok_s, "Punch-up must reject shrunken 21-block output")
        self.assertEqual(len(res_s[0]["narration_blocks"]), 11)
        self.assertIn("33 lượt", captured_prompts[0])
        self.assertNotIn("tổng `16–20` lượt cho 60s", captured_prompts[0])

        # 2. Mock LLM preserves >= 92% density -> accepted
        def _full_caller(prompt: str) -> str:
            punched = _make_dense_chapters(11, 10)
            punched[0]["narration_blocks"][0]["text"] = "Ủa alo cả hội cười xỉu hết rồi nè bà con ơi vui quá đi"
            return json.dumps({"video_title": "Punched", "overview_hook": "Hook mới", "chapters": punched}, ensure_ascii=False)

        ok_f, new_t, _, res_f = lf._punch_up_comedy_script(
            video_title="Orig", overview_hook="Orig hook", chapters=dense_chs,
            dialogue_cast={"A": {"name": "A"}, "B": {"name": "B"}},
            content_vibe="pov_comedy", topic_note="test", text_caller=_full_caller,
        )
        self.assertTrue(ok_f)
        self.assertEqual(new_t, "Punched")
        self.assertEqual(len(res_f[0]["narration_blocks"]), 11)

        # 3. _expand_underdense_script expands 75w -> 125w when target_words=130, ignores shorter output
        under = _make_dense_chapters(5, 11)[:1]  # ~70 words
        budgets = {1: {"target_words": 130, "target_turns": 10}}

        def _expand_good(prompt: str) -> str:
            return json.dumps({"chapters": _make_dense_chapters(10, 9)[:1]}, ensure_ascii=False)

        ok_e, res_e = lf._expand_underdense_script(
            chapters=under, budgets=budgets, dialogue_cast={"A": {"name": "A"}, "B": {"name": "B"}},
            content_vibe="pov_comedy", topic_note="test", text_caller=_expand_good,
        )
        self.assertTrue(ok_e)
        self.assertGreater(sum(len(b["text"].split()) for b in res_e[0]["narration_blocks"]), 100)

        def _expand_bad(prompt: str) -> str:
            return json.dumps({"chapters": _make_dense_chapters(3, 5)[:1]}, ensure_ascii=False)

        ok_b, res_b = lf._expand_underdense_script(
            chapters=under, budgets=budgets, dialogue_cast={"A": {"name": "A"}, "B": {"name": "B"}},
            content_vibe="pov_comedy", topic_note="test", text_caller=_expand_bad,
        )
        self.assertFalse(ok_b)
        self.assertEqual(len(res_b[0]["narration_blocks"]), 5)

    def test_v85_vibe_modernization_and_precision_face_margin_guard(self) -> None:
        import numpy as np
        import ae_motion_fx as ae
        import face_privacy as fp

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)

        # 1. AE no longer restricts popouts to an outdated 9-vibe allowlist
        self.assertFalse(hasattr(ae, "_POPOUT_VIBES"))
        for v in ("outdoor_picnic", "daily_story", "field_report", "shop_koc_review", "couple_podcast"):
            self.assertNotIn(v, ae._NO_POPOUT_VIBES)
        self.assertIn("tight_budget_eff = bool(vp_prof.get(\"tight_pacing\")) or eff_pacing in (\"nonstop\", \"turbo\")", lf_src)
        self.assertIn("if _want_mid_ae or _want_ae_intro or _want_mihu_intro:", lf_src)

        # 2. Opposite-group margin guard in _match_cluster_id rejects ambiguous borderline matches
        v_sel = np.array([1.0, 0.0], dtype=np.float32)
        v_unsel = np.array([0.0, 1.0], dtype=np.float32)
        # Construct unit query with cos~0.31 to v_sel and cos~0.30 to v_unsel (margin ~0.01 < 0.04)
        q_amb = np.array([0.31, 0.30, np.sqrt(max(0.0, 1.0 - 0.31**2 - 0.30**2))], dtype=np.float32)
        c3_sel = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        c3_unsel = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        cid_amb, _ = fp._match_cluster_id(q_amb, [("face_02", c3_sel), ("face_20", c3_unsel)], 0.30, selected_ids={"face_02"})
        self.assertIsNone(cid_amb, "Ambiguous cross-group match must be rejected")

        # Clean match (cos=0.45 vs 0.25) is accepted
        q_ok = np.array([0.45, 0.25, np.sqrt(max(0.0, 1.0 - 0.45**2 - 0.25**2))], dtype=np.float32)
        cid_ok, _ = fp._match_cluster_id(q_ok, [("face_02", c3_sel), ("face_20", c3_unsel)], 0.30, selected_ids={"face_02"})
        self.assertEqual(cid_ok, "face_02")

        # Two SELECTED clusters close together (same person different angles) are STILL accepted
        q_same_grp = np.array([0.34, 0.33, np.sqrt(max(0.0, 1.0 - 0.34**2 - 0.33**2))], dtype=np.float32)
        cid_sg, _ = fp._match_cluster_id(q_same_grp, [("face_01", c3_sel), ("face_02", c3_unsel)], 0.30, selected_ids={"face_01", "face_02"})
        self.assertEqual(cid_sg, "face_01")

    def test_v86_4_new_ae_styles_vibe_shuffle_and_strict_ae_face_mask(self) -> None:
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        fp_src = (SCRIPTS_DIR / "face_privacy.py").read_text(encoding="utf-8")
        rem_dir = SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog"
        root_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        for comp in ("VlogAeRippedPaperCutout", "VlogAeNeonCyberHud", "VlogAeVHSRewindFreeze", "VlogAeTriptychSlam"):
            self.assertTrue((rem_dir / f"{comp}.tsx").is_file(), f"Missing {comp}.tsx")
            self.assertIn(f'id="{comp}"', root_src)
        for comp in ("VlogAeRippedPaperCutout", "VlogAeNeonCyberHud", "VlogAeVHSRewindFreeze"):
            src = (rem_dir / f"{comp}.tsx").read_text(encoding="utf-8")
            self.assertIn("faceCy", src)
            self.assertIn("headBlocksTop", src)
        self.assertIn("strict_privacy: bool = True", fp_src)
        self.assertIn("VlogAeTriptychSlam", lf_src)
        self.assertIn("_cutout_order", lf_src)

    def test_v87_threejs_3d_mihu_intro_vibes_short_tech_and_pwa_sync(self) -> None:
        root_dir = SCRIPTS_DIR.parent
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        prep_src = (SCRIPTS_DIR / "prepare_clips.py").read_text(encoding="utf-8")
        rem_py = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        manifest_src = (SCRIPTS_DIR / "webapp" / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
        rem_root = (root_dir / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")
        tt_src = (root_dir / "remotion_studio" / "src" / "TikTokComposition.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        # 1. Three.js 3D Library & MiHu Brand Intro
        self.assertTrue((root_dir / "remotion_studio" / "src" / "three" / "ThreeCanvasStage.tsx").is_file())
        self.assertTrue((root_dir / "remotion_studio" / "src" / "three" / "ModelLibrary3D.tsx").is_file())
        for comp in ("VlogAeMiHuBrandIntro", "VlogAe3DPropBadge"):
            self.assertTrue((root_dir / "remotion_studio" / "src" / "templates" / "vlog" / f"{comp}.tsx").is_file())
            self.assertIn(f'id="{comp}"', rem_root)
        # 2. All-vibe Plot-Twist & Humor + AI Showrunner 3.0
        self.assertIn("AI SHOWRUNNER 3.0", lf_src)
        self.assertIn("mihu_brand_intro", lf_src)
        self.assertIn("VlogAe3DPropBadge", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)
        # 3. Short affiliate clip full tech upgrade
        self.assertIn("--face-privacy-json", prep_src)
        self.assertIn("privacy_v3", prep_src)
        self.assertIn("_link_or_copy(FILE_TTS_WAV, pub_voice)", rem_py)
        self.assertIn("threeDProps", rem_py)
        self.assertIn("mihuBrandIntro", rem_py)
        self.assertIn("--gl=angle", rem_py)
        self.assertIn("VlogAe3DPropBadge", tt_src)
        self.assertIn("VlogAeMiHuBrandIntro", tt_src)
        # 4. PWA theme-color sync & MiHu UI option
        self.assertIn('<meta name="theme-color" content="#08090d" />', html_src)
        self.assertIn('"theme_color": "#09090b"', manifest_src)
        self.assertIn('value="mihu_brand_intro"', html_src)
        self.assertIn("mask-image: linear-gradient(to right, #000 88%, transparent 100%)", html_src)

    def test_v88_no_double_intro_and_3d_punchline_sync(self) -> None:
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('"cue_version": 96', app_src)
        self.assertIn('not in ("ae_hook_intro", "mihu_brand_intro")', lf_src)
        self.assertIn("def _extract_3d_prop_punchline(", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)

    def test_v89_blur_all_multi_pass_face_detect_and_attention_timestamp(self) -> None:
        import numpy as np
        import face_privacy as fp

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        fp_src = (SCRIPTS_DIR / "face_privacy.py").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertEqual(fp.normalize_face_config({"mode": "blur_all"})["mode"], "blur_all")
        self.assertIn("faces_b", fp_src)
        self.assertIn("faces_u", fp_src)
        self.assertIn('value="blur_all"', html_src)
        self.assertIn("_tsLabel", html_src)

        keyframes = [
            (0, [
                {"cx": 100.0, "cy": 100.0, "w": 60.0, "h": 70.0, "score": 0.9, "best_id": "face_01", "best_sim": 0.88},
                {"cx": 300.0, "cy": 100.0, "w": 60.0, "h": 70.0, "score": 0.85, "best_id": None, "best_sim": 0.1},
            ]),
            (2, [
                {"cx": 102.0, "cy": 100.0, "w": 60.0, "h": 70.0, "score": 0.9, "best_id": "face_01", "best_sim": 0.88},
                {"cx": 302.0, "cy": 100.0, "w": 60.0, "h": 70.0, "score": 0.85, "best_id": None, "best_sim": 0.1},
            ]),
        ]
        boxes = fp._build_masked_frame_boxes(
            keyframes,
            mode="blur_all",
            selected_ids={"face_01"},
            padding=1.2,
            orig_w=640,
            orig_h=480,
            fps=30.0,
            total_frames=10,
            onnx_mode=True,
            icon_mode="random_person",
            hold_sec=0.5,
            face_overrides={"face_01": {"style": "ai_face_3d", "face_model": "real_girl_korean"}},
            default_style="emoji",
            default_face_model="real_girl_korean",
        )
        f0 = boxes.get(0) or []
        styles = {(b[5], b[6]) for b in f0}
        self.assertIn(("ai_face_3d", "real_girl_korean"), styles)
        self.assertTrue(any(b[5] == "emoji" for b in f0), f"Expected unclustered face to get emoji, got {f0}")

    def test_v90_bytetrack_kalman_plate_ae_inheritance_and_effect_tracking(self) -> None:
        import bytetrack_kalman as btk

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        fp_src = (SCRIPTS_DIR / "face_privacy.py").read_text(encoding="utf-8")
        ae_src = (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("link_detections_bytetrack", fp_src)
        self.assertIn("_apply_plate_mask", fp_src[fp_src.index("def mask_single_rgb_frame_for_project"):])
        self.assertIn("link_detections_bytetrack", ae_src)
        self.assertIn("faces_b", ae_src)
        self.assertIn("def _detect_single(", fp_src)

        # Stage-2 ByteTrack rescue: low-score detection continues active track; noise low-score never spawns track
        keyframes = [
            (0, [{"cx": 100.0, "cy": 100.0, "w": 50.0, "h": 50.0, "score": 0.90}]),
            (2, [
                {"cx": 108.0, "cy": 102.0, "w": 50.0, "h": 50.0, "score": 0.28},  # rescued!
                {"cx": 500.0, "cy": 400.0, "w": 40.0, "h": 40.0, "score": 0.25},  # background noise -> ignored
            ]),
            (4, [{"cx": 116.0, "cy": 104.0, "w": 50.0, "h": 50.0, "score": 0.88}]),
        ]
        tracks = btk.link_detections_bytetrack(keyframes, fps=30.0, high_thresh=0.42, low_thresh=0.20, max_gap_frames=15)
        self.assertEqual(len(tracks), 1, f"Noise low-score detection must not spawn extra track, got {len(tracks)}")
        self.assertEqual(len(tracks[0]), 3, "Stage-2 rescue must link the low-score middle frame")
        self.assertTrue(tracks[0][1].get("rescued_low"))

    def test_v91_hero_cover_photo_frame0_mihu_intro(self) -> None:
        root_dir = SCRIPTS_DIR.parent
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        mihu_src = (root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeMiHuBrandIntro.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn('"use_as_cover": use_cover', app_src)
        self.assertIn('"coverPhotoSrc": _cover_photo_rel', lf_src)
        self.assertIn("use_as_cover", html_src)
        self.assertIn("coverPhotoSrc", mihu_src)

    def test_v92_autosub_typo_v2_kinetic_typography(self) -> None:
        root_dir = SCRIPTS_DIR.parent
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        rem_root = (root_dir / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")
        typo_src = (root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeTypoKineticSub.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn('id="VlogAeTypoKineticSub"', rem_root)
        self.assertIn("Dancing Script", typo_src)
        self.assertIn("Oswald", typo_src)
        self.assertIn("VlogAeTypoKineticSub", lf_src)
        self.assertIn("[AE Motion v120]", lf_src)
        self.assertIn("positionPreset", typo_src)
        self.assertIn('"positionPreset": _pos_preset', lf_src)
        self.assertIn('"aspectRatio": aspect_ratio, "ui_v": 4', lf_src)

    def test_v93_story_logic_spine_luxury_cover_and_mihu_toggle(self) -> None:
        root_dir = SCRIPTS_DIR.parent
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        mihu_src = (root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeMiHuBrandIntro.tsx").read_text(encoding="utf-8")

        self.assertIn('"cue_version": 96', app_src)
        self.assertIn("show_mihu_brand: bool = False", app_src)
        self.assertIn("chk-show-mihu-brand", html_src)
        self.assertIn("STORY-LOGIC ENGINE v93", lf_src)
        self.assertIn("story_spine", lf_src)
        self.assertIn("TỶ LỆ 80/20 CHỐNG SÁO RỖNG VIBE", lf_src)
        self.assertNotIn("ThreeCanvasStage", mihu_src, "Tacky spinning cube must be removed from opening card")
        self.assertIn("showBrandMark", mihu_src)


    def test_safe_replace_retries_transient_winerror32(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        import face_privacy as _fp
        import longform_vlog as _lf

        for mod in (_fp, _lf):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / "seg_tmp.mp4"
                dst = Path(td) / "seg_0001.mp4"
                src.write_bytes(b"ok-data")
                dst.write_bytes(b"old-data")
                calls = {"n": 0}
                orig_replace = os.replace

                def flaky_replace(a: str, b: str) -> None:
                    calls["n"] += 1
                    if calls["n"] <= 2:
                        err = PermissionError(13, "file locked by another process")
                        err.winerror = 32
                        raise err
                    return orig_replace(a, b)

                with mock.patch.object(mod.os, "replace", side_effect=flaky_replace):
                    mod._safe_replace(src, dst, retries=5, base_delay=0.01)

                self.assertEqual(calls["n"], 3, f"{mod.__name__}._safe_replace should retry transient WinError 32")
                self.assertEqual(dst.read_bytes(), b"ok-data")
                self.assertFalse(src.exists())


    def test_antigap_guard_heals_empty_chapter_and_wide_offset_gaps(self) -> None:
        import json
        import longform_vlog as _lf

        # 1. _expand_underdense_script triggers on wide offset_ratio gaps and trims >1.45x instead of discarding
        ch_sparse = [
            {
                "index": 1,
                "narration_blocks": [
                    {"speaker": "A", "offset_ratio": 0.05, "text": "Mở đầu hơi vội nè", "emotion": "amused"},
                    {"speaker": "B", "offset_ratio": 0.09, "text": "Chỗ này trống quá trời luôn", "emotion": "amused"},
                    {"speaker": "A", "offset_ratio": 0.14, "text": "Để nói thêm cho đều nhịp", "emotion": "amused"},
                ],
            }
        ]
        # Target 40 words -> 1.45x = 58 words; return 72 words across 6 turns so trim kicks in
        fake_llm_resp = json.dumps({
            "chapters": [
                {
                    "index": 1,
                    "narration_blocks": [
                        {"speaker": "A", "offset_ratio": 0.05, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                        {"speaker": "B", "offset_ratio": 0.20, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                        {"speaker": "A", "offset_ratio": 0.35, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                        {"speaker": "B", "offset_ratio": 0.50, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                        {"speaker": "A", "offset_ratio": 0.65, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                        {"speaker": "B", "offset_ratio": 0.80, "text": "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai", "emotion": "amused"},
                    ],
                }
            ]
        }, ensure_ascii=False)
        ok_exp, out_exp = _lf._expand_underdense_script(
            chapters=ch_sparse,
            budgets={1: {"target_words": 40, "target_turns": 3}},
            dialogue_cast={"A": {"name": "Vy"}, "B": {"name": "Huy"}},
            content_vibe="detective_mystery",
            topic_note="test",
            text_caller=lambda _p: fake_llm_resp,
        )
        self.assertTrue(ok_exp, "Should expand & trim instead of discarding verbose LLM expansion")
        exp_blks = out_exp[0]["narration_blocks"]
        self.assertGreaterEqual(len(exp_blks), 3)
        exp_words = sum(len(b["text"].split()) for b in exp_blks)
        self.assertLessEqual(exp_words, int(40 * 1.45), f"Trimmed word count too high: {exp_words}")

        # 2. _heal_script_silent_gaps fills an empty 30s chapter and re-spaces clustered ratios
        chapters_in = [
            {"index": 1, "narration_blocks": [
                {"speaker": "A", "offset_ratio": 0.05, "text": "Câu một"},
                {"speaker": "B", "offset_ratio": 0.08, "text": "Câu hai"},
                {"speaker": "A", "offset_ratio": 0.11, "text": "Câu ba"},
            ]},
            {"index": 2, "narration_blocks": []},
        ]
        plan_in = [
            {"index": 1, "start_sec": 0.0, "end_sec": 30.0},
            {"index": 2, "start_sec": 30.0, "end_sec": 60.0},
        ]
        ok_ag, out_ag = _lf._heal_script_silent_gaps(chapters_in, plan_in, {"A": {"name": "Vy"}, "B": {"name": "Huy"}})
        self.assertTrue(ok_ag)
        for ch, cp in zip(out_ag, plan_in):
            dur = cp["end_sec"] - cp["start_sec"]
            blks = ch["narration_blocks"]
            self.assertGreaterEqual(len(blks), 3)
            rs = [b["offset_ratio"] for b in blks]
            self.assertLess(rs[0] * dur, 6.0)
            self.assertLess((1.0 - rs[-1]) * dur, 9.5)
            for j in range(len(rs) - 1):
                self.assertLess((rs[j + 1] - rs[j]) * dur, 9.5)


    def test_privacy_segments_serialized_and_part_cleanup_safe(self) -> None:
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("_seg_privacy_active", lf_src)
        self.assertIn("if (_seg_privacy_active or max(target_w, target_h) >= 3000)", lf_src)
        # Ensure *.part.mkv cleanup happens after ThreadPoolExecutor exits and ignores OSError (WinError 32)
        idx_pool = lf_src.find("with _cf.ThreadPoolExecutor(max_workers=max_workers) as pool:")
        idx_cleanup = lf_src.find('for pf in seg_cache_dir.glob("*.part.mkv"):', idx_pool)
        self.assertGreater(idx_pool, 0)
        self.assertGreater(idx_cleanup, idx_pool)
        snippet = lf_src[idx_cleanup:idx_cleanup + 220]
        self.assertIn("except OSError:", snippet)


    def test_cut_one_seg_seg_active_roi_bound_in_enclosing_scope(self) -> None:
        import ast

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        tree = ast.parse(lf_src)
        cut_fn = next(
            (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_cut_one_seg"),
            None,
        )
        self.assertIsNotNone(cut_fn, "_cut_one_seg not found")
        assert cut_fn is not None
        direct_assigns = set()
        for stmt in cut_fn.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                direct_assigns.add(stmt.target.id)
            elif isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    if isinstance(t, ast.Name):
                        direct_assigns.add(t.id)
        self.assertIn("seg_active_roi", direct_assigns, "seg_active_roi must be bound directly in _cut_one_seg")
        try_fn = next(
            (n for n in cut_fn.body if isinstance(n, ast.FunctionDef) and n.name == "_try_cut_source"),
            None,
        )
        self.assertIsNotNone(try_fn, "_try_cut_source not found in _cut_one_seg")
        assert try_fn is not None
        has_nonlocal = any(
            isinstance(s, ast.Nonlocal) and "seg_active_roi" in s.names for s in ast.walk(try_fn)
        )
        self.assertTrue(has_nonlocal, "_try_cut_source must declare `nonlocal seg_active_roi`")


    def test_v97_real_female_models_scrfd_geometry_emoji_fallback_and_deep_blur(self) -> None:
        import numpy as np
        from unittest import mock
        import face_privacy as _fp
        import face_swap_3d as _fs3d

        root_dir = SCRIPTS_DIR.parent
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")

        new_models = ("virtual_girl_3d", "virtual_boy_3d")
        for mid in new_models:
            self.assertIn(mid, _fs3d.FACE_MODEL_CATALOG)
            self.assertIn(mid, _fp.VALID_FACE_MODELS)
            self.assertIn(mid, html_src)
            self.assertTrue((root_dir / "scripts" / "webapp" / "static" / "face_models" / f"{mid}.jpg").is_file())

        # Geometry validator rejects non-face (collapsed eyes / weird aspect / inverted mouth)
        valid_row = [100, 100, 100, 120, 130, 140, 170, 140, 150, 165, 132, 190, 168, 190, 0.90]
        self.assertTrue(_fp._is_valid_face_geometry(100, 100, 100, 120, valid_row))
        soup_row = [100, 100, 100, 100, 145, 150, 148, 150, 146, 152, 144, 153, 148, 153, 0.55]
        self.assertFalse(_fp._is_valid_face_geometry(100, 100, 100, 100, soup_row))
        tall_row = [100, 100, 30, 120, 108, 135, 122, 135, 115, 160, 108, 185, 122, 185, 0.80]
        self.assertFalse(_fp._is_valid_face_geometry(100, 100, 30, 120, tall_row))

        # Verify failed ai_face_3d falls back to smooth Gaussian blur (NOT emoji sticker) even when base style="emoji"
        dummy = np.zeros((160, 160, 3), dtype=np.uint8)
        with mock.patch.object(_fs3d, "swap_face_in_roi", return_value=False), \
             mock.patch.object(_fp, "_draw_emoji_in_box") as m_emoji:
            import cv2
            _fp._apply_roi_mask(
                cv2, dummy, [(30, 30, 110, 110, "cool", "ai_face_3d", "real_girl_korean")],
                style="emoji", frame_idx=0, fps=30.0, face_model="virtual_girl_3d",
            )
            self.assertEqual(m_emoji.call_count, 0, "Failed ai_face_3d must NOT flash an emoji sticker even when style='emoji'")

        # Deep frosted-glass pillarbox blur replaces weak boxblur=24:2
        self.assertIn("scale=320:-2,gblur=sigma=18", lf_src)
        self.assertNotIn("boxblur=24:2", lf_src)

    def test_v98_jp_kawaii_models_narration_boost_and_cover_lift(self) -> None:
        import face_privacy as _fp
        import face_swap_3d as _fs3d
        from narration_coverage import flexible_budget

        root_dir = SCRIPTS_DIR.parent
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        intro_src = (
            root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeMiHuBrandIntro.tsx"
        ).read_text(encoding="utf-8")

        for mid in ("jp_kawaii_doll", "jp_kawaii_peach", "jp_kawaii_chibi", "fb_avatar_girl", "real_girl_korean"):
            self.assertEqual(_fs3d.resolve_face_model_id(mid), "virtual_girl_3d")
        self.assertEqual(_fs3d.resolve_face_model_id("pixar_boy_prince"), "virtual_boy_3d")
        self.assertEqual(_fs3d.resolve_face_model_id("fb_avatar_boy"), "virtual_boy_3d")
        self.assertEqual(_fs3d.resolve_face_model_id("real_boy_korean"), "virtual_boy_3d")

        plan = {
            "target_duration_sec": 90.0,
            "main_window": [0.0, 90.0],
            "chapters": [
                {"index": 1, "start_sec": 0.0, "end_sec": 30.0},
                {"index": 2, "start_sec": 30.0, "end_sec": 60.0},
                {"index": 3, "start_sec": 60.0, "end_sec": 90.0},
            ],
        }
        b_nonstop = flexible_budget(plan, "nonstop", [], True, 4.65)
        total_voice = sum(v["target_voice_sec"] for v in b_nonstop.values())
        self.assertGreaterEqual(total_voice / 90.0, 0.78)
        self.assertLessEqual(total_voice / 90.0, 0.92)

        self.assertIn("bottom: isPortrait ? '18%' : '14%'", intro_src)
        self.assertIn('"ui_v": 6', lf_src)

    def test_v99_remotion_bgm_mp3_preserved_across_resync(self) -> None:
        from pathlib import Path
        from unittest import mock
        from pathlib import Path
        import tempfile
        import remotion_renderer as _rr

        rr_src = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        self.assertIn("sync_media_to_remotion_public(preserve_existing_bgm=True)", rr_src)
        self.assertEqual(rr_src.count("sync_media_to_remotion_public(preserve_existing_bgm=True)"), 2)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fake_bgm_dir = td_p / "bgm"
            fake_bgm_dir.mkdir()
            fake_mp3 = fake_bgm_dir / "cc0_test_comedy.mp3"
            fake_mp3.write_bytes(b"ID3" + b"\x00" * 64)
            fake_wav = fake_bgm_dir / "bgm_upbeat_tiktok.wav"
            fake_wav.write_bytes(b"RIFF" + b"\x00" * 64)
            fake_pub = td_p / "public"
            fake_ws = fake_pub / "workspace"
            fake_assets = td_p / "assets"
            fake_assets.mkdir()
            fake_clips = td_p / "clips"
            fake_clips.mkdir()
            fake_voice = td_p / "missing_voice.wav"
            fake_audio_root = td_p / "audio_root"
            fake_audio_root.mkdir()
            with mock.patch.object(_rr, "DIR_ASSETS_BGM", fake_bgm_dir), \
                 mock.patch.object(_rr, "DIR_ASSETS_AUDIO", fake_audio_root), \
                 mock.patch.object(_rr, "DIR_ASSETS", fake_assets), \
                 mock.patch.object(_rr, "DIR_REMOTION_PUBLIC", fake_pub), \
                 mock.patch.object(_rr, "DIR_REMOTION_WS", fake_ws), \
                 mock.patch.object(_rr, "DIR_CLIPS", fake_clips), \
                 mock.patch.object(_rr, "FILE_TTS_WAV", fake_voice), \
                 mock.patch.object(_rr, "ensure_royalty_free_bgm_library", return_value=[]):
                r1 = _rr.sync_media_to_remotion_public(bgm_track="cc0_test_comedy.mp3")
                self.assertEqual(r1["bgm"], "workspace/audio/bgm.mp3")
                self.assertTrue((fake_ws / "audio" / "bgm.mp3").is_file())
                r2 = _rr.sync_media_to_remotion_public(preserve_existing_bgm=True)
                self.assertEqual(r2["bgm"], "workspace/audio/bgm.mp3")
                self.assertTrue((fake_ws / "audio" / "bgm.mp3").is_file())
                self.assertFalse((fake_ws / "audio" / "bgm.wav").exists())

    def test_v100_short_voice_innovation_cast_preservation_and_dreamy_mask(self) -> None:
        import numpy as np
        import cv2
        import face_swap_3d as _fs3d
        import voice_engine as _ve

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        ve_src = (SCRIPTS_DIR / "voice_engine.py").read_text(encoding="utf-8")
        rr_src = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        hud_src = (
            SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeNeonCyberHud.tsx"
        ).read_text(encoding="utf-8")

        # 1. Pure untouched voice passthrough (no FFmpeg EQ/compressor/loudnorm) & original +2% Edge rate
        koc = next(p for p in _ve.FREE_VOICE_CATALOG if p["id"] == "edge_hoaimy_koc")
        self.assertEqual(koc["edge_rate"], "+2%")
        nm = next(p for p in _ve.FREE_VOICE_CATALOG if p["id"] == "edge_namminh_review")
        self.assertEqual(nm["edge_rate"], "+2%")
        self.assertIn("max(0.98, min(1.06", ve_src)
        self.assertIn("_link_or_copy(FILE_TTS_WAV, pub_voice)", rr_src)
        self.assertNotIn("loudnorm=I=-14", rr_src)
        self.assertNotIn("equalizer=f=220", rr_src)

        # 2. Short tiktok maps pov_comedy -> shop_truth_bomb (not learned_dna) & style_dna fallback builder handles it
        import webapp.app as _app
        import style_dna as _sd
        mapped = _app._short_workshop_vibe("brand_brief", "pov_comedy")
        self.assertEqual(mapped["id"], "shop_truth_bomb")
        sd_src = (SCRIPTS_DIR / "style_dna.py").read_text(encoding="utf-8")
        self.assertIn('"shop_truth_bomb": ("Bóc trần sự thật"', sd_src)
        self.assertIn('"shop_result_first": ("Kết quả trước tiên"', sd_src)
        self.assertNotIn('angles[vibe_meta["id"]]', sd_src)
        fb_truth = _sd.generate_three_script_options_fallback(
            brand_brief={"product_name": "Test Item", "category": "Dầu gội"},
            target_duration_sec=35.0,
            content_vibe="shop_truth_bomb",
        )
        self.assertEqual(len(fb_truth["options"]), 3)
        fb_first = _sd.generate_three_script_options_fallback(
            brand_brief={"product_name": "Test Item", "category": "Dầu gội"},
            target_duration_sec=35.0,
            content_vibe="shop_result_first",
        )
        self.assertEqual(len(fb_first["options"]), 3)

        # 3. Auto-hide resolved errors & cast preservation guard present in app.py
        self.assertIn('prev_e["attention_hidden"] = True', app_src)
        self.assertIn("[Bảo toàn cấu hình] Đã giữ lại", app_src)

        # 4. Dreamy beauty filter returns valid uint8 BGR of identical shape
        sample = np.full((128, 128, 3), 160, dtype=np.uint8)
        dreamy = _fs3d._apply_dreamy_doll_beauty(sample, cv2)
        self.assertEqual(dreamy.shape, sample.shape)
        self.assertEqual(dreamy.dtype, np.uint8)

        # 5. VlogAeNeonCyberHud clears subtitle band in 9:16 & ui_v bumped to 2
        self.assertIn("bottom: headBlocksTop ? 440 : 410", hud_src)
        self.assertIn('"ui_v": 2', lf_src)

    def test_v104_short_innovation_full_tech_parity_and_product_card(self) -> None:
        import remotion_renderer as _rr

        root_dir = SCRIPTS_DIR.parent
        inn_src = (
            root_dir / "remotion_studio" / "src" / "templates" / "innovation" / "InnovationComposition.tsx"
        ).read_text(encoding="utf-8")
        stk_src = (
            root_dir / "remotion_studio" / "src" / "components" / "ShortVideoStickers.tsx"
        ).read_text(encoding="utf-8")
        rr_src = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")

        # 1. InnovationComposition renders ProductProofCard, treats 'meme' as rich, and NO 3D badge (disabled in v105)
        self.assertIn("ProductProofCard", inn_src)
        self.assertNotIn("VlogAe3DPropBadge", inn_src)
        self.assertIn("props.stickerDensity === 'rich' || props.stickerDensity === 'meme'", inn_src)
        self.assertIn("light_leak_warm.mp4", inn_src)

        # 2. ShortVideoStickers gives 'meme' cap 7
        self.assertIn("props.stickerDensity === 'meme' ? 7", stk_src)

        # 3. _build_product_proof_card enables on brand_brief with "usps" only
        card = _rr._build_product_proof_card(
            {
                "brand": "HEAD & SHOULDERS",
                "product_line": "Xịt Dưỡng 5 Trong 1",
                "usps": "Kiềm dầu 72 giờ; Làm sạch gàu chuyên sâu",
            },
            is_story_or_vlog=False,
            total_duration=24.0,
            content_vibe="shop_truth_bomb",
        )
        self.assertTrue(card["enabled"])
        self.assertEqual(len(card["usps"]), 2)

        # 4. Auto SFX enabled for callouts + 3D pop SFX + Conversion AI Director prompt
        self.assertIn('sfx_level in ("balanced", "auto") and callout_sfx_pool', rr_src)
        self.assertIn("sfx_3d_pop_", rr_src)
        self.assertIn("proof_usps", app_src)
        self.assertIn("hook_badge_text", app_src)
        self.assertIn("1.1s-1.9s", app_src)

    def test_v105_short_ae_cutout_typo_cart_pointer_and_no_3d(self) -> None:
        import remotion_renderer as _rr

        root_dir = SCRIPTS_DIR.parent
        inn_src = (
            root_dir / "remotion_studio" / "src" / "templates" / "innovation" / "InnovationComposition.tsx"
        ).read_text(encoding="utf-8")
        types_src = (root_dir / "remotion_studio" / "src" / "types.ts").read_text(encoding="utf-8")
        rr_src = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")

        # 1. No Three.js 3D prop badge in InnovationComposition; default enable_3d_props=False everywhere
        self.assertNotIn("VlogAe3DPropBadge", inn_src)
        self.assertIn('ov.get("enable_3d_props", False)', rr_src)
        self.assertNotIn('"enable_3d_props": True', app_src)
        self.assertIn('"enable_3d_props": False', app_src)

        # 2. AE Cutouts + AutoSub Typo v2 wired across types, template, renderer
        self.assertIn("aeCutoutEvents", types_src)
        self.assertIn("aeTypoEvents", types_src)
        self.assertIn("VlogAeMagazineCover", inn_src)
        self.assertIn("VlogAeSplitCutout", inn_src)
        self.assertIn("VlogAeTypoKineticSub", inn_src)
        self.assertIn("decorated && !aeCutoutActive &&", inn_src)
        mag_src = (
            root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeMagazineCover.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("flexDirection: 'row'", mag_src)
        self.assertIn("def _build_short_ae_cutout_events(", rr_src)
        self.assertIn("def _build_short_ae_typo_events(", rr_src)

        # 3. Animated pointing Cart CTA with relative startFrame={0} inside Sequence
        self.assertIn("Chốt Đơn Giỏ Hàng Góc Trái", inn_src)
        self.assertIn('<SharedLottieSticker stem="1f6d2" size={64} startFrame={0} />', inn_src)
        self.assertIn('<SharedLottieSticker stem="1f447" size={54} startFrame={0} />', inn_src)

        # 4. AI Director sticker_moments prompt + resolver
        self.assertIn("sticker_moments", app_src)
        self.assertIn("sticker_moments", rr_src)
        self.assertEqual(
            _rr._resolve_short_director_sticker_src({"emoji": "🔥", "mood": "hot"}),
            "assets/animated_stickers/1f525.webp",
        )
        typo_evs = _rr._build_short_ae_typo_events(
            [{"word": "Tóc", "start": 10.5}, {"word": "mượt", "start": 10.8}, {"word": "rõ", "start": 11.1}, {"word": "rệt", "start": 11.4}],
            {"brand": "PANTENE", "product_line": "Miracles"},
            24.0,
            [{"atSec": 6.0, "durationSec": 2.0}, {"atSec": 14.8, "durationSec": 2.0}],
            proof_card={"enabled": True, "startSec": 8.6, "endSec": 11.8},
        )
        self.assertEqual(len(typo_evs), 2)
        for ev in typo_evs:
            # Must avoid AE cutout windows [5.65..8.35] and [14.45..17.15]
            st, en = ev["atSec"], ev["atSec"] + ev["durationSec"]
            self.assertTrue(en <= 6.0 or st >= 8.0)
            self.assertTrue(en <= 14.8 or st >= 16.8)

        # 5. Short 17.3s clip still gets AutoSub Typo v2 (mid_right fallback if crowded)
        short_typo_evs = _rr._build_short_ae_typo_events(
            [{"word": "Chất", "start": 6.8}, {"word": "kem", "start": 7.1}, {"word": "mịn", "start": 7.4}, {"word": "lắm", "start": 7.7}],
            {"brand": "PANTENE", "product_line": "Miracles"},
            17.3,
            [{"atSec": 4.4, "durationSec": 1.7}, {"atSec": 10.77, "durationSec": 1.7}],
            proof_card={"enabled": True, "startSec": 6.65, "endSec": 9.05},
        )
        self.assertGreaterEqual(len(short_typo_evs), 1)

    def test_v106_modern_frameless_short_ui_sticker_safe_and_25s_budget(self) -> None:
        root_dir = SCRIPTS_DIR.parent
        inn_src = (
            root_dir / "remotion_studio" / "src" / "templates" / "innovation" / "InnovationComposition.tsx"
        ).read_text(encoding="utf-8")
        card_src = (
            root_dir / "remotion_studio" / "src" / "components" / "ProductProofCard.tsx"
        ).read_text(encoding="utf-8")
        stk_src = (
            root_dir / "remotion_studio" / "src" / "components" / "ShortVideoStickers.tsx"
        ).read_text(encoding="utf-8")
        rr_src = (SCRIPTS_DIR / "remotion_renderer.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")

        # 1. Frameless modern hook, clean subtitles, TikTok-safe enlarged Cart CTA, prioritized AI callouts
        self.assertIn("const framelessHook = isKinetic || isKoc || isBeforeAfter;", inn_src)
        self.assertIn("variant={isFlashDeal ? 'accent_band' : 'clean_stroke'}", inn_src)
        self.assertIn("hasMidCallouts", inn_src)
        self.assertIn("proofCardActive", inn_src)
        self.assertIn("bottom: width > height ? '16%' : '16.5%'", inn_src)
        self.assertIn("Math.min(subtitleY, 0.65)", inn_src)
        self.assertIn("fontSize: width > height ? 30 : 36", inn_src)

        # 2. Compact frosted-glass ProductProofCard & sticker anti-collision
        self.assertIn("top: '9.5%'", card_src)
        self.assertIn("maxWidth: '58%'", card_src)
        self.assertIn("overlapsProofCard", stk_src)

        # 3. Valid VlogStickerOverlay motions (zero spring_peek / pop_bounce) & featurePill dedupe
        self.assertNotIn('"spring_peek"', rr_src)
        self.assertNotIn('"pop_bounce"', rr_src)
        self.assertIn('("bounce_pop", "stamp_slam", "drop_bounce")', rr_src)
        self.assertIn("# Deduplicate consecutive featurePill values", rr_src)

        # 4. Planner & AI Director prompts: no stale 3D Three.js pitch, fast-voice 25s budget, product-in-frame & AE cutout exclusion
        self.assertNotIn("ĐẠO DIỄN 3D/SFX", app_src)
        self.assertIn("eff_min_words", app_src)
        self.assertIn("int(target_dur * 4.4)", app_src)
        self.assertIn("LOẠI BỎ mọi cảnh máy quay lùi ra ghế sofa", app_src)
        self.assertIn("BẮT BUỘC NÉ 2 vùng AE Cutout cấm", app_src)

        # 5. Strip leaked markdown heading labels from scripts & no dangling AE headline truncation
        import style_dna as _sd
        import remotion_renderer as _rr
        cleaned_s = _sd._strip_script_md_headers("# Kịch bản hiển thị (Phương án đề xuất: opt3 - Vạch trần thật) Đừng vội mua nhé.")
        self.assertEqual(cleaned_s, "Đừng vội mua nhé.")
        self.assertEqual(_rr._short_ae_clean_headline("HẠT VÀNG TRÊN KEM", "HOT"), "HẠT VÀNG TRÊN KEM")
        self.assertEqual(_rr._short_ae_clean_headline("SOI KỸ HẠT VÀNG TRÊN BỀ MẶT", "HOT", max_len=18), "SOI KỸ HẠT VÀNG")

    def test_v107_studio_voice_enhancer_and_custom_apple_pwa_icon(self) -> None:
        import io
        import tempfile
        from pathlib import Path
        import numpy as np
        import soundfile as sf
        from PIL import Image
        from fastapi.testclient import TestClient
        import voice_studio_enhance as _vse

        # 1. Synthetic muffled 24kHz voice -> enhanced 48kHz studio voice without clipping
        sr = 24000
        t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        muffled = (
            0.22 * np.sin(2 * np.pi * 220 * t)
            + 0.16 * np.sin(2 * np.pi * 550 * t)
            + 0.12 * np.sin(2 * np.pi * 1650 * t)
            + 0.08 * np.sin(2 * np.pi * 2400 * t)
        ).astype(np.float32)
        with tempfile.TemporaryDirectory() as td:
            src_w = Path(td) / "in.wav"
            out_w = Path(td) / "out.wav"
            sf.write(str(src_w), muffled, sr)
            res = _vse.enhance_studio_voice(src_w, out_w)
            self.assertTrue(res["enhanced"])
            self.assertEqual(res["after"]["sr"], 48000)
            self.assertGreater(res["after"]["pres_pct"], res["before"]["pres_pct"] + 1.0)
            self.assertLessEqual(res["after"]["peak_dbfs"], -0.4)

        # 2. Custom Apple / PWA icon endpoint returns valid opaque 180x180 PNG + dynamic manifest & index.html
        client = TestClient(webapp_app.app)
        r_icon = client.get("/api/pwa/icon-180.png")
        self.assertEqual(r_icon.status_code, 200)
        self.assertEqual(r_icon.headers["content-type"], "image/png")
        with Image.open(io.BytesIO(r_icon.content)) as im:
            self.assertEqual(im.size, (180, 180))
            self.assertEqual(im.mode, "RGB")

        r_mf = client.get("/manifest.webmanifest")
        self.assertEqual(r_mf.status_code, 200)
        mf = r_mf.json()
        self.assertTrue(any("/api/pwa/icon-192.png" in ic["src"] for ic in mf.get("icons") or []))
        self.assertTrue(any("/api/pwa/icon-512.png" in ic["src"] for ic in mf.get("icons") or []))

        r_idx = client.get("/")
        self.assertEqual(r_idx.status_code, 200)
        self.assertIn('/api/pwa/icon-180.png?v=', r_idx.text)
        self.assertIn("cp-pwa-icon-preview", r_idx.text)
        self.assertIn("voice_studio_enhance", (SCRIPTS_DIR / "voice_engine.py").read_text(encoding="utf-8"))

    def test_v107_1_updater_never_rolls_back_local_ahead_commits(self) -> None:
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn("has_upd = bool(behind > 0 or needs_restart)", app_src)
        self.assertIn('"ahead_count": ahead', app_src)
        self.assertIn("if behind_cnt == 0 and ahead_cnt > 0:", app_src)
        self.assertIn("bỏ qua reset để không mất bản nâng cấp mới nhất", app_src)

    def test_v108_two_clean_models_side_profile_detect_and_longform_voice_lock(self) -> None:
        import face_privacy as _fp
        import face_swap_3d as _fs3d

        root_dir = SCRIPTS_DIR.parent
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        fs_src = (SCRIPTS_DIR / "face_swap_3d.py").read_text(encoding="utf-8")

        # 1. Exactly 2 clean stylized 3D virtual portraits on disk & in catalog (v113)
        disk_models = sorted(p.name for p in (root_dir / "scripts" / "webapp" / "static" / "face_models").glob("*.jpg"))
        self.assertEqual(disk_models, ["virtual_boy_3d.jpg", "virtual_girl_3d.jpg"])
        self.assertEqual(set(_fs3d.FACE_MODEL_CATALOG.keys()), {"virtual_girl_3d", "virtual_boy_3d"})
        self.assertEqual(set(_fp.VALID_FACE_MODELS), {"virtual_girl_3d", "virtual_boy_3d"})
        self.assertNotIn("jp_kawaii_chibi", html_src)
        self.assertNotIn("pixar_girl_sweet", html_src)
        self.assertNotIn("fb_avatar_girl", html_src)
        self.assertNotIn("fb_avatar_boy", html_src)
        self.assertNotIn("real_girl_korean", html_src)
        self.assertNotIn("real_boy_korean", html_src)

        # 2. High-confidence 3/4 side-profile geometry accepted, low-score soup bowl still rejected
        profile_row = [100, 100, 100, 120, 140, 140, 148, 140, 152, 165, 138, 190, 158, 190, 0.72]
        self.assertTrue(_fp._is_valid_face_geometry(100, 100, 100, 120, profile_row))
        soup_row = [100, 100, 100, 100, 145, 150, 148, 150, 146, 152, 144, 153, 148, 153, 0.45]
        self.assertFalse(_fp._is_valid_face_geometry(100, 100, 100, 100, soup_row))

        # 3. YuNet-first ROI landmarks with SCRFD fallback & side-profile yaw rejection + gated tilted recovery
        self.assertIn("_ensure_scrfd_kps_detector", fs_src)
        self.assertLess(fs_src.find("_YUNET_DET.detect(bgr_img)"), fs_src.find("scrfd.detect(bgr_img)"))
        self.assertIn("yaw_asym > 1.18", fs_src)
        fp_src = (SCRIPTS_DIR / "face_privacy.py").read_text(encoding="utf-8")
        self.assertIn("enable_tilt_recovery: bool = False", fp_src)
        self.assertIn("for angle in (-22.0, 22.0):", fp_src)

        # 4. Long-form voice consistency lock (no Edge->VieNeu/F5 mixing, tight pitch/rate, Studio Enhance)
        self.assertIn('if _eff_expr_mode == "vieneu" and not vieneu_unavailable and s_engine == "f5_tts":', lf_src)
        self.assertIn("KHÔNG tự chuyển sang F5-TTS/Piper", lf_src)
        self.assertIn('max(-2, min(2, pitch_delta)), "Hz", -2, 2', lf_src)
        self.assertIn("voice_studio_enhance", lf_src)

    def test_v109_fb_avatar_face_only_mask_and_strict_two_edge_voices(self) -> None:
        import face_swap_3d as _fs3d
        import voice_engine as _ve

        # 1. Restored inswapper_128 3D engine available & maps legacy ids cleanly to virtual_3d
        self.assertTrue(_fs3d.is_available())
        self.assertEqual(_fs3d.resolve_face_model_id("fb_avatar_girl"), "virtual_girl_3d")
        self.assertEqual(_fs3d.resolve_face_model_id("fb_avatar_boy"), "virtual_boy_3d")

        # 2. Voice catalog: restored user F5-TTS clones (no _orig_backup) + 2 clean Edge-TTS + 30 Gemini TTS voices
        cat = _ve.list_free_voice_catalog()
        edge_ids = [p["id"] for p in cat["presets"] if p["tts_engine"] == "edge_tts"]
        gemini_ids = [p["id"] for p in cat["presets"] if p["tts_engine"] == "gemini_tts"]
        f5_ids = [p["id"] for p in cat["presets"] if p["tts_engine"] == "f5_tts"]
        self.assertEqual(edge_ids, ["edge_hoaimy_koc", "edge_namminh_review"])
        self.assertEqual(len(gemini_ids), 30)
        self.assertTrue(all("_orig_backup" not in fid for fid in f5_ids))
        for legacy in ("gemini_kore_nu_lanh", "gemini_aoede_nu_diu", "gemini_leda_nu_hai", "gemini_zephyr_nu_sang",
                       "gemini_puck_nam_hai", "gemini_fenrir_nam_tram", "gemini_charon_nam_ke", "gemini_orus_nam_soi"):
            self.assertIn(legacy, gemini_ids)
        self.assertTrue(all(p["tts_engine"] in ("edge_tts", "gemini_tts", "f5_tts", "vieneu_preset", "vietvoice_tts") for p in cat["presets"]))
        self.assertEqual(_ve.resolve_voice_preset("gemini_puck_nam_hai")["id"], "gemini_puck_nam_hai")
        if f5_ids:
            self.assertEqual(_ve.resolve_voice_preset(f5_ids[0])["id"], f5_ids[0])
            self.assertEqual(_ve.resolve_voice_preset(f5_ids[0])["tts_engine"], "f5_tts")
        self.assertEqual(_ve.resolve_voice_preset("f5_namminh_local")["id"], "edge_namminh_review")
        self.assertEqual(_ve.resolve_voice_preset("edge_namminh_warm")["id"], "edge_namminh_review")
        self.assertEqual(_ve.resolve_voice_preset("f5_hoaimy_local")["id"], "edge_hoaimy_koc")
        self.assertEqual(_ve.resolve_voice_preset("piper_vais1000")["id"], "edge_hoaimy_koc")
        self.assertEqual(_ve.resolve_voice_preset("f5_profile:nonexistent_voice_xyz")["id"], "edge_hoaimy_koc")

        # 3. Per-scene Step 4 progress reporting (not every 10 scenes)
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("if done == total or done % 10 == 0:", app_src)

    def test_v110_obsidian_studio_ui_and_nanobana_assets(self) -> None:
        from PIL import Image

        root_dir = SCRIPTS_DIR.parent
        ui_dir = root_dir / "scripts" / "webapp" / "static" / "ui"
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        design_src = (root_dir / "DESIGN.md").read_text(encoding="utf-8")

        # 1. All 3 Nano Banana 3 studio assets exist and are valid images
        for fname in ("studio_mark.png", "studio_bg_ambient.jpg", "empty_studio_reel.png"):
            fp = ui_dir / fname
            self.assertTrue(fp.is_file(), fname)
            with Image.open(fp) as im:
                self.assertGreaterEqual(im.width, 512)
                self.assertGreaterEqual(im.height, 512)

        # 2. Obsidian Pro-Studio design system & asset references present in index.html and DESIGN.md
        for tok in (
            'id="v110-obsidian-studio"',
            "Plus Jakarta Sans",
            "JetBrains Mono",
            "/static/ui/studio_bg_ambient.jpg",
            "/static/ui/studio_mark.png",
            "/static/ui/empty_studio_reel.png",
            "max-h-[calc(100dvh-1rem)]",
        ):
            self.assertIn(tok, html_src)
        self.assertIn("Obsidian Pro-Studio", design_src)

        # 3. Pillow RGBA shadow compositing fix in _render_pwa_icon_png
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn("rgba_im.alpha_composite(shadow_layer)", app_src)

    def test_v112_longform_disables_3d_props_by_default(self) -> None:
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('_enable_3d_props = bool((vd or {}).get("enable_3d_props", False))', lf_src)
        self.assertIn("if _enable_3d_props and _want_mid_ae and total_dur >= 24.0:", lf_src)

    def test_v113_virtual_3d_character_shader_and_no_ae_photocard_overlap(self) -> None:
        import cv2
        import numpy as np
        import face_swap_3d as _fs3d

        sample = np.full((128, 128, 3), 155, dtype=np.uint8)
        shaded = _fs3d._apply_virtual_character_shader(sample, cv2)
        self.assertEqual(shaded.shape, sample.shape)
        self.assertEqual(shaded.dtype, np.uint8)
        # Ensure skin-only porcelain shader keeps valid uint8 shape & lifts brightness cleanly
        self.assertIn("eye_protect", (SCRIPTS_DIR / "face_swap_3d.py").read_text(encoding="utf-8"))
        self.assertGreater(float(shaded.mean()), float(sample.mean()))

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('_ae_blocked: list[tuple[float, float]] = [(a - 0.30, b + 0.30) for a, b in (locals().get("_pc_reserved") or [])]', lf_src)

        pop_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog" / "VlogSubjectPopout.tsx").read_text(encoding="utf-8")
        ff_src = (SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeFilmFreeze.tsx").read_text(encoding="utf-8")
        self.assertIn("bottom: isLandscape ? '11%' : '27%'", pop_src)
        self.assertIn("bottom: isLandscape ? '14%' : '27%'", ff_src)
        self.assertIn('"ui_v": 11', lf_src)
        self.assertIn('"ui_v": 4', lf_src)

    def test_v113_1_edge_tts_wav_cache_hit_and_ipv4_hardening(self) -> None:
        from pathlib import Path
        import tempfile
        from unittest import mock
        import longform_vlog as _lf

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "edge_cache"
            cache_dir.mkdir()
            out_wav = td_p / "out.wav"
            with mock.patch.object(_lf, "_EDGE_TTS_CACHE_DIR", cache_dir):
                cached_p = _lf._edge_tts_cache_path("Xin chào Trà Vinh", "vi-VN-HoaiMyNeural", "+2%", "+0Hz")
                cached_p.write_bytes(b"RIFF" + b"\x00" * 1600)
                with mock.patch("edge_tts.Communicate", side_effect=AssertionError("Must not call network on cache hit")):
                    ok = _lf._synth_edge_tts_wav("Xin chào Trà Vinh", out_wav, "vi-VN-HoaiMyNeural", "+2%", "+0Hz", retries=1)
                self.assertTrue(ok)
                self.assertTrue(out_wav.exists())
                self.assertEqual(out_wav.read_bytes(), cached_p.read_bytes())

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("aiohttp.TCPConnector(family=socket.AF_INET)", lf_src)
        self.assertIn("await conn.close()", lf_src)
        self.assertIn("max_retries", lf_src)
        self.assertIn("retry_delay", lf_src)

    def test_v114_gemini_tts_only_isolation_pcm_wav_and_api_config(self) -> None:
        import base64
        import json
        from pathlib import Path
        import tempfile
        from unittest import mock
        import wave
        from fastapi.testclient import TestClient
        import httpx
        import webapp.app as _app
        import voice_engine as _ve

        # 1. Isolation: get_gemini_tts_config ignores gemini_api_key
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "config.json"
            cfg_p.write_text(json.dumps({"gemini_api_key": "MAIN_KEY_SHOULD_BE_IGNORED"}), encoding="utf-8")
            with mock.patch.dict("os.environ", {"GEMINI_TTS_API_KEY": ""}, clear=False):
                g_cfg = _ve.get_gemini_tts_config(cfg_p)
            self.assertFalse(g_cfg["ready"])
            self.assertEqual(g_cfg["api_key"], "")

            cfg_p.write_text(json.dumps({"gemini_api_key": "MAIN_KEY", "gemini_tts_api_key": "TTS_ONLY_KEY", "gemini_tts_model": "gemini-3.8-flash-lite-tts"}), encoding="utf-8")
            g_cfg2 = _ve.get_gemini_tts_config(cfg_p)
            self.assertTrue(g_cfg2["ready"])
            self.assertEqual(g_cfg2["api_key"], "TTS_ONLY_KEY")
            self.assertEqual(g_cfg2["model"], "gemini-3.8-flash-lite-tts")

            cfg_p.write_text(json.dumps({"gemini_tts_api_key": "TTS_ONLY_KEY", "gemini_tts_model": "gemini-2.5-flash-preview-tts"}), encoding="utf-8")
            g_cfg3 = _ve.get_gemini_tts_config(cfg_p)
            self.assertEqual(g_cfg3["model"], "gemini-2.5-flash-preview-tts")
            self.assertTrue(_ve.is_valid_gemini_tts_model("gemini-3.8-flash-tts"))
            self.assertTrue(_ve.is_valid_gemini_tts_model("gemini-2.5-pro-preview-tts"))
            self.assertFalse(_ve.is_valid_gemini_tts_model("gemini-2.5-flash"))
            self.assertFalse(_ve.is_valid_gemini_tts_model("../evil-tts"))

        # 2. PCM L16 decode + cache hit without second HTTP call
        pcm = (b"\x00\x01" * 2400)  # 0.1s mono 16-bit @24kHz
        fake_resp = mock.Mock(status_code=200)
        fake_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode("ascii")}}]}}]
        }
        calls = []

        class _FakeClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def post(self, url, headers=None, json=None):
                calls.append((url, headers, json))
                return fake_resp

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gcache"
            out1 = td_p / "one.wav"
            out2 = td_p / "two.wav"
            with mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir), mock.patch.object(httpx, "Client", _FakeClient):
                ok1 = _ve.synth_gemini_tts_wav("Xin chào", out1, voice_name="Kore", api_key="DUMMY_TTS_KEY", retries=1)
                ok2 = _ve.synth_gemini_tts_wav("Xin chào", out2, voice_name="Kore", api_key="DUMMY_TTS_KEY", retries=1)
            self.assertTrue(ok1)
            self.assertTrue(ok2)
            self.assertEqual(len(calls), 1)
            self.assertNotIn("DUMMY_TTS_KEY", calls[0][0])
            self.assertEqual(calls[0][1].get("x-goog-api-key"), "DUMMY_TTS_KEY")
            self.assertEqual(calls[0][2]["contents"][0]["parts"][0]["text"], "Xin chào")
            sm = calls[0][2]["contents"][0]["parts"][0].get("speechMetadata") or {}
            self.assertIn("Southern Vietnamese", sm.get("style", ""))
            self.assertIn("Saigon", sm.get("style", ""))
            with wave.open(str(out1), "rb") as wf:
                self.assertEqual(wf.getframerate(), 24000)
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getnframes(), 2400)

        # 2b. HTTP 429 on gemini-3.8-flash-tts fails over automatically to gemini-3.8-flash-lite-tts (same voiceName)
        fo_calls = []
        resp_429 = mock.Mock(status_code=429, headers={})
        resp_429.json.return_value = {"error": {"message": "Quota exceeded"}}
        class _FakeFailoverClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def post(self, url, headers=None, json=None):
                part0 = json["contents"][0]["parts"][0]
                fo_calls.append((url, json["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "speechMetadata" in part0))
                if "gemini-3.8-flash-tts:" in url:
                    return resp_429
                return fake_resp
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_fo = td_p / "fo.wav"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", td_p / "gcache_fo"),
                mock.patch.object(_ve, "_GEMINI_TTS_MIN_GAP_SEC", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(httpx, "Client", _FakeFailoverClient),
            ):
                ok_fo = _ve.synth_gemini_tts_wav("Xin chào failover", out_fo, voice_name="Puck", api_key="DUMMY_TTS_KEY", model="gemini-3.8-flash-tts", retries=1)
            self.assertTrue(ok_fo)
            self.assertEqual(len(fo_calls), 2)
            self.assertIn("gemini-3.8-flash-tts:", fo_calls[0][0])
            self.assertTrue(fo_calls[0][2])
            self.assertIn("gemini-3.8-flash-lite-tts:", fo_calls[1][0])
            self.assertTrue(fo_calls[1][2])
            self.assertEqual(fo_calls[0][1], "Puck")
            self.assertEqual(fo_calls[1][1], "Puck")

        # 2c. RPD cooldown skips exhausted model immediately on subsequent call & uses English instruction
        rpd_calls = []
        resp_rpd = mock.Mock(status_code=429, headers={})
        resp_rpd.json.return_value = {
            "error": {
                "message": "PerDay limit exceeded",
                "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}, {"retryDelay": "900s"}],
            }
        }
        class _FakeRpdClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def post(self, url, headers=None, json=None):
                rpd_calls.append((url, json["contents"][0]["parts"][0]["text"]))
                if "gemini-3.8-flash-tts:" in url:
                    return resp_rpd
                return fake_resp
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", td_p / "gcache_rpd"),
                mock.patch.object(_ve, "_GEMINI_TTS_MIN_GAP_SEC", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", {}),
                mock.patch.object(httpx, "Client", _FakeRpdClient),
            ):
                self.assertTrue(_ve.synth_gemini_tts_wav("Câu 1", td_p / "r1.wav", voice_name="Kore", api_key="DUMMY", model="gemini-3.8-flash-tts", retries=1))
                self.assertTrue(_ve.synth_gemini_tts_wav("Câu 2", td_p / "r2.wav", voice_name="Kore", api_key="DUMMY", model="gemini-3.8-flash-tts", retries=1))
        self.assertIn("gemini-3.8-flash-tts:", rpd_calls[0][0])
        self.assertIn("gemini-3.8-flash-lite-tts:", rpd_calls[1][0])
        self.assertIn("gemini-3.8-flash-lite-tts:", rpd_calls[2][0])  # skipped cooled-down 3.8-flash-tts!
        self.assertEqual(rpd_calls[0][1], "Câu 1")

        # 2d. Duration sanity guard rejects prompt-leaked 14s WAV for a 2-word line and never caches it
        long_pcm = (b"\x00\x01" * (24000 * 14))
        resp_long = mock.Mock(status_code=200)
        resp_long.json.return_value = {
            "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(long_pcm).decode("ascii")}}]}}]
        }
        class _FakeLongClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def post(self, url, headers=None, json=None):
                return resp_long
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            gcache_l = td_p / "gcache_long"
            out_l = td_p / "long.wav"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", gcache_l),
                mock.patch.object(_ve, "_GEMINI_TTS_MIN_GAP_SEC", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", {}),
                mock.patch.object(httpx, "Client", _FakeLongClient),
            ):
                ok_l = _ve.synth_gemini_tts_wav("Xin chào", out_l, voice_name="Kore", api_key="DUMMY", retries=1)
            self.assertFalse(ok_l)
            self.assertFalse(out_l.exists())
            self.assertEqual(list(gcache_l.glob("*.wav")) if gcache_l.exists() else [], [])

        # 3. API config isolation & masking (does not overwrite main gemini_api_key or ai_provider)
        fake_store = {
            "cobalt_url": "https://api.cobalt.tools/",
            "gemini_api_key": "",
            "gemini_model": "gemini-2.5-flash",
            "gemini_effort": "medium",
            "gemini_tts_api_key": "",
            "gemini_tts_model": "gemini-3.8-flash-tts",
            "ai_provider": "agy",
            "ai_provider_fallback": False,
            "codex_model": "",
            "codex_effort": "",
            "agy_model": "gemini-4-hydrogen-medium",
            "agy_effort": "medium",
        }
        def _fake_load():
            return dict(fake_store)
        def _fake_save(updates):
            fake_store.update(updates)
        with mock.patch.object(_app, "load_config", _fake_load), mock.patch.object(_app, "save_config", _fake_save):
            client = TestClient(_app.app)
            r = client.post("/api/config", json={"gemini_tts_api_key": "AIzaSyTEST1234567890", "gemini_tts_model": "gemini-3.8-flash-tts"})
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertTrue(body["gemini_tts_api_key_set"])
            self.assertIn("...", body["gemini_tts_api_key_masked"])
            self.assertNotIn("AIzaSyTEST1234567890", json.dumps(body))
            self.assertFalse(body["gemini_api_key_set"])
            self.assertEqual(body["ai_provider"], "agy")
            g = client.get("/api/config").json()
            self.assertTrue(g["gemini_tts_api_key_set"])
            self.assertFalse(g["gemini_api_key_set"])

        # 3b. Dynamic model list endpoint (/api/ai/gemini-tts-models)
        fake_models_resp = mock.Mock(status_code=200)
        fake_models_resp.json.return_value = {
            "models": [
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-pro-preview-tts", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash-lite-tts", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash-tts", "supportedGenerationMethods": ["generateContent"]},
            ]
        }
        class _FakeGetClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def get(self, url, headers=None):
                return fake_models_resp
        with mock.patch.object(httpx, "Client", _FakeGetClient), mock.patch.object(_app, "load_config", _fake_load):
            listed = _ve.list_gemini_tts_models(api_key="DUMMY_TTS_KEY")
            self.assertEqual([m["id"] for m in listed], ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-pro-preview-tts"])
            client = TestClient(_app.app)
            mr = client.post("/api/ai/gemini-tts-models", json={"api_key": "DUMMY_TTS_KEY"})
            self.assertEqual(mr.status_code, 200)
            self.assertEqual(mr.json()["count"], 3)

        # 4. UI inputs exist in index.html
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        for tok in ("ai-gemini-tts-settings", "ai-gemini-tts-key", "ai-gemini-tts-model", "btn-test-gemini-tts", "btn-load-gemini-tts-models", "loadGeminiTtsModels", "testGeminiTtsConnection", "clearGeminiTtsKey"):
            self.assertIn(tok, html_src)

    def test_v116_v117_30_voices_accent_preview_and_reaction_sticker_picker(self) -> None:
        from unittest import mock
        from pathlib import Path
        import tempfile
        import wave
        from fastapi.testclient import TestClient
        import voice_engine as _ve
        import longform_vlog as _lf
        import webapp.app as _app
        from mcp_server import catalog as _cat, managed as _mg

        # 1. All 30 Gemini voices split into 14 female + 16 male (Gacrux=female, Sadachbia=male) & accent style mapping
        cat = _ve.list_free_voice_catalog()
        g_voices = [p for p in cat["presets"] if p["tts_engine"] == "gemini_tts"]
        self.assertEqual(len(g_voices), 30)
        self.assertEqual(sum(1 for p in g_voices if p["gender"] == "female"), 14)
        self.assertEqual(sum(1 for p in g_voices if p["gender"] == "male"), 16)
        gacrux = next(p for p in g_voices if p["gemini_voice"] == "Gacrux")
        self.assertEqual(gacrux["gender"], "female")
        self.assertEqual(gacrux["edge_voice"], "vi-VN-HoaiMyNeural")
        self.assertEqual(len({p["gemini_voice"] for p in g_voices}), 30)
        self.assertIn("Northern Vietnamese", _ve._build_gemini_tts_style("Sharp pace", accent="north"))
        self.assertIn("Central Vietnamese", _ve._build_gemini_tts_style("Warm pace", accent="central"))
        self.assertIn("Southern Vietnamese", _ve._build_gemini_tts_style("Warm pace", accent="south"))
        self.assertNotIn("Southern Vietnamese", _ve._build_gemini_tts_style("Warm pace", accent="neutral"))
        self.assertIn("MALE", _ve._build_gemini_tts_style("Witty banter", accent="south", gender="male"))
        self.assertIn("FEMALE", _ve._build_gemini_tts_style("Warm chat", accent="south", gender="female"))
        self.assertIn("never Northern Hanoi accent", _ve._build_gemini_tts_style("Witty banter", accent="south", gender="male"))

        # 2. MCP catalog/managed + _req_for_project lifecycle for voice_accent & reaction_sticker_files
        self.assertEqual(_mg.ENUMS.get("voice_accent"), ["south", "north", "central", "neutral"])
        self.assertIn("voice_accent", _cat.SAFE)
        self.assertIn("reaction_sticker_files", _cat.SAFE)
        self.assertIn("voice_accent", _app.PIPELINE_DEFAULT_KEYS)
        self.assertIn("reaction_sticker_files", _app.PIPELINE_DEFAULT_KEYS)
        req = _app.OneClickPipelineReq(
            project_id="proj_a",
            pipeline_category="long_vlog",
            voice_accent="south",
            reaction_sticker_files=["st_1.png"],
            project_configs={"proj_a": {"voice_accent": "north", "reaction_sticker_files": ["pick_a.png", "../evil.png", "pick_b.png"]}},
        )
        out = _app._req_for_project(req, "proj_a", True)
        self.assertEqual(out.voice_accent, "north")
        self.assertEqual(out.reaction_sticker_files, ["pick_a.png", "pick_b.png"])

        # 3. End-to-end reaction_library(..., selected_files=...) -> _context_cues()
        inv = [
            {"id": "custom:a.png", "filename": "a.png", "kind": "diecut", "url": "/x/a.png", "reaction": {"enabled": False, "triggers": "", "role": "reaction"}},
            {"id": "custom:b.png", "filename": "b.png", "kind": "diecut", "url": "/x/b.png", "reaction": {"enabled": True, "triggers": "vui", "role": "reaction"}},
        ]
        sel_lib = _lf.reaction_library("auto", sticker_inventory=inv, selected_files=["a.png"])
        self.assertEqual([x["filename"] for x in sel_lib], ["a.png"])
        self.assertTrue(sel_lib[0]["reaction"]["enabled"])
        self.assertTrue(str(sel_lib[0]["reaction"]["triggers"]).strip())
        cues = _lf._context_cues(
            [], {"chapter_title": "Đi chơi", "chapter_subtitle": "", "narration_blocks": []},
            0.0, 40.0, "rich",
            [(10.0, 12.0, "trời ơi vui quá trời luôn"), (24.0, 26.0, "ủa đỉnh quá đi")],
            sel_lib, [], {}, "pov_comedy",
        )
        self.assertTrue(isinstance(cues, list))

        # 4. /api/voice/preview returns 200 audio/wav for Gemini TTS (mocked)
        def _fake_synth(text, out_wav, **kw):
            with wave.open(str(out_wav), "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000)
                wf.writeframes(b"\x00\x01" * 2400)
            return kw.get("accent") == "central"

        with (
            tempfile.TemporaryDirectory() as _ptd,
            mock.patch.object(_ve, "VOICE_PREVIEWS_DIR", Path(_ptd) / "voice_previews"),
            mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
            mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_synth),
        ):
            client = TestClient(_app.app)
            r = client.get("/api/voice/preview?voice_preset=gemini_sulafat_nu_am&accent=central")
            self.assertEqual(r.status_code, 200)
            self.assertIn("audio/mpeg", r.headers.get("content-type", ""))
            self.assertGreater(len(r.content), 1000)

        # 5. UI tokens exist in index.html
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        for tok in ("auto-voice-accent", "auto-secondary-voice-accent", "data-guest-accent", "AUTO_MODAL_PER_PROJECT_DRAFT_SKIP", "auto-reaction-sticker-picker", "auto-reaction-sticker-grid", "syncReactionStickerPickerUi", "toggleReactionStickerFile", "/api/voice/preview"):
            self.assertIn(tok, html_src)

    def test_v116_2_per_speaker_accent_and_31_failover(self):
        import base64
        from pathlib import Path
        import tempfile
        from unittest import mock
        import wave
        import voice_engine as _ve
        import webapp.app as _app
        from mcp_server import catalog as _cat, managed as _mg

        # Failover & allowed models strictly lock to Gemini 3.8 family (no 2.5 or 3.1 preview)
        self.assertNotIn("gemini-2.5-flash-preview-tts", _ve._GEMINI_TTS_FAILOVER_MODELS)
        self.assertNotIn("gemini-3.1-flash-tts-preview", _ve._GEMINI_TTS_FAILOVER_MODELS)
        self.assertNotIn("gemini-3.1-flash-tts-preview", _ve.GEMINI_TTS_ALLOWED_MODELS)
        self.assertEqual(_ve._GEMINI_TTS_FAILOVER_MODELS, ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"))

        # Bracket tag maps regional accent + gender cleanly
        tag_s_m = _ve._build_gemini_tts_bracket_tag("south", "male")
        self.assertIn("Southern Vietnamese Saigon accent", tag_s_m)
        self.assertIn("masculine male voice", tag_s_m)
        self.assertTrue(tag_s_m.startswith("[") and tag_s_m.endswith("]"))
        self.assertIn("Northern Vietnamese Hanoi accent", _ve._build_gemini_tts_bracket_tag("north", "female"))
        self.assertIn("feminine female voice", _ve._build_gemini_tts_bracket_tag("north", "female"))

        # Payload check: 3.8 uses speechMetadata.style + pure text; 3.1 prepends [bracket tag] + no speechMetadata
        captured_calls = []

        class _FakeResp:
            status_code = 200
            headers = {}

            def json(self):
                pcm = base64.b64encode(b"\x00\x01" * 12000).decode("ascii")
                return {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": pcm}}]}}]}

        class _FakeClient:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, headers=None, json=None):
                captured_calls.append((url, json))
                return _FakeResp()

        import httpx as _httpx
        with tempfile.TemporaryDirectory() as td:
            out_wav = Path(td) / "probe.wav"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", Path(td) / "cache"),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", {}),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(_httpx, "Client", _FakeClient),
            ):
                ok_38 = _ve.synth_gemini_tts_wav(
                    "Xin chào Sài Gòn", out_wav, voice_name="Puck",
                    accent="south", gender="male", api_key="DUMMY", model="gemini-3.8-flash-tts", retries=1,
                )
                self.assertTrue(ok_38)
                url_38, body_38 = captured_calls[-1]
                self.assertIn("gemini-3.8-flash-tts", url_38)
                part_38 = body_38["contents"][0]["parts"][0]
                self.assertEqual(part_38["text"], "Xin chào Sài Gòn")
                self.assertIn("speechMetadata", part_38)
                self.assertIn("Southern Vietnamese", part_38["speechMetadata"]["style"])

                ok_31 = _ve.synth_gemini_tts_wav(
                    "Xin chào Sài Gòn nhé", out_wav, voice_name="Puck",
                    accent="south", gender="male", api_key="DUMMY", model="gemini-3.1-flash-tts-preview", retries=1,
                )
                self.assertTrue(ok_31)
                url_31, body_31 = captured_calls[-1]
                self.assertIn("gemini-3.1-flash-tts-preview", url_31)
                part_31 = body_31["contents"][0]["parts"][0]
                self.assertNotIn("speechMetadata", part_31)
                self.assertTrue(part_31["text"].startswith("[Authentic Southern Vietnamese Saigon accent, masculine male voice] "))
                self.assertTrue(part_31["text"].endswith("Xin chào Sài Gòn nhé"))

        # Schema & MCP & _req_for_project lifecycle for secondary_voice_accent + dialogue_guests[i].voice_accent
        self.assertIn("secondary_voice_accent", _cat.SAFE)
        self.assertEqual(_mg.ENUMS.get("secondary_voice_accent"), ["", "south", "north", "central", "neutral"])
        self.assertIn("voice_accent", _mg.GUEST_PROPERTIES)
        self.assertIn("secondary_voice_accent", _app.PIPELINE_DEFAULT_KEYS)

        req = _app.OneClickPipelineReq(
            project_id="proj_b",
            pipeline_category="long_vlog",
            voice_accent="south",
            secondary_voice_accent="",
            dialogue_guests=[{"name": "Khách C", "voice_preset": "gemini_charon_nam_ke", "voice_accent": "north"}],
            project_configs={
                "proj_b": {
                    "voice_accent": "south",
                    "secondary_voice_accent": "central",
                    "dialogue_guests": [{"name": "Khách C", "voice_preset": "gemini_charon_nam_ke", "voice_accent": "north"}],
                }
            },
        )
        out = _app._req_for_project(req, "proj_b", True)
        self.assertEqual(out.secondary_voice_accent, "central")
        self.assertEqual(out.dialogue_guests[0].voice_accent, "north")

    def test_v117_1_gemini_batch_by_speaker_and_block_fallback(self):
        from pathlib import Path
        import tempfile
        from unittest import mock
        import numpy as np
        import soundfile as sf
        import voice_engine as _ve
        import longform_vlog as _lf

        # 1. Tier-1 rate gap tightened
        self.assertLessEqual(_ve._GEMINI_TTS_MIN_GAP_SEC, 2.0)

        sr = 24000

        def _make_speech(dur_sec: float, freq: float = 220.0) -> np.ndarray:
            t = np.linspace(0.0, dur_sec, int(sr * dur_sec), endpoint=False, dtype=np.float32)
            return 0.25 * np.sin(2.0 * np.pi * freq * t)

        def _make_batch_wav(texts: list[str], pause_sec: float = 0.8) -> np.ndarray:
            parts = []
            for idx, txt in enumerate(texts):
                if idx > 0 and pause_sec > 0:
                    parts.append(np.zeros(int(sr * pause_sec), dtype=np.float32))
                dur = max(1.0, len(txt.split()) / 4.2)
                parts.append(_make_speech(dur, 200.0 + idx * 15.0))
            return np.concatenate(parts)

        # 2. DP silence splitter succeeds on 6 clear blocks and rejects unpaused merged audio
        sample_texts = [
            f"Câu thứ {i} kể chuyện vui cuối năm. Mọi người cười quá trời luôn nha."
            for i in range(1, 7)
        ]
        good_pcm = _make_batch_wav(sample_texts, pause_sec=0.85)
        slices = _lf._split_batch_pcm_by_silence(good_pcm, sr, sample_texts)
        self.assertIsNotNone(slices)
        self.assertEqual(len(slices), 6)
        for sl, txt in zip(slices, sample_texts):
            self.assertGreater(len(sl) / float(sr), len(txt.split()) / 9.5)

        merged_pcm = _make_batch_wav(sample_texts, pause_sec=0.0)
        self.assertIsNone(_lf._split_batch_pcm_by_silence(merged_pcm, sr, sample_texts))

        # 3. End-to-end build_longform_voice_and_srt: 6 A blocks + 4 B blocks (20 sentences) -> ONLY 2 API calls!
        ch_script = {
            "video_title": "Test Batch TTS",
            "chapters": [
                {
                    "index": 1,
                    "chapter_title": "Chương 1",
                    "narration_blocks": [
                        {"speaker": "A" if i % 2 == 0 else "B", "text": f"Lượt thoại số {i} rất là vui. Cả nhóm cười xỉu luôn trời ơi."}
                        for i in range(1, 11)
                        if i <= 10
                    ],
                }
            ],
        }
        # Rebalance to 6 A (excited) + 4 B (chill) = 10 multi-sentence blocks (20 sentences total)
        ch_script["chapters"][0]["narration_blocks"] = (
            [{"speaker": "A", "emotion": "excited", "text": f"Lượt A số {i} rất vui nha bạn. Cả hội kéo nhau đi chơi hết."} for i in range(1, 7)]
            + [{"speaker": "B", "emotion": "chill", "text": f"Lượt B số {i} cũng vui quá trời. Kéo nhau ăn uống quên lối về."} for i in range(1, 5)]
        )
        plan = {
            "target_duration_sec": 80.0,
            "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 80.0, "title": "Chương 1", "shots": []}],
        }

        calls: list[dict] = []

        def _fake_synth_clean(text, out_wav, **kw):
            calls.append({"text": text, "voice": kw.get("voice_name"), "is_batch": "\n\n" in text})
            parts_t = text.split("\n\n")
            wav_arr = _make_batch_wav(parts_t, pause_sec=0.9)
            sf.write(str(out_wav), wav_arr, sr, subtype="PCM_16")
            return True

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gcache"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_synth_clean),
                mock.patch.object(_ve, "load_whisper", side_effect=RuntimeError("skip whisper in unit test")),
            ):
                res = _lf.build_longform_voice_and_srt(
                    chapter_script=ch_script,
                    plan=plan,
                    out_wav_path=td_p / "out.wav",
                    out_srt_path=td_p / "out.srt",
                    voice_preset="gemini_leda_nu_hai",
                    secondary_voice_preset="gemini_puck_nam_hai",
                    dual_voice_mode="dialogue",
                    sfx_level="off",
                )
            self.assertEqual(len(calls), 2, f"Expected 2 batch calls (1 per speaker), got {len(calls)}: {calls}")
            self.assertTrue(all(c["is_batch"] for c in calls))
            self.assertEqual(len(list(cache_dir.glob("*.wav"))), 10)
            self.assertTrue((td_p / "out.wav").exists())
            self.assertTrue((td_p / "out.srt").exists())
            self.assertEqual((res.get("narration_coverage") or {}).get("voice_engine_counts", {}).get("gemini"), 10)

        # 4. Fallback check: if batch returns unsplit merged audio -> falls back to Option A (10 block calls, NOT 20 sentence calls!)
        fb_calls: list[dict] = []

        def _fake_synth_merged(text, out_wav, **kw):
            is_b = "\n\n" in text
            fb_calls.append({"is_batch": is_b, "text": text})
            parts_t = text.split("\n\n") if is_b else [text]
            wav_arr = _make_batch_wav(parts_t, pause_sec=0.0)
            sf.write(str(out_wav), wav_arr, sr, subtype="PCM_16")
            return True

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gcache2"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_synth_merged),
                mock.patch.object(_ve, "load_whisper", side_effect=RuntimeError("skip whisper in unit test")),
            ):
                _lf.build_longform_voice_and_srt(
                    chapter_script=ch_script,
                    plan=plan,
                    out_wav_path=td_p / "out2.wav",
                    out_srt_path=td_p / "out2.srt",
                    voice_preset="gemini_leda_nu_hai",
                    secondary_voice_preset="gemini_puck_nam_hai",
                    dual_voice_mode="dialogue",
                    sfx_level="off",
                )
            batch_cnt = sum(1 for c in fb_calls if c["is_batch"])
            blk_cnt = sum(1 for c in fb_calls if not c["is_batch"])
            self.assertEqual(batch_cnt, 2)
            self.assertEqual(blk_cnt, 10)  # Option A: 1 call per block, NOT 20 per sentence!

    def test_v117_3_strict_rpd_cooldown_nonstop_density_and_fallback_badge(self):
        from pathlib import Path
        import tempfile
        from unittest import mock
        import httpx
        import voice_engine as _ve

        class _RpmResp:
            status_code = 429
            headers = {}

            def json(self):
                return {
                    "error": {
                        "message": "Rate limit exceeded. See docs for PerDay vs RPM.",
                        "details": [
                            {
                                "violations": [
                                    {
                                        "quotaId": "GenerateRequestsPerMinutePerProjectPerModel",
                                        "quotaMetric": "generativelanguage.googleapis.com/generate_requests_per_minute",
                                    }
                                ]
                            },
                            {"retryDelay": "22s"},
                        ],
                    }
                }

        class _RpdResp:
            status_code = 429
            headers = {}

            def json(self):
                return {
                    "error": {
                        "details": [
                            {
                                "violations": [
                                    {
                                        "quotaId": "GenerateRequestsPerDayPerProjectPerModel",
                                        "quotaMetric": "generativelanguage.googleapis.com/generate_requests_per_model_per_day",
                                    }
                                ]
                            },
                            {"retryDelay": "30000s"},
                        ]
                    }
                }

        # 1. RPM 429 mentioning "PerDay" in message text MUST NOT lock 3600s cooldown
        cd_map: dict[str, float] = {}

        class _RpmClient:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, headers=None, json=None):
                return _RpmResp()

        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", Path(td)),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", cd_map),
                mock.patch.object(_ve, "_GEMINI_TTS_MIN_GAP_SEC", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(httpx, "Client", _RpmClient),
            ):
                ok = _ve.synth_gemini_tts_wav(
                    "Thử RPM ngắn", Path(td) / "rpm.wav", voice_name="Puck",
                    api_key="DUMMY", model="gemini-3.8-flash-tts", retries=1,
                )
            self.assertFalse(ok)
            self.assertEqual(cd_map, {})

        # 2. True RPD violation MUST set cooldown
        class _RpdClient:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, headers=None, json=None):
                return _RpdResp()

        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", Path(td)),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", cd_map),
                mock.patch.object(_ve, "_GEMINI_TTS_MIN_GAP_SEC", 0.0),
                mock.patch.object(_ve, "_GEMINI_TTS_LAST_NET_TS", 0.0),
                mock.patch.object(httpx, "Client", _RpdClient),
            ):
                _ve.synth_gemini_tts_wav(
                    "Thử RPD thật", Path(td) / "rpd.wav", voice_name="Puck",
                    api_key="DUMMY", model="gemini-3.8-flash-tts", retries=1,
                )
            self.assertIn("gemini-3.8-flash-tts", cd_map)
            self.assertIn("gemini-3.8-flash-lite-tts", cd_map)

        # 3. UI badge tokens present in index.html
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Fallback Edge", html_src)
        self.assertIn("m.voice_engine_counts.gemini", html_src)

        # 4. v117.4 expressive vocal acting cues mapped cleanly for Gemini 3.8 speechMetadata.style
        self.assertIn("chuckle", _ve._build_gemini_tts_style("Playful", emotion="amused", accent="south", gender="female").lower())
        self.assertIn("sigh", _ve._build_gemini_tts_style("Playful", emotion="sigh", accent="south", gender="female").lower())
        self.assertIn("throat-clear", _ve._build_gemini_tts_style("Playful", emotion="throat_clear", accent="south", gender="male").lower())
        self.assertIn("whisper", _ve._build_gemini_tts_style("Playful", emotion="whisper", accent="south", gender="female").lower())

    def test_v117_5_gemini_tts_usage_tracker_and_endpoint(self):
        import json
        from pathlib import Path
        import tempfile
        from unittest import mock
        from fastapi.testclient import TestClient
        import voice_engine as _ve
        import webapp.app as _app

        with tempfile.TemporaryDirectory() as td:
            usage_p = Path(td) / "gemini_tts_usage.json"
            with (
                mock.patch.object(_ve, "GEMINI_TTS_USAGE_FILE", usage_p),
                mock.patch.object(_ve, "_GEMINI_TTS_MODEL_COOLDOWN_UNTIL", {}),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "SUPER_SECRET_DO_NOT_LEAK", "model": "gemini-3.8-flash-tts"}),
            ):
                _ve._record_gemini_tts_event("gemini-3.8-flash-tts", api_call=3, cache_hit=2, batch_saved=5)
                _ve._record_gemini_tts_event("gemini-3.8-flash-lite-tts", api_call=1, rpd_exhausted_sec=1200.0)
                s = _ve.get_gemini_tts_usage_summary()
                self.assertEqual(s["total_api_calls"], 4)
                self.assertEqual(s["total_cache_hits"], 2)
                self.assertEqual(s["total_batch_saved"], 5)
                self.assertEqual(s["exhausted_models"], 1)
                self.assertEqual(s["total_daily_limit"], 200)
                self.assertNotIn("SUPER_SECRET_DO_NOT_LEAK", json.dumps(s))

                # Endpoint checks
                client = TestClient(_app.app)
                r1 = client.get("/api/system/tts-usage")
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.json()["total_api_calls"], 4)
                self.assertNotIn("SUPER_SECRET_DO_NOT_LEAK", r1.text)
                r2 = client.get("/api/overview")
                self.assertEqual(r2.status_code, 200)
                self.assertIn("gemini_tts_usage", r2.json())
                self.assertEqual(r2.json()["gemini_tts_usage"]["total_batch_saved"], 5)

                # Date rollover resets counters cleanly
                raw = json.loads(usage_p.read_text(encoding="utf-8"))
                raw["pt_date"] = "2020-01-01"
                usage_p.write_text(json.dumps(raw), encoding="utf-8")
                s_reset = _ve.get_gemini_tts_usage_summary()
                self.assertEqual(s_reset["total_api_calls"], 0)
                self.assertEqual(s_reset["exhausted_models"], 0)

        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        for tok in ("badge-gemini-tts", "renderGeminiTtsUsageBadge", "showGeminiTtsUsageSummary", "/api/system/tts-usage"):
            self.assertIn(tok, html_src)

    def test_v117_7_voice_labels_live_fallback_and_ui_hints(self):
        from pathlib import Path
        import tempfile
        from unittest import mock
        import numpy as np
        import soundfile as sf
        import voice_engine as _ve
        import longform_vlog as _lf

        # 1. Optgroup labels clearly identify VieNeu-TTS, Gemini 3.8 TTS, and Edge-TTS
        cat = _ve.list_free_voice_catalog()
        groups = {p["group"] for p in cat["presets"]}
        self.assertTrue(any("VieNeu-TTS" in g and "Có cảm xúc" in g for g in groups))
        self.assertTrue(any("Gemini 3.8 TTS" in g and "Vùng miền" in g for g in groups))
        self.assertTrue(any("Edge-TTS" in g and "Không có cảm xúc" in g for g in groups))

        # 2. Live fallback alert emitted via progress_cb and returned in fallback_counts
        ch_script = {
            "video_title": "Test FB Alert",
            "chapters": [{"index": 1, "chapter_title": "C1", "narration_blocks": [{"speaker": "A", "text": "Câu thử fallback sang Edge."}]}],
        }
        plan = {"target_duration_sec": 20.0, "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 20.0, "title": "C1", "shots": []}]}
        sr = 24000
        seen_msgs: list[str] = []

        def _fake_edge(txt, out_w, *a, **kw):
            t = np.linspace(0.0, 1.4, int(sr * 1.4), endpoint=False, dtype=np.float32)
            sf.write(str(out_w), 0.2 * np.sin(2.0 * np.pi * 220.0 * t), sr, subtype="PCM_16")
            return True

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            with (
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "synth_gemini_tts_wav", return_value=False),
                mock.patch.object(_lf, "_synth_edge_tts_wav", side_effect=_fake_edge),
                mock.patch.object(_ve, "load_whisper", side_effect=RuntimeError("skip whisper")),
            ):
                res = _lf.build_longform_voice_and_srt(
                    chapter_script=ch_script,
                    plan=plan,
                    out_wav_path=td_p / "fb.wav",
                    out_srt_path=td_p / "fb.srt",
                    voice_preset="gemini_leda_nu_hai",
                    sfx_level="off",
                    progress_cb=lambda d, tot, msg: seen_msgs.append(str(msg)),
                )
        self.assertEqual((res.get("fallback_counts") or {}).get("gemini_to_edge"), 1)
        self.assertTrue(any("Fallback Edge" in m for m in seen_msgs), f"Missing live fallback warning in {seen_msgs}")

        # 3. UI tokens present in index.html
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        for tok in ("auto-voice-hint-a", "auto-voice-hint-b", "auto-gemini-rpd-warn", "syncAllVoiceHints", "data-guest-voice-hint"):
            self.assertIn(tok, html_src)

    def test_v1178_hide_local_ref_and_unified_project_modal_persistence(self) -> None:
        from webapp import app as web_app

        # 1. Internal ref files must NOT appear in list_voice_profiles()
        profiles = web_app.list_voice_profiles()
        ids = {p.get("id") for p in profiles}
        self.assertNotIn("hoai_my_local_ref", ids)
        self.assertNotIn("nam_minh_local_ref", ids)

        # 2. Voice persona default box & auto-overwrite removed from index.html
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Nhân vật &amp; Sticker mặc định khi chọn giọng này", html_src)
        self.assertNotIn("state._voicePersonaMap", html_src[html_src.index("function onAutoVoiceChanged"):html_src.index("const PERSONALITY_PRESETS")])
        self.assertIn("_AUTO_SAVE_SKIP_IDS", html_src)
        self.assertNotIn("_AUTO_SAVE_PROJECT_IDS", html_src)
        self.assertIn("short_target_duration_sec", html_src)
        self.assertIn("longform_target_duration_sec", html_src)
        self.assertIn("short_story_note", html_src)

        # 3. /api/longform/save -> /api/longform/state persists all newly unified fields per project
        from pathlib import Path
        import tempfile
        from unittest import mock

        payload_cfg = {
            "secondary_voice_accent": "north",
            "auto_render_360p": True,
            "draft_skip_privacy": False,
            "preserve_longform_script": True,
            "show_mihu_brand": True,
            "icon_density": "expressive",
            "visual_theme": "cyber_neon",
            "enable_extra_overlays": True,
            "enable_channel_hud": True,
            "disable_flash_shake": False,
            "short_target_duration_sec": 45,
            "short_story_note": "Mô tả ngắn riêng cho project test",
            "trailer_hook_text": "Tập sau có biến lớn",
        }
        with tempfile.TemporaryDirectory() as td:
            fake_proj = Path(td)
            with mock.patch.object(web_app, "get_project_root", return_value=fake_proj):
                res_save = web_app.api_longform_save(
                    web_app.LongformStateSaveReq(project_id="smoke_v1178_persist", config=payload_cfg)
                )
                self.assertTrue(res_save.get("ok"))
                saved_state = web_app.api_longform_state(project_id="smoke_v1178_persist")
                saved_cfg = saved_state.get("config") or {}
                for k, v in payload_cfg.items():
                    self.assertEqual(saved_cfg.get(k), v, f"Field {k} did not round-trip")

    def test_v1179_voice_extractor_decoupled_from_project(self) -> None:
        from webapp import app as web_app

        # 1. list_voice_save_directories only returns global libraries (03_voice_clone/voices & 06_assets_audio)
        save_dirs = web_app.list_voice_save_directories()
        paths = [d["rel_path"] for d in save_dirs]
        self.assertIn("03_voice_clone/voices", paths)
        self.assertIn("06_assets_audio", paths)
        for p in paths:
            self.assertTrue(
                p.startswith("03_voice_clone/voices") or p.startswith("06_assets_audio"),
                f"Unexpected save dir leaked: {p}",
            )
            self.assertNotIn("_orig_backup", p)
            self.assertFalse(p.startswith("02_video_tho"))
            self.assertFalse(p.startswith("04_workspace"))

        # 2. UI keeps project source collapsed by default and removes project dirs from #v-save-dir
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="v-project-source-details"', html_src)
        self.assertIn('id="v-source-active-badge"', html_src)
        self.assertIn("function clearVoiceSourceMedia()", html_src)
        save_sel_start = html_src.index('id="v-save-dir"')
        save_sel_end = html_src.index("</select>", save_sel_start)
        save_sel_html = html_src[save_sel_start:save_sel_end]
        self.assertNotIn("02_video_tho", save_sel_html)
        self.assertNotIn("04_workspace", save_sel_html)

    def test_smoke_sandbox_blocks_touching_real_projects_dir(self) -> None:
        import project_manager as _pm

        real_projects_dir = (SCRIPTS_DIR.parent / "projects").resolve()
        sandbox_dir = pathlib.Path(_pm.PROJECTS_DIR).resolve()
        resolved_fake = pathlib.Path(webapp_app.get_project_root("any_fake_id")).resolve()
        self.assertNotEqual(sandbox_dir, real_projects_dir)
        self.assertFalse(resolved_fake.is_relative_to(real_projects_dir))
        self.assertTrue(resolved_fake.is_relative_to(sandbox_dir))

        test_src = pathlib.Path(__file__).read_text(encoding="utf-8")
        self.assertNotRegex(test_src, r"shutil\.rmtree\(\s*proj_dir")
        self.assertNotRegex(test_src, r"shutil\.rmtree\([^\n]*get_project_root\(")

    def test_v1180_vieneu_timbre_lock_and_ai_face_gaussian_fallback(self) -> None:
        import cv2
        import numpy as np
        from unittest import mock
        import face_privacy as _fp
        import face_swap_3d as _fs3d

        # 1. VieNeu-TTS cache bumped to v3 and timbre/pitch bounds tightened
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('"vieneu-v3turbo-v3"', lf_src)
        self.assertNotIn('"vieneu-v3turbo-v2"', lf_src)
        emo_start = lf_src.index("_VIENEU_EMOTION_PARAMS")
        emo_block = lf_src[emo_start:emo_start + 800]
        import re as _re
        for m in _re.finditer(r"\(\s*([0-9.]+)\s*,\s*(-?[0-9.]+)\s*\)", emo_block):
            temp_v = float(m.group(1))
            pitch_v = float(m.group(2))
            self.assertLess(temp_v, 0.90, f"VieNeu temperature too high for timbre lock: {temp_v}")
            self.assertLess(abs(pitch_v), 4.0, f"VieNeu pitch shift too wide for timbre lock: {pitch_v}")

        # 2. Failed ai_face_3d blurs textured ROI softly without calling emoji drawer
        rng = np.random.default_rng(42)
        textured = rng.integers(0, 256, size=(160, 160, 3), dtype=np.uint8)
        before = textured.copy()
        with mock.patch.object(_fs3d, "swap_face_in_roi", return_value=False), \
             mock.patch.object(_fp, "_draw_emoji_in_box") as m_emoji:
            _fp._apply_roi_mask(
                cv2, textured, [(30, 30, 110, 110, "cool", "ai_face_3d", "virtual_girl_3d")],
                style="emoji", frame_idx=0, fps=30.0, face_model="virtual_girl_3d",
            )
            self.assertEqual(m_emoji.call_count, 0)
        # Center of ROI must be modified and smoother (lower variance) than the noisy original
        self.assertFalse(np.array_equal(textured[50:90, 50:90], before[50:90, 50:90]))
        self.assertLess(float(textured[50:90, 50:90].std()), float(before[50:90, 50:90].std()))

    def test_v1181_smart_emotion_bucketed_gemini_batching(self) -> None:
        from pathlib import Path
        import tempfile
        from unittest import mock
        import numpy as np
        import soundfile as sf
        import voice_engine as _ve
        import longform_vlog as _lf

        # 1. Bucket classification & ellipsis cleanup
        self.assertEqual(_lf._gemini_batch_emotion_bucket("laugh"), "amused")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("chuckle"), "amused")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("gasp"), "surprised")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("shocked"), "surprised")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("whisper"), "whisper")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("sigh"), "sigh")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("throat_clear"), "throat_clear")
        self.assertEqual(_lf._gemini_batch_emotion_bucket("neutral"), "chill")
        self.assertEqual(_lf._gemini_batch_emotion_bucket(""), "chill")
        self.assertEqual(_lf._sanitize_batch_turn_text("Ủa... cái gì vậy… trời ơi"), "Ủa, cái gì vậy, trời ơi")

        sr = 24000

        def _fake_synth(text, out_wav, **kw):
            calls.append({"text": text, "emotion": kw.get("emotion", ""), "voice": kw.get("voice_name", "")})
            paras = [p.strip() for p in str(text).split("\n\n") if p.strip()]
            parts = []
            for idx, p in enumerate(paras):
                if idx > 0:
                    parts.append(np.zeros(int(sr * 0.85), dtype=np.float32))
                dur = max(1.0, len(p.split()) / 4.2)
                t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
                parts.append(0.25 * np.sin(2.0 * np.pi * (210.0 + idx * 12.0) * t))
            sf.write(str(out_wav), np.concatenate(parts), sr, subtype="PCM_16")
            return True

        # 2. End-to-end: 3 amused + 2 neutral + 1 whisper -> 3 API calls (2 batches + 1 solo whisper)
        ch_script = {
            "video_title": "Test Smart Batch",
            "chapters": [
                {
                    "index": 1,
                    "chapter_title": "C1",
                    "narration_blocks": [
                        {"speaker": "A", "emotion": "amused", "text": "Câu vui một nè... cả nhóm cười xỉu luôn nha bạn."},
                        {"speaker": "A", "emotion": "amused", "text": "Câu vui hai nè mọi người ơi quá đã luôn."},
                        {"speaker": "A", "emotion": "laugh", "text": "Câu vui ba nè cười rớt hàm luôn trời ơi."},
                        {"speaker": "A", "emotion": "neutral", "text": "Câu kể chuyện bình thường một cho mạch tự nhiên."},
                        {"speaker": "A", "emotion": "chill", "text": "Câu kể chuyện bình thường hai nhẹ nhàng dễ nghe."},
                        {"speaker": "A", "emotion": "whisper", "text": "Suỵt nghe nhỏ thôi nha có bí mật động trời."},
                    ],
                }
            ],
        }
        plan = {"target_duration_sec": 60.0, "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 60.0, "title": "C1", "shots": []}]}
        calls: list[dict] = []
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gcache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "is_gemini_tts_all_rpd_exhausted", return_value=False),
                mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_synth),
                mock.patch.object(_ve, "load_whisper", side_effect=RuntimeError("skip whisper")),
            ):
                _lf.build_longform_voice_and_srt(
                    chapter_script=ch_script,
                    plan=plan,
                    out_wav_path=td_p / "smart.wav",
                    out_srt_path=td_p / "smart.srt",
                    voice_preset="gemini_leda_nu_hai",
                    sfx_level="off",
                )
        self.assertEqual(len(calls), 3, f"Expected 3 calls (amused batch, chill batch, solo whisper), got {len(calls)}: {calls}")
        emos = [c["emotion"] for c in calls]
        self.assertIn("amused", emos)
        self.assertIn("whisper", emos)
        # Batch text must NOT contain "..." separators or raw internal ellipses
        for c in calls:
            if "\n\n" in c["text"]:
                self.assertNotIn("...", c["text"])

        # 3. Early RPD bailout emits warning once and performs 0 batch calls
        seen_msgs: list[str] = []
        calls_rpd: list[dict] = []
        def _fake_fail(text, out_wav, **kw):
            calls_rpd.append(text)
            return False

        def _fake_edge(txt, out_w, *a, **kw):
            t = np.linspace(0.0, 1.2, int(sr * 1.2), endpoint=False, dtype=np.float32)
            sf.write(str(out_w), 0.2 * np.sin(2.0 * np.pi * 220.0 * t), sr, subtype="PCM_16")
            return True

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gcache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "is_gemini_tts_all_rpd_exhausted", return_value=True),
                mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_fail),
                mock.patch.object(_lf, "_synth_edge_tts_wav", side_effect=_fake_edge),
                mock.patch.object(_ve, "load_whisper", side_effect=RuntimeError("skip whisper")),
            ):
                _lf.build_longform_voice_and_srt(
                    chapter_script=ch_script,
                    plan=plan,
                    out_wav_path=td_p / "rpd.wav",
                    out_srt_path=td_p / "rpd.srt",
                    voice_preset="gemini_leda_nu_hai",
                    sfx_level="off",
                    progress_cb=lambda d, tot, msg: seen_msgs.append(str(msg)),
                )
        self.assertTrue(any("hết RPD" in m for m in seen_msgs), f"Missing early RPD warning in {seen_msgs}")
        self.assertFalse(any("Gemini Batch" in m for m in seen_msgs), f"Should skip batching when RPD exhausted: {seen_msgs}")

        # 4. Downstream consumer check: ALL 30 Gemini voices x 7 emotions preserve emotion direction & pause instruction
        for v in _ve.GEMINI_TTS_VOICE_CATALOG:
            v_style = str(v.get("gemini_style") or v.get("style_hint") or "")
            b_style = f"{v_style}. Pause 1.0s silently between paragraphs.".strip(". ")
            for emo in ("amused", "whisper", "sigh", "throat_clear", "excited", "dramatic", "surprised"):
                eff = _ve._build_gemini_tts_style(
                    style_hint=b_style,
                    emotion=emo,
                    accent="south",
                    gender=str(v.get("gender") or ""),
                )
                self.assertLessEqual(len(eff), 480)
                self.assertIn(_ve.GEMINI_TTS_EMOTION_DIRECTIONS[emo], eff, f"Emotion {emo} truncated for {v.get('id')}: {eff}")
                self.assertIn("Pause 1.0s silently between paragraphs", eff, f"Pause instruction truncated for {v.get('id')}/{emo}: {eff}")

    def test_v1183_gemini_disk_cooldown_short_batch_and_retry_cap(self) -> None:
        import json as _json
        from pathlib import Path
        import tempfile
        import time as _time
        from unittest import mock
        import httpx
        import numpy as np
        import soundfile as sf
        import voice_engine as _ve

        # 1. Disk RPD cooldown survives empty RAM cooldown dict -> 0 HTTP POST calls
        future = _time.time() + 1800.0
        _ve.GEMINI_TTS_USAGE_FILE.write_text(
            _json.dumps({
                "pt_date": _ve._gemini_tts_pt_date(),
                "models": {
                    m: {"api_calls": 100, "cache_hits": 0, "batch_saved": 0, "rpd_exhausted_until": future}
                    for m in _ve.GEMINI_TTS_ALLOWED_MODELS
                },
            }),
            encoding="utf-8",
        )
        _ve._GEMINI_TTS_MODEL_COOLDOWN_UNTIL.clear()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gc_empty"
            cache_dir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(httpx.Client, "post", side_effect=AssertionError("Must NOT call HTTP post during disk RPD cooldown!")) as m_post,
            ):
                ok = _ve.synth_gemini_tts_wav("Xin chào thử nghiệm.", td_p / "out.wav", voice_name="Kore")
            self.assertFalse(ok)
            self.assertEqual(m_post.call_count, 0)

        # 2. Short-form batching sends 6 beats in 1 API call and caches all 6 beats individually
        _ve.GEMINI_TTS_USAGE_FILE.write_text(_json.dumps({"pt_date": _ve._gemini_tts_pt_date(), "models": {}}), encoding="utf-8")
        sr = 24000
        calls: list[dict] = []

        def _fake_batch_synth(text, out_wav, **kw):
            calls.append({"text": text, "retries": kw.get("retries"), "style_hint": kw.get("style_hint", "")})
            paras = [p.strip() for p in str(text).split("\n\n") if p.strip()]
            parts = []
            for idx, p in enumerate(paras):
                if idx > 0:
                    parts.append(np.zeros(int(sr * 0.85), dtype=np.float32))
                dur = max(1.0, len(p.split()) / 4.2)
                t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
                parts.append(0.25 * np.sin(2.0 * np.pi * (220.0 + idx * 10.0) * t))
            sf.write(str(out_wav), np.concatenate(parts), sr, subtype="PCM_16")
            return True

        clean_beats = [
            (f"Câu ngắn thứ {i} review sản phẩm cực đã luôn nha bạn.", f"Câu ngắn thứ {i} review sản phẩm cực đã luôn nha bạn.")
            for i in range(1, 7)
        ]
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache_dir = td_p / "gc_short"
            cache_dir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(_ve, "GEMINI_TTS_CACHE_DIR", cache_dir),
                mock.patch.object(_ve, "get_gemini_tts_config", return_value={"ready": True, "api_key": "DUMMY", "model": "gemini-3.8-flash-tts"}),
                mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=_fake_batch_synth),
            ):
                out = _ve._synth_short_gemini_batch_beats(
                    clean_beats,
                    voice_name="Kore",
                    style_hint="Sharp, witty, natural storyteller pace",
                    accent="south",
                    gender="female",
                    tmp_dir=td_p,
                )
            self.assertIsNotNone(out)
            self.assertEqual(len(out), 6)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["retries"], 2)
            self.assertEqual(len(list(cache_dir.glob("*.wav"))), 6)
            # Downstream style check for short-video batch
            eff = _ve._build_gemini_tts_style(style_hint=calls[0]["style_hint"], accent="south", gender="female")
            self.assertIn("Pause 1.0s silently between paragraphs", eff)

        # 3. Verify retries=2 in longform batch and early RPD guard in /api/voice/preview
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        batch_idx = lf_src.index("gbatch_s{slot_i}_{bucket}")
        batch_snip = lf_src[batch_idx:batch_idx + 1800]
        self.assertIn("retries=2", batch_snip)
        ve_src = (SCRIPTS_DIR / "voice_engine.py").read_text(encoding="utf-8")
        prev_idx = ve_src.index("def ensure_permanent_voice_preview(")
        prev_snip = ve_src[prev_idx:prev_idx + 1800]
        self.assertIn("is_gemini_tts_all_rpd_exhausted", prev_snip)

    def test_v1184_dedupe_frame_boxes_dynamic_step_and_roi_downscale(self) -> None:
        import cv2
        import face_privacy as _fp
        import face_swap_3d as _fs3d

        # 1. Overlapping boxes (real ai_face_3d vs padded emoji) -> keep ONLY real ai_face_3d as 9-tuple (with is_pad + kps slot)
        raw = {
            10: [
                (100, 100, 220, 220, "cool", "emoji", "virtual_girl_3d", True),
                (106, 104, 224, 224, "cool", "ai_face_3d", "virtual_girl_3d", False),
                # Second distinct person standing far enough away -> MUST be kept!
                (400, 110, 520, 230, "cool", "ai_face_3d", "virtual_boy_3d", False),
            ]
        }
        deduped = _fp._dedupe_frame_boxes(raw)
        self.assertEqual(len(deduped[10]), 2)
        for box in deduped[10]:
            self.assertEqual(len(box), 9)
        styles = sorted(b[5] for b in deduped[10])
        self.assertEqual(styles, ["ai_face_3d", "ai_face_3d"])

        # 2. Static checks for clamped pad_edge_frames & FPS-adaptive scan step
        fp_src = (SCRIPTS_DIR / "face_privacy.py").read_text(encoding="utf-8")
        self.assertIn("pad_edge_frames = max(2, int(round(fps * min(0.25, hold_sec))))", fp_src)
        self.assertIn("step = max(2, int(round(fps / 10.0)))", fp_src)
        self.assertIn("return _dedupe_frame_boxes(frame_boxes)", fp_src)

        # 3. Real end-to-end swap_face_in_roi() on upscaled 800x800 portrait (ROI > 500px -> downscaled YuNet)
        model_img = SCRIPTS_DIR / "webapp" / "static" / "face_models" / "virtual_girl_3d.jpg"
        self.assertTrue(model_img.is_file())
        img = cv2.imread(str(model_img))
        big = cv2.resize(img, (800, 800))
        work = big.copy()
        ok = _fs3d.swap_face_in_roi(cv2, work, (80, 80, 720, 720), model_id="virtual_girl_3d")
        self.assertTrue(ok, "swap_face_in_roi should succeed on 800x800 upscaled portrait with 320px YuNet ROI")
        self.assertFalse((work == big).all())
        _fs3d.release_face_swap_cache()

    def test_v1185_southern_offline_tts_and_engine_aware_director(self) -> None:
        import voice_engine as _ve
        import longform_vlog as _lf
        import webapp.app as _app

        # 1. Catalog exposes 8 VieNeu Southern + 6 VietVoice Southern presets and resolves them cleanly
        cat = _ve.list_free_voice_catalog()
        vn_presets = [p for p in cat["presets"] if p.get("tts_engine") == "vieneu_preset"]
        vv_presets = [p for p in cat["presets"] if p.get("tts_engine") == "vietvoice_tts"]
        self.assertEqual(len(vn_presets), 8)
        self.assertEqual(len(vv_presets), 6)
        self.assertEqual(_ve.resolve_voice_preset("VIENEU_SOUTH_ADAM")["vieneu_voice"], "Adam")
        self.assertEqual(_ve.resolve_voice_preset("vietvoice_south_nu_story")["vietvoice_area"], "southern")
        self.assertEqual(_ve.resolve_voice_preset("vietvoice_south_nu_story")["vietvoice_gender"], "female")

        # 2. VietVoice emotion mapping & strict gender/area lock (never falls back to metadata[0])
        self.assertEqual(_ve.map_emotion_to_vietvoice("amused"), "happy")
        self.assertEqual(_ve.map_emotion_to_vietvoice("excited"), "happy")
        self.assertEqual(_ve.map_emotion_to_vietvoice("surprised"), "surprised")
        self.assertEqual(_ve.map_emotion_to_vietvoice("dramatic", serious_ctx=False), "angry")
        self.assertEqual(_ve.map_emotion_to_vietvoice("dramatic", serious_ctx=True), "serious")
        self.assertEqual(_ve.map_emotion_to_vietvoice("sigh"), "sad")
        self.assertEqual(_ve.map_emotion_to_vietvoice("amused", serious_ctx=True), "serious")
        fake_meta = [
            {"gender": "male", "area": "northern", "group": "news", "emotion": "neutral"},
            {"gender": "female", "area": "southern", "group": "review", "emotion": "neutral"},
            {"gender": "female", "area": "southern", "group": "audiobook", "emotion": "happy"},
        ]
        # female/review/happy does NOT exist -> must lock female+southern and pick audiobook/happy instead of metadata[0]!
        self.assertEqual(
            _ve._resolve_vietvoice_sample_args(fake_meta, gender="female", area="southern", group="review", emotion="happy"),
            ("female", "southern", "audiobook", "happy"),
        )
        # Missing emotion completely -> keep female+southern+review+neutral
        self.assertEqual(
            _ve._resolve_vietvoice_sample_args(fake_meta, gender="female", area="southern", group="review", emotion="surprised"),
            ("female", "southern", "review", "neutral"),
        )

        # 3. Engine-aware AI Director profiles
        self.assertEqual(_lf._resolve_director_emotion_profile("gemini_kore_nu_lanh"), "gemini")
        self.assertEqual(_lf._resolve_director_emotion_profile("vieneu_south_adam"), "vieneu")
        self.assertEqual(_lf._resolve_director_emotion_profile("vietvoice_south_nam_interview"), "vietvoice")
        self.assertEqual(_lf._resolve_director_emotion_profile("f5_clone_default", expressive_voice_mode="off"), "f5")
        self.assertEqual(_lf._resolve_director_emotion_profile("f5_clone_default", expressive_voice_mode="vieneu"), "vieneu")
        self.assertEqual(
            _lf._resolve_director_emotion_profile("gemini_kore_nu_lanh", "vietvoice_south_nam_interview"),
            "mixed",
        )

        # 4. Verify real prompts generated downstream by generate_longform_chapter_script()
        plan = {
            "target_duration_sec": 60.0,
            "chapters": [{"index": 1, "start_sec": 0.0, "end_sec": 60.0, "clips": []}],
        }
        for vp, sec_vp, expr_m, must_have in (
            ("gemini_kore_nu_lanh", "", "off", "GEMINI 3.8 TTS"),
            ("vieneu_south_adam", "", "off", "2 thẻ bản địa `[cười]`, `[thở dài]`"),
            ("vietvoice_south_nam_interview", "", "off", "VIETVOICE-TTS MIỀN NAM"),
            ("f5_clone_default", "", "off", "F5-TTS / NHỊP TỰ NHIÊN"),
            ("gemini_kore_nu_lanh", "vietvoice_south_nam_interview", "off", "ĐA ENGINE"),
        ):
            captured: list[str] = []

            def _fake_cli(prompt, images, _captured=captured):
                _captured.append(prompt)
                raise RuntimeError("stop-after-capture")

            try:
                _lf.generate_longform_chapter_script(
                    plan=plan,
                    ordered_clips=[],
                    topic_note="Đi Trà Vinh ăn bánh canh",
                    content_vibe="pov_comedy",
                    cli_vision_caller=_fake_cli,
                    strict_ai=True,
                    voice_preset=vp,
                    secondary_voice_preset=sec_vp,
                    expressive_voice_mode=expr_m,
                )
            except RuntimeError:
                pass
            self.assertTrue(captured, f"Prompt not captured for {vp}")
            self.assertIn(must_have, captured[0], f"Expected {must_have!r} for {vp}")
            if vp in ("vietvoice_south_nam_interview", "f5_clone_default"):
                self.assertIn("TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông", captured[0])

        # 5. Downstream strip_vieneu_emotion_tags cleans stray tags before VietVoice/F5
        self.assertEqual(_ve.strip_vieneu_emotion_tags("Trời đất ơi [cười], ngon quá trời!"), "Trời đất ơi, ngon quá trời!")

        # 6. OneClickPipelineReq defaults to expressive_voice_mode='off', supports 'vieneu', accepts new preset IDs
        req_def = _app.OneClickPipelineReq(voice_preset="vieneu_south_adam", secondary_voice_preset="vietvoice_south_nu_story")
        self.assertEqual(req_def.expressive_voice_mode, "off")
        req_vn = _app.OneClickPipelineReq(voice_preset="f5_clone_default", expressive_voice_mode="vieneu")
        self.assertEqual(req_vn.expressive_voice_mode, "vieneu")
        guest = _app.DialogueGuest(name="Tèo", voice_preset="vietvoice_south_nam_interview")
        self.assertEqual(guest.voice_preset, "vietvoice_south_nam_interview")

        # 7. UI checks: single visible selector, zero hardcoded 'vieneu', VietVoice badge included
        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('id="auto-expressive-voice-mode"'), 1)
        self.assertNotIn("expressive_voice_mode: 'vieneu'", html)
        self.assertIn("VietVoice ${m.voice_engine_counts.vietvoice || 0}", html)
        self.assertIn("let anyCloneActive = false;", html)
        self.assertIn("if (val.startsWith('f5_')) anyCloneActive = true;", html)
        self.assertIn("exprWrap.classList.toggle('hidden', !anyCloneActive);", html)
        self.assertIn("exprSel.disabled = !anyCloneActive;", html)
        self.assertIn("Máy đọc giọng mẫu (chung):", html)

    def test_v1186_voice_identity_lock_sadachbia_and_vietvoice_fixed_ref(self) -> None:
        from pathlib import Path
        import tempfile
        from unittest import mock
        import voice_engine as _ve
        import longform_vlog as _lf

        # 1. Full 30-voice Gemini gender audit + Sadachbia alias & male lock + edge_voice parity across ALL presets
        official_female = {
            "Achernar", "Aoede", "Autonoe", "Callirrhoe", "Despina", "Erinome", "Gacrux",
            "Kore", "Laomedeia", "Leda", "Pulcherrima", "Sulafat", "Vindemiatrix", "Zephyr",
        }
        official_male = {
            "Achird", "Algenib", "Algieba", "Alnilam", "Charon", "Enceladus", "Fenrir",
            "Iapetus", "Orus", "Puck", "Rasalgethi", "Sadachbia", "Sadaltager", "Schedar",
            "Umbriel", "Zubenelgenubi",
        }
        cat = _ve.list_free_voice_catalog()
        g_voices = [p for p in cat["presets"] if p["tts_engine"] == "gemini_tts"]
        self.assertEqual(len(g_voices), 30)
        for p in g_voices:
            gv = p["gemini_voice"]
            expected_g = "female" if gv in official_female else ("male" if gv in official_male else "?")
            self.assertEqual(p["gender"], expected_g, f"Gender mismatch for {gv}")
            expected_edge = "vi-VN-HoaiMyNeural" if expected_g == "female" else "vi-VN-NamMinhNeural"
            self.assertEqual(p["edge_voice"], expected_edge, f"Fallback edge_voice mismatch for {gv}")
        self.assertEqual(sum(1 for p in g_voices if p["gender"] == "female"), 14)
        self.assertEqual(sum(1 for p in g_voices if p["gender"] == "male"), 16)
        sad_alias = _ve.resolve_voice_preset("gemini_sadachbia_nu_hoat")
        self.assertEqual(sad_alias["id"], "gemini_sadachbia_nam_hoat")
        self.assertEqual(sad_alias["gender"], "male")
        self.assertEqual(sad_alias["edge_voice"], "vi-VN-NamMinhNeural")
        self.assertIn("Giọng Nữ (14", _ve._GEMINI_FEMALE_GROUP)
        self.assertIn("Giọng Nam (16", _ve._GEMINI_MALE_GROUP)

        # Every preset in the entire catalog with male/female gender must match fallback edge_voice gender
        for p in cat["presets"]:
            if p.get("gender") == "female":
                self.assertIn("HoaiMy", str(p.get("edge_voice") or ""), f"edge_voice mismatch on {p['id']}")
            elif p.get("gender") == "male":
                self.assertIn("NamMinh", str(p.get("edge_voice") or ""), f"edge_voice mismatch on {p['id']}")

        # 2. All 6 VietVoice Southern presets have unique fixed vietvoice_sample_file and NEVER call select_sample()
        vv_presets = [p for p in cat["presets"] if p.get("tts_engine") == "vietvoice_tts"]
        self.assertEqual(len(vv_presets), 6)
        vv_samples = [str(p.get("vietvoice_sample_file") or "") for p in vv_presets]
        self.assertTrue(all(s.endswith(".wav") for s in vv_samples))
        self.assertEqual(len(set(vv_samples)), 6)

        with tempfile.TemporaryDirectory() as td:
            import numpy as _np
            import soundfile as _sf
            td_p = Path(td)
            fake_ref = td_p / "HTVTinTuc_20403_edf205d2.wav"
            _sf.write(str(fake_ref), _np.zeros(2400, dtype=_np.float32), 24000, subtype="PCM_16")
            out_w = td_p / "out.wav"
            calls: list[dict] = []

            class _FakeMgr:
                sample_metadata = [{"file_name": "HTVTinTuc_20403_edf205d2.wav", "text": "Xin chào Sài Gòn."}]

            class _FakeCfg:
                speed = 1.0

            class _FakeEngine:
                model_session_manager = _FakeMgr()
                config = _FakeCfg()

            class _FakeApi:
                engine = _FakeEngine()

                def synthesize_to_file(self, text, out_path, **kw):
                    calls.append({"text": text, **kw})
                    _sf.write(str(out_path), 0.1 * _np.sin(_np.linspace(0, 200, 4800, dtype=_np.float32)), 24000, subtype="PCM_16")

            with (
                mock.patch.object(_ve, "has_vietvoice_tts", return_value=True),
                mock.patch.object(_ve, "get_cached_vietvoice_model", return_value=_FakeApi()),
                mock.patch.object(_ve, "_extract_vietvoice_fixed_ref", return_value=(str(fake_ref), "Xin chào Sài Gòn.")),
                mock.patch.object(_ve, "_resolve_vietvoice_sample_args", side_effect=AssertionError("Must not call random selector when sample_file is locked!")),
            ):
                ok = _ve.synth_vietvoice_tts_wav(
                    "Trời ơi vui quá chừng luôn!",
                    out_w,
                    gender="male",
                    area="southern",
                    group="interview",
                    emotion="happy",
                    sample_file="HTVTinTuc_20403_edf205d2.wav",
                    pitch_pct=0.0,
                )
            self.assertTrue(ok)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0].get("reference_audio"), str(fake_ref))
            self.assertEqual(calls[0].get("reference_text"), "Xin chào Sài Gòn.")
            self.assertNotIn("emotion", calls[0])
            # Missing locked sample_file MUST abort instead of silently falling back to random select_sample()
            with (
                mock.patch.object(_ve, "has_vietvoice_tts", return_value=True),
                mock.patch.object(_ve, "get_cached_vietvoice_model", return_value=_FakeApi()),
                mock.patch.object(_ve, "_extract_vietvoice_fixed_ref", return_value=None),
                mock.patch.object(_ve, "_resolve_vietvoice_sample_args", side_effect=AssertionError("Must NEVER fall back to random selector!")),
            ):
                ok_miss = _ve.synth_vietvoice_tts_wav(
                    "Thử mẫu bị thiếu",
                    out_w,
                    sample_file="missing_sample.wav",
                )
            self.assertFalse(ok_miss)

        # 3. Verify active mixed Director prompt & Flexible V3 speech-adjusted dlg_turns_target
        plan_flex = {
            "target_duration_sec": 124.0,
            "flexible_audio": True,
            "flexible_audio_version": 3,
            "main_window": [5.0, 124.0],
            "chapters": [
                {"index": 1, "start_sec": 5.0, "end_sec": 47.0},
                {"index": 2, "start_sec": 47.0, "end_sec": 88.0},
                {"index": 3, "start_sec": 88.0, "end_sec": 124.0},
            ],
            "segments": [
                {"timeline_start": 5.0, "timeline_end": 47.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[6.0, 38.0]]},
                {"timeline_start": 47.0, "timeline_end": 88.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[48.0, 72.0]]},
                {"timeline_start": 88.0, "timeline_end": 124.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[90.0, 117.0]]},
            ],
        }
        captured: list[str] = []

        def _cap_cli(prompt, images):
            captured.append(prompt)
            raise RuntimeError("stop-after-capture")

        try:
            _lf.generate_longform_chapter_script(
                plan=plan_flex,
                ordered_clips=[],
                topic_note="Đi tiệc tất niên",
                content_vibe="pov_comedy",
                pacing_preset="nonstop",
                dialogue_mode=True,
                cli_vision_caller=_cap_cli,
                strict_ai=True,
                voice_preset="gemini_kore_nu_lanh",
                secondary_voice_preset="vietvoice_south_nam_interview",
                expressive_voice_mode="off",
            )
        except RuntimeError:
            pass
        self.assertTrue(captured)
        self.assertIn("Chủ động chèn tự nhiên `[cười]`, `[thở dài]`", captured[0])
        self.assertIn("KHÔNG viết vượt quá số lượt tham khảo trong budgets", captured[0])

        # Non-Flexible-V3 plan with protected speech windows shrinks dlg_turns_target below raw duration estimate
        plan_std = {
            "target_duration_sec": 124.0,
            "flexible_audio": False,
            "chapters": [
                {"index": 1, "start_sec": 5.0, "end_sec": 47.0},
                {"index": 2, "start_sec": 47.0, "end_sec": 88.0},
                {"index": 3, "start_sec": 88.0, "end_sec": 124.0},
            ],
            "segments": [
                {"timeline_start": 5.0, "timeline_end": 47.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[6.0, 26.0]]},
                {"timeline_start": 47.0, "timeline_end": 88.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[48.0, 68.0]]},
                {"timeline_start": 88.0, "timeline_end": 124.0, "keep_original_speech": True, "is_overview": False, "speech_windows_tl": [[90.0, 108.0]]},
            ],
        }
        captured_std: list[str] = []

        def _cap_std(prompt, images):
            captured_std.append(prompt)
            raise RuntimeError("stop-after-capture")

        try:
            _lf.generate_longform_chapter_script(
                plan=plan_std,
                ordered_clips=[],
                topic_note="Đi tiệc tất niên",
                content_vibe="pov_comedy",
                pacing_preset="balanced",
                dialogue_mode=True,
                cli_vision_caller=_cap_std,
                strict_ai=True,
                voice_preset="gemini_kore_nu_lanh",
                secondary_voice_preset="vietvoice_south_nam_interview",
                expressive_voice_mode="off",
            )
        except RuntimeError:
            pass
        self.assertTrue(captured_std)
        self.assertIn("Tham khảo 6 lượt/chương", captured_std[0])

        # 4. Verify vietvoice-v2-locked cache key & iOS PWA bottom nav GPU pinning
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('"vietvoice-v2-locked"', lf_src)
        self.assertNotIn('"vietvoice-v1"', lf_src)
        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("transform: translate3d(0, 0, 0); -webkit-transform: translate3d(0, 0, 0); will-change: transform;", html)

    def test_v1187_emotion_unlock_and_permanent_voice_previews(self) -> None:
        from pathlib import Path
        import tempfile
        from unittest import mock
        import voice_engine as _ve
        import longform_vlog as _lf

        # 1. _punch_up_comedy_script emits engine-aware tag rules and accepts whisper/throat_clear
        sample_chs = [{"index": 1, "narration_blocks": [
            {"speaker": "A", "offset_ratio": 0.1, "frame_id": "F01", "emotion": "whisper", "text": "[thì thầm] Nói nhỏ thôi nha mấy bà."},
            {"speaker": "B", "offset_ratio": 0.5, "frame_id": "F02", "emotion": "throat_clear", "text": "[hắng giọng] Xin phép bắt đầu màn tự vả."},
        ]}]
        for prof, must_in, must_not in (
            ("gemini", "GIỮ NGUYÊN mọi thẻ cảm xúc", "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông"),
            ("mixed", "GIỮ NGUYÊN mọi thẻ cảm xúc", "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông"),
            ("vieneu", "2 thẻ bản địa `[cười]`, `[thở dài]`", "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông"),
            ("vietvoice", "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông", "GIỮ NGUYÊN mọi thẻ cảm xúc"),
            ("f5", "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông", "GIỮ NGUYÊN mọi thẻ cảm xúc"),
        ):
            seen_prompts: list[str] = []

            def _fake_pu(prompt, _seen=seen_prompts):
                _seen.append(prompt)
                return '{"video_title":"Test","overview_hook":"Kèo tự vả bắt đầu","chapters":[{"index":1,"narration_blocks":[{"speaker":"A","offset_ratio":0.1,"frame_id":"F01","delivery":"soft","emotion":"whisper","text":"[thì thầm] Nói nhỏ thôi nha mấy bà ơi."},{"speaker":"B","offset_ratio":0.5,"frame_id":"F02","delivery":"normal","emotion":"throat_clear","text":"[hắng giọng] Xin phép bắt đầu màn tự vả liền."}]}]}'

            ok, _, _, out_chs = _lf._punch_up_comedy_script(
                video_title="T", overview_hook="H", chapters=sample_chs,
                dialogue_cast={"A": {"name": "Vy"}, "B": {"name": "Huy"}},
                content_vibe="pov_comedy", topic_note="Đi tiệc",
                text_caller=_fake_pu, director_emo_profile=prof, serious_ctx=False,
            )
            self.assertTrue(seen_prompts)
            self.assertIn(must_in, seen_prompts[0])
            self.assertNotIn(must_not, seen_prompts[0])
            self.assertTrue(ok)
            self.assertEqual(out_chs[0]["narration_blocks"][0]["emotion"], "whisper")
            self.assertEqual(out_chs[0]["narration_blocks"][1]["emotion"], "throat_clear")

        # 2. _expand_underdense_script accepts whisper/throat_clear and preserves tags for gemini/mixed/vieneu
        exp_seen: list[str] = []

        def _fake_dg(prompt):
            exp_seen.append(prompt)
            return '{"chapters":[{"index":1,"narration_blocks":[{"speaker":"A","offset_ratio":0.05,"frame_id":"F01","emotion":"whisper","text":"[thì thầm] Nghe đồn tối nay có biến lớn lắm mấy bà."},{"speaker":"B","offset_ratio":0.45,"frame_id":"F02","emotion":"throat_clear","text":"[hắng giọng] Để tui tường thuật trực tiếp hiện trường cho."},{"speaker":"A","offset_ratio":0.85,"frame_id":"F03","emotion":"amused","text":"[cười] Mới nói xong đã lộ nguyên hình rồi kìa."}]}]}'

        ok_dg, ch_dg = _lf._expand_underdense_script(
            chapters=sample_chs,
            budgets={1: {"target_words": 40, "target_turns": 3}},
            dialogue_cast={"A": {"name": "Vy"}, "B": {"name": "Huy"}},
            content_vibe="pov_comedy", topic_note="Đi tiệc",
            text_caller=_fake_dg, max_attempts=1, director_emo_profile="mixed",
        )
        self.assertTrue(ok_dg)
        self.assertIn("GIỮ NGUYÊN thẻ cảm xúc", exp_seen[0])
        self.assertEqual(ch_dg[0]["narration_blocks"][0]["emotion"], "whisper")
        self.assertEqual(ch_dg[0]["narration_blocks"][1]["emotion"], "throat_clear")

        # 3. Expressive breath tempo protection & guest alias tolerance
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn('min_wps=3.85, max_wps=5.05, target_wps=4.45, max_factor=1.12', lf_src)
        self.assertIn('{"gemini_sadachbia_nu_hoat"}', lf_src)

        # 4. Permanent voice preview library returns cached MP3 directly (0 API calls even when RPD exhausted)
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "voice_previews"
            pdir.mkdir(parents=True, exist_ok=True)
            with mock.patch.object(_ve, "VOICE_PREVIEWS_DIR", pdir):
                target = _ve.get_permanent_voice_preview_path("gemini_leda_nu_hai", accent="south")
                self.assertEqual(target.name, "gemini_leda_nu_hai__south.mp3")
                target.write_bytes(b"ID3" + b"\x00" * 2048)
                with (
                    mock.patch.object(_ve, "is_gemini_tts_all_rpd_exhausted", return_value=True),
                    mock.patch.object(_ve, "synth_gemini_tts_wav", side_effect=AssertionError("Must NOT call Gemini API when permanent MP3 exists!")),
                ):
                    got_p, got_mt = _ve.ensure_permanent_voice_preview("gemini_leda_nu_hai", accent="south")
                self.assertEqual(got_p, target)
                self.assertEqual(got_mt, "audio/mpeg")
                # Non-Gemini engines use accent-free filename
                vv_p = _ve.get_permanent_voice_preview_path("vietvoice_south_nam_interview", accent="north")
                self.assertEqual(vv_p.name, "vietvoice_south_nam_interview.mp3")
                vn_p = _ve.get_permanent_voice_preview_path("vieneu_south_adam", accent="central")
                self.assertEqual(vn_p.name, "vieneu_south_adam.mp3")

    def test_v1188_director_soul_unlock_prosody_bgm_and_camera_fx(self) -> None:
        import longform_vlog as _lf

        sample_chs = [
            {
                "index": 1,
                "narration_blocks": [
                    {"speaker": "A", "offset_ratio": 0.05, "frame_id": "F01", "emotion": "chill", "text": "Buổi chiều bên sông yên ả, ánh nắng trải nhẹ trên mặt nước phẳng lặng."},
                    {"speaker": "A", "offset_ratio": 0.50, "frame_id": "F02", "emotion": "sigh", "text": "Đi xa một chút mới thấy lòng mình nhẹ hơn sau bao ngày vội vã."},
                    {"speaker": "A", "offset_ratio": 0.85, "frame_id": "F03", "emotion": "dramatic", "text": "Có những khoảnh khắc chẳng cần nói gì nhiều mà vẫn nhớ mãi về sau."},
                ],
            }
        ]

        # 1. Story/Soul polish mode avoids forcing comedy banter and keeps new cinematic camera_fx
        soul_prompts: list[str] = []

        def _fake_soul(prompt: str) -> str:
            soul_prompts.append(prompt)
            return (
                '{"video_title":"Chiều Trà Vinh","overview_hook":"Một buổi chiều lắng đọng giữa vùng sông nước yên bình",'
                '"chapters":[{"index":1,"narration_blocks":['
                '{"speaker":"A","offset_ratio":0.05,"frame_id":"F01","delivery":"soft","emotion":"chill","camera_fx":"slow_push_in","text":"Buổi chiều bên sông yên ả, nắng vàng trải nhẹ xuống mặt nước lặng thinh."},'
                '{"speaker":"A","offset_ratio":0.50,"frame_id":"F02","delivery":"soft","emotion":"sigh","camera_fx":"soft_bw_memory","text":"[thở dài] Đi xa một chút mới thấy lòng mình chậm lại sau chuỗi ngày vội."},'
                '{"speaker":"A","offset_ratio":0.85,"frame_id":"F03","delivery":"normal","text":"Có những khoảnh khắc im lặng thế thôi mà đọng lại rất lâu trong trí nhớ."}'
                ']}]}'
            )

        ok_s, _, _, ch_s = _lf._punch_up_comedy_script(
            video_title="Chiều Trà Vinh",
            overview_hook="Một buổi chiều ở Trà Vinh",
            chapters=sample_chs,
            dialogue_cast=None,
            content_vibe="cinematic_deep",
            topic_note="Chiều dạo bờ sông Trà Vinh",
            text_caller=_fake_soul,
            director_emo_profile="gemini",
            serious_ctx=True,
            polish_mode="story_soul",
        )
        self.assertTrue(ok_s)
        self.assertIn("STORY & SOUL POLISH PASS", soul_prompts[0])
        self.assertNotIn("COMEDY PUNCH-UP PASS", soul_prompts[0])
        self.assertEqual(ch_s[0]["narration_blocks"][0]["camera_fx"], "slow_push_in")
        self.assertEqual(ch_s[0]["narration_blocks"][1]["camera_fx"], "soft_bw_memory")
        self.assertEqual(ch_s[0]["narration_blocks"][2]["emotion"], "chill")

        # 2. _should_apply_emotion_prosody skips Gemini/VieNeu/F5-VieNeu, keeps Edge/VietVoice/plain-F5
        self.assertFalse(_lf._should_apply_emotion_prosody("gemini_tts", "off"))
        self.assertFalse(_lf._should_apply_emotion_prosody("vieneu_preset", "off"))
        self.assertFalse(_lf._should_apply_emotion_prosody("f5_tts", "vieneu"))
        self.assertTrue(_lf._should_apply_emotion_prosody("f5_tts", "off"))
        self.assertTrue(_lf._should_apply_emotion_prosody("edge_tts", "off"))
        self.assertTrue(_lf._should_apply_emotion_prosody("vietvoice_tts", "off"))

        # 3. _select_director_bgm_sample prioritizes vibe pool & spreads past index 24
        fake_cat = [f"track_{i:02d}.mp3" for i in range(60)]
        picked = _lf._select_director_bgm_sample(fake_cat, "cinematic_deep", limit=36)
        self.assertEqual(len(picked), 36)
        self.assertEqual(len(set(picked)), 36)
        self.assertTrue(any(p.startswith("track_5") for p in picked), f"Expected stride coverage past index 24: {picked[-5:]}")

        # 4. Source invariants: split _long_cov_rule, calm hook guard, cinematic FX in render/cues, duration-scaled drops & sidechain
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("_story_soul_vibes", lf_src)
        self.assertIn("_calm_hook_vibe", lf_src)
        self.assertIn('audio_cues["slow_push_wins"] = _slow_push_wins', lf_src)
        self.assertIn('audio_cues["soft_bw_wins"] = _soft_bw_wins', lf_src)
        self.assertIn("hue=s=0.22:enable=", lf_src)
        self.assertIn("_is_cinematic_bgm_vibe", lf_src)
        self.assertIn("_story_polish_vibes", lf_src)
        self.assertIn('"+soul"', lf_src)

    def test_v1190_automated_5gate_video_qa_and_batch_blocker_isolation(self) -> None:
        """v119.0: Automated 5-Gate Video QA (Stop-on-Blocker), masked contact sheet, local_only & batch isolation."""
        import video_qa as _vqa

        # 1. Schema & Gate 2/3 contracts
        g2 = _vqa.evaluate_gate2_voice(
            {
                "fallback_counts": {"gemini_to_edge": 1},
                "line_records": [
                    {"chapter": 1, "line": 1, "speaker": "A", "emotion": "neutral", "requested_engine": "gemini_tts", "actual_engine": "edge_tts", "rpd_exhausted": True}
                ],
                "rpd_exhausted": True,
            },
            speaker_voices={"A": "gemini_leda_nu_tre"},
        )
        self.assertEqual(g2["status"], "BLOCK")
        self.assertTrue(g2["metrics"]["rpd_exhausted"])
        self.assertIn(g2["issues"][0]["retry_action"], _vqa.VALID_RETRY_ACTIONS)
        self.assertEqual(g2["issues"][0]["target_ref"]["speaker"], "A")

        g3 = _vqa.evaluate_gate3_privacy(
            [{"clip_id": "seg_0001", "total_frames": 900, "fps": 30.0, "face_detected_frames": 20, "ai_face_3d_requested_frames": 20, "gaussian_fallback_frames": 9, "flicker_transitions": 0, "max_blur_streak_frames": 10}],
            face_blur_enabled=True,
            face_blur_style="ai_face_3d",
        )
        self.assertEqual(g3["status"], "BLOCK")
        self.assertAlmostEqual(g3["metrics"]["blur_ratio_on_face_frames"], 0.45, places=4)

        # 2. UI & Backend wiring invariants
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="ai-review-modal"', html_src)
        self.assertIn('id="auto-qa-gate-mode"', html_src)
        self.assertIn('id="chk-qa-local-only"', html_src)
        self.assertIn("openOutputAiReviewModal(", html_src)
        self.assertIn("overrideBlockedAttention(", html_src)
        self.assertIn("🤖 MiHu Agent Review", html_src)

        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn("class PipelineGateBlockedError", app_src)
        self.assertIn('@app.post("/api/outputs/ai-review")', app_src)
        self.assertIn('@app.get("/api/outputs/qa-contact-sheet")', app_src)
        self.assertIn("override_qa_gate", app_src)

    def test_v1192_config_parity_contract(self) -> None:
        from html.parser import HTMLParser
        import json as _json
        import subprocess as _sp
        import webapp.app as _app

        html_path = SCRIPTS_DIR / "webapp" / "static" / "index.html"
        html = html_path.read_text(encoding="utf-8")

        class _ModalExtractor(HTMLParser):
            def __init__(self, target_id: str) -> None:
                super().__init__()
                self.target_id = target_id
                self.depth = 0
                self.in_modal = False
                self.ids: list[str] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                ad = dict(attrs)
                if not self.in_modal and ad.get("id") == self.target_id:
                    self.in_modal = True
                    self.depth = 1
                    return
                if self.in_modal:
                    if tag not in ("input", "img", "br", "hr", "meta", "link", "source"):
                        self.depth += 1
                    if tag in ("input", "select", "textarea") and ad.get("id"):
                        self.ids.append(str(ad["id"]))

            def handle_endtag(self, tag: str) -> None:
                if self.in_modal and tag not in ("input", "img", "br", "hr", "meta", "link", "source"):
                    self.depth -= 1
                    if self.depth <= 0:
                        self.in_modal = False

        parser = _ModalExtractor("auto-pipeline-modal")
        parser.feed(html)
        modal_dom_ids = set(parser.ids)
        self.assertGreaterEqual(len(modal_dom_ids), 100)

        # Evaluate canonical registry declarations directly via Node
        start_idx = html.find("const MODAL_FIELD_REGISTRY = [")
        end_idx = html.find("function _setModalElVal(", start_idx)
        self.assertGreater(start_idx, 0)
        self.assertGreater(end_idx, start_idx)
        decl_js = html[start_idx:end_idx] + "\nconsole.log(JSON.stringify({reg: MODAL_FIELD_REGISTRY, special: MODAL_SPECIAL_CONTROL_IDS, uiOnly: MODAL_UI_ONLY_CONTROL_IDS}));"
        node_out = _sp.check_output(["node", "-e", decl_js], text=True, encoding="utf-8")
        meta = _json.loads(node_out)
        reg = meta["reg"]
        reg_ids = {r["elId"] for r in reg}
        special_ids = set(meta["special"])
        ui_only_ids = set(meta["uiOnly"])

        # 1) Every HTML control in #auto-pipeline-modal MUST be classified (no orphan controls)
        accounted = reg_ids | special_ids | ui_only_ids
        orphans = sorted(modal_dom_ids - accounted)
        stale = sorted(accounted - modal_dom_ids)
        self.assertEqual(orphans, [], f"Unregistered modal controls found (add to MODAL_FIELD_REGISTRY/SPECIAL/UI_ONLY): {orphans}")
        self.assertEqual(stale, [], f"Registry references missing DOM IDs: {stale}")

        # 2) Registry keys match backend OneClickPipelineReq & PIPELINE_DEFAULT_KEYS
        req_fields = set(_app.OneClickPipelineReq.model_fields.keys())
        default_keys = set(_app.PIPELINE_DEFAULT_KEYS)
        for spec in reg:
            k = spec["key"]
            if spec.get("saveInDefaults"):
                self.assertIn(k, default_keys, f"saveInDefaults key missing in PIPELINE_DEFAULT_KEYS: {k}")
                self.assertIn(k, req_fields, f"saveInDefaults key missing in OneClickPipelineReq: {k}")
            if spec.get("saveInProject"):
                self.assertIn(k, req_fields, f"saveInProject key missing in OneClickPipelineReq: {k}")

        # 3) Must survive _req_for_project() without silent drop or crash
        base_req = _app.OneClickPipelineReq(project_ids=["proj_a"], pipeline_category="long_vlog")
        test_patch = {
            "qa_gate_mode": "warn_only",
            "qa_local_only": True,
            "expressive_voice_mode": "vieneu",
            "enable_extra_overlays": True,
            "enable_channel_hud": True,
            "allow_ai_overlap": True,
            "secondary_voice_accent": "north",
            "disclaimer_text": "Lưu ý thử nghiệm",
        }
        base_req.project_configs["proj_a"] = test_patch
        proj_req = _app._req_for_project(base_req, "proj_a", True)
        for pk, pv in test_patch.items():
            self.assertEqual(getattr(proj_req, pk), pv, f"_req_for_project dropped/altered {pk}")

        # 4) loadLongformClips must never call undefined local setVal(
        lf_s = html.find("async function loadLongformClips(")
        lf_e = html.find("function getPortraitLandscapeConfig(", lf_s)
        self.assertGreater(lf_s, 0)
        self.assertGreater(lf_e, lf_s)
        lf_body = html[lf_s:lf_e]
        self.assertNotIn("setVal(", lf_body, "loadLongformClips must use global _setModalElVal/_applyRegistryFieldsToDom, not undefined setVal(")
        self.assertIn("_applyRegistryFieldsToDom(", lf_body)

    def test_v1193_emotion_tag_strip_compact_placement_and_auto_critic(self) -> None:
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        html_src = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        # 1. Per-sentence inline cue promotion runs before stripping for Gemini/TTS
        self.assertIn("# Promote inline vocal cue tags into sentence_emotion BEFORE stripping", lf_src)
        # 2. Gap compression retries ALL story chapters (not just final chapter) with 0.62 & 0.35 scales
        self.assertIn("if ch_idx not in (0, 999) and (rejected or len(baseline) < len(ch_blocks)) and ch_blocks:", lf_src)
        self.assertIn("_scales = (0.62, 0.35) if _use_dense_sched else (0.62,)", lf_src)
        # 3. Step 5 post-render auto-runs Gate 5 AI Critic when qa_gate_mode != "off"
        self.assertIn("run_critic=bool(_post_critic_caller is not None)", app_src)
        self.assertIn("_qa_mode_post != \"off\"", app_src)
        # 4. Kho Video card surfaces compact AI Review summary strip with direct Xem chi tiết action
        self.assertIn("📋 Xem chi tiết", html_src)
        self.assertIn("qa.critic_summary", html_src)

    def test_v1194_golden_moments_visual_guard_clip_cap_and_ass_mute(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import golden_moments as gm
        import narration_coverage as nc

        # 1. Pure visual Brief ("Có cảnh nữ đầm đầu video đen xinh, khen nhẹ nhàng tinh tế")
        # must NOT activate Golden Moments or match raw garbled Whisper speech
        vis_note = "Có cảnh nữ đầm đầu video đen xinh, khen nhẹ nhàng tinh tế."
        hints = gm.extract_must_keep_hints(vis_note)
        self.assertFalse(hints["active"], f"Visual-only brief should not activate Golden Moments: {hints}")
        clips = [
            {"order": i + 1, "rel_path": f"c_{i + 1:02d}.mp4", "abs_path": f"/tmp/v1194/c_{i + 1:02d}.mp4", "duration_sec": 20.0}
            for i in range(12)
        ]
        intel = {
            clips[0]["abs_path"]: {
                "speech_segments": [{"start": 1.0, "end": 7.0, "text": "em mặc đầm đen đầu video xinh quá nè trời"}],
                "foreground_v2": [[1.0, 7.0, "voice"]],
            }
        }
        self.assertEqual(gm.find_golden_moments(clips, intel, vis_note), [])

        # 2. Garbled repetitive Whisper loop MUST be rejected even with explicit speech brief
        speech_note = "Có đoạn nói đi kì không bà anh."
        self.assertTrue(gm.extract_must_keep_hints(speech_note)["active"])
        intel_garbled = {
            clips[2]["abs_path"]: {
                "speech_segments": [
                    {"start": 2.0, "end": 9.0, "text": "Đi kì không? Đi kì không? Đi kì không? Bà anh đi hay rồi Bà anh đi hay rồi"}
                ],
                "foreground_v2": [[2.0, 9.0, "voice"]],
            }
        }
        self.assertEqual(gm.find_golden_moments(clips, intel_garbled, speech_note), [])

        # 3. 15-clip timeline with 1 huge 180s clip + 14 normal 15s clips caps huge clip & redistributes budget
        dom_clips = [
            {"order": 1, "rel_path": "huge_01.mp4", "abs_path": "/tmp/v1194_dom/huge_01.mp4", "duration_sec": 180.0},
            *[
                {"order": i + 2, "rel_path": f"norm_{i + 1:02d}.mp4", "abs_path": f"/tmp/v1194_dom/norm_{i + 1:02d}.mp4", "duration_sec": 15.0}
                for i in range(14)
            ],
        ]
        with (
            patch.object(lf, "analyze_project_media_intel", return_value={}),
            patch.object(lf, "_snap_segments_to_speech_pauses", return_value=None),
            patch.object(lf, "_pick_best_visual_start", side_effect=lambda p, lo, hi, d: lo),
            patch.object(lf.vlog_cuts, "source_samples", return_value=None),
        ):
            dom_plan = lf.build_longform_timeline_plan(
                dom_clips,
                target_duration_sec=120.0,
                close_duration=True,
                overview_enabled=False,
                target_shot_sec=3.0,
            )
        huge_segs = [s for s in dom_plan["segments"] if s["source"] == "huge_01.mp4"]
        huge_dur = sum(float(s["duration"]) for s in huge_segs)
        total_dur = sum(float(s["duration"]) for s in dom_plan["segments"])
        self.assertLessEqual(huge_dur, 15.5, f"huge_01.mp4 should be capped <= 15.5s, got {huge_dur:.2f}s")
        self.assertLessEqual(len(huge_segs), 4, f"huge_01.mp4 should be <= 4 shots, got {len(huge_segs)}")
        self.assertGreaterEqual(total_dur, 105.0, f"Redistributed timeline should stay >= 105s, got {total_dur:.2f}s")

        # 4. flexible_status with eligible_sec evaluates against achievable capacity; legacy call unchanged
        fs_elig = nc.flexible_status([(5.0, 91.0)], 123.0, "nonstop", eligible_sec=92.0)
        self.assertTrue(fs_elig["target_met"])
        self.assertLess(fs_elig["effective_target_pct"], 78.0)
        fs_legacy = nc.flexible_status([(5.0, 91.0)], 123.0, "nonstop")
        self.assertFalse(fs_legacy["target_met"])
        self.assertNotIn("effective_target_pct", fs_legacy)

        # 5. srt_to_ass_file mute_windows suppresses cues overlapping banner windows
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            srt_p = root / "in.srt"
            ass_p = root / "out.ass"
            srt_p.write_text(
                "1\n00:00:02,000 --> 00:00:04,500\nCâu đầu ngoài banner\n\n"
                "2\n00:00:10,500 --> 00:00:13,500\nCâu giữa trùng banner\n\n"
                "3\n00:00:16,000 --> 00:00:18,500\nCâu cuối sau banner\n",
                encoding="utf-8",
            )
            lf.srt_to_ass_file(srt_p, ass_p, mute_windows=[(10.0, 14.0)])
            ass_txt = ass_p.read_text(encoding="utf-8")
            self.assertIn("Câu đầu", ass_txt)
            self.assertNotIn("Câu giữa trùng banner", ass_txt)
            self.assertIn("Câu cuối", ass_txt)

    def test_v1196_photo_cards_protected_from_longform_save_and_ui_sync(self) -> None:
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from webapp import app as webapp_app

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "p_pc"
            pc_dir = proj / "04_workspace" / "photo_cards"
            pc_dir.mkdir(parents=True, exist_ok=True)
            (pc_dir / "pc_test_1.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 64)

            with patch.object(webapp_app, "get_project_root", return_value=proj):
                saved_pc = webapp_app.api_save_project_photo_cards(
                    "p_pc",
                    {"photo_cards": [{"id": "pc_test_1", "filename": "pc_test_1.jpg", "enabled": True}]},
                )
                self.assertEqual(len(saved_pc["photo_cards"]), 1)

                # Generic modal form save passing stale photo_cards: [] MUST NOT wipe saved photo cards
                res = webapp_app.api_longform_save(
                    webapp_app.LongformStateSaveReq(
                        project_id="p_pc",
                        config={"vlog_title": "New Title", "photo_cards": []},
                    )
                )
                self.assertTrue(res["ok"])
                disk_cfg = json.loads((proj / "04_workspace" / "longform_config.json").read_text(encoding="utf-8-sig"))
                self.assertEqual(disk_cfg["vlog_title"], "New Title")
                self.assertEqual(len(disk_cfg["photo_cards"]), 1)
                self.assertEqual(disk_cfg["photo_cards"][0]["filename"], "pc_test_1.jpg")

        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        # 1. Global change auto-save excludes #wrap-photo-cards
        self.assertIn("#shortform-projects-box, #wrap-photo-cards", html)
        # 2. Both saveCurrentProjectConfig and saveProjectCastConfigNow strip photo_cards
        self.assertGreaterEqual(html.count("delete savePayload.photo_cards;"), 2)
        # 3. loadLongformClips immediately refreshes photo cards badge & list
        lf_s = html.find("async function loadLongformClips(")
        lf_e = html.find("function getPortraitLandscapeConfig(", lf_s)
        self.assertIn("loadProjectPhotoCards(pid)", html[lf_s:lf_e])
        # 4. Sync helper & race-condition guard exist
        self.assertIn("function _syncPhotoCardsState(", html)
        self.assertIn("if (seq !== _photoCardsLoadSeq || pid !== _activePhotoCardsPid()) return;", html)

    def test_v1197_ae_smart_headline_spotlight_remap_dual_collage_and_mihu_agent(self) -> None:
        import ae_motion_fx as ae
        import narration_coverage as nc

        # 1. smart_vi_headline preserves Vietnamese compound words ("NHÂN VIÊN", "CẮT CẢNH")
        h1 = ae.smart_vi_headline("Tưởng đâu toàn nhân viên gương mẫu.")
        self.assertNotEqual(h1, "TƯỞNG ĐÂU TOÀN NHÂN")
        self.assertIn("NHÂN VIÊN", h1)
        h2 = ae.smart_vi_headline("Ủa alo, cắt cảnh tới sảnh tiệc liền!")
        self.assertNotIn("ALO CẮT", h2)
        self.assertTrue(ae.is_truncated_vi_headline("TƯỞNG ĐÂU TOÀN NHÂN"))
        self.assertFalse(ae.is_truncated_vi_headline("TƯỞNG ĐÂU TOÀN NHÂN VIÊN"))
        self.assertTrue(ae.is_truncated_vi_headline("ỦA ALO, CẮT"))

        # 2. Portrait-in-16:9 coordinate remapping keeps tracking ring inside centered pillarbox [34..66%]
        remapped = ae.remap_track_points_for_canvas(
            [{"t": 0.0, "x": 20.0, "y": 40.0}, {"t": 1.0, "x": 80.0, "y": 45.0}],
            src_w=1080, src_h=1920, target_w=1920, target_h=1080, layout_mode="fit",
        )
        self.assertGreater(remapped[0]["x"], 34.0)
        self.assertLess(remapped[0]["x"], 66.0)
        self.assertAlmostEqual(remapped[0]["x"], 40.5, delta=0.5)
        self.assertGreater(remapped[1]["x"], 34.0)
        self.assertLess(remapped[1]["x"], 66.0)

        # 3. Remotion TSX upgrades: no black dimming veil in Spotlight, side-by-side dual_collage
        rem_dir = SCRIPTS_DIR.parent / "remotion_studio" / "src" / "templates" / "vlog"
        spot_tsx = (rem_dir / "VlogAeSpotlight.tsx").read_text(encoding="utf-8")
        self.assertNotIn("rgba(4, 7, 15, 0.44)", spot_tsx)
        self.assertIn("ZERO dark dimming veil", spot_tsx)
        stk_tsx = (rem_dir / "VlogStickerOverlay.tsx").read_text(encoding="utf-8")
        self.assertIn("display: 'flex', alignItems: 'flex-start', gap: gapPx", stk_tsx)
        self.assertNotIn("left: 118", stk_tsx)

        # 4. Flexible nonstop budget trimmed to avoid 16-turn overflow
        plan = {
            "target_duration_sec": 120.0,
            "main_window": [2.0, 118.0],
            "chapters": [
                {"index": 1, "start_sec": 2.0, "end_sec": 42.0},
                {"index": 2, "start_sec": 42.0, "end_sec": 82.0},
                {"index": 3, "start_sec": 82.0, "end_sec": 118.0},
            ],
        }
        budgets = nc.flexible_budget(plan, "nonstop", [], tight=True, words_per_sec=4.65)
        for ch_i, b in budgets.items():
            self.assertLessEqual(b["target_turns"], 13, f"Ch{ch_i} budget too dense: {b}")

        # 5. UI rebranded cleanly to MiHu Agent while preserving modal ID
        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("🤖 MiHu Agent · Review Video", html)
        self.assertIn("🤖 MiHu Agent Review", html)
        self.assertIn('id="ai-review-modal"', html)

    def test_v1198_apply_plan_segment_edits_time_locked(self) -> None:
        import longform_vlog as lf

        plan = {
            "target_duration_sec": 12.0,
            "segments": [
                {
                    "source": "A.mp4", "abs_path": "/tmp/A.mp4",
                    "start": 5.0, "end": 8.0, "duration": 3.0,
                    "clip_duration_sec": 20.0, "hold_room": 12.0,
                    "timeline_start": 0.0, "timeline_end": 3.0,
                    "chapter_index": 1, "has_speech": True,
                },
                {
                    "source": "B.mp4", "abs_path": "/tmp/B.mp4",
                    "start": 1.0, "end": 4.0, "duration": 3.0,
                    "clip_duration_sec": 10.0, "hold_room": 6.0,
                    "timeline_start": 3.0, "timeline_end": 6.0,
                    "chapter_index": 1, "has_speech": True,
                },
                {
                    "source": "C.mp4", "abs_path": "/tmp/C.mp4",
                    "start": 2.0, "end": 5.0, "duration": 3.0,
                    "clip_duration_sec": 4.0, "hold_room": 0.0,
                    "timeline_start": 6.0, "timeline_end": 9.0,
                    "chapter_index": 2, "has_speech": False,
                },
                {
                    "source": "D.mp4", "abs_path": "/tmp/D.mp4",
                    "start": 0.0, "end": 3.0, "duration": 3.0,
                    "clip_duration_sec": 5.0, "hold_room": 0.0,
                    "timeline_start": 9.0, "timeline_end": 12.0,
                    "chapter_index": 2, "has_speech": False,
                },
            ],
        }
        raw_clips = [
            {"name": "E.mp4", "abs_path": "/tmp/E.mp4", "duration_sec": 15.0, "used_count": 0},
            {"name": "F.mp4", "abs_path": "/tmp/F.mp4", "duration_sec": 18.0, "used_count": 0},
        ]
        # 1) swap clamping (request start_sec beyond clip_duration - seg_dur)
        # 2) delete_fill seg 2 -> ripple_extend_prev from seg 1 (A.mp4 has 12s tail room)
        # 3) delete_fill seg 3 -> no neighbor in ch2 has room, auto_broll picks E.mp4/F.mp4
        edits = [
            {"segment_index": 4, "action": "swap", "abs_path": "/tmp/F.mp4", "source": "F.mp4", "start_sec": 99.0, "clip_duration_sec": 18.0},
            {"segment_index": 2, "action": "delete_fill"},
            {"segment_index": 3, "action": "delete_fill"},
        ]
        patched, p_idx, log = lf.apply_plan_segment_edits(plan, edits, raw_clips)
        self.assertEqual(p_idx, {2, 3, 4})
        self.assertEqual(len(log), 3)

        # Exact 0.00s timeline invariance across all segments
        for orig_s, new_s in zip(plan["segments"], patched["segments"]):
            self.assertEqual(orig_s["duration"], new_s["duration"])
            self.assertEqual(orig_s["timeline_start"], new_s["timeline_start"])
            self.assertEqual(orig_s["timeline_end"], new_s["timeline_end"])
            self.assertEqual(orig_s["chapter_index"], new_s["chapter_index"])
        self.assertAlmostEqual(sum(s["duration"] for s in patched["segments"]), 12.0, places=3)

        # Swap clamped cleanly to 18.0 - 3.0 = 15.0
        self.assertEqual(patched["segments"][3]["source"], "F.mp4")
        self.assertEqual(patched["segments"][3]["start"], 15.0)
        self.assertTrue(patched["segments"][3]["mute_audio"])
        self.assertFalse(patched["segments"][3]["has_speech"])

        # Seg 2 rippled from prev neighbor A.mp4 starting at 8.0
        self.assertEqual(patched["segments"][1]["source"], "A.mp4")
        self.assertEqual(patched["segments"][1]["start"], 8.0)
        self.assertTrue(patched["segments"][1]["mute_audio"])
        log_by_idx = {x["segment_index"]: x for x in log}
        self.assertEqual(log_by_idx[2]["strategy"], "ripple_extend_prev")

        # Seg 3 auto-filled from diverse raw clip pool (E.mp4 or F.mp4, not C.mp4)
        self.assertIn(patched["segments"][2]["source"], ("E.mp4", "F.mp4"))
        self.assertEqual(log_by_idx[3]["strategy"], "auto_broll")
        self.assertTrue(patched["segments"][2]["mute_audio"])

    def test_v1198_voice_script_and_segments_endpoints(self) -> None:
        import json as _json
        from pathlib import Path as _Path
        import tempfile as _tf
        from unittest import mock as _mock
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            root = _Path(tmp) / "proj_v1198"
            raw_dir = root / "02_video_tho"
            ws_dir = root / "04_workspace"
            out_dir = root / "05_output"
            raw_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)
            mp4_name = "VLOG_test_v1198.mp4"
            (out_dir / mp4_name).write_bytes(b"fake_mp4")
            (raw_dir / "clip_a.mp4").write_bytes(b"a" * 100)
            (raw_dir / "clip_b.mp4").write_bytes(b"b" * 100)
            snap_dir = ws_dir / "_render_snapshots" / "VLOG_test_v1198"
            snap_dir.mkdir(parents=True)
            (snap_dir / "base_video.mp4").write_bytes(b"v" * 10000)

            chapters = {
                "dialogue_cast": {"A": {"name": "Nhu", "emoji": "🎙️"}, "B": {"name": "Tuyen", "emoji": "😏"}},
                "chapters": [
                    {
                        "index": 1,
                        "chapter_title": "Mo man",
                        "narration_blocks": [
                            {"speaker": "A", "text": "[hắng giọng] Báo cáo hiện trường nha.", "emotion": "dramatic", "delivery": "strong"},
                            {"speaker": "B", "text": "[cười] Thiệt luôn hả trời!", "emotion": "amused", "delivery": "fast"},
                            {"speaker": "A", "text": "Câu này bị bỏ qua nè.", "emotion": "neutral"},
                        ],
                    }
                ],
            }
            plan = {
                "target_duration_sec": 8.0,
                "aspect_ratio": "16:9",
                "segments": [
                    {"source": "clip_a.mp4", "abs_path": str(raw_dir / "clip_a.mp4"), "start": 1.0, "end": 5.0, "duration": 4.0, "clip_duration_sec": 12.0, "timeline_start": 0.0, "timeline_end": 4.0, "chapter_index": 1, "has_speech": False},
                    {"source": "clip_b.mp4", "abs_path": str(raw_dir / "clip_b.mp4"), "start": 2.0, "end": 6.0, "duration": 4.0, "clip_duration_sec": 15.0, "timeline_start": 4.0, "timeline_end": 8.0, "chapter_index": 1, "has_speech": True},
                ],
            }
            render_hist = {
                mp4_name: {
                    "duration_sec": 8.0,
                    "aspect_ratio": "16:9",
                    "ae_overlay_events": [
                        {"kind": "subject_popout", "start_sec": 4.5, "end_sec": 6.8, "mid_sec": 5.6, "headline": "TEST"},
                    ],
                    "narration_coverage": {
                        "line_records": [
                            {"chapter": 1, "line": 1, "speaker": "A", "emotion": "dramatic", "start_sec": 0.5, "duration_sec": 2.5, "requested_engine": "gemini_tts", "actual_engine": "gemini_tts", "actual_voice_id": "gemini:Kore"},
                            {"chapter": 1, "line": 2, "speaker": "B", "emotion": "amused", "start_sec": 4.2, "duration_sec": 2.8, "requested_engine": "gemini_tts", "actual_engine": "edge_tts", "actual_voice_id": "edge:vi-VN-NamMinhNeural"},
                        ],
                        "missing_turn_reasons": [
                            {"chapter": 1, "line": 3, "speaker": "A", "reason": "timing_conflict"},
                        ],
                    },
                }
            }
            (snap_dir / "chapters.json").write_text(_json.dumps(chapters, ensure_ascii=False), encoding="utf-8")
            (snap_dir / "plan.json").write_text(_json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            (snap_dir / "render_spec.json").write_text(_json.dumps({"aspect_ratio": "16:9"}, ensure_ascii=False), encoding="utf-8")
            (ws_dir / "render_history.json").write_text(_json.dumps(render_hist, ensure_ascii=False), encoding="utf-8")
            st_a = (raw_dir / "clip_a.mp4").stat()
            st_b = (raw_dir / "clip_b.mp4").stat()
            (ws_dir / "raw_meta_cache.json").write_text(_json.dumps({
                f"clip_a.mp4|{st_a.st_size}|{int(st_a.st_mtime)}": {"duration_sec": 12.0, "width": 1920, "height": 1080},
                f"clip_b.mp4|{st_b.st_size}|{int(st_b.st_mtime)}": {"duration_sec": 15.0, "width": 1080, "height": 1920},
            }), encoding="utf-8")

            with _mock.patch.object(_app, "get_project_root", return_value=root):
                vs = _app.api_get_output_voice_script(project_id="proj_v1198", name=mp4_name)
                sg = _app.api_get_output_segments(project_id="proj_v1198", name=mp4_name)

            self.assertTrue(vs["ok"])
            self.assertEqual(vs["summary"]["total_scripted"], 3)
            self.assertEqual(vs["summary"]["placed_count"], 2)
            self.assertEqual(vs["summary"]["missing_count"], 1)
            self.assertEqual(vs["summary"]["tagged_count"], 2)
            self.assertEqual(vs["summary"]["fallback_count"], 1)
            # Inline tag [hắng giọng] promotes from legacy dramatic -> throat_clear
            self.assertEqual(vs["lines"][0]["effective_emotion"], "throat_clear")
            # Edge fallback flagged cleanly
            self.assertTrue(vs["lines"][1]["fallback_lost_emotion"])
            self.assertIn("throat_clear", vs["plain_text_export"])
            self.assertIn("FALLBACK_EDGE", vs["plain_text_export"])

            self.assertTrue(sg["ok"])
            self.assertTrue(sg["has_base_video"])
            self.assertEqual(len(sg["segments"]), 2)
            self.assertEqual(len(sg["segments"][0]["overlapping_lines"]), 1)
            self.assertIn("subject_popout", sg["segments"][1]["ae_overlay_warning"])
            self.assertTrue(sg["segments"][1]["has_speech"])
            self.assertEqual(len(sg["raw_clips"]), 2)

    def test_v1198_surgical_splice_patch_indices(self) -> None:
        import subprocess as _sp
        from pathlib import Path as _Path
        import tempfile as _tf
        from unittest import mock as _mock
        import longform_vlog as lf

        with _tf.TemporaryDirectory() as tmp:
            tdir = _Path(tmp)
            rb_vid = tdir / "base_video.mp4"
            rb_vid.write_bytes(b"base" * 3000)
            save_base = tdir / "new_base.mp4"
            out_mp4 = tdir / "out.mp4"
            clip_p = tdir / "clip.mp4"
            clip_p.write_bytes(b"clip" * 500)
            plan = {
                "target_duration_sec": 9.0,
                "target_resolution": [1280, 720],
                "aspect_ratio": "16:9",
                "quality_preset": "720p",
                "segments": [
                    {"source": "clip.mp4", "abs_path": str(clip_p), "start": 0.0, "end": 3.0, "duration": 3.0, "timeline_start": 0.0, "timeline_end": 3.0, "chapter_index": 1},
                    {"source": "clip.mp4", "abs_path": str(clip_p), "start": 4.0, "end": 7.0, "duration": 3.0, "timeline_start": 3.0, "timeline_end": 6.0, "chapter_index": 1, "mute_audio": True},
                    {"source": "clip.mp4", "abs_path": str(clip_p), "start": 8.0, "end": 11.0, "duration": 3.0, "timeline_start": 6.0, "timeline_end": 9.0, "chapter_index": 1},
                ],
            }
            recorded_cmds: list[list[str]] = []

            def _fake_run(cmd, *args, **kwargs):
                recorded_cmds.append([str(x) for x in cmd])
                out_path = _Path(str(cmd[-1]))
                if out_path.suffix.lower() in (".mkv", ".mp4"):
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_bytes(b"vid" * 2000)
                return _sp.CompletedProcess(cmd, 0, "", "")

            with _mock.patch.object(lf, "_run_cancellable_subprocess", side_effect=_fake_run), \
                 _mock.patch.object(lf, "find_binary", return_value="ffmpeg"), \
                 _mock.patch.object(lf, "_has_audio_stream", return_value=False), \
                 _mock.patch.object(lf, "probe_duration", return_value=9.0), \
                 _mock.patch.object(lf, "_audit_av_sync", return_value={"ok": True, "video_dur": 9.0, "audio_dur": 0.0, "expected_dur": 9.0, "av_drift_sec": 0.0, "tl_drift_sec": 0.0}):
                lf.render_longform_ffmpeg_vlog(
                    plan=plan,
                    voice_wav=None,
                    srt_path=None,
                    bgm_path=None,
                    output_mp4=out_mp4,
                    keep_clip_audio=False,
                    reuse_base_video_path=rb_vid,
                    patch_segment_indices={2},
                    save_base_video_path=save_base,
                )

            # Exactly 1 patched segment cut (seg_0002), 2 untouched slices from base_video, and 1 concat
            seg_cuts = [c for c in recorded_cmds if _Path(c[-1]).name.startswith("seg_")]
            slices = [c for c in recorded_cmds if _Path(c[-1]).name.startswith("slice_")]
            concats = [c for c in recorded_cmds if "concat" in c]
            self.assertEqual(len(seg_cuts), 1)
            self.assertIn("seg_0002.mkv", _Path(seg_cuts[0][-1]).name)
            self.assertEqual(len(slices), 2)
            self.assertIn("slice_0001_0001.mkv", _Path(slices[0][-1]).name)
            self.assertIn("slice_0003_0003.mkv", _Path(slices[1][-1]).name)
            self.assertEqual(len(concats), 1)
            self.assertTrue(save_base.exists())
            self.assertTrue(out_mp4.exists())

    def test_v1199_sticker_face_crop_and_from_project_api(self) -> None:
        import asyncio as _asyncio
        import io as _io
        from pathlib import Path as _Path
        import tempfile as _tf
        from unittest import mock as _mock
        from fastapi import HTTPException as _HTTPExc
        from PIL import Image as _Image
        import sticker_studio as _ss
        import sticker_background as _sb
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            troot = _Path(tmp)
            proj_root = troot / "proj_stk"
            best_dir = proj_root / "05_output" / "best_photos"
            card_dir = proj_root / "04_workspace" / "photo_cards"
            stk_dir = troot / "stickers"
            best_dir.mkdir(parents=True)
            card_dir.mkdir(parents=True)
            stk_dir.mkdir(parents=True)

            # Create a crisp solid-white image with a colored circle subject
            img = _Image.new("RGB", (400, 400), (255, 255, 255))
            for y in range(100, 300):
                for x in range(120, 280):
                    img.putpixel((x, y), (40, 120, 210))
            buf = _io.BytesIO()
            img.save(buf, format="PNG")
            (best_dir / "sample_best.png").write_bytes(buf.getvalue())
            (card_dir / "card_01.png").write_bytes(buf.getvalue())

            # Test direct crop_box + effect saving isolated in stk_dir
            made = _ss.create_diecut_sticker(
                buf.getvalue(),
                "face_crop_test.png",
                stickers_dir=stk_dir,
                border_px=8,
                background_mode="solid",
                quality="fast",
                crop_box=(0.15, 0.15, 0.85, 0.85),
                effect="bounce_squash",
            )
            self.assertEqual(made["effect"], "bounce_squash")
            self.assertTrue((stk_dir / made["filename"]).is_file())
            # Verify effects metadata persisted
            eff_map = _ss.load_sticker_effects(stk_dir)
            self.assertEqual(eff_map.get(made["filename"]), "bounce_squash")

            # Verify detect_faces_for_crop returns clean list (no crash on synthetic image)
            faces = _sb.detect_faces_for_crop(img)
            self.assertIsInstance(faces, list)

            with _mock.patch.object(_app, "get_project_root", return_value=proj_root), \
                 _mock.patch.object(_ss, "DIR_CUSTOM_STICKERS", stk_dir):
                imgs_res = _app.api_stickers_project_images(project_id="proj_stk")
                self.assertTrue(imgs_res["ok"])
                kinds = {x["source_kind"] for x in imgs_res["images"]}
                self.assertIn("best_photos", kinds)
                self.assertIn("photo_cards", kinds)

                # Path traversal must be rejected
                with self.assertRaises(_HTTPExc):
                    _app._resolve_project_sticker_image(proj_root, "../../etc/passwd")

                # from-project endpoint creates sticker into mocked stk_dir
                fp_res = _asyncio.run(_app.api_stickers_from_project({
                    "project_id": "proj_stk",
                    "items": [{"rel_path": "05_output/best_photos/sample_best.png", "crop_box": [0.1, 0.1, 0.9, 0.9], "label": "from_proj"}],
                    "border_px": 10,
                    "background_mode": "solid",
                    "quality": "fast",
                    "effect": "pop_shake",
                }))
                self.assertTrue(fp_res["ok"])
                self.assertEqual(len(fp_res["created"]), 1)
                self.assertEqual(fp_res["created"][0]["effect"], "pop_shake")
                self.assertTrue((stk_dir / fp_res["created"][0]["filename"]).is_file())

    def test_v1199_style_presets_v2_crud_metrics_and_prompt(self) -> None:
        import inspect as _inspect
        import subprocess as _sp
        from pathlib import Path as _Path
        import tempfile as _tf
        from unittest import mock as _mock
        import style_presets as _sp_mod
        import longform_vlog as _lf
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            pdir = _Path(tmp) / "style_presets"
            fake_vid = _Path(tmp) / "ref.mp4"
            fake_vid.write_bytes(b"mp4")

            # Mock ffprobe/ffmpeg for deterministic local metric measurement
            def _fake_subproc(cmd, *args, **kwargs):
                cmd_s = " ".join(str(x) for x in cmd)
                if "ffprobe" in cmd_s:
                    return _sp.CompletedProcess(cmd, 0, '{"streams":[{"width":1080,"height":1920}],"format":{"duration":"30.0"}}', "")
                # Simulate 14 scene cuts (~2.0s avg shot -> fast)
                stderr = "\n".join(f"pts_time:{i * 2.1:.2f}" for i in range(1, 15))
                return _sp.CompletedProcess(cmd, 0, "", stderr)

            transcript = " ".join(["từ"] * 105)  # 3.5 wps -> nonstop
            with _mock.patch.object(_sp_mod.subprocess, "run", side_effect=_fake_subproc), \
                 _mock.patch.object(_sp_mod, "_sample_dominant_accent_hex", return_value="#14B8A6"):
                metrics = _sp_mod.measure_reference_video_metrics(fake_vid, "ffmpeg", "ffprobe", transcript_text=transcript)

            self.assertEqual(metrics["aspect_ratio"], "9:16")
            self.assertEqual(metrics["cut_count"], 14)
            self.assertEqual(metrics["recommended_cut_pace"], "fast")
            self.assertEqual(metrics["recommended_pacing_preset"], "nonstop")
            self.assertEqual(metrics["recommended_accent_color"], "#14B8A6")

            saved = _sp_mod.save_style_preset({
                "name": "Vlog Cà Khịa Test",
                "target_format": "both",
                "metrics": metrics,
                "director_dna": {
                    "hook_formula": "Đập câu cà khịa ngay giây 0.5",
                    "dialogue_tone": "Tưng tửng kiểu hội bạn thân",
                },
                "recommended_config": {"content_vibe": "pov_comedy", "cut_pace": "fast", "pacing_preset": "nonstop"},
            }, presets_dir=pdir)
            pid = saved["id"]
            self.assertEqual(len(_sp_mod.list_style_presets(presets_dir=pdir)), 1)
            loaded = _sp_mod.load_style_preset(pid, presets_dir=pdir)
            self.assertEqual(loaded["name"], "Vlog Cà Khịa Test")
            prompt_blk = _sp_mod.format_style_preset_prompt_block(pid, presets_dir=pdir)
            self.assertIn("STYLE DNA V2 ĐÃ CHỌN", prompt_blk)
            self.assertIn("Đập câu cà khịa", prompt_blk)
            self.assertTrue(_sp_mod.delete_style_preset(pid, presets_dir=pdir))
            self.assertIsNone(_sp_mod.load_style_preset(pid, presets_dir=pdir))

            # Verify Config Parity & generate_longform_chapter_script accepts style_preset_id
            self.assertIn("style_preset_id", _app.OneClickPipelineReq.model_fields)
            self.assertIn("style_preset_id", _inspect.signature(_lf.generate_longform_chapter_script).parameters)
            base_req = _app.OneClickPipelineReq(project_ids=["p1"], pipeline_category="long_vlog", project_configs={"p1": {"style_preset_id": "abc_style"}})
            eff = _app._req_for_project(base_req, "p1", False)
            self.assertEqual(eff.style_preset_id, "abc_style")

    def test_v1199_merged_project_tab_and_7_nav_items(self) -> None:
        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        # 7 main nav buttons (tab8, tab6, tab7, tab2, tab11, tab9, tab10) + btn-nav-more
        self.assertIn('data-tab="tab8" onclick="switchTab(\'tab8\')" class="tab-btn active', html)
        self.assertNotIn('data-tab="tab1"', html)
        # Merged blocks exist inside tab8 section
        t8_start = html.index('<section id="tab8"')
        t8_end = html.index('</section>', t8_start)
        t8_html = html[t8_start:t8_end]
        for expected_id in ('id="tab1-upload-input"', 'id="tab1-smb-bar"', 'id="tab1-face-privacy-card"', 'id="dl-urls"', 'id="tab8-raw-list"'):
            self.assertIn(expected_id, t8_html, f"Missing merged control {expected_id} inside #tab8")
        # New Sticker picker & Style DNA v2 UI controls present
        for expected in ('id="tab11-proj-picker-wrap"', 'id="tab11-face-crop-stage"', 'id="st2-presets-grid"', 'id="auto-style-preset"'):
            self.assertIn(expected, html)

    def test_v11910_resolve_tweak_photo_cards_and_swap_passes_overlays(self) -> None:
        import json as _json
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        import webapp.app as _app
        import longform_vlog as _lf
        from PIL import Image as _Image

        with _tf.TemporaryDirectory() as tmp:
            root = _Path(tmp) / "fake_proj"
            ws = root / "04_workspace"
            out_dir = root / "05_output"
            raw_dir = root / "02_video_tho"
            pc_dir = ws / "photo_cards"
            snap_dir = ws / "_render_snapshots" / "sample_out"
            for d in (ws, out_dir, raw_dir, pc_dir, snap_dir):
                d.mkdir(parents=True, exist_ok=True)

            # Create tiny fake media files
            src_mp4 = out_dir / "sample_out.mp4"
            src_mp4.write_bytes(b"0" * 16384)
            base_mp4 = snap_dir / "base_video.mp4"
            base_mp4.write_bytes(b"0" * 16384)
            raw_a = raw_dir / "clip_a.mp4"
            raw_b = raw_dir / "clip_b.mp4"
            raw_a.write_bytes(b"0" * 4096)
            raw_b.write_bytes(b"0" * 4096)
            card_img = pc_dir / "card1.png"
            _Image.new("RGB", (60, 80), (100, 150, 200)).save(card_img)

            # 1) Direct helper unit checks
            self.assertEqual(
                _app._resolve_tweak_photo_cards({"disable_photo_cards": True, "photo_cards": [{"filename": "card1.png"}]}, ws),
                [],
            )
            direct_cards = _app._resolve_tweak_photo_cards({"photo_cards": [{"filename": "card1.png", "enabled": True}]}, ws)
            self.assertEqual(len(direct_cards), 1)
            self.assertEqual(direct_cards[0]["filename"], "card1.png")
            self.assertAlmostEqual(float(direct_cards[0]["aspect"]), 0.75, places=2)

            # Fallback to longform_config.json when spec has no photo_cards
            (ws / "longform_config.json").write_text(
                _json.dumps({"photo_cards": [{"filename": "card1.png", "caption": "Kỷ niệm", "enabled": True}]}),
                encoding="utf-8",
            )
            fb_cards = _app._resolve_tweak_photo_cards({}, ws)
            self.assertEqual(len(fb_cards), 1)
            self.assertEqual(fb_cards[0]["caption"], "Kỷ niệm")

            # 2) Full swap_segments flow passes photo_cards, photo_cards_dir & sticker_inventory
            import source_audio as _sa
            plan = {
                "aspect_ratio": "16:9",
                "duration_sec": 6.0,
                "clip_rules_revision": _sa.rule_digest(_sa.clip_rules(root)),
                "segments": [
                    {"index": 1, "source": "clip_a.mp4", "abs_path": str(raw_a), "start_sec": 0.0, "end_sec": 3.0, "duration_sec": 3.0},
                    {"index": 2, "source": "clip_a.mp4", "abs_path": str(raw_a), "start_sec": 3.0, "end_sec": 6.0, "duration_sec": 3.0},
                ],
            }
            snap = {
                "dir": snap_dir,
                "plan": plan,
                "chapters": {"chapters": [], "visual_direction": {}},
                "spec": {"aspect_ratio": "16:9", "photo_cards": [{"filename": "card1.png", "caption": "FromSnap", "enabled": True}]},
                "base_video": base_mp4,
                "voice_wav": None,
                "srt_path": None,
                "bgm_path": None,
                "main_clean_video": None,
            }
            captured_ov_kwargs: dict = {}

            def _fake_render_ov(**kwargs):
                captured_ov_kwargs.update(kwargs)
                return []

            def _fake_render_ff(**kwargs):
                out_p = _Path(kwargs["output_mp4"])
                out_p.write_bytes(b"1" * 16384)
                return {"duration_sec": 6.0}

            fake_stickers = [{"filename": "me.png", "effect": "wiggle", "url": "/assets/stickers/me.png"}]
            fake_catalog = [
                {"name": "clip_a.mp4", "rel_path": "02_video_tho/clip_a.mp4", "duration_sec": 10.0},
                {"name": "clip_b.mp4", "rel_path": "02_video_tho/clip_b.mp4", "duration_sec": 10.0},
            ]
            import sticker_studio as _ss
            with (
                _mock.patch.object(_app, "get_project_root", return_value=root),
                _mock.patch.object(_app, "_load_longform_render_snapshot", return_value=snap),
                _mock.patch.object(_app, "_load_raw_clips_catalog", return_value=fake_catalog),
                _mock.patch.object(_ss, "list_custom_stickers", return_value=fake_stickers),
                _mock.patch.object(_app, "_save_longform_render_snapshot", return_value=True),
                _mock.patch.object(_app, "_attach_output_assets", return_value={"ok": True}),
                _mock.patch.object(_lf, "render_vlog_remotion_overlays", side_effect=_fake_render_ov),
                _mock.patch.object(_lf, "render_longform_ffmpeg_vlog", side_effect=_fake_render_ff),
            ):
                res = _app._execute_quick_tweak_output({
                    "project_id": "fake_proj",
                    "output_name": "sample_out.mp4",
                    "tweak_mode": "swap_segments",
                    "edits": [{"segment_index": 1, "action": "swap", "rel_path": "02_video_tho/clip_b.mp4", "start_sec": 0.0, "clip_duration_sec": 10.0}],
                })
            self.assertTrue(res.get("ok"))
            self.assertEqual(len(captured_ov_kwargs.get("photo_cards") or []), 1)
            self.assertEqual(captured_ov_kwargs["photo_cards"][0]["caption"], "FromSnap")
            self.assertEqual(_Path(captured_ov_kwargs["photo_cards_dir"]), ws / "photo_cards")
            self.assertEqual(captured_ov_kwargs.get("sticker_inventory"), fake_stickers)

    def test_v11910_short_planner_direct_style_preset_id(self) -> None:
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        import webapp.app as _app
        import style_presets as _sp

        self.assertIn("style_preset_id", _app.GeminiWorkshopPlanReq.model_fields)
        self.assertIn("style_preset_id", _app.AgyWorkshopPlanReq.model_fields)

        with _tf.TemporaryDirectory() as tmp:
            pdir = _Path(tmp) / "presets"
            ws = _Path(tmp) / "ws"
            ws.mkdir(parents=True, exist_ok=True)
            saved = _sp.save_style_preset({
                "name": "Story Cafe Nhẹ",
                "target_format": "short_tiktok",
                "metrics": {"avg_shot_sec": 2.1, "measured_wps": 3.1, "aspect_ratio": "9:16"},
                "director_dna": {"hook_formula": "Mở bằng câu hỏi tình huống 1 giây"},
            }, presets_dir=pdir)
            orig_fmt = _sp.format_style_preset_prompt_block
            with (
                _mock.patch.object(_app, "DIR_WORKSPACE", ws),
                _mock.patch.object(_sp, "format_style_preset_prompt_block", side_effect=lambda pid: orig_fmt(pid, presets_dir=pdir)),
            ):
                p_brand = _app._build_three_option_planner_prompt(
                    brief={"product_name": "Demo"},
                    raw_meta_lines="- source: a.mp4 | duration: 10s",
                    product_note="",
                    style_guide="",
                    frames_summary="",
                    target_dur=30.0,
                    preserve_clips=True,
                    short_content_mode="brand_brief",
                    style_preset_id=saved["id"],
                )
                p_story = _app._build_three_option_planner_prompt(
                    brief={},
                    raw_meta_lines="- source: a.mp4 | duration: 10s",
                    product_note="Chiều đi uống cafe",
                    style_guide="",
                    frames_summary="",
                    target_dur=30.0,
                    preserve_clips=True,
                    short_content_mode="story_note",
                    style_preset_id=saved["id"],
                )
            self.assertIn("STYLE DNA V2 ĐÃ CHỌN: Story Cafe Nhẹ", p_brand)
            self.assertIn("Mở bằng câu hỏi tình huống 1 giây", p_brand)
            self.assertIn("STYLE DNA V2 ĐÃ CHỌN: Story Cafe Nhẹ", p_story)
            self.assertIn("Mở bằng câu hỏi tình huống 1 giây", p_story)

    def test_v11910_sticker_upload_passes_effect(self) -> None:
        import asyncio as _asyncio
        import io as _io
        from unittest import mock as _mock
        from starlette.datastructures import UploadFile as _UploadFile
        import sticker_studio as _ss
        import webapp.app as _app

        captured: dict = {}

        def _fake_create(raw, hint, **kwargs):
            captured.update(kwargs)
            return {"id": "custom:demo.png", "filename": "demo.png", "url": "/assets/stickers/demo.png", "effect": kwargs.get("effect")}

        uf = _UploadFile(filename="demo.png", file=_io.BytesIO(b"\x89PNG\r\n\x1a\nfake"))
        with (
            _mock.patch.object(_ss, "create_diecut_sticker", side_effect=_fake_create),
            _mock.patch.object(_ss, "list_custom_stickers", return_value=[]),
        ):
            res = _asyncio.run(
                _app.api_upload_sticker(file=uf, border_px=12, background_mode="auto", quality="auto", effect="pop_shake")
            )
        self.assertTrue(res.get("ok"))
        self.assertEqual(captured.get("effect"), "pop_shake")

    def test_v11910_html_no_duplicate_ids_and_shared_sticker_effect(self) -> None:
        import re as _re
        html = (SCRIPTS_DIR / "webapp" / "static" / "index.html").read_text(encoding="utf-8")
        # Check no duplicate id="..." on key IDs (and disk cards split cleanly between tab7/tab8)
        ids = _re.findall(r'\bid="([^"]+)"', html)
        for key_id in (
            "tab7-disk-usage-card", "tab7-disk-status-badge", "tab7-disk-bar",
            "tab8-disk-usage-card", "tab8-disk-status-badge", "tab8-disk-bar",
            "tab11-sticker-effect", "st2-edit-box",
        ):
            self.assertEqual(ids.count(key_id), 1, f"Expected id='{key_id}' exactly once, got {ids.count(key_id)}")
        # tab11-sticker-effect must sit OUTSIDE/BEFORE <details id="tab11-proj-picker-wrap">
        self.assertLess(html.index('id="tab11-sticker-effect"'), html.index('id="tab11-proj-picker-wrap"'))
        # uploadTab1Files & startDownload refresh tab8 raw list
        self.assertIn("loadTab8RawVideos(upPid, true)", html)
        self.assertIn("loadTab8RawVideos(dlPid, true)", html)
        # Unused cbJson removed
        self.assertNotIn("const cbJson =", html)

    def test_v120_ae_15_cutout_suite_locks_removed_and_qa_parity(self) -> None:
        import ae_motion_fx as _ae
        import longform_vlog as _lf
        import video_qa as _vqa

        root_dir = SCRIPTS_DIR.parent
        vlog_dir = root_dir / "remotion_studio" / "src" / "templates" / "vlog"
        types_src = (vlog_dir / "types.ts").read_text(encoding="utf-8")
        root_src = (root_dir / "remotion_studio" / "src" / "Root.tsx").read_text(encoding="utf-8")
        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        vqa_src = (SCRIPTS_DIR / "video_qa.py").read_text(encoding="utf-8")

        # 1) 15 cutout styles & zero hard vibe lock
        self.assertEqual(len(_ae.ALL_AE_CUTOUT_STYLES), 15)
        self.assertEqual(len(_ae._NO_POPOUT_VIBES), 0)

        new_comps = (
            ("VlogAeComicHalftone", "comic_halftone", "ae_comic_halftone_"),
            ("VlogAeGlassReceipt", "glass_receipt", "ae_glass_receipt_"),
            ("VlogAeSpotlightDossier", "spotlight_dossier", "ae_dossier_"),
            ("VlogAeCameraViewfinder", "camera_viewfinder", "ae_viewfinder_"),
            ("VlogAeBreakingNews", "breaking_news", "ae_breaking_news_"),
            ("VlogAeScrapbookTape", "scrapbook_tape", "ae_scrapbook_"),
            ("VlogAeCinemaLetterbox", "cinema_letterbox", "ae_cinema_letterbox_"),
        )
        for comp_name, style_key, mute_prefix in new_comps:
            self.assertTrue((vlog_dir / f"{comp_name}.tsx").is_file(), f"Missing {comp_name}.tsx")
            self.assertIn(f"{comp_name}Props", types_src)
            self.assertIn(f'id="{comp_name}"', root_src)
            self.assertIn(style_key, _ae.ALL_AE_CUTOUT_STYLES)
            self.assertIn(f'"{comp_name}"', lf_src)
            self.assertIn(mute_prefix, _lf.FULLSCREEN_AE_MUTE_PREFIXES)

        # 2) Refined cinematic vibes stay tasteful (no comic/neon)
        cin_pool = _ae.select_cutout_styles_for_vibe("cinematic_deep", "test_seed")
        self.assertGreaterEqual(len(cin_pool), 5)
        self.assertNotIn("comic_halftone", cin_pool)
        self.assertNotIn("neon_hud", cin_pool)
        self.assertNotIn("breaking_news", cin_pool)
        comedy_pool = _ae.select_cutout_styles_for_vibe("pov_comedy", "test_seed")
        self.assertEqual(len(comedy_pool), 15)

        # 3) minimal unlocked, ASS mute uses FULLSCREEN_AE_MUTE_PREFIXES, smart_vi_headline replaces hard slices
        self.assertIn('_want_mid_ae = (not _serious_fx and stk_mode in ("minimal", "normal", "rich", "meme"))', lf_src)
        self.assertIn("for k in FULLSCREEN_AE_MUTE_PREFIXES", lf_src)
        self.assertIn("_gw_title = _ae_fx.smart_vi_headline(_raw_gw", lf_src)
        self.assertIn("_ch_t_smart = _ae_fx.smart_vi_headline(_ch_t", lf_src)
        self.assertIn('_record_ae_event("glitch_whip"', lf_src)
        self.assertIn('_record_ae_event("lower_third"', lf_src)
        self.assertIn('_record_ae_event("triptych"', lf_src)
        self.assertIn('_record_ae_event("kinetic_quote"', lf_src)
        self.assertIn('_record_ae_event("flash_compare"', lf_src)
        self.assertIn('_record_ae_event("stat_counter"', lf_src)

        # 4) MiHu Agent inspects expanded AE event count
        self.assertIn("ae_overlay_events[:24]", vqa_src)
        self.assertIn("eff_ae_events[:18]", vqa_src)
        self.assertTrue(hasattr(_vqa, "evaluate_gate4_media"))

    def test_v1201_sticker_large_48mp_auto_downscale_and_crop_first(self) -> None:
        import io as _io
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        from PIL import Image as _Image
        import sticker_studio as _ss
        import sticker_background as _sb

        # Build a 5000x4200 (21 MP > old 20 MP hard block!) synthetic PNG in memory
        big = _Image.new("RGBA", (5000, 4200), (255, 255, 255, 0))
        buf = _io.BytesIO()
        big.save(buf, format="PNG")
        big_bytes = buf.getvalue()

        captured_sizes: list[tuple[int, int]] = []

        def _fake_cutout(img, mode="auto"):
            captured_sizes.append(img.size)
            return img, {"method": "alpha"}

        with _tf.TemporaryDirectory() as tmp:
            sdir = _Path(tmp) / "stickers"
            with _mock.patch.object(_sb, "cutout", side_effect=_fake_cutout):
                # 1) Full-frame >20MP downscales cleanly <= 2400px & <= 6MP
                res_full = _ss.create_diecut_sticker(big_bytes, "big_full.png", stickers_dir=sdir, background_mode="auto")
                self.assertTrue(res_full["filename"].endswith(".png"))
                self.assertLessEqual(max(captured_sizes[-1]), 2400)
                self.assertLessEqual(captured_sizes[-1][0] * captured_sizes[-1][1], 6_000_000)

                # 2) Cropping a person (25%x40%) from 21MP preserves crisp cropped size before downscaling
                res_crop = _ss.create_diecut_sticker(
                    big_bytes, "big_person.png", stickers_dir=sdir, background_mode="auto",
                    crop_box=(0.1, 0.1, 0.35, 0.5),
                )
                self.assertTrue(res_crop["filename"].endswith(".png"))
                self.assertEqual(captured_sizes[-1], (1250, 1680))

        # 3) Backend upload limit raised to 50MB and from-project caches raw reads + caps at 24
        app_src = (SCRIPTS_DIR / "webapp" / "app.py").read_text(encoding="utf-8")
        self.assertIn("50 * 1024 * 1024", app_src)
        self.assertIn("items = items[:24]", app_src)
        self.assertIn("raw_cache: dict[str, tuple[bytes, str]] = {}", app_src)

    def test_v1201_ae_rejects_back_turned_and_mid_sentence_truncation(self) -> None:
        import ae_motion_fx as _ae

        # 1) Mid-sentence chop blocked when allow_mid_chop=False (prevents "CÔNG TY TỔ CHỨC SÁT")
        self.assertEqual(
            _ae.smart_vi_headline("Công ty tổ chức sát Tết quá trời luôn", max_words=5, max_chars=30, fallback="", allow_mid_chop=False),
            "",
        )
        self.assertTrue(_ae.is_truncated_vi_headline("CÔNG TY TỔ CHỨC SÁT"))
        # Short complete clause still works
        self.assertEqual(
            _ae.smart_vi_headline("Tiệc tất niên quá cháy!", max_words=5, max_chars=30, fallback="", allow_mid_chop=False),
            "TIỆC TẤT NIÊN QUÁ CHÁY",
        )
        # Default allow_mid_chop=True preserved for backward compatibility
        self.assertTrue(bool(_ae.smart_vi_headline("Hội bạn thân vui hết nấc cùng nhau", max_words=4, max_chars=26)))

        # 2) Redesigned ScrapbookTape & RippedPaperCutout render real bgSrc inside frame + ui_v bumped
        root_dir = SCRIPTS_DIR.parent
        sb_src = (root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeScrapbookTape.tsx").read_text(encoding="utf-8")
        rp_src = (root_dir / "remotion_studio" / "src" / "templates" / "vlog" / "VlogAeRippedPaperCutout.tsx").read_text(encoding="utf-8")
        self.assertGreaterEqual(sb_src.count("staticFile(bgSrc)"), 2)
        self.assertGreaterEqual(rp_src.count("staticFile(bgSrc)"), 2)

        lf_src = (SCRIPTS_DIR / "longform_vlog.py").read_text(encoding="utf-8")
        self.assertIn("speaker_card_blocked.append((max(0.0, float(st_s) - 0.12)", lf_src)
        self.assertIn("face_to_fg < 0.022", (SCRIPTS_DIR / "ae_motion_fx.py").read_text(encoding="utf-8"))
        self.assertIn('f"ae_ripped_paper_{_ripped_papers_rendered + 1:02d}.webm"', lf_src)
        self.assertIn('"ui_v": 3', lf_src)

    def test_v1202_srt_to_ass_overlap_mute_trims_and_hides_ae_window(self) -> None:
        import tempfile as _tf
        from pathlib import Path as _Path
        import longform_vlog as _lf

        # Pure interval trimming helper
        # Leading partial overlap: 32.12 -> 33.32 vs AE (32.90, 34.50) => keeps 32.12 -> 32.84
        self.assertEqual(
            _lf._trim_subtitle_interval_against_mute_windows(32.12, 33.32, [(32.90, 34.50)]),
            [(32.12, 32.84)],
        )
        # Fully covered cue inside AE window => empty
        self.assertEqual(
            _lf._trim_subtitle_interval_against_mute_windows(33.32, 34.42, [(32.90, 34.50)]),
            [],
        )
        # Trailing partial overlap: 34.20 -> 35.40 vs AE (32.90, 34.50) => keeps 34.56 -> 35.40
        self.assertEqual(
            _lf._trim_subtitle_interval_against_mute_windows(34.20, 35.40, [(32.90, 34.50)]),
            [(34.56, 35.4)],
        )
        # End-to-end srt_to_ass_file consumes _trim_subtitle_interval_against_mute_windows
        with _tf.TemporaryDirectory() as tmp:
            srt_p = _Path(tmp) / "test.srt"
            ass_p = _Path(tmp) / "test.ass"
            srt_p.write_text(
                "1\n00:00:32,120 --> 00:00:33,320\nCông ty tổ chức sát\n\n"
                "2\n00:00:33,320 --> 00:00:34,420\nvách, mướn luôn phòng\n\n"
                "3\n00:00:34,200 --> 00:00:35,400\nnghỉ cho đỡ cảnh kẹt\n\n"
                "4\n00:00:36,000 --> 00:00:37,200\nNghe sang lắm luôn\n",
                encoding="utf-8",
            )
            _lf.srt_to_ass_file(srt_p, ass_p, mute_windows=[(32.90, 34.50)])
            ass_txt = ass_p.read_text(encoding="utf-8")
            self.assertIn("Công ty tổ chức sát", ass_txt)
            self.assertNotIn("0:00:33.32", ass_txt)  # clipped before AE start 32.90
            self.assertNotIn("vách, mướn luôn phòng", ass_txt)  # fully inside AE muted
            self.assertIn("0:00:34.56,0:00:35.40", ass_txt)  # trailing slice kept after 34.50
            self.assertIn("cảnh kẹt", ass_txt)
            self.assertIn("Nghe sang lắm luôn", ass_txt)  # untouched cue kept

    def test_v1202_fast_tweak_queue_summary_and_enqueue_metadata(self) -> None:
        import json as _json
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            proj_root = _Path(tmp) / "proj_demo"
            snap_dir = proj_root / "04_workspace" / "_render_snapshots" / "VLOG_120s_16x9_4K_comedy_1"
            snap_dir.mkdir(parents=True, exist_ok=True)
            (snap_dir / "plan.json").write_text(_json.dumps({"target_duration_sec": 120.4}), encoding="utf-8")
            (snap_dir / "render_spec.json").write_text(
                _json.dumps({"aspect_ratio": "16:9", "content_vibe": "pov_comedy", "quality_preset": "4k"}),
                encoding="utf-8",
            )
            # Legacy persisted job with default 30s / 9:16 / learned_dna fields
            legacy_req = _app.OneClickPipelineReq(
                pipeline_category="long_vlog",
                project_ids=["proj_demo"],
                vlog_title="VLOG_120s_16x9_4K_comedy_1.mp4",
                fast_tweak_payload={
                    "project_id": "proj_demo",
                    "output_name": "VLOG_120s_16x9_4K_comedy_1.mp4",
                    "tweak_mode": "swap_segments",
                    "overwrite_original": False,
                    "enqueue": True,
                    "edits": [{"segment_index": 48, "action": "swap", "source": "IMG_1017.MOV"}],
                },
            )
            with _mock.patch.object(_app, "get_project_root", return_value=proj_root):
                sm = _app._job_summary({"id": "abc123", "project_id": "proj_demo", "project_name": "proj_demo", "req": legacy_req})
                self.assertTrue(sm["is_fast_tweak"])
                self.assertEqual(sm["fast_tweak_mode"], "swap_segments")
                self.assertEqual(sm["fast_tweak_output_name"], "VLOG_120s_16x9_4K_comedy_1.mp4")
                self.assertEqual(sm["fast_tweak_edits_count"], 1)
                self.assertFalse(sm["fast_tweak_overwrite"])
                self.assertEqual(sm["fast_tweak_label"], "Đổi/Xóa 1 cảnh")
                self.assertAlmostEqual(sm["duration_sec"], 120.4, places=1)
                self.assertEqual(sm["aspect_ratio"], "16:9")
                self.assertEqual(sm["content_vibe"], "pov_comedy")
                self.assertEqual(sm["quality_preset"], "4k")

                captured_reqs: list = []
                with _mock.patch.object(_app, "api_pipeline_run_all", side_effect=lambda q: (captured_reqs.append(q), {"pending_queue": []})[1]):
                    res = _app.api_quick_tweak_output({
                        "project_id": "proj_demo",
                        "output_name": "VLOG_120s_16x9_4K_comedy_1.mp4",
                        "tweak_mode": "swap_segments",
                        "enqueue": True,
                        "edits": [{"segment_index": 12, "action": "delete_fill"}],
                    })
                self.assertTrue(res["ok"])
                self.assertTrue(res["queued"])
                self.assertEqual(len(captured_reqs), 1)
                self.assertAlmostEqual(captured_reqs[0].target_duration_sec, 120.4, places=1)
                self.assertEqual(captured_reqs[0].aspect_ratio, "16:9")
                self.assertEqual(captured_reqs[0].content_vibe, "pov_comedy")
                self.assertIn("Đổi/Xóa 1 cảnh", captured_reqs[0].vlog_title)

    def test_v1202_swap_segments_overlay_cache_reuse_and_invalidation(self) -> None:
        import json as _json
        import os as _os
        import tempfile as _tf
        from pathlib import Path as _Path
        import longform_vlog as _lf
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            ws = _Path(tmp) / "ws"
            ov_src = _Path(tmp) / "ov_src"
            ov_src.mkdir(parents=True, exist_ok=True)
            ae1 = ov_src / "ae_scrapbook_01.webm"
            ae2 = ov_src / "ae_mag_cover_01.webm"
            spk = ov_src / "speaker_turn_0_a.webm"
            for f in (ae1, ae2, spk):
                f.write_bytes(b"X" * 1200)
            (ov_src / "speaker_turn_0_a_props.json").write_text("{}", encoding="utf-8")
            ov_list = [
                {"path": ae1, "start_sec": 30.0, "duration_sec": 2.0},
                {"path": ae2, "start_sec": 98.0, "duration_sec": 2.2},
                {"path": spk, "start_sec": 10.0, "duration_sec": 4.0},
            ]
            # Create 4 snapshots and confirm overlays_cache keeps only 3 newest
            for idx in range(4):
                sd = _app._save_longform_render_snapshot(
                    ws, f"out_{idx}.mp4",
                    plan={"target_duration_sec": 120.0},
                    chapter_script={},
                    voice_wav=None, srt_path=None,
                    render_spec={"ae_overlay_events": [{"start_sec": 98.0, "style": "mag_cover"}]},
                    overlays_cache_dir=ov_src,
                    overlays_list=ov_list,
                    max_heavy_snapshots=3,
                )
                self.assertIsNotNone(sd)
                ov_c = sd / "overlays_cache"
                t = 1700000000 + idx * 10
                _os.utime(ov_c, (t, t))
            kept_dirs = list((ws / "_render_snapshots").glob("*/overlays_cache"))
            self.assertEqual(len(kept_dirs), 3)
            self.assertFalse((ws / "_render_snapshots" / "out_0" / "overlays_cache").exists())

            snap = _app._load_longform_render_snapshot(ws, "out_3.mp4")
            self.assertIsNotNone(snap)
            self.assertIsNotNone(snap["overlays_cache_dir"])
            self.assertEqual(len(snap["overlays_manifest"]), 3)
            oc_dir = snap["overlays_cache_dir"]
            reuse_in = [{**m, "path": oc_dir / m["filename"]} for m in snap["overlays_manifest"]]
            kept_ae, dropped_ae = _lf.filter_reusable_ae_overlays(reuse_in, invalidated_windows=[(98.53, 100.35)])
            self.assertEqual([_Path(x["path"]).name for x in kept_ae], ["ae_scrapbook_01.webm"])
            self.assertEqual([_Path(x["path"]).name for x in dropped_ae], ["ae_mag_cover_01.webm"])
            self.assertIsInstance(dropped_ae[0].get("ae_event"), dict)

    def test_v1203_swap_segments_zero_loss_fallback_without_base_video(self) -> None:
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        import longform_vlog as _lf
        import sticker_studio as _ss
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            p_root = _Path(tmp) / "proj"
            ws = p_root / "04_workspace"
            out_dir = p_root / "05_output"
            raw_dir = p_root / "02_video_tho"
            for d in (ws, out_dir, raw_dir):
                d.mkdir(parents=True, exist_ok=True)
            src_mp4 = out_dir / "sample_out.mp4"
            src_mp4.write_bytes(b"V" * 2048)
            clip_b = raw_dir / "clip_b.mp4"
            clip_b.write_bytes(b"C" * 2048)
            voice_wav = ws / "tts_voice.wav"
            voice_wav.write_bytes(b"W" * 2048)
            srt_p = ws / "tts_voice.srt"
            srt_p.write_text("1\n00:00:00,000 --> 00:00:02,000\nXin chao\n", encoding="utf-8")

            snap = {
                "plan": {
                    "target_duration_sec": 4.0,
                    "segments": [
                        {"index": 1, "source": "clip_a.mp4", "abs_path": str(raw_dir / "clip_a.mp4"), "start": 0.0, "end": 4.0, "duration": 4.0, "timeline_start": 0.0, "timeline_end": 4.0, "chapter_index": 1},
                    ],
                },
                "chapters": {"video_title": "Demo"},
                "spec": {"aspect_ratio": "9:16", "content_vibe": "pov_comedy", "voice_preset": "gemini_leda"},
                "voice_wav": voice_wav,
                "srt_path": srt_p,
                "base_video": None,  # Simulated pruned base_video after rendering multiple vibes!
                "overlays_cache_dir": None,
                "overlays_manifest": [],
            }
            fake_catalog = [{"name": "clip_b.mp4", "rel_path": "02_video_tho/clip_b.mp4", "abs_path": str(clip_b), "duration_sec": 10.0}]
            ov_kwargs: dict = {}
            ff_kwargs: dict = {}

            def _fake_ov(**kw):
                ov_kwargs.update(kw)
                if callable(kw.get("progress_cb")):
                    kw["progress_cb"](2, 4)
                return []

            def _fake_ff(**kw):
                ff_kwargs.update(kw)
                _Path(kw["output_mp4"]).write_bytes(b"M" * 4096)
                if callable(kw.get("progress_cb")):
                    kw["progress_cb"](1, 1)
                return {"ok": True}

            with (
                _mock.patch.object(_app, "get_project_root", return_value=p_root),
                _mock.patch.object(_app, "_load_longform_render_snapshot", return_value=snap),
                _mock.patch.object(_app, "_load_raw_clips_catalog", return_value=fake_catalog),
                _mock.patch.object(_ss, "list_custom_stickers", return_value=[]),
                _mock.patch.object(_app, "_save_longform_render_snapshot", return_value=True),
                _mock.patch.object(_app, "_attach_output_assets", return_value={"ok": True}),
                _mock.patch.object(_app, "_update_pipeline"),
                _mock.patch.object(_lf, "render_vlog_remotion_overlays", side_effect=_fake_ov),
                _mock.patch.object(_lf, "render_longform_ffmpeg_vlog", side_effect=_fake_ff),
            ):
                res = _app._execute_quick_tweak_output({
                    "project_id": "proj",
                    "output_name": "sample_out.mp4",
                    "tweak_mode": "swap_segments",
                    "edits": [{"segment_index": 1, "action": "swap", "rel_path": "02_video_tho/clip_b.mp4", "start_sec": 0.0, "clip_duration_sec": 10.0}],
                })
            self.assertTrue(res.get("ok"))
            # Full zero-loss rebuild: base_video=None -> reuse_base=None, patch_segment_indices=None, voice_wav preserved!
            self.assertIsNone(ff_kwargs.get("reuse_base_video_path"))
            self.assertIsNone(ff_kwargs.get("patch_segment_indices"))
            self.assertEqual(ff_kwargs.get("voice_wav"), voice_wav)
            self.assertEqual(ff_kwargs.get("srt_path"), srt_p)
            self.assertTrue(callable(ov_kwargs.get("progress_cb")))
            self.assertTrue(callable(ov_kwargs.get("resource_cb")))
            self.assertTrue(callable(ff_kwargs.get("progress_cb")))
            self.assertTrue(callable(ff_kwargs.get("resource_cb")))

    def test_v1203_smart_snapshot_retention_cleans_orphans_and_preserves_multi_vibe_aspect(self) -> None:
        import json as _json
        import os as _os
        import tempfile as _tf
        from pathlib import Path as _Path
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            p_root = _Path(tmp) / "proj"
            ws = p_root / "04_workspace"
            out_dir = p_root / "05_output"
            snaps = ws / "_render_snapshots"
            out_dir.mkdir(parents=True, exist_ok=True)
            snaps.mkdir(parents=True, exist_ok=True)

            # 1) Create an orphan snapshot (no mp4 in 05_output and no plan.json, old mtime)
            orphan = snaps / "orphan_tweak_old"
            orphan.mkdir(parents=True, exist_ok=True)
            (orphan / "base_video.mp4").write_bytes(b"O" * 10000)
            _os.utime(orphan / "base_video.mp4", (1700000000, 1700000000))

            # 2) Create 4 live outputs across 4 distinct (vibe, aspect_ratio) combos + 1 older duplicate
            combos = [
                ("c_old_dup", "pov_comedy", "16:9", 1700000100),
                ("c_comedy_16x9", "pov_comedy", "16:9", 1700000200),
                ("c_comedy_9x16", "pov_comedy", "9:16", 1700000300),
                ("c_travel_16x9", "travel_vlog", "16:9", 1700000400),
                ("c_travel_9x16", "travel_vlog", "9:16", 1700000500),
            ]
            for stem, vibe, ar, ts in combos:
                (out_dir / f"{stem}.mp4").write_bytes(b"V" * 2048)
                sd = snaps / stem
                sd.mkdir(parents=True, exist_ok=True)
                (sd / "plan.json").write_text(_json.dumps({"target_duration_sec": 60.0}), encoding="utf-8")
                (sd / "render_spec.json").write_text(_json.dumps({"content_vibe": vibe, "aspect_ratio": ar}), encoding="utf-8")
                (sd / "base_video.mp4").write_bytes(b"B" * 10000)
                (sd / "overlays_cache").mkdir(exist_ok=True)
                (sd / "overlays_cache" / "ov.webm").write_bytes(b"X" * 1000)
                _os.utime(sd / "base_video.mp4", (ts, ts))
                _os.utime(sd / "overlays_cache", (ts, ts))

            stats = _app._prune_snapshot_heavy_caches(ws, keep_slots=2)
            self.assertEqual(stats["orphans_pruned"], 1)
            self.assertFalse((orphan / "base_video.mp4").exists())
            # Older duplicate pruned while all 4 distinct (vibe, aspect_ratio) combos stay intact!
            self.assertFalse((snaps / "c_old_dup" / "base_video.mp4").exists())
            for keep_stem in ("c_comedy_16x9", "c_comedy_9x16", "c_travel_16x9", "c_travel_9x16"):
                self.assertTrue((snaps / keep_stem / "base_video.mp4").is_file(), f"Missing {keep_stem}")
            # JSON metadata preserved even on pruned snapshot
            self.assertTrue((snaps / "c_old_dup" / "plan.json").is_file())

            # 3) _delete_single_output_file cleans heavy caches for deleted output
            ok, freed = _app._delete_single_output_file(p_root, "c_travel_9x16.mp4")
            self.assertTrue(ok)
            self.assertGreaterEqual(freed, 10000)
            self.assertFalse((snaps / "c_travel_9x16" / "base_video.mp4").exists())
            self.assertFalse((snaps / "c_travel_9x16" / "overlays_cache").exists())

            # 4) _resume_ov_dir_matches_aspect rejects 9:16 cache for 16:9 swap
            ov_port = _Path(tmp) / "ov_port"
            ov_land = _Path(tmp) / "ov_land"
            ov_port.mkdir()
            ov_land.mkdir()
            (ov_port / "chapter_01_props.json").write_text(_json.dumps({"isPortrait": True}), encoding="utf-8")
            (ov_land / "chapter_01_props.json").write_text(_json.dumps({"aspectRatio": "16:9"}), encoding="utf-8")
            self.assertFalse(_app._resume_ov_dir_matches_aspect(ov_port, "16:9"))
            self.assertTrue(_app._resume_ov_dir_matches_aspect(ov_port, "9:16"))
            self.assertTrue(_app._resume_ov_dir_matches_aspect(ov_land, "16:9"))
            self.assertFalse(_app._resume_ov_dir_matches_aspect(ov_land, "9:16"))

    def test_v1204_quick_tweak_records_history_av_audit_auto_480p_and_snapshot_fallback(self) -> None:
        import json as _json
        import tempfile as _tf
        from pathlib import Path as _Path
        from unittest import mock as _mock
        import longform_vlog as _lf
        import sticker_studio as _ss
        import webapp.app as _app

        with _tf.TemporaryDirectory() as tmp:
            p_root = _Path(tmp) / "proj"
            ws = p_root / "04_workspace"
            out_dir = p_root / "05_output"
            raw_dir = p_root / "02_video_tho"
            rev_dir = out_dir / "_review_480p"
            for d in (ws, out_dir, raw_dir, rev_dir):
                d.mkdir(parents=True, exist_ok=True)
            src_mp4 = out_dir / "orig_out.mp4"
            src_mp4.write_bytes(b"V" * 4096)
            stale_rev = _app._review_480_path(p_root, "orig_out.mp4")
            stale_rev.parent.mkdir(parents=True, exist_ok=True)
            stale_rev.write_bytes(b"R" * 4096)
            clip_b = raw_dir / "clip_b.mp4"
            clip_b.write_bytes(b"C" * 2048)
            voice_wav = ws / "tts_voice.wav"
            voice_wav.write_bytes(b"W" * 2048)
            srt_p = ws / "tts_voice.srt"
            srt_p.write_text("1\n00:00:00,000 --> 00:00:02,000\nXin chao\n", encoding="utf-8")

            src_hist = {
                "orig_out.mp4": {
                    "mode": "long_vlog",
                    "pipeline_category": "long_vlog",
                    "content_vibe": "pov_comedy",
                    "voice_preset": "gemini_leda_nu_hai",
                    "bgm_track": "longform_multi_bgm.wav",
                    "social_title": "YEP Vinhomes Hài",
                    "social_description": "Mô tả gốc",
                    "quality": "4k",
                    "aspect_ratio": "16:9",
                }
            }
            (ws / "render_history.json").write_text(_json.dumps(src_hist, ensure_ascii=False), encoding="utf-8")

            # 1) Test read-only snapshot fallback for an existing tweaked output missing from render_history.json
            tw_snap_dir = ws / "_render_snapshots" / "orig_out_tweak_legacy"
            tw_snap_dir.mkdir(parents=True, exist_ok=True)
            (tw_snap_dir / "render_spec.json").write_text(
                _json.dumps({
                    "source_output": "orig_out.mp4",
                    "aspect_ratio": "16:9",
                    "content_vibe": "pov_comedy",
                    "voice_preset": "gemini_leda_nu_hai",
                    "bgm_track": "longform_multi_bgm.wav",
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            fb_meta = _app._fallback_output_meta_from_snapshot(ws, "orig_out_tweak_legacy.mp4", src_hist)
            self.assertIsNotNone(fb_meta)
            self.assertEqual(fb_meta["pipeline_category"], "long_vlog")
            self.assertEqual(fb_meta["content_vibe"], "pov_comedy")
            self.assertEqual(fb_meta["voice_preset"], "gemini_leda_nu_hai")
            self.assertEqual(fb_meta["social_title"], "YEP Vinhomes Hài")
            self.assertEqual(fb_meta["social_description"], "Mô tả gốc")
            self.assertTrue(fb_meta["has_render_snapshot"])

            # 2) Test _execute_quick_tweak_output records render_history.json + av_audit + calls _render_auto_480p
            snap = {
                "plan": {
                    "target_duration_sec": 4.0,
                    "segments": [
                        {"index": 1, "source": "clip_a.mp4", "abs_path": str(raw_dir / "clip_a.mp4"), "start": 0.0, "end": 4.0, "duration": 4.0, "timeline_start": 0.0, "timeline_end": 4.0, "chapter_index": 1},
                    ],
                },
                "chapters": {"video_title": "Demo"},
                "spec": {"aspect_ratio": "16:9", "content_vibe": "pov_comedy", "voice_preset": "gemini_leda_nu_hai", "bgm_track": "longform_multi_bgm.wav"},
                "voice_wav": voice_wav,
                "srt_path": srt_p,
                "base_video": None,
                "overlays_cache_dir": None,
                "overlays_manifest": [],
            }
            fake_catalog = [{"name": "clip_b.mp4", "rel_path": "02_video_tho/clip_b.mp4", "abs_path": str(clip_b), "duration_sec": 10.0}]
            fake_audit = {"ok": True, "av_drift_sec": 0.01}
            auto_480_calls: list[tuple] = []

            def _fake_ff(**kw):
                _Path(kw["output_mp4"]).write_bytes(b"M" * 4096)
                return {"ok": True, "duration_sec": 4.02, "av_audit": fake_audit}

            def _fake_480(pr, fp):
                auto_480_calls.append((pr, fp, stale_rev.exists()))

            with (
                _mock.patch.object(_app, "get_project_root", return_value=p_root),
                _mock.patch.object(_app, "_load_longform_render_snapshot", return_value=snap),
                _mock.patch.object(_app, "_load_raw_clips_catalog", return_value=fake_catalog),
                _mock.patch.object(_ss, "list_custom_stickers", return_value=[]),
                _mock.patch.object(_app, "_save_longform_render_snapshot", return_value=True),
                _mock.patch.object(_app, "_attach_output_assets", side_effect=lambda pr, mp4, m: dict(m)),
                _mock.patch.object(_app, "_render_auto_480p", side_effect=_fake_480),
                _mock.patch.object(_app, "_update_pipeline"),
                _mock.patch.object(_lf, "render_vlog_remotion_overlays", return_value=[]),
                _mock.patch.object(_lf, "render_longform_ffmpeg_vlog", side_effect=_fake_ff),
            ):
                res = _app._execute_quick_tweak_output({
                    "project_id": "proj",
                    "output_name": "orig_out.mp4",
                    "tweak_mode": "swap_segments",
                    "overwrite_original": True,
                    "enqueue": True,
                    "edits": [{"segment_index": 1, "action": "swap", "rel_path": "02_video_tho/clip_b.mp4", "start_sec": 0.0, "clip_duration_sec": 10.0}],
                })
            self.assertTrue(res.get("ok"))
            saved_hist = _json.loads((ws / "render_history.json").read_text(encoding="utf-8-sig"))
            self.assertIn("orig_out.mp4", saved_hist)
            self.assertEqual(saved_hist["orig_out.mp4"]["av_audit"], fake_audit)
            self.assertEqual(saved_hist["orig_out.mp4"]["content_vibe"], "pov_comedy")
            self.assertEqual(saved_hist["orig_out.mp4"]["voice_preset"], "gemini_leda_nu_hai")
            self.assertEqual(len(auto_480_calls), 1)
            # Stale review_480 file must be deleted BEFORE regenerating 480p on overwrite_original=True
            self.assertFalse(auto_480_calls[0][2])


if __name__ == "__main__":
    unittest.main()
