from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from director_services import MediaIntelService
from .security import (
    MCPSecurityConfig,
    check_project_access,
    encode_jpeg_base64_bounded,
    wrap_untrusted_text,
)


def register_media_tools(
    media_service: MediaIntelService,
    security_cfg: MCPSecurityConfig,
) -> list[dict[str, Any]]:
    def _get_media_overview(args: dict[str, Any]) -> dict[str, Any]:
        project_id = str(args.get("project_id") or "")
        include_trash = bool(args.get("include_trash", False))
        check_project_access(project_id, media_service.projects_root, cfg=security_cfg)
        overview = media_service.get_media_overview(project_id, include_trash=include_trash)
        for scene in overview.get("scenes") or []:
            for seg in scene.get("speech_segments") or []:
                if isinstance(seg, dict) and seg.get("text"):
                    seg["text"] = wrap_untrusted_text(seg["text"])
        return overview

    def _get_visual_evidence(args: dict[str, Any]) -> dict[str, Any]:
        project_id = str(args.get("project_id") or "")
        proj_dir = check_project_access(
            project_id,
            media_service.projects_root,
            require_cloud_media_allowed=True,
            cfg=security_cfg,
        )
        mode = str(args.get("mode") or "overview").strip().lower()
        if mode not in ("overview", "inspect_scenes"):
            raise ValueError("`mode` chỉ nhận `overview` hoặc `inspect_scenes`.")

        cap_limit = max(1, min(6, int(args.get("max_frames") or 6), security_cfg.max_images))
        content: list[dict[str, Any]] = []
        meta_items: list[dict[str, Any]] = []

        if mode == "inspect_scenes":
            clip_names = [str(c).strip() for c in (args.get("clip_names") or []) if str(c).strip()]
            if not clip_names:
                raise ValueError("Chế độ `inspect_scenes` cần danh sách `clip_names` (1-2 clip).")
            clips_to_inspect = clip_names[:min(2,cap_limit)]
            if args.get("timestamps") and (len(clips_to_inspect)!=1 or len(args["timestamps"])>cap_limit):
                raise ValueError("Dùng timestamps với một clip và trong giới hạn max_frames.")
            per_clip_frames = max(1, min(5, cap_limit // len(clips_to_inspect)))
            step_sets = {
                1: (0.5,),
                2: (0.25, 0.75),
                3: (0.15, 0.5, 0.85),
                4: (0.1, 0.35, 0.65, 0.9),
                5: (0.1, 0.3, 0.5, 0.7, 0.9),
            }
            fractions = step_sets.get(per_clip_frames, (0.15, 0.5, 0.85))
            image_blocks: list[dict[str, Any]] = []
            for cname in clips_to_inspect:
                res = media_service.build_scene_inspection(
                    proj_dir.name,
                    cname,
                    sample_fractions=fractions, timestamps=args.get("timestamps"),
                )
                b64 = encode_jpeg_base64_bounded(Path(res["image_path"]), max_bytes=security_cfg.max_image_bytes)
                meta_items.append({"clip_name": cname, "frames": res["frames"]})
                image_blocks.append({"type": "image", "data": b64, "mimeType": "image/jpeg"})
            content.append(
                {
                    "type": "text",
                    "text": json.dumps(
                        {"schema_version": "1.0", "project_id": proj_dir.name, "mode": mode, "inspections": meta_items},
                        ensure_ascii=False,
                    ),
                }
            )
            content.extend(image_blocks)
            return {"_mcp_content": content}

        import source_audio as sa
        if any(rule.get("exclude") for rule in sa.clip_rules(proj_dir).values()) or any((proj_dir / "_raw_trash").glob("*/original.bin")):
            raise ValueError("Ảnh tổng quan cũ có thể chứa clip đã loại. Dùng inspect_scenes với clip còn được phép.")
        frames_dir = proj_dir / "04_workspace" / "frames"
        candidates: list[Path] = []
        if frames_dir.is_dir():
            for pat in ("vision_batch_*.jpg",):
                for p in sorted(frames_dir.rglob(pat)):
                    if p.is_file() and p.resolve().is_relative_to(proj_dir) and p not in candidates:
                        candidates.append(p)
                    if len(candidates) >= min(2, cap_limit):
                        break
                if len(candidates) >= min(2, cap_limit):
                    break
        if not candidates:
            raise FileNotFoundError(
                "Chưa có contact sheet tổng quan sẵn trong 04_workspace/frames. Hãy dùng mode='inspect_scenes' kèm tên clip cụ thể."
            )
        image_blocks = []
        for sheet_path in candidates:
            b64 = encode_jpeg_base64_bounded(sheet_path, max_bytes=security_cfg.max_image_bytes)
            meta_items.append({"sheet": sheet_path.name})
            image_blocks.append({"type": "image", "data": b64, "mimeType": "image/jpeg"})
        content.append(
            {
                "type": "text",
                "text": json.dumps(
                    {"schema_version": "1.0", "project_id": proj_dir.name, "mode": mode, "sheets": meta_items},
                    ensure_ascii=False,
                ),
            }
        )
        content.extend(image_blocks)
        return {"_mcp_content": content}

    return [
        {
            "name": "get_media_overview",
            "description": "Đọc cache nghe-nhìn (_media_intel_cache.json) gồm danh sách clip, độ nét, transcript Whisper và audio_profile_v1 (không dùng GPU).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                    "include_trash": {"type": "boolean", "default": False},
                },
                "required": ["project_id"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _get_media_overview,
        },
        {
            "name": "get_visual_evidence",
            "description": "Lấy bằng chứng hình ảnh JPEG giới hạn (contact sheet tổng quan hoặc strip 3-5 keyframe theo timestamp khi soi sâu từng clip).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string", "minLength": 1},
                    "mode": {"type": "string", "enum": ["overview", "inspect_scenes"], "default": "overview"},
                    "clip_names": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
                    "timestamps": {"type":"array","maxItems":5,"items":{"type":"number","minimum":0}},
                    "max_frames": {"type": "integer", "minimum": 1, "maximum": 6, "default": 6},
                },
                "required": ["project_id"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "handler": _get_visual_evidence,
        },
    ]
