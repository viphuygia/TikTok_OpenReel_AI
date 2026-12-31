"""ChatGPT-only adapter. The local bridge enforces the active approval policy."""
import json
import re
from . import catalog, plans, production, intent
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
    "get_queue": "Trạng thái, tác vụ đang chạy và chờ, ID, ước tính nếu có. Khi paused=true, chỉ resume_queue theo yêu cầu.",
    "get_job_status": "Trạng thái pipeline hiện tại.",
    "get_render_progress": "Tiến độ từng bước.",
    "get_job_history": "30 lượt gần nhất, lỗi và thống kê AI.",
    "list_outputs": "Các bản xuất của một project.",
    "get_output_config": "Cấu hình MP4. copy_options=true trả tùy chọn tạo video Native mới từ yêu cầu gốc. Luôn xem preview trước khi chạy.",
    "list_capabilities": "Khả năng dựng video.",
}
ACTIONS = {
    "start_production_job": "Thêm tác vụ. Gửi expected_config_digest từ preview_production để tránh chạy khi đầu vào đổi. Chạy ngay nếu máy rảnh và hàng đợi trống",
    "start_batch_production": "Xếp 1–10 việc sau 1 lần duyệt. Gửi expected_config_digest từ đề xuất lô để kiểm tra nguồn, cấu hình và thứ tự.",
    "record_video_performance": "Ghi nhận chỉ số view/watch time/CTR để AI tự ưu tiên hook thắng cuộc",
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
    "subtitle_lang": ["vi", "bilingual", "en"],
    "pacing_preset": ["auto", "chill", "balanced", "fast", "turbo", "nonstop"],
    "dual_voice_mode": ["dialogue", "by_chapter"],
    "dialogue_cast_balance": ["hosts_guests", "even"],
    "voice_accent": ["south", "north", "central", "neutral"],
    "secondary_voice_accent": ["", "south", "north", "central", "neutral"],
    "clip_audio_mode": ["auto_duck", "flexible", "raw_full", "off"],
}
OPTIONS = {k: {"type": "string", "enum": v} for k, v in ENUMS.items()}
OPTIONS.update(voice_preset={"type":"string","pattern":"^([a-zA-Z0-9_-]{1,80}|f5_profile:voice_[0-9_]{1,64})$"},
               secondary_voice_preset={"type":"string","pattern":"^([a-zA-Z0-9_-]{1,80}|f5_profile:voice_[0-9_]{1,64})?$"},
               plan_id={"type":"string","pattern":"^[a-f0-9]{32}$"},
               target_duration_sec={"type": "number", "minimum": 10, "maximum": 1200},
               auto_fit_duration={"type": "boolean"}, disable_vibe_filter={"type": "boolean"},
               content_vibe={"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,60}$"})
OPTIONS.update(close_duration={"type":"boolean"},
               sfx_level={"type":"string","enum":["off","subtle","balanced","auto"]})
LEGACY = set(OPTIONS)
ASSET_OPTIONS = {"sticker_reactions", "disable_photo_cards"}
OPTIONS.update(intent.EXTRA)
GUEST_PROPERTIES = {
    "name": {"type": "string", "minLength": 1, "maxLength": 40},
    "voice_preset": OPTIONS["voice_preset"],
    "personality": {"type": "string", "maxLength": 600},
    "sticker": {"type": "string", "maxLength": 120},
    "voice_accent": {"type": "string", "enum": ["", "south", "north", "central", "neutral"]},
}
OPTIONS["dialogue_guests"] = {"type": "array", "maxItems": 2,
    "items": {"type": "object", "properties": GUEST_PROPERTIES,
              "additionalProperties": False, "required": ["name", "voice_preset"]}}
OPTIONS["sfx_level"] = {"type":"string","enum":["off","subtle","balanced","auto"]}
OPTIONS["raw_speech_pops"] = {"type":"string","enum":["off","auto","rich"]}
OPTIONS["expressive_voice_mode"] = {"type":"string","enum":["off","vieneu"]}
FIELDS = set(OPTIONS) | set("""
    id name project_id project_name interrupted resume_from_checkpoint series_name series_ep_index
    series_ep_total duration_sec size_mb width height voice_preset secondary_voice_preset dual_voice_mode dialogue_cast_balance expressive_voice_mode voice_accent secondary_voice_accent
    pacing_preset subtitle_style subtitle_lang face_blur_enabled plate_blur_enabled clip_audio_mode opening_catchphrase raw_speech_pops
    bgm_volume codex_model codex_effort ai_provider_fallback sticker_density speaker_badge_style
    title_style color_palette auto_render_360p overview_mode overview_hook_style short_content_mode disclaimer_enabled
""".split())


