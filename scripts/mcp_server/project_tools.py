from __future__ import annotations

from typing import Any

from director_services import ProjectService
from .security import MCPSecurityConfig, check_project_access, wrap_untrusted_text


def register_project_tools(
    project_service: ProjectService,
    security_cfg: MCPSecurityConfig,
) -> list[dict[str, Any]]:
    def _list_projects(args: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(100, int(args.get("limit") or 50)))
        filter_type = args.get("filter_type")
        return project_service.list_projects(limit=limit, filter_type=filter_type)

    def _get_project_brief(args: dict[str, Any]) -> dict[str, Any]:
        project_id = str(args.get("project_id") or "")
        check_project_access(project_id, project_service.projects_root, cfg=security_cfg)
        data = project_service.get_project_brief(project_id)
        brief = dict(data.get("brief") or {})
        for key in ("product_note", "product_name", "target_audience", "key_selling_points", "story_arc"):
            if brief.get(key):
                brief[key] = wrap_untrusted_text(brief[key])
        data["brief"] = brief
        return data

    return [
        {
            "name": "list_projects",
            "description": "Liệt kê các project hiện có, phân loại clip ngắn/dài, số clip thô, số output và Series ID.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
                    "filter_type": {"type": "string", "enum": ["short", "longform"]},
                },
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _list_projects,
        },
        {
            "name": "get_project_brief",
            "description": "Đọc Brand Brief, tóm tắt Style DNA, thông tin Series và số từ cấm kỵ hiệu lực của một project.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                },
                "required": ["project_id"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _get_project_brief,
        },
    ]
