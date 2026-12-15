import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from mcp_server.security import MCPSecurityConfig  # noqa: E402
from mcp_server.server import PROTOCOL_VERSION, create_default_dispatcher, create_http_app  # noqa: E402
from webapp.app import OneClickPipelineReq  # noqa: E402


EXPECTED_TOOLS = {
    "list_projects",
    "get_project_brief",
    "get_media_overview",
    "get_visual_evidence",
    "validate_director_plan",
    "submit_director_plan",
    "start_production_job",
    "get_job_status",
    "list_capabilities",
}


class MCPServerTests(unittest.TestCase):
    def _setup_workspace(self, td: str, *, local_only: bool = False) -> tuple[Path, Path, Path]:
        base = Path(td)
        projects = base / "projects"
        repo = base / "repo"
        audit_log = base / "audit.jsonl"
        projects.mkdir()
        repo.mkdir()
        (repo / "style_dna.json").write_text(json.dumps({"style": "genz"}), encoding="utf-8")

        proj = projects / "hue_vlog"
        (proj / "02_video_tho").mkdir(parents=True)
        (proj / "04_workspace" / "frames").mkdir(parents=True)
        (proj / "05_output").mkdir(parents=True)
        (proj / "project.json").write_text(
            json.dumps({"id": "hue_vlog", "name": "Hue Vlog", "local_only": local_only}),
            encoding="utf-8",
        )
        (proj / "02_video_tho" / "clip01.mp4").write_bytes(b"mp4")
        (proj / "04_workspace" / "brand_brief.json").write_text(
            json.dumps({"product_name": "Ký sự Huế", "product_note": "Đi ăn bún bò", "is_longform": True}),
            encoding="utf-8",
        )
        (proj / "04_workspace" / "_media_intel_cache.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "clips": {
                        "clip01.mp4|3|1": {
                            "clip_name": "clip01.mp4",
                            "duration_sec": 6.0,
                            "sharpness": 75.0,
                            "brightness": 120.0,
                            "is_trash": False,
                            "has_audio": True,
                            "speech_sec": 1.2,
                            "speech_segments": [{"start": 0.2, "end": 1.4, "text": "Ngon qua"}],
                            "audio_profile_v1": {"rms_db": -16.5, "high_energy": True},
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return projects, repo, audit_log

    def test_handshake_and_nine_tools_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            projects, repo, audit_log = self._setup_workspace(td)
            cfg = MCPSecurityConfig(audit_log_path=audit_log)
            disp = create_default_dispatcher(projects_root=projects, repo_root=repo, security_cfg=cfg)

            init_res = disp.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(init_res["result"]["protocolVersion"], "2025-03-26")

            self.assertIsNone(disp.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))

            ping_res = disp.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
            self.assertEqual(ping_res["result"], {})

            tools_res = disp.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
            names = {t["name"] for t in tools_res["result"]["tools"]}
            self.assertEqual(names, EXPECTED_TOOLS)

    def test_gate_b_multimodal_visual_evidence_returns_valid_jpeg_image_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            projects, repo, audit_log = self._setup_workspace(td)
            cfg = MCPSecurityConfig(audit_log_path=audit_log)
            disp = create_default_dispatcher(projects_root=projects, repo_root=repo, security_cfg=cfg)

            def fake_extract(_abs_path, _dur, out_jpg, seek_sec=None):
                Image.new("RGB", (120, 70), (240, 120, 40)).save(str(out_jpg), format="JPEG")
                return True

            with patch("longform_vlog._extract_clip_preview_frame_jpg", side_effect=fake_extract):
                res = disp.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 10,
                        "method": "tools/call",
                        "params": {
                            "name": "get_visual_evidence",
                            "arguments": {
                                "project_id": "hue_vlog",
                                "mode": "inspect_scenes",
                                "clip_names": ["clip01.mp4"],
                                "max_frames": 3,
                            },
                        },
                    }
                )
            self.assertFalse(res["result"]["isError"])
            content = res["result"]["content"]
            img_blocks = [c for c in content if c.get("type") == "image"]
            self.assertEqual(len(img_blocks), 1)
            self.assertEqual(img_blocks[0]["mimeType"], "image/jpeg")
            raw = base64.b64decode(img_blocks[0]["data"])
            im = Image.open(io.BytesIO(raw))
            self.assertGreater(im.width, 0)

    def test_security_traversal_local_only_readonly_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            projects, repo, audit_log = self._setup_workspace(td, local_only=True)
            cfg = MCPSecurityConfig(read_only=True, audit_log_path=audit_log, bearer_token="secret-token")
            disp = create_default_dispatcher(projects_root=projects, repo_root=repo, security_cfg=cfg)

            trav = disp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "get_project_brief", "arguments": {"project_id": "../etc"}},
                }
            )
            self.assertTrue(trav["result"]["isError"])

            local_block = disp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "get_visual_evidence", "arguments": {"project_id": "hue_vlog", "mode": "overview"}},
                }
            )
            self.assertTrue(local_block["result"]["isError"])
            self.assertIn("local_only", local_block["result"]["content"][0]["text"])

            ro_plan = disp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "submit_director_plan",
                        "arguments": {
                            "project_id": "hue_vlog",
                            "plan": {"chapters": [{"title": "C1", "clip_name": "clip01.mp4", "narration": "Ok"}]},
                            "idempotency_key": "k1",
                        },
                    },
                }
            )
            self.assertTrue(ro_plan["result"]["isError"])
            self.assertIn("Read-only", ro_plan["result"]["content"][0]["text"])

            ro_job = disp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "start_production_job",
                        "arguments": {"project_id": "hue_vlog", "idempotency_key": "j1"},
                    },
                }
            )
            self.assertTrue(ro_job["result"]["isError"])

            brief_ok = disp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "get_project_brief", "arguments": {"project_id": "hue_vlog"}},
                }
            )
            self.assertFalse(brief_ok["result"]["isError"])
            brief_data = json.loads(brief_ok["result"]["content"][0]["text"])
            self.assertIn("<raw_media_data>", brief_data["brief"]["product_note"])

            audit_lines = audit_log.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(audit_lines), 5)
            self.assertNotIn("secret-token", audit_log.read_text(encoding="utf-8"))

    def test_gate_d_e_f_idempotent_job_http_auth_and_extensibility(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            projects, repo, audit_log = self._setup_workspace(td)
            cfg = MCPSecurityConfig(read_only=False, audit_log_path=audit_log, bearer_token="tok-123")
            disp = create_default_dispatcher(projects_root=projects, repo_root=repo, security_cfg=cfg)

            captured_payloads: list[dict] = []

            def fake_enqueue(payload: dict) -> dict:
                captured_payloads.append(payload)
                return {"queued": True}

            with patch("director_services.ProductionJobService.enqueue_one_click", side_effect=fake_enqueue) as enq_m:
                r1 = disp.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {
                            "name": "start_production_job",
                            "arguments": {
                                "project_id": "hue_vlog",
                                "idempotency_key": "job-uniq-1",
                                "plan_id": "plan-abc",
                                "quality": "4k",
                                "aspect_ratio": "16:9",
                            },
                        },
                    }
                )
                r2 = disp.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 12,
                        "method": "tools/call",
                        "params": {
                            "name": "start_production_job",
                            "arguments": {
                                "project_id": "hue_vlog",
                                "idempotency_key": "job-uniq-1",
                                "quality": "4k",
                            },
                        },
                    }
                )
            enq_m.assert_called_once()
            sent_payload = captured_payloads[0]
            self.assertEqual(sent_payload["project_ids"], ["hue_vlog"])
            self.assertEqual(sent_payload["quality_preset"], "4k")
            self.assertNotIn("project_id", sent_payload)
            self.assertNotIn("video_quality", sent_payload)
            validated_req = OneClickPipelineReq(**sent_payload)
            self.assertEqual(validated_req.project_ids, ["hue_vlog"])
            self.assertEqual(validated_req.quality_preset, "4k")
            self.assertFalse(json.loads(r1["result"]["content"][0]["text"])["replayed"])
            self.assertTrue(json.loads(r2["result"]["content"][0]["text"])["replayed"])

            # Gate F: removing style_dna.json is immediately reflected by list_capabilities without touching MCP code
            (repo / "style_dna.json").unlink()
            cap_res = disp.handle_message(
                {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "list_capabilities", "arguments": {}}}
            )
            self.assertFalse(json.loads(cap_res["result"]["content"][0]["text"])["style_dna_present"])

            # HTTP Bearer Auth enforcement & Streamable HTTP batch/405 behavior
            app = create_http_app(disp, bearer_token="tok-123")
            client = TestClient(app)
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)
            self.assertEqual(client.get("/mcp", headers={"Authorization": "Bearer tok-123"}).status_code, 405)
            self.assertEqual(
                client.post(
                    "/mcp",
                    headers={"Authorization": "Bearer wrong"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                ).status_code,
                401,
            )
            ok_http = client.post(
                "/mcp",
                headers={"Authorization": "Bearer tok-123"},
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            )
            self.assertEqual(ok_http.status_code, 200)
            self.assertEqual(ok_http.headers.get("mcp-protocol-version"), PROTOCOL_VERSION)
            self.assertEqual(ok_http.json()["result"], {})

            batch_http = client.post(
                "/mcp",
                headers={"Authorization": "Bearer tok-123"},
                json=[
                    {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
                ],
            )
            self.assertEqual(batch_http.status_code, 200)
            batch_data = batch_http.json()
            self.assertEqual([item["id"] for item in batch_data], [2, 3])

    def test_stdio_subprocess_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ)
            env["OPENREEL_MCP_AUDIT_LOG"] = str(Path(td) / "stdio_audit.jsonl")
            stdin_data = "\n".join(
                [
                    json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                    json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 3,
                            "method": "tools/call",
                            "params": {"name": "list_capabilities", "arguments": {}},
                        }
                    ),
                ]
            ) + "\n"
            proc = subprocess.run(
                [sys.executable, "-m", "scripts.mcp_server", "--stdio"],
                cwd=str(REPO_ROOT),
                input=stdin_data,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
            self.assertEqual([msg["id"] for msg in lines], [1, 2, 3])
            self.assertEqual(len(lines[1]["result"]["tools"]), 9)
            self.assertFalse(lines[2]["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
