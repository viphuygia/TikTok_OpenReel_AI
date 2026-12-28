"""Resolve defaults once before local approval. Keep sensitive settings local."""
import json
import shutil
import re

from . import plans, catalog, intent
from .security import check_project_access, encode_jpeg_base64_bounded


def goals(allowed_options):
    names = ("auto", "viral_short", "affiliate_shop", "short_vlog", "long_vlog")
    if allowed_options is None or {"disable_photo_cards", "sticker_reactions"}.issubset(allowed_options):
        return names + ("viral_60s_hook",)
    return names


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
    if "face_blur_model" in api.OneClickPipelineReq.model_fields and privacy.get("face_model"):
        cfg["face_blur_model"] = privacy["face_model"]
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
        inherit_keys = (
            "voice_preset", "secondary_voice_preset", "dual_voice_mode",
            "dialogue_cast_balance", "dialogue_persona", "speaker_a_name",
            "speaker_b_name", "speaker_a_sticker", "speaker_b_sticker",
            "speaker_a_personality", "speaker_b_personality", "dialogue_guests",
            "opening_catchphrase", "photo_cards", "disable_photo_cards", "overview_mode",
            "overview_hook_style", "disclaimer_enabled", "disclaimer_text",
            "content_vibe", "aspect_ratio", "quality_preset",
            "target_duration_sec", "pacing_preset", "speaker_badge_style",
            "expressive_voice_mode", "raw_speech_pops",
        )
        for k in inherit_keys:
            if k in opts or k not in prev:
                continue
            val = prev.get(k)
            if isinstance(val, bool):
                cfg[k] = val
            elif val is not None and val != "" and val != []:
                cfg[k] = val
        if "dialogue_guests" not in opts and cfg.get("dialogue_guests"):
            if (cfg.get("dual_voice_mode") != "dialogue"
                    or not cfg.get("secondary_voice_preset")
                    or cfg.get("secondary_voice_preset") == cfg.get("voice_preset")):
                cfg.pop("dialogue_guests", None)
        cfg.update(catalog.pick(prev, {"ordered_clips","series_episode_focus","series_shared_brief","product_note",
                                      "trailer_next_project_id","trailer_label","prev_project_id"}))
    intent.apply(api,cfg,opts,key)
    if cfg.get("mcp_mode")=="saved" and not (root/"04_workspace/longform_chapters.json").is_file():
        raise ValueError("Chưa có kịch bản đã lưu.")
    if key:
        if "overview_hook_text" in opts or "vlog_title" in opts:
            raise ValueError("Tên và câu mở đầu đã khóa theo Director Plan. Chỉnh trong plan trước khi chạy.")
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


def config_digest(actual, source_fingerprint):
    return plans.digest([actual, source_fingerprint])


def preview(api, pid, opts, draft=None):
    req = resolve(api, pid, opts, draft)
    actual = req.model_dump(mode="json")
    root = check_project_access(pid)
    fingerprint = plans.fingerprint(root)
    result = {"settings": catalog.pick(actual,catalog.SAFE), "overrides":opts,
              "config_digest": config_digest(actual, fingerprint), "warnings":[]}
    result.update(mode=req.mcp_mode or ("director" if req.director_plan_id else "saved" if req.preserve_longform_script else "native"),
                  duration_policy="auto_fit" if req.auto_fit_duration else "soft_target",
                  quality_verified=False, disk_free_bytes=shutil.disk_usage(root).free)
    if req.mcp_mode:
        result["requested"] = opts
        result["usage_scope"] = "Giới hạn theo lượt qua CLI adapter trong lần chạy. Phụ đề và SEO có thể dùng dịch vụ riêng."
        result["engine"] = catalog.pick(actual,{"ai_provider","codex_model","codex_effort","agy_model","agy_effort","ai_provider_fallback"})
        result["effective"] = catalog.pick(actual,catalog.SAFE|{"product_note","preserve_longform_script","regenerate_script","pause_for_narration_review","listen_before_render"})
        result["effective"]["source_fingerprint"]=fingerprint
    if req.pipeline_category == "long_vlog":
        if req.close_duration and not req.auto_fit_duration:
            if req.director_plan_id or req.preserve_longform_script:
                result["warnings"].append("Kịch bản đã khóa hoặc được giữ lại. App không áp dụng sát mốc.")
            else:
                result["duration_policy"] = "close_total"
        if req.disable_photo_cards and req.photo_cards:
            result["warnings"].append("Thẻ ảnh đã tắt cho bản dựng này. Ảnh trong project được giữ nguyên.")
        import source_audio as sa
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
    for field in ("overview_mode", "overview_hook_style"):
        if field in opts and opts[field] != actual[field]:
            result["warnings"].append(f"{field}: {opts[field]} → {actual[field]} (tương thích cấu hình cũ).")
    if req.mute_voice:
        result["warnings"].append("Đã tắt giọng AI (mute_voice).")
    if req.pipeline_category == "long_vlog" and not req.overview_enabled and any(
            k in opts for k in ("overview_hook_text","overview_duration_sec","overview_mode","overview_hook_style")):
        result["warnings"].append("Mở đầu đang tắt. Bật overview_enabled để dùng tùy chọn mở đầu.")
    if req.director_plan_id:
        src = draft or plans.load(check_project_access(pid),req.director_plan_id)
        words = sum(len(t["text"].split()) for c in src["chapters"] for t in c["narration_blocks"])
        result.update(title=src["title"], chapters=len(src["chapters"]), words=words,
                      clip_count=len(plans.clips(src)), locked=True)
        if words > req.target_duration_sec * 3.5:
            result["warnings"].append("Lời có thể quá dài so với thời lượng. Kiểm tra lại trước khi chạy.")
    return result


