"""Resolve defaults once before local approval. Keep sensitive settings local."""
import json
import re

from . import plans, catalog
from .security import check_project_access, encode_jpeg_base64_bounded


def resolve(api, pid, options):
    import face_privacy
    root = check_project_access(pid)
    opts = options.copy()
    key = opts.pop("plan_id", "")
    defaults = api.api_get_pipeline_defaults()["defaults"]
    cfg = {**defaults, **api._job_ai_defaults(api.load_config()), **opts}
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
        cfg.update(catalog.pick(prev, {"ordered_clips","series_episode_focus","series_shared_brief","product_note",
                                      "trailer_next_project_id","trailer_label","prev_project_id"}))
    if key:
        source = plans.load(root,key)
        cfg.update(director_plan_id=key, ordered_clips=plans.clips(source), vlog_title=source["title"],
                   overview_hook_text=source["hook"], force_tts=True, preserve_longform_script=False,
                   longform_random_mode=False, multi_style_vary_script=False, preserve_clips=False,
                   batch_all_scripts=False, mix_variants=False)
    req = api.OneClickPipelineReq(project_ids=[pid], **cfg)
    if key:
        plans.check_settings(source, req)
    return req


def preview(api, pid, opts):
    req = resolve(api, pid, opts)
    actual = req.model_dump(mode="json")
    result = {"settings": catalog.pick(actual,catalog.SAFE), "overrides":opts,
              "config_digest": plans.digest(actual), "warnings":[]}
    if req.auto_fit_duration:
        result["warnings"].append("Thời lượng tự khớp theo nguồn, có thể vượt mục tiêu.")
    if req.director_plan_id:
        src = plans.load(check_project_access(pid),req.director_plan_id)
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
        result["rendered"] = catalog.pick(meta,catalog.SAFE | {"ai_source","audio_mix","title","bgm_reason"})
        result["coverage"] = catalog.pick(meta.get("narration_coverage"),
                {"broll_pct","target_pct","overall_pct","placed_blocks","total_blocks","speech_sec"})
        result["alignment_reviews"] = len((meta.get("narration_alignment") or {}).get("review") or [])
        cfg = api.api_load_output_full_config(pid,name)
        result["settings"] = catalog.pick(cfg["config"], catalog.SAFE | {"narration_coverage","audio_audit"})
        result["has_snapshot"] = cfg.get("has_snapshot")
        result["fallback_fields"] = cfg.get("fallback_fields")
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
