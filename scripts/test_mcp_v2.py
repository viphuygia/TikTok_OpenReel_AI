import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from webapp import app as api
from webapp import chatgpt_bridge, mcp_access
from mcp_server import managed, plans, catalog


class DirectorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/"projects"/"demo"
        (self.root/"02_video_tho").mkdir(parents=True)
        self.ws = self.root/"04_workspace"
        self.ws.mkdir()
        self.clip = self.root/"02_video_tho"/"a.mp4"
        self.clip.write_bytes(b"sample")
        self.plan = {"schema_version":"2.0","title":"Hành trình","pipeline_category":"long_vlog",
                     "chapters":[{"title":"Ngày đầu","clips":["a.mp4"],"narration_blocks":[{"text":"Trời hôm nay đẹp quá"}]}]}
        self.enterContext(patch("director_services._default_projects_root",return_value=self.root.parent))
        self.enterContext(patch("style_dna.load_global_banned_words",return_value=["không được dùng"]))
        self.enterContext(patch.object(api,"api_get_pipeline_defaults",return_value={"defaults":{
            "target_duration_sec":300,"pipeline_category":"long_vlog","disable_vibe_filter":False,
            "voice_preset":"demo","auto_fit_duration":False}}))
        self.enterContext(patch.object(api,"load_config",return_value={"ai_provider":"codex"}))
        self.enterContext(patch.object(api,"get_gpu_name",return_value="test"))
        self.enterContext(patch.object(api,"api_pipeline_status",return_value={"running":False,"pending_queue":[]}))
        self.run_job = self.enterContext(patch.object(api,"api_pipeline_run_all",return_value={"jobs":[{"job_id":"job1","log_id":"log1"}]}))
        self.enterContext(patch.dict("os.environ", {"OPENREEL_MCP_AUDIT_LOG": str(Path(temp.name) / "test_audit.jsonl")}))
        self.b = chatgpt_bridge.Bridge(api,self.root.parent.parent)
        self.b.settings.update({k:True for k in chatgpt_bridge.FLAGS})
        self.b.proc=Mock()
        self.b.proc.poll.return_value=None
        self.b.secret="session"
        self.b.rpc=managed.dispatcher(api,self.b.settings,self.b.propose,None,self.b)
        self.identity={"machine_id":self.b.settings["machine_id"],"project_id":"demo"}

    def call(self,tool,error=False,**args):
        res=self.b.dispatch("session",{"jsonrpc":"2.0","method":"tools/call","id":1,"params":{"name":tool,"arguments":args}})
        self.assertEqual(res["result"]["isError"],error,res)
        if not error:
            return json.loads(res["result"]["content"][0]["text"])["data"]

    def approve(self):
        self.b.decide(next(iter(self.b.pending.values()))["id"],True)

    def test_discovery(self):
        listing=self.b.dispatch("session",{"jsonrpc":"2.0","method":"tools/list","id":1})["result"]["tools"]
        info=self.call("get_app_overview")
        self.assertTrue(self.b.last_list)
        self.assertEqual(info["tools"]["names"],[s["name"] for s in listing])
        self.assertEqual(len(listing),len(set(info["tools"]["names"])))
        self.assertIn("enable_internet_access",info["tools"]["names"])
        self.assertIn("chapters",self.call("get_schema",name="director_plan")["properties"])
        self.assertTrue(self.call("get_schema",name="settings")["items"])
        self.assertTrue(self.call("get_app_knowledge",topic="vibes")["items"])
        self.assertEqual(info["tools"],self.call("list_capabilities")["manifest"])

    def test_locked_flow(self):
        result=self.call("validate_director_plan",project_id="demo",plan=self.plan)
        self.assertTrue(result["valid"],result)
        req=self.call("submit_director_plan",**self.identity,plan=self.plan,idempotency_key="save")
        self.assertFalse(plans.current(self.root))
        self.approve()
        key=self.call("get_task_status",request_id=req["request_id"])["plan_id"]
        self.assertEqual(key,result["plan_id"])
        self.assertEqual(self.call("get_director_plan",project_id="demo")["plan_id"],key)
        opts={"pipeline_category":"long_vlog","plan_id":key}
        preview=self.call("preview_production",project_id="demo",options=opts)
        self.assertFalse(preview["settings"]["disable_vibe_filter"])
        self.assertEqual(preview["settings"]["voice_preset"],"demo")
        run=self.call("start_production_job",**self.identity,idempotency_key="start",options=opts)
        self.run_job.assert_not_called()
        self.approve()
        self.assertEqual(self.call("get_task_status",request_id=run["request_id"])["jobs"][0]["job_id"],"job1")
        self.assertEqual(self.run_job.call_args.args[0].director_plan_id,key)
        self.assertTrue(self.call("start_production_job",**self.identity,idempotency_key="start",options=opts)["replayed"])
        self.call("start_production_job",True,**self.identity,idempotency_key="start",options={**opts,"aspect_ratio":"16:9"})
        self.run_job.assert_called_once()
        self.clip.write_bytes(b"replacement")
        self.call("preview_production",True,project_id="demo",options=opts)

    def test_revision(self):
        record=plans.prepare(self.root,self.plan)
        key=plans.save(self.root,record)["plan_id"]
        self.assertFalse(self.call("validate_director_plan",project_id="demo",plan=self.plan)["valid"])
        new=plans.prepare(self.root,{**self.plan,"parent_id":key,"title":"Bản hai"})
        plans.save(self.root,new)
        self.assertEqual(plans.load(self.root,key)["title"],self.plan["title"])
        self.assertEqual(plans.load(self.root,plans.current(self.root))["title"],"Bản hai")

    def test_fail_closed(self):
        for changes in ({"chapters":[]},{"title":"không được dùng"},{"shell":"no"},
                        {"chapters":[{**self.plan["chapters"][0],"clips":["../a.mp4"]}]}):
            self.assertFalse(self.call("validate_director_plan",project_id="demo",plan={**self.plan,**changes})["valid"])
        self.call("submit_director_plan",**self.identity,plan=self.plan,idempotency_key="save")
        self.clip.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.approve()
        self.assertFalse(plans.current(self.root))

    def test_timeline_and_privacy(self):
        script=plans.compile_long(plans.validate(self.root,self.plan),{"segments":[
            {"abs_path":str(self.clip),"duration":4,"timeline_start":2,"timeline_end":6}]},"abc")
        self.assertEqual(script["chapters"][0]["start_sec"],2)
        self.assertEqual(script["chapters"][0]["narration_blocks"][0]["text"],"Trời hôm nay đẹp quá")
        (self.root/"project.json").write_text('{"local_only":true}')
        self.call("get_visual_evidence",True,project_id="demo",mode="inspect_scenes",clip_names=["a.mp4"])
        self.call("get_output_review",True,project_id="demo",output_name="../a.mp4",view="thumbnail")

    def test_media_cache_filtering(self):
        key=f"a.mp4|6|{self.clip.stat().st_mtime_ns}"
        rows=[{"text":"a","start":1,"end":2},{"text":"b","start":6,"end":9}]
        (self.ws/"_media_intel_cache.json").write_text(json.dumps({"clips":{key:{"speech_segments":rows}}}))
        self.assertEqual(self.call("get_media_details",project_id="demo",clip_name="a.mp4",start_sec=4)["speech"]["items"],rows[1:])
        self.clip.write_bytes(b"z")
        self.assertFalse(self.call("get_media_overview",project_id="demo")["cache_hit"])

    def test_access_requires_auth(self):
        fake=FastAPI()
        with patch.object(api,"app",fake),patch.dict(os.environ,{},clear=True):
            chatgpt_bridge.register(api,self.root.parent.parent)
            self.call("enable_internet_access",True,machine_id=self.identity["machine_id"],minutes=30,idempotency_key="net")
            client=TestClient(fake)
            self.assertEqual(client.post("/api/chatgpt/review",json={}).status_code,403)
            with patch.object(mcp_access,"policy",return_value=("my.test","issuer","aud","mail")):
                self.assertEqual(client.get("/api/chatgpt/status",headers={"host":"my.test"}).status_code,403)
                self.assertEqual(client.post("/api/chatgpt/mcp",headers={"cf-ray":"1"},json={}).status_code,403)

    def test_access_signature(self):
        import base64, time
        from starlette.requests import HTTPConnection
        from cryptography.hazmat.primitives.asymmetric import rsa, padding
        from cryptography.hazmat.primitives import hashes
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pub = key.public_key().public_numbers()
        def encode(data):
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
        def part(obj):
            return encode(json.dumps(obj).encode())
        jwk = {"kid":"test","kty":"RSA","e":encode(pub.e.to_bytes(3,"big")),"n":encode(pub.n.to_bytes(256,"big"))}
        def check(**override):
            claims = dict(iss="issuer",aud=["aud"],email="mail",exp=time.time()+30)
            claims.update(override)
            core = part({"kid":"test","alg":"RS256"})+"."+part(claims)
            sig = key.sign(core.encode(),padding.PKCS1v15(),hashes.SHA256())
            req = HTTPConnection({"type":"http","path":"/","headers":[(b"host",b"my.test"),
                                  (b"cf-access-jwt-assertion",(core+"."+encode(sig)).encode())]})
            return mcp_access.authorized(req)
        with patch.object(mcp_access,"policy",return_value=("my.test","issuer","aud","mail")), \
             patch.object(mcp_access,"signing_keys",return_value=[jwk]):
            self.assertTrue(check())
            for change in (dict(email="other"),dict(iss="other"),dict(aud=["other"]),dict(exp=1)):
                self.assertFalse(check(**change))

    def test_voice_options(self):
        opts = dict(pipeline_category="long_vlog",subtitle_lang="bilingual",pacing_preset="turbo",
                    secondary_voice_preset="f5_profile:voice_123",dual_voice_mode="dialogue")
        result = self.call("preview_production",project_id="demo",options=opts)
        self.assertEqual(result["settings"]["pacing_preset"],"turbo")
        self.call("preview_production",True,project_id="demo",options=dict(opts,voice_preset="../bad"))
        self.plan["chapters"][0]["narration_blocks"][0]["speaker"]="B"
        self.assertFalse(self.call("validate_director_plan",project_id="demo",plan=self.plan)["valid"])

    def test_redaction(self):
        self.assertEqual(managed.clean({"api_key":"private","total_tokens":8,"key_selling_points":"ok"}),
                         {"total_tokens":8,"key_selling_points":"ok"})
        self.assertNotIn("sk-123456789",managed.clean("detail sk-123456789"))

    def test_propose_production_plan_and_new_options(self):
        # 1. Tool visibility respects projects scope
        settings_no_proj = dict(self.b.settings, projects=False)
        rpc_no_proj = managed.dispatcher(api, settings_no_proj, self.b.propose, None, self.b)
        names_no_proj = {t["name"] for t in rpc_no_proj.handle_message({"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]}
        self.assertNotIn("propose_production_plan", names_no_proj)

        # 2. Saved longform_config cast + style is inherited and returned cleanly
        (self.ws/"longform_config.json").write_text(json.dumps({
            "content_vibe": "pov_comedy",
            "aspect_ratio": "16:9",
            "target_duration_sec": 120,
            "speaker_a_name": "Nhu",
            "speaker_b_name": "Huy",
            "voice_preset": "edge_hoaimy_koc",
            "secondary_voice_preset": "edge_namminh_review",
            "dual_voice_mode": "dialogue",
            "opening_catchphrase": "Chao may dua nha!",
            "overview_mode": "trailer_montage",
            "overview_hook_style": "peak_moment",
            "disclaimer_enabled": True,
        }, ensure_ascii=False), encoding="utf-8")
        res = self.call("propose_production_plan", project_id="demo", goal="auto")
        self.assertEqual(res["goal_selected"], "long_vlog")
        self.assertEqual(res["project_snapshot"]["saved_cast_names"], ["Nhu", "Huy"])
        self.assertTrue(1 <= len(res["review_summary"]) <= 5)
        self.assertIn("alternative_option", res)
        rec = res["recommended_options"]
        # 3. Recommended options validate cleanly in preview_production & inherit project cast
        prev_res = self.call("preview_production", project_id="demo", options=rec)
        self.assertEqual(prev_res["settings"]["speaker_a_name"], "Nhu")
        self.assertEqual(prev_res["settings"]["speaker_b_name"], "Huy")
        self.assertEqual(prev_res["settings"]["overview_mode"], "trailer_montage")
        # 4. New schema fields validate cleanly and exist in catalog.SAFE
        for f in ("overview_mode", "overview_hook_style", "opening_catchphrase", "disclaimer_enabled", "disclaimer_text"):
            self.assertIn(f, catalog.SAFE)
        managed.validate_options({
            "pipeline_category": "short_tiktok",
            "short_content_mode": "brand_brief",
            "overview_mode": "hook_clip",
            "overview_hook_style": "question",
            "opening_catchphrase": "Khoan dung luot!",
            "disclaimer_enabled": False,
            "disclaimer_text": "Chi mang tinh giai tri",
        })

    def test_batch_propose_and_start_batch_production(self):
        # 1. Batch propose returns compact table & jobs_payload
        batch = self.call("propose_production_plan", project_ids=["demo"], goal="long_vlog")
        self.assertTrue(batch["batch"])
        self.assertEqual(batch["count"], 1)
        self.assertEqual(len(batch["jobs_payload"]), 1)
        self.assertTrue(batch["review_summary"])
        # 2. Knowledge topic=vibes shows only 15 core vibes
        vibes_res = self.call("get_app_knowledge", topic="vibes", limit=50)
        self.assertEqual(vibes_res["total"], 15)
        # 3. start_batch_production validates, approves, verifies digest, and calls api_pipeline_run_all
        self.b.autonomous = True
        with patch.object(api, "api_pipeline_run_all", return_value={"jobs": [{"job_id": "j1", "log_id": "l1"}]}) as run_mock:
            out = self.call(
                "start_batch_production",
                machine_id=self.identity["machine_id"],
                idempotency_key="batch-1",
                jobs=batch["jobs_payload"],
            )
            self.assertEqual(out["status"], "accepted")
            run_mock.assert_called_once()
            # Replay with same idempotency_key does not execute twice
            replay = self.call(
                "start_batch_production",
                machine_id=self.identity["machine_id"],
                idempotency_key="batch-1",
                jobs=batch["jobs_payload"],
            )
            self.assertTrue(replay.get("replayed"))
            self.assertEqual(run_mock.call_count, 1)

    def test_performance_loop_mcp_tools(self):
        import performance_loop as pl
        perf_file = self.root / "perf_test.json"
        with patch.object(pl, "PERF_LOG_PATH", perf_file):
            self.b.autonomous = True
            res = self.call(
                "record_video_performance",
                machine_id=self.identity["machine_id"],
                idempotency_key="perf-1",
                output_name="shop_demo.mp4",
                project_id="demo",
                platform="tiktok_shop",
                vibe="shop_truth_bomb",
                hook_formula="truth_bomb",
                views=25000,
                avg_watch_sec=21.0,
                duration_sec=30.0,
                ctr_pct=6.2,
                orders=14,
            )
            self.assertEqual(res["status"], "accepted")
            ins = self.call("get_performance_insights", vibe="shop_truth_bomb", platform="tiktok_shop", limit=5)
            self.assertEqual(ins["total_records"], 1)
            self.assertEqual(ins["top_hooks"][0]["hook_formula"], "truth_bomb")
            self.assertGreater(ins["top_hooks"][0]["avg_score"], 70)
