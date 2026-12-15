from __future__ import annotations

import argparse
import sys
from dataclasses import replace

import uvicorn

from .security import MCPSecurityConfig
from .server import create_default_dispatcher, create_http_app, run_stdio_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Huy Huy v2 Review - Modular Thin MCP Server")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdio", action="store_true", help="Run local STDIO MCP server (default)")
    mode.add_argument("--http", action="store_true", help="Run Streamable/JSON-RPC HTTP MCP server for tunnel")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port (default: 8765)")
    parser.add_argument("--read-only", action="store_true", help="Disable all write tools")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Live OpenReel webapp URL")
    args = parser.parse_args(argv)

    cfg = MCPSecurityConfig.from_env()
    if args.read_only:
        cfg = replace(cfg, read_only=True)

    dispatcher = create_default_dispatcher(app_base_url=args.base_url, security_cfg=cfg)

    if args.http:
        if not cfg.bearer_token:
            print("ERROR: OPENREEL_MCP_BEARER_TOKEN is required when running --http mode.", file=sys.stderr)
            return 2
        app = create_http_app(dispatcher, bearer_token=cfg.bearer_token)
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return 0

    run_stdio_server(dispatcher)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
