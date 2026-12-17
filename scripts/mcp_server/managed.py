"""ChatGPT-only adapter. Writes are proposals until confirmed on the render PC."""
import re
import shutil

from director_services import DirectorPlanService, MediaIntelService, ProjectService, StyleService
from .director_tools import register_director_tools
from .media_tools import register_media_tools
from .project_tools import register_project_tools
from .security import MCPSecurityConfig, check_project_access
from .server import MCPDispatcher

READS = {
    "get_machine_info": "Định danh máy, phiên bản và quyền. Đọc trước khi đề nghị thay đổi.",
    "get_resource_status": "CPU, GPU, VRAM, RAM, nhiệt độ nếu có và chế độ tài nguyên.",
    "get_idle_time": "Số giây không thao tác chuột, bàn phím máy render.",
    "get_storage_status": "Dung lượng ổ đĩa chứa project.",
    "get_queue": "Tác vụ đang chạy và chờ, kèm ID.",
    "get_job_status": "Trạng thái pipeline hiện tại.",
    "get_render_progress": "Tiến độ từng bước.",
    "get_job_history": "30 lượt gần nhất, lỗi và thống kê AI.",
    "list_outputs": "Các bản xuất của một project.",
    "get_output_config": "Cấu hình dựng và trạng thái snapshot của một MP4.",
    "list_capabilities": "Khả năng dựng video.",
}
ACTIONS = {
    "start_production_job": "Thêm tác vụ, chạy ngay nếu máy rảnh và hàng đợi trống",
    "edit_pending_job": "Sửa tác vụ chờ",
    "stop_after_current": "Dừng sau video hiện tại",
    "stop_now": "Dừng ngay, giữ checkpoint",
    "resume_queue": "Tiếp tục hàng đợi",
    "set_restart_mode": "Chọn checkpoint hoặc làm lại từ đầu, vẫn tạm dừng",
    "retry_failed_job": "Xếp lại tác vụ lỗi với cấu hình cũ",
    "set_resource_mode": "Chuyển chế độ tài nguyên",
    "submit_director_plan": "Lưu kế hoạch dựng",
}
ENUMS = {
    "pipeline_category": ["long_vlog", "short_tiktok"],
    "quality_preset": ["4k", "1080p", "auto_source"],
    "aspect_ratio": ["9:16", "16:9", "both"],
    "ai_provider": ["agy", "codex"],
}
OPTIONS = {k: {"type": "string", "enum": v} for k, v in ENUMS.items()}
OPTIONS.update(target_duration_sec={"type": "number", "minimum": 10, "maximum": 1200},
               auto_fit_duration={"type": "boolean"}, disable_vibe_filter={"type": "boolean"},
               content_vibe={"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,60}$"})
FIELDS = set(OPTIONS) | set("""
    id name project_id project_name interrupted resume_from_checkpoint series_name series_ep_index
    series_ep_total duration_sec size_mb width height voice_preset secondary_voice_preset dual_voice_mode
    pacing_preset subtitle_style subtitle_lang face_blur_enabled plate_blur_enabled clip_audio_mode
    bgm_volume codex_model codex_effort ai_provider_fallback sticker_density speaker_badge_style
    title_style color_palette auto_render_360p
""".split())


def select(row, keys=FIELDS):
    return {k: v for k, v in (row or {}).items() if k in keys and isinstance(v, (str, bool, int, float))}


def clean(value):
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()
                if not re.search(r"key|token|secret|password|authorization|cookie", k, re.I)}
    if isinstance(value, str):
        return re.sub(r"(?i)(?:sk-|AIza|Bearer\s+)[\w.\-]{8,}", "[ẩn]", value)
    return value


def validate_options(opts):
    if not isinstance(opts, dict) or not opts or set(opts) - OPTIONS.keys():
        raise ValueError("Thiếu tùy chọn hoặc có trường ngoài phạm vi.")
    for k, v in opts.items():
        if k in ENUMS:
            ok = v in ENUMS[k]
        elif k == "target_duration_sec":
            ok = type(v) in (float, int) and 10 <= v <= 1200
        elif k == "content_vibe":
            ok = isinstance(v, str) and re.fullmatch(OPTIONS[k]["pattern"], v)
        else:
            ok = type(v) is bool
        if not ok:
            raise ValueError(f"Giá trị không hợp lệ cho {k}.")