def propose_batch(api, args, allowed_options=None):
    """Read-only batch recommender for reviewing and approving up to 10 projects at once."""
    goal = str(args.get("goal") or "auto").strip().lower()
    note = str(args.get("note") or "").strip()
    raw_ids = args.get("project_ids")
    pids: list[str] = []
    if isinstance(raw_ids, list) and raw_ids:
        seen = set()
        for item in raw_ids:
            pid = str(item or "").strip()
            if pid and pid not in seen:
                seen.add(pid)
                pids.append(pid)
    elif args.get("all_ready"):
        listed = api.pm_list_projects().get("projects", []) if hasattr(api, "pm_list_projects") else []
        for p in listed:
            if int(p.get("raw_video_count") or 0) > 0:
                pid = str(p.get("id") or "").strip()
                if pid and pid not in pids:
                    pids.append(pid)
            if len(pids) >= 10:
                break
    if not pids:
        raise ValueError("Cần cung cấp project_ids (1–10) hoặc all_ready=true có ít nhất 1 project sẵn sàng.")
    if len(pids) > 10:
        raise ValueError("Mỗi lô đề xuất tối đa 10 project.")

    batch_table = []
    digests = []
    jobs_payload = []
    review_summary = []
    skipped = []
    for pid in pids:
        try:
            sub = propose(api, pid, {"goal": goal, "note": note}, allowed_options=allowed_options)
        except (ValueError, PermissionError, FileNotFoundError) as exc:
            skipped.append({"project_id": pid, "reason": str(exc)})
            continue
        rec = sub["recommended_options"]
        try:
            pv = preview(api, pid, rec)
        except (ValueError, OSError):
            skipped.append({"project_id": pid, "reason": "Chưa xác minh được cấu hình. Xem riêng bằng preview_production."})
            continue
        digests.append(pv["config_digest"])
        snap = sub["project_snapshot"]
        cast_str = ", ".join(snap.get("saved_cast_names") or []) or "mặc định"
        line = (
            f"- {pid}: {sub['goal_selected']} · {pv['settings']['aspect_ratio']} · "
            f"{int(round(float(rec.get('target_duration_sec') or 0)))}s · vibe={rec.get('content_vibe', '?')} · "
            f"cast={cast_str}"
        )
        review_summary.append(line)
        batch_table.append({
            "project_id": pid,
            "goal_selected": sub["goal_selected"],
            "summary": line[2:],
            "warnings": sub["warnings"] + pv["warnings"],
            "recommended_options": rec,
        })
        jobs_payload.append({"project_id": pid, "options": rec})

    return {
        "batch": True,
        "count": len(jobs_payload),
        "batch_table": batch_table,
        "jobs_payload": jobs_payload,
        "config_digest": plans.digest(digests) if jobs_payload else None,
        "skipped": skipped,
        "review_summary": review_summary,
        "chat_instruction": "Nêu cả cảnh báo và project bị bỏ qua. Khi chốt đúng lô, gọi start_batch_production với jobs=jobs_payload và expected_config_digest=config_digest. Không chạy lô rỗng.",
    }


