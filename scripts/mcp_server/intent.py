"""Job-only controls. Do not mutate pipeline defaults or saved drafts."""
import re
from pathlib import Path


MODES = ("native", "director", "hybrid", "saved")
TEXT = lambda n: {"type":"string","minLength":1,"maxLength":n}
EXTRA = {
    "disable_photo_cards":{"type":"boolean","description":"Tắt thẻ ảnh của Vlog trong bản dựng này. Không xóa ảnh."},
    "production_mode":{"type":"string","enum":list(MODES)},
    "required_lines":{"type":"array","items":TEXT(300),"minItems":1,"maxItems":6},
    "forbidden_phrases":{"type":"array","items":TEXT(120),"minItems":1,"maxItems":12},
    "cli_call_limit":{"type":"integer","minimum":1,"maximum":60},
    "creative_brief":TEXT(3000), "must_keep":TEXT(1200), "story_beats":TEXT(1600),
    "avoid":TEXT(800), "dialogue_persona":TEXT(600), "speaker_a_name":TEXT(40),
    "overview_duration_sec":{"type":"number","enum":[2.8,4,5,6,8]},
    "overview_hook_text":TEXT(240),
    "icon_density":{"type":"string","enum":["minimal","balanced","expressive"]},
    "enable_extra_overlays":{"type":"boolean"}, "enable_channel_hud":{"type":"boolean"},
    "mute_voice":{"type":"boolean"},
    "speaker_b_name":TEXT(40), "speaker_a_personality":TEXT(600), "speaker_b_personality":TEXT(600), "vlog_title":TEXT(160),
    "bgm_volume":{"type":"number","minimum":0,"maximum":1},
    "portrait_landscape_mode":{"type":"string","enum":["auto","fit","center","upper"]},
}
for field in "auto_render_360p enable_motion_zoom allow_ai_overlap disable_flash_shake show_series_badge overview_enabled trailer_enabled ai_provider_fallback pause_for_narration_review listen_before_render hide_subtitles".split():
    EXTRA[field] = {"type":"boolean"}
for field in """codex_model agy_model codex_effort agy_effort speaker_badge_style title_style
subtitle_style color_palette tts_engine sticker_density sticker_style sticker_reactions cut_pace sfx_level transition_level
render_engine innovation_preset creative_mode camera_intensity bgm_track speaker_a_sticker speaker_b_sticker""".split():
    prefix = "(?:custom:|lottie:)?" if field.endswith("_sticker") else ""
    EXTRA[field] = {"type":"string","pattern":"^"+prefix+r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}$"}


def ui_choices():
    """Read fixed select values only. Dynamic voices/models use their own registries."""
    path = Path(__file__).resolve().parents[1]/"webapp/static/index.html"
    if not path.is_file():
        return {}
    result = {}
    html = path.read_text("utf8")
    for control,body in re.findall(r'<select[^>]*id="([^"]+)"[^>]*>(.*?)</select>',html,re.S):
        key = control.partition("-")[2].replace("-","_")
        if (control.startswith(("auto-","longform-","rm-")) and key in EXTRA
                and EXTRA[key]["type"] == "string" and key not in ("tts_engine","bgm_track")):
            values = re.findall(r'<option[^>]* value="([a-z0-9_-]+)"',body)
            if values:
                result[key] = {"type":"string","enum":list(dict.fromkeys(values))}
    return result


EXTRA.update(ui_choices())
EXTRA.update({
    "overview_mode": {"type": "string", "enum": ["trailer_montage", "flash_cut", "hook_clip", "highlight_reel"],
                      "description":"Dùng trailer_montage hoặc flash_cut. Hai giá trị cũ dùng trailer_montage."},
    "overview_hook_style": {"type": "string", "enum": ["auto", "peak_moment", "curiosity", "contrast", "question"]},
    "opening_catchphrase": TEXT(160),
    "short_content_mode": {"type": "string", "enum": ["brand_brief", "story_note"]},
    "disclaimer_enabled": {"type": "boolean"},
    "disclaimer_text": TEXT(240),
})


