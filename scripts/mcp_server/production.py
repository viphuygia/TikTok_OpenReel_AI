"""Resolve defaults once before local approval. Keep sensitive settings local."""
import json
import shutil
import re

from . import plans, catalog, intent
from .security import check_project_access, encode_jpeg_base64_bounded


def resolve(api, pid, options, draft=None):
    import face_privacy
    root = check_project_access(pid)
    opts = options.copy()
    key = opts.pop("plan_id", "")
    defaults = api.api_get_pipeline_defaults()["defaults"]
    cfg = {**defaults, **api._job_ai_defaults(api.load_config()), **opts}
    if opts["pipeline_category"] != "long_vlog" and "dialogue_guests" not in opts:
        cfg.pop("dialogue_guests", None)
    if "clip_audio_mode" in opts:
        cfg["keep_clip_audio"] = opts["clip_audio_mode"] != "off"
    if "target_duration_sec" not in opts and defaults.get("pipeline_category") != opts["pipeline_category"]:
        cfg["target_duration_sec"] = 300 if opts["pipeline_category"] == "long_vlog" else 30
    privacy = face_privacy.load_face_privacy_state(root)["config"]
    for field in ("enabled","mode","style","icon","padding","hold_sec"):
        if field in privacy:
            cfg["face_blur_" + field] = privacy[field]
    cfg.update(catalog.pick(privacy, {"plate_blur_enabled","plate_blur_mode","plate_blur_style"}))
    cfg.update(face_blur_ids=privacy.get("selected_face_ids") or [], plate_blur_ids=privacy.get("selected_plate_ids") or [])
    if opts["pipeline_category"] == "long_vlog":
        prev = api._read_longform_config(root)
        if "clip_audio_mode" not in opts:
            if prev.get("clip_audio_mode") or prev.get("keep_clip_audio") is False:
                cfg.update(api._longform_audio_settings(prev))
            elif defaults.get("clip_audio_mode"):
                cfg.update(api._longform_audio_settings(defaults))
        cfg.update(catalog.pick(prev, {"ordered_clips","series_episode_focus","series_shared_brief","product_note",
                                      "trailer_next_project_id","trailer_label","prev_project_id"}))
    intent.apply(api,cfg,opts,key)
    if cfg.get("mcp_mode")=="saved" and not (root/"04_workspace/longform_chapters.json").is_file():
        raise ValueError("Chưa có kịch bản đã lưu.")
    if key:
        source = draft or plans.load(root,key)
        cfg.update(director_plan_id=key, ordered_clips=plans.clips(source), vlog_title=source["title"],
                   overview_hook_text=source["hook"], force_tts=True, preserve_longform_script=False,
                   longform_random_mode=False, multi_style_vary_script=False, preserve_clips=False,
                   batch_all_scripts=False, mix_variants=False)
    req = api.OneClickPipelineReq(project_ids=[pid], **cfg)
    if getattr(req, "dialogue_guests", None):
        import voice_engine
        if (req.pipeline_category != "long_vlog" or req.dual_voice_mode != "dialogue"
                or not req.secondary_voice_preset or req.secondary_voice_preset == req.voice_preset):
            raise ValueError("Khách mời cần Vlog dài và hai giọng chính khác nhau ở chế độ Đối thoại.")
        installed = {row["id"] for row in voice_engine.list_free_voice_catalog()["presets"]}
        if any(guest.voice_preset not in installed for guest in req.dialogue_guests):
            raise ValueError("Có giọng khách mời không tồn tại trong Giọng Mẫu.")
    if key:
        plans.check_settings(source, req)
    return req


