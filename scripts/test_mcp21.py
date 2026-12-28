import time
from unittest.mock import patch
from fastapi import HTTPException
import test_mcp_v2 as v2
from mcp_server import intent
from webapp import mcp_assets


class Production21(v2.DirectorTests):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(v2.api,"api_codex_status",return_value={"authenticated":True}))
        self.enterContext(patch.object(v2.api,"api_codex_models",return_value={"models":[
            dict(id="demo",efforts=["medium"],default_effort="medium",recommended=True)]}))
        self.opts={"pipeline_category":"long_vlog","production_mode":"native","codex_model":"demo"}

    def grant(self):
        self.b.configure_policy(dict(action="grant",hours=8,jobs=1,project_id="demo"))

    def test_dashboard_controls_and_library(self):
        api = v2.api
        music = self.root/"music"
        music.mkdir()
        (music/"dance.wav").touch()
        (music/"secret.txt").touch()
        with patch.object(api,"DIR_BGM",music), patch.object(api,"api_voice_catalog",return_value={
                "presets":[dict(id="f5_profile:voice_123",display_name="A",label="DO_NOT_SEND",ref_audio="DO_NOT_SEND",tts_engine="f5_tts")]}), \
             patch.object(api,"api_voice_characters",return_value={"characters":{"1":dict(
                 name="B",voice_preset="f5_profile:voice_123",other="DO_NOT_SEND")}}):
            voices=self.call("get_app_knowledge",topic="voices")["items"]
            cast=self.call("get_app_knowledge",topic="characters")["items"]
            self.assertEqual(voices[0]["voice_preset"],cast[0]["voice_preset"])
            self.assertNotIn("DO_NOT_SEND",str((voices,cast)))
            tracks=self.call("get_app_knowledge",topic="music")["items"]
            self.assertEqual(tracks,[{"bgm_track":"dance.wav"}])
            controls=dict(overview_enabled=True,overview_mode="flash_cut",overview_duration_sec=2.8,
                          overview_hook_style="curiosity",overview_hook_text="Thử xem",enable_channel_hud=True,
                          enable_extra_overlays=False,mute_voice=False,icon_density="expressive",**tracks[0])
            opts=dict(self.opts,**controls)
            pv=self.call("preview_production",project_id="demo",options=opts)
            self.b.autonomous=True
            self.call("start_production_job",**self.identity,options=opts,idempotency_key="controls")
            req=self.run_job.call_args.args[0]
            for k,val in controls.items():
                self.assertEqual(pv["settings"][k],val)
                self.assertEqual(getattr(req,k),val)
            self.call("preview_production",True,project_id="demo",options=dict(opts,enable_extra_overlays="false"))
            self.call("preview_production",True,project_id="demo",options=dict(opts,overview_duration_sec=-1))
            self.call("preview_production",True,project_id="demo",options=dict(opts,bgm_track="../dance.wav"))
        old=self.call("preview_production",project_id="demo",options=dict(self.opts,overview_hook_style="question"))
        self.assertEqual(old["settings"]["overview_hook_style"],"curiosity")
        self.assertTrue(old["warnings"])

    def test_copy_request_and_guard_against_changed_source(self):
        api=v2.api
        folder=self.root/"05_output"
        folder.mkdir()
        (folder/"vlog.mp4").touch()
        requested=dict(self.opts, target_duration_sec=90, aspect_ratio="both", bgm_volume=0.13,
                       speaker_a_name="Người dẫn chương trình", enable_extra_overlays=True,
                       director_plan_id="private", resume_from_checkpoint=True, api_key="DO_NOT_SEND",
                       product_note="DO_NOT_SEND", source_output_name="old.mp4", cli_call_limit=0)
        config={"requested_config":requested, "target_duration_sec":102, "aspect_ratio":"16:9"}
        with patch.object(api,"get_project_root",return_value=self.root), patch.object(
                api,"api_load_output_full_config",return_value={"config":config,"has_snapshot":True}):
            args=dict(project_id="demo",output_name="vlog.mp4",copy_options=True)
            response=self.call("get_output_config",**args)
            opts=response["copy_options"]
            self.assertEqual(opts["target_duration_sec"],90)
            self.assertEqual(opts["aspect_ratio"],"both")
            self.assertNotIn("DO_NOT_SEND",str(response))
            self.assertNotIn("director_plan_id",opts)
            self.assertNotIn("resume_from_checkpoint",opts)
            self.assertFalse(response["omitted_fields"])
            del config["requested_config"]
            self.assertIsNone(self.call("get_output_config",**args)["copy_options"])
        self.b.autonomous=True
        def preview():
            return self.call("preview_production",project_id="demo",options=opts)["config_digest"]
        digest=preview()
        compact=self.call("preview_production",project_id="demo",options=opts,compact=True)
        self.assertEqual(compact["config_digest"],digest)
        self.assertEqual(compact["settings"]["target_duration_sec"],90)
        self.assertNotIn("requested",compact)
        self.assertIn("warnings",compact)
        self.clip.write_bytes(b"replacement")
        self.call("start_production_job",True,**self.identity,options=opts,idempotency_key="old",
                  expected_config_digest=digest)
        self.run_job.assert_not_called()
        res=self.call("start_production_job",**self.identity,options=opts,idempotency_key="new",
                      expected_config_digest=preview())
        self.assertEqual(res["jobs"],[{"job_id":"job1","log_id":"log1"}])
        req=self.run_job.call_args.args[0]
        self.assertEqual(req.bgm_volume,0.13)
        self.assertEqual(req.speaker_a_name,requested["speaker_a_name"])
        self.assertFalse(req.director_plan_id)

    def test_proposal_keeps_brief_for_both_choices(self):
        note = "Kể chuyện vui, đừng bán hàng."
        for goal in ("auto", "viral_short", "affiliate_shop", "short_vlog", "long_vlog"):
            proposal = self.call("propose_production_plan", project_id="demo", goal=goal, note=note)
            for opts in (proposal["recommended_options"], proposal["alternative_option"]["options"]):
                with self.subTest(goal=goal, category=opts["pipeline_category"]):
                    pv = self.call("preview_production", project_id="demo", options=opts, compact=True)
                    self.assertEqual(pv["settings"]["product_note"], note)

    def test_batch_proposal_detects_drift_before_enqueue(self):
        self.b.autonomous = True
        def proposal():
            batch = self.call("propose_production_plan", project_ids=["demo"], goal="long_vlog")
            self.assertEqual(batch["count"], 1)
            return dict(machine_id=self.identity["machine_id"], jobs=batch["jobs_payload"],
                        expected_config_digest=batch["config_digest"])
        args = proposal()
        self.clip.write_bytes(b"replaced footage")
        self.call("start_batch_production", True, idempotency_key="stale", **args)
        self.run_job.assert_not_called()
        fresh = proposal()
        for _ in range(2):
            self.call("start_batch_production", idempotency_key="fresh", **fresh)
        self.run_job.assert_called_once()

    def test_atomic_batch_matches_local_queue(self):
        api=v2.api
        old=dict(id="prior",project_id="demo",req=api.OneClickPipelineReq())
        queue=[old]
        state=dict(running=False,stopped=True,queue_total=1,logs=[],pending_queue=[api._job_summary(old)])
        self.enterContext(patch.object(api,"LIVE_PIPELINE_QUEUE",queue))
        self.enterContext(patch.object(api,"PIPELINE_STATE",state))
        self.enterContext(patch.object(api,"_series_project_path",return_value=self.root))
        self.enterContext(patch.object(api,"get_project_root",return_value=self.root))
        history=self.enterContext(patch.object(api,"_record_job_history_event"))
        save=self.enterContext(patch.object(api,"_persist_live_queue_locked"))
        start=self.enterContext(patch.object(api,"_reset_pipeline_state_locked",side_effect=AssertionError("must stay paused")))
        self.enterContext(patch.object(api,"pm_list_projects",return_value={"projects":[
            dict(id="demo",raw_video_count=1,ready=False)]}))
        self.b.autonomous=True
        jobs=[dict(project_id="demo",options=dict(self.opts,clip_audio_mode="flexible",enable_channel_hud=True)),
              dict(project_id="demo",options=dict(self.opts,pipeline_category="short_tiktok"))]
        def submit(key,error=False):
            return self.call("start_batch_production",error,machine_id=self.identity["machine_id"],
                             idempotency_key=key,jobs=jobs)
        submit("not-ready",True)
        self.assertEqual(queue,[old])
        save.assert_not_called()
        history.assert_not_called()
        jobs[1]["options"]["short_content_mode"]="story_note"
        save.side_effect=OSError("full")
        submit("disk-full",True)
        self.assertEqual(queue,[old])
        history.assert_not_called()
        save.reset_mock()
        save.side_effect=None
        result=submit("accepted")
        self.assertEqual(result["status"],"accepted")
        self.assertTrue(submit("accepted")["replayed"])
        self.assertEqual(len(queue),3)
        self.assertIs(queue[0],old)
        self.assertTrue(queue[1]["req"].enable_channel_hud)
        self.assertEqual(queue[1]["req"].clip_audio_mode,"flexible")
        self.assertEqual(queue[2]["req"].short_content_mode,"story_note")
        self.assertFalse(queue[2]["req"].enable_channel_hud)
        self.assertTrue(state["stopped"])
        save.assert_called_once_with(strict=True)
        start.assert_not_called()
        self.assertEqual(history.call_count,2)
        with patch.object(api,"api_pipeline_status",return_value=state),patch.object(api,"api_photo_queue_status",return_value={"items":[],"paused":False}):
            self.assertTrue(self.call("get_queue")["paused"])
            self.assertEqual(self.call("get_job_status",job_id=queue[2]["id"])["position"],3)

    def test_dashboard_and_mcp_use_same_queue_and_status(self):
        api=v2.api
        opts=dict(self.opts,overview_mode="flash_cut",overview_enabled=True,overview_duration_sec=2.8,
                  bgm_volume=.13,clip_audio_mode="flexible",pacing_preset="nonstop",aspect_ratio="both",
                  target_duration_sec=90,enable_extra_overlays=True,disable_vibe_filter=True)
        self.b.autonomous=True
        self.call("start_production_job",**self.identity,options=opts,idempotency_key="same")
        mcp=self.run_job.call_args.args[0]
        controls={k:v for k,v in opts.items() if k!="production_mode"}
        local=api.OneClickPipelineReq(project_ids=["demo"],keep_clip_audio=True,**controls)
        projects={"demo":{"id":"demo","raw_video_count":1}}
        with patch.object(api,"_series_project_path",return_value=self.root):
            def queued(req):
                jobs=api._prepare_pipeline_jobs(req,projects)
                self.assertEqual(len(jobs),1)
                return api.OneClickPipelineReq.model_validate_json(jobs[0]["req"].model_dump_json())
            left,right=queued(local),queued(mcp)
        for field in (*controls, "keep_clip_audio", "clip_rules_revision"):
            self.assertEqual(getattr(left,field),getattr(right,field),field)
        status=dict(running=True,active_job={"id":"abc"},percent=42,current_step=3,pending_queue=[],
                    photo_queue=dict(paused=False,items=[dict(project_id="demo",source="direct",status="running")]))
        with patch.object(api,"api_pipeline_status",return_value=status),patch.object(api,"api_photo_queue_status") as other:
            self.assertEqual(self.call("get_job_status",job_id="abc")["percent"],42)
            self.assertEqual(self.call("get_queue")["photo_queue"]["items"][0]["source"],"direct")
            other.assert_not_called()
            status["running"]=False
            with patch.object(api,"api_pipeline_history_list",return_value={"items":[
                    dict(job_id="abc",status="done",log_id="log",output_files=["out.mp4"])]}):
                done=self.call("get_job_status",job_id="abc")
                self.assertEqual(done["status"],"done")
                self.assertEqual(done["output_files"],["out.mp4"])

    def test_audio_project_defaults_and_explicit_override(self):
        from mcp_server import production
        defaults = dict(pipeline_category="long_vlog", clip_audio_mode="flexible", keep_clip_audio=True)
        with patch.object(v2.api, "api_get_pipeline_defaults", return_value={"defaults":defaults}), \
             patch.object(v2.api, "_read_longform_config", return_value={"keep_clip_audio":True}) as project:
            self.assertEqual(production.resolve(v2.api,"demo",self.opts).clip_audio_mode,"flexible")
            project.return_value = {"keep_clip_audio":False}
            muted = production.resolve(v2.api,"demo",self.opts)
            self.assertEqual(muted.clip_audio_mode, "off")
            self.assertFalse(muted.keep_clip_audio)
            project.return_value = {"clip_audio_mode":"raw_full"}
            self.assertEqual(production.resolve(v2.api,"demo",self.opts).clip_audio_mode, "raw_full")
            selected = production.resolve(v2.api,"demo",dict(self.opts,clip_audio_mode="auto_duck"))
            self.assertEqual(selected.clip_audio_mode, "auto_duck")
            self.assertTrue(selected.keep_clip_audio)

    def test_hook_matches_dashboard_through_queue(self):
        import re
        api = v2.api
        html = (v2.Path(__file__).parent / "webapp/static/index.html").read_text("utf-8")
        body = html.split("function applyViral60sHookPreset()", 1)[1].split("function ensureProjectConfigLoaded", 1)[0]
        fields = {"longform-duration-sec":"target_duration_sec","chk-longform-motion-zoom":"enable_motion_zoom"}
        expected = dict(pipeline_category="long_vlog", close_duration=True, auto_fit_duration=False)
        for key, val in re.findall(r"setAndFire\('([^']+)', ([^,)]+)", body):
            if key == "longform-duration-mode":
                self.assertEqual(val, "'close'")
                continue
            field = fields.get(key, key.split("-", 1)[1].replace("-", "_"))
            expected[field] = val.strip("'") if val.startswith("'") else v2.json.loads(val)
        expected["target_duration_sec"] = int(expected["target_duration_sec"])
        self.b.autonomous = True
        with patch.object(api, "_read_longform_config", return_value=dict(
                aspect_ratio="both", quality_preset="1080p", disable_photo_cards=True)), patch.object(
                api, "_series_project_path", return_value=self.root):
            batch = self.call("propose_production_plan", project_ids=["demo"], goal="viral_60s_hook")
            opts = batch["jobs_payload"][0]["options"]
            self.assertEqual(opts, dict(expected, production_mode="native"))
            pv = self.call("preview_production", project_id="demo", options=opts, compact=True)
            self.assertEqual(pv["duration_policy"], "close_total")
            self.call("start_batch_production", machine_id=self.identity["machine_id"],
                      jobs=batch["jobs_payload"], expected_config_digest=batch["config_digest"], idempotency_key="hook")
            req = self.run_job.call_args.args[0]
            job = api._prepare_pipeline_jobs(req, {"demo":dict(id="demo",raw_video_count=1)})[0]["req"]
            restored = api.OneClickPipelineReq.model_validate_json(job.model_dump_json())
            for field, value in dict(expected, aspect_ratio="both", quality_preset="1080p").items():
                self.assertEqual(pv["settings"][field], value, field)
                self.assertEqual(getattr(restored, field), value, field)
            for override, disabled in (({}, True), ({"disable_photo_cards": False}, False)):
                pv = self.call("preview_production", project_id="demo", options=dict(self.opts, **override))
                self.assertIs(pv["settings"]["disable_photo_cards"], disabled)

    @v2.unittest.skipUnless("face_blur_model" in v2.api.OneClickPipelineReq.model_fields, "Requires v78")
    def test_project_face_model_is_inherited_and_guarded(self):
        self.b.autonomous = True
        privacy = dict(enabled=True, style="ai_face_3d", face_model="pixar_girl_chic",
                       selected_face_ids=["private-face"])
        with patch("face_privacy.load_face_privacy_state", return_value={"config":privacy}):
            pv = self.call("preview_production", project_id="demo", options=self.opts)
            self.assertNotIn("private-face", str(pv))
            self.assertNotIn("face_blur_model", self.call("get_schema", name="options"))
            privacy["face_model"] = "anime_girl_cute"
            self.call("start_production_job", True, **self.identity, options=self.opts,
                      expected_config_digest=pv["config_digest"], idempotency_key="old-face")
            self.run_job.assert_not_called()
            self.call("start_production_job", **self.identity, options=self.opts, idempotency_key="new-face")
            req = self.run_job.call_args.args[0]
            self.assertEqual(req.face_blur_model, "anime_girl_cute")
            self.assertEqual(req.face_blur_ids, ["private-face"])
            self.assertTrue(req.face_blur_enabled)

    def test_mobile_setup_no_destinations(self):
        with patch.object(v2.api, "api_get_notifications", return_value=dict(
                ntfy_topic="PRIVATE", ntfy_server="PRIVATE", telegram_chat_id="PRIVATE", has_telegram_token=True)), patch(
                "local_https.get_local_https_status", return_value=dict(cert_exists=True, https_port=9443, cert_path="PRIVATE")), patch.dict(
                v2.os.environ, {"OPENREEL_DISABLE_NOTIFICATIONS":"1"}):
            data = self.call("get_app_knowledge", topic="mobile")
            self.assertNotIn("PRIVATE", str(data))
            self.assertEqual(data["https_port"], 9443)
            self.assertTrue(data["notifications_disabled"])
            self.assertTrue(data["telegram_configured"])
            self.assertFalse(data["reachability_verified"])

    def test_discovery_by_scope(self):
        b = self.b
        for disabled in (set(), {"assets"}, {"assets","internet"}, {"internet"},
                         {"images"}, {"projects"}, {"control"}, {"history"}, {"plans"}):
            with self.subTest(disabled=disabled):
                settings = dict(b.settings, **dict.fromkeys(disabled, False))
                b.rpc = v2.managed.dispatcher(v2.api, settings, b.propose, None, b)
                tools = b.dispatch("session", {"jsonrpc":"2.0","method":"tools/list","id":1})["result"]["tools"]
                names = {tool["name"] for tool in tools}
                caps = self.call("list_capabilities")
                version = self.call("get_app_overview")["schema_version"]
                self.assertEqual(caps["mcp_schema_version"],version)
                self.assertEqual(self.call("get_machine_info")["mcp_schema_version"],version)
                self.assertEqual("viral_60s_hook" in caps["production_goals"],not disabled & {"assets","projects"})
                self.assertEqual(len(names), len(tools))
                for tool in tools:
                    if tool["name"]=="get_app_knowledge":
                        topics=tool["inputSchema"]["properties"]["topic"]["enum"]
                        self.assertEqual("mobile" in topics, not disabled & {"control","history"})
                        for topic in ("voices","characters","music"):
                            self.assertEqual(topic in topics,not disabled & {"assets","projects"})
                    if tool["name"]=="propose_production_plan":
                        self.assertEqual("viral_60s_hook" in tool["inputSchema"]["properties"]["goal"]["enum"],
                                         "assets" not in disabled)
                    if tool["name"]=="extract_best_photos":
                        self.assertIn("event",tool["inputSchema"]["properties"]["focus"]["enum"])
                    if tool["name"] in ("start_production_job","submit_production_bundle","preview_production"):
                        opts = tool["inputSchema"]["properties"]["options"]["properties"]
                        self.assertIn("listen_before_render",opts)
                        self.assertEqual("sticker_reactions" in opts,"assets" not in disabled)
                        self.assertEqual("disable_photo_cards" in opts,"assets" not in disabled)
                listing=b.dispatch("session",dict(jsonrpc="2.0",id=2,method="resources/list"))
                if "assets" in disabled:
                    self.assertIn("error",listing)
                else:
                    tool=next(t for t in tools if t["name"]=="get_asset_preview")
                    uri=tool["_meta"]["ui"]["resourceUri"]
                    self.assertEqual(uri,tool["_meta"]["openai/outputTemplate"])
                    self.assertNotIn("project_id",tool["inputSchema"]["required"])
                    self.assertEqual(listing["result"]["resources"][0]["uri"],uri)
                    msg=dict(jsonrpc="2.0",id=3,method="resources/read",params=dict(uri=uri))
                    resource=b.dispatch("session",msg)["result"]["contents"][0]
                    self.assertEqual(resource["mimeType"],"text/html;profile=mcp-app")
                    self.assertIn("ui/notifications/tool-result",resource["text"])
                    msg["params"]["uri"]="file:///secret"
                    self.assertIn("error",b.dispatch("session",msg))
                media = {"projects","images","assets"}
                self.assertEqual("list_assets" in names, "assets" not in disabled)
                self.assertEqual("import_sticker" in names, not disabled & {"assets","control"})
                if "import_sticker" in names:
                    self.assertNotIn("attachment_mode",next(t for t in tools if t["name"]=="import_sticker")["inputSchema"]["properties"])
                self.assertEqual("get_asset_url" in names, not disabled & {"assets","control"})
                self.assertEqual("open_quick_review" in names,
                                 not disabled & (media | {"control","history","internet"}))
                self.assertEqual("submit_production_bundle" in names,
                                 not disabled & {"control","projects","plans"})
                self.assertEqual("propose_production_plan" in names, "projects" not in disabled)
                self.assertEqual("start_batch_production" in names, not disabled & {"control", "projects"})
                self.assertEqual("get_performance_insights" in names, "history" not in disabled)
                self.assertEqual("record_video_performance" in names, not disabled & {"control", "history"})
                if not disabled or disabled == {"assets","internet"}:
                    self.assertEqual(len(names), 48 if disabled else 65)

    def test_scoped_smb_links(self):
        api=v2.api
        with patch.object(api,"PROJECT_ROOT",self.root.parent.parent), \
                patch.object(api,"_query_smb_share_path",return_value=str(self.root.parent)) as share, \
                patch.object(api,"get_lan_addresses",return_value=("192.168.1.4",["http://192.168.1.4:8000"])):
            data=self.call("get_smb_links",project_id="demo",kind="raw")
            self.assertEqual(data["url"],"smb://192.168.1.4/OpenReel_Projects/demo/02_video_tho")
            self.call("get_smb_links",True,project_id="demo",kind="video",name="../a.mp4")
            self.call("get_smb_links",True,project_id="demo",kind="photo",name="missing.jpg")
            share.return_value=str(self.root)
            self.assertIsNone(self.call("get_smb_links",project_id="demo",kind="raw")["url"])
            share.return_value=""
            self.assertFalse(self.call("get_smb_links",project_id="demo",kind="raw")["enabled"])

    def test_reaction_and_album_controls(self):
        import sticker_studio as ss
        import best_photos as bp
        b=self.b
        b.autonomous=True
        folder=self.root/"stickers"
        folder.mkdir()
        def send(tool,**args):
            res=self.call(tool,**args)
            for _ in range(200):
                status=self.call("get_task_status",request_id=res["request_id"])
                if status["status"]!="processing":
                    break
                time.sleep(.01)
            self.assertEqual(status["status"],"completed",status)
            self.assertTrue(self.call(tool,**args)["replayed"])
        with patch.object(ss,"DIR_CUSTOM_STICKERS",folder):
            (folder/"one.png").write_bytes(self.picture("PNG"))
            send("update_sticker_metadata",machine_id=self.identity["machine_id"],idempotency_key="tag",
                 name="one.png",reaction=dict(enabled=True,triggers="cà phê",role="reaction"))
            self.assertTrue(ss.list_custom_stickers()[0]["reaction"]["enabled"])
        folder=self.root/"05_output"/"best_photos"
        folder.mkdir(parents=True)
        (folder/"one.jpg").write_bytes(self.picture())
        bp._write_manifest(self.root,{"photos":[dict(filename="one.jpg")]})
        with patch.object(v2.api,"get_project_root",return_value=self.root):
            send("update_photo_selection",**self.identity,name="one.jpg",selection="favorite",idempotency_key="pick")
            self.assertEqual(bp.load_best_photos_state(self.root)["photos"][0]["selection"],"favorite")

    def test_autonomous_registry_matches_discovery(self):
        from webapp.mcp_tasks import AUTO_SCOPES
        tools = self.b.rpc.handle_message({"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]
        writes = {t["name"] for t in tools if not t["annotations"]["readOnlyHint"]}
        self.assertEqual(len(writes),27)
        self.assertEqual(set(AUTO_SCOPES),writes)
        self.assertEqual(self.b.policy()["mode"],"manual")
        self.b.autonomous=True
        self.assertEqual(self.call("get_machine_info")["approval_mode"],"autonomous")
        self.assertEqual(set(self.call("get_production_policy")["automatic_tools"]), writes)
        self.assertFalse(self.b.automatic("future_write"))
        self.b.rpc.effective.update(internet=False,plans=False,control=False)
        self.assertFalse(any(self.b.automatic(n) for n in writes))

    def test_all_autonomous_write_routes(self):
        # Exercise RPC -> proposal -> decision. Substitute external effects, not policy.
        import threading
        from webapp import mcp_tasks
        b=self.b
        b.autonomous=True
        tools=b.rpc.handle_message({"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]
        self.enterContext(patch.object(v2.plans,"save",return_value={"plan_id":"fixture"}))
        self.enterContext(patch.object(v2.managed,"execute",return_value={"jobs":[]}))
        self.enterContext(patch.object(v2.managed,"validate_action",return_value=None))
        self.enterContext(patch.object(mcp_assets,"validate"))
        self.enterContext(patch.object(mcp_assets,"path_for",return_value=self.clip))
        self.enterContext(patch.object(mcp_tasks.mcp_review,"email",return_value="a@example.com"))
        self.enterContext(patch.object(mcp_tasks.mcp_access,"policy",return_value=("demo.test",)))
        self.enterContext(patch.object(mcp_tasks.mcp_access,"status",return_value={"status":"STOPPED"}))
        self.enterContext(patch.object(b,"issue_link",return_value={}))
        self.enterContext(patch.object(threading.Thread,"start"))
        for tool in tools:
            name=tool["name"]
            if name not in mcp_tasks.AUTO_SCOPES:
                continue
            with self.subTest(name=name):
                values=dict(**self.identity,options=self.opts,plan=self.plan,minutes=30,idempotency_key=name)
                if name=="submit_production_bundle":
                    values["options"]={"pipeline_category":"long_vlog"}
                if name=="start_production_job":
                    values["expected_config_digest"]=self.call(
                        "preview_production",project_id="demo",options=self.opts)["config_digest"]
                if name=="start_batch_production":
                    values["jobs"]=[{"project_id":"demo","options":self.opts}]
                    values["expected_config_digest"]=v2.plans.digest([self.call(
                        "preview_production",project_id="demo",options=self.opts)["config_digest"]])
                if name=="record_video_performance":
                    values.update(output_name="out.mp4",vibe="pov_comedy",hook_formula="flash_forward",
                                  views=12000,avg_watch_sec=18.5,duration_sec=30.0,ctr_pct=4.5,orders=5)
                if name=="edit_pending_job":
                    values["options"]={"target_duration_sec":300}
                if name=="cancel_task":
                    b.tasks["fixture"]=dict(action="prepare_media_analysis",cancel=threading.Event())
                args={k:values.get(k,(v.get("enum") or ["fixture"])[0])
                      for k,v in tool["inputSchema"]["properties"].items()}
                result=self.call(name,**args)
                self.assertTrue(result["autonomous"])
                self.assertIn(result["status"],("accepted","processing"))
                self.assertFalse(b.pending)
                b.tasks.clear()

    def test_autonomous_submit_and_replay(self):
        self.b.autonomous=True
        args=dict(**self.identity,idempotency_key="fresh",options=self.opts)
        self.call("start_production_job",True,**dict(args,machine_id="other"))
        from webapp.mcp_tasks import production
        preview = production.preview
        def fluctuating(*a,**kw):
            return dict(preview(*a,**kw),disk_free_bytes=time.monotonic_ns())
        self.enterContext(patch.object(production,"preview",side_effect=fluctuating))
        first = self.call("start_production_job",**args)
        self.assertTrue(first["autonomous"])
        self.assertTrue(self.call("start_production_job",**args)["replayed"])
        duplicate=self.call("start_production_job",**dict(args,idempotency_key="accidental-new-key"))
        self.assertEqual(duplicate["request_id"],first["request_id"])
        self.assertFalse(self.b.pending)
        self.run_job.assert_called_once()

    def test_autonomous_no_audit_no_execution(self):
        self.b.autonomous=True
        self.b.audit.log_path=None
        self.call("start_production_job",True,**self.identity,idempotency_key="denied",options=self.opts)
        self.assertFalse(self.b.pending)
        self.run_job.assert_not_called()

    def test_stop_revokes_even_during_range_and_reconnect(self):
        import asyncio
        import threading
        from starlette.requests import ClientDisconnect
        from unittest.mock import Mock
        self.b.autonomous=True
        path=self.root/"05_output"/"v.mp4"
        path.parent.mkdir()
        path.write_bytes(b"a"*500000)
        res=self.call("get_asset_url",**self.identity,idempotency_key="link",kind="video",name="v.mp4",
                      scope="lan",minutes=30)
        key=self.call("get_task_status",request_id=res["request_id"])["urls"][0].split("/")[-1]
        response=self.b.serve(key,"lan")
        old=self.b.closed
        chunks=[]
        async def send(msg):
            if msg["type"]=="http.response.start":
                self.assertEqual(msg["status"],206)
            else:
                chunks.append(msg["body"])
                self.b.stop()
        with patch.object(v2.api,"api_pipeline_status") as pipeline:
            with self.assertRaises(ClientDisconnect):
                asyncio.run(response({"method":"GET","type":"http","asgi":{"spec_version":"2.4"},"headers":[(b"range",b"bytes=0-450000")]},None,send))
            pipeline.assert_not_called()
        self.assertEqual(len(chunks),1)
        self.assertTrue(old.is_set())
        self.assertFalse(self.b.autonomous)
        self.b.proc=Mock()
        self.b.proc.poll.return_value=None
        self.b.closed=threading.Event()
        with self.assertRaises(HTTPException):
            self.b.serve(key,"lan")
        with self.assertRaises(ValueError):
            self.b.issue_link("demo","zip",path,30,session=old)

    def test_named_tunnel_owned_only(self):
        from webapp import mcp_access
        import threading
        from unittest.mock import Mock
        service=Mock(lifecycle=threading.RLock(),_proc=None)
        proc=Mock()
        def start(cancel=None):
            service._proc=proc
            return {"success":True,"publicUrl":"https://demo.test"}
        service.start_tunnel.side_effect=start
        with patch.object(v2.api,"tunnel_service",service), patch.object(mcp_access,"policy",return_value=("demo.test",)), \
                patch.object(mcp_access,"status",return_value={"status":"STOPPED"}) as status,patch("threading.Timer"):
            status.return_value={"status":"ACTIVE"}
            mcp_access.change(v2.api,True,bridge=self.b,session=self.b.closed)
            self.assertIsNone(self.b.named_proc)
            status.return_value={"status":"STOPPED"}
            mcp_access.change(v2.api,True,bridge=self.b,session=self.b.closed)
            self.assertIs(self.b.named_proc,proc)
            self.b.stop()
            service.stop_tunnel.assert_called_once_with(expected=proc)

    def test_trust(self):
        self.grant()
        args=dict(**self.identity,idempotency_key="fresh",options=self.opts)
        self.assertTrue(self.call("start_production_job",**args)["trusted"])
        req=self.run_job.call_args.args[0]
        self.assertFalse(req.preserve_longform_script)
        self.assertEqual(req.codex_effort,"medium")
        self.assertTrue(self.call("start_production_job",**args)["replayed"])
        args["idempotency_key"]="again"
        self.assertEqual(self.call("start_production_job",**args)["status"],"pending_approval")
        self.run_job.assert_called_once()

    def test_expiry_and_scope(self):
        self.grant()
        self.assertFalse(self.b._trusted("stop_now",self.identity,{}))
        self.assertFalse(self.b._trusted("submit_director_plan",dict(project_id="else"),{"plan_id":"id"}))
        self.b.grant["expires"]=0
        self.assertEqual(self.b.policy()["mode"],"manual")

    def test_bundle(self):
        proposal=self.call("submit_production_bundle",**self.identity,idempotency_key="bundle",
                           plan=self.plan,options={"pipeline_category":"long_vlog"})
        self.assertFalse(self.run_job.called)
        self.approve()
        job=self.run_job.call_args.args[0]
        self.assertEqual(job.mcp_mode,"director")
        receipt=self.call("get_task_status",request_id=proposal["request_id"])
        self.assertEqual(receipt["plan_id"],job.director_plan_id)
        self.assertEqual(receipt["status"],"accepted")

    def test_hybrid(self):
        opts=dict(self.opts,production_mode="hybrid",creative_brief="Chuyện vườn",must_keep="Ông Hàng Xóm",
                  avoid="CTA",speaker_a_name="Bé Bảy",target_duration_sec=300,listen_before_render=True)
        self.call("preview_production",True,project_id="demo",options=dict(opts,codex_effort="high"))
        self.call("start_production_job",**self.identity,idempotency_key="hybrid",options=opts)
        self.approve()
        req=self.run_job.call_args.args[0]
        self.assertIn("Ông Hàng Xóm",req.product_note)
        self.assertTrue(req.listen_before_render)
        self.assertEqual(req.speaker_a_name,"Bé Bảy")
        self.assertEqual(req.target_duration_sec,300)
        self.assertEqual(req.director_plan_id,"")

    def test_photos(self):
        folder=self.root/"05_output/best_photos"
        folder.mkdir(parents=True)
        from PIL import Image
        Image.new("RGB",(20,20)).save(folder/"one.jpg")
        for bad in ("../one.jpg","file:abc","..\\one.jpg"):
            with self.assertRaises(ValueError):
                mcp_assets.path_for(v2.api,"demo","photo",bad)
        r=self.call("get_asset_url",**self.identity,idempotency_key="getphoto",kind="photo",name="one.jpg",minutes=30,scope="lan")
        self.approve()
        receipt=self.call("get_task_status",request_id=r["request_id"])
        k=receipt["urls"][0].split("/")[-1]
        self.assertEqual(self.b.serve(k,"lan").media_type,"image/jpeg")
        with self.assertRaises(HTTPException):
            self.b.serve(k,"quick")
        self.b.configure_policy({"action":"revoke"})
        with self.assertRaises(HTTPException):
            self.b.serve(k,"lan")

    def test_preflight(self):
        timeline={"chapters":[dict(index=1,start_sec=0,end_sec=12)],"segments":[
            dict(timeline_start=0,timeline_end=12,keep_original_speech=True,speech_windows_tl=[[0,11.5]])]}
        result=intent.preflight(timeline,self.plan)
        self.assertEqual(result["chapters"][0]["at_risk"],[1])

    def test_url_block(self):
        for url in ("http://127.0.0.1","https://oaiusercontent.com@example.com","https://example.com"):
            with self.assertRaises(ValueError):
                mcp_assets.remote_image(dict(download_url=url,file_id="x"))

    def test_attachments_and_scope(self):
        schema = self.b.rpc.handle_message({"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]
        self.assertEqual(next(s for s in schema if s["name"]=="import_sticker")["_meta"]["openai/fileParams"],["image"])
        self.call("import_sticker",**self.identity,idempotency_key="image",image={
            "file_id":"file1","download_url":"https://files.openai.com/secret"},border=12,effect="wiggle")
        item=next(iter(self.b.pending.values()))
        self.assertNotIn("secret",str(self.b.display(item)))
        hidden=v2.managed.dispatcher(v2.api,dict(self.b.settings,assets=False),self.b.propose,None,self.b)
        for tool in ("get_asset_url","list_assets","create_sticker","open_quick_review"):
            self.assertNotIn(tool,hidden.tool_names)

    def test_lan_preview_only(self):
        self.b.configure_policy(dict(action="grant",hours=8,jobs=1,project_id="demo",preview_links=True))
        args=dict(self.identity,kind="video",scope="lan",minutes=30)
        self.assertFalse(self.b._trusted("get_asset_url",args,{}))
        self.assertFalse(self.b._trusted("get_asset_url",dict(args,kind="preview",scope="named"),{}))
        self.assertTrue(self.b._trusted("get_asset_url",dict(args,kind="preview"),{}))
        self.assertEqual(self.b.grant["remaining"],1)

    def test_no_preview_fallback_and_file_ranges(self):
        out=self.root/"05_output"
        out.mkdir()
        path=out/"demo.mp4"
        path.write_bytes(b"abcdefghijkl")
        with patch.object(v2.api,"_find_existing_review_path",return_value=(None,"")):
            self.call("get_asset_url",True,**self.identity,idempotency_key="preview",kind="preview",
                      scope="lan",name="demo.mp4",minutes=30)
        from webapp import mcp_review
        from fastapi.testclient import TestClient
        from fastapi import FastAPI
        app=FastAPI()
        mcp_review.register(app,self.b)
        link=self.b.issue_link("demo","video",path,30)["urls"][0]
        with TestClient(app) as client:
            self.assertEqual(client.get(link,headers={"cf-ray":"no"}).status_code,404)
            r=client.get(link,headers={"range":"bytes=3-6"})
            self.assertEqual((r.status_code,r.content),(206,b"defg"))
            self.assertEqual(client.get(link,headers={"range":"bytes=-2"}).content,b"kl")
            self.b.links[link.split("/")[-1]]["expires"]=0
            self.assertEqual(client.get(link).status_code,404)

    def test_invalid_source_and_style(self):
        self.call("preview_production",True,project_id="demo",options=dict(self.opts,title_style="unknown"))
        self.call("start_production_job",**self.identity,idempotency_key="pre",options=self.opts)
        self.clip.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.approve()
        self.run_job.assert_not_called()

    def test_import_host_policy(self):
        import os
        with patch.dict(os.environ,OPENREEL_ASSET_HOSTS="media.example"):
            with self.assertRaises(ValueError):
                mcp_assets.external_source("https://media.example.evil/test.mp4")
            with patch("socket.getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",443))]):
                with self.assertRaises(ValueError):
                    mcp_assets.fetch_external("https://media.example/test.mp4","raw")

    def test_quick_requires_email(self):
        import os
        with patch.dict(os.environ,OPENREEL_ACCESS_EMAIL="*@example.com"):
            self.call("open_quick_review",True,machine_id=self.identity["machine_id"],idempotency_key="open",minutes=30)
        self.assertFalse(self.b.quick.server)

    def test_anchors_and_legacy(self):
        legacy = v2.plans.validate(self.root,self.plan)
        turn = legacy["chapters"][0]["narration_blocks"][0]
        self.assertNotIn("evidence",turn)
        turn.update(evidence={"clip":"a.mp4","second":12.5},visual_highlight="reaction")
        script=v2.plans.validate(self.root,legacy)
        timeline=dict(segments=[dict(abs_path=str(self.clip),chapter_index=1,start=12,end=14,
                                     timeline_start=3,timeline_end=5)])
        report=intent.bind_evidence(timeline,script,{})
        self.assertEqual(report["matches"][0]["shown_sec"],3.5)
        self.assertEqual(timeline["segments"][0]["timeline_start"],3)
        timeline["segments"][0]["start"]=13
        self.assertEqual(intent.bind_evidence(timeline,script,{})["review"][0]["reason"],"evidence_outside_cut")

    def test_quoted_lines(self):
        opts=dict(self.opts,production_mode="hybrid",creative_brief="Về vườn",required_lines=["Trời hôm nay"],
                  forbidden_phrases=["Đặt hàng ngay"],cli_call_limit=2)
        self.call("start_production_job",**self.identity,idempotency_key="quotes",options=opts)
        self.approve()
        req=self.run_job.call_args.args[0]
        intent.check_words(req,self.plan)
        with self.assertRaises(ValueError):
            intent.check_words(req,self.plan,[[1,1]])
        self.assertEqual(req.cli_call_limit,2)

    def test_cli_limit(self):
        from ai_provider import call_configured_cli_providers, AIProviderError
        from unittest.mock import Mock
        callback=Mock(return_value={"provider":"codex_cli","response":"ok"})
        opts=dict(cfg={"ai_provider":"codex","_mcp_calls_remaining":1},codex_caller=callback,agy_caller=callback)
        call_configured_cli_providers("test",**opts)
        with self.assertRaises(AIProviderError):
            call_configured_cli_providers("test",**opts)
        callback.assert_called_once()

    def sticker_import(self, responses, key="jpeg", url="https://files.openai.com/photo?sig=SECRET_TEST", **options):
        import socket, urllib3
        import sticker_studio
        self.b.autonomous=True
        self.enterContext(patch.object(sticker_studio,"DIR_CUSTOM_STICKERS",self.root/"stickers"))
        with patch.object(socket,"getaddrinfo",return_value=[(None,None,None,None,("1.1.1.1",443))]), \
                patch.object(urllib3.HTTPSConnectionPool,"urlopen",side_effect=responses) as download:
            res=self.call("import_sticker",**self.identity,idempotency_key=key,border=10,effect="pop_shake",**options,
                image={"file_id":"file-test","download_url":url,"mime_type":"image/jpeg","file_name":"photo.jpg"})
            self.assertEqual(res["status"],"processing")
            for _ in range(200):
                receipt=self.call("get_task_status",request_id=res["request_id"])
                if receipt["status"]!="processing":
                    break
                time.sleep(.01)
            self.assertNotEqual(receipt["status"],"processing")
            self.assertNotIn("SECRET_TEST",str(receipt))
            self.assertNotIn("SECRET_TEST",self.b.audit.log_path.read_text("utf8"))
            return receipt,download.call_count

    @staticmethod
    def picture(fmt="JPEG",animated=False):
        from PIL import Image
        import io
        buf=io.BytesIO()
        img=Image.new("RGB",(160,90),"red")
        options={}
        if fmt=="JPEG":
            exif=Image.Exif()
            exif[274]=6
            options["exif"]=exif
        if animated:
            options.update(save_all=True,append_images=[Image.new("RGB",img.size,"blue")],duration=100)
        img.save(buf,format=fmt,**options)
        return buf.getvalue()

    @staticmethod
    def response(data=b"",status=200,**headers):
        import io, urllib3
        return urllib3.HTTPResponse(body=io.BytesIO(data),status=status,headers=headers,preload_content=False)

    def test_import_sticker_local_cutout(self):
        import io
        from PIL import Image, ImageDraw
        img = Image.new("RGB",(300,300),"white")
        ImageDraw.Draw(img).ellipse((50,50,250,250), fill="navy")
        buf = io.BytesIO()
        img.save(buf,"JPEG")
        receipt,_ = self.sticker_import([self.response(buf.getvalue())],background_mode="solid",quality="fast")
        self.assertEqual(receipt["background"]["method"], "solid", receipt)
        self.assertEqual(receipt["background"]["max_dim"],512)
        self.assertEqual(receipt["effect"],"pop_shake")

    def test_import_jpeg_redirect_and_preview(self):
        receipt,count=self.sticker_import([self.response(status=302,Location="https://cdn.oaiusercontent.com:443/test"),
                                           self.response(self.picture())])
        self.assertEqual(count,2)
        self.assertEqual(receipt["status"],"completed",receipt)
        self.assertEqual(receipt["effect"],"pop_shake")
        self.assertGreater(receipt["height"],receipt["width"])
        self.assertTrue(receipt["id"].startswith("custom:"))
        preview=receipt["preview"]
        result=self.b.dispatch("session",{"jsonrpc":"2.0","method":"tools/call","id":1,
                 "params":{"name":preview["tool"],"arguments":preview["arguments"]}})
        self.assertTrue(any(b["type"]=="image" for b in result["result"]["content"]))

    AZURE = "oaisdmntprindiasocentral.blob.core.windows.net"
    BLOB = "https://" + AZURE + "/private/photo.jpg?sp=r&sr=b&se=2099-01-01T00%3A00%3A00Z&sig=SECRET_TEST"

    def test_chatgpt_azure_blob(self):
        import os
        with patch.dict(os.environ,OPENREEL_ATTACHMENT_HOSTS="",OPENREEL_ASSET_HOSTS=""):
            receipt,n=self.sticker_import([self.response(self.picture())],url=self.BLOB)
            self.assertEqual(n,1)
            self.assertEqual(receipt["status"],"completed",receipt)
            self.assertTrue(receipt["id"].startswith("custom:"))
            self.assertEqual(receipt["preview"]["tool"],"get_asset_preview")
            receipt,n=self.sticker_import([self.response(status=302,Location=self.BLOB),
                                           self.response(self.picture())],key="redirect")
            self.assertEqual(n,2)
            self.assertEqual(receipt["status"],"completed",receipt)
            with self.assertRaises(ValueError):
                mcp_assets.external_source(self.BLOB)

    def test_flexible_images_and_azure(self):
        self.b.settings["attachment_mode"]="flexible"
        blob=self.BLOB.replace(self.AZURE,"futurecdn123.blob.core.windows.net")
        for i,url in enumerate([blob,"https://new.cdn.example/photo?sig=SECRET_TEST"]):
            receipt,n=self.sticker_import([self.response(self.picture())],key="dyn"+str(i),url=url)
            self.assertEqual(n,1)
            self.assertEqual(receipt["status"],"completed",receipt)
            self.assertTrue(receipt["source"]["dynamic"])
            self.assertEqual(receipt["source"]["attachment_mode"],"flexible")
            with self.assertRaises(ValueError):
                mcp_assets.external_source(url)
        for i,url in enumerate([blob.split("?")[0],blob.replace("sp=r","sp=rw"),blob.replace("&sr=b","")]):
            receipt,n=self.sticker_import([],key="sas"+str(i),url=url)
            self.assertEqual(n,0)
            self.assertEqual(receipt["error"]["code"],"ATTACHMENT_INVALID_SCOPE")

    def test_flexible_redirect_and_rate(self):
        self.b.settings["attachment_mode"]="flexible"
        url="https://new.cdn.example/file"
        receipt,n=self.sticker_import([self.response(status=302,Location="https://second.example/file")],url=url)
        self.assertEqual(n,1)
        self.assertEqual(receipt["error"]["code"],"ATTACHMENT_REDIRECT_BLOCKED")
        receipt,n=self.sticker_import([self.response(status=302,Location="/new"),self.response(self.picture())],
                                     url=url,key="same")
        self.assertEqual(n,2)
        self.assertEqual(receipt["status"],"completed")
        self.assertEqual(len(self.b.attachment_attempts),2)
        self.b.attachment_attempts.extend([time.monotonic()]*10)
        receipt,n=self.sticker_import([],url=url,key="rate")
        self.assertEqual(n,0)
        self.assertEqual(receipt["error"]["code"],"ATTACHMENT_RATE_LIMIT")

    def test_flexible_replay_and_invalid_content(self):
        self.b.settings["attachment_mode"]="flexible"
        url="https://new.example/file?sig=SECRET_TEST"
        args=dict(**self.identity,idempotency_key="same",border=10,effect="pop_shake",
                  image=dict(file_id="file-test",download_url=url,mime_type="image/jpeg",file_name="photo.jpg"))
        self.call("import_sticker",True,**dict(args,machine_id="OR-WRONG"))
        receipt,n=self.sticker_import([self.response(self.picture(),**{"Content-Type":"application/octet-stream"})],
                                      url=url,key="same")
        self.assertEqual(receipt["status"],"completed")
        self.assertTrue(self.call("import_sticker",**args)["replayed"])
        self.assertEqual(len(self.b.attachment_attempts),1)
        for i,(headers,code) in enumerate([
            ({"Content-Type":"text/html"},"IMAGE_FORMAT_UNSUPPORTED"),
            ({"Content-Type":"image/jpeg"},"IMAGE_DECODE_FAILED"),
            ({"Content-Encoding":"gzip"},"ATTACHMENT_INVALID_RESPONSE"),
            ({"Content-Length":"16000000"},"IMAGE_TOO_LARGE")]):
            receipt,_=self.sticker_import([self.response(b"not an image",**headers)],key="dynbad"+str(i),url=url)
            self.assertEqual(receipt["error"]["code"],code)

    def test_flexible_dns_and_url_checks(self):
        import socket,urllib3
        self.b.settings["attachment_mode"]="flexible"
        def fetch(host):
            mcp_assets.remote_image(dict(file_id="image",download_url="https://"+host+"/img"),bridge=self.b)
        with patch.object(socket,"getaddrinfo") as dns:
            for host in ("127.0.0.1","localhost","router.lan","[::1]","a:b@cdn.example","image.example:8080"):
                with self.assertRaises(ValueError):
                    fetch(host)
            dns.assert_not_called()
        for ip in ("192.168.0.202","::1","fd00::1","64:ff9b::a00:1","169.254.169.254","168.63.129.16"):
            with patch.object(socket,"getaddrinfo",return_value=[(2,1,6,"",("1.1.1.1",443)),(2,1,6,"",(ip,443))]), \
                    patch.object(urllib3.HTTPSConnectionPool,"urlopen") as get:
                with self.assertRaisesRegex(ValueError,"công khai"):
                    fetch("new.example")
                get.assert_not_called()

    def test_azure_deny_untrusted_before_network(self):
        import os
        with patch.dict(os.environ,OPENREEL_ATTACHMENT_HOSTS=""):
            for i,(host,code) in enumerate([
                ("oaisdmntpranother.blob.core.windows.net","ATTACHMENT_SOURCE_UNVERIFIED"),
                ("untrusted.blob.core.windows.net","ATTACHMENT_SOURCE_UNVERIFIED"),
                (self.AZURE+".example","ATTACHMENT_HOST_NOT_ALLOWED"),
                ("prefix."+self.AZURE,"ATTACHMENT_SOURCE_UNVERIFIED"),
                ("user@"+self.AZURE,"ATTACHMENT_INVALID"),
                (self.AZURE+":8443","ATTACHMENT_INVALID")]):
                receipt,n=self.sticker_import([],key="badhost"+str(i),url=self.BLOB.replace(self.AZURE,host))
                self.assertEqual(n,0)
                self.assertEqual(receipt["error"]["code"],code)
                self.assertFalse(receipt["diagnostics"]["download_started"])

    def test_azure_scope_and_tls(self):
        import urllib3
        for i,url in enumerate([self.BLOB.replace("2099","2001"),self.BLOB.replace("sp=r","sp=rw"),
                                self.BLOB+"&sp=r",self.BLOB.replace("sr=b","sr=c"),self.BLOB+"&comp=list"]):
            receipt,n=self.sticker_import([],key="scope"+str(i),url=url)
            self.assertEqual(n,0)
            self.assertEqual(receipt["error"]["code"],"ATTACHMENT_INVALID_SCOPE" if i else "ATTACHMENT_SIGNATURE_EXPIRED")
        receipt,n=self.sticker_import([urllib3.exceptions.SSLError("SECRET_TEST")],url=self.BLOB)
        self.assertEqual(receipt["error"]["code"],"ATTACHMENT_TLS_ERROR")
        receipt,n=self.sticker_import([self.response(status=307,Location="https://files.openai.com/other")],
                                      key="cross",url=self.BLOB)
        self.assertEqual(n,1)
        self.assertEqual(receipt["error"]["code"],"ATTACHMENT_REDIRECT_BLOCKED")

    def test_azure_redirect_rechecks_all_addresses(self):
        import socket,urllib3
        public=(2,1,6,"",("1.1.1.1",443))
        for blocked in ("::1","::ffff:127.0.0.1","169.254.169.254","192.168.0.1","168.63.129.16"):
            with patch.object(socket,"getaddrinfo",side_effect=[[public],[public,(2,1,6,"",(blocked,443))]]), \
                    patch.object(urllib3.HTTPSConnectionPool,"urlopen",return_value=self.response(status=302,Location=self.BLOB)) as fetch:
                with self.assertRaisesRegex(ValueError,"công khai"):
                    mcp_assets.remote_image(dict(download_url="https://files.openai.com/x",file_id="test"))
                fetch.assert_called_once()

    def test_import_diagnostics(self):
        cases=[
            ([self.response(status=307,Location="https://invalid.example/image?sig=SECRET_TEST")],"ATTACHMENT_HOST_NOT_ALLOWED"),
            ([self.response(status=302,Location="/loop") for _ in range(4)],"DOWNLOAD_REDIRECT_BLOCKED"),
            ([self.response(b"corrupt")],"IMAGE_DECODE_FAILED"),
            ([self.response(**{"Content-Length":str(16000000)})],"IMAGE_TOO_LARGE"),
            ([TimeoutError("SECRET_TEST")],"DOWNLOAD_TIMEOUT"),
            ([self.response(status=410)],"ATTACHMENT_GONE"),
            ([self.response(status=403)],"DOWNLOAD_HTTP_ERROR"),
            ([self.response(status=404)],"DOWNLOAD_HTTP_ERROR"),
            ([self.response(status=429)],"DOWNLOAD_HTTP_ERROR")]
        for i,(responses,expected) in enumerate(cases):
            with self.subTest(i=i):
                receipt,_=self.sticker_import(responses,key=str(i))
                self.assertEqual(receipt["error"]["code"],expected,receipt)
                self.assertIn("elapsed_ms",receipt["diagnostics"])
                if i==0:
                    self.assertEqual(receipt["diagnostics"]["host"],"invalid.example")
                if i==8:
                    self.assertTrue(receipt["error"]["retryable"])
                    self.assertEqual(receipt["diagnostics"]["http_status"],429)

    def test_animated_attachment_and_verified_extra_host(self):
        import os, sticker_studio
        with patch.dict(os.environ,OPENREEL_ATTACHMENT_HOSTS="download.example"), \
                patch.object(sticker_studio,"_convert_animated_image_to_webm",return_value=False):
            for fmt in ("GIF","WEBP"):
                receipt,_=self.sticker_import([self.response(self.picture(fmt,True))],key=fmt,
                                             url="https://download.example/file?sig=SECRET_TEST")
                self.assertEqual(receipt["kind"],"animated",receipt)
                self.assertEqual(receipt["frames"],2)
            failed,count=self.sticker_import([],key="blocked",url="https://other.download.example/image")
            self.assertEqual(count,0)
            self.assertEqual(failed["error"]["code"],"ATTACHMENT_HOST_NOT_ALLOWED")
            self.assertFalse(failed["diagnostics"]["download_started"])

    def test_import_cancel_mid_download(self):
        import sticker_studio
        response=self.response()
        def stream(*args,**kwargs):
            yield b"partial"
            self.b.closed.set()
            for task in self.b.tasks.values():
                task["cancel"].set()
            yield b"rest"
        with patch.object(response,"stream",side_effect=stream),patch.object(sticker_studio,"create_diecut_sticker") as create:
            receipt,_=self.sticker_import([response])
            self.assertEqual(receipt["status"],"cancelled")
            self.assertEqual(receipt["error"]["code"],"SESSION_REVOKED")
            create.assert_not_called()

    def test_background_error_never_exposes_exception(self):
        with patch.object(mcp_assets,"run",side_effect=RuntimeError("https://example.org?token=SECRET_TEST")):
            receipt,_=self.sticker_import([])
            self.assertEqual(receipt["error"]["code"],"TASK_FAILED")
            self.assertEqual(receipt["stage"],"import_sticker")

    def test_import_effect_rollback(self):
        import sticker_studio
        with patch.object(sticker_studio,"set_sticker_effect",side_effect=OSError("SECRET_TEST")):
            receipt,_=self.sticker_import([self.response(self.picture("PNG"))])
        self.assertEqual(receipt["error"]["code"],"STICKER_SAVE_FAILED")
        self.assertFalse(list((self.root/"stickers").glob("*.png")))

    def test_image_formats_and_abort(self):
        import threading,socket
        for fmt in ("WEBP","GIF"):
            data=self.picture(fmt,True)
            self.assertTrue(mcp_assets.image_bytes(data)[2])
        ev=threading.Event()
        ev.set()
        args=dict(download_url="https://files.openai.com/x",file_id="f")
        with patch.object(socket,"getaddrinfo",return_value=[(None,None,None,None,("127.0.0.1",443))]) as dns:
            with self.assertRaises(ValueError):
                mcp_assets.remote_image(args,ev)
            dns.assert_not_called()
            with self.assertRaisesRegex(ValueError,"công khai"):
                mcp_assets.remote_image(args)

    def test_sticker_preview_delivery(self):
        import base64,io,json
        from PIL import Image
        seen=[]
        dispatch=self.b.dispatch
        def capture(secret,msg):
            res=dispatch(secret,msg)
            if msg["params"]["name"]=="get_task_status":
                seen.append((msg["params"]["arguments"],res["result"]))
            return res
        with patch.object(self.b,"dispatch",side_effect=capture):
            receipt,_=self.sticker_import([self.response(self.picture())])
        args,first=seen[-1]
        self.assertEqual(first["structuredContent"],json.loads(first["content"][0]["text"]))
        self.assertEqual(first["content"][1]["mimeType"],"image/jpeg")
        self.assertNotIn(first["content"][1]["data"],str(self.b._previous(args["request_id"])))
        def raw(tool,**kw):
            return dispatch("session",dict(jsonrpc="2.0",id=2,method="tools/call",
                params=dict(name=tool,arguments=kw)))["result"]
        self.assertEqual(len(raw("get_task_status",**args)["content"]),1)
        self.assertEqual(len(raw("get_task_status",**args,include_preview=True)["content"]),2)
        self.call("get_task_status",True,**args,include_preview="false")
        legacy=receipt["preview"]["legacy_arguments"]
        self.assertEqual(legacy["project_id"],"__shared_stickers__")
        preview=raw("get_asset_preview",**legacy)
        self.assertEqual(preview["structuredContent"]["data"]["items"][0]["effect"],"pop_shake")
        png=preview["_meta"]["previews"][0]
        self.assertEqual(png["mimeType"],"image/png")
        with Image.open(io.BytesIO(base64.b64decode(png["data"]))) as image:
            self.assertEqual(image.mode,"RGBA")
        with patch.object(mcp_assets,"preview",side_effect=FileNotFoundError):
            old=self.call("get_task_status",**args,include_preview=True)
            self.assertEqual(old["status"],"completed")
            self.assertIn("warning",old["preview"])

    def test_import_sticker_while_rendering(self):
        with patch.dict(v2.api.PIPELINE_STATE, running=True):
            receipt, requests = self.sticker_import([self.response(self.picture())])
            self.assertEqual(receipt["status"], "completed", receipt)
            self.assertEqual(requests, 1)
            self.assertTrue(v2.api.MCP_ANALYSIS_IDLE.is_set())

    def test_album_waits_for_render_then_runs(self):
        self.b.autonomous = True
        with patch.dict(v2.api.PIPELINE_STATE,running=True), patch.object(
                mcp_assets,"run",return_value={"photo_count":1}) as run:
            res = self.call("extract_best_photos", **self.identity,idempotency_key="album-wait",
                            clips=[],count=1,use_ai=False)
            for _ in range(100):
                receipt = self.call("get_task_status",request_id=res["request_id"])
                if receipt["status"] == "queued":
                    break
                time.sleep(.01)
            self.assertEqual(receipt["waiting_for"],"machine")
            run.assert_not_called()
            v2.api.PIPELINE_STATE["running"] = False
            for _ in range(100):
                receipt = self.call("get_task_status",request_id=res["request_id"])
                if receipt["status"] == "completed":
                    break
                time.sleep(.01)
            self.assertEqual(receipt["status"],"completed",receipt)
            run.assert_called_once()

    def test_sticker_waiting_status_and_replay(self):
        self.b.sticker_lock.acquire()
        owns_lock = True
        try:
            with patch.object(mcp_assets, "run", return_value={"id":"custom:demo.png","filename":"demo.png"}) as run:
                self.b.autonomous = True
                args = dict(self.identity, idempotency_key="waiting", border=10, effect="pop_shake",
                            image={"file_id":"file-test","download_url":"https://files.openai.com/photo",
                                   "mime_type":"image/jpeg","file_name":"photo.jpg"})
                res = self.call("import_sticker", **args)
                for _ in range(100):
                    receipt = self.call("get_task_status",request_id=res["request_id"])
                    if receipt["status"] == "queued":
                        break
                    time.sleep(.01)
                self.assertEqual(receipt["status"],"queued",receipt)
                self.assertEqual(self.call("import_sticker", **args)["request_id"],res["request_id"])
                run.assert_not_called()
                self.b.sticker_lock.release()
                owns_lock = False
                for _ in range(100):
                    receipt = self.call("get_task_status",request_id=res["request_id"])
                    if receipt["status"] == "completed":
                        break
                    time.sleep(.01)
                self.assertEqual(receipt["status"],"completed",receipt)
                run.assert_called_once()
        finally:
            if owns_lock:
                self.b.sticker_lock.release()

    def test_shared_sticker_without_project(self):
        import sticker_studio
        b = self.b
        b.settings.update(projects=False, images=False, history=False, plans=False)
        b.rpc = v2.managed.dispatcher(v2.api,b.settings,b.propose,None,b)
        self.assertNotIn("create_sticker",b.rpc.tool_names)
        self.assertNotIn("extract_best_photos",b.rpc.tool_names)
        self.assertNotIn("download_asset_bundle",b.rpc.tool_names)
        self.enterContext(patch.object(mcp_assets,"project",side_effect=AssertionError))
        self.enterContext(patch.object(v2.managed,"check_project_access",side_effect=AssertionError))
        del self.identity["project_id"]
        receipt,n = self.sticker_import([self.response(self.picture())])
        self.assertEqual(receipt["status"],"completed",receipt)
        self.assertEqual(receipt["library"],"sticker")
        self.assertNotIn("project_id",receipt["preview"]["arguments"])
        self.assertEqual(n,1)
        self.assertFalse(b.pending)
        name = receipt["filename"]
        self.assertIn(name,str(self.call("list_assets",kind="sticker")))
        self.call("list_assets",True,kind="photo",project_id="demo")
        self.call("get_asset_preview",True,kind="photo",project_id="demo",names=[name])
        response=b.dispatch("session",{"jsonrpc":"2.0","method":"tools/call","id":1,
                "params":{"name":"get_asset_preview","arguments":receipt["preview"]["arguments"]}})
        self.assertTrue(any(t["type"]=="image" for t in response["result"]["content"]))
        req=dict(**self.identity,kind="sticker",scope="lan",name=name,minutes=30,idempotency_key="url")
        res=self.call("get_asset_url",**req)
        self.assertTrue(res["autonomous"])
        self.assertTrue(self.call("get_asset_url",**req,project_id="legacy")["replayed"])
        link=next(iter(b.links))
        self.assertIsNone(b.links[link]["pid"])
        self.assertEqual(b.serve(link,"lan").path,sticker_studio.DIR_CUSTOM_STICKERS/name)
        self.call("get_asset_url",True,**dict(req,kind="raw",project_id="demo"))
        self.assertFalse(self.run_job.called)

    def test_mixed_tools_require_project_for_project_data(self):
        self.call("list_assets",True,kind="photo")
        self.call("get_asset_preview",True,kind="photo",names=["pic.jpg"])
        self.call("get_asset_url",True,kind="raw",scope="lan",minutes=30,name="video.mp4",
                  machine_id=self.identity["machine_id"],idempotency_key="missing")
        self.assertFalse(self.b.pending)

    def test_local_sticker(self):
        from PIL import Image
        import sticker_studio, threading
        folder=self.root/"05_output/best_photos"
        folder.mkdir(parents=True)
        Image.new("RGB",(48,48),"red").save(folder/"one.jpg")
        with patch.object(sticker_studio,"DIR_CUSTOM_STICKERS",self.root/"stickers"):
            args=dict(project_id="demo",kind="photo",name="one.jpg",border=10,effect="wiggle")
            result=mcp_assets.run(self.b,dict(args=args,action="create_sticker"),dict(cancel=threading.Event()))
            self.assertTrue(result["id"].startswith("custom:"))
            self.assertTrue((self.root/"stickers"/result["filename"]).is_file())

    def test_quick_routes_with_mock_tunnel(self):
        import os, requests
        from urllib.parse import urlsplit
        quick=self.b.quick
        def fake_start(port,review_email,cancel=None):
            self.assertEqual(review_email,"a@example.com")
            quick.service.active_port=port
            quick.service.status="ACTIVE"
            quick.service.public_url="https://fixture.trycloudflare.com"
            return {"success":True,"publicUrl":quick.service.public_url}
        with patch.dict(os.environ,OPENREEL_ACCESS_EMAIL="a@example.com"), patch.object(quick.service,"start_tunnel",side_effect=fake_start):
            try:
                quick.start(30)
                port=quick.service.active_port
                base=f"http://127.0.0.1:{port}"
                url=self.b.issue_link("demo","preview",self.clip,30,"quick")["urls"][0]
                headers={"Host":urlsplit(url).netloc}
                with requests.Session() as s:
                    s.trust_env=False
                    for path in ("/","/api/chatgpt/mcp","/api/chatgpt/manage","/docs","/openapi.json"):
                        self.assertEqual(s.get(base+path,headers=headers,timeout=3).status_code,404)
                    self.assertEqual(s.get(base+urlsplit(url).path,headers=headers,timeout=3).content,b"sample")
                    with self.assertRaises(ValueError):
                        self.b.issue_link("demo","video",self.clip,30,"quick")
            finally:
                quick.stop()
            self.assertTrue(self.b.running())
