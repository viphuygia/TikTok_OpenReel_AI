from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import requests

import project_manager
import style_dna

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}


def _default_projects_root() -> Path:
    return project_manager.PROJECTS_DIR


def _default_repo_root() -> Path:
    return project_manager.ROOT_DIR


def resolve_safe_project_dir(project_id: str, projects_root: Path | None = None) -> Path:
    """Resolve and validate that project_id stays strictly inside projects_root."""
    pid = str(project_id or "").strip()
    if not pid or pid in (".", "..", "default") or pid.startswith("."):
        raise ValueError("Mã project không hợp lệ.")
    if any(sep in pid for sep in ("/", "\\", ":")) or os.path.isabs(pid):
        raise ValueError("Mã project không được chứa đường dẫn hoặc ký tự phân tách.")

    root = Path(projects_root or _default_projects_root()).resolve()
    candidate = (root / pid).resolve()
    try:
        is_rel = candidate.is_relative_to(root)
    except AttributeError:
        is_rel = str(candidate).lower().startswith(str(root).lower() + os.sep)
    if not is_rel or candidate == root:
        raise ValueError("Đường dẫn project vượt ngoài phạm vi cho phép.")
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError(f"Không tìm thấy project `{pid}`.")
    return candidate


def _read_json_safe(path: Path, default: Any = None) -> Any:
    if not path.exists() or not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _count_media_files(directory: Path) -> int:
    if not directory.exists() or not directory.is_dir():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS)


class ProjectService:
    """Read-only project discovery and brief/style context service."""

    def __init__(self, projects_root: Path | None = None, repo_root: Path | None = None) -> None:
        self.projects_root = Path(projects_root) if projects_root else _default_projects_root()
        self.repo_root = Path(repo_root) if repo_root else _default_repo_root()

    def list_projects(self, *, limit: int = 50, filter_type: str | None = None) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if self.projects_root.exists():
            dirs = [
                d
                for d in sorted(self.projects_root.iterdir(), key=lambda p: p.name.lower())
                if d.is_dir() and not d.name.startswith(".") and d.name != "default"
            ]
            for d in dirs:
                meta = _read_json_safe(d / "project.json", {}) or {}
                brief = _read_json_safe(d / "04_workspace" / "brand_brief.json", {}) or {}
                clip_count = _count_media_files(d / "02_video_tho")
                output_count = _count_media_files(d / "05_output")
                proj_type = str(meta.get("type") or ("longform" if brief.get("is_longform") else "short")).strip().lower()
                if filter_type and proj_type != str(filter_type).strip().lower():
                    continue
                items.append(
                    {
                        "id": d.name,
                        "name": str(meta.get("name") or d.name),
                        "type": proj_type,
                        "clip_count": clip_count,
                        "output_count": output_count,
                        "has_brief": bool(brief),
                        "series_id": str(brief.get("series_id") or meta.get("series_id") or ""),
                    }
                )
                if len(items) >= max(1, int(limit or 50)):
                    break
        return {"schema_version": "1.0", "projects": items}

    def get_project_brief(self, project_id: str) -> dict[str, Any]:
        proj_dir = resolve_safe_project_dir(project_id, self.projects_root)
        meta = _read_json_safe(proj_dir / "project.json", {}) or {}
        brief = _read_json_safe(proj_dir / "04_workspace" / "brand_brief.json", {}) or {}
        dna = _read_json_safe(self.repo_root / "style_dna.json")
        if dna is None:
            try:
                dna = style_dna.load_style_dna()
            except Exception:
                dna = {}
        banned = style_dna.get_effective_banned_words(brief)
        return {
            "schema_version": "1.0",
            "project_id": proj_dir.name,
            "name": str(meta.get("name") or proj_dir.name),
            "brief": brief,
            "style_dna_summary": {
                "present": bool(dna),
                "keys": sorted(dna.keys())[:20] if isinstance(dna, dict) else [],
            },
            "series": {
                "series_id": str(brief.get("series_id") or meta.get("series_id") or ""),
                "series_name": str(brief.get("series_name") or meta.get("series_name") or ""),
                "episode": brief.get("series_episode") or meta.get("series_episode"),
            },
            "banned_words_count": len(banned),
        }