def select(row, keys=FIELDS):
    return {k: v for k, v in (row or {}).items() if k in keys and isinstance(v, (str, bool, int, float))}


def clean(value):
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()
                if k in {"cache_key","keywords","key_selling_points","total_tokens","input_tokens","output_tokens"}
                or not re.search(r"key|token|secret|password|authorization|cookie|credential|private|abs_path", k, re.I)}
    if isinstance(value, str):
        value = re.sub(r"(?i)(?:api[_ -]?key|token|password|secret|cookie)\s*[:=]\s*\S+", "[ẩn]", value)
        return re.sub(r"(?i)(?:sk-|AIza|Bearer\s+)[\w.\-]{8,}", "[ẩn]", value)
    return value


def validate_options(opts):
    if not isinstance(opts, dict) or not opts or set(opts) - OPTIONS.keys():
        raise ValueError("Thiếu tùy chọn hoặc có trường ngoài phạm vi.")
    for k, v in opts.items():
        if k in ENUMS:
            ok = v in ENUMS[k]
        elif "enum" in OPTIONS[k]:
            ok = v in OPTIONS[k]["enum"]
        elif k == "dialogue_guests":
            ok = isinstance(v, list) and len(v) <= 2 and all(
                isinstance(row, dict) and not set(row) - GUEST_PROPERTIES.keys()
                and isinstance(row.get("name"), str) and bool(row["name"].strip())
                and isinstance(row.get("voice_preset"), str)
                and re.fullmatch(OPTIONS["voice_preset"]["pattern"], row["voice_preset"])
                and all(isinstance(value, str) and len(value) <= GUEST_PROPERTIES[key].get("maxLength", 90)
                        for key, value in row.items())
                for row in v)
        elif OPTIONS[k]["type"]=="array":
            ok = isinstance(v,list) and 1<=len(v)<=OPTIONS[k]["maxItems"] and all(
                isinstance(t,str) and t.strip() and len(t)<=OPTIONS[k]["items"]["maxLength"] for t in v)
        elif k=="cli_call_limit":
            ok = type(v)==int and 1<=v<=60
        elif k == "bgm_volume":
            ok = type(v) in (int,float) and 0 <= v <= 1
        elif "maxLength" in OPTIONS[k]:
            ok = isinstance(v,str) and v.strip() and len(v)<=OPTIONS[k]["maxLength"] and "\x00" not in v
        elif k == "target_duration_sec":
            ok = type(v) in (float, int) and 10 <= v <= 1200
        elif "pattern" in OPTIONS[k]:
            ok = isinstance(v, str) and re.fullmatch(OPTIONS[k]["pattern"], v)
        else:
            ok = type(v) is bool
        if not ok:
            raise ValueError(f"Giá trị không hợp lệ cho {k}.")


def _copy_settings(config, settings):
    """Only copy public choices from the original request, never the derived timeline."""
    original = config.get("requested_config")
    if not isinstance(original, dict) or not original.get("pipeline_category"):
        return {"copy_options": None, "warnings":["Thiếu cấu hình yêu cầu gốc. Không tự dùng cấu hình hiện tại thay thế."]}
    copied = {"production_mode":"native"}
    omitted = []
    keys = (OPTIONS.keys() & catalog.SAFE) - {"vlog_title","overview_hook_text"}
    for k in sorted(keys):
        v = original.get(k)
        if v is None or (v == "" and k not in ("secondary_voice_preset", "secondary_voice_accent")) or (k=="cli_call_limit" and v==0):
            continue
        if k in ("agy_model","agy_effort","codex_model","codex_effort") and (
                not original.get("ai_provider_fallback") and k.split("_")[0] != original.get("ai_provider")):
            continue
        if k in ASSET_OPTIONS and not settings.get("assets"):
            omitted.append(k)
            continue
        try:
            validate_options({k:v})
        except ValueError:
            omitted.append(k)
        else:
            copied[k] = v
    return {"copy_options":copied if "pipeline_category" in copied else None, "omitted_fields":omitted,
            "warnings":["Tạo mới theo tùy chọn gốc. Kiểm tra preview, nguồn, giọng, quyền riêng tư và thiết lập kế thừa của project đích."]}


