"""Make an independent OpenReel checkout clean by moving its data into a recovery folder."""

from __future__ import annotations

from datetime import datetime
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import uuid

from . import settings_transfer as transfer


RESET_PHRASE = "DAT LAI"
VOICE_DIR = "03_voice_clone/voices"
STOCK_FILES = transfer.VOICE_DEFAULTS | {"global_banned_words.json"}
DATA_PATHS = {
    "projects", "01_video_mau", "02_video_tho", "04_workspace", "05_output", "assets/insert_clips",
    VOICE_DIR, "03_voice_clone/voice_labels.json", "channel_profile.json", "style_dna.json",
    "phong_cach_kenh.md", "global_pipeline_defaults.json", "active_project.json", "config.json",
    "resource_profile.json", "pipeline_queue_state.json", "pipeline_job_history.json",
    "06_assets_audio/bgm/custom_bgm_meta.json",
} | STOCK_FILES


def _stock_files(root: Path) -> dict[str, str]:
    stock = {}
    listing = transfer._git(root, "ls-tree", "-rz", "HEAD", VOICE_DIR, *sorted(STOCK_FILES))
    for entry in listing.decode("utf-8", errors="strict").split("\0"):
        if "\t" not in entry:
            continue
        header, name = entry.split("\t", 1)
        mode, kind, blob = header.split()
        if kind != "blob" or mode not in ("100644", "100755") or not transfer._allowed_file(name):
            raise transfer.TransferError("Kho giọng đi kèm có file liên kết hoặc file ngoài phạm vi đặt lại.")
        stock[name] = blob
    if not {"03_voice_clone/model/giong_mau.wav", "global_banned_words.json"} <= stock.keys():
        raise transfer.TransferError("Chưa đọc được giọng và từ cấm gốc trong bản cài GitHub.")
    return stock


def _entry_stamp(path: Path, name: str, digest) -> tuple[int, int]:
    details = path.lstat()
    windows_flags = getattr(details, "st_file_attributes", 0)
    if stat.S_ISLNK(details.st_mode) or windows_flags & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise transfer.TransferError(f"Có thư mục hoặc file liên kết cần xử lý riêng: {name}")
    digest.update(transfer._encode([name, details.st_size if stat.S_ISREG(details.st_mode) else 0, details.st_mtime_ns]))
    if stat.S_ISREG(details.st_mode):
        return 1, details.st_size
    if not stat.S_ISDIR(details.st_mode):
        raise transfer.TransferError(f"Không thể chuyển mục này: {name}")
    count = size = 0
    for child in sorted(path.iterdir()):
        child_count, child_size = _entry_stamp(child, f"{name}/{child.name}", digest)
        count += child_count
        size += child_size
    return count, size


def _custom_bgm_paths(root: Path) -> set[str]:
    rel = "06_assets_audio/bgm"
    folder = transfer._within(root, rel)
    catalog = transfer._json(folder / "custom_bgm_meta.json")
    names = {p.name for p in folder.glob("custom_*") if p.is_file()}
    names.update(name for name in catalog if transfer._relative(name) and "/" not in name)
    return {f"{rel}/{name}" for name in names}


def _backup_root(root: Path) -> Path:
    return root.parent / f"{root.name}-sao-luu-dat-lai"


def reset_receipt(root: Path, token: str) -> dict:
    backups = _backup_root(root.resolve())
    if backups.resolve() == backups and backups.is_dir():
        for folder in sorted(backups.iterdir(), reverse=True):
            if not folder.is_dir() or folder.resolve() != folder:
                continue
            manifest_file = folder / "DANH_SACH_DU_LIEU.json"
            if manifest_file.resolve() != manifest_file:
                continue
            manifest = transfer._json(manifest_file)
            if manifest.get("token") == token:
                return {"status": manifest.get("status"), "backup": str(folder)}
    return {"status": "unknown"}