class MediaIntelService:
    """Read-only view over cached media intelligence (zero GPU/VRAM contention)."""

    def __init__(self, projects_root: Path | None = None) -> None:
        self.projects_root = Path(projects_root) if projects_root else _default_projects_root()

    def get_media_overview(self, project_id: str, *, include_trash: bool = False) -> dict[str, Any]:
        proj_dir = resolve_safe_project_dir(project_id, self.projects_root)
        cache_path = proj_dir / "04_workspace" / "_media_intel_cache.json"
        raw = _read_json_safe(cache_path, {})
        clips_map = raw.get("clips") if isinstance(raw, dict) and isinstance(raw.get("clips"), dict) else {}

        scenes: list[dict[str, Any]] = []
        import source_audio as sa
        rules = sa.clip_rules(proj_dir)
        for cache_key, entry in clips_map.items():
            rule = sa.cache_rule(proj_dir, rules, cache_key)
            if rule.get("exclude"):
                continue
            if isinstance(entry, dict):
                entry = sa.filter_intel(entry, rule)
            if not isinstance(entry, dict):
                continue
            is_trash = bool(entry.get("is_trash"))
            if is_trash and not include_trash:
                continue
            scene: dict[str, Any] = {
                "cache_key": str(cache_key),
                "clip_name": str(entry.get("clip_name") or str(cache_key).split("|", 1)[0]),
                "duration_sec": float(entry.get("duration_sec") or 0.0),
                "sharpness": entry.get("sharpness"),
                "brightness": entry.get("brightness"),
                "is_trash": is_trash,
                "has_audio": bool(entry.get("has_audio")),
                "speech_sec": float(entry.get("speech_sec") or 0.0),
                "speech_segments": list(entry.get("speech_segments") or []),
            }
            if "foreground_v2" in entry:
                scene["foreground_v2"] = entry["foreground_v2"]
            if "audio_profile_v1" in entry:
                scene["audio_profile_v1"] = entry["audio_profile_v1"]
            scenes.append(scene)

        return {
            "schema_version": "1.0",
            "project_id": proj_dir.name,
            "cache_hit": bool(clips_map),
            "clip_count": len(scenes),
            "scenes": scenes,
        }

    def build_scene_inspection(
        self,
        project_id: str,
        clip_name: str,
        *,
        out_dir: Path | None = None,
        timestamps=None,
        sample_fractions: tuple[float, ...] = (0.1, 0.3, 0.5, 0.7, 0.9),
    ) -> dict[str, Any]:
        proj_dir = resolve_safe_project_dir(project_id, self.projects_root)
        cname = str(clip_name or "").strip()
        if not cname or cname in (".", "..") or any(sep in cname for sep in ("/", "\\", ":")):
            raise ValueError("Tên clip không hợp lệ.")
        raw_dir = (proj_dir / "02_video_tho").resolve()
        clip_path = (raw_dir / cname).resolve()
        try:
            in_raw = clip_path.is_relative_to(raw_dir)
        except AttributeError:
            in_raw = str(clip_path).lower().startswith(str(raw_dir).lower() + os.sep)
        if not in_raw or not clip_path.is_file():
            raise ValueError(f"Không tìm thấy clip `{cname}` trong 02_video_tho.")

        import source_audio as sa
        if sa.rule_for(sa.clip_rules(proj_dir), clip_path).get("exclude"):
            raise ValueError("Clip đã loại khỏi vlog.")
        duration_sec = 0.0
        overview = self.get_media_overview(project_id, include_trash=True)
        stat = clip_path.stat()
        expected = f"{cname}|{stat.st_size}|{stat.st_mtime_ns}"
        for sc in overview["scenes"]:
            if "|" in sc["cache_key"] and sc["cache_key"] != expected:
                continue
            if sc["clip_name"] == cname and sc["duration_sec"] > 0:
                duration_sec = sc["duration_sec"]
                break

        target_dir = Path(out_dir) if out_dir else (proj_dir / "04_workspace" / "frames" / "inspect")
        result = inspection(clip_path, target_dir, timestamps or [], sample_fractions, duration_sec)
        return {"schema_version":"1.0", "project_id":proj_dir.name, "clip_name":cname,
                "image_path":str(result["path"]), "frames":result["frames"]}


