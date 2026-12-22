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
        self.assertIn("if enable_motion_zoom else []", src)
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


if __name__ == "__main__":
    unittest.main()
