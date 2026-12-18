import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webapp import chatgpt_bridge as mod
from mcp_server import managed


class ChatGPTBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.api = SimpleNamespace(app=FastAPI(), PROJECT_ROOT=root, get_gpu_name=lambda: "test",
                                   _resource_cpu_specs=lambda: {"cpu_threads": 16},
                                   api_pipeline_status=lambda: {"running": True, "active_job":{"id":"a"},
                                                               "pending_queue":[{"id":"b"}]})
        self.b = mod.register(self.api, root)
        self.client = TestClient(self.api.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1234))
        self.origin = {"Origin":"http://127.0.0.1:8000"}
        self.opts = {**mod.FLAGS, "name":"PC", "tunnel":"tunnel_123456"}
        self.b.save(self.opts)

    def enable(self, **overrides):
        self.b.save({**self.opts, **overrides})
        self.b.proc = Mock()
        self.b.proc.poll.return_value = None
        self.b.secret = "test"
        self.b.rpc = managed.dispatcher(self.api, self.b.settings, self.b.propose, self.b.audit)

    def call(self, name, **args):
        r = self.client.post("/api/chatgpt/mcp", headers={"X-OpenReel-Bridge":"test"}, json={
            "jsonrpc":"2.0", "id":1, "method":"tools/call", "params":{"name":name,"arguments":args}})
        return r.json()["result"]

    def test_attachment_mode_is_local_opt_in(self):
        self.assertEqual(self.b.settings["attachment_mode"],"strict")
        body = dict(self.opts,action="save",assets=True,images=True,control=True,attachment_mode="flexible")
        url = "/api/chatgpt/manage"
        self.assertEqual(self.client.post(url,json=body).status_code,403)
        self.assertEqual(self.client.post(url,json=body,headers=self.origin).status_code,200)
        self.assertEqual(mod.Bridge(self.api,self.b.home).settings["attachment_mode"],"flexible")
        with self.assertRaises(ValueError):
            self.b.save(dict(body,attachment_mode="allow_all"))
        self.b.save(dict(body,control=False))
        self.assertEqual(self.b.settings["attachment_mode"],"strict")

    def test_persistent_approval_requires_local_save(self):
        url = "/api/chatgpt/manage"
        self.assertFalse(self.b.settings["always_allow"])
        data = dict(self.opts,action="save",always_allow=True,assets=True,control=True,projects=False,auto=True)
        self.assertEqual(self.client.post(url,json=data).status_code,403)
        self.assertFalse(self.b.settings["always_allow"])
        self.assertEqual(self.client.post(url,json=data,headers=self.origin).status_code,200)
        self.assertTrue(self.b.settings["always_allow"])
        self.assertTrue(self.b.settings["assets"])
        self.assertFalse(self.b.settings["images"])
        with patch.object(self.b, "connect") as connect:
            with self.client:
                connect.assert_called_once()
            self.assertFalse(self.b.settings["user_stopped"])
            self.client.post(url,json={"action":"disconnect"},headers=self.origin).raise_for_status()
            self.assertTrue(mod.Bridge(self.api,self.b.home).settings["user_stopped"])
            self.b.save(dict(data,user_stopped=False))
            with self.client:
                connect.assert_called_once()
        self.b.save(dict(data,always_allow="true"))
        self.assertFalse(self.b.settings["always_allow"])

    def test_local_access_and_defaults(self):
        self.assertEqual(self.client.post("/api/chatgpt/manage", json={"action":"save"}).status_code, 403)
        for bad in ({"Origin":"https://example.com"}, {**self.origin, "Host":"example.com"},
                    {**self.origin, "cf-ray":"test"}):
            self.assertEqual(self.client.post("/api/chatgpt/manage", headers=bad, json={"action":"install"}).status_code, 403)
        self.enable()
        self.assertEqual(self.client.post("/api/chatgpt/mcp", json={}).status_code,403)
        self.assertEqual(self.client.post("/api/chatgpt/mcp", headers={"X-OpenReel-Bridge":"test"}).status_code,400)
        self.assertNotIn("stop_now",self.b.rpc.tool_names)
        self.assertNotIn("get_visual_evidence",self.b.rpc.tool_names)
        self.assertIn(self.b.settings["machine_id"], str(self.call("get_machine_info")))
        self.assertEqual(mod.Bridge(self.api,self.b.home).settings, self.b.settings)
        self.enable(projects=False, history=False, images=True, plans=True)
        for n in ("list_projects","get_job_history","get_visual_evidence","submit_director_plan"):
            self.assertNotIn(n,self.b.rpc.tool_names)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_connect_stop_and_reconnect(self):
        self.b.exe.write_bytes(b"fake")
        self.b.key.write_bytes(b"test")
        self.enterContext(patch.object(mod, "EXE_SHA", mod.hashlib.sha256(b"fake").hexdigest()))
        self.enterContext(patch.object(mod, "protect", return_value=b"dummy"))
        self.b.settings["tunnel"] = "tunnel_" + mod.secrets.token_hex()
        spawn = mod.subprocess.Popen
        def fake_client(*args, **kwargs):
            return spawn([sys.executable, "-c", "import time;time.sleep(20)"], **kwargs)
        with patch.object(mod.subprocess, "Popen", side_effect=fake_client) as launcher:
            self.addCleanup(self.b.stop)
            self.b.connect(autonomous=True)
            self.assertTrue(self.b.autonomous)
            first = self.b.proc
            self.b.connect()
            launcher.assert_called_once()
            self.b.stop()
            self.assertIsNotNone(first.poll())
            self.b.connect()
            self.assertTrue(self.b.running())
            self.assertEqual(launcher.call_count, 2)
            self.assertFalse(self.b.autonomous)
            self.b.user_disconnect()
            self.b.save(dict(self.opts,always_allow=True,auto=True))
            self.b.connect()
            self.assertTrue(self.b.autonomous)
            self.assertFalse(mod.Bridge(self.api,self.b.home).settings["user_stopped"])
            self.b.stop()
            self.b.settings=mod.Bridge(self.api,self.b.home).settings
            self.b.connect()
            self.assertTrue(self.b.autonomous)
            self.assertTrue(self.b.policy()["always_allow"])
            self.b.proc.terminate()
            self.assertTrue(self.b.closed.wait(5))
            with self.b.lock:
                self.assertIsNone(self.b.secret)
                self.assertIsNone(self.b.rpc)

    def test_stale_bridge_warning_clears_on_discovery(self):
        self.enable()
        url = "/api/chatgpt/mcp"
        data = {"jsonrpc":"2.0", "id":1, "method":"tools/list"}
        response = self.client.post(url, json=data, headers={"X-OpenReel-Bridge":"old"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.b.auth_failed)
        self.b.health = 12345
        with patch.object(mod.requests.Session, "get", side_effect=mod.requests.ConnectionError):
            self.assertIn("403", self.client.get("/api/chatgpt/status").json()["note"])
        response = self.client.post(url, json=data, headers={"X-OpenReel-Bridge":"test"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.b.auth_failed)

    def test_ready_requires_recent_poll(self):
        key = 'commands_poll_last_successful_timestamp_seconds{otel_scope_name="controlplane"} '
        with patch.object(mod.time, "time", return_value=1000):
            self.assertFalse(mod.recent_poll(key + "0"))
            self.assertFalse(mod.recent_poll(key + "800"))
            self.assertTrue(mod.recent_poll(key + "9.95e2"))

    def test_approval_and_replay(self):
        self.enable(control=True)
        self.api.PipelineStopReq = dict
        self.api._stop_pipeline = Mock()
        args = dict(job_id="a", machine_id=self.b.settings["machine_id"], idempotency_key="request-1")
        self.assertTrue(self.call("stop_now", **{**args,"machine_id":"other"})["isError"])
        for _ in range(2):
            self.assertIn("pending_approval", str(self.call("stop_now", **args)))
        self.api._stop_pipeline.assert_not_called()
        self.assertEqual(len(self.b.pending),1)
        uid = next(iter(self.b.pending.values()))["id"]
        self.b.decide(uid,True)
        self.api._stop_pipeline.assert_called_once_with({"mode":"immediate"},"a")
        self.assertIn("replayed",str(self.call("stop_now",**args)))
        with self.assertRaises(ValueError):
            self.b.decide(uid, True)

    def test_stale_queue_denial_and_expiry(self):
        self.enable(control=True)
        self.api._resume_pipeline = Mock()
        args = dict(job_id="b",machine_id=self.b.settings["machine_id"])
        for i in range(3):
            self.call("resume_queue",**args,idempotency_key=str(i))
        denied, late, stale = self.b.pending.values()
        self.b.decide(denied["id"],False)
        late["expires"] = 0
        with self.assertRaises(ValueError):
            self.b.decide(late["id"],True)
        self.api.api_pipeline_status = lambda: {"pending_queue":[]}
        with self.assertRaises(ValueError):
            self.b.decide(stale["id"],True)
        self.api._resume_pipeline.assert_not_called()

    def test_render_scope_and_ai(self):
        self.enable(control=True)
        self.api.OneClickPipelineReq = dict
        self.api.api_pipeline_run_all = Mock()
        args = dict(machine_id=self.b.settings["machine_id"], project_id="test", idempotency_key="k")
        options = dict(pipeline_category="long_vlog", target_duration_sec=300, ai_provider="codex")
        with patch.object(managed, "check_project_access"):
            for extra in ({"queue_jobs":[{}]}, {"project_ids":["other"]}, {"target_duration_sec":-1}):
                self.assertTrue(self.call("start_production_job", **args, options={**options,**extra})["isError"])
            self.assertFalse(self.call("start_production_job", **args, options=options)["isError"])
            self.api.api_pipeline_run_all.assert_not_called()
            self.b.decide(next(iter(self.b.pending.values()))["id"], True)
            self.api.api_pipeline_run_all.assert_called_once_with(dict(project_ids=["test"],**options))

    def test_edit_retry_restart_profile(self):
        self.api.api_pipeline_queue_update = Mock()
        self.api.api_pipeline_queue_restart_mode = Mock()
        self.api.api_pipeline_history_get = lambda _: {"item":{"project_id":"P","status":"error"}}
        self.api.api_pipeline_history_requeue = Mock()
        self.api.api_get_resource_profile = lambda **kw: {"profile":{"mode":"eco","vram_reserve_mb":1234}}
        self.api.ResourceProfileReq = dict
        self.api.api_save_resource_profile = Mock()
        managed.execute(self.api,"edit_pending_job",{"job_id":"b","options":{"aspect_ratio":"both"}})
        self.api.api_pipeline_queue_update.assert_called_once_with("b",{"aspect_ratio":"both"})
        managed.execute(self.api,"set_restart_mode",{"job_id":"b","mode":"start_over"})
        self.api.api_pipeline_queue_restart_mode.assert_called_once_with("b","start_over")
        with patch.object(managed,"check_project_access"):
            managed.execute(self.api,"retry_failed_job",{"project_id":"P","log_id":"log"})
        self.api.api_pipeline_history_requeue.assert_called_once_with("log",{"recover_error":True,"start_now":False})
        managed.execute(self.api,"set_resource_mode",{"mode":"turbo"})
        self.api.api_save_resource_profile.assert_called_once_with({"mode":"turbo","vram_reserve_mb":1234})

    @unittest.skipUnless(os.name=="nt","Windows DPAPI")
    def test_key_protection(self):
        key = "sk-" + "a"*30
        res = self.client.post("/api/chatgpt/manage",headers=self.origin,json={**self.opts,"key":key,"action":"save"})
        self.assertTrue(res.json()["has_key"])
        self.assertNotIn(key,res.text + self.b.config.read_text())
        self.assertNotIn(key.encode(),self.b.key.read_bytes())
        self.assertEqual(mod.protect(self.b.key.read_bytes(),True).decode(),key)