def inspection(path, folder, times, fractions, duration):
    import longform_vlog as lf
    if not duration:
        duration = lf._probe_video_meta(lf.find_binary("ffprobe"), path)["duration_sec"]
    if not isinstance(times,list) or len(times)>5 or any(type(t) not in (int,float) or not 0<=t<duration for t in times):
        raise ValueError("Chọn tối đa 5 mốc giây nằm trong clip.")
    if times:
        fractions = tuple(t/duration for t in times)
    st = path.stat()
    token = hashlib.sha256(str((path,st.st_size,st.st_mtime_ns,fractions,duration)).encode()).hexdigest()[:28]
    out = folder / (token+".jpg")
    meta = out.with_suffix(".json")
    cached = _read_json_safe(meta, {})
    if cached.get("frames") and out.is_file():
        return {"path":out,"frames":cached["frames"]}
    tmp = out.with_name(f"{token}.{time.time_ns()}.jpg")
    result = lf.build_scene_inspection_sheet(path, duration_sec=duration, out_path=tmp, sample_fractions=fractions)
    if not result:
        raise ValueError("Không trích được ảnh.")
    tmp.replace(out)
    _write_json_atomic(meta, {"frames":result["frames"]})
    return {"path":out,"frames":result["frames"]}


class DirectorPlanService:
    """Validates and stores project-scoped Director Plans with idempotency and backup."""

    def __init__(self, projects_root: Path | None = None) -> None:
        self.projects_root = Path(projects_root) if projects_root else _default_projects_root()

    def validate_director_plan(self, project_id: str, plan: dict[str, Any]) -> dict[str, Any]:
        proj_dir = resolve_safe_project_dir(project_id, self.projects_root)
        errors: list[str] = []
        warnings: list[str] = []

        if not isinstance(plan, dict):
            return {"valid": False, "errors": ["DirectorPlan phải là JSON object."], "warnings": [], "sanitized_preview": {}}

        chapters = plan.get("chapters")
        scenes = plan.get("scenes")
        if not isinstance(chapters, list) and not isinstance(scenes, list):
            errors.append("DirectorPlan phải có danh sách `chapters` hoặc `scenes`.")
        elif isinstance(chapters, list) and not chapters and (not isinstance(scenes, list) or not scenes):
            errors.append("Danh sách `chapters`/`scenes` không được rỗng.")
        elif isinstance(scenes, list) and not scenes and not isinstance(chapters, list):
            errors.append("Danh sách `scenes` không được rỗng.")

        brief = _read_json_safe(proj_dir / "04_workspace" / "brand_brief.json", {}) or {}
        banned = style_dna.get_effective_banned_words(brief)
        raw_dir = proj_dir / "02_video_tho"
        available_clips: set[str] = set()
        if raw_dir.exists():
            for p in raw_dir.rglob("*"):
                if p.is_file():
                    available_clips.add(p.name)
                    available_clips.add(p.relative_to(raw_dir).as_posix())

        def _check_text(label: str, text: Any) -> str:
            raw_s = str(text or "").strip()
            if not raw_s:
                return ""
            cleaned = style_dna.sanitize_banned_text(raw_s, banned_words=banned, brief=brief)
            if cleaned != raw_s:
                warnings.append(f"Phát hiện từ cấm kỵ trong {label}; đã lọc mẫu an toàn.")
            return cleaned

        sanitized_title = _check_text("title", plan.get("title") or plan.get("vlog_title"))
        sanitized_hook = _check_text("hook", plan.get("hook"))

        items = (chapters if isinstance(chapters, list) and chapters else scenes) or []
        sanitized_items: list[dict[str, Any]] = []
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                errors.append(f"Phần tử #{idx} phải là object.")
                continue
            clip_ref = str(item.get("clip") or item.get("clip_name") or "").strip()
            if clip_ref and available_clips and clip_ref not in available_clips:
                errors.append(f"Phần tử #{idx} tham chiếu clip không tồn tại trong 02_video_tho: `{clip_ref}`.")
            sanitized_items.append(
                {
                    "index": idx,
                    "title": _check_text(f"item[{idx}].title", item.get("title")),
                    "narration": _check_text(f"item[{idx}].narration", item.get("narration") or item.get("text")),
                    "clip_name": clip_ref,
                }
            )

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "sanitized_preview": {
                "title": sanitized_title,
                "hook": sanitized_hook,
                "items": sanitized_items,
            },
        }

    def save_director_plan(self, project_id: str, plan: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        proj_dir = resolve_safe_project_dir(project_id, self.projects_root)
        idem = str(idempotency_key or "").strip()
        if not idem:
            raise ValueError("Bắt buộc truyền `idempotency_key` khi lưu DirectorPlan.")

        ws = proj_dir / "04_workspace"
        idem_file = ws / "_director_plan_idempotency.json"
        idem_map = _read_json_safe(idem_file, {}) or {}
        if idem in idem_map and isinstance(idem_map[idem], dict):
            return {**idem_map[idem], "replayed": True}

        validation = self.validate_director_plan(project_id, plan)
        if not validation["valid"]:
            raise ValueError("; ".join(validation["errors"]))

        target = ws / "mcp_director_plan.json"
        if target.exists():
            backup = ws / "mcp_director_plan.prev.json"
            backup.write_bytes(target.read_bytes())

        payload_bytes = json.dumps(plan, ensure_ascii=False, sort_keys=True).encode("utf-8")
        plan_id = hashlib.sha256(payload_bytes).hexdigest()[:12]
        wrapped = {
            "schema_version": str(plan.get("schema_version") or "1.0"),
            "plan_id": plan_id,
            "saved_at": int(time.time()),
            "plan": plan,
        }
        _write_json_atomic(target, wrapped)

        record = {
            "saved": True,
            "replayed": False,
            "plan_id": plan_id,
            "plan_version": wrapped["schema_version"],
            "path_rel": "04_workspace/mcp_director_plan.json",
            "warnings": validation["warnings"],
        }
        idem_map[idem] = record
        _write_json_atomic(idem_file, idem_map)
        return record


class StyleService:
    """Exposes app capabilities, vibes, and style metadata without coupling to UI HTML."""

    def __init__(self, repo_root: Path | None = None) -> None:
        self.repo_root = Path(repo_root) if repo_root else _default_repo_root()

    def list_capabilities(self) -> dict[str, Any]:
        dna = _read_json_safe(self.repo_root / "style_dna.json", {}) or {}
        banned_file = _read_json_safe(self.repo_root / "global_banned_words.json", {})
        if isinstance(banned_file, dict) and isinstance(banned_file.get("words"), list):
            banned_count = len(banned_file["words"])
        elif isinstance(banned_file, list):
            banned_count = len(banned_file)
        else:
            banned_count = len(style_dna.DEFAULT_GLOBAL_BANNED_WORDS)

        return {
            "schema_version": "1.0",
            "modes": ["short", "longform"],
            "aspect_ratios": ["16:9", "9:16"],
            "style_dna_present": bool(dna),
            "global_banned_words_count": banned_count,
            "features": [
                "media_intel_cache",
                "director_plan_v1",
                "narration_alignment",
                "audio_auto_duck",
                "face_plate_privacy",
                "series_identity_lock",
            ],
        }


class ProductionJobService:
    """Thin HTTP client delegating queue writes/status reads to the live webapp process."""

    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)

    def get_pipeline_status(self) -> dict[str, Any]:
        resp = requests.get(f"{self.base_url}/api/pipeline/status", timeout=self.timeout)
        resp.raise_for_status()
        return dict(resp.json())

    def enqueue_one_click(self, payload: dict[str, Any]) -> dict[str, Any]:
        resp = requests.post(
            f"{self.base_url}/api/pipeline/run-all",
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return dict(resp.json())