def read(api, name, args, settings):
    if name == "get_machine_info":
        return {**{k:v for k,v in settings.items() if k != "tunnel"},
                "gpu": api.get_gpu_name(), "version": api.app.version, "commit": getattr(api,"BOOT_GIT_COMMIT",""),
                **api._resource_cpu_specs()}
    if name == "get_storage_status":
        return dict(shutil.disk_usage(api.PROJECT_ROOT)._asdict())
    if name in ("get_resource_status", "get_idle_time"):
        result = api.api_get_resource_profile(include_metrics=name == "get_resource_status")
        keys = ["console_idle_seconds"]
        if name == "get_resource_status":
            keys += ["measures", "limits", "profile", "sample_pending"]
        return {k: result.get(k) for k in keys}
    if name in ("get_queue", "get_job_status", "get_render_progress"):
        st = api.api_pipeline_status()
        data = select(st, {"running", "percent", "current_step", "message", "error", "stop_after_current", "cancelling"})
        data["active_job"] = select(st.get("active_job"))
        data["pending_count"] = len(st["pending_queue"])
        if name == "get_queue":
            data["pending_queue"] = [select(j) for j in st["pending_queue"]]
        if name == "get_render_progress":
            data["steps"] = st.get("steps")
        return data
    if name == "get_job_history":
        return [{**select(j, {"log_id","project_id","status","detail","started_at","finished_at"}),
                 "summary": select(j.get("summary")), "ai_calls": j.get("ai_calls", [])}
                for j in api.api_pipeline_history_list(limit=30)["items"]]
    if name == "list_capabilities":
        return StyleService().list_capabilities()
    pid = check_project_access(args["project_id"]).name
    if name == "list_outputs":
        return [select(row) for row in api.api_list_project_outputs(pid)["outputs"] if row["project_id"] == pid]
    file = args["output_name"]
    if not isinstance(file, str) or not re.fullmatch(r"[^/\\:]+\.mp4", file, re.I):
        raise ValueError("Tên MP4 không hợp lệ.")
    if not (api.get_project_root(pid) / "05_output" / file).is_file():
        raise ValueError("Không tìm thấy MP4 trong project.")
    result = api.api_load_output_full_config(pid, file)
    return {"has_snapshot": result["has_snapshot"], "config": select(result["config"]),
            "fallback_fields": result.get("fallback_fields", []), "has_requested_config": result.get("has_requested_config")}


def validate_action(api, action, args):
    if "project_id" in args:
        check_project_access(args["project_id"])
    if action in ("start_production_job", "edit_pending_job"):
        validate_options(args["options"])
        if action == "start_production_job" and "pipeline_category" not in args["options"]:
            raise ValueError("Chọn pipeline_category.")
    if action == "submit_director_plan":
        if not isinstance(args["plan"], dict):
            raise ValueError("Cần kế hoạch dạng object.")
        return
    if action == "set_resource_mode":
        if args["mode"] not in ("eco", "balanced", "turbo"):
            raise ValueError("Chế độ không hợp lệ.")
        return
    if action == "retry_failed_job":
        item = api.api_pipeline_history_get(args["log_id"])
        if item["item"]["project_id"] != args["project_id"] or item["item"]["status"] != "error":
            raise ValueError("Tác vụ lỗi đã thay đổi.")
        return
    st = api.api_pipeline_status()
    if action in ("stop_now", "stop_after_current"):
        job = st.get("active_job") or {}
        if not st["running"] or not args["job_id"] or job.get("id") != args["job_id"]:
            raise ValueError("Tác vụ đang chạy đã thay đổi.")
        return job.get("project_id")
    if action in ("set_restart_mode", "resume_queue", "edit_pending_job"):
        jobs = st["pending_queue"]
        if action == "resume_queue":
            jobs = jobs[:1]
        if not any(j["id"] == args["job_id"] for j in jobs):
            raise ValueError("Hàng đợi đã thay đổi. Xem lại trước khi gửi.")
        if action == "set_restart_mode" and args["mode"] not in ("checkpoint", "start_over"):
            raise ValueError("Cách chạy lại không hợp lệ.")
        return next(j.get("project_id") for j in jobs if j["id"] == args["job_id"])