def propose(api, pid, args, allowed_options=None):
    """Read-only smart preset recommender for quick Review & Approve chat workflow."""
    if not pid and (args.get("project_ids") or args.get("all_ready")):
        return propose_batch(api, args, allowed_options=allowed_options)
    if not pid:
        raise ValueError("Cần truyền project_id, project_ids hoặc all_ready=true.")
    import style_dna
    root = check_project_access(pid)
    goal = str(args.get("goal") or "auto").strip().lower()
    if goal not in goals(allowed_options):
        raise ValueError("Mục tiêu (goal) không hợp lệ.")
    note = str(args.get("note") or "").strip()

    raw_files = plans.files(root)
    raw_clip_count = len(raw_files)
    ws = root / "04_workspace"
    cache = catalog._read_json_safe(ws / "_media_intel_cache.json", {}).get("clips", {})
    cached_total_sec = 0.0
    portrait_cnt = 0
    landscape_cnt = 0
    for name, path in raw_files.items():
        try:
            stat = path.stat()
            entry = cache.get(f"{name}|{stat.st_size}|{stat.st_mtime_ns}", {})
            dur = float(entry.get("duration_sec") or 0.0)
            cached_total_sec += dur
            w = float(entry.get("width") or 0.0)
            h = float(entry.get("height") or 0.0)
            if w > 0 and h > 0:
                if h > w:
                    portrait_cnt += 1
                else:
                    landscape_cnt += 1
        except OSError:
            continue
    cached_total_sec = round(cached_total_sec, 1)

    brief = catalog._read_json_safe(ws / "brand_brief.json", {}) or {}
    has_brand_brief = bool(
        isinstance(brief, dict)
        and (str(brief.get("product_name") or "").strip()
             or str(brief.get("brand_name") or "").strip()
             or str(brief.get("key_selling_points") or "").strip())
    )
    prev = api._read_longform_config(root) if hasattr(api, "_read_longform_config") else (
        catalog._read_json_safe(ws / "longform_config.json", {}) or {}
    )
    has_saved_longform_config = bool(prev)
    saved_cast_names = [
        str(x).strip() for x in (
            prev.get("speaker_a_name"),
            prev.get("speaker_b_name"),
            *[g.get("name") for g in (prev.get("dialogue_guests") or []) if isinstance(g, dict)],
        ) if str(x or "").strip()
    ]
    out_dir = root / "05_output"
    existing_outputs = len([p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() == ".mp4"]) if out_dir.is_dir() else 0

    eff_goal = goal
    if eff_goal == "auto":
        if has_brand_brief and (raw_clip_count < 4 or not has_saved_longform_config):
            eff_goal = "affiliate_shop"
        elif has_saved_longform_config or raw_clip_count >= 4 or cached_total_sec >= 120:
            eff_goal = "long_vlog"
        else:
            eff_goal = "viral_short"

    def _keep_allowed(opt_dict):
        if allowed_options is None:
            return opt_dict
        return {k: v for k, v in opt_dict.items() if k in allowed_options}

    warnings = []
    if raw_clip_count == 0:
        warnings.append("Project chưa có clip thô trong 02_video_tho/.")

    if eff_goal == "viral_60s_hook":
        # Mirror applyViral60sHookPreset without changing the project's voice, aspect or quality.
        rec = dict(pipeline_category="long_vlog", production_mode="native",
                   auto_fit_duration=False, close_duration=True, target_duration_sec=60,
                   content_vibe="pov_comedy", pacing_preset="nonstop", cut_pace="fast",
                   sticker_density="meme", sticker_style="ai_pop_sticker", sticker_reactions="auto",
                   raw_speech_pops="rich", sfx_level="auto", speaker_badge_style="auto_mix",
                   expressive_voice_mode="vieneu", enable_extra_overlays=True, enable_motion_zoom=False,
                   overview_enabled=True, disable_photo_cards=False)
        alt = {"label":"Vlog 90s sát mốc", "why":"Thêm thời gian cho câu chuyện.",
               "options":_keep_allowed(dict(rec, target_duration_sec=90))}
        cat_line = "Vlog 60s Hook · sát mốc cả video · giữ tỷ lệ và chất lượng đã chọn"
        cast_line = "Giữ giọng đã chọn · VieNeu cảm xúc"
        upgrade_line = "Cắt nhanh · meme · thẻ ảnh nếu có · SFX tự động · tắt zoom"
    elif eff_goal == "affiliate_shop":
        rec = {
            "pipeline_category": "short_tiktok",
            "production_mode": "native",
            "short_content_mode": "brand_brief",
            "aspect_ratio": "9:16",
            "target_duration_sec": 30,
            "content_vibe": "shop_truth_bomb",
            "innovation_preset": "kinetic_pop",
            "sticker_density": "meme",
            "expressive_voice_mode": "vieneu",
        }
        alt = {
            "label": "Kết quả trước · Setup sau (30s)",
            "why": "Hợp khi clip có cảnh trước/sau hoặc thao tác rõ rệt ngay đầu.",
            "options": _keep_allowed({**rec, "content_vibe": "shop_result_first", "innovation_preset": "before_after_card"}),
        }
        if not has_brand_brief:
            warnings.append("Chưa có Brand Brief rõ ràng; nếu không bán hàng, nên đổi sang viral_short hoặc short_vlog.")
        cat_line = "Thể loại: Video ngắn gắn giỏ hàng (30s · 9:16)"
        cast_line = "Giọng đọc: 1 giọng VieNeu cảm xúc · Kinetic Pop + Sticker bắt trend"
        upgrade_line = "Chế độ sáng tạo: Anti-repeat Hook 3s + kiểm duyệt CTA giỏ hàng"
    elif eff_goal == "short_vlog":
        dur = 90 if cached_total_sec > 180 else 60
        vibe = str(prev.get("content_vibe") or "").strip()
        if not vibe or vibe.startswith("shop_") or vibe == "learned_dna":
            vibe = "vlog_genz"
        rec = {
            "pipeline_category": "long_vlog",
            "production_mode": "native",
            "aspect_ratio": "9:16",
            "target_duration_sec": dur,
            "content_vibe": vibe,
            "pacing_preset": "nonstop",
            "expressive_voice_mode": "vieneu",
            "speaker_badge_style": "auto_mix",
            "title_style": "auto",
            "subtitle_style": "auto",
            "color_palette": "auto",
            "overview_enabled": True,
            "overview_mode": "trailer_montage",
            "raw_speech_pops": "rich",
            "sticker_density": "meme",
        }
        alt = {
            "label": "Bản viral nhanh (35s · kể chuyện dọc)",
            "why": "Cắt dồn dập hơn nếu chỉ muốn giữ 1 khoảnh khắc đắt nhất.",
            "options": _keep_allowed({
                "pipeline_category": "short_tiktok",
                "production_mode": "native",
                "short_content_mode": "story_note",
                "aspect_ratio": "9:16",
                "target_duration_sec": 35,
                "content_vibe": "vlog_genz",
                "innovation_preset": "kinetic_pop",
            }),
        }
        cat_line = f"Thể loại: Short-Vlog siêu hook ({dur}s · 9:16 · nhịp nonstop)"
        cast_line = f"Nhân vật/giọng: {' · '.join(saved_cast_names) if saved_cast_names else 'Kế thừa cấu hình kênh'} (VieNeu cảm xúc)"
        upgrade_line = "Nâng cấp: Cold-open 0–3s + Trailer montage + Auto style/palette + auto_mix nhân vật"
    elif eff_goal == "viral_short":
        rec = {
            "pipeline_category": "short_tiktok",
            "production_mode": "native",
            "short_content_mode": "story_note",
            "aspect_ratio": "9:16",
            "target_duration_sec": 35,
            "content_vibe": "vlog_genz",
            "innovation_preset": "kinetic_pop",
            "sticker_density": "meme",
            "expressive_voice_mode": "vieneu",
        }
        alt = {
            "label": "Short-Vlog 60s có chia chương",
            "why": "Hợp khi muốn giữ nhiều diễn biến và tiếng cười gốc hơn.",
            "options": _keep_allowed({
                "pipeline_category": "long_vlog",
                "production_mode": "native",
                "aspect_ratio": "9:16",
                "target_duration_sec": 60,
                "content_vibe": "pov_comedy",
                "pacing_preset": "nonstop",
                "expressive_voice_mode": "vieneu",
                "overview_enabled": True,
            }),
        }
        cat_line = "Thể loại: Clip ngắn viral kể chuyện (35s · 9:16)"
        cast_line = "Giọng đọc: VieNeu cảm xúc · Kinetic Pop + Sticker bắt trend"
        upgrade_line = "Nâng cấp: Hook 3s chống lặp + nhịp giữ chân nhanh"
    else:
        vibe = str(prev.get("content_vibe") or "").strip()
        if not vibe or vibe.startswith("shop_") or vibe == "learned_dna":
            vibe = "pov_comedy"
        aspect = str(prev.get("aspect_ratio") or "").strip()
        if aspect not in ("9:16", "16:9", "both"):
            aspect = "9:16" if portrait_cnt > landscape_cnt else "16:9"
        dur = float(prev.get("target_duration_sec") or 120.0)
        dur = max(60.0, min(1200.0, dur))
        rec = {
            "pipeline_category": "long_vlog",
            "production_mode": "native",
            "aspect_ratio": aspect,
            "quality_preset": str(prev.get("quality_preset") or "4k") if str(prev.get("quality_preset") or "") in ("4k", "1080p", "auto_source") else "4k",
            "target_duration_sec": dur,
            "content_vibe": vibe,
            "pacing_preset": str(prev.get("pacing_preset") or "nonstop") if str(prev.get("pacing_preset") or "") in ("auto", "chill", "balanced", "fast", "turbo", "nonstop") else "nonstop",
            "expressive_voice_mode": "vieneu",
            "speaker_badge_style": "auto_mix",
            "title_style": "auto",
            "subtitle_style": "auto",
            "color_palette": "auto",
            "overview_enabled": True,
            "overview_mode": "trailer_montage",
            "raw_speech_pops": "rich",
            "sticker_density": str(prev.get("sticker_density") or "meme"),
        }
        alt_dur = 60 if dur > 90 else 120
        alt = {
            "label": f"Short-Vlog {alt_dur}s dọc 9:16" if alt_dur == 60 else "Vlog dài 120s đầy đủ chương",
            "why": "Bản rút gọn tối ưu giữ chân TikTok/Reels." if alt_dur == 60 else "Giữ trọn nhiều khoảnh khắc & câu thoại gốc.",
            "options": _keep_allowed({**rec, "aspect_ratio": "9:16" if alt_dur == 60 else aspect, "target_duration_sec": alt_dur}),
        }
        cat_line = f"Thể loại: Vlog chia chương ({int(round(dur))}s · {aspect} · {rec['quality_preset'].upper()})"
        cast_line = f"Nhân vật/giọng: {' · '.join(saved_cast_names) if saved_cast_names else 'Dùng cấu hình project/kênh'} (tự giữ khi chạy)"
        upgrade_line = "Nâng cấp: VieNeu cảm xúc · auto_mix nhân vật · Trailer montage · Auto title/sub/palette"

    if note:
        for choice in (rec, alt["options"]):
            choice["creative_brief"] = note
            choice["production_mode"] = "hybrid" if choice["pipeline_category"] == "long_vlog" else "native"
        alt["options"] = _keep_allowed(alt["options"])

    vibe_meta = style_dna.get_content_vibe_meta(rec["content_vibe"])
    vibe_line = f"Vibe & Hook 3s: {vibe_meta.get('label', rec['content_vibe'])} — {vibe_meta.get('hook_3s') or 'Mở đầu trực tiếp vào điểm cao trào.'}"
    review_summary = [cat_line, vibe_line, cast_line, upgrade_line]
    try:
        import performance_loop as _pl
        ins = _pl.get_performance_insights(vibe=rec["content_vibe"], limit=1)
        if ins.get("total_records", 0) > 0 and ins.get("recommendation"):
            if len(review_summary) < 5:
                review_summary.append("Dữ liệu kênh: " + str(ins["recommendation"])[:120])
    except Exception:
        pass
    if warnings and len(review_summary) < 5:
        review_summary.append("Lưu ý: " + " ".join(warnings))
    return {
        "project_id": pid,
        "goal_selected": eff_goal,
        "project_snapshot": {
            "raw_clip_count": raw_clip_count,
            "cached_total_sec": cached_total_sec,
            "has_brand_brief": has_brand_brief,
            "has_saved_longform_config": has_saved_longform_config,
            "saved_cast_names": saved_cast_names,
            "existing_outputs": existing_outputs,
        },
        "recommended_options": _keep_allowed(rec),
        "alternative_option": alt,
        "review_summary": review_summary,
        "warnings": warnings,
        "chat_instruction": "Trình bày review_summary và phương án phụ. Khi chốt, gọi preview_production rồi start_production_job với cùng options và expected_config_digest lấy từ config_digest. Dùng lại idempotency_key khi gửi lại.",
    }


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
