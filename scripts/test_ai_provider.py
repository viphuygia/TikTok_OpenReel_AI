import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ai_cli  # noqa: E402
from ai_provider import (  # noqa: E402
    AIProviderError,
    call_agy_provider,
    call_configured_cli_providers,
)


class AIProviderTests(unittest.TestCase):
    def test_configured_cli_codex_primary_success(self) -> None:
        calls = []
        recorded = []
        logs = []

        def fake_codex(prompt, **kwargs):
            calls.append(("codex", prompt, kwargs))
            return {
                "response": '{"ok": true}',
                "provider": "codex_cli",
                "model": "gpt-5.4",
                "reported_effort": "medium",
                "usage": {"total_tokens": 321},
                "image_count": len(kwargs.get("images") or ()),
            }

        def fake_agy(prompt, **kwargs):
            raise AssertionError("agy_caller should not be called on primary success")

        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "sheet.jpg"
            img.write_bytes(b"jpg")
            res = call_configured_cli_providers(
                "Prompt goc",
                cfg={
                    "ai_provider": "codex",
                    "ai_provider_fallback": True,
                    "codex_model": "gpt-5.4",
                    "codex_effort": "medium",
                },
                codex_caller=fake_codex,
                agy_caller=fake_agy,
                images=(img,),
                codex_prompt="Prompt codex rieng",
                stage="script",
                record_call=lambda *a, **kw: recorded.append((a, kw)) or {"provider": a[1], "image_count": kw.get("image_count", 0)},
                log_cb=logs.append,
            )

        self.assertEqual(res["response"], '{"ok": true}')
        self.assertEqual(calls[0][1], "Prompt codex rieng")
        self.assertEqual(recorded[0][1]["status"] if "status" in recorded[0][1] else "ok", "ok")
        self.assertIn("[AI] codex_cli · 1 ảnh", logs[0])

    def test_fallback_from_codex_quota_to_agy_and_attaches_images(self) -> None:
        agy_prompts = []
        recorded = []

        def fake_codex(prompt, **kwargs):
            raise RuntimeError("Codex CLI gặp giới hạn sử dụng.")

        def fake_agy(prompt, **kwargs):
            agy_prompts.append(prompt)
            return {"response": "ok from agy", "usage": None}

        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "sheet_1.jpg"
            img.write_bytes(b"jpg")
            res = call_configured_cli_providers(
                "Viet kich ban",
                cfg={
                    "ai_provider": "codex",
                    "ai_provider_fallback": True,
                    "codex_model": "gpt-5.4",
                    "agy_model": "gemini-4-hydrogen-medium",
                    "agy_effort": "medium",
                },
                codex_caller=fake_codex,
                agy_caller=fake_agy,
                images=(img,),
                stage="align",
                record_call=lambda *a, **kw: recorded.append((a, kw)) or {"provider": a[1], "image_count": kw.get("image_count", 0)},
            )

        self.assertEqual(res["response"], "ok from agy")
        self.assertEqual(res["provider"], "agy_cli")
        self.assertIn(str(img.resolve()), agy_prompts[0])
        self.assertEqual(recorded[0][1]["status"], "error")
        self.assertEqual(recorded[1][1]["fallback_from"], "codex")

    def test_fallback_from_agy_empty_response_to_codex(self) -> None:
        def fake_agy(prompt, **kwargs):
            return {"response": "   "}

        def fake_codex(prompt, **kwargs):
            return {"response": "codex rescued", "provider": "codex_cli", "image_count": 0}

        res = call_configured_cli_providers(
            "Test",
            cfg={"ai_provider": "agy", "ai_provider_fallback": True, "codex_model": "gpt-5.4"},
            codex_caller=fake_codex,
            agy_caller=fake_agy,
        )
        self.assertEqual(res["response"], "codex rescued")

    def test_check_cancel_stops_before_calling_provider(self) -> None:
        def boom_cancel():
            raise RuntimeError("PIPELINE_CANCELLED")

        with self.assertRaisesRegex(RuntimeError, "PIPELINE_CANCELLED"):
            call_configured_cli_providers(
                "Test",
                cfg={"ai_provider": "codex"},
                codex_caller=lambda *a, **kw: self.fail("should not run"),
                agy_caller=lambda *a, **kw: self.fail("should not run"),
                check_cancel=boom_cancel,
            )

    def test_call_agy_provider_parses_result_and_delta_and_timeout(self) -> None:
        stream_result = "\n".join([
            json.dumps({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "hi"}}),
            json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "final ok", "duration_seconds": 1.2, "usage": {"tokens": 10}}}),
        ])
        with patch("ai_provider.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=stream_result, stderr="")):
            out = call_agy_provider("ping", executable="agy.exe", cwd=".", model="gemini-3.8-flash-medium", effort="high", valid_efforts={"low", "medium", "high"})
        self.assertEqual(out["response"], "final ok")
        self.assertEqual(out["model"], "gemini-4-hydrogen-medium")
        self.assertEqual(out["usage"], {"tokens": 10})

        stream_delta_only = "\n".join([
            json.dumps({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "chunk1 "}}),
            json.dumps({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "chunk2"}}),
        ])
        with patch("ai_provider.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=stream_delta_only, stderr="")):
            out2 = call_agy_provider("ping", executable="agy.exe", cwd=".")
        self.assertEqual(out2["response"], "chunk1 chunk2")

        with patch("ai_provider.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="agy", timeout=10)):
            with self.assertRaises(AIProviderError) as ctx:
                call_agy_provider("ping", executable="agy.exe", cwd=".", timeout=10)
            self.assertEqual(ctx.exception.status_code, 504)

    def test_codex_app_server_flag_and_fallbacks(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENREEL_USE_CODEX_APP_SERVER", None)
            self.assertFalse(ai_cli.is_codex_app_server_enabled())
            with patch("ai_cli._call_codex_exec", return_value={"response": "exec ok", "provider": "codex_cli"}) as exec_m, \
                 patch.object(ai_cli._APP_SERVER_CLIENT, "run_turn") as turn_m:
                res = ai_cli.call_codex_cli("hi")
            self.assertEqual(res["response"], "exec ok")
            exec_m.assert_called_once()
            turn_m.assert_not_called()

        with patch.dict(os.environ, {"OPENREEL_USE_CODEX_APP_SERVER": "1"}):
            self.assertTrue(ai_cli.is_codex_app_server_enabled())
            with patch("ai_cli._resolve_codex", return_value=(["codex.exe"], "Codex")), \
                 patch.object(ai_cli._APP_SERVER_CLIENT, "run_turn", side_effect=RuntimeError("transport broken")), \
                 patch.object(ai_cli._APP_SERVER_CLIENT, "close") as close_m, \
                 patch("ai_cli._call_codex_exec", return_value={"response": "fallback exec", "provider": "codex_cli"}) as exec_m:
                res2 = ai_cli.call_codex_cli("hi")
            self.assertEqual(res2["response"], "fallback exec")
            close_m.assert_called()
            exec_m.assert_called_once()

            with patch("ai_cli._resolve_codex", return_value=(["codex.exe"], "Codex")), \
                 patch.object(ai_cli._APP_SERVER_CLIENT, "run_turn", side_effect=ai_cli.CodexQuotaError("Codex CLI gặp giới hạn sử dụng.")), \
                 patch("ai_cli._call_codex_exec") as exec_m:
                with self.assertRaisesRegex(ai_cli.CodexQuotaError, "giới hạn"):
                    ai_cli.call_codex_cli("hi")
                exec_m.assert_not_called()

    def test_codex_exec_concise_generic_error(self) -> None:
        with patch("ai_cli._resolve_codex", return_value=(["codex.exe"], "Codex")), \
             patch("ai_cli.subprocess.run", return_value=SimpleNamespace(returncode=2, stdout="", stderr="huge noisy trace")):
            with self.assertRaises(RuntimeError) as ctx:
                ai_cli._call_codex_exec("hi")
            self.assertEqual(str(ctx.exception), "Codex CLI thất bại (mã 2).")

    def test_call_agy_provider_uses_stdin_for_long_prompts(self) -> None:
        import ai_provider
        long_prompt = "X" * 7500
        seen: dict = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = list(cmd)
            seen["kw"] = kw
            return SimpleNamespace(
                returncode=0,
                stdout='{"event":"result","result":{"status":"SUCCESS","response":"OK"}}\n',
                stderr="",
            )

        with patch("ai_provider.subprocess.run", side_effect=fake_run):
            res = ai_provider.call_agy_provider(long_prompt, executable="agy.exe", cwd=".")
        self.assertEqual(res["response"], "OK")
        self.assertIn("--input-format", seen["cmd"])
        self.assertIn("text", seen["cmd"])
        self.assertNotIn("-p", seen["cmd"])
        self.assertEqual(seen["kw"].get("input"), long_prompt)


if __name__ == "__main__":
    unittest.main()
