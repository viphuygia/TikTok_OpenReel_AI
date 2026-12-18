from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request, Response

from director_services import (
    DirectorPlanService,
    MediaIntelService,
    ProductionJobService,
    ProjectService,
    StyleService,
)
from .director_tools import register_director_tools
from .media_tools import register_media_tools
from .production_tools import register_production_tools
from .project_tools import register_project_tools
from .security import AuditLogger, MCPSecurityConfig, verify_bearer_token


PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "openreel-director-mcp", "version": "2.0.0"}


class MCPDispatcher:
    """Minimal MCP JSON-RPC 2.0 dispatcher over modular registered tools."""

    def __init__(
        self,
        tools: list[dict[str, Any]],
        *,
        audit_logger: AuditLogger | None = None,
        resources: tuple[dict[str, Any], ...] = (),
    ) -> None:
        self._tools: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, Callable[[dict[str, Any]], Any]] = {}
        self._audit = audit_logger
        self._resources = {r["uri"]: r for r in resources}
        for spec in tools:
            name = str(spec["name"])
            self._tools[name] = {
                "name": name,
                "description": str(spec["description"]),
                "inputSchema": spec["inputSchema"],
                "annotations": spec.get("annotations") or {},
                **({"_meta":spec["_meta"]} if "_meta" in spec else {}),
            }
            self._handlers[name] = spec["handler"]

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools.keys())

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return self._error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid JSON-RPC 2.0 request")

        req_id = msg.get("id")
        method = str(msg.get("method") or "").strip()
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # Notifications carry no id and expect no JSON-RPC response body.
        if req_id is None:
            return None

        if method == "initialize":
            return self._result(
                req_id,
                {
                    "protocolVersion": params["protocolVersion"] if self._resources and
                        params.get("protocolVersion") in ("2025-06-18","2025-11-25") else PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False},
                                     **({"resources":{"listChanged":False}} if self._resources else {})},
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "ping":
            return self._result(req_id, {})
        if method == "tools/list":
            return self._result(req_id, {"tools": list(self._tools.values())})
        if self._resources and method == "resources/list":
            return self._result(req_id, {"resources":[{k:r[k] for k in ("uri","name","mimeType")}
                                                      for r in self._resources.values()]})
        if self._resources and method == "resources/templates/list":
            return self._result(req_id, {"resourceTemplates":[]})
        if self._resources and method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri,str) or uri not in self._resources:
                return self._error(req_id,-32002,"Resource not found")
            return self._result(req_id, {"contents":[{k:v for k,v in self._resources[uri].items() if k!="name"}]})
        if method == "tools/call":
            return self._handle_tool_call(req_id, params)
        return self._error(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        tool_name = str(params.get("name") or "").strip()
        args = params.get("arguments")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return self._error(req_id, -32602, "Tool `arguments` must be an object.")
        handler = self._handlers.get(tool_name)
        if handler is None:
            return self._error(req_id, -32602, f"Unknown tool: {tool_name}")

        t0 = time.monotonic()
        project_id = str(args.get("project_id") or "")
        try:
            res = handler(args)
            extra = {}
            if isinstance(res, dict) and "_mcp_content" in res:
                content = list(res["_mcp_content"])
                extra = {k:res[k] for k in ("structuredContent","_meta") if k in res}
            else:
                content = [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}]
            if self._audit is not None:
                self._audit.log(
                    tool=tool_name,
                    project_id=project_id,
                    ok=True,
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                )
            return self._result(req_id, {"content": content, "isError": False, **extra})
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            if self._audit is not None:
                self._audit.log(
                    tool=tool_name,
                    project_id=project_id,
                    ok=False,
                    error=err_msg,
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                )
            return self._result(
                req_id,
                {"content": [{"type": "text", "text": err_msg}], "isError": True},
            )

    @staticmethod
    def _result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": int(code), "message": str(message)}}


def create_default_dispatcher(
    *,
    projects_root: Path | None = None,
    repo_root: Path | None = None,
    app_base_url: str = "http://127.0.0.1:8000",
    security_cfg: MCPSecurityConfig | None = None,
) -> MCPDispatcher:
    cfg = security_cfg or MCPSecurityConfig.from_env(repo_root)
    proj_svc = ProjectService(projects_root=projects_root, repo_root=repo_root)
    media_svc = MediaIntelService(projects_root=projects_root)
    plan_svc = DirectorPlanService(projects_root=projects_root)
    style_svc = StyleService(repo_root=repo_root)
    job_svc = ProductionJobService(base_url=app_base_url)

    tools = [
        *register_project_tools(proj_svc, cfg),
        *register_media_tools(media_svc, cfg),
        *register_director_tools(plan_svc, cfg),
        *register_production_tools(job_svc, style_svc, cfg, projects_root=projects_root),
    ]
    return MCPDispatcher(tools, audit_logger=AuditLogger(cfg.audit_log_path))


def run_stdio_server(dispatcher: MCPDispatcher) -> None:
    """Serve newline-delimited JSON-RPC messages over stdin/stdout."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            resp = MCPDispatcher._error(None, -32700, "Parse error")
        else:
            resp = dispatcher.handle_message(payload)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def create_http_app(dispatcher: MCPDispatcher, *, bearer_token: str) -> FastAPI:
    app = FastAPI(title="OpenReel Director MCP Server", version="1.0.0")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "server": SERVER_INFO, "tools": len(dispatcher.tool_names)}

    @app.get("/mcp")
    def mcp_sse_not_supported(request: Request) -> Response:
        if not verify_bearer_token(request.headers.get("authorization"), bearer_token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        return Response(status_code=405, headers={"Allow": "POST"})

    @app.post("/mcp")
    async def mcp_endpoint(request: Request) -> Response:
        if not verify_bearer_token(request.headers.get("authorization"), bearer_token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON") from exc

        headers = {"Mcp-Protocol-Version": PROTOCOL_VERSION}
        if isinstance(payload, list):
            if not payload:
                raise HTTPException(status_code=400, detail="Empty JSON-RPC batch")
            responses = [
                resp
                for item in payload
                if (resp := dispatcher.handle_message(item)) is not None
            ]
            if not responses:
                return Response(status_code=202, headers=headers)
            return Response(
                content=json.dumps(responses, ensure_ascii=False),
                media_type="application/json",
                status_code=200,
                headers=headers,
            )

        resp = dispatcher.handle_message(payload)
        if resp is None:
            return Response(status_code=202, headers=headers)
        return Response(
            content=json.dumps(resp, ensure_ascii=False),
            media_type="application/json",
            status_code=200,
            headers=headers,
        )

    return app