def _queue_state(st):
    if st.get("cancelling"):
        return "stopping"
    if st.get("running"):
        return "running"
    return "paused" if st.get("pending_queue") else "idle"


def read(api, name, args, settings):
    if name == "get_machine_info":
        return {**{k:v for k,v in settings.items() if k in {"name","machine_id"} or type(v) is bool},
                "gpu": api.get_gpu_name(), "version": api.app.version, "commit": getattr(api,"BOOT_GIT_COMMIT",""),
                "mcp_schema_version":catalog.MCP_SCHEMA_VERSION,
                **api._resource_cpu_specs()}
    if name == "get_storage_status":
        return dict(shutil.disk_usage(api.PROJECT_ROOT)._asdict())
    if name in ("get_resource_status", "get_idle_time"):
        result = api.api_get_resource_profile(include_metrics=name == "get_resource_status")
        keys = ["console_idle_seconds"]
        if name == "get_resource_status":
            keys += ["measures", "limits", "profile", "sample_pending"]
        return {k: result.get(k) for k in keys}
    if name == "get_job_status" and args.get("job_id"):
        st = api.api_pipeline_status()
        for job in [st.get("active_job") if st.get("running") else None, *st["pending_queue"]]:
            if job and job["id"] == args["job_id"]:
                active = job is st.get("active_job")
                data = {"job":select(job), "status":"running" if active else "queued", "queue_state":_queue_state(st)}
                if active:
                    data.update(select(st, {"percent", "current_step", "message", "stop_after_current"}))
                else:
                    data["position"] = st["pending_queue"].index(job) + 1
                return data
        if settings["history"]:
            result = catalog.history(api,args)
            latest = result["items"][0] if result["items"] else {}
            return {**result, "status":latest.get("status","not_found"),
                    **catalog.pick(latest, {"job_id","log_id","output_files"})}
        return {"status":"not_active"}
    if name in ("get_queue", "get_job_status", "get_render_progress"):
        st = api.api_pipeline_status()
        data = select(st, {"running", "percent", "current_step", "message", "error", "stop_after_current", "cancelling"})
        data["queue_state"] = _queue_state(st)
        data["paused"] = data["queue_state"] == "paused"
        data["active_job"] = select(st.get("active_job")) if st.get("running") else {}
        if st.get("queue_estimate"):
            data["queue_estimate"] = select(st["queue_estimate"], {"minutes", "gb"})
        data["pending_count"] = len(st["pending_queue"])
        if name == "get_queue":
            data["pending_queue"] = [select(j) for j in st["pending_queue"]]
            if settings.get("history"):
                data["attention_count"] = len(st.get("attention_jobs") or [])
            if st.get("review_activity"):
                data["review_activity"] = select(st["review_activity"], {"waiting","running"})
            if settings.get("projects") and settings.get("images") and ("photo_queue" in st or hasattr(api, "api_photo_queue_status")):
                photo_queue = st["photo_queue"] if "photo_queue" in st else api.api_photo_queue_status()
                visible = []
                for row in photo_queue["items"]:
                    try:
                        check_project_access(row["project_id"])
                    except (ValueError, PermissionError, FileNotFoundError):
                        continue
                    visible.append(catalog.pick(row, {"project_id", "status", "clips", "percent", "source"}))
                data["photo_queue"] = {"paused": photo_queue["paused"], "items": visible}
        if name == "get_render_progress":
            data["steps"] = st.get("steps")
        return data
    if name == "get_job_history":
        return catalog.history(api, {"limit":30})["items"]
    if name == "list_capabilities":
        return StyleService().list_capabilities()
    pid = check_project_access(args["project_id"]).name
    if name == "list_outputs":
        return [select(row) for row in api.api_list_project_outputs(pid)["outputs"] if row["project_id"] == pid]
    file = args["output_name"]
    if not isinstance(file, str) or not re.fullmatch(r"[^/\\:]+\.mp4", file, re.I):
        raise ValueError("Tên MP4 không hợp lệ.")
    output_dir = (api.get_project_root(pid) / "05_output").resolve()
    if (not output_dir.is_relative_to(api.get_project_root(pid).resolve())
            or not (output_dir / file).is_file() or (output_dir / file).resolve().parent != output_dir):
        raise ValueError("Không tìm thấy MP4 trong project.")
    result = api.api_load_output_full_config(pid, file)
    if "copy_options" in args and type(args["copy_options"]) is not bool:
        raise ValueError("copy_options phải là true hoặc false.")
    if args.get("copy_options"):
        return _copy_settings(result["config"], settings)
    return {"has_snapshot": result["has_snapshot"], "config": catalog.pick(result["config"],FIELDS | catalog.SAFE),
            "fallback_fields": result.get("fallback_fields", []), "has_requested_config": result.get("has_requested_config")}