def preview(api, pid, opts, draft=None):
    req = resolve(api, pid, opts, draft)
    actual = req.model_dump(mode="json")
    result = {"settings": catalog.pick(actual,catalog.SAFE), "overrides":opts,
              "config_digest": plans.digest(actual), "warnings":[]}
    result.update(mode=req.mcp_mode or ("director" if req.director_plan_id else "saved" if req.preserve_longform_script else "native"),
                  duration_policy="auto_fit" if req.auto_fit_duration else "soft_target",
                  quality_verified=False, disk_free_bytes=shutil.disk_usage(check_project_access(pid)).free)
    if req.mcp_mode:
        result["requested"] = opts
        result["usage_scope"] = "Giới hạn theo lượt qua CLI adapter trong lần chạy. Phụ đề và SEO có thể dùng dịch vụ riêng."
        result["engine"] = catalog.pick(actual,{"ai_provider","codex_model","codex_effort","agy_model","agy_effort","ai_provider_fallback"})
        result["effective"] = catalog.pick(actual,catalog.SAFE|{"product_note","preserve_longform_script","regenerate_script","pause_for_narration_review","listen_before_render"})
        result["effective"]["source_fingerprint"]=plans.fingerprint(check_project_access(pid))
        result["config_digest"]=plans.digest([actual,result["effective"]["source_fingerprint"]])
    if req.pipeline_category == "long_vlog":
        import source_audio as sa
        root = check_project_access(pid)
        rules = sa.clip_rules(root)
        from vlog_cuts import source_warning
        cache = catalog._read_json_safe(root / "04_workspace" / "_media_intel_cache.json", {}).get("clips", {})
        durations = {}
        for name,path in plans.files(root).items():
            if sa.rule_for(rules,path).get("exclude"):
                continue
            stat = path.stat()
            key = f"{name}|{stat.st_size}|{stat.st_mtime_ns}"
            durations[name] = float(cache.get(key, {}).get("duration_sec") or 0)
        total = sum(durations.values()) if all(durations.values()) else 0
        notices = [f"{name} · {note}" for name,sec in durations.items() if (note:=source_warning(sec,total))]
        result["warnings"].extend(notices[:5])
        if len(notices)>5:
            result["warnings"].append(f"Còn {len(notices)-5} nguồn dài.")
        if rules:
            result["clip_rules"] = {name: rule for name, p in plans.files(root).items()
                                    if (rule := sa.rule_for(rules, p))}
            result["warnings"].append("Áp dụng quyền từng clip của project. Clip đã loại không có trong nguồn dựng.")
    if req.mcp_mode=="hybrid":
        result["warnings"].append("CLI viết lời theo định hướng. Hãy kiểm tra ràng buộc sáng tạo sau khi viết.")
    if req.mcp_mode and req.secondary_voice_preset and req.dual_voice_mode=="dialogue" and req.secondary_voice_preset==req.voice_preset:
        result["warnings"].append("Hai nhân vật đang dùng cùng giọng.")
    if req.auto_fit_duration:
        result["warnings"].append("Thời lượng tự khớp theo nguồn, có thể vượt mục tiêu.")
    if req.director_plan_id:
        src = draft or plans.load(check_project_access(pid),req.director_plan_id)
        words = sum(len(t["text"].split()) for c in src["chapters"] for t in c["narration_blocks"])
        result.update(title=src["title"], chapters=len(src["chapters"]), words=words,
                      clip_count=len(plans.clips(src)), locked=True)
        if words > req.target_duration_sec * 3.5:
            result["warnings"].append("Lời có thể quá dài so với thời lượng. Kiểm tra lại trước khi chạy.")
    return result


def review(api, args, images):
    pid, name = args["project_id"], args["output_name"]
    mode = args.get("view","metrics")
    if mode not in ("metrics","thumbnail","keyframes") or (mode != "metrics" and not images):
        raise ValueError("Kiểm tra quyền Images.")
    root = check_project_access(pid, require_cloud_media_allowed=mode != "metrics")
    target = root / "05_output" / name
    if not re.fullmatch(r"[^/\\:]+\.mp4",name,re.I) or not target.is_file() or target.resolve().parent != root / "05_output":
        raise ValueError("Không tìm thấy MP4.")
    row = next(r for r in api.api_list_project_outputs(pid)["outputs"] if r["name"] == name and r["project_id"] == pid)
    result = catalog.pick(row, {"duration_sec","width","height","size_mb","av_audit","thumbnail_ready","review_360_status"})
    if mode == "metrics":
        meta = row.get("render_meta") or {}
        result["rendered"] = catalog.pick(
            meta, catalog.SAFE | {"ai_source","audio_mix","title","bgm_reason",
                                  "stickers_count","custom_reactions_count","speaker_pop_count"})
        result["coverage"] = catalog.pick(meta.get("narration_coverage"),
                {"long_gaps","missing_turns","voice_rates","broll_pct","target_pct","timeline_pct","placed_blocks","scripted_blocks","ai_sec","eligible_sec","target_met","chapters","quality_flags","speakers","sfx_events_mixed","target_basis","flexible_target_pct","overlay_eligible_sec","overlay_used_sec"})
        cov = result["coverage"]
        if isinstance(cov.get("scripted_blocks"),int) and isinstance(cov.get("placed_blocks"),int):
            cov["missing_count"] = cov["scripted_blocks"]-cov["placed_blocks"]
        result["alignment_checked"] = (meta.get("narration_alignment") or {}).get("status")=="checked"
        result["alignment_reviews"] = len((meta.get("narration_alignment") or {}).get("review") or [])
        cfg = api.api_load_output_full_config(pid,name)
        result["settings"] = catalog.pick(cfg["config"], catalog.SAFE | {"narration_coverage","audio_audit"})
        result["has_snapshot"] = cfg.get("has_snapshot")
        result["fallback_fields"] = cfg.get("fallback_fields")
        result.update(intent.quality(root,name,result))
        return result
    if mode == "thumbnail":
        path = api._thumb_path(root,name)
    else:
        from director_services import inspection
        pic = inspection(target,root / "04_workspace/frames/output_review",args.get("timestamps") or [],
                         (.1,.5,.9),row["duration_sec"])
        path = pic["path"]
        result["frames"] = pic["frames"]
    if not path.resolve().is_relative_to(root):
        raise ValueError("Ảnh ngoài project.")
    return {"_mcp_content":[{"type":"text","text":json.dumps(result,ensure_ascii=False)},
                            {"type":"image","mimeType":"image/jpeg","data":encode_jpeg_base64_bounded(path,3_500_000)}]}
