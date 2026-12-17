from __future__ import annotations

from pathlib import Path
from typing import Any

from director_services import (
    ProductionJobService,
    StyleService,
    _read_json_safe,
    _write_json_atomic,
)
from .security import MCPSecurityConfig, check_project_access, check_write_allowed


def register_production_tools(
    job_service: ProductionJobService,
    style_service: StyleService,
    security_cfg: MCPSecurityConfig,
    projects_root: Path | None = None,
) -> list[dict[str, Any]]:
    def _start_production_job(args: dict[str, Any]) -> dict[str, Any]:
        check_write_allowed(security_cfg)
        project_id = str(args.get("project_id") or "")
        proj_dir = check_project_access(project_id, projects_root, cfg=security_cfg)
        idem = str(args.get("idempotency_key") or "").strip()
        if not idem:
            raise ValueError("Bắt buộc truyền `idempotency_key` khi tạo job sản xuất.")

        idem_file = proj_dir / "04_workspace" / "_mcp_job_idempotency.json"
        idem_map = _read_json_safe(idem_file, {}) or {}
        if idem in idem_map and isinstance(idem_map[idem], dict):
            return {**idem_map[idem], "replayed": True}

        payload = dict(args.get("options") or {})
        for field in ("project_id", "queue_jobs", "project_configs", "sync", "fast_tweak_payload"):
            payload.pop(field, None)
        payload["project_ids"] = [proj_dir.name]
        if args.get("aspect_ratio"):
            payload["aspect_ratio"] = str(args["aspect_ratio"])
        if args.get("quality"):
            payload["quality_preset"] = str(args["quality"])

        enqueue_res = job_service.enqueue_one_click(payload)
        record = {
            "accepted": True,
            "replayed": False,
            "project_id": proj_dir.name,
            "plan_id": str(args.get("plan_id") or ""),
            "idempotency_key": idem,
            "queue_response": enqueue_res,
        }
        idem_map[idem] = record
        _write_json_atomic(idem_file, idem_map)
        return record

    def _get_job_status(_args: dict[str, Any]) -> dict[str, Any]:
        st = job_service.get_pipeline_status()
        return {
            "running": bool(st.get("running")),
            "current_step": st.get("current_step"),
            "percent": st.get("percent"),
            "message": st.get("message"),
            "active_job": st.get("active_job"),
            "pending_count": len(st.get("pending_queue") or []),
            "error": st.get("error") or "",
        }

    def _list_capabilities(_args: dict[str, Any]) -> dict[str, Any]:
        return style_service.list_capabilities()

    return [
        {
            "name": "start_production_job",
            "description": "Đẩy tác vụ render bất đồng bộ vào hàng đợi app local (trả về ngay, không giữ kết nối chờ render; chống trùng qua idempotency_key).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                    "idempotency_key": {"type": "string", "minLength": 1},
                    "plan_id": {"type": "string"},
                    "aspect_ratio": {"type": "string", "enum": ["16:9", "9:16", "both"]},
                    "quality": {"type": "string"},
                    "options": {"type": "object"},
                },
                "required": ["project_id", "idempotency_key"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
            "handler": _start_production_job,
        },
        {
            "name": "get_job_status",
            "description": "Kiểm tra trạng thái hàng đợi, tiến độ bước hiện tại và lỗi (nếu có) trên app local.",
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _get_job_status,
        },
        {
            "name": "list_capabilities",
            "description": "Công bố các định dạng, tỉ lệ khung hình, tính năng hỗ trợ và trạng thái Style DNA của app hiện tại.",
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _list_capabilities,
        },
    ]
