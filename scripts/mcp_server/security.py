from __future__ import annotations

import base64
import hmac
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import director_services


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class MCPSecurityConfig:
    read_only: bool = False
    allow_cloud_media: bool = True
    bearer_token: str = ""
    audit_log_path: Path | None = None
    max_images: int = 6
    max_image_bytes: int = 4_000_000

    @classmethod
    def from_env(cls, repo_root: Path | None = None) -> "MCPSecurityConfig":
        root = Path(repo_root or director_services._default_repo_root())
        audit_raw = os.environ.get("OPENREEL_MCP_AUDIT_LOG", "").strip()
        audit_path = Path(audit_raw) if audit_raw else (root / "logs" / "mcp_audit.jsonl")
        return cls(
            read_only=_env_bool("OPENREEL_MCP_READ_ONLY", False),
            allow_cloud_media=_env_bool("OPENREEL_MCP_ALLOW_CLOUD_MEDIA", True),
            bearer_token=os.environ.get("OPENREEL_MCP_BEARER_TOKEN", "").strip(),
            audit_log_path=audit_path,
        )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def check_project_access(
    project_id: str,
    projects_root: Path | None = None,
    *,
    require_cloud_media_allowed: bool = False,
    cfg: MCPSecurityConfig | None = None,
) -> Path:
    proj_dir = director_services.resolve_safe_project_dir(project_id, projects_root)
    if require_cloud_media_allowed:
        if cfg is not None and not cfg.allow_cloud_media:
            raise PermissionError("MCP Server đang tắt quyền gửi hình ảnh ra ngoài (OPENREEL_MCP_ALLOW_CLOUD_MEDIA=0).")
        meta = _read_json(proj_dir / "project.json")
        brief = _read_json(proj_dir / "04_workspace" / "brand_brief.json")
        if bool(meta.get("local_only")) or bool(brief.get("local_only")):
            raise PermissionError(f"Project `{proj_dir.name}` được đánh dấu local_only — chặn gửi hình ảnh ra ngoài.")
    return proj_dir


def check_write_allowed(cfg: MCPSecurityConfig) -> None:
    if cfg.read_only:
        raise PermissionError("MCP Server đang chạy ở chế độ chỉ đọc (Read-only).")


def wrap_untrusted_text(text: Any) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    return f"<raw_media_data>{raw}</raw_media_data>"


def encode_jpeg_base64_bounded(path: Path, max_bytes: int = 4_000_000) -> str:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp ảnh: {target.name}")
    raw = target.read_bytes()
    if len(raw) == 0:
        raise ValueError(f"Tệp ảnh rỗng: {target.name}")
    if len(raw) > max_bytes:
        raise ValueError(f"Ảnh `{target.name}` vượt quá giới hạn dung lượng ({len(raw)} > {max_bytes} bytes).")
    return base64.b64encode(raw).decode("ascii")


def verify_bearer_token(header_value: str | None, expected_token: str) -> bool:
    expected = str(expected_token or "").strip()
    if not expected:
        return False
    raw = str(header_value or "").strip()
    if not raw.lower().startswith("bearer "):
        return False
    provided = raw[7:].strip()
    return bool(provided) and hmac.compare_digest(provided, expected)


class AuditLogger:
    """Append-only structured audit logger (never logs tokens or raw image bytes)."""

    def __init__(self, log_path: Path | None) -> None:
        self.log_path = Path(log_path) if log_path else None

    def log(
        self,
        *,
        tool: str,
        project_id: str | None,
        ok: bool,
        duration_ms: float,
        error: str | None = None,
        context: dict | None = None,
        required: bool = False,
    ) -> None:
        if self.log_path is None:
            if required:
                raise ValueError("Chưa cấu hình nhật ký MCP.")
            return
        entry = {
            "ts": int(time.time()),
            "tool": str(tool),
            "project_id": str(project_id or ""),
            "ok": bool(ok),
            "error": str(error or "")[:240],
            "duration_ms": round(float(duration_ms), 2),
        }
        if context:
            for field in ("machine_id","session_id","request_id","job_id","mode","decision","stage","error_code","exception","trace",
                          "host","http_status","bytes_received","redirects","provider","policy_version"):
                if context.get(field):
                    entry[field] = str(context[field])[:128]
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:
            if required:
                raise ValueError("Không ghi được nhật ký MCP. Kiểm tra ổ đĩa và quyền ghi.") from exc
