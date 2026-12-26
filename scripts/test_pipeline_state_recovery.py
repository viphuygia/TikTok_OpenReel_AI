import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from webapp import app as web_app


class PipelineStateRecoveryTest(unittest.TestCase):
    def test_audio_defaults_and_short_save(self):
        with patch.object(web_app, "FILE_GLOBAL_PIPELINE_DEFAULTS", self.root/"defaults.json"), patch.object(web_app, "load_config", return_value={}):
            for mode in ("auto_duck","off","raw_full","flexible"):
                web_app.api_save_pipeline_defaults({"pipeline_category":"long_vlog","clip_audio_mode":mode})
                cfg = web_app.api_get_pipeline_defaults()["defaults"]
                self.assertEqual(cfg["clip_audio_mode"], mode)
                self.assertEqual(cfg["keep_clip_audio"], mode != "off")
            web_app.api_save_pipeline_defaults({"pipeline_category":"short_tiktok","clip_audio_mode":"off"})
            self.assertEqual(web_app.api_get_pipeline_defaults()["defaults"]["clip_audio_mode"],"flexible")
            with self.assertRaises(web_app.HTTPException):
                web_app.api_save_pipeline_defaults({"clip_audio_mode":"invalid"})

    def test_audio_per_project_and_vibe_queue(self):
        vibes = ["vlog_genz","detective_mystery","creative_internet","couple_debate"]
        projects = {"first":{"keep_clip_audio":True}, "second":{"clip_audio_mode":"auto_duck"},
                    "third":{"keep_clip_audio":False}, "last":{"clip_audio_mode":"raw_full"}}
        req = web_app.OneClickPipelineReq(pipeline_category="long_vlog", target_duration_sec=120,
            content_vibes=vibes, pacing_preset="turbo", clip_audio_mode="flexible", keep_clip_audio=True,
            project_ids=list(projects), project_configs=projects)
        with patch.object(web_app,"_series_project_path",return_value=None), patch.object(web_app,"get_project_root", return_value=self.root):
            jobs = web_app._expand_req_to_queue_jobs(req, {k:{} for k in projects})
            self.assertEqual(len(jobs),16)
            for i, mode in enumerate(("flexible","auto_duck","off","raw_full")):
                group = jobs[i*4:i*4+4]
                self.assertEqual([j["req"].content_vibe for j in group],vibes)
                for job in group:
                    summary = web_app._job_summary(job)
                    self.assertEqual(summary["clip_audio_mode"],mode)
                    self.assertEqual(summary["keep_clip_audio"], mode != "off")
                    self.assertEqual(summary["pacing_preset"],"turbo")
            _, queued = web_app._build_queue_job_req(req, {"project_id":"last","clip_audio_mode":"off"})
            self.assertFalse(queued.keep_clip_audio)
            self.assertEqual(req.clip_audio_mode,"flexible")

    def test_redirected_windows_log_can_write_edge_retry(self):
        import io
        data = io.BytesIO()
        message = "[LongForm Edge-TTS Retry 1/2] Đợi 1.5s rồi thử lại..."
        with io.TextIOWrapper(data, encoding="cp1252") as stream:
            web_app._configure_server_log(stream)
            print(message, file=stream)
            self.assertEqual(data.getvalue().decode("utf-8").strip(), message)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.history_file = self.root / "pipeline_job_history.json"
        self.history_backup = self.root / "04_workspace" / "pipeline_job_history.backup.json"
        self.queue_file = self.root / "pipeline_queue_state.json"
        self.queue_backup = self.root / "04_workspace" / "pipeline_queue_state.backup.json"

        self.saved_queue = list(web_app.LIVE_PIPELINE_QUEUE)
        self.saved_state = dict(web_app.PIPELINE_STATE)
        self.addCleanup(self._restore_globals)

        web_app.LIVE_PIPELINE_QUEUE.clear()
        web_app.PIPELINE_STATE["pending_queue"] = []
        web_app.PIPELINE_STATE["queue_total"] = 0
        web_app.PIPELINE_STATE["stopped"] = False
        web_app.PIPELINE_STATE["message"] = ""

    def _restore_globals(self):
        web_app.LIVE_PIPELINE_QUEUE.clear()
        web_app.LIVE_PIPELINE_QUEUE.extend(self.saved_queue)
        web_app.PIPELINE_STATE.update(self.saved_state)

    def _patch_paths(self):
        return patch.multiple(
            web_app,
            PROJECT_ROOT=self.root,
            FILE_PIPELINE_JOB_HISTORY=self.history_file,
            FILE_PIPELINE_JOB_HISTORY_BACKUP=self.history_backup,
            FILE_PIPELINE_QUEUE_STATE=self.queue_file,
            FILE_PIPELINE_QUEUE_STATE_BACKUP=self.queue_backup,
        )

    def test_only_resume_matching_words_for_same_job_and_timeline(self):
        plan = {"flexible_audio_version":3, "segments":[{"end":10}]}
        script = {"chapters":[{"index":1,"narration_blocks":[{"text":"Mở đầu"}]}]}
        inputs = {"product_note":"abc"}
        job = {"id":"abc"}
        plan["step2_key"] = web_app._step2_key(script, job["id"], [plan, inputs])
        matches = web_app._step2_matches
        self.assertTrue(matches(script, plan, job, inputs))
        self.assertFalse(matches(script, plan, {"id":"other"}, inputs))
        self.assertFalse(matches(script, plan, job, {}))
        self.assertFalse(matches({}, plan, job, inputs))
        self.assertFalse(matches(script, dict(plan,segments=[]), job, inputs))
        self.assertFalse(matches(script, dict(plan,flexible_audio_version=2), job, inputs))

    def test_legacy_line_error_checks_script_and_time(self):
        entry = {"detail":"'line'", "job_id":"test1", "created_at":"2020-01-01 00:00:00",
                 "updated_at":"2099-01-01 00:00:00"}
        plan = {"flexible_audio_version":3,"_director_cut_applied":True}
        script = {"overview_hook":"Intro","chapters":[{"narration_blocks":[{"text":"Hello"}]}]}
        (self.root/"_lf_step1_plan.json").write_text(json.dumps(plan))
        (self.root/"longform_chapters.json").write_text(json.dumps(script))
        words = self.root/"kich_ban_hien_thi.md"
        words.write_text("Hello")
        key = web_app._legacy_step2_key(entry,self.root)
        self.assertTrue(key)
        retry = dict(entry, detail="'charmap' codec can't encode characters in position 30-31: character maps to <undefined>")
        self.assertEqual(web_app._legacy_step2_key(retry, self.root), key)
        self.assertTrue(web_app._step2_matches(script,plan,{"id":"test1","legacy_step2_key":key},{}))
        self.assertIsNone(web_app._legacy_step2_key(dict(entry,updated_at=entry["created_at"]),self.root))
        words.write_text("different")
        self.assertIsNone(web_app._legacy_step2_key(entry,self.root))

    def test_write_text_durable_calls_fsync_and_writes_utf8(self):
        target = self.root / "nested" / "state.json"
        with patch.object(web_app.os, "fsync", wraps=web_app.os.fsync) as fsync_spy:
            web_app._write_text_durable(target, '{"ok": "tiếng Việt"}')
        self.assertGreaterEqual(fsync_spy.call_count, 1)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": "tiếng Việt"})

    def test_photo_queue_preserves_clip_snapshot_and_checkpoint(self):
        raw = self.root / "projects" / "clip_project" / "02_video_tho"
        raw.mkdir(parents=True)
        (raw / "one.mov").touch()
        filename = self.root / "photo_queue.json"
        req = web_app.BestPhotosExtractReq(project_id="clip_project", count_mode="best_per_video")
        batch = web_app.PhotoQueueRequest(jobs=[req])
        with patch.multiple(web_app, PROJECT_ROOT=self.root, PHOTO_QUEUE_FILE=filename,
                            PHOTO_QUEUE={"paused": False, "items": []}), patch.object(web_app, "threading") as threads:
            web_app.api_photo_queue_add(batch)
            (raw / "later.mov").touch()
            web_app.api_photo_queue_add(batch)
            row, = web_app.PHOTO_QUEUE["items"]
            self.assertEqual(row["request"]["selected_clips"], ["one.mov"])
            row.update(status="running", next_clip=1)
            web_app.api_photo_queue_control(web_app.PhotoQueueControl(paused=True))
            web_app.PHOTO_QUEUE.clear()
            web_app._restore_photo_queue()
            row, = web_app.PHOTO_QUEUE["items"]
            self.assertEqual((row["status"], row["next_clip"]), ("queued", 1))
            self.assertTrue(web_app.PHOTO_QUEUE["paused"])
            threads.Thread.return_value.start.assert_called_once()
            row.update(status="error", failures=["one.mov"])
            retry = web_app.PhotoQueueEdit(project_id="clip_project", action="retry")
            web_app.api_photo_queue_edit(retry)
            row, = web_app.PHOTO_QUEUE["items"]
            self.assertEqual(row["request"]["selected_clips"], ["one.mov"])
            self.assertEqual(row["status"], "queued")
            self.assertNotIn("next_clip", row)
            web_app.api_photo_queue_edit(retry.model_copy(update={"action": "remove"}))
            self.assertEqual(json.loads(filename.read_text(encoding="utf8"))["items"], [])

    def test_best_photos_extract_routes_through_photo_queue_and_status(self):
        raw = self.root / "projects" / "clip_project" / "02_video_tho"
        raw.mkdir(parents=True)
        (raw / "one.mov").touch()
        filename = self.root / "photo_queue.json"
        req = web_app.BestPhotosExtractReq(project_id="clip_project", count_mode="best_per_video", selected_clips=["one.mov"])
        pipe_state = {**web_app.PIPELINE_STATE, "running": True}
        with patch.multiple(
            web_app,
            PROJECT_ROOT=self.root,
            PHOTO_QUEUE_FILE=filename,
            PHOTO_QUEUE={"paused": False, "items": []},
            BEST_PHOTOS_JOBS={},
            PIPELINE_STATE=pipe_state,
        ), patch.object(web_app, "_start_album_job", side_effect=AssertionError("Should enqueue, not run directly")):
            res = web_app.api_best_photos_extract(req)
            self.assertTrue(res["ok"])
            self.assertTrue(res["queued"])
            self.assertFalse(res["already_running"])
            self.assertEqual(res["job"]["status"], "queued")
            self.assertIn("Chờ render video", res["job"]["message"])

            # Duplicate click returns already_running=True without adding another row
            dup = web_app.api_best_photos_extract(req)
            self.assertTrue(dup["already_running"])
            self.assertEqual(len(web_app.PHOTO_QUEUE["items"]), 1)

            # api_pipeline_status exposes photo_queue without deadlocking PHOTO_QUEUE_LOCK
            st = web_app.api_pipeline_status()
            self.assertEqual(len(st["photo_queue"]["items"]), 1)
            pq_row = st["photo_queue"]["items"][0]
            self.assertEqual(pq_row["project_id"], "clip_project")
            self.assertEqual(pq_row["status"], "queued")
            self.assertEqual(pq_row["clips"], 1)

            # Cancel removes from queue and resets job status to idle
            web_app.api_photo_queue_edit(web_app.PhotoQueueEdit(project_id="clip_project", action="remove"))
            self.assertEqual(web_app._get_best_photos_job("clip_project")["status"], "idle")
            self.assertEqual(web_app.api_pipeline_status()["photo_queue"]["items"], [])

    def test_photo_queue_running_status_no_deadlock_and_direct_job_exposed(self):
        req = web_app.BestPhotosExtractReq(project_id="p_queue", count_mode="best_per_video", selected_clips=["a.mov", "b.mov"])
        running_item = {"request": req.model_dump(mode="json"), "status": "running", "next_clip": 1, "message": "Đang tách"}
        bp_jobs = {
            "p_queue": {"status": "running", "percent": 50, "message": "Đang xét b.mov", "error": "", "updated_at": 1},
            "p_direct": {"status": "running", "percent": 33, "message": "Đang tuyển lại album", "error": "", "updated_at": 2},
        }
        with patch.multiple(
            web_app,
            PHOTO_QUEUE={"paused": False, "items": [running_item]},
            BEST_PHOTOS_JOBS=bp_jobs,
            PIPELINE_STATE={**web_app.PIPELINE_STATE, "running": True},
        ):
            # Must not deadlock PHOTO_QUEUE_LOCK while reading running job progress
            q_status = web_app.api_photo_queue_status()
            self.assertEqual(len(q_status["items"]), 1)
            self.assertEqual(q_status["items"][0]["status"], "running")
            self.assertEqual(q_status["items"][0]["percent"], 75)

            p_status = web_app.api_pipeline_status()
            self.assertEqual(p_status["active_photo_job"]["project_id"], "p_queue")
            self.assertEqual(p_status["active_photo_job"]["source"], "queue")
            self.assertEqual(p_status["active_photo_job"]["percent"], 75)
            self.assertIn("media_gate_busy", p_status)
            pids = {x["project_id"] for x in p_status["photo_queue"]["items"]}
            self.assertEqual(pids, {"p_queue", "p_direct"})

        # Direct-only job (e.g. curate/repair/undo) also shows as active_photo_job
        with patch.multiple(
            web_app,
            PHOTO_QUEUE={"paused": False, "items": []},
            BEST_PHOTOS_JOBS={"p_direct": bp_jobs["p_direct"]},
        ):
            p_status_direct = web_app.api_pipeline_status()
            self.assertEqual(p_status_direct["active_photo_job"]["project_id"], "p_direct")
            self.assertEqual(p_status_direct["active_photo_job"]["source"], "direct")
            self.assertEqual(p_status_direct["active_photo_job"]["percent"], 33)

    def test_photo_queue_recovers_valid_jobs_around_invalid_row(self):
        filename = self.root / "photo_queue.json"
        req = web_app.BestPhotosExtractReq(project_id="project", selected_clips=["a.mov", "b.mov"])
        valid = {"request": req.model_dump(mode="json"), "status": "running", "next_clip": 1}
        mcp_job = {**valid, "status": "queued", "origin": "mcp"}
        no_project = {**valid, "request": {"selected_clips": ["a.mov"]}}
        no_clips = {**valid, "request": {"project_id": "project"}}
        data = {"paused": True, "items": [valid, None, no_project, no_clips,
                                         {**valid, "next_clip": "bad"}, mcp_job]}
        filename.write_text(json.dumps(data), encoding="utf8")
        with patch.multiple(web_app, PHOTO_QUEUE_FILE=filename, PHOTO_QUEUE={"paused": False, "items": []}), \
                patch.object(web_app, "threading"):
            web_app._restore_photo_queue()
            restored = web_app.PHOTO_QUEUE
            self.assertTrue(restored["paused"])
            self.assertEqual(len(restored["items"]), 2)
            self.assertEqual(restored["items"][0]["status"], "queued")
            self.assertEqual(restored["items"][0]["next_clip"], 1)
            self.assertEqual(restored["items"][1]["origin"], "mcp")
            self.assertEqual(json.loads(filename.read_text(encoding="utf8")), restored)
            backup, = self.root.glob("photo_queue.invalid-*.json")
            self.assertEqual(json.loads(backup.read_text(encoding="utf8")), data)

    def test_excluded_copy_is_detected_across_extensions(self):
        excluded = self.root / "source.MOV"
        copy = self.root / "renamed.MP4"
        other = self.root / "other.MP4"
        excluded.write_bytes(b"fake clip")
        copy.write_bytes(excluded.read_bytes())
        other.write_bytes(b"diff clip")
        self.assertEqual(web_app._copies_of_excluded_sources([copy, other], [excluded]), {copy})

    def test_snapshot_rechecks_sources_in_the_trailer_project(self):
        import source_audio

        first = self.root / "ep1"
        second = self.root / "ep2"
        raw = second / "02_video_tho"
        raw.mkdir(parents=True)
        source = raw / "scene.mov"
        source.write_bytes(b"scene")
        snapshot = {"plan": {"segments": [{"abs_path": str(source), "is_trailer": True}]}}
        self.assertFalse(web_app._snapshot_uses_trashed(first, snapshot))
        original = raw / "original.mov"
        original.write_bytes(source.read_bytes())
        source_audio.save_clip_rules(second, {source_audio.rule_id(original): {"exclude": True}})
        self.assertTrue(web_app._snapshot_uses_trashed(first, snapshot))
        source_audio.save_clip_rules(second, {})
        trash = second / "_raw_trash" / ("a" * 32)
        trash.mkdir(parents=True)
        (trash / "record.json").write_text(json.dumps({"rel": original.name, "time": 123}), encoding="utf8")
        original.replace(trash / "original.bin")
        self.assertTrue(web_app._snapshot_uses_trashed(first, snapshot))

    def test_load_job_history_recovers_truncated_null_tail_and_heals_both_files(self):
        entries = [
            {"log_id": "new1", "job_id": "j1", "project_id": "p1", "status": "running", "req": {"project_id": "p1"}},
            {"log_id": "old1", "job_id": "j0", "project_id": "p0", "status": "done", "req": {"project_id": "p0"}},
        ]
        raw_json = json.dumps(entries, ensure_ascii=False, indent=2)
        truncated = (raw_json[:-12] + "\x00" * 64).encode("utf-8")
        # Keep only the first complete object before truncation by cutting inside the 2nd object.
        second_pos = raw_json.find('"old1"')
        cut_prefix = raw_json[:second_pos].encode("utf-8") + (b"\x00" * 64)
        self.history_file.write_bytes(cut_prefix)
        self.history_backup.parent.mkdir(parents=True, exist_ok=True)
        self.history_backup.write_bytes(b"\x00" * 128)
        self.assertGreater(len(truncated), 0)

        with self._patch_paths():
            recovered = web_app._load_job_history_unlocked()

        self.assertEqual([row["log_id"] for row in recovered], ["new1"])
        self.assertEqual(json.loads(self.history_file.read_text(encoding="utf-8")), recovered)
        self.assertEqual(json.loads(self.history_backup.read_text(encoding="utf-8")), recovered)
        archives = list((self.root / "04_workspace" / "corrupt_recovery").glob("pipeline_job_history*"))
        self.assertEqual(len(archives), 2)

    def test_save_job_history_rotates_previous_primary_to_backup(self):
        first = [{"log_id": "l1", "status": "done"}]
        second = [{"log_id": "l2", "status": "done"}, {"log_id": "l1", "status": "done"}]
        with self._patch_paths():
            self.assertTrue(web_app._save_job_history_unlocked(first))
            self.assertTrue(web_app._save_job_history_unlocked(second))
        self.assertEqual(json.loads(self.history_file.read_text(encoding="utf-8")), second)
        self.assertEqual(json.loads(self.history_backup.read_text(encoding="utf-8")), first)

    def test_restore_queue_uses_backup_when_primary_is_all_nulls(self):
        self.history_file.write_text("[]", encoding="utf-8")
        self.history_backup.parent.mkdir(parents=True, exist_ok=True)
        self.history_backup.write_text("[]", encoding="utf-8")
        self.queue_file.write_bytes(b"\x00" * 256)
        backup_items = [
            {"id": "q1", "log_id": "l1", "active": False, "interrupted": False, "project_id": "p1", "project_name": "P1", "req": {"project_id": "p1"}},
        ]
        self.queue_backup.write_text(json.dumps(backup_items), encoding="utf-8")

        with self._patch_paths():
            count = web_app._restore_live_queue_on_startup()

        self.assertEqual(count, 1)
        self.assertEqual([j["id"] for j in web_app.LIVE_PIPELINE_QUEUE], ["q1"])
        self.assertEqual(json.loads(self.queue_file.read_text(encoding="utf-8"))[0]["id"], "q1")

    def test_restore_queue_rebuilds_fifo_from_history_when_queue_and_backup_are_corrupt(self):
        hist = [
            {"log_id": "run_log", "job_id": "j_run", "project_id": "p_run", "project_name": "Run", "status": "running", "req": {"project_id": "p_run", "content_vibe": "movie_recap"}},
            {"log_id": "done_log", "job_id": "j_done", "project_id": "p_done", "project_name": "Done", "status": "done", "req": {"project_id": "p_done"}},
            {"log_id": "q2_log", "job_id": "j_q2", "project_id": "p2", "project_name": "P2", "status": "queued", "req": {"project_id": "p2", "content_vibe": "cinematic_deep"}},
            {"log_id": "q1_log", "job_id": "j_q1", "project_id": "p1", "project_name": "P1", "status": "queued", "req": {"project_id": "p1", "content_vibe": "docu_natgeo"}},
        ]
        self.history_file.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
        self.history_backup.parent.mkdir(parents=True, exist_ok=True)
        self.history_backup.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
        self.queue_file.write_bytes(b"\x00" * 512)
        self.queue_backup.write_bytes(b"\x00" * 512)

        with self._patch_paths():
            count = web_app._restore_live_queue_on_startup()
            saved_hist = json.loads(self.history_file.read_text(encoding="utf-8"))

        self.assertEqual(count, 3)
        self.assertEqual([j["id"] for j in web_app.LIVE_PIPELINE_QUEUE], ["j_run", "j_q1", "j_q2"])
        self.assertTrue(web_app.LIVE_PIPELINE_QUEUE[0]["req"].resume_from_checkpoint)
        self.assertFalse(web_app.LIVE_PIPELINE_QUEUE[1]["req"].resume_from_checkpoint)
        self.assertEqual(saved_hist[0]["status"], "interrupted")
        self.assertTrue(web_app.PIPELINE_STATE["stopped"])

    def test_restore_queue_does_not_rebuild_when_queue_file_is_valid_empty(self):
        hist = [
            {"log_id": "q1_log", "job_id": "j_q1", "project_id": "p1", "project_name": "P1", "status": "queued", "req": {"project_id": "p1"}},
        ]
        self.history_file.write_text(json.dumps(hist), encoding="utf-8")
        self.queue_file.write_text("[]", encoding="utf-8")

        with self._patch_paths():
            count = web_app._restore_live_queue_on_startup()

        self.assertEqual(count, 0)
        self.assertEqual(len(web_app.LIVE_PIPELINE_QUEUE), 0)


if __name__ == "__main__":
    unittest.main()