def capabilities(api, provider):
    defaults = api._job_ai_defaults(api.load_config())
    result = dict(provider=provider, default_model=defaults.get(provider+"_model"),
                  default_effort=defaults.get(provider+"_effort"), fallback=defaults.get("ai_provider_fallback"),
                  models=[], authenticated=None, quota_known=False)
    if provider == "codex":
        status = api.api_codex_status()
        result.update(installed=bool(status.get("installed") or status.get("available") or status.get("authenticated")),
                      authenticated=bool(status.get("authenticated")))
        if result["authenticated"]:
            result["models"] = api.api_codex_models()["models"]
    elif provider == "agy":
        result["installed"] = bool(api.find_agy_executable())
        if result["installed"]:
            rows = api.list_agy_models()
            # list_agy_models also serves static UI suggestions when discovery fails.
            if rows is not getattr(api, "_agy_models_cache", None):
                result["warning"] = "Chưa xác minh được danh sách model AGY."
                return result
            for row in rows:
                suffix = re.search(r"-(low|medium|high|xhigh|max)$", row["id"])
                result["models"].append(dict(row, efforts=[suffix[1]] if suffix else []))
    else:
        raise ValueError("Provider không hợp lệ.")
    return result


def apply(api, cfg, opts, key):
    if cfg.get("overview_mode") in ("hook_clip", "highlight_reel"):
        cfg["overview_mode"] = "trailer_montage"
    if cfg.get("overview_hook_style") == "question":
        cfg["overview_hook_style"] = "curiosity"
    mode = cfg.pop("production_mode", None)
    required = cfg.pop("required_lines",[])
    forbidden = cfg.pop("forbidden_phrases",[])
    if (required or forbidden) and mode!="hybrid":
        raise ValueError("Chỉ hybrid hỗ trợ ràng buộc từng câu.")
    if "cli_call_limit" in opts and not mode:
        raise ValueError("Chọn production_mode khi giới hạn lượt CLI.")
    brief = cfg.pop("creative_brief", "")
    parts = [(label, cfg.pop(k,"")) for k,label in
             (("must_keep","Bắt buộc giữ"),("story_beats","Giữ ý, tự viết lời"),("avoid","Không được dùng"))]
    if mode is None and (brief or any(v for _,v in parts)):
        raise ValueError("Chọn production_mode native hoặc hybrid để giao brief.")
    if mode:
        if (mode == "director") != bool(key):
            raise ValueError("Chỉ director dùng và bắt buộc có plan_id.")
        if mode in ("saved","hybrid") and cfg["pipeline_category"] != "long_vlog":
            raise ValueError("Hybrid và kịch bản đã lưu chỉ dùng với long_vlog.")
        if mode != "hybrid" and any(v for _,v in parts):
            raise ValueError("Các ràng buộc sáng tạo cần hybrid.")
        if mode == "hybrid" and not brief:
            raise ValueError("Hybrid cần creative_brief.")
        if brief and mode not in ("native","hybrid"):
            raise ValueError("Không ghi đè nội dung đã khóa.")
        cfg.update(mcp_mode=mode, preserve_longform_script=mode=="saved", resume_from_checkpoint=False,
                   regenerate_script=mode in ("native","hybrid"), director_plan_id=key,
                   longform_random_mode=False, batch_all_scripts=False, mix_variants=False,
                   multi_style_vary_script=False, mix_engines=False, content_vibes=[], output_styles=[], force_tts=True, reuse_short_style_script=False)
        if mode in ("native","hybrid"):
            cfg["preserve_clips"] = False
        if "content_vibe" in opts:
            import style_dna
            if opts["content_vibe"] not in style_dna.CONTENT_VIBE_PRESETS and opts["content_vibe"]!="learned_dna":
                raise ValueError("Vibe không có trong danh mục.")
        if brief:
            cfg["product_note"] = "\n".join([brief]+[label+": "+v for label,v in parts if v])
        if mode=="hybrid":
            cfg.update(mcp_required_lines=required,mcp_forbidden_phrases=forbidden)
            if required:
                cfg["product_note"] += "\nPhải đọc đúng từng câu sau trong lời thoại: " + " | ".join(required)
            if forbidden:
                cfg["product_note"] += "\nTuyệt đối tránh các cụm: " + " | ".join(forbidden)
    for slot in ("speaker_a_sticker","speaker_b_sticker"):
        if slot in opts and opts[slot].startswith("custom:"):
            import sticker_studio as ss
            if opts[slot] not in {x["id"] for x in ss.list_custom_stickers()}:
                raise ValueError("Không tìm thấy sticker trên máy.")
    for provider in ("codex","agy"):
        model,level = provider+"_model",provider+"_effort"
        explicit = model in opts or level in opts
        if not explicit and not (mode and (cfg.get("ai_provider")==provider or cfg.get("ai_provider_fallback"))):
            continue
        if provider != cfg.get("ai_provider") and not cfg.get("ai_provider_fallback"):
            raise ValueError("Model dự phòng cần bật fallback.")
        info = capabilities(api,provider)
        if not info["installed"] or info["authenticated"] is False:
            raise ValueError(f"{provider} chưa sẵn sàng. Kiểm tra cài đặt và đăng nhập.")
        selected = cfg.get(model)
        row = next((m for m in info["models"] if m["id"]==selected),None)
        if not selected and provider=="codex":
            row = next((m for m in info["models"] if m.get("recommended")),None)
        if not row:
            raise ValueError(f"Không xác minh được model {provider}. Xem get_ai_capabilities.")
        cfg[model] = row["id"]
        efforts = row.get("efforts") or []
        if model in opts and level not in opts:
            cfg[level] = row.get("default_effort") or (efforts[0] if len(efforts)==1 else "")
        if cfg.get(level) and cfg[level] not in efforts:
            raise ValueError(f"Chưa xác minh mức suy luận {provider}. Các mức đã biết: {efforts}")
    if "bgm_track" in opts and opts["bgm_track"]!="auto_ai":
        path = api.DIR_BGM / opts["bgm_track"]
        if not path.is_file() or path.resolve().parent!=api.DIR_BGM.resolve() or path.suffix.lower() not in (".mp3",".wav",".m4a",".ogg"):
            raise ValueError("Không tìm thấy nhạc trong thư viện.")