def execute(api, action, a):
    validate_action(api, action, a)
    if action == "start_production_job":
        return api.api_pipeline_run_all(api.OneClickPipelineReq(project_ids=[a["project_id"]], **a["options"]))
    if action == "submit_director_plan":
        return DirectorPlanService().save_director_plan(a["project_id"], a["plan"], idempotency_key=a["idempotency_key"])
    if action == "edit_pending_job":
        return api.api_pipeline_queue_update(a["job_id"], a["options"])
    if action == "retry_failed_job":
        return api.api_pipeline_history_requeue(a["log_id"], {"recover_error": True, "start_now": False})
    if action == "set_restart_mode":
        return api.api_pipeline_queue_restart_mode(a["job_id"], a["mode"])
    if action == "resume_queue":
        return api._resume_pipeline(a["job_id"])
    if action == "set_resource_mode":
        profile = api.api_get_resource_profile(include_metrics=False)["profile"]
        return api.api_save_resource_profile(api.ResourceProfileReq(**{**profile, "mode": a["mode"]}))
    if action in ("stop_now", "stop_after_current"):
        mode = "immediate" if action == "stop_now" else "after_current"
        return api._stop_pipeline(api.PipelineStopReq(mode=mode), a["job_id"])
    raise ValueError("Thao tác không hỗ trợ.")


def dispatcher(api, settings, propose, audit):
    cfg = MCPSecurityConfig(read_only=True, allow_cloud_media=settings["images"])
    specs = []
    string = {"type": "string", "minLength": 1, "maxLength": 128}

    def add(name, description, fields, handler, write=False):
        specs.append(dict(name=name, description=description, handler=handler,
                          annotations={"readOnlyHint": not write, "destructiveHint": write},
                          inputSchema={"type": "object", "properties": fields,
                                       "additionalProperties": False, "required": list(fields)}))

    for name, desc in READS.items():
        if name in ("get_job_history", "list_outputs", "get_output_config") and not settings["history"]:
            continue
        fields = {}
        if name in ("list_outputs", "get_output_config"):
            fields["project_id"] = string
        if name == "get_output_config":
            fields["output_name"] = {"type": "string"}
        add(name, desc, fields, lambda a, n=name: read(api, n, a, settings))

    if settings["projects"]:
        specs.extend(register_project_tools(ProjectService(), cfg))
        specs.extend(t for t in register_media_tools(MediaIntelService(), cfg)
                     if settings["images"] or t["name"] != "get_visual_evidence")
        specs.extend(t for t in register_director_tools(DirectorPlanService(), cfg)
                     if t["name"] == "validate_director_plan")
    for name, label in ACTIONS.items():
        if not settings["plans" if name == "submit_director_plan" else "control"]:
            continue
        fields = {"machine_id": {"type": "string", "enum": [settings["machine_id"]]}, "idempotency_key": string}
        if name in ("submit_director_plan", "start_production_job", "retry_failed_job"):
            fields["project_id"] = string
        elif name != "set_resource_mode":
            fields["job_id"] = string
        if name == "submit_director_plan":
            fields["plan"] = {"type": "object"}
        if name in ("start_production_job", "edit_pending_job"):
            fields["options"] = {"type": "object", "properties": OPTIONS, "additionalProperties": False,
                                 "required": ["pipeline_category"] if name == "start_production_job" else []}
        if name == "retry_failed_job":
            fields["log_id"] = string
        if name in ("set_resource_mode", "set_restart_mode"):
            fields["mode"] = {"type": "string", "enum": (["eco","balanced","turbo"] if name == "set_resource_mode"
                                                        else ["checkpoint","start_over"])}

        def request(a, n=name, required=set(fields)):
            if set(a) != required or a.get("machine_id") != settings["machine_id"]:
                raise ValueError("Sai máy hoặc thiếu trường bắt buộc.")
            for k in required - {"plan", "options"}:
                if not isinstance(a[k], str) or not 0 < len(a[k].strip()) <= 128:
                    raise ValueError("Mã không hợp lệ.")
            return propose(n, a)

        add(name, label + ". Cần duyệt trên PC. Dùng lại idempotency_key nếu gửi lại. "
            "resume_queue cần job_id đầu hàng đợi.", fields, request, True)

    def wrapped(handler):
        def call(args):
            data = handler(args)
            if isinstance(data, dict) and "_mcp_content" in data:
                return data
            return {"machine_id": settings["machine_id"], "machine_name": settings["name"], "data": clean(data)}
        return call

    for spec in specs:
        spec["handler"] = wrapped(spec["handler"])
    return MCPDispatcher(specs, audit_logger=audit)
