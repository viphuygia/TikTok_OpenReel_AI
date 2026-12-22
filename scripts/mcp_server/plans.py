"""Versioned director plans. Only approved local revisions can enter production."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import style_dna
from director_services import VIDEO_EXTS, _read_json_safe, _write_json_atomic


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False)


class Evidence(Strict):
    clip: str = Field(min_length=1,max_length=240)
    second: float = Field(ge=0,le=86400,description="Giây trong video thô, trước khi cắt")


class Turn(Strict):
    visual_highlight: Literal["reaction","comeback","punchline"] | None = None
    evidence: Evidence | None = None
    text: str = Field(min_length=1, max_length=500)
    speaker: Literal["A", "B", "C", "D"] = "A"
    emotion: Literal["neutral", "excited", "surprised", "amused", "chill", "sigh", "dramatic"] = "neutral"


class Chapter(Strict):
    title: str = Field(min_length=1, max_length=140)
    clips: list[str] = Field(min_length=1, max_length=300)
    narration_blocks: list[Turn] = Field(min_length=1, max_length=100)


class Plan(Strict):
    schema_version: Literal["2.0"]
    pipeline_category: Literal["short_tiktok", "long_vlog"]
    title: str = Field(min_length=1, max_length=160)
    hook: str = Field(default="", max_length=220, description="Tiêu đề mở đầu, lời đọc đặt trong narration_blocks")
    chapters: list[Chapter] = Field(min_length=1, max_length=40, description="Clip theo thứ tự. App tự chọn đoạn bên trong clip.")
    parent_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def files(root):
    import source_audio as sa
    rules = sa.clip_rules(root)
    raw = root / "02_video_tho"
    return {p.relative_to(raw).as_posix(): p for p in sorted(raw.rglob("*"))
            if p.suffix.lower() in VIDEO_EXTS and p.is_file() and p.resolve().is_relative_to(raw.resolve())
            and not sa.rule_for(rules, p).get("exclude")}


def fingerprint(root):
    paths = files(root)
    ws = root / "04_workspace"
    for path in (ws / "clip_audio_rules.json", ws / "brand_brief.json", root.parent.parent / "style_dna.json",
                 root.parent.parent / "global_banned_words.json"):
        if path.is_file():
            paths["@" + path.name] = path
    return digest([root.name, [(name, p.stat().st_size, p.stat().st_mtime_ns) for name, p in paths.items()]])


def clips(plan):
    return [name for ch in plan["chapters"] for name in ch["clips"]]


def validate(root, data):
    try:
        obj = Plan.model_validate(data)
    except ValidationError as exc:
        raise ValueError(str(exc.errors(include_input=False, include_url=False)[:4])) from None
    plan = obj.model_dump(exclude_none=True)
    names = clips(plan)
    if len(names) != len(set(names)) or not set(names) <= files(root).keys():
        raise ValueError("Clip trùng hoặc không có trong project. Dùng đường dẫn tương đối từ timeline.")
    brief = _read_json_safe(root / "04_workspace/brand_brief.json", {}) or {"banned_words":""}
    banned = style_dna.get_effective_banned_words(brief)
    texts = [obj.title, obj.hook]
    for chapter in obj.chapters:
        for turn in chapter.narration_blocks:
            if turn.evidence and (turn.evidence.clip not in chapter.clips or obj.pipeline_category!="long_vlog"):
                raise ValueError("Mốc hình cần trỏ tới clip trong chương vlog.")
        texts.append(chapter.title)
        texts.extend(turn.text for turn in chapter.narration_blocks)
    if any(style_dna.sanitize_banned_text(t, banned_words=banned, brief=brief) != t for t in texts if t):
        raise ValueError("Nội dung có từ cần lọc. Sửa trước khi duyệt.")
    if obj.pipeline_category == "short_tiktok" and any("/" in n for n in names):
        raise ValueError("Clip ngắn chỉ nhận nguồn trực tiếp trong 02_video_tho.")
    if obj.pipeline_category == "short_tiktok" and (len(obj.chapters) != 1 or has_b(plan)):
        raise ValueError("Clip ngắn dùng một chương, một giọng A.")
    if not any(t["speaker"] == "A" for c in plan["chapters"] for t in c["narration_blocks"]):
        raise ValueError("Thiếu lời cho giọng chính A.")
    return plan


def has_b(plan):
    return any(t["speaker"] != "A" for c in plan["chapters"] for t in c["narration_blocks"])


def current(root):
    return _read_json_safe(root / "04_workspace/mcp_plans/latest.json", {}).get("plan_id", "")


def prepare(root, data):
    plan = validate(root, data)
    if current(root) != plan["parent_id"]:
        raise ValueError("Đã có phiên bản khác. Đọc lại get_director_plan và đặt parent_id.")
    source = fingerprint(root)
    return {"plan_id": digest([plan, source])[:32], "source": source, "plan": plan}


def save(root, record):
    folder = root / "04_workspace/mcp_plans"
    key = record["plan_id"]
    if prepare(root, record["plan"]) != record:
        raise ValueError("Nguyên liệu hoặc kế hoạch đã thay đổi.")
    _write_json_atomic(folder / (key + ".json"), record)
    _write_json_atomic(folder / "latest.json", {"plan_id": key})
    return {"plan_id": key}


def load(root, key, *, execute=True):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Mã kế hoạch không hợp lệ.")
    obj = _read_json_safe(root / "04_workspace/mcp_plans" / (key + ".json"), {})
    if not obj or digest([obj["plan"], obj["source"]])[:32] != key:
        raise ValueError("Không tìm thấy đúng bản đã duyệt.")
    if execute:
        if fingerprint(root) != obj["source"]:
            raise ValueError("Nguồn, Brief hoặc DNA đã đổi. Duyệt lại Director Plan.")
        return validate(root, obj["plan"])
    return obj


def check_settings(plan, req):
    if req.pipeline_category != plan["pipeline_category"] or req.mute_voice:
        raise ValueError("Kiểm tra loại video và bật giọng đọc trước khi dùng plan.")
    if req.pipeline_category == "long_vlog":
        dual = bool(req.secondary_voice_preset and req.dual_voice_mode == "dialogue")
        if dual != has_b(plan):
            raise ValueError("Lượt thoại B và cấu hình đối thoại hai giọng chưa khớp.")
        speakers = {t["speaker"] for c in plan["chapters"] for t in c["narration_blocks"]}
        if speakers - set("ABCD"[:2 + len(getattr(req, "dialogue_guests", []))]):
            raise ValueError("Director Plan có lượt thoại của khách mời chưa được cấu hình.")
    if req.batch_all_scripts or req.longform_random_mode or req.smoke_test_sec or req.draft_sections or req.narration_review_action == "expand":
        raise ValueError("Plan đã khóa không hỗ trợ cắt nháp hoặc AI viết thêm lời.")


def compile_long(source, timeline, key):
    """Bind approved chapters to actual cuts, preserving intro/trailer and speech windows."""
    main = [s for s in timeline["segments"] if not (s.get("is_overview") or s.get("is_trailer"))]
    groups = [[] for _ in source["chapters"]]
    lookup = {name: i for i, c in enumerate(source["chapters"]) for name in c["clips"]}
    seen = []
    for shot in main:
        path = Path(shot["abs_path"])
        name = next((p for p in lookup if path.as_posix().endswith("/02_video_tho/" + p)), None)
        if name is None:
            raise ValueError("Timeline có clip ngoài bản đã duyệt.")
        if not seen or seen[-1] != name:
            seen.append(name)
        groups[lookup[name]].append(shot)
    if seen != list(lookup):
        raise ValueError("Timeline thiếu clip hoặc sai thứ tự clip đã duyệt.")
    if any(not g for g in groups) or main != [s for group in groups for s in group]:
        raise ValueError("Thiếu cảnh hoặc sai thứ tự chương so với Director Plan.")
    chapters, script = [], []
    for idx, (chapter, group) in enumerate(zip(source["chapters"], groups), 1):
        for j, shot in enumerate(group):
            shot.update(chapter_index=idx, is_chapter_start=j == 0)
        meta = dict(index=idx, start_sec=group[0]["timeline_start"], end_sec=group[-1]["timeline_end"])
        chapters.append(dict(meta, shot_count=len(group), lead_clip=group[0]["abs_path"],
                             lead_duration=group[0]["duration"]))
        turns = chapter["narration_blocks"]
        script.append(dict(meta, title=chapter["title"], narration_blocks=turns,
                           narration=" ".join(t["text"] for t in turns)))
    for evidence in timeline.get("media_intel_summary") or []:
        for ch in chapters:
            if ch["start_sec"] <= evidence.get("timeline_sec",-1) < ch["end_sec"]:
                evidence["chapter_index"] = ch["index"]
                break
    timeline["chapters"] = chapters
    return dict(chapters=script, video_title=source["title"], hook_headline=source["hook"],
                ai_source="mcp_director", director_plan_id=key)