def preflight(timeline, script, protect=True):
    from narration_coverage import narration_windows, free_windows, original_speech_windows, schedule_dense
    chapters = timeline["chapters"]
    main = timeline.get("main_window") or [chapters[0]["start_sec"], chapters[-1]["end_sec"]]
    windows = narration_windows(chapters, main, True)
    speech = original_speech_windows(timeline, protect)
    evidence = bind_evidence(timeline,script,{"review":[],"matches":[]})
    result = []
    for idx,c in enumerate(script["chapters"],1):
        start,end = windows[idx]
        gaps = free_windows(speech,start,end)
        blocks = [{"line":i,"duration":max(.5,len(b["text"].split())/4.5)}
                  for i,b in enumerate(c["narration_blocks"],1)]
        anchors = {r["line"]:r for r in evidence["matches"] if r["chapter"]==idx}
        placed,_,missing = schedule_dense(blocks,[],anchors,start,end,speech,
                                        prefer_visual=timeline.get("flexible_audio_version") == 3)
        free = sum(b-a for a,b in gaps)
        result.append(dict(chapter=idx, available_sec=round(free,2),windows=gaps[:16], turns=len(blocks),
                           evidence_outside_cut=[r["line"] for r in evidence["review"] if r["chapter"]==idx],
                           at_risk=missing, estimated_pct=round(100*sum(p[2] for p in placed)/free,1) if free else None))
    return dict(estimate_only=True, method="turbo, 4.5 từ/giây, chưa đo TTS", chapters=result)


def snapshot(root,name,part):
    import json
    from pathlib import Path
    if not re.fullmatch(r"[^/\\:]+\.mp4",name,re.I):
        raise ValueError("Tên bản xuất không hợp lệ.")
    file = root/"04_workspace"/"_render_snapshots"/Path(name).stem/part
    if not file.resolve().is_relative_to(root) or not file.is_file():
        return {}
    return json.loads(file.read_text("utf-8-sig"))