def validate_action(api, action, args):
    if "project_id" in args:
        check_project_access(args["project_id"])
    if action == "record_video_performance":
        if args.get("platform") not in ("tiktok_shop", "shopee", "tiktok_vlog", "reels"):
            raise ValueError("Platform không hợp lệ.")
        return None
    if action == "start_batch_production":
        jobs = args.get("jobs")
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= 10:
            raise ValueError("start_batch_production cần 1–10 tác vụ trong jobs.")
        for item in jobs:
            if not isinstance(item, dict) or not isinstance(item.get("project_id"), str) or not isinstance(item.get("options"), dict):
                raise ValueError("Mỗi tác vụ lô cần project_id và options.")
            check_project_access(item["project_id"])
            validate_options(item["options"])
            if "pipeline_category" not in item["options"]:
                raise ValueError(f"Thiếu pipeline_category cho project {item['project_id']}.")
        return None
    if action in ("start_production_job", "edit_pending_job"):
        validate_options(args["options"])
        if action=="edit_pending_job" and set(args["options"])-(LEGACY-{"plan_id"}):
            raise ValueError("Tùy chọn này chỉ dành cho job mới.")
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
    if action == "record_video_performance":
        import performance_loop as _pl
        rec = _pl.record_performance(a)
        return {"record": rec, "insights": _pl.get_performance_insights(vibe=rec.get("vibe", ""), limit=3)}
    if action == "start_batch_production":
        reqs = []
        digests = []
        for item in a["jobs"]:
            pid = item["project_id"]
            if hasattr(api, "api_get_pipeline_defaults"):
                req = production.resolve(api, pid, item["options"])
                actual = req.model_dump(mode="json")
                d = production.config_digest(actual, plans.fingerprint(check_project_access(pid)))
            else:
                req = api.OneClickPipelineReq(project_ids=[pid], **item["options"])
                d = plans.digest(req.model_dump(mode="json"))
            reqs.append(req)
            digests.append(d)
        if plans.digest(digests) != a.get("_batch_digest"):
            raise ValueError("Thiết lập trong lô đã đổi từ lúc đề nghị. Xem lại trước khi gửi.")
        # One queue transaction, including mixed short/long jobs. Never loop over run-all.
        res = api.api_pipeline_run_all(reqs[0]) if len(reqs) == 1 else api._enqueue_pipeline_requests(reqs)
        all_jobs = res.get("jobs") or []
        return {"count": len(all_jobs), "jobs": all_jobs}
    if action == "start_production_job" and hasattr(api,"api_get_pipeline_defaults"):
        req = production.resolve(api,a["project_id"],a["options"])
        actual=req.model_dump(mode="json")
        digest=production.config_digest(actual,plans.fingerprint(check_project_access(a["project_id"])))
        if digest != a["_config_digest"]:
            raise ValueError("Thiết lập đã đổi từ lúc đề nghị. Xem lại trước khi gửi.")
        return api.api_pipeline_run_all(req)
    if action == "start_production_job":
        return api.api_pipeline_run_all(api.OneClickPipelineReq(project_ids=[a["project_id"]], **a["options"]))
    if action == "submit_director_plan":
        if "_record" in a:
            return plans.save(check_project_access(a["project_id"]),a["_record"])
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


