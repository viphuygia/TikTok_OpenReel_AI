from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from .server import MCPDispatcher, create_default_dispatcher, create_http_app, run_stdio_server

__all__ = [
    "MCPDispatcher",
    "create_default_dispatcher",
    "create_http_app",
    "run_stdio_server",
]
