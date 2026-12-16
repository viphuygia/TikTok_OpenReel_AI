"""Portable settings and voice samples with a read-only media checklist."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


AI_DEFAULTS = "04_workspace/imported_ai_defaults.json"
RECEIPT = "04_workspace/settings_transfer_receipt.json"
MANIFEST = "openreel-transfer.json"
GUIDE = "HUONG_DAN_CHEP_TAY.txt"
SCHEMA = 1
FIRST_TRANSFER_RELEASE = "66368eb67a1ed0c44b0fea5b8c2d86a693f856de"
MAX_BYTES = 512 * 1024 * 1024
MAX_MANIFEST = 8 * 1024 * 1024
MAX_FILES = 4096
CONFIG_FILES = {
    "global_pipeline_defaults.json", "channel_profile.json", "style_dna.json", "phong_cach_kenh.md",
    "global_banned_words.json", "04_workspace/style_ref_hook.jpg", "04_workspace/style_ref_Mid.jpg",
    "03_voice_clone/voice_labels.json",
    "03_voice_clone/voice_personas.json",
}
VOICE_DEFAULTS = {
    "03_voice_clone/giong_mau.wav", "03_voice_clone/noi_dung_giong_mau.txt",
    "03_voice_clone/model/giong_mau.wav", "03_voice_clone/model/noi_dung_giong_mau.txt",
}
AI_FIELDS = {"ai_provider", "ai_provider_fallback", "codex_model", "codex_effort", "agy_model", "agy_effort",
             "gemini_model", "gemini_effort"}
BROWSER_FIELDS = {"openreel_auto_360p", "openreel_autoscan_faces"}
VOICE_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".txt"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}
EMPTY_PROJECT = "du_an_dau_tien"
INSERT_KEYS = {
    "insert_opening", "insert_opening_916", "insert_ending", "insert_ending_916",
    "insert_transition_default", "insert_transition_default_916", "insert_transition_overrides",
}
PROJECT_CONFIG_FILES = ("project.json", "04_workspace/longform_config.json", "04_workspace/brand_brief.json",
                        "04_workspace/longform_chapters.json", "04_workspace/face_privacy/faces.json")


class TransferError(ValueError):
    pass


def _json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _encode(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _relative(name: str) -> bool:
    if not isinstance(name, str) or not name or len(name) > 500:
        return False
    for part in name.split("/"):
        if (not part or part in {".", ".."} or part.endswith((".", " "))
                or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
                or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", part.split(".")[0])):
            return False
    return True


def _allowed_file(name: str) -> bool:
    return _relative(name) and (name in CONFIG_FILES | VOICE_DEFAULTS | {AI_DEFAULTS}
        or (name.startswith("03_voice_clone/voices/") and PurePosixPath(name).suffix.lower() in VOICE_EXTS))


def _within(root: Path, name: str) -> Path:
    if not _relative(name):
        raise TransferError("Gói có đường dẫn file không hợp lệ.")
    path = root / name
    if path.resolve() != path or not path.is_relative_to(root):
        raise TransferError(f"Đường dẫn liên kết cần giữ riêng: {name}")
    return path


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _git(root: Path, *args: str) -> bytes:
    if not (root / ".git").exists():
        return b""
    try:
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=root, stderr=subprocess.DEVNULL, timeout=12)
    except (OSError, subprocess.SubprocessError):
        return b""


def revision(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD").decode("ascii", errors="ignore").strip()


def _compatible_revision(root: Path, source: str, current: str) -> bool:
    if not source or source == current or source == FIRST_TRANSFER_RELEASE:
        return True
    if not isinstance(source, str) or not re.fullmatch(r"[0-9a-f]{40,64}", source):
        return False
    return _git(root, "merge-base", source, current).decode("ascii", errors="ignore").strip() == source


def _voices(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in (root / "03_voice_clone/voices").rglob("*")
            if p.is_file() and _allowed_file(p.relative_to(root).as_posix())}


def clean_install_reasons(root: Path) -> list[str]:
    root = root.resolve()
    if not revision(root):
        return ["Cần bản cài từ GitHub để đối chiếu giọng và tài nguyên đi kèm."]
    reasons = []
    for rel in ("channel_profile.json", "global_pipeline_defaults.json", "style_dna.json", "phong_cach_kenh.md",
                "03_voice_clone/voice_labels.json", "04_workspace/style_ref_hook.jpg", "04_workspace/style_ref_Mid.jpg",
                "resource_profile.json", AI_DEFAULTS, RECEIPT):
        if (root / rel).exists():
            reasons.append(rel)
    for rel in ("pipeline_queue_state.json", "04_workspace/pipeline_queue_state.backup.json",
                "pipeline_job_history.json", "04_workspace/pipeline_job_history.backup.json"):
        if (root / rel).exists():
            reasons.append(rel)
    for project in (root / "projects").iterdir() if (root / "projects").is_dir() else ():
        if not project.is_dir():
            continue
        if project.name != EMPTY_PROJECT or project.is_symlink():
            reasons.append(f"projects/{project.name}")
        elif any(p.is_file() and p.relative_to(project).as_posix() != "project.json" for p in project.rglob("*")):
            reasons.append(f"projects/{EMPTY_PROJECT} đã có dữ liệu")
        else:
            meta = _json(project / "project.json")
            if meta and (meta.get("name") != "Dự án đầu tiên" or meta.get("id") != EMPTY_PROJECT):
                reasons.append(f"projects/{EMPTY_PROJECT}/project.json đã được chỉnh")
    for rel in ("01_video_mau", "02_video_tho", "05_output", "assets/insert_clips"):
        if any(p.is_file() and (p.name != "meta.json" or _json(p)) for p in (root / rel).rglob("*")):
            reasons.append(rel)
    for rel in ("04_workspace/webapp_config.json", "04_workspace/kich_ban.txt", "04_workspace/script_options.json", "04_workspace/edit_plan.json"):
        if (root / rel).exists():
            reasons.append(rel)
    if _json(root / "06_assets_audio/bgm/custom_bgm_meta.json"):
        reasons.append("Kho nhạc đã tải lên")

    stock = {}
    listing = _git(root, "ls-tree", "-rz", "HEAD", "03_voice_clone", "global_banned_words.json")
    for row in listing.decode("utf-8", errors="replace").split("\0"):
        if "\t" not in row:
            continue
        header, rel = row.split("\t", 1)
        if _allowed_file(rel):
            stock[rel] = header.split()[-1]
    # Git's diff notices tracked edits in the shipped voice samples and default word list.
    if _git(root, "diff", "--name-only", "-z", "HEAD", "--", "03_voice_clone/voices",
            "03_voice_clone/model/giong_mau.wav", "03_voice_clone/model/noi_dung_giong_mau.txt",
            "03_voice_clone/giong_mau.wav", "03_voice_clone/noi_dung_giong_mau.txt", "global_banned_words.json"):
        reasons.append("Giọng hoặc từ cấm đi kèm bộ cài đã được chỉnh")
    if _git(root, "diff", "--name-only", "-z", "HEAD", "--", "scripts", "remotion_studio", "hyperframes_studio",
            "requirements.txt", "install.bat", "start_dashboard.bat", "start_server_24_7.bat"):
        reasons.append("Mã app trên máy nhận khác bản cài gốc")
    extra = _voices(root) - set(stock)
    if extra:
        reasons.append(f"Kho giọng có {len(extra)} file ngoài bộ cài")
    return reasons


def inventory(root: Path) -> dict:
    root = root.resolve()
    projects = []
    asset_roles = {}
    projects_dir = root / "projects"
    for project in sorted(projects_dir.iterdir()) if projects_dir.is_dir() else ():
        if not project.is_dir() or project.is_symlink() or not _relative(project.name):
            continue
        meta = _json(project / "project.json")
        cfg = _json(project / "04_workspace/longform_config.json")
        raw = [{"name": p.relative_to(project / "02_video_tho").as_posix(), "bytes": p.stat().st_size}
               for p in sorted((project / "02_video_tho").rglob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXTS
               and p.resolve().is_relative_to(project)]
        refs = {}
        for field in sorted(INSERT_KEYS):
            value = cfg.get(field)
            options = value.values() if isinstance(value, dict) else (value,)
            names = sorted({n for n in options if isinstance(n, str) and _relative(n) and "/" not in n and n != "__none__"})
            if names:
                refs[field] = names
            for n in names:
                asset_roles.setdefault(f"assets/insert_clips/{n}", set()).add(project.name)
        bgm = cfg.get("bgm_track")
        if isinstance(bgm, str) and _relative(bgm) and "/" not in bgm and PurePosixPath(bgm).suffix:
            asset_roles.setdefault(f"06_assets_audio/bgm/{bgm}", set()).add(project.name)
        projects.append({"id": project.name, "name": str(meta.get("name") or project.name), "raw": raw,
                         "series": str(cfg.get("series_name") or ""), "episode": str(cfg.get("series_ep_index") or ""),
                         "episode_total": str(cfg.get("series_ep_total") or ""),
                         "next_project": str(cfg.get("trailer_next_project_id") or ""),
                         "trailer_enabled": bool(cfg.get("trailer_enabled")), "inserts": refs,
                         "transitions": {k: v for k, v in (cfg.get("insert_transition_overrides") or {}).items()
                                         if isinstance(v, str) and "insert_transition_overrides" in refs}
                             if isinstance(cfg.get("insert_transition_overrides"), dict) else {},
                         "config": [rel for rel in PROJECT_CONFIG_FILES if (project / rel).is_file()],
                         "voices": [str(cfg[k]) for k in ("voice_preset", "secondary_voice_preset") if cfg.get(k)],
                         "bgm": bgm if isinstance(bgm, str) else ""})
    defaults = _json(root / "global_pipeline_defaults.json")
    default_bgm = defaults.get("bgm_track")
    if isinstance(default_bgm, str) and _relative(default_bgm) and "/" not in default_bgm and PurePosixPath(default_bgm).suffix:
        asset_roles.setdefault(f"06_assets_audio/bgm/{default_bgm}", set())
    for key, name in defaults.items():
        if key in INSERT_KEYS and isinstance(name, str) and _relative(name) and "/" not in name and name != "__none__":
            asset_roles.setdefault(f"assets/insert_clips/{name}", set())
    insert_meta = _json(root / "assets/insert_clips/meta.json")
    assets = []
    for rel in ("assets/insert_clips", "assets/stickers", "06_assets_audio/bgm"):
        folder = root / rel
        if folder.is_dir():
            for p in folder.iterdir():
                if not p.is_file() or p.is_symlink():
                    continue
                name = p.relative_to(root).as_posix()
                if _relative(name) and (rel in ("assets/insert_clips", "assets/stickers") or name == "06_assets_audio/bgm/custom_bgm_meta.json"):
                    if p.name == "meta.json" and not insert_meta:
                        continue
                    asset_roles.setdefault(name, set())
    for git_args in (("ls-files", "--others", "--exclude-standard", "-z"), ("diff", "--name-only", "-z", "HEAD", "--")):
        for name in _git(root, *git_args, "06_assets_audio").decode("utf-8", errors="replace").split("\0"):
            if _relative(name) and PurePosixPath(name).suffix.lower() in {".wav", ".mp3", ".m4a", ".aac", ".flac"}:
                asset_roles.setdefault(name, set())
    for file in _json(root / "06_assets_audio/bgm/custom_bgm_meta.json"):
        if _relative(file) and "/" not in file and PurePosixPath(file).suffix:
            asset_roles.setdefault(f"06_assets_audio/bgm/{file}", set())
    for name, users in sorted(asset_roles.items()):
        path = root / name
        record = insert_meta.get(path.name) if name.startswith("assets/insert_clips/") else None
        record = record if isinstance(record, dict) else {}
        size = path.stat().st_size if path.is_file() and path.resolve().is_relative_to(root) else None
        assets.append({"path": name, "bytes": size, "projects": sorted(users),
                       "role": str(record.get("role") or ""), "aspect": str(record.get("aspect_ratio") or ""),
                       "pair": str(record.get("paired_filename") or ""), "label": str(record.get("label") or "")})
    return {"projects": projects, "assets": assets}


def _guide(manual: dict) -> bytes:
    lines = ["HƯỚNG DẪN CHÉP TAY", "", "1. Cài app sạch trên máy B rồi nhập gói ZIP.",
             "2. Chép cả các thư mục project dưới đây vào projects/ trên máy B, giữ nguyên tên thư mục.",
             "   Giữ cả 04_workspace để mang theo brief, kịch bản, thứ tự clip và vùng che.",
             "   Nếu muốn giữ API key riêng cho từng máy, bỏ qua 04_workspace/webapp_config.json khi chép project.",
             "   Máy B đã có lựa chọn AI mặc định từ gói. Đăng nhập hoặc nhập khóa trên máy B nếu cần.",
             "3. Chép các file liệt kê vào cùng đường dẫn dưới thư mục app. Mở bộ chuyển máy và bấm Kiểm tra lại.", ""]
    for project in manual["projects"]:
        size_mb = sum(raw["bytes"] for raw in project["raw"]) / 1024**2
        lines.append(f"projects/{project['id']}/ · {project['name']} · {len(project['raw'])} video thô · {size_mb:.1f} MB")
        if project["series"]:
            lines.append(f"  Series {project['series']} · Tập {project['episode']}/{project['episode_total']}")
        if project["trailer_enabled"] and project["next_project"]:
            lines.append(f"  Project nguồn trailer: {project['next_project']}")
        for role, assets in project["inserts"].items():
            lines.append(f"  {role} · {', '.join(assets)}")
        for chapter, clip in project.get("transitions", {}).items():
            lines.append(f"  Chuyển cảnh chương {chapter} · {clip}")
        if project["voices"]:
            lines.append("  Giọng · " + ", ".join(project["voices"]))
        if project["bgm"]:
            lines.append(f"  Nhạc · {project['bgm']}")
    lines.extend(["", "FILE TÀI NGUYÊN THAM CHIẾU"])
    for item in manual["assets"]:
        details = [item.get(key) for key in ("label", "role", "aspect", "pair") if item.get(key)]
        if item["bytes"] is None:
            details.append("Thiếu trên máy nguồn")
        if item["projects"]:
            details.append("Dùng trong " + ", ".join(item["projects"]))
        lines.append(" · ".join([item["path"], *details]))
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def create_archive(root: Path, output: Path, ai: dict, browser: dict, defaults: dict) -> None:
    root = root.resolve()
    names = CONFIG_FILES | VOICE_DEFAULTS | _voices(root)
    files = {}
    total = 0
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for rel in sorted(names | {AI_DEFAULTS}):
            path = _within(root, rel)
            if rel == AI_DEFAULTS:
                data = _encode({k: v for k, v in ai.items() if k in AI_FIELDS and type(v) in (str, bool)})
            elif rel == "global_pipeline_defaults.json" and (defaults or path.is_file()):
                data = _encode(defaults)
            elif path.is_file():
                if path.stat().st_size > MAX_BYTES - total:
                    raise TransferError("Giọng và cấu hình vượt quá giới hạn 512 MB.")
                data = path.read_bytes()
            else:
                continue
            total += len(data)
            if total > MAX_BYTES or len(files) >= MAX_FILES:
                raise TransferError("Gói vượt quá giới hạn dung lượng hoặc số file.")
            files[rel] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            archive.writestr(f"payload/{rel}", data)
        manual = inventory(root)
        for item in manual["assets"]:
            if item["bytes"] is not None:
                item["sha256"] = _sha(root / item["path"])
        manifest = _encode({"schema": SCHEMA, "revision": revision(root), "files": files, "manual": manual,
                            "browser": {k: v for k, v in browser.items() if k in BROWSER_FIELDS and type(v) is bool}})
        if len(manifest) > MAX_MANIFEST:
            raise TransferError("Danh sách project vượt quá giới hạn của gói.")
        archive.writestr(MANIFEST, manifest)
        archive.writestr(GUIDE, _guide(manual))


def _validate_manual(manual) -> None:
    if not isinstance(manual, dict) or not isinstance(manual.get("projects"), list) or not isinstance(manual.get("assets"), list):
        raise TransferError("Gói thiếu danh sách chép tay.")
    if len(manual["projects"]) > MAX_FILES or len(manual["assets"]) > MAX_FILES:
        raise TransferError("Danh sách chép tay quá lớn.")
    for project in manual["projects"]:
        if (not isinstance(project, dict) or not _relative(project.get("id")) or "/" in project["id"]
                or not isinstance(project.get("raw"), list)):
            raise TransferError("Danh sách project trong gói không hợp lệ.")
        for raw in project["raw"]:
            if (not isinstance(raw, dict) or not _relative(raw.get("name")) or type(raw.get("bytes")) is not int
                    or raw["bytes"] < 0):
                raise TransferError("Danh sách video thô trong gói không hợp lệ.")
        if not isinstance(project.get("config", []), list) or any(name not in PROJECT_CONFIG_FILES for name in project.get("config", [])):
            raise TransferError("Danh sách cấu hình project trong gói không hợp lệ.")
    for asset in manual["assets"]:
        if (not isinstance(asset, dict) or not _relative(asset.get("path"))
                or not asset["path"].startswith(("assets/insert_clips/", "06_assets_audio/"))
                or (asset.get("bytes") is not None and (type(asset["bytes"]) is not int or asset["bytes"] < 0))):
            raise TransferError("Danh sách tài nguyên trong gói không hợp lệ.")


def read_archive(archive: ZipFile) -> dict:
    entries = archive.infolist()
    by_name = {i.filename: i for i in entries}
    if (len(entries) > MAX_FILES + 2 or len({i.filename.casefold() for i in entries}) != len(entries)
            or MANIFEST not in by_name or by_name[MANIFEST].file_size > MAX_MANIFEST):
        raise TransferError("Gói ZIP thiếu thông tin hoặc có file trùng tên.")
    manifest = json.loads(archive.read(MANIFEST))
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA or not isinstance(manifest.get("files"), dict):
        raise TransferError("Phiên bản gói không tương thích.")
    _validate_manual(manifest.get("manual"))
    files = manifest["files"]
    if not files or set(by_name) - {MANIFEST, GUIDE} != {f"payload/{rel}" for rel in files}:
        raise TransferError("Các file trong ZIP không khớp danh mục.")
    if sum(i.file_size for i in entries) > MAX_BYTES + MAX_MANIFEST * 2:
        raise TransferError("Gói vượt quá giới hạn dung lượng.")
    for rel, expected in files.items():
        info = by_name[f"payload/{rel}"]
        if (not _allowed_file(rel) or not isinstance(expected, dict) or type(expected.get("bytes")) is not int
                or info.file_size != expected["bytes"] or not re.fullmatch(r"[0-9a-f]{64}", str(expected.get("sha256") or ""))):
            raise TransferError("Gói chứa file ngoài phạm vi cấu hình và giọng đọc.")
        kind = (info.external_attr >> 16) & 0o170000
        if info.is_dir() or kind not in (0, 0o100000) or info.flag_bits & 1:
            raise TransferError("Gói chứa file liên kết hoặc yêu cầu mật khẩu.")
    browser = manifest.get("browser")
    manifest["browser"] = {k: v for k, v in browser.items() if k in BROWSER_FIELDS and type(v) is bool} if isinstance(browser, dict) else {}
    return manifest


def preview_import(root: Path, archive: ZipFile) -> dict:
    manifest = read_archive(archive)
    reasons = clean_install_reasons(root)
    source = manifest.get("revision")
    current = revision(root)
    compatible = _compatible_revision(root, source, current)
    if not compatible:
        reasons.append(f"Bản cài cần phiên bản tương thích với gói ({str(source)[:12]}).")
    files = manifest["files"]
    return {"reasons": reasons, "can_import": not reasons, "can_reset": bool(reasons and current and compatible), "revision": source,
            "voice_count": sum(PurePosixPath(name).suffix.lower() in VOICE_EXTS - {".txt"}
                               for name in files if name.startswith("03_voice_clone/voices/")),
            "has_default_voice": "03_voice_clone/model/giong_mau.wav" in files,
            "config_count": sum(name in CONFIG_FILES | {AI_DEFAULTS} for name in files),
            "manual": manual_overview(manifest["manual"]), "browser": manifest["browser"]}


def manual_overview(manual: dict) -> dict:
    return {"projects": [{**{k: v for k, v in project.items() if k != "raw"},
                           "raw_count": len(project["raw"]), "bytes": sum(f["bytes"] for f in project["raw"])}
                          for project in manual["projects"]], "assets": manual["assets"]}


def _stage_payload(archive: ZipFile, manifest: dict, stage: Path) -> None:
    for rel, item in manifest["files"].items():
        path = stage / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(f"payload/{rel}") as stream, path.open("wb") as out:
            shutil.copyfileobj(stream, out, length=1024 * 1024)
        if path.stat().st_size != item["bytes"] or _sha(path) != item["sha256"]:
            raise TransferError(f"File trong gói bị sai dữ liệu: {rel}")
        if path.suffix == ".json":
            try:
                value = json.loads(path.read_text(encoding="utf-8-sig"))
            except ValueError as exc:
                raise TransferError(f"Cấu hình lỗi: {rel}") from exc
            if not isinstance(value, (dict, list)):
                raise TransferError(f"Cấu hình lỗi: {rel}")
            if rel == AI_DEFAULTS:
                if not isinstance(value, dict):
                    raise TransferError("Cấu hình AI không hợp lệ.")
                path.write_bytes(_encode({k: v for k, v in value.items() if k in AI_FIELDS and type(v) in (str, bool)}))


def import_archive(root: Path, archive: ZipFile) -> dict:
    root = root.resolve()
    summary = preview_import(root, archive)
    if not summary["can_import"]:
        raise TransferError("App nhận chưa sạch hoặc khác phiên bản. " + " · ".join(summary["reasons"][:8]))
    manifest = read_archive(archive)
    with tempfile.TemporaryDirectory(prefix=".openreel-import-", dir=root) as temp:
        base = Path(temp)
        stage = base / "new"
        _stage_payload(archive, manifest, stage)
        receipt = stage / RECEIPT
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_bytes(_encode({"manual": manifest["manual"], "browser": manifest["browser"]}))
        reasons = clean_install_reasons(root)
        if reasons:
            raise TransferError("Dữ liệu máy nhận đã thay đổi. " + " · ".join(reasons[:8]))

        # Prepare backups before applying any change, and keep the receipt as the last commit marker.
        operations = []
        for rel in [*manifest["files"], RECEIPT]:
            target = _within(root, rel)
            backup = base / "old" / rel if target.is_file() else None
            if target.exists() and backup is None:
                raise TransferError(f"Không thể ghi vào: {rel}")
            if backup:
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
            operations.append((stage / rel, target, backup))
        written = []
        created = []
        try:
            for src, target, backup in operations:
                for directory in reversed(target.relative_to(root).parents):
                    dest = root / directory
                    if not dest.exists():
                        dest.mkdir()
                        created.append(dest)
                os.replace(src, target)
                written.append((target, backup))
        except OSError:
            for target, backup in reversed(written):
                if backup:
                    os.replace(backup, target)
                else:
                    target.unlink(missing_ok=True)
            for directory in reversed(created):
                directory.rmdir()
            raise
    return summary


def manual_status(root: Path) -> dict:
    receipt = _json(root / RECEIPT)
    if not receipt:
        return {"imported": False, "projects": [], "assets": []}
    manual = receipt["manual"]
    _validate_manual(manual)
    root = root.resolve()
    projects = []
    for project in manual["projects"]:
        folder = _within(root, f"projects/{project['id']}")
        missing, different = [], []
        for raw in project["raw"]:
            path = _within(root, f"projects/{project['id']}/02_video_tho/{raw['name']}")
            if not path.is_file():
                missing.append(raw["name"])
            elif path.stat().st_size != raw["bytes"]:
                different.append(raw["name"])
        if not (folder / "project.json").is_file() or not (folder / "04_workspace").is_dir():
            missing.append("project.json hoặc 04_workspace")
        for rel in project.get("config", []):
            if not (folder / rel).is_file():
                missing.append(rel)
        if project.get("trailer_enabled") and project.get("next_project"):
            next_id = project["next_project"]
            if _relative(next_id) and "/" not in next_id:
                next_raw = _within(root, f"projects/{next_id}/02_video_tho")
                if not any(p.is_file() and p.suffix.lower() in VIDEO_EXTS for p in next_raw.rglob("*")):
                    missing.append(f"Nguồn trailer · {next_id}")
        projects.append({**project, "missing": missing, "different": different,
                         "status": "different" if different else "missing" if missing else "present"})
    assets = []
    for item in manual["assets"]:
        path = _within(root, item["path"])
        status = "missing"
        if path.is_file():
            if item.get("sha256") is None:
                status = "unverified"
            elif path.stat().st_size == item["bytes"] and _sha(path) == item["sha256"]:
                status = "present"
            else:
                status = "different"
        assets.append({**item, "status": status})
    for project in projects:
        project["raw_count"] = len(project.pop("raw"))
    return {"imported": True, "projects": projects, "assets": assets}