def reset_plan(root: Path) -> dict:
    root = root.resolve()
    revision = transfer.revision(root)
    if not revision:
        raise transfer.TransferError("Cần bản cài độc lập từ GitHub để khôi phục dữ liệu mặc định.")
    if "Mã app trên máy nhận khác bản cài gốc" in transfer.clean_install_reasons(root):
        raise transfer.TransferError("Mã app đang được chỉnh. Dùng một bản cài sạch ở thư mục khác hoặc đồng bộ mã trước khi đặt lại.")
    stock = _stock_files(root)
    scope = DATA_PATHS | _custom_bgm_paths(root)
    kept = []
    digest = hashlib.sha256(revision.encode("ascii"))
    for name in sorted(scope):
        item = transfer._within(root, name)
        if not item.exists():
            continue
        count, size = _entry_stamp(item, name, digest)
        kept.append({"path": name, "files": count, "bytes": size})
    staged = transfer._git(root, "diff", "--cached", "--name-only", "-z", "HEAD", "--", *sorted(scope))
    if staged:
        raise transfer.TransferError("Có dữ liệu đã được đưa vào Git staging. Hãy xử lý phần staging trước khi đặt lại.")
    outside = _backup_root(root)
    if outside.resolve() != outside or (outside.exists() and not outside.is_dir()):
        raise transfer.TransferError("Thư mục lưu dữ liệu cũ đang là một liên kết hoặc không khả dụng.")
    projects = sorted(p.name for p in (root / "projects").glob("*") if p.is_dir() and not p.name.startswith("."))
    return {"token": digest.hexdigest(), "items": kept, "backup_root": str(outside),
            "total_bytes": sum(item["bytes"] for item in kept), "stock": stock, "projects": projects}


def apply_reset(root: Path, token: str) -> Path:
    root = root.resolve()
    plan = reset_plan(root)
    if token != plan["token"]:
        raise transfer.TransferError("Dữ liệu đã thay đổi từ lúc xem trước. Mở lại danh sách trước khi đặt lại.")
    backup_root = Path(plan["backup_root"])
    backup_root.mkdir(exist_ok=True)
    backup = backup_root / f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{uuid.uuid4().hex[:6]}"
    backup.mkdir()
    data_dir = backup / "data"
    moved: list[tuple[Path, Path]] = []
    installed: list[Path] = []
    created: list[Path] = []
    manifest_path = backup / "DANH_SACH_DU_LIEU.json"
    manifest = {"token": token, "app_root": str(root), "paths": plan["items"], "restored_stock": list(plan["stock"])}
    manifest_path.write_bytes(transfer._encode({**manifest, "status": "preparing"}))
    (backup / "HUONG_DAN_LAY_LAI.txt").write_text(
        "Tắt app OpenReel trước khi lấy lại dữ liệu. Lưu riêng dữ liệu mới nếu bạn đã nhập gói.\n"
        "Các thư mục và file cũ đã chuyển nằm trong data/. Xem DANH_SACH_DU_LIEU.json để biết đường dẫn.\n"
        "Chép lại project hoặc tài nguyên cần dùng vào đúng đường dẫn dưới thư mục app.\n"
        "Để quay lại trạng thái cũ, giữ riêng các thư mục hiện tại rồi đưa các mục đã chuyển về đúng chỗ.\n"
        "Các file gốc khôi phục khi đặt lại được liệt kê trong restored_stock.\n",
        encoding="utf-8-sig",
    )
    with tempfile.TemporaryDirectory(prefix=".openreel-stock-", dir=backup_root) as temp:
        stage = Path(temp)
        try:
            for name, blob in plan["stock"].items():
                content = transfer._git(root, "cat-file", "blob", blob)
                if not content and blob != "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391":
                    raise transfer.TransferError(f"Không đọc được dữ liệu mặc định: {name}")
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            for item in plan["items"]:
                name = item["path"]
                src = transfer._within(root, name)
                dst = data_dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dst)
                moved.append((src, dst))
            for name in plan["stock"]:
                target = transfer._within(root, name)
                for ancestor in reversed(target.relative_to(root).parents):
                    directory = root / ancestor
                    if not directory.exists():
                        directory.mkdir()
                        created.append(directory)
                os.replace(stage / name, target)
                installed.append(target)
            reasons = transfer.clean_install_reasons(root)
            if reasons:
                raise transfer.TransferError("Bản cài vẫn còn dữ liệu sau khi đặt lại: " + " · ".join(reasons[:5]))
            manifest_path.write_bytes(transfer._encode({**manifest, "status": "complete"}))
        except (OSError, ValueError) as exc:
            try:
                for item in reversed(installed):
                    item.unlink()
                for directory in reversed(created):
                    directory.rmdir()
                for src, dst in reversed(moved):
                    os.replace(dst, src)
            except OSError as rollback:
                raise transfer.TransferError(f"Cần kiểm tra dữ liệu còn lưu tại {backup}: {rollback}") from exc
            try:
                manifest_path.write_bytes(transfer._encode({**manifest, "status": "rolled_back"}))
            except OSError:
                pass
            raise transfer.TransferError(f"Đặt lại đã dừng và dữ liệu đã được đưa về chỗ cũ. {exc}") from exc
    return backup