def quality(root,name,result):
    from . import catalog
    spec = snapshot(root,name,"render_spec.json")
    requested = catalog.pick(spec.get("requested_config"),catalog.SAFE)
    rendered = {**result["rendered"],**catalog.pick(spec,catalog.SAFE)}
    if isinstance(spec.get("audio_cues"),dict):
        cast = spec["audio_cues"].get("dialogue_cast") or {}
        for key in ("A","B"):
            if isinstance(cast.get(key),dict) and cast[key].get("name"):
                rendered[f"speaker_{key.lower()}_name"] = cast[key]["name"]
    result["rendered"]=rendered
    diff = {k:dict(requested=v,actual=rendered[k]) for k,v in requested.items()
            if k in rendered and v not in (None,"","auto") and rendered[k]!=v and k!="target_duration_sec" and not (k=="aspect_ratio" and v=="both" and rendered[k] in ("16:9","9:16")) and not (k=="bgm_track" and v=="auto_ai")}
    cov = result["coverage"]
    close_target = spec.get("requested_total_sec")
    result["duration"]={"requested_main_sec":None if close_target else requested.get("target_duration_sec"),
                        "requested_total_sec":close_target,
                        "compiled_total_sec":spec.get("target_duration_sec"),
                        "actual_total_sec":result.get("duration_sec"),
                        "policy":"close_total" if close_target else "soft_target"}
    issues = list(diff)
    if cov.get("missing_count"):
        issues.append("missing_dialogue")
    if cov.get("target_met") is False:
        issues.append("coverage")
    if result["alignment_reviews"]:
        issues.append("alignment")
    if (result.get("av_audit") or {}).get("passed") is False:
        issues.append("av_sync")
    return dict(requested=requested, differences=diff, unverified=sorted(requested.keys()-rendered.keys()),
                issues=issues, quality="review" if issues else "no_detected_issue" if cov else "unknown")


def bind_evidence(timeline,script,report):
    """Project explicit source evidence onto existing shots without moving a cut."""
    for idx,ch in enumerate(script["chapters"],1):
        for line,turn in enumerate(ch["narration_blocks"],1):
            point=turn.get("evidence")
            if not point:
                continue
            second=point["second"]
            hit=next((s for s in timeline["segments"] if s.get("chapter_index")==idx
                      and not (s.get("is_overview") or s.get("is_trailer"))
                      and Path(s["abs_path"]).as_posix().endswith("/02_video_tho/"+point["clip"])
                      and s["start"]<=second<s["end"]),None)
            for field in ("matches","review","contextual"):
                report[field]=[r for r in report.get(field,[]) if (r["chapter"],r["line"])!=(idx,line)]
            if not hit:
                report["review"].append(dict(chapter=idx,line=line,reason="evidence_outside_cut",text=turn["text"]))
                continue
            at=hit["timeline_start"]+(second-hit["start"])/(hit.get("speed") or 1)
            report["matches"].append(dict(chapter=idx,line=line,start_sec=hit["timeline_start"],
                 shown_sec=min(at,hit["timeline_end"]),end_sec=hit["timeline_end"],frame_id=f"source_{idx}_{line}"))
    return report


def check_words(req,script,missing=()):
    def norm(s):
        return " ".join(s.casefold().split())
    lines = [norm(t["text"]) for idx,ch in enumerate(script["chapters"],1)
             for n,t in enumerate(ch.get("narration_blocks") or [],1) if [idx,n] not in missing]
    if any(not any(norm(text) in line for line in lines) for text in req.mcp_required_lines):
        raise ValueError("Hybrid thiếu câu bắt buộc. Xem lại lời hoặc khoảng trống trước khi xuất.")
    if any(norm(text) in " ".join(lines) for text in req.mcp_forbidden_phrases):
        raise ValueError("Hybrid còn cụm từ đã yêu cầu tránh. Kiểm tra lại lời.")
