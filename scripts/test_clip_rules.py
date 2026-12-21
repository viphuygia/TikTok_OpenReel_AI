import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import longform_vlog as lf
import source_audio as sa
from mcp_server import catalog, plans
from webapp import app as api


class ClipRulesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "demo"
        self.raw = self.root / "02_video_tho"
        self.raw.mkdir(parents=True)
        self.a = self.raw / "a.mp4"
        self.b = self.raw / "b.mp4"
        self.a.write_bytes(b"a")
        self.b.write_bytes(b"b")
        self.enterContext(patch.object(api, "PROJECTS_DIR", self.root.parent))
        self.lock = self.enterContext(patch.object(api, "_get_project_lock_info", return_value={"locked": False}))
        self.enterContext(patch.object(api, "probe_media", return_value={"duration_sec": 5}))

    def call(self, names, **options):
        return api.api_clip_rules("demo", api.ClipRuleRequest(paths=names, **options))

    def save(self, names, **options):
        self.call(names, revision=self.call(names)["revision"], **options)

    def test_independent_visual_preference_and_bulk_audio(self):
        self.save(["a.mp4"], cut="30")
        self.save(["a.mp4","b.mp4"], mode="lower")
        a,b = self.call(["a.mp4","b.mp4"])["rules"]
        self.assertEqual(a["cut"], "30")
        self.assertNotIn("cut", b)
        self.save(["a.mp4"], cut="auto")
        self.assertFalse(sa.rule_for(sa.clip_rules(self.root),self.a))

    def test_preview_requires_same_review(self):
        ws = self.root / "04_workspace"
        ready = ws / "ready_for_openreel"
        ready.mkdir(parents=True)
        files = (ws / "_lf_step1_plan.json", ws / "_lf_step3_checkpoint.json", ws / "longform_chapters.json",
                 ready / "02_giong_doc_ai.wav", ready / "03_phu_de.srt")
        for f in files:
            f.write_bytes(b"demo")
        item = dict(status="error",project_id="demo",narration_review=dict(token=api._narration_review_token(*files)))
        with patch.object(api,"api_pipeline_history_get", return_value={"item":item}):
            self.assertEqual(api.api_review_voice("id").path,files[3])
            files[3].write_bytes(b"replaced")
            with self.assertRaises(api.HTTPException):
                api.api_review_voice("id")

    def test_acting_refs(self):
        import voice_engine as ve
        with patch.object(ve,"VOICE_PERSONAS_FILE",self.root/"persona.json"), patch.object(
                ve,"_discover_f5_voice_profiles",return_value=[dict(profile_id="happy",ref_audio="local.wav")]):
            ve.save_voice_persona("host",acting={"lively":"happy","warm":"missing"})
            ve.save_voice_persona("host",speaker_name="Example")
            self.assertEqual(ve.acting_refs("f5_profile:host"),{"lively":"local.wav"})
            ve.save_voice_persona("host",acting={})
            self.assertEqual(ve.acting_refs("f5_profile:host"),{})

    def test_batch_preserves_cuts_and_exclusion(self):
        names = ["a.mp4", "b.mp4"]
        revision = self.call(names)["revision"]
        self.save(names[:1], ranges=[[1, 2]], exclude=True)
        with self.assertRaises(api.HTTPException):
            self.call(names, revision=revision)
        self.save(names, mode="off")
        a, b = self.call(names)["rules"]
        self.assertTrue(a["exclude"])
        self.assertEqual(a["ranges"], [[1, 2]])
        self.assertFalse(b["allow_ai"])
        self.assertEqual(list(plans.files(self.root)), ["b.mp4"])
        self.b.rename(self.raw / "new.mp4")
        self.assertEqual(self.call(["new.mp4"])["rules"], [b])

    def test_scope_validation_and_queue_lock(self):
        with self.assertRaises(api.HTTPException):
            api.api_clip_rules("wrong", api.ClipRuleRequest(paths=["a.mp4"]))
        with self.assertRaises(api.HTTPException):
            self.save(["a.mp4"], ranges=[[0, 8]])
        with self.assertRaises(api.HTTPException):
            self.save(["a.mp4", "../other.mp4"], mode="off")
        self.lock.return_value = {"locked": True, "detail": "queued"}
        with self.assertRaises(api.HTTPException):
            self.save(["a.mp4"], mode="off")
        self.assertEqual(sa.clip_rules(self.root), {})

    def test_cached_transcript(self):
        import json
        self.save(["a.mp4"], ranges=[[1, 2]])
        entry = {"speech_segments":[dict(start=0, end=1.5, text="secret"), dict(start=2, end=3, text="ok")]}
        key = f"a.mp4|1|{self.a.stat().st_mtime_ns}"
        (self.root/"04_workspace"/"_media_intel_cache.json").write_text(json.dumps({"clips":{key:entry}}))
        def details():
            return str(catalog.media(self.root, {"clip_name":"a.mp4"}, True))
        self.assertNotIn("secret", details())
        self.assertIn("ok", details())
        self.save(["a.mp4"], mode="off")
        self.assertNotIn("ok", details())
        self.assertIn("secret", str(entry))

    def test_trash_locked_preview_leaves_file_and_order(self):
        api._save_ordered_clips(self.root, ["a.mp4", "b.mp4"])
        req = api.ProjectRawDeleteReq(rel_path="a.mp4",file_id=sa.rule_id(self.a))
        with patch.object(Path,"rename", side_effect=PermissionError), self.assertRaises(api.HTTPException) as caught:
            api.api_project_raw_delete("demo", req)
        self.assertEqual(caught.exception.status_code,409)
        self.assertEqual(caught.exception.detail["code"],"RAW_FILE_IN_USE")
        self.assertEqual(self.a.read_bytes(),b"a")
        self.assertEqual(api._raw_trash_items(self.root),[])
        self.assertEqual(api._load_saved_ordered_clips(self.root),["a.mp4","b.mp4"])
        self.assertTrue(api.api_project_raw_delete("demo",req)["ok"])

    def test_raw_orientation_uses_rotation_without_changing_dimensions(self):
        import json
        from types import SimpleNamespace
        response = SimpleNamespace(returncode=0,stdout=json.dumps({
            "streams":[{"width":1920,"height":1080,"side_data_list":[{"rotation":-90}]}],
            "format":{"duration":"12"},
        }))
        with patch.object(lf.subprocess,"run",return_value=response):
            rows = lf.collect_ordered_raw_clips(self.raw,include_orientation=True)
        self.assertEqual((rows[0]["width"],rows[0]["height"],rows[0]["orientation"]),(1920,1080,"portrait"))

    def test_trash_restores_same_clip_without_overwriting(self):
        self.save(["a.mp4"], mode="off")
        api._save_ordered_clips(self.root, ["a.mp4","b.mp4"])
        with self.assertRaises(api.HTTPException):
            api.api_project_raw_delete("demo", api.ProjectRawDeleteReq(rel_path="a.mp4",file_id="old"))
        response = api.api_project_raw_delete("demo", api.ProjectRawDeleteReq(rel_path="a.mp4",file_id=sa.rule_id(self.a)))
        self.assertFalse(self.a.exists())
        self.assertEqual(len(api._raw_trash_items(self.root)), 1)
        self.a.write_bytes(b"different")
        with self.assertRaises(api.HTTPException):
            api.api_restore_raw("demo", response["trash_id"])
        self.assertEqual(self.a.read_bytes(), b"different")
        self.a.unlink()
        api.api_restore_raw("demo", response["trash_id"])
        self.assertEqual(self.a.read_bytes(), b"a")
        self.assertEqual(api._raw_trash_items(self.root), [])
        self.assertEqual(api._load_saved_ordered_clips(self.root), ["a.mp4","b.mp4"])
        self.assertEqual(self.call(["a.mp4"])["rules"][0]["mode"], "off")

    def test_queue_revision(self):
        self.save(["a.mp4"], mode="off")
        req = api.OneClickPipelineReq(pipeline_category="long_vlog", project_ids=["demo"])
        job = api._expand_req_to_queue_jobs(req, {"demo":{"name":"Test"}})[0]["req"]
        self.assertEqual(job.clip_rules_revision, sa.rule_digest(sa.clip_rules(self.root)))
        self.save(["a.mp4"])
        self.assertNotEqual(job.clip_rules_revision, sa.rule_digest(sa.clip_rules(self.root)))

    def test_flexible_keeps_transcript_without_locking_narration(self):
        from narration_coverage import original_speech_windows

        path = str(self.a)
        clip = dict(abs_path=path, rel_path="a.mp4", duration_sec=6, order=1)
        entry = {"speech_segments": [{"start": 0, "end": 6, "text": "Story"}],
                 "foreground_v2": [[0, 6, "voice"]], "has_audio": True}
        with patch.object(lf, "analyze_project_media_intel", return_value={path: entry}), \
             patch.object(lf, "_snap_segments_to_speech_pauses"), \
             patch.object(lf, "_pick_best_visual_start", return_value=0):
            for mode in ("inherit", "raw_full", "auto_duck", "off", "lower"):
                clip["clip_rule"] = {"mode": mode}
                plan = lf.build_longform_timeline_plan([clip], target_duration_sec=120,
                                                       overview_enabled=False, flexible_audio=True)
                self.assertEqual(plan["flexible_audio_version"], 3)
                self.assertEqual(bool(original_speech_windows(plan, True)), mode in ("raw_full", "auto_duck"))
                self.assertEqual("Story" in str(plan["media_intel_summary"]), mode != "off")

    def test_private_speech_is_not_used_for_narration(self):
        source = str(self.a)
        entry = {"speech_segments":[{"start":0,"end":6,"text":"secret"}],
                 "foreground_v2":[[0,6,"voice"]]}
        clip = dict(abs_path=source, rel_path="a.mp4", duration_sec=6, order=1, clip_rule={"mode":"off"})
        with patch.object(lf, "analyze_project_media_intel", return_value={source:entry}), \
             patch.object(lf, "_snap_segments_to_speech_pauses"), \
             patch.object(lf, "_pick_best_visual_start", return_value=0):
            plan = lf.build_longform_timeline_plan([clip], target_duration_sec=120, overview_enabled=False)
        self.assertNotIn("secret", str(plan))
        self.assertFalse(any(s.get("keep_original_speech") for s in plan["segments"]))

    def test_export(self):
        ff = lf.find_binary("ffmpeg")
        if not ff or not lf.find_binary("ffprobe"):
            self.skipTest("Needs FFmpeg")
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=6",
                        "-f", "lavfi", "-i", "sine=frequency=500:duration=6", "-c:v", "libx264", str(self.a)], check=True)
        self.b.write_bytes(self.a.read_bytes())
        other = self.raw / "c.mp4"
        other.write_bytes(self.a.read_bytes())
        plan = dict(target_resolution=[320, 180], target_duration_sec=6, aspect_ratio="16:9",
                    segments=[dict(abs_path=str(p), start=1, duration=2, timeline_start=i*2, timeline_end=i*2+2)
                              for i,p in enumerate([self.a,self.b,other])],
                    clip_rules={str(self.a):dict(mode="off"), str(self.b):dict(mode="raw_full", ranges=[[2,3]])})
        voice = self.root / "voice.wav"
        subprocess.run([ff,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=6",str(voice)],check=True)
        for v in [None, voice]:
            base = self.root / f"base{bool(v)}.mp4"
            result = lf.render_longform_ffmpeg_vlog(plan, v, None, None, self.root / f"out{bool(v)}.mp4",
                keep_clip_audio=True, clip_audio_mode="auto_duck", save_base_video_path=base)
            self.assertTrue(result["av_audit"]["ok"])
            samples = np.frombuffer(subprocess.check_output([ff, "-v", "error", "-i", str(base),
                "-vn","-ar","8000","-ac","1","-f","f32le","-"]), dtype="<f4")
            for sec in [0, 1, 2, 3, 4, 5]:
                self.assertEqual(np.max(np.abs(samples[sec*8000+1800:sec*8000+6000])) > .01, sec in (2,4,5))
