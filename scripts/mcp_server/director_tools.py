from __future__ import annotations

from typing import Any

from director_services import DirectorPlanService
from .security import MCPSecurityConfig, check_project_access, check_write_allowed


def register_director_tools(
    plan_service: DirectorPlanService,
    security_cfg: MCPSecurityConfig,
) -> list[dict[str, Any]]:
    def _validate_director_plan(args: dict[str, Any]) -> dict[str, Any]:
        project_id = str(args.get("project_id") or "")
        check_project_access(project_id, plan_service.projects_root, cfg=security_cfg)
        plan = args.get("plan")
        return plan_service.validate_director_plan(project_id, plan)

    def _submit_director_plan(args: dict[str, Any]) -> dict[str, Any]:
        check_write_allowed(security_cfg)
        project_id = str(args.get("project_id") or "")
        check_project_access(project_id, plan_service.projects_root, cfg=security_cfg)
        plan = args.get("plan")
        idempotency_key = str(args.get("idempotency_key") or "")
        return plan_service.save_director_plan(project_id, plan, idempotency_key=idempotency_key)

    return [
        {
            "name": "validate_director_plan",
            "description": "Kiểm tra cấu trúc DirectorPlan JSON, kiểm tra tên clip có tồn tại và quét từ cấm kỵ trước khi lưu.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                    "plan": {"type": "object"},
                },
                "required": ["project_id", "plan"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _validate_director_plan,
        },
        {
            "name": "submit_director_plan",
            "description": "Lưu DirectorPlan hợp lệ vào 04_workspace/mcp_director_plan.json (tự backup bản cũ và chống ghi trùng bằng idempotency_key).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                    "plan": {"type": "object"},
                    "idempotency_key": {"type": "string", "minLength": 1},
                },
                "required": ["project_id", "plan", "idempotency_key"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
            "handler": _submit_director_plan,
        },
    ]