def dispatcher(api, settings, propose, audit, bridge=None):
    resources = ()
    cfg = MCPSecurityConfig(read_only=True, allow_cloud_media=settings["images"])
    specs = []
    string = {"type": "string", "minLength": 1, "maxLength": 128}

    def add(name, description, fields, handler, write=False, optional=()):
        specs.append(dict(name=name, description=description, handler=handler,
                          annotations={"readOnlyHint": not write, "destructiveHint": write},
                          inputSchema={"type": "object", "properties": fields,
                                       "additionalProperties": False, "required": [k for k in fields if k not in optional]}))

    for name, desc in READS.items():
        if name in ("get_job_history", "list_outputs", "get_output_config") and not settings["history"]:
            continue
        fields = {}
        if name in ("list_outputs", "get_output_config"):
            fields["project_id"] = string
        if name == "get_output_config":
            fields["output_name"] = {"type": "string"}
            fields["copy_options"] = {"type":"boolean"}
        if name == "get_job_status":
            fields["job_id"] = string
        def query(a,n=name):
            data = read(api,n,a,settings)
            if n=="get_machine_info" and bridge:
                data["discovery"] = dict(manifest_hash=rpc.manifest_hash,tools_list_received=bool(bridge.last_list),
                                         asset_widget=bool(resources))
                data["approval_mode"] = bridge.policy()["mode"]
                data["always_allow"] = bridge.settings.get("always_allow") is True
            return data
        add(name, desc, fields, query, optional={"job_id","copy_options"})

    def manifest():
        return {"count":len(rpc.tool_names), "names":rpc.tool_names, "hash":rpc.manifest_hash}
    options = {k:v for k,v in OPTIONS.items() if (k!="plan_id" or settings["projects"] and settings["plans"])
               and (k not in ASSET_OPTIONS or settings.get("assets"))}
    catalog.register(api,settings,add,options,manifest)
    if settings["history"]:
        views = ["metrics","thumbnail","keyframes"] if settings["images"] else ["metrics"]
        add("get_output_review","Chỉ số MP4, ảnh bìa hoặc tối đa 5 khung hình theo giây.",
            {**catalog.PROJECT,"output_name":catalog.TEXT,"view":{"type":"string","enum":views},
             "timestamps":{"type":"array","items":{"type":"number"},"maxItems":5}},
            lambda a: production.review(api,a,settings["images"]),optional={"view","timestamps"})
        def _perf_insights(a):
            import performance_loop as _pl
            return _pl.get_performance_insights(vibe=a.get("vibe",""),platform=a.get("platform",""),limit=a.get("limit",5))
        add("get_performance_insights","Tổng hợp vibe & công thức hook thắng cuộc từ chỉ số thực tế của kênh (chỉ đọc).",
            {"vibe":{"type":"string","minLength":1,"maxLength":60},
             "platform":{"type":"string","enum":["tiktok_shop","shopee","tiktok_vlog","reels"]},
             "limit":{"type":"integer","minimum":1,"maximum":20}},
            _perf_insights,optional={"vibe","platform","limit"})
    if settings["projects"]:
        add("get_ai_capabilities","Đọc model và effort từ CLI. Không gọi tạo nội dung.",
            {"provider":OPTIONS["ai_provider"]},lambda a:intent.capabilities(api,a["provider"]))
        if settings["history"]:
            def scenes(a):
                root = check_project_access(a["project_id"])
                timeline = intent.snapshot(root,a["output_name"],"plan.json")
                if not timeline:
                    raise ValueError("Thiếu snapshot bản xuất.")
                from pathlib import Path
                import source_audio as sa
                rules = sa.clip_rules(root)
                current = timeline.get("clip_rules_revision", "") == sa.rule_digest(rules)
                shots=[]
                for i,s in enumerate(timeline.get("segments",[]),1):
                    row = catalog.pick(s,{"start","end","speed","chapter_index","timeline_start","timeline_end",
                                        "speech_windows_tl","keep_original_speech","is_overview","is_trailer"})
                    row["clip_name"]=Path(str(s.get("abs_path") or s.get("source") or "")).name
                    row["scene_id"]=plans.digest([a["output_name"],i,row])[:16]
                    row["speech_text"]=str(s.get("speech_text") or "")[:240] if current else ""
                    shots.append(row)
                return catalog.page(shots,a)
            add("get_scene_details","Cảnh đã dựng theo snapshot. start/end là giây nguồn, timeline_start/end là giây bản xuất.",
                {**catalog.PROJECT,"output_name":catalog.TEXT,**catalog.PAGE},scenes,optional=catalog.PAGE)
        if settings["history"] and settings["plans"]:
            def estimate(a):
                root = check_project_access(a["project_id"])
                timeline = intent.snapshot(root,a["output_name"],"plan.json")
                if not timeline:
                    raise ValueError("Không có timeline tham chiếu.")
                source = plans.validate(root,a["plan"])
                script = plans.compile_long(source,timeline,"")
                return intent.preflight(timeline,script)
            add("get_narration_windows","Ước lượng lượt thoại trên snapshot cũ cùng nguồn. Không chạy AI hay render.",
                {**catalog.PROJECT,"plan":{"type":"object"},"output_name":catalog.TEXT},estimate)
        add("propose_production_plan","Gợi ý gọn 1 phương án (project_id) hoặc 1 bảng nhiều project (project_ids / all_ready=true) để người dùng Review & Chốt nhanh qua chat (chỉ đọc).",
            {"project_id":catalog.TEXT,
             "project_ids":{"type":"array","items":catalog.TEXT,"minItems":1,"maxItems":10},
             "all_ready":{"type":"boolean"},
             "goal":{"type":"string","enum":list(production.goals(options))},
             "note":{"type":"string","minLength":1,"maxLength":1200}},
            lambda a: production.propose(api,a.get("project_id"),a,allowed_options=options),
            optional={"project_id","project_ids","all_ready","goal","note"})
        def preview(a):
            validate_options(a["options"])
            if "pipeline_category" not in a["options"] or set(a["options"])-options.keys():
                raise ValueError("Kiểm tra quyền và loại video.")
            if type(a.get("compact",False)) is not bool:
                raise ValueError("compact cần true hoặc false.")
            result = production.preview(api,a["project_id"],a["options"])
            if a.get("compact"):
                result["settings"] = result.pop("effective", result["settings"])
                for key in ("requested","overrides","engine"):
                    result.pop(key, None)
            return result
        add("preview_production","Xem cấu hình và cảnh báo. Dùng compact=true để nhận một bản thiết lập, gửi config_digest vào expected_config_digest khi chạy.",
            {**catalog.PROJECT,"options":{"type":"object","properties":options,"required":["pipeline_category"],
                                        "additionalProperties":False},"compact":{"type":"boolean"}},preview,optional={"compact"})
    if bridge:
        bridge.register_tools(add,settings,propose)
        for spec in specs:
            if spec["name"]=="import_sticker":
                spec["_meta"]={"openai/fileParams":["image"]}
            if spec["name"]=="get_asset_preview":
                from pathlib import Path
                uri = "ui://openreel/asset-preview-v1.html"
                html = Path(__file__).with_name("asset_preview.html")
                if html.is_file():
                    resources = (dict(uri=uri,name="OpenReel Preview",mimeType="text/html;profile=mcp-app",
                        text=html.read_text("utf8"),_meta={"ui":{"prefersBorder":True,
                            "csp":{"connectDomains":[],"resourceDomains":[]}},
                            "openai/widgetDescription":"Xem ảnh, đổi nền và mô phỏng chuyển động sticker tại chỗ."}),)
                    spec["_meta"]={"ui":{"resourceUri":uri},"openai/outputTemplate":uri}

    if settings["projects"]:
        specs.extend(register_project_tools(ProjectService(), cfg))
        specs.extend(t for t in register_media_tools(MediaIntelService(), cfg)
                     if settings["images"] or t["name"] != "get_visual_evidence")
        specs.extend(t for t in register_director_tools(DirectorPlanService(), cfg)
                     if t["name"] == "validate_director_plan")
    for spec in specs:
        if spec["name"] == "list_capabilities":
            spec["handler"] = lambda a: {**StyleService().list_capabilities(), "manifest":manifest(),
                                          "mcp_schema_version":catalog.MCP_SCHEMA_VERSION,
                                          "production_goals":list(production.goals(options)) if settings.get("projects") else [],
                                          "director_plan_versions":["1.0","2.0"]}
        if spec["name"] == "validate_director_plan":
            legacy = spec["handler"]
            def validate(a):
                if not isinstance(a["plan"],dict) or "schema_version" not in a["plan"] or a["plan"]["schema_version"]=="1.0":
                    return {**legacy(a),"executable":False}
                try:
                    obj = plans.prepare(check_project_access(a["project_id"]),a["plan"])
                    return {"valid":True,"plan_id":obj["plan_id"],"requires_preview":True}
                except ValueError as exc:
                    return {"valid":False,"errors":[str(exc)]}
            spec["handler"] = validate
        if spec["name"] == "get_media_overview":
            spec["inputSchema"]["properties"].update(catalog.PAGE)
            spec["description"] = "Tổng quan cache đúng phiên bản từng clip. Transcript qua get_media_details."
            def overview(a):
                result = catalog.media(check_project_access(a["project_id"]),{"include_trash":False,**a})
                result.update(clip_count=result["total"],project_id=a["project_id"],
                              cache_hit=any(r.get("cache_hit") for r in result["items"]), scenes=result.pop("items"))
                return result
            spec["handler"] = overview
    for name, label in ACTIONS.items():
        if name == "start_batch_production":
            if not (settings["control"] and settings["projects"]):
                continue
        elif name == "record_video_performance":
            if not (settings["control"] and settings["history"]):
                continue
        elif not settings["plans" if name == "submit_director_plan" else "control"]:
            continue
        fields = {"machine_id": {"type": "string", "enum": [settings["machine_id"]]}, "idempotency_key": string}
        if name == "record_video_performance":
            fields.update({
                "output_name": catalog.TEXT,
                "project_id": string,
                "platform": {"type": "string", "enum": ["tiktok_shop", "shopee", "tiktok_vlog", "reels"]},
                "vibe": {"type": "string", "minLength": 1, "maxLength": 60},
                "hook_formula": {"type": "string", "minLength": 1, "maxLength": 60},
                "views": {"type": "integer", "minimum": 0},
                "avg_watch_sec": {"type": "number", "minimum": 0},
                "duration_sec": {"type": "number", "minimum": 1},
                "ctr_pct": {"type": "number", "minimum": 0, "maximum": 100},
                "orders": {"type": "integer", "minimum": 0},
            })
        elif name == "start_batch_production":
            fields["jobs"] = {
                "type": "array",
                "minItems": 1,
                "maxItems": 10,
                "items": {
                    "type": "object",
                    "properties": {
                        "project_id": string,
                        "options": {"type": "object", "properties": options, "additionalProperties": False, "required": ["pipeline_category"]},
                    },
                    "additionalProperties": False,
                    "required": ["project_id", "options"],
                },
            }
        elif name in ("submit_director_plan", "start_production_job", "retry_failed_job"):
            fields["project_id"] = string
        elif name != "set_resource_mode":
            fields["job_id"] = string
        if name == "submit_director_plan":
            fields["plan"] = {"type": "object"}
        if name in ("start_production_job", "edit_pending_job"):
            fields["options"] = {"type": "object", "properties": {k:v for k,v in options.items() if name=="start_production_job" or k in LEGACY-{"plan_id"}}, "additionalProperties": False,
                                 "required": ["pipeline_category"] if name == "start_production_job" else []}
        if name == "retry_failed_job":
            fields["log_id"] = string
        if name in ("set_resource_mode", "set_restart_mode"):
            fields["mode"] = {"type": "string", "enum": (["eco","balanced","turbo"] if name == "set_resource_mode"
                                                        else ["checkpoint","start_over"])}

        optional = set()
        if name in ("start_production_job", "start_batch_production"):
            fields["expected_config_digest"] = {"type":"string","pattern":"^[a-f0-9]{64}$","maxLength":64}
            optional.add("expected_config_digest")

        def request(a, n=name, required=set(fields)-optional):
            if not required.issubset(a) or a.get("machine_id") != settings["machine_id"]:
                raise ValueError("Sai máy hoặc thiếu trường bắt buộc.")
            for k in required - {"plan", "options", "jobs", "views", "avg_watch_sec", "duration_sec", "ctr_pct", "orders"}:
                if not isinstance(a[k], str) or not 0 < len(a[k].strip()) <= 128:
                    raise ValueError("Mã không hợp lệ.")
            if n == "start_batch_production":
                for item in (a.get("jobs") or []):
                    item_opts = item.get("options") or {}
                    if "plan_id" in item_opts and "plan_id" not in options:
                        raise ValueError("Thiếu quyền chạy kế hoạch.")
                    if ASSET_OPTIONS.intersection(item_opts) and not settings.get("assets"):
                        raise ValueError("Cần quyền tài nguyên ảnh và sticker.")
            else:
                if "plan_id" in (a.get("options") or {}) and (n!="start_production_job" or "plan_id" not in options):
                    raise ValueError("Thiếu quyền chạy kế hoạch.")
                if ASSET_OPTIONS.intersection(a.get("options") or {}) and not settings.get("assets"):
                    raise ValueError("Cần quyền tài nguyên ảnh và sticker.")
            return propose(n, a)

        add(name, label + ". Theo chính sách duyệt. Dùng lại idempotency_key nếu gửi lại. "
            "resume_queue cần job_id đầu hàng đợi.", fields, request, True, optional=optional)

    def wrapped(handler, schema):
        def call(args):
            try:
                if set(args)-schema["properties"].keys() or set(schema.get("required",()))-args.keys():
                    raise ValueError("Thiếu trường hoặc có tham số ngoài schema.")
                for key,val in args.items():
                    field = schema["properties"][key]
                    if field.get("type")=="string" and (not isinstance(val,str) or not 1<=len(val)<=field.get("maxLength",256)):
                        raise ValueError("Chuỗi không hợp lệ.")
                    if "enum" in field and val not in field["enum"]:
                        raise ValueError("Giá trị ngoài danh sách.")
                data = handler(args)
            except ValueError as exc:
                raise ValueError(clean(str(exc))[:480]) from None
            except Exception as exc:
                if getattr(exc,"status_code",None) in (400,409,503) and getattr(handler,"__name__","")=="request":
                    detail = getattr(exc,"detail",None)
                    if isinstance(detail,str) and detail.startswith(("Các Project chưa","Các tác vụ hàng đợi chưa",
                            "Đang dừng tác vụ","Không lưu được hàng đợi","Mỗi yêu cầu MCP","Mỗi cấu hình trong lô")):
                        raise ValueError(clean(detail)[:480]) from None
                raise ValueError("Không đọc được dữ liệu hoặc thiếu quyền. Kiểm tra máy và project.") from None
            if isinstance(data, dict) and "_mcp_content" in data:
                blocks = data["_mcp_content"]
                for block in blocks:
                    if block["type"]=="text":
                        block["text"]=clean(block["text"])
                if "structuredContent" in data:
                    envelope = {"machine_id":settings["machine_id"],"machine_name":settings["name"],
                                "data":clean(data["structuredContent"])}
                    data["structuredContent"] = envelope
                    blocks.insert(0,{"type":"text","text":json.dumps(envelope,ensure_ascii=False)})
                else:
                    blocks.insert(0,{"type":"text","text":settings["machine_id"]})
                if len(json.dumps(data))>9_000_000:
                    raise ValueError("Giảm số ảnh trong yêu cầu.")
                return data
            if len(json.dumps(data,ensure_ascii=False))>220000:
                raise ValueError("Giảm limit hoặc chọn từng phần.")
            return {"machine_id": settings["machine_id"], "machine_name": settings["name"], "data": clean(data)}
        return call

    for spec in specs:
        spec["handler"] = wrapped(spec["handler"],spec["inputSchema"])
    rpc = MCPDispatcher(specs, audit_logger=audit, resources=resources)
    rpc.manifest_hash = plans.digest(rpc.handle_message({"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"])[:16]
    rpc.effective = {k:v for k,v in settings.items() if type(v) is bool}
    return rpc
