#!/usr/bin/env python3
"""
Hybrid AI Best Photos Extractor (`05_output/best_photos/`):
Stage 1: Fast local OpenCV + YuNet sharpness, exposure, color, face quality & scene dedup scoring.
Stage 2: Contact-sheet AI Vision selection via Gemini Vision API (or Antigravity CLI fallback)
         with automatic local fallback so it never blocks on quota/offline errors.
Stage 3: Full-resolution JPG extraction (+ optional project face/plate privacy masking) & ZIP export.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import threading
import time
import zipfile
from collections import OrderedDict
from functools import wraps
from contextlib import closing
from threading import Lock

# Cache only small candidate images and scores, never video frames or embeddings.
_candidate_cache = OrderedDict()
_cache_lock = Lock()
_CACHE_BYTES = 64 * 1024 * 1024

from pathlib import Path
from typing import Any, Callable

import numpy as np
import requests

import face_privacy as _fp
import photo_frames as pf

MEDIA_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
PHOTO_TASTE_RULES_PATH = _fp.REPO_ROOT / "04_workspace" / "photo_taste_rules.md"
DEFAULT_PHOTO_TASTE_RULES = """# SỔ TAY GU CHỌN ẢNH ĐẸP AI (OPENREEL STUDIO)

## ✅ ƯU TIÊN DUYỆT (ĐIỂM CAO)
- Dáng đứng hoặc bước đi đã vào phom gọn gàng, cân đối, tự nhiên.
- Ảnh chính diện / bán thân: khuôn mặt rõ nét, ánh mắt sáng mở tự nhiên, nụ cười dễ chịu.
- Video QUAY LƯNG / NGHIÊNG (không thấy mặt): VẪN DUYỆT ĐIỂM CAO nếu dáng đẹp, tóc & trang phục vào nếp gọn gàng, khung cảnh sạch thoáng và ánh sáng đẹp.
- Chủ thể nổi bật, không bị cắt cụt đầu/chân khó chịu, bối cảnh hài hòa.

## 🚫 BẮT BUỘC LOẠI / TRỪ ĐIỂM NẶNG
- Tóc bay rối che mặt hoặc tung tóe thiếu kiểm soát giữa lúc xoay người (-2.5 điểm).
- Tay/chân giơ lỡ cỡ giữa chuyển động, đang vung tay chưa vào dáng (-2.0 điểm).
- Nhắm mắt, chớp mắt nửa chừng, há miệng hoặc méo miệng vì đang nói (-3.0 điểm).
- Nhòe chuyển động trên khuôn mặt hoặc người đi đường đè ngay lên chủ thể (-1.5 điểm).

## 📏 THANG ĐIỂM KHẮT KHE (CHỐNG CHẤM ẢO 9+)
- Dưới 6.5: Có lỗi chuyển động, tóc bay rối, nhắm mắt hoặc lỡ nhịp -> LOẠI.
- 7.0 – 7.9: Ảnh xem ổn, bố cục khá nhưng dáng hoặc biểu cảm chưa thật sự nổi bật.
- 8.0 – 8.9: Ảnh ĐẸP, dáng & tóc gọn gàng, ánh sáng tốt — duyệt đăng mạng xã hội ngay.
- 9.0 – 10.0: RẤT HIẾM — khoảnh khắc xuất sắc về cả thần thái, dáng đứng, ánh sáng và bố cục.
"""
GFPGAN_MODEL_NAME = "gfpgan_1.4.onnx"
GFPGAN_URLS = [
    "https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/gfpgan_1.4.onnx",
    "https://huggingface.co/facefusion/models-3.0.0/resolve/main/gfpgan_1.4.onnx",
    "https://huggingface.co/datasets/Gourieff/ReActor/resolve/main/models/facerestore_models/GFPGANv1.4.onnx",
]
_GFPGAN_LOCK = threading.Lock()
_GFPGAN_CACHE: "_GfpganEngine | None" = None


_MP_LOCK = threading.Lock()
_MP_LANDMARKER: Any = None
_MP_INIT_DONE = False
_MP_TASK_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
_MP_TASK_PATH = _fp.REPO_ROOT / "04_workspace" / "_models" / "face_landmarker.task"


def _get_face_landmarker() -> Any:
    """Lazy-load MediaPipe FaceLandmarker on CPU (0 VRAM) with blendshapes; fail-soft."""
    global _MP_LANDMARKER, _MP_INIT_DONE
    if _MP_INIT_DONE:
        return _MP_LANDMARKER
    with _MP_LOCK:
        if _MP_INIT_DONE:
            return _MP_LANDMARKER
        _MP_INIT_DONE = True
        try:
            if not _MP_TASK_PATH.is_file():
                _MP_TASK_PATH.parent.mkdir(parents=True, exist_ok=True)
                r = requests.get(_MP_TASK_URL, timeout=15)
                if r.status_code == 200 and len(r.content) > 500_000:
                    _MP_TASK_PATH.write_bytes(r.content)
            if _MP_TASK_PATH.is_file():
                from mediapipe.tasks import python as _mp_py
                from mediapipe.tasks.python import vision as _mp_vis
                opts = _mp_vis.FaceLandmarkerOptions(
                    base_options=_mp_py.BaseOptions(model_asset_path=str(_MP_TASK_PATH)),
                    output_face_blendshapes=True,
                    num_faces=3,
                    min_face_detection_confidence=0.45,
                )
                _MP_LANDMARKER = _mp_vis.FaceLandmarker.create_from_options(opts)
        except Exception:
            _MP_LANDMARKER = None
        return _MP_LANDMARKER


def _analyze_face_expression(cv2: Any, bgr_img: np.ndarray) -> dict[str, float]:
    """Return eye_blink (0..1) and jaw_open (0..1) via MediaPipe blendshapes (fail-soft)."""
    out = {"eye_blink": 0.0, "jaw_open": 0.0, "checked": 0.0}
    lm = _get_face_landmarker()
    if lm is None or bgr_img is None or bgr_img.size == 0:
        return out
    try:
        import mediapipe as _mp
        rgb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB)
        mp_img = _mp.Image(image_format=_mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        res = lm.detect(mp_img)
        if not res or not getattr(res, "face_blendshapes", None):
            return out
        scores = {b.category_name: float(b.score) for b in res.face_blendshapes[0]}
        blink = max(scores.get("eyeBlinkLeft", 0.0), scores.get("eyeBlinkRight", 0.0))
        jaw = scores.get("jawOpen", 0.0)
        return {"eye_blink": round(blink, 3), "jaw_open": round(jaw, 3), "checked": 1.0}
    except Exception:
        return out


def _best_photos_dir(project_root: Path) -> Path:
    return Path(project_root) / "05_output" / "best_photos"


def _thumbs_dir(project_root: Path) -> Path:
    return _best_photos_dir(project_root) / "_thumbs"


def _write_thumb_jpg(cv2: Any, img: np.ndarray, thumb_fp: Path, max_side: int = 480) -> None:
    if img is None or img.size == 0:
        return
    h, w = img.shape[:2]
    m = max(h, w)
    if m > max_side and m > 0:
        scale = float(max_side) / float(m)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
    else:
        resized = img
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if ok:
        thumb_fp.parent.mkdir(parents=True, exist_ok=True)
        thumb_fp.write_bytes(buf.tobytes())


def ensure_best_photo_thumb(project_root: Path, filename: str, max_side: int = 480) -> Path:
    clean_name = Path(str(filename or "").strip()).name
    if not clean_name or not re.match(r"^[a-zA-Z0-9_.-]+$", clean_name):
        raise ValueError("Tên file ảnh không hợp lệ.")
    out_dir = _best_photos_dir(project_root).resolve()
    orig_fp = (out_dir / clean_name).resolve()
    if not orig_fp.is_relative_to(out_dir) or not orig_fp.exists() or not orig_fp.is_file():
        raise FileNotFoundError("Không tìm thấy ảnh.")

    thumbs_dir = _thumbs_dir(project_root).resolve()
    thumb_fp = (thumbs_dir / clean_name).resolve()
    if (
        thumb_fp.is_relative_to(thumbs_dir)
        and thumb_fp.exists()
        and thumb_fp.is_file()
        and thumb_fp.stat().st_size > 0
        and thumb_fp.stat().st_mtime >= orig_fp.stat().st_mtime
    ):
        return thumb_fp

    try:
        cv2 = _fp._ensure_cv2()
        raw_bytes = np.fromfile(str(orig_fp), dtype=np.uint8)
        img = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
        if img is not None and img.size > 0:
            _write_thumb_jpg(cv2, img, thumb_fp, max_side=max_side)
            if thumb_fp.exists() and thumb_fp.stat().st_size > 0:
                return thumb_fp
    except Exception:
        pass
    return orig_fp


def _manifest_path(project_root: Path) -> Path:
    return _best_photos_dir(project_root) / "manifest.json"


def load_photo_taste_rules() -> str:
    try:
        if PHOTO_TASTE_RULES_PATH.exists() and PHOTO_TASTE_RULES_PATH.is_file():
            txt = PHOTO_TASTE_RULES_PATH.read_text(encoding="utf-8-sig").strip()
            if txt:
                return txt
    except Exception:
        pass
    return DEFAULT_PHOTO_TASTE_RULES.strip()


def save_photo_taste_rules(content: str) -> str:
    clean = str(content or "").strip() or DEFAULT_PHOTO_TASTE_RULES.strip()
    PHOTO_TASTE_RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PHOTO_TASTE_RULES_PATH.with_suffix(".tmp.md")
    tmp.write_text(clean + "\n", encoding="utf-8")
    os.replace(tmp, PHOTO_TASTE_RULES_PATH)
    return clean


def reset_photo_taste_rules() -> str:
    return save_photo_taste_rules(DEFAULT_PHOTO_TASTE_RULES)


def append_photo_taste_rule(note: str) -> str:
    clean_note = re.sub(r"\s+", " ", str(note or "")).strip().lstrip("-*• ")
    if not clean_note:
        return load_photo_taste_rules()
    cur = load_photo_taste_rules()
    bullet = f"- {clean_note}"
    if bullet.lower() in cur.lower():
        return cur
    marker = "## 📏 THANG ĐIỂM"
    if marker in cur:
        idx = cur.index(marker)
        head = cur[:idx].rstrip()
        tail = cur[idx:]
        updated = f"{head}\n{bullet}\n\n{tail}"
    else:
        updated = f"{cur.rstrip()}\n{bullet}"
    return save_photo_taste_rules(updated)


def _format_ts_str(sec: float) -> str:
    s = max(0, int(round(sec)))
    mm, ss = divmod(s, 60)
    hh, mm = divmod(mm, 60)
    if hh > 0:
        return f"{hh:02d}:{mm:02d}:{ss:02d}"
    return f"{mm:02d}:{ss:02d}"


def load_best_photos_state(project_root: Path) -> dict[str, Any]:
    out_dir = _best_photos_dir(project_root)
    man_p = _manifest_path(project_root)
    if not man_p.exists():
        return {
            "updated_at": 0,
            "focus": "auto",
            "ai_used": False,
            "ai_channel": "",
            "ai_note": "",
            "apply_privacy": False,
            "photos": [],
        }
    try:
        data = json.loads(man_p.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Invalid manifest")
    except Exception:
        return {
            "updated_at": 0,
            "focus": "auto",
            "ai_used": False,
            "ai_channel": "",
            "ai_note": "",
            "apply_privacy": False,
            "photos": [],
        }

    raw_photos = data.get("photos") if isinstance(data.get("photos"), list) else []
    valid_photos: list[dict[str, Any]] = []
    for item in raw_photos:
        if not isinstance(item, dict):
            continue
        fn = Path(str(item.get("filename") or "")).name
        if not fn or not re.fullmatch(r"[a-zA-Z0-9_.-]+\.jpg", fn, re.I):
            continue
        fp = out_dir / fn
        if not fp.is_file() or fp.resolve()!=fp.absolute():
            continue
        item_copy = dict(item)
        item_copy["filename"] = fn
        item_copy.setdefault("privacy",bool(data.get("apply_privacy",False)))
        st_stat = fp.stat()
        item_copy["size_bytes"] = int(st_stat.st_size)
        item_copy["updated_at"] = int(item.get("updated_at") or int(st_stat.st_mtime))
        valid_photos.append(item_copy)

    return {
        "updated_at": int(data.get("updated_at") or 0),
        "focus": str(data.get("focus") or "auto"),
        "count_mode": str(data.get("count_mode") or "per_video"),
        "save_mode": str(data.get("save_mode") or "replace_selected"),
        "min_score": float(data.get("min_score") if data.get("min_score") is not None else 7.5),
        "ai_used": bool(data.get("ai_used", False)),
        "ai_channel": str(data.get("ai_channel") or ""),
        "ai_note": str(data.get("ai_note") or ""),
        "apply_privacy": bool(data.get("apply_privacy", False)),
        "photos": valid_photos,
        "skipped_clips": data.get("skipped_clips") or [],
    }


def _write_manifest(project_root: Path, data: dict[str, Any]) -> None:
    out_dir = _best_photos_dir(project_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    man_p = _manifest_path(project_root)
    tmp_p = out_dir / "manifest.tmp.json"
    tmp_p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_p, man_p)


_album_locks = {}


def _album_writer(fn):
    """One writer per project across dashboard and MCP, including long jobs."""
    @wraps(fn)
    def write(project_root,*args,**kwargs):
        with _cache_lock:
            lock = _album_locks.setdefault(Path(project_root).resolve(), Lock())
        if not lock.acquire(blocking=False):
            raise ValueError("Album đang được xử lý. Hãy thử lại khi hoàn tất.")
        try:
            return fn(project_root,*args,**kwargs)
        finally:
            lock.release()
    return write


def _unlink_photo(project_root: Path, filename: str) -> str:
    clean_name = Path(str(filename or "").strip()).name
    if not clean_name or not re.match(r"^[a-zA-Z0-9_.-]+$", clean_name):
        raise ValueError("Tên file ảnh không hợp lệ.")
    out_dir = _best_photos_dir(project_root).resolve()
    target = (out_dir / clean_name).resolve()
    if not target.is_relative_to(out_dir):
        raise ValueError("Đường dẫn ảnh không hợp lệ.")
    if target.exists() and target.is_file():
        target.unlink(missing_ok=True)
    backup = out_dir / "_before_hdr" / clean_name
    if backup.resolve()==backup and backup.suffix.lower()==".jpg":
        backup.unlink(missing_ok=True)
    orig_target = (out_dir / "_orig" / clean_name).resolve()
    if orig_target.is_relative_to(out_dir) and orig_target.exists() and orig_target.is_file():
        orig_target.unlink(missing_ok=True)
    thumb_target = (out_dir / "_thumbs" / clean_name).resolve()
    if thumb_target.is_relative_to(out_dir) and thumb_target.exists() and thumb_target.is_file():
        thumb_target.unlink(missing_ok=True)

    return clean_name


@_album_writer
def delete_best_photo(project_root: Path, filename: str) -> dict[str, Any]:
    clean_name = _unlink_photo(project_root, filename)
    cur = load_best_photos_state(project_root)
    cur["photos"] = [p for p in (cur.get("photos") or []) if p.get("filename") != clean_name]
    cur["updated_at"] = int(time.time())
    _write_manifest(project_root, cur)
    return cur


@_album_writer
def delete_best_photo_selection(project_root: Path, filenames: list[str], keep_favorites: bool) -> dict[str, Any]:
    album = load_best_photos_state(project_root)
    names = set(filenames)
    selected = [row for row in album["photos"] if (
        row.get("selection") != "favorite" if keep_favorites else row["filename"] in names)]
    removed = {_unlink_photo(project_root, row["filename"]) for row in selected}
    album["photos"] = [row for row in album["photos"] if row["filename"] not in removed]
    album["updated_at"] = int(time.time())
    _write_manifest(project_root, album)
    return {**album, "deleted_count": len(removed)}


@_album_writer
def clear_all_best_photos(project_root: Path) -> dict[str, Any]:
    out_dir = _best_photos_dir(project_root)
    if out_dir.exists():
        for fp in out_dir.glob("*.jpg"):
            fp.unlink(missing_ok=True)
        for sub_name in ("_orig", "_thumbs", "_before_hdr"):
            sub_dir = out_dir / sub_name
            if sub_dir.exists():
                for fp in sub_dir.glob("*.jpg"):
                    fp.unlink(missing_ok=True)
    cur = load_best_photos_state(project_root)
    cur["photos"] = []
    cur["updated_at"] = int(time.time())
    _write_manifest(project_root, cur)
    return cur


def build_best_photos_zip(project_root: Path, favorites_only: bool = False) -> Path:
    st = load_best_photos_state(project_root)
    photos = st.get("photos") or []
    out_dir = _best_photos_dir(project_root)
    ws_dir = Path(project_root) / "04_workspace"
    ws_dir.mkdir(parents=True, exist_ok=True)
    if favorites_only:
        photos = [p for p in photos if p.get("selection") == "favorite"]
    zip_path = ws_dir / ("best_photos_favorites.zip" if favorites_only else "best_photos_export.zip")
    tmp_zip = zip_path.with_suffix(".tmp.zip")

    added = 0
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_STORED) as zf:
        for item in photos:
            fn = str(item.get("filename") or "")
            fp = out_dir / fn
            if fp.exists() and fp.is_file():
                zf.write(fp, arcname=fn)
                added += 1
        if added == 0 and not favorites_only and out_dir.exists():
            for fp in sorted(out_dir.glob("*.jpg")):
                zf.write(fp, arcname=fp.name)
                added += 1

    if added == 0:
        tmp_zip.unlink(missing_ok=True)
        raise FileNotFoundError("Chưa có ảnh đẹp nào để nén tải về.")

    os.replace(tmp_zip, zip_path)
    return zip_path


def _collect_source_videos(project_root: Path, selected_clips: list[str] | None = None) -> list[tuple[Path, str]]:
    raw_dir = Path(project_root).resolve() / "02_video_tho"
    if not raw_dir.exists():
        return []
    wanted_norm: set[str] = set()
    for x in (selected_clips or []):
        s = str(x).replace("\\", "/").strip().strip("/")
        if not s:
            continue
        low = s.lower()
        if "/02_video_tho/" in low:
            low = low.split("/02_video_tho/", 1)[1]
        elif low.startswith("02_video_tho/"):
            low = low[len("02_video_tho/"):]
        if low:
            wanted_norm.add(low)
    out: list[tuple[Path, str]] = []
    for p in raw_dir.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in MEDIA_VIDEO_EXTS:
            continue
        rel = p.relative_to(raw_dir).as_posix()
        if p.resolve()!=p or (wanted_norm and rel.lower() not in wanted_norm):
            continue
        out.append((p, rel))
    out.sort(key=lambda item: item[1].lower())
    return out


def _score_candidate_frame(
    cv2: Any,
    frame_small: np.ndarray,
    face_engine: Any,
    focus: str,
    prev_tiny_gray: np.ndarray | None = None,
) -> dict[str, Any]:
    sh, sw = frame_small.shape[:2]
    gray = cv2.cvtColor(frame_small, cv2.COLOR_BGR2GRAY)

    # 1. Sharpness: Laplacian variance + Tenengrad mean
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad_mean = float(np.sqrt(gx * gx + gy * gy).mean())
    sharp_norm = min(1.0, (lap_var / 420.0) * 0.65 + (grad_mean / 42.0) * 0.35)

    # 1b. Motion stability against immediate neighbor frame (penalize mid-motion / flying hair / waving hands)
    cur_tiny_gray = cv2.resize(gray, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
    if prev_tiny_gray is not None and prev_tiny_gray.shape == cur_tiny_gray.shape:
        motion_diff = float(np.abs(cur_tiny_gray - prev_tiny_gray).mean())
        stability_norm = max(0.0, min(1.0, 1.0 - motion_diff / 20.0))
    else:
        stability_norm = 0.78

    # 2. Exposure & contrast balance
    mean_luma = float(gray.mean())
    std_luma = float(gray.std())
    if mean_luma < 42.0:
        expo_norm = max(0.05, mean_luma / 42.0 * 0.55)
    elif mean_luma > 224.0:
        expo_norm = max(0.05, (255.0 - mean_luma) / 31.0 * 0.55)
    else:
        dist_mid = abs(mean_luma - 126.0) / 100.0
        expo_norm = max(0.35, 1.0 - dist_mid * 0.45)
    crushed = float((gray <= 8).mean())
    clipped = float((gray >= 247).mean())
    expo_norm *= 1.0 - min(.24, max(0.0, crushed + clipped - .18) * .6)
    contrast_norm = min(1.0, std_luma / 62.0)

    # 3. Color richness (HSV saturation)
    hsv = cv2.cvtColor(frame_small, cv2.COLOR_BGR2HSV)
    sat_mean = float(hsv[:, :, 1].mean()) / 255.0
    color_norm = min(1.0, sat_mean * 1.9)

    # 4. Face composition + direct face sharpness (YuNet) when auto/portrait
    face_score = 0.0
    face_count = 0
    best_face_lap = 0.0
    best_face_norm: tuple[float, float, float, float] | None = None
    group = []
    if face_engine is not None and focus != "scenic":
        try:
            boxes = face_engine.detect_boxes(frame_small, score_threshold=0.58, min_box_px=20)
            dets = sorted([(x,y,x2-x,y2-y) for x,y,x2,y2 in boxes],
                          key=lambda box: box[2]*box[3],reverse=True)[:8]
        except Exception:
            dets = []
        face_count = len(dets)
        if dets:
            best_fq = -1.0
            for bx, by, bw, bh in dets:
                if bw*bh < dets[0][2]*dets[0][3]*.24:
                    continue
                mx = min(bx, sw - (bx + bw))
                my = min(by, sh - (by + bh))
                edge_ok = 1.0 if (mx >= 6 and my >= 6) else 0.55
                fx1 = max(0, int(round(bx)))
                fy1 = max(0, int(round(by)))
                fx2 = min(sw, int(round(bx + bw)))
                fy2 = min(sh, int(round(by + bh)))
                face_lap = 0.0
                if fx2 - fx1 >= 8 and fy2 - fy1 >= 8:
                    face_lap = float(cv2.Laplacian(gray[fy1:fy2, fx1:fx2], cv2.CV_64F).var())
                face_sharp = min(1.0, face_lap / 260.0)
                region = gray[fy1:fy2,fx1:fx2]
                if not region.size:
                    continue
                # Bright backgrounds can be intentional. Penalize lost detail on the subject.
                lost_detail = float(((region >= 244) | (region <= 14)).mean())
                exposure_penalty = min(.65, max(0., lost_detail - .08) * 1.8)
                expression = pf.expression_hint(cv2,region) if focus != "fast" else 0.
                fq = edge_ok * (.29 + .60*face_sharp + expression) * (1-exposure_penalty)
                group.append(fq)
                if fq > best_fq and sw > 0 and sh > 0:
                    best_fq = fq
                    best_face_lap = face_lap
                    best_face_norm = (
                        float(fx1) / float(sw),
                        float(fy1) / float(sh),
                        float(fx2) / float(sw),
                        float(fy2) / float(sh),
                    )
            if group:
                weight = .75 if focus in ("event","family","couple") else .35
                face_score = (1-weight)*best_fq + weight*(.6*np.mean(group)+.4*min(group))

    if focus == "portrait":
        local_score = (
            sharp_norm * 0.30
            + stability_norm * 0.16
            + face_score * 0.38
            + expo_norm * 0.08
            + contrast_norm * 0.04
            + color_norm * 0.04
        )
    elif focus == "scenic":
        local_score = (
            sharp_norm * 0.38
            + stability_norm * 0.22
            + expo_norm * 0.16
            + contrast_norm * 0.12
            + color_norm * 0.12
        )
    else:
        local_score = (
            sharp_norm * 0.32
            + stability_norm * 0.18
            + expo_norm * 0.14
            + contrast_norm * 0.10
            + color_norm * 0.08
            + face_score * 0.18
        )

    backview_score = (
        sharp_norm * 0.40
        + stability_norm * 0.26
        + expo_norm * 0.14
        + contrast_norm * 0.10
        + color_norm * 0.10
    )

    # Penalize motion-blurred faces even if mirror/background lights are sharp
    if face_count > 0 and best_face_lap < 55.0:
        local_score *= 0.55

    # MediaPipe blink / talking-mouth guard (0 VRAM CPU)
    if face_count > 0 and focus != "fast":
        expr = _analyze_face_expression(cv2, frame_small)
        if expr.get("checked"):
            if expr["eye_blink"] > 0.45:
                local_score *= 0.45
            if expr["jaw_open"] > 0.48:
                local_score *= 0.65

    highlight_penalty = min(.22, max(0.,float((gray>=245).mean())-.06)*.85)
    local_score -= highlight_penalty
    backview_score -= highlight_penalty
    if focus=="cinema":
        local_score=.85*local_score+.15*contrast_norm
    elif focus=="travel":
        local_score=.85*local_score+.15*(.5*color_norm+.5*expo_norm)
    if group and focus in ("family","couple","event"):
        local_score = .78*local_score + .22*face_score + (.05 if len(group)>1 else 0.)
    if focus == "candid" and group:
        local_score = .8*local_score + .2*face_score

    # Compact visual fingerprint for scene dedup
    fp_vec = _photo_fingerprint(cv2, gray)

    return {
        "local_score": float(round(local_score, 4)),
        "backview_score": float(round(backview_score, 4)),
        "sharpness": float(round(sharp_norm, 3)),
        "stability": float(round(stability_norm, 3)),
        "face_count": int(face_count),
        "best_face_norm": best_face_norm,
        "fp_vec": fp_vec,
    }


def _make_candidate_tile(
    cv2: Any,
    orig_frame: np.ndarray,
    best_face_norm: tuple[float, float, float, float] | None,
    is_portrait: bool,
) -> np.ndarray:
    oh, ow = orig_frame.shape[:2]
    tw, th = (360, 640) if is_portrait else (480, 320)
    r_tile = min(float(tw) / float(max(1, ow)), float(th) / float(max(1, oh)))
    nw, nh = max(1, int(round(ow * r_tile))), max(1, int(round(oh * r_tile)))
    tile_resized = cv2.resize(orig_frame, (nw, nh), interpolation=cv2.INTER_AREA)
    tile_canvas = np.full((th, tw, 3), 20, dtype=np.uint8)
    xo, yo = (tw - nw) // 2, (th - nh) // 2
    tile_canvas[yo : yo + nh, xo : xo + nw] = tile_resized

    if best_face_norm is not None and ow > 32 and oh > 32:
        nx1, ny1, nx2, ny2 = best_face_norm
        fx1 = nx1 * ow
        fy1 = ny1 * oh
        fx2 = nx2 * ow
        fy2 = ny2 * oh
        fw = max(8.0, fx2 - fx1)
        fh = max(8.0, fy2 - fy1)
        cx = (fx1 + fx2) * 0.5
        cy = (fy1 + fy2) * 0.5
        half_side = max(fw, fh) * 0.95
        x1 = max(0, int(round(cx - half_side)))
        y1 = max(0, int(round(cy - half_side)))
        x2 = min(ow, int(round(cx + half_side)))
        y2 = min(oh, int(round(cy + half_side)))
        if (x2 - x1) >= 16 and (y2 - y1) >= 16:
            crop = orig_frame[y1:y2, x1:x2]
            inset_sz = 136 if is_portrait else 116
            ch, cw = crop.shape[:2]
            scale_in = min(float(inset_sz) / float(cw), float(inset_sz) / float(ch))
            iw = max(1, int(round(cw * scale_in)))
            ih = max(1, int(round(ch * scale_in)))
            inset = cv2.resize(crop, (iw, ih), interpolation=cv2.INTER_AREA)
            ix = tw - iw - 6
            iy = th - ih - 6
            if ix >= 4 and iy >= 4:
                tile_canvas[iy : iy + ih, ix : ix + iw] = inset
                cv2.rectangle(tile_canvas, (ix - 1, iy - 1), (ix + iw, iy + ih), (80, 230, 255), 2)
                cv2.rectangle(tile_canvas, (ix, iy), (ix + 46, iy + 16), (12, 16, 24), -1)
                cv2.putText(tile_canvas, "ZOOM", (ix + 4, iy + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (120, 240, 255), 1, cv2.LINE_AA)

    return tile_canvas


@_album_writer
def mark_photo(project_root, filename, selection):
    if selection not in ("picked","favorite","hidden","reserve"):
        raise ValueError("Trạng thái ảnh không hợp lệ.")
    album = load_best_photos_state(project_root)
    photo = next((p for p in album["photos"] if p["filename"] == filename), None)
    if photo is None:
        raise ValueError("Ảnh không còn trong album.")
    photo["selection"] = selection
    album["updated_at"] = int(time.time())
    _write_manifest(project_root, album)
    return {"filename":filename,"selection":selection}


def _compute_dhash_64(cv2: Any, gray: np.ndarray) -> int:
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(bool(b))
    return int(bits)


def _hamming64(a: int, b: int) -> int:
    return (int(a) ^ int(b)).bit_count()


def dedupe_similar_photos(
    project_root: Path,
    photos: list[dict[str, Any]],
    *,
    threshold: int = 10,
) -> tuple[list[dict[str, Any]], int]:
    """Tag visually similar photos with `similar_to` (never deletes files or changes `selection`)."""
    cv2 = _fp._ensure_cv2()
    out_dir = _best_photos_dir(project_root).resolve()
    sel_rank = {"favorite": 0, "picked": 1, "reserve": 2}
    active = [p for p in photos if isinstance(p, dict) and (p.get("selection") or "picked") != "hidden"]
    for p in photos:
        if isinstance(p, dict) and (p.get("selection") or "picked") == "hidden":
            p.pop("similar_to", None)

    active.sort(
        key=lambda p: (sel_rank.get(p.get("selection") or "picked", 3), -float(p.get("score") or 0.0))
    )
    kept_hashes: list[tuple[str, int]] = []
    dup_count = 0
    for item in active:
        fn = str(item.get("filename") or "").strip()
        if not fn:
            continue
        raw_h = item.get("dhash")
        h_val: int | None = None
        if isinstance(raw_h, str) and len(raw_h) == 16:
            try:
                h_val = int(raw_h, 16)
            except ValueError:
                h_val = None
        if h_val is None:
            img_path = None
            try:
                cand_thumb = ensure_best_photo_thumb(project_root, fn)
                if cand_thumb.resolve().is_relative_to(out_dir) and cand_thumb.is_file():
                    img_path = cand_thumb
            except Exception:
                img_path = None
            if img_path is None:
                cand_orig = out_dir / fn
                if cand_orig.resolve().parent == out_dir and cand_orig.is_file():
                    img_path = cand_orig
            if img_path is not None:
                try:
                    gray = cv2.imdecode(np.fromfile(img_path, np.uint8), cv2.IMREAD_GRAYSCALE)
                    if gray is not None and gray.size > 0:
                        h_val = _compute_dhash_64(cv2, gray)
                        item["dhash"] = f"{h_val:016x}"
                except Exception:
                    h_val = None
        if h_val is None:
            item.pop("similar_to", None)
            continue
        matched = next((p_fn for p_fn, p_h in kept_hashes if _hamming64(h_val, p_h) <= threshold), None)
        if matched is not None:
            item["similar_to"] = matched
            dup_count += 1
        else:
            item.pop("similar_to", None)
            kept_hashes.append((fn, h_val))
    return photos, dup_count


@_album_writer
def dedupe_album(project_root: Path, *, threshold: int = 10) -> dict[str, Any]:
    """Re-scan existing album JPEGs with perceptual dHash and tag duplicates without deleting files."""
    state = load_best_photos_state(project_root)
    photos = list(state.get("photos") or [])
    _, dup_count = dedupe_similar_photos(project_root, photos, threshold=max(2, min(20, int(threshold))))
    state["photos"] = photos
    state["updated_at"] = int(time.time())
    _write_manifest(project_root, state)
    return {"ok": True, "duplicate_count": dup_count, **state}


def _photo_fingerprint(cv2, gray):
    patch = cv2.resize(gray, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
    return _fp._l2_norm(patch - float(patch.mean()))


def _keep_photo_candidate(candidate, rejected_moments):
    for timestamp, fingerprint in rejected_moments.get(candidate["clip_rel"], ()):
        distance = abs(candidate["timestamp_sec"] - timestamp)
        if distance < .75:
            return False
        if distance <= 8 and fingerprint is not None and float(np.dot(candidate["fp_vec"], fingerprint)) > .985:
            return False
    return True


def _diverse(winners, limit):
    """Favour distinct moments without forcing equal quotas or admitting low scores."""
    pending = sorted(winners,key=lambda w:w[1],reverse=True)
    chosen, seen = [], {}
    while pending and len(chosen)<limit:
        idx = max(range(len(pending)),key=lambda i:pending[i][1]-.35*seen.get(pending[i][0]["clip_rel"],0))
        row = pending.pop(idx)
        c = row[0]
        if "fp_vec" in c and any(np.dot(c["fp_vec"],w[0]["fp_vec"])>.945 for w in chosen):
            continue
        seen[c["clip_rel"]] = seen.get(c["clip_rel"],0)+1
        chosen.append(row)
    return chosen


def _collect_candidates(
    videos: list[tuple[Path, str]],
    *,
    pool_size: int,
    focus: str,
    progress_cb: Callable[[int, str], None] | None = None,
    speed: str = "balanced",
    pct_start: int = 8,
    pct_span: int = 38,
) -> tuple[list[dict[str, Any]], bool]:
    cv2 = _fp._ensure_cv2()
    face_engine = _fp._FaceEngine() if focus != "scenic" else None

    total_clips = len(videos)
    per_clip = 24 if total_clips == 1 else (12 if total_clips <= 12 else 6)

    raw_candidates: list[dict[str, Any]] = []
    face_frame_hits = 0
    total_eval_frames = 0

    def _push_evaluated(
        vp: Path,
        rel_name: str,
        fps: float,
        fi: int,
        orig_frame: np.ndarray,
        prev_tiny: np.ndarray | None,
        metrics=None,
    ) -> None:
        nonlocal face_frame_hits, total_eval_frames
        oh, ow = orig_frame.shape[:2]
        if oh <= 0 or ow <= 0:
            return
        if metrics is None:
            metrics = _score_candidate_frame(cv2, orig_frame, face_engine, focus, prev_tiny_gray=prev_tiny)
        total_eval_frames += 1
        if metrics["face_count"] > 0:
            face_frame_hits += 1
        tile_canvas = _make_candidate_tile(
            cv2,
            orig_frame,
            metrics.get("best_face_norm"),
            is_portrait=(oh > ow),
        )
        raw_candidates.append(
            {
                "video_path": vp,
                "clip_rel": rel_name,
                "clip_name": vp.name,
                "frame_idx": int(fi),
                "timestamp_sec": round(float(fi) / fps, 2),
                "orig_w": int(ow),
                "orig_h": int(oh),
                "tile": cv2.imencode(".jpg",tile_canvas,[cv2.IMWRITE_JPEG_QUALITY,95])[1],
                **metrics,
            }
        )

    for c_idx, (vp, rel_name) in enumerate(videos, start=1):
        if progress_cb is not None and pct_span > 0:
            pct = pct_start + int(round((c_idx - 1) / float(max(1, total_clips)) * pct_span))
            progress_cb(pct, f"Đang tìm điểm dừng dáng & quét nét clip {c_idx}/{total_clips}: {vp.name}...")

        stat = vp.stat()
        cache_key = (str(vp.resolve()),stat.st_size,stat.st_mtime_ns,focus,per_clip,speed,pf.PROFILE)
        with _cache_lock:
            cached = _candidate_cache.get(cache_key)
            if cached:
                _candidate_cache.move_to_end(cache_key)
        if cached:
            raw_candidates.extend(dict(c,clip_rel=rel_name) for c in cached)
            total_eval_frames += len(cached)
            face_frame_hits += sum(c["face_count"] > 0 for c in cached)
            continue
        before = len(raw_candidates)
        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            cap.release()
            continue
        try:
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            if fps < 1.0 or fps > 120.0:
                fps = 30.0

            vf = pf.hdr_filter(vp)
            if total_frames <= 0:
                if vf:
                    raise ValueError(f"Thiếu số khung hình HDR của {vp.name}.")
                for fi, fr in _fp._sample_video_frames(cv2, vp, max_samples=per_clip):
                    _push_evaluated(vp, rel_name, fps, fi, fr, None)
            else:
                probes = pf.probes(total_frames,fps,per_clip,speed)
                def read_sdr():
                    for idx in range(max(probes)+1):
                        if not cap.grab():
                            break
                        if idx in probes:
                            ok, fr = cap.retrieve()
                            if ok:
                                h,w = fr.shape[:2]
                                scale = min(1.,640/max(h,w))
                                yield idx, cv2.resize(fr,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
                if vf:
                    cap.release()
                source = pf.frames(vp,probes,vf,small=True) if vf else read_sdr()
                # Compare adjacent alternatives before Vision sees them, not after approval.
                bucket = best = previous = None
                try:
                    for fi,fr in source:
                        if bucket != probes[fi]:
                            if best:
                                _push_evaluated(vp,rel_name,fps,best[1],best[2],None,best[3])
                            bucket, best, previous = probes[fi], None, None
                        metrics = _score_candidate_frame(cv2,fr,face_engine,focus,previous)
                        previous = cv2.resize(cv2.cvtColor(fr,cv2.COLOR_BGR2GRAY),(160,90),interpolation=cv2.INTER_AREA).astype(np.float32)
                        quality = metrics["local_score"]
                        if not best or quality>best[0]:
                            best = (quality,fi,fr,metrics)
                    if best:
                        _push_evaluated(vp,rel_name,fps,best[1],best[2],None,best[3])
                finally:
                    source.close()
        finally:
            cap.release()

        if len(raw_candidates)>before:
            with _cache_lock:
                _candidate_cache[cache_key] = [dict(c) for c in raw_candidates[before:]]
                while _candidate_cache and sum(c["tile"].nbytes for rows in _candidate_cache.values() for c in rows) > _CACHE_BYTES:
                    _candidate_cache.popitem(last=False)

    if not raw_candidates:
        return [], False

    is_back_view = bool(total_eval_frames > 0 and (face_frame_hits / float(total_eval_frames)) < 0.15)
    if is_back_view and focus=="auto":
        for c in raw_candidates:
            if not c["face_count"]:
                c["local_score"] = c["backview_score"]

    def _is_dup(cand: dict[str, Any], chosen_list: list[dict[str, Any]]) -> bool:
        vec = cand["fp_vec"]
        for ex in chosen_list:
            sim = float(np.dot(vec, ex["fp_vec"]))
            same_clip = cand["clip_rel"] == ex["clip_rel"]
            close_time = abs(cand["timestamp_sec"] - ex["timestamp_sec"]) < (1.4 if total_clips == 1 else 2.2)
            if sim >= 0.96 or (same_clip and close_time and sim >= 0.91):
                return True
        return False

    chosen: list[dict[str, Any]] = []
    if total_clips > 1:
        by_clip: dict[str, list[dict[str, Any]]] = {}
        for c in raw_candidates:
            by_clip.setdefault(c["clip_rel"], []).append(c)
        representatives = [max(group,key=lambda c:c["local_score"]) for group in by_clip.values()]
        for best_in_clip in sorted(representatives,key=lambda c:c["local_score"],reverse=True):
            if len(chosen) >= pool_size:
                break
            if not _is_dup(best_in_clip, chosen):
                chosen.append(best_in_clip)

    remaining_sorted = sorted(raw_candidates, key=lambda x: x["local_score"], reverse=True)
    for cand in remaining_sorted:
        if len(chosen) >= pool_size:
            break
        if any(cand is ex for ex in chosen):
            continue
        if not _is_dup(cand, chosen):
            chosen.append(cand)

    for idx, c in enumerate(chosen, start=1):
        c["cid"] = idx
    return chosen, is_back_view


def _build_contact_sheets(candidates: list[dict[str, Any]], max_per_sheet: int = 9) -> list[tuple[bytes, list[int]]]:
    cv2 = _fp._ensure_cv2()
    sheets: list[tuple[bytes, list[int]]] = []
    if not candidates:
        return sheets

    pad = 8
    for start in range(0, len(candidates), max_per_sheet):
        chunk = candidates[start : start + max_per_sheet]
        n = len(chunk)
        th, tw = 640, 480
        cols = 3 if n > 4 else (2 if n > 1 else 1)
        rows = (n + cols - 1) // cols
        canvas_w = cols * tw + (cols + 1) * pad
        canvas_h = rows * th + (rows + 1) * pad
        canvas = np.full((canvas_h, canvas_w, 3), 16, dtype=np.uint8)

        cids: list[int] = []
        for idx, cand in enumerate(chunk):
            r = idx // cols
            c = idx % cols
            x = pad + c * (tw + pad)
            y = pad + r * (th + pad)
            tile = cv2.imdecode(cand["tile"],cv2.IMREAD_COLOR)
            dy, dx = (th-tile.shape[0])//2, (tw-tile.shape[1])//2
            padded = np.full((th,tw,3),16,dtype=np.uint8)
            padded[dy:dy+tile.shape[0],dx:dx+tile.shape[1]] = tile
            tile = padded
            cid = int(cand["cid"])
            cids.append(cid)

            tag = f"#{cid:02d}"
            cv2.rectangle(tile, (8, 8), (94, 46), (12, 12, 16), -1)
            cv2.rectangle(tile, (8, 8), (94, 46), (255, 200, 40), 2)
            cv2.putText(tile, tag, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (255, 225, 90), 2, cv2.LINE_AA)
            canvas[y : y + th, x : x + tw] = tile

        ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if ok:
            sheets.append((buf.tobytes(), cids))
    return sheets


def _parse_ai_picks_response(raw_text: str) -> tuple[list[dict[str, Any]], bool]:
    txt = str(raw_text or "").strip()
    if not txt:
        return [], False
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.I)
    if m:
        txt = m.group(1).strip()
    try:
        parsed = json.loads(txt)
    except Exception:
        m2 = re.search(r"\{[\s\S]*\}", txt)
        if not m2:
            return [], False
        try:
            parsed = json.loads(m2.group(0))
        except Exception:
            return [], False
    if isinstance(parsed, dict):
        if "picks" not in parsed or not isinstance(parsed.get("picks"), list):
            return [], False
        picks = parsed.get("picks") or []
    elif isinstance(parsed, list):
        picks = parsed
    else:
        return [], False

    out: list[dict[str, Any]] = []
    for item in picks:
        if not isinstance(item, dict):
            continue
        try:
            cid = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        try:
            sc = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if not 0 <= sc <= 10:
            continue
        sc = round(sc, 1)
        reason = str(item.get("reason") or "").strip()[:140]
        out.append({"id": cid, "score": sc, "reason": reason})
    return out, True


def _parse_ai_picks_json(raw_text: str) -> list[dict[str, Any]]:
    picks, _ = _parse_ai_picks_response(raw_text)
    return picks


def _select_with_ai(
    candidates: list[dict[str, Any]],
    *,
    count: int,
    focus: str,
    min_score: float = 0.0,
    is_back_view: bool = False,
    rules_text: str = "",
    gemini_api_key: str,
    gemini_model: str,
    agy_fallback: Callable[[str, list[Path]], str] | None,
    tmp_dir: Path,
    per_clip_target: int = 0,
    clip_groups: dict[str, list[int]] | None = None,
) -> tuple[list[dict[str, Any]], bool, str, str]:
    focus_hint = {
        "portrait": "ƯU TIÊN CHÂN DUNG & BIỂU CẢM: người cười tự nhiên, mở mắt rõ, không nhắm mắt, không há miệng nói dở, không che mặt.",
        "scenic": "ƯU TIÊN CẢNH & DÁNG ĐẸP: ánh sáng đẹp, góc rộng thoáng, bố cục gọn mắt; người quay lưng hay chính diện đều duyệt nếu dáng đẹp & gọn.",
        "auto": "CÂN BẰNG: ảnh nét, vào dáng ổn định, ánh sáng đẹp; nếu thấy mặt phải mở mắt tự nhiên, nếu quay lưng/nghiêng vẫn duyệt cao khi dáng đẹp & tóc gọn.",
    }.get(focus, "Ảnh nét, vào dáng ổn định, ánh sáng đẹp, bố cục hài hòa.")

    backview_note = (
        "\n⚠️ ĐẶC BIỆT (QUAY LƯNG / TOÀN THÂN): Clip này quay từ phía sau hoặc không cận mặt — KHÔNG trừ điểm vì không thấy mặt. Hãy đánh giá cao dáng đứng/bước đi đẹp tự nhiên, tóc & trang phục gọn gàng, khung cảnh thoáng."
        if is_back_view
        else ""
    )
    rules_block = (rules_text or load_photo_taste_rules()).strip()

    sheets = _build_contact_sheets(candidates, max_per_sheet=9)
    if not sheets:
        return [], False, "local", "Không tạo được ảnh lưới ứng viên."

    max_pick = min(count, len(candidates))
    batch_group_note = ""
    if per_clip_target > 0 and clip_groups:
        group_lines = [
            f"Clip {idx + 1} ({Path(rel).name}): {cids}"
            for idx, (rel, cids) in enumerate(clip_groups.items())
        ]
        batch_group_note = (
            f"\n📦 CHẾ ĐỘ GOM ĐA CLIP ({len(clip_groups)} clip trong 1 lượt): "
            f"Mỗi clip dưới đây có nhóm id riêng — với MỖI CLIP, chọn tối đa {per_clip_target} khung hình TỐT NHẤT của riêng clip đó để người dùng duyệt cuối; "
            f"chỉ bỏ qua clip khi toàn bộ khung hình tối đen/nhòe không thể dùng được.\n"
            + " | ".join(group_lines)
            + "\n"
        )
        qty_instruction = (
            f"và chọn tối đa {per_clip_target} ảnh tốt nhất CHO MỖI CLIP (tổng tối đa {max_pick} ảnh) theo Sổ tay Gu Ảnh dưới đây."
        )
    elif min_score >= 8.0:
        qty_instruction = (
            f"và chọn TỐI ĐA {max_pick} tấm THẬT SỰ ĐẠT CHUẨN (>= {min_score:.1f} điểm) theo Sổ tay Gu Ảnh dưới đây. "
            f'TUYỆT ĐỐI KHÔNG lấy thêm ảnh dưới chuẩn để lấp cho đủ số lượng — nếu chỉ có 1-2 tấm đạt chuẩn thì chỉ trả 1-2 tấm; nếu toàn bộ bị lỗi/mờ/tóc rối/nhắm mắt thì trả về `{{"picks": []}}`.'
        )
    elif min_score > 0:
        qty_instruction = (
            f"và chọn TỐI ĐA {max_pick} tấm tốt nhất (>= {min_score:.1f} điểm) theo Sổ tay Gu Ảnh dưới đây để người dùng tự duyệt cuối."
        )
    else:
        qty_instruction = f"và chọn đúng {max_pick} tấm TỐT NHẤT theo đúng Sổ tay Gu Ảnh dưới đây."

    grading_note = (
        "Chấm điểm THẬT KHẮT KHE (đừng nịnh 9+ nếu còn lỗi nhẹ như tóc hơi rối hay tay chưa gọn), reason tiếng Việt <= 14 từ."
        if min_score >= 8.0
        else "Chấm điểm công bằng cho video quay cầm tay đời thường (7.0–7.9 là ảnh ổn/tự nhiên để người dùng chọn; 8.0+ là nổi bật; chỉ dưới 6.0 khi mờ nặng, nhắm mắt xấu hoặc cháy sáng nặng), reason tiếng Việt <= 14 từ."
    )

    valid_cids = [int(c["cid"]) for c in candidates]
    prompt = (
        f"Bạn là biên tập viên ảnh thực tế. Mỗi ô trên ảnh lưới là 1 ứng viên (#01, #02...); "
        f"nếu ở góc dưới bên phải ô có khung nhỏ `ZOOM` thì đó là ảnh phóng to cận mặt từ khung xem trước — HÃY SOI KỸ ĐÔI MẮT, MIỆNG VÀ TÓC CON TRÊN KHUNG ZOOM ĐÓ, đồng thời đánh giá dáng & bố cục trên toàn ô, "
        f"{qty_instruction}\n"
        f"{batch_group_note}"
        f"Tiêu chí chế độ hiện tại: {focus_hint}{backview_note}\n\n"
        f"--- SỔ TAY GU ẢNH CỦA CHỦ KÊNH ---\n{rules_block}\n---\n\n"
        f"Trả về DUY NHẤT JSON hợp lệ theo mẫu:\n"
        f'{{"picks": [{{"id": 3, "score": 8.4, "reason": "Vào dáng gọn, tóc gọn, ánh sáng đẹp"}}]}}\n'
        f"Lưu ý: id là số nguyên trong danh sách {valid_cids}. {grading_note}"
    )

    api_key = str(gemini_api_key or "").strip()
    model_id = str(gemini_model or "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    # Channel 1: Direct Gemini Vision API Key
    if api_key:
        try:
            parts: list[dict[str, Any]] = [{"text": prompt}]
            for jpg_bytes, _ in sheets:
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": "image/jpeg",
                            "data": base64.b64encode(jpg_bytes).decode("ascii"),
                        }
                    }
                )
            gen_cfg: dict[str, Any] = {
                "temperature": 0.25,
                "responseMimeType": "application/json",
            }
            if any(tag in model_id for tag in ("2.5", "3")):
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 512}
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
            resp = requests.post(
                endpoint,
                json={"contents": [{"parts": parts}], "generationConfig": gen_cfg},
                headers={"Content-Type": "application/json"},
                timeout=90,
            )
            if resp.status_code < 400:
                data = resp.json()
                cands = data.get("candidates") or []
                if cands:
                    out_parts = cands[0].get("content", {}).get("parts") or []
                    txt = "\n".join(str(pt.get("text") or "") for pt in out_parts if isinstance(pt, dict) and pt.get("text"))
                    picks, parsed_ok = _parse_ai_picks_response(txt)
                    if parsed_ok and (picks or min_score > 0):
                        return picks, True, "gemini_api", ""
                err_note = "Gemini API không trả kết quả JSON hợp lệ."
            else:
                try:
                    err_msg = resp.json().get("error", {}).get("message") or f"HTTP {resp.status_code}"
                except Exception:
                    err_msg = f"HTTP {resp.status_code}"
                err_note = f"Gemini API lỗi ({err_msg})"
        except Exception as exc:
            err_note = f"Lỗi kết nối Gemini API ({exc})"
    else:
        err_note = "Chưa nhập Gemini API Key."

    # Channel 2: Antigravity CLI fallback if available
    if agy_fallback is not None:
        sheet_paths: list[Path] = []
        try:
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for s_idx, (jpg_bytes, _) in enumerate(sheets, start=1):
                sp = tmp_dir / f"_contact_sheet_{s_idx}.jpg"
                sp.write_bytes(jpg_bytes)
                sheet_paths.append(sp)
            agy_prompt = (
                f"{prompt}\nHãy đọc các file ảnh lưới đính kèm bằng tool read_file theo đúng đường dẫn:\n"
                + "\n".join(str(sp) for sp in sheet_paths)
            )
            txt = agy_fallback(agy_prompt, sheet_paths)
            picks, parsed_ok = _parse_ai_picks_response(txt)
            if parsed_ok and (picks or min_score > 0):
                return picks, True, "agy_cli", ""
        except Exception as exc:
            err_note = f"{err_note} · AGY fallback lỗi ({exc})"
        finally:
            for sp in sheet_paths:
                sp.unlink(missing_ok=True)

    return [], False, "local_fallback", f"{err_note} — đã tự động chấm nét & bố cục Local."


def _apply_privacy_to_single_frame(
    cv2: Any,
    frame: np.ndarray,
    project_root: Path,
    face_engine: Any,
    plate_engine: Any,
    cluster_items: list[tuple[str, np.ndarray]],
    plate_clusters: list[dict[str, Any]],
    plate_ocr: Any,
    cfg: dict[str, Any],
) -> None:
    oh, ow = frame.shape[:2]
    if cfg.get("enabled") and face_engine is not None:
        mode = cfg["mode"]
        sel_ids = set(cfg["selected_face_ids"])
        if mode == "keep_selected" or sel_ids:
            scale = min(1.0, 640.0 / float(max(oh, ow)))
            scan_frame = cv2.resize(frame, (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
            dets = face_engine.detect_and_embed(scan_frame, score_threshold=0.58, min_box_px=18)
            match_thresh = 0.33 if face_engine.use_onnx else 0.74
            padding = float(cfg.get("padding") or 1.25)
            icon_mode = str(cfg.get("icon") or "cool")
            boxes: list[tuple[int, int, int, int, str]] = []
            for d in dets:
                bx, by, bw, bh = d["box"]
                cid, _ = _fp._match_cluster_id(d["emb"], cluster_items, match_thresh) if cluster_items else (None, -1.0)
                should_mask = bool(cid in sel_ids) if mode == "blur_selected" else (True if not sel_ids else not (cid in sel_ids))
                if not should_mask:
                    continue
                cx, cy = (bx + bw * 0.5) / scale, (by + bh * 0.5) / scale
                ew, eh = (bw / scale) * padding, (bh / scale) * padding * 1.06
                x1, y1 = max(0, int(round(cx - ew * 0.5))), max(0, int(round(cy - eh * 0.48)))
                x2, y2 = min(ow, int(round(cx + ew * 0.5))), min(oh, int(round(cy + eh * 0.52)))
                if x2 - x1 >= 6 and y2 - y1 >= 6:
                    boxes.append((x1, y1, x2, y2, "cool" if icon_mode == "random_person" else icon_mode))
            if boxes:
                _fp._apply_roi_mask(cv2, frame, boxes, str(cfg.get("style") or "gaussian"))

    if cfg.get("plate_blur_enabled") and plate_engine is not None:
        pmode = str(cfg.get("plate_blur_mode") or "blur_all")
        sel_pids = set(cfg.get("selected_plate_ids") or [])
        pdets = plate_engine.detect(frame, conf_threshold=0.35, nms_threshold=0.45)
        pboxes: list[tuple[int, int, int, int]] = []
        for pd in pdets:
            should_mask = True
            if pmode != "blur_all":
                pcrop = _fp._extract_plate_crop(frame, pd["cx"], pd["cy"], pd["w"], pd["h"])
                ptxt = plate_ocr.read_text(pcrop) if (plate_ocr is not None and pcrop is not None) else ""
                pemb = _fp._plate_visual_embed(cv2, pcrop) if pcrop is not None else np.zeros((0,), dtype=np.float32)
                pid, _ = _fp._match_plate_cluster_id(ptxt, pemb, plate_clusters)
                should_mask = bool(pid in sel_pids) if pmode == "blur_selected" else (True if not sel_pids else not (pid in sel_pids))
            if not should_mask:
                continue
            ew, eh = float(pd["w"]) * 1.25, float(pd["h"]) * 1.30
            x1 = max(0, int(round(float(pd["cx"]) - ew * 0.5)))
            y1 = max(0, int(round(float(pd["cy"]) - eh * 0.5)))
            x2 = min(ow, int(round(float(pd["cx"]) + ew * 0.5)))
            y2 = min(oh, int(round(float(pd["cy"]) + eh * 0.5)))
            if x2 - x1 >= 8 and y2 - y1 >= 6:
                pboxes.append((x1, y1, x2, y2))
        if pboxes:
            _fp._apply_plate_mask(cv2, frame, pboxes, str(cfg.get("plate_blur_style") or "pixelate"))


def _apply_natural_sharpen(cv2: Any, bgr_img: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """Crisp micro-contrast & unsharp mask on LAB luminance channel without color haloing."""
    lab = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    blur = cv2.GaussianBlur(l_ch, (0, 0), sigmaX=1.2)
    w = 0.55 * float(strength)
    sharp_l = cv2.addWeighted(l_ch, 1.0 + w, blur, -w, 0)
    clahe = cv2.createCLAHE(clipLimit=1.35, tileGridSize=(8, 8))
    clahe_l = clahe.apply(sharp_l)
    final_l = cv2.addWeighted(sharp_l, 0.85, clahe_l, 0.15, 0)
    merged = cv2.merge([final_l, a_ch, b_ch])
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


class _GfpganEngine:
    """Optional GFPGAN v1.4 ONNX face restoration via existing onnxruntime."""

    def __init__(self, model_path: Path) -> None:
        import onnxruntime as ort  # type: ignore

        self.cv2 = _fp._ensure_cv2()
        self._run_lock = threading.Lock()
        avail = ort.get_available_providers()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in avail else ["CPUExecutionProvider"]
        try:
            self.session = ort.InferenceSession(str(model_path), providers=providers)
        except Exception:
            self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.in_h = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], (int, np.integer)) and int(shape[2]) > 0 else 512
        self.in_w = int(shape[3]) if len(shape) == 4 and isinstance(shape[3], (int, np.integer)) and int(shape[3]) > 0 else 512

    def restore_face(self, bgr_crop: np.ndarray) -> np.ndarray:
        cv2 = self.cv2
        ch, cw = bgr_crop.shape[:2]
        resized = cv2.resize(bgr_crop, (self.in_w, self.in_h), interpolation=cv2.INTER_CUBIC)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32)
        tensor = ((rgb / 255.0) - 0.5) / 0.5
        blob = np.transpose(tensor, (2, 0, 1))[None, ...]
        with self._run_lock:
            out = self.session.run(None, {self.input_name: blob})
        if not out:
            return bgr_crop
        arr = np.asarray(out[0], dtype=np.float32)
        if arr.ndim == 4:
            arr = arr[0]
        if arr.shape[0] == 3:
            arr = np.transpose(arr, (1, 2, 0))
        arr = np.clip((arr * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
        restored_bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        if restored_bgr.shape[:2] != (ch, cw):
            restored_bgr = cv2.resize(
                restored_bgr,
                (cw, ch),
                interpolation=cv2.INTER_AREA if cw < self.in_w else cv2.INTER_CUBIC,
            )
        return restored_bgr


def _get_gfpgan_engine() -> _GfpganEngine | None:
    global _GFPGAN_CACHE
    if _GFPGAN_CACHE is not None:
        return _GFPGAN_CACHE
    with _GFPGAN_LOCK:
        if _GFPGAN_CACHE is not None:
            return _GFPGAN_CACHE
        model_p = _fp.FACE_MODEL_DIR / GFPGAN_MODEL_NAME
        if not _fp._download_file(GFPGAN_URLS, model_p, min_bytes=50_000_000):
            print("[BestPhotos WARN] Không tải được model GFPGAN ONNX, chuyển sang tăng nét OpenCV.")
            return None
        try:
            _GFPGAN_CACHE = _GfpganEngine(model_p)
            return _GFPGAN_CACHE
        except Exception as exc:
            print(f"[BestPhotos WARN] Không khởi tạo được GFPGAN ONNX ({exc}).")
            return None


def enhance_photo_frame(
    cv2: Any,
    bgr_img: np.ndarray,
    *,
    enhance_mode: str = "none",
    face_engine: Any = None,
) -> tuple[np.ndarray, str]:
    mode = str(enhance_mode or "none").strip()
    if mode not in ("none", "sharpen", "ai_face"):
        mode = "none"
    if mode == "none":
        return bgr_img, "none"
    if mode == "sharpen":
        return _apply_natural_sharpen(cv2, bgr_img, strength=1.0), "sharpen"

    # mode == "ai_face": mild natural sharpen overall + GFPGAN face restore blended naturally
    gfp = _get_gfpgan_engine()
    if gfp is None:
        return _apply_natural_sharpen(cv2, bgr_img, strength=1.0), "sharpen"

    out_img = _apply_natural_sharpen(cv2, bgr_img, strength=0.55)
    feng = face_engine if face_engine is not None else _fp._FaceEngine()
    oh, ow = out_img.shape[:2]
    scale = min(1.0, 640.0 / float(max(oh, ow)))
    scan_fr = (
        cv2.resize(out_img, (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))), interpolation=cv2.INTER_AREA)
        if scale < 1.0
        else out_img
    )
    dets = feng.detect_and_embed(scan_fr, score_threshold=0.52, min_box_px=16)
    for d in dets:
        bx, by, bw, bh = d["box"]
        cx = (bx + bw * 0.5) / scale
        cy = (by + bh * 0.48) / scale
        side = max(bw / scale, bh / scale) * 1.68
        x1 = max(0, int(round(cx - side * 0.5)))
        y1 = max(0, int(round(cy - side * 0.5)))
        x2 = min(ow, int(round(cx + side * 0.5)))
        y2 = min(oh, int(round(cy + side * 0.5)))
        rw, rh = x2 - x1, y2 - y1
        if rw < 16 or rh < 16:
            continue
        crop = out_img[y1:y2, x1:x2]
        sq = max(rw, rh)
        sq_crop = crop if rw == rh else cv2.resize(crop, (sq, sq), interpolation=cv2.INTER_CUBIC)
        restored_sq = gfp.restore_face(sq_crop)
        restored = restored_sq if restored_sq.shape[:2] == (rh, rw) else cv2.resize(restored_sq, (rw, rh), interpolation=cv2.INTER_CUBIC)
        # Blend 72% GFPGAN + 28% original with feathered elliptical mask for natural identity
        blended_face = cv2.addWeighted(restored, 0.72, crop, 0.28, 0)
        mask = np.zeros((rh, rw), dtype=np.float32)
        cv2.ellipse(mask, (rw // 2, rh // 2), (max(2, int(rw * 0.44)), max(2, int(rh * 0.45))), 0, 0, 360, 1.0, -1)
        fk = max(7, (min(rw, rh) // 5) | 1)
        mask = cv2.GaussianBlur(mask, (fk, fk), 0)[:, :, None]
        comp = blended_face.astype(np.float32) * mask + crop.astype(np.float32) * (1.0 - mask)
        out_img[y1:y2, x1:x2] = np.clip(comp, 0, 255).astype(np.uint8)
    return out_img, "ai_face"


def _score_fullres_for_peak(cv2: Any, frame: np.ndarray, face_engine: Any) -> float:
    oh, ow = frame.shape[:2]
    scale = min(1.0, 640.0 / float(max(oh, ow)))
    small = (
        cv2.resize(frame, (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))), interpolation=cv2.INTER_AREA)
        if scale < 1.0
        else frame
    )
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    full_lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if face_engine is not None:
        try:
            dets = face_engine.detect_and_embed(small, score_threshold=0.55, min_box_px=16)
        except Exception:
            dets = []
        if dets:
            best_lap = 0.0
            sh, sw = small.shape[:2]
            for d in dets:
                bx, by, bw, bh = d["box"]
                fx1, fy1 = max(0, int(round(bx))), max(0, int(round(by)))
                fx2, fy2 = min(sw, int(round(bx + bw))), min(sh, int(round(by + bh)))
                if fx2 - fx1 >= 8 and fy2 - fy1 >= 8:
                    best_lap = max(best_lap, float(cv2.Laplacian(gray[fy1:fy2, fx1:fx2], cv2.CV_64F).var()))
            if best_lap > 0.0:
                base_sc = best_lap * 0.75 + full_lap * 0.25
                expr = _analyze_face_expression(cv2, small)
                if expr.get("checked"):
                    if expr["eye_blink"] > 0.45:
                        base_sc *= 0.40
                    if expr["jaw_open"] > 0.48:
                        base_sc *= 0.65
                return base_sc
    return full_lap


def _extract_sharpest_near_frame(
    cv2: Any,
    cap: Any,
    target_fi: int,
    *,
    total_frames: int,
    face_engine: Any = None,
    radius: int = 5,
) -> tuple[np.ndarray | None, int]:
    """Seek slightly before target_fi and pick the sharpest frame inside +-radius window to dodge VFR/motion blur."""
    start_fi = max(0, int(target_fi) - radius)
    end_fi = int(target_fi) + radius
    if total_frames > 0:
        end_fi = min(total_frames - 1, end_fi)
    cap.set(cv2.CAP_PROP_POS_FRAMES, float(start_fi))
    best_frame: np.ndarray | None = None
    best_fi = int(target_fi)
    best_score = -1.0
    n_read = max(1, end_fi - start_fi + 1)
    for offset in range(n_read):
        ok, fr = cap.read()
        if not ok or fr is None:
            break
        cur_fi = start_fi + offset
        if radius==0:
            return fr,cur_fi
        sc = _score_fullres_for_peak(cv2, fr, face_engine)
        if sc > best_score or best_frame is None:
            best_score = sc
            best_frame = fr
            best_fi = cur_fi
    return best_frame, best_fi


@_album_writer
def enhance_best_photo(
    project_root: Path,
    filename: str,
    *,
    enhance_mode: str = "ai_face",
) -> dict[str, Any]:
    clean_name = Path(str(filename or "").strip()).name
    if not clean_name or not re.match(r"^[a-zA-Z0-9_.-]+$", clean_name):
        raise ValueError("Tên file ảnh không hợp lệ.")
    out_dir = _best_photos_dir(project_root).resolve()
    target_fp = (out_dir / clean_name).resolve()
    if not target_fp.is_relative_to(out_dir) or not target_fp.exists() or not target_fp.is_file():
        raise FileNotFoundError("Không tìm thấy file ảnh cần xử lý.")

    orig_dir = (out_dir / "_orig").resolve()
    orig_dir.mkdir(parents=True, exist_ok=True)
    orig_fp = (orig_dir / clean_name).resolve()
    if any(p["filename"]==clean_name and p.get("before_hdr") for p in load_best_photos_state(project_root)["photos"]):
        raise ValueError("Hoàn tác màu HDR trước khi tăng nét.")
    if not orig_fp.exists():
        shutil.copy2(target_fp, orig_fp)

    mode = str(enhance_mode or "ai_face").strip()
    if mode not in ("none", "sharpen", "ai_face"):
        mode = "ai_face"

    cv2 = _fp._ensure_cv2()
    raw_bytes = np.fromfile(str(orig_fp), dtype=np.uint8)
    src_img = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
    if src_img is None:
        raise RuntimeError("Không đọc được dữ liệu ảnh gốc.")

    thumb_fp = (_thumbs_dir(project_root) / clean_name).resolve()
    if mode == "none":
        shutil.copy2(orig_fp, target_fp)
        applied = "none"
        _write_thumb_jpg(cv2, src_img, thumb_fp)
    else:
        enh_img, applied = enhance_photo_frame(cv2, src_img, enhance_mode=mode)
        ok_enc, buf = cv2.imencode(".jpg", enh_img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        if not ok_enc:
            raise RuntimeError("Không lưu được ảnh sau khi làm nét.")
        target_fp.write_bytes(buf.tobytes())
        _write_thumb_jpg(cv2, enh_img, thumb_fp)

    now_ts = int(time.time())
    cur = load_best_photos_state(project_root)
    new_sz = int(target_fp.stat().st_size)
    for item in cur.get("photos") or []:
        if item.get("filename") == clean_name:
            item["enhanced"] = applied
            item["size_bytes"] = new_sz
            item["updated_at"] = now_ts
    cur["updated_at"] = now_ts
    _write_manifest(project_root, cur)
    return cur


def _sanitize_clip_stem(clip_rel: str) -> str:
    stem = Path(clip_rel).stem
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_")
    return safe[:36] or "clip"


@_album_writer
def nudge_best_photo(
    project_root: Path,
    filename: str,
    delta_sec: float = 0.2,
) -> dict[str, Any]:
    """Shift a previously extracted photo by delta_sec (+-0.2s) directly from its source clip."""
    clean_name = Path(str(filename or "").strip()).name
    if not clean_name or not re.match(r"^[a-zA-Z0-9_.-]+$", clean_name):
        raise ValueError("Tên file ảnh không hợp lệ.")

    project_root = Path(project_root)
    cur = load_best_photos_state(project_root)
    photos = cur.get("photos") or []
    target_item = next((x for x in photos if x.get("filename") == clean_name), None)
    if target_item is None:
        raise FileNotFoundError("Không tìm thấy metadata của ảnh cần chỉnh thời điểm.")

    if target_item.get("privacy",cur["apply_privacy"]):
        raise ValueError("Ảnh có quyền riêng tư. Tách lại kèm che mặt hoặc biển số để đổi thời điểm.")
    if target_item.get("before_hdr"):
        raise ValueError("Hoàn tác màu HDR trước khi đổi khoảnh khắc.")
    clip_rel = str(target_item.get("clip_rel") or target_item.get("clip_name") or "").strip()
    src_clips = _collect_source_videos(project_root, selected_clips=[clip_rel]) if clip_rel else []
    if not src_clips:
        raise FileNotFoundError(f"Không tìm thấy video gốc `{clip_rel}` trong 02_video_tho.")
    clip_path = src_clips[0][0]

    cv2 = _fp._ensure_cv2()
    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được video gốc `{clip_path.name}`.")
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps < 1.0 or fps > 120.0:
            fps = 30.0
        cur_ts = float(target_item.get("timestamp_sec") or 0.0)
        new_ts = max(0.0, cur_ts + float(delta_sec))
        if total_frames > 0:
            max_ts = max(0.0, (total_frames - 1) / fps)
            new_ts = min(max_ts, new_ts)
        target_fi = max(0, int(round(new_ts * fps)))
        vf = pf.hdr_filter(clip_path)
        if vf:
            cap.release()
            full_frame = pf.one(clip_path,target_fi,vf)
        else:
            full_frame,_ = _extract_sharpest_near_frame(cv2,cap,target_fi,total_frames=total_frames,radius=0)
        new_ts = target_fi/fps
    finally:
        cap.release()

    if full_frame is None:
        raise RuntimeError("Không trích xuất được khung hình tại thời điểm mới.")

    out_dir = _best_photos_dir(project_root).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    target_fp = (out_dir / clean_name).resolve()
    orig_dir = (out_dir / "_orig").resolve()
    orig_dir.mkdir(parents=True, exist_ok=True)
    orig_fp = (orig_dir / clean_name).resolve()

    ok_orig, orig_buf = cv2.imencode(".jpg", full_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok_orig:
        raise RuntimeError("Không mã hóa được ảnh mới.")
    orig_fp.write_bytes(orig_buf.tobytes())

    thumb_fp = (_thumbs_dir(project_root) / clean_name).resolve()
    enh_mode = str(target_item.get("enhanced") or "none").strip()
    if enh_mode in ("sharpen", "ai_face"):
        enh_img, applied_enh = enhance_photo_frame(cv2, full_frame, enhance_mode=enh_mode)
        ok_enh, enh_buf = cv2.imencode(".jpg", enh_img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        target_fp.write_bytes(enh_buf.tobytes() if ok_enh else orig_buf.tobytes())
        _write_thumb_jpg(cv2, enh_img if ok_enh else full_frame, thumb_fp)
    else:
        applied_enh = "none"
        target_fp.write_bytes(orig_buf.tobytes())
        _write_thumb_jpg(cv2, full_frame, thumb_fp)

    now_ts = int(time.time())
    fh, fw = full_frame.shape[:2]
    target_item.update(frame_idx=target_fi,color_profile=pf.PROFILE if vf else "sdr")
    target_item["timestamp_sec"] = round(float(new_ts), 2)
    target_item["timestamp_str"] = _format_ts_str(float(new_ts))
    target_item["width"] = int(fw)
    target_item["height"] = int(fh)
    target_item["enhanced"] = applied_enh
    target_item["size_bytes"] = int(target_fp.stat().st_size)
    target_item["updated_at"] = now_ts

    cur["updated_at"] = now_ts
    _write_manifest(project_root, cur)
    return cur


def _unique_photo_filename(fname: str, used_names: set[str]) -> str:
    clean = Path(str(fname or "photo.jpg")).name
    if clean.lower() not in used_names:
        used_names.add(clean.lower())
        return clean
    stem = Path(clean).stem
    ext = Path(clean).suffix or ".jpg"
    m = re.match(r"^(.+?)_(\d+)$", stem)
    base, start_n = (m.group(1), int(m.group(2)) + 1) if m else (stem, 2)
    n = max(2, start_n)
    while True:
        cand = f"{base}_{n:02d}{ext}"
        if cand.lower() not in used_names:
            used_names.add(cand.lower())
            return cand
        n += 1


@_album_writer
def extract_best_photos(
    project_root: Path,
    *,
    count: int = 10,
    speed: str = "balanced",
    count_mode: str = "per_video",
    save_mode: str = "replace_selected",
    min_score: float = 7.5,
    focus: str = "auto",
    selected_clips: list[str] | None = None,
    use_ai: bool = True,
    apply_privacy: bool = False,
    enhance_mode: str = "none",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
    agy_fallback: Callable[[str, list[Path]], str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    def _rep(pct: int, msg: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb(int(pct), str(msg))
            except Exception:
                pass

    project_root = Path(project_root)
    count = max(1, min(50, int(count or 10)))
    hero_mode = count_mode == "best_per_video"
    count_mode = count_mode if count_mode in ("total", "best_per_video") else "per_video"
    if hero_mode:
        count = 1
        min_score = 0.0 if (min_score is not None and float(min_score) <= 0.0) else float(min_score if min_score is not None else 6.5)
    save_mode_clean = str(save_mode or "replace_selected").strip()
    if save_mode_clean not in ("replace_selected", "append", "replace_all", "improve"):
        save_mode_clean = "replace_selected"
    save_mode = save_mode_clean
    if save_mode == "improve" and not hero_mode:
        raise ValueError("Tìm ảnh đẹp hơn chỉ dùng với chế độ Đẹp nhất từng video.")
    try:
        ms_val = float(min_score if min_score is not None else 7.5)
    except (TypeError, ValueError):
        ms_val = 7.5
    min_score = 0.0 if ms_val <= 0.0 else round(max(5.0, min(9.5, ms_val)), 1)
    if speed not in ("fast","balanced","deep"):
        raise ValueError("Chế độ tuyển ảnh không hợp lệ.")
    if speed=="fast":
        use_ai=False
    taste = {"event":"Ưu tiên trang phục, ảnh nhóm cân đối, không chồng mặt, khoảnh khắc sự kiện.", "couple":"Ưu tiên tương tác tự nhiên giữa hai người.",
             "family":"Ưu tiên khoảnh khắc gia đình, kiểm tra biểu cảm tất cả gương mặt.",
             "candid":"Ưu tiên cảm xúc tự nhiên, tránh miệng đang nói dở.",
             "travel":"Cân bằng người và địa điểm, đa dạng bối cảnh.",
             "cinema":"Ưu tiên ánh sáng, chiều sâu và bố cục điện ảnh."}.get(focus,"")
    scan_focus = focus

    videos = _collect_source_videos(project_root, selected_clips=selected_clips)
    if not videos:
        raise RuntimeError("Không có video thô nào trong `02_video_tho` để trích xuất ảnh đẹp.")

    _rep(5, "Đang khởi tạo bộ chấm nét, ổn định dáng & Sổ tay Gu Ảnh...")
    rules_text = load_photo_taste_rules() + "\n" + taste + "\nMỗi khoảnh khắc chỉ lấy một dáng, ưu tiên đa dạng cảnh và biểu cảm. Xét tất cả chủ thể chính, nét mắt, nụ cười, tóc che mặt, tay chân bị cắt, người đi ngang và da mất chi tiết. Tránh nhắm mắt vô tình hoặc đang nói dở. Giữa hai khung hình cùng khoảnh khắc, ưu tiên cử chỉ và biểu cảm tự nhiên hơn độ nét chênh nhẹ. Trừ điểm nếu chủ thể chính cháy da, tóc che mắt hoặc bị cắt ở khớp. Cho phép cười lớn, quay lưng hoặc nhắm mắt có chủ ý."
    ws_tmp = project_root / "04_workspace" / "_best_photos_tmp"

    selected_entries: list[tuple[dict[str, Any], float, str, str]] = []
    skipped_clips: list[dict[str, str]] = []
    ai_used = False
    ai_channel = "local"
    ai_note = ""

    reserves = set()
    existing = load_best_photos_state(project_root)["photos"]
    locked = {(p.get("clip_rel"), p.get("timestamp_sec")) for p in existing
              if p.get("selection") == "favorite" or save_mode in ("append", "improve")}
    rejected_moments = {}
    if hero_mode:
        cv2 = _fp._ensure_cv2()
        out_dir = _best_photos_dir(project_root).resolve()
        for photo in existing:
            timestamp = photo.get("timestamp_sec")
            if photo.get("selection") != "hidden" or not isinstance(timestamp, (float, int)):
                continue
            fingerprint = None
            try:
                thumb = ensure_best_photo_thumb(project_root, photo["filename"])
                if thumb.resolve().is_relative_to(out_dir):
                    gray = cv2.imdecode(np.fromfile(thumb, np.uint8), cv2.IMREAD_GRAYSCALE)
                    if gray is not None:
                        fingerprint = _photo_fingerprint(cv2, gray)
            except (OSError, ValueError, cv2.error):
                pass
            rejected_moments.setdefault(photo.get("clip_rel"), []).append((timestamp, fingerprint))
    existing_picks = {p.get("clip_rel") for p in existing if p.get("selection", "picked") in ("picked", "favorite")}
    previous_main = {}
    for photo in existing:
        if photo.get("selection", "picked") in ("picked", "favorite"):
            rel = photo.get("clip_rel")
            previous_main[rel] = max(previous_main.get(rel, 0), float(photo.get("score") or 0))

    use_batched_multi_clip = count_mode != "total" and use_ai and len(videos) > 1
    if use_batched_multi_clip:
        target = 2 if hero_mode else count
        per_clip_pool = 3 if hero_mode else min(4, max(3, count + 1))
        scanned_clips: list[tuple[str, list[dict[str, Any]], bool]] = []
        next_cid = 1
        for gi, v in enumerate(videos):
            rel = v[1]
            if hero_mode and save_mode == "append" and rel in existing_picks:
                continue
            _rep(5 + int(35 * gi / max(1, len(videos))), f"Quét Local clip {gi + 1}/{len(videos)}")
            cands, back = _collect_candidates([v], pool_size=per_clip_pool, focus=scan_focus, speed=speed)
            if hero_mode:
                cands = [candidate for candidate in cands if _keep_photo_candidate(candidate, rejected_moments)]
            if not cands:
                skipped_clips.append({"clip": rel, "reason": "Không tìm được khung hình đủ rõ"})
                continue
            for c in cands:
                c["cid"] = next_cid
                next_cid += 1
            scanned_clips.append((rel, cands, bool(back)))

        # Pack clips into chunks of <= 27 candidates (~9 clips x 3 frames = 1 AI Vision call)
        chunks: list[list[tuple[str, list[dict[str, Any]], bool]]] = []
        cur_chunk: list[tuple[str, list[dict[str, Any]], bool]] = []
        cur_len = 0
        for entry in scanned_clips:
            c_len = len(entry[1])
            if cur_chunk and cur_len + c_len > 27:
                chunks.append(cur_chunk)
                cur_chunk = []
                cur_len = 0
            cur_chunk.append(entry)
            cur_len += c_len
        if cur_chunk:
            chunks.append(cur_chunk)

        for chi, chunk in enumerate(chunks):
            batch = [c for _, cands, _ in chunk for c in cands]
            clip_groups = {rel: [int(c["cid"]) for c in cands] for rel, cands, _ in chunk}
            any_back = any(b for _, _, b in chunk)
            _rep(
                42 + int(30 * chi / max(1, len(chunks))),
                f"AI gom {len(chunk)} clip · cụm {chi + 1}/{len(chunks)} ({len(batch)} ảnh)",
            )
            picks, used, channel, _note = _select_with_ai(
                batch,
                count=min(len(batch), len(chunk) * target),
                focus=scan_focus,
                min_score=min_score,
                is_back_view=any_back,
                rules_text=rules_text,
                gemini_api_key=gemini_api_key,
                gemini_model=gemini_model,
                agy_fallback=agy_fallback,
                tmp_dir=ws_tmp,
                per_clip_target=target,
                clip_groups=clip_groups,
            )
            if used:
                ai_used, ai_channel = True, channel
            elif not ai_note:
                ai_note = "Một số ảnh chỉ được chấm kỹ thuật local. Chưa xác nhận biểu cảm."
            scores = {int(pk["id"]): pk for pk in picks}

            for rel, cands, _ in chunk:
                winners = []
                for c in cands:
                    pk = scores.get(int(c["cid"]))
                    if used and not pk and min_score:
                        continue
                    if used and pk:
                        score, reason = float(pk["score"]), str(pk.get("reason") or "")
                    else:
                        score = round(min(9.0, max(5.8, 5.4 + c["local_score"] * 3.8)), 1)
                        reason = "Local · độ nét, ánh sáng và bố cục"
                    if min_score <= score <= 10 and (c["clip_rel"], c["timestamp_sec"]) not in locked:
                        winners.append((c, score, reason))
                winners.sort(key=lambda row: (row[1], row[0]["local_score"]), reverse=True)
                if hero_mode and winners:
                    best = winners[0]
                    previous_score = previous_main.get(rel)
                    if save_mode == "improve" and previous_score and best[1] < previous_score + 0.3 - 1e-6:
                        continue
                    alternates = [
                        row for row in winners[1:]
                        if row[1] >= max(8.0, best[1] - 0.4) and abs(row[0]["timestamp_sec"] - best[0]["timestamp_sec"]) >= 2
                    ]
                    winners = _diverse([best, *alternates], target)
                # Soft-floor reserve when min_score <= 7.0 so human reviewers never leave empty-handed
                if not winners and min_score <= 7.0 and not any(l_rel == rel for l_rel, _ in locked):
                    unlocked_cands = [
                        c for c in cands
                        if float(c.get("local_score") or 0.0) >= 0.25 and (c["clip_rel"], c["timestamp_sec"]) not in locked
                    ]
                    if unlocked_cands:
                        best_local = max(unlocked_cands, key=lambda x: float(x.get("local_score") or 0.0))
                        local_sc = round(min(6.9, max(5.5, 5.4 + float(best_local.get("local_score") or 0.0) * 3.0)), 1)
                        reserves.add(id(best_local))
                        winners = [(best_local, local_sc, "Dự phòng · Local (dưới ngưỡng, để bạn tự chọn)")]
                if not winners and not any(l_rel == rel for l_rel, _ in locked):
                    skipped_clips.append({"clip": rel, "reason": f"Không có ảnh mới đạt {min_score:.1f} điểm"})
                for idx, (c, score, reason) in enumerate(winners[:target]):
                    stem = _sanitize_clip_stem(c["clip_rel"])
                    if idx >= count:
                        reserves.add(id(c))
                    selected_entries.append((c, score, reason, f"{stem}_{idx + 1:02d}.jpg"))
        groups = []
    else:
        groups = [[v] for v in videos] if count_mode != "total" else [videos]
    for gi, group in enumerate(groups):
        album = count_mode == "total"
        if hero_mode and save_mode == "append" and group[0][1] in existing_picks:
            continue
        limit = max(18, count * 3, len(group)) if album else max(15 if hero_mode else 9, count*2)
        _rep(6 + int(64*gi/len(groups)), f"Đang xét nhóm {gi+1}/{len(groups)}")
        candidates, back = _collect_candidates(group,pool_size=limit,focus=scan_focus,speed=speed,
                                                progress_cb=progress_cb if album else None)
        if hero_mode:
            candidates = [candidate for candidate in candidates
                          if _keep_photo_candidate(candidate, rejected_moments)]
        if not candidates:
            if not album:
                skipped_clips.append({"clip": group[0][1], "reason": "Không tìm được khung hình đủ rõ"})
            continue
        target = 2 if hero_mode else count + (min(6,count//2) if album and min_score else 0)
        winners = []
        # Each distinct clip gets a chance, including those at the end of the project.
        for start in range(0,len(candidates),27):
            batch = candidates[start:start+27]
            picks, used, channel, note = [], False, "local", ""
            if use_ai:
                _rep(50 + int(20*start/len(candidates)) if album else 6+int(64*gi/len(groups)),
                     f"AI xét ảnh {start+1}–{start+len(batch)} / {len(candidates)}")
                picks, used, channel, note = _select_with_ai(batch,count=min(target,len(batch)),
                    focus=scan_focus,min_score=min_score,is_back_view=back,rules_text=rules_text,
                    gemini_api_key=gemini_api_key,gemini_model=gemini_model,agy_fallback=agy_fallback,tmp_dir=ws_tmp)
                if used:
                    ai_used, ai_channel = True, channel
                elif not ai_note:
                    ai_note = "Một số ảnh chỉ được chấm kỹ thuật local. Chưa xác nhận biểu cảm."
            scores = {int(pk["id"]):pk for pk in picks}
            for c in batch:
                pk = scores.get(c["cid"])
                if used and not pk and min_score:
                    continue
                if used and pk:
                    score, reason = float(pk["score"]), str(pk.get("reason") or "")
                else:
                    score = round(min(9.0,max(5.8,5.4+c["local_score"]*3.8)),1)
                    reason = "Local · độ nét, ánh sáng và bố cục"
                if min_score <= score <= 10 and (c["clip_rel"],c["timestamp_sec"]) not in locked:
                    winners.append((c,score,reason))
        # Compare finalists across batches once, bounded to three sheets.
        winners.sort(key=lambda row: (row[1], row[0]["local_score"]), reverse=True)
        if use_ai and album and len(candidates)>27 and count<len(winners) and target<=27 and ai_used:
            finalists = _diverse(winners,27) if min_score else winners[:27]
            picks, used, _, _ = _select_with_ai([v[0] for v in finalists],count=target,
                focus=scan_focus,min_score=min_score,is_back_view=back,rules_text=rules_text,
                gemini_api_key=gemini_api_key,gemini_model=gemini_model,agy_fallback=agy_fallback,tmp_dir=ws_tmp)
            if used and min_score:
                scores = {int(pk["id"]):pk for pk in picks if min_score<=float(pk["score"])<=10}
                winners = [(c,float(scores[c["cid"]]["score"]),str(scores[c["cid"]].get("reason","")))
                           for c,_,_ in finalists if c["cid"] in scores]
                winners.sort(key=lambda row: (row[1], row[0]["local_score"]), reverse=True)
        if hero_mode and winners:
            best = winners[0]
            previous_score = previous_main.get(group[0][1])
            if save_mode == "improve" and previous_score and best[1] < previous_score + .3 - 1e-6:
                continue
            alternates = [row for row in winners[1:] if row[1] >= max(8.0, best[1] - .4)
                          and abs(row[0]["timestamp_sec"] - best[0]["timestamp_sec"]) >= 2]
            winners = _diverse([best, *alternates], target)
        elif album and min_score:
            winners = _diverse(winners,target)
        # Soft-floor reserve for local / <= 7.0 threshold so usable clips are never discarded blankly
        if not winners and not album and min_score <= 7.0 and not any(rel == group[0][1] for rel, _ in locked):
            unlocked_cands = [
                c for c in candidates
                if float(c.get("local_score") or 0.0) >= 0.25 and (c["clip_rel"], c["timestamp_sec"]) not in locked
            ]
            if unlocked_cands:
                best_local = max(unlocked_cands, key=lambda x: float(x.get("local_score") or 0.0))
                local_sc = round(min(6.9, max(5.5, 5.4 + float(best_local.get("local_score") or 0.0) * 3.0)), 1)
                reserves.add(id(best_local))
                winners = [(best_local, local_sc, "Dự phòng · Local (dưới ngưỡng, để bạn tự chọn)")]
        if not winners and not album and not any(rel == group[0][1] for rel, _ in locked):
            skipped_clips.append({"clip": group[0][1], "reason": f"Không có ảnh mới đạt {min_score:.1f} điểm"})
        for idx,(c,score,reason) in enumerate(winners[:target]):
            stem = "photo" if album else _sanitize_clip_stem(c["clip_rel"])
            if idx >= count:
                reserves.add(id(c))
            selected_entries.append((c,score,reason,f"{stem}_{idx+1:02d}.jpg"))

    if skipped_clips:
        skip_msg = f"Đã bỏ qua {len(skipped_clips)} clip không đạt >= {min_score:.1f}đ ({', '.join(row['clip'] for row in skipped_clips[:3])}{'...' if len(skipped_clips) > 3 else ''})"
        ai_note = f"{ai_note} · {skip_msg}".strip(" ·") if ai_note else skip_msg

    if not selected_entries:
        if min_score > 0 or locked:
            prev_st = load_best_photos_state(project_root)
            zero_msg = f"Không có ảnh mới đạt ngưỡng {min_score:.1f}đ. Đã giữ nguyên ảnh cũ."
            _rep(100, zero_msg)
            return {
                "ok": True,
                "new_count": 0,
                **prev_st,
                "skipped_clips": skipped_clips,
                "ai_used": ai_used,
                "ai_channel": ai_channel,
                "ai_note": zero_msg,
                "min_score": float(min_score),
            }
        raise RuntimeError("Không trích xuất được ảnh nào từ các video đã chọn.")

    _rep(76, f"Đang xuất {len(selected_entries)} ảnh độ phân giải gốc (JPG 95%)...")

    priv_state = _fp.load_face_privacy_state(project_root) if apply_privacy else {}
    priv_cfg = _fp.normalize_face_config(priv_state.get("config")) if apply_privacy else {}
    priv_face_eng = _fp._FaceEngine() if (apply_privacy and priv_cfg.get("enabled")) else None
    priv_plate_eng = _fp._get_plate_engine() if (apply_privacy and priv_cfg.get("plate_blur_enabled")) else None
    priv_plate_ocr = (
        _fp._get_plate_ocr_engine()
        if (apply_privacy and priv_cfg.get("plate_blur_enabled") and priv_cfg.get("plate_blur_mode") != "blur_all")
        else None
    )
    priv_face_items: list[tuple[str, np.ndarray]] = []
    priv_plate_items: list[dict[str, Any]] = []
    if apply_privacy:
        for f in priv_state.get("faces") or []:
            fid = str(f.get("id") or "").strip()
            emb_l = f.get("embedding")
            if fid and isinstance(emb_l, list) and emb_l:
                priv_face_items.append((fid, _fp._l2_norm(np.array(emb_l, dtype=np.float32))))
        for pl in priv_state.get("plates") or []:
            pid = str(pl.get("id") or "").strip()
            ptxt = re.sub(r"[^A-Z0-9]", "", str(pl.get("plate_text") or "").upper())
            emb_l = pl.get("embedding")
            evec = _fp._l2_norm(np.array(emb_l, dtype=np.float32)) if isinstance(emb_l, list) and emb_l else np.zeros((0,), dtype=np.float32)
            if pid and (len(ptxt) >= 4 or evec.size > 0):
                priv_plate_items.append({"id": pid, "plate_text": ptxt, "emb": evec})

    out_dir = _best_photos_dir(project_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    orig_dir = out_dir / "_orig"
    thumbs_dir = _thumbs_dir(project_root)
    prev_state = load_best_photos_state(project_root)
    prev_photos = list(prev_state.get("photos") or [])

    processed = {c["clip_rel"].lower() for c,_,_,_ in selected_entries}
    kept_photos, replaced = [], []
    for old in prev_photos:
        replace = save_mode == "replace_all" or (save_mode == "replace_selected" and
                    str(old.get("clip_rel") or "").lower() in processed)
        if (save_mode == "improve" and old.get("selection", "picked") == "picked"
                and str(old.get("clip_rel") or "").lower() in processed):
            kept_photos.append({**old, "selection": "reserve"})
        else:
            (replaced if replace and old.get("selection") != "favorite" else kept_photos).append(old)
    used_names = {p.name.lower() for folder in (out_dir,orig_dir,thumbs_dir,out_dir/"_before_hdr") for p in folder.glob("*.jpg")}
    unique_entries: list[tuple[dict[str, Any], float, str, str]] = []
    for cand, sc, reason, raw_fname in selected_entries:
        unique_entries.append((cand, sc, reason, _unique_photo_filename(raw_fname, used_names)))
    selected_entries = unique_entries

    enh_mode = str(enhance_mode or "none").strip()
    if enh_mode not in ("none", "sharpen", "ai_face"):
        enh_mode = "none"
    peak_face_eng = _fp._FaceEngine() if (focus in ("auto", "portrait") or enh_mode == "ai_face") else None

    cv2 = _fp._ensure_cv2()
    by_video: dict[Path, list[tuple[int, dict[str, Any], float, str, str]]] = {}
    for rank, (cand, sc, reason, fname) in enumerate(selected_entries, start=1):
        by_video.setdefault(cand["video_path"], []).append((rank, cand, sc, reason, fname))

    extracted_by_rank: dict[int, dict[str, Any]] = {}
    done_cnt = 0
    for vp, jobs in by_video.items():
        hdr_source = None
        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            continue
        try:
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            vid_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            if vid_fps < 1.0 or vid_fps > 120.0:
                vid_fps = 30.0
            vf = pf.hdr_filter(vp)
            if vf:
                cap.release()
                hdr_source = pf.frames(vp,[c["frame_idx"] for _,c,*_ in jobs],vf)
            for rank, cand, sc, reason, fname in sorted(jobs, key=lambda x: x[1]["frame_idx"]):
                fi = int(cand["frame_idx"])
                if vf:
                    picked_fi, full_frame = next(hdr_source)
                    if picked_fi != fi:
                        raise RuntimeError("Sai thứ tự khung hình HDR.")
                else:
                    burst_r = max(3, min(8, int(round(vid_fps * 0.28))))
                    full_frame, picked_fi = _extract_sharpest_near_frame(
                        cv2, cap, fi, total_frames=total_frames, face_engine=peak_face_eng, radius=burst_r)
                if full_frame is None:
                    raise RuntimeError("Không đọc lại được frame đã chọn. Giữ nguyên album cũ.")
                if apply_privacy and (priv_face_eng is not None or priv_plate_eng is not None):
                    _apply_privacy_to_single_frame(
                        cv2,
                        full_frame,
                        project_root,
                        priv_face_eng,
                        priv_plate_eng,
                        priv_face_items,
                        priv_plate_items,
                        priv_plate_ocr,
                        priv_cfg,
                    )
                applied_enh = "none"
                if enh_mode != "none":
                    full_frame, applied_enh = enhance_photo_frame(
                        cv2,
                        full_frame,
                        enhance_mode=enh_mode,
                        face_engine=peak_face_eng,
                    )
                out_fp = out_dir / fname
                thumb_fp = thumbs_dir / fname
                fh, fw = full_frame.shape[:2]
                ts_val = round(float(picked_fi) / vid_fps, 2)
                ok_enc, buf = cv2.imencode(".jpg", full_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                if ok_enc:
                    out_fp.write_bytes(buf.tobytes())
                    _write_thumb_jpg(cv2, full_frame, thumb_fp)
                    now_item_ts = int(time.time())
                    extracted_by_rank[rank] = {
                        "filename": fname,
                        "frame_idx":int(picked_fi),
                        "color_profile":pf.PROFILE if vf else "sdr",
                        "privacy":bool(apply_privacy),
                        "selection": "reserve" if id(cand) in reserves else "picked",
                        "rank": int(rank),
                        "score": float(sc),
                        "reason": reason,
                        "enhanced": applied_enh,
                        "clip_rel": cand["clip_rel"],
                        "clip_name": cand["clip_name"],
                        "timestamp_sec": float(ts_val),
                        "timestamp_str": _format_ts_str(float(ts_val)),
                        "width": int(fw),
                        "height": int(fh),
                        "size_bytes": int(out_fp.stat().st_size),
                        "updated_at": now_item_ts,
                    }
                done_cnt += 1
                pct = 76 + int(round((done_cnt / float(max(1, len(selected_entries)))) * 22))
                _rep(pct, f"Đang xuất ảnh {done_cnt}/{len(selected_entries)}...")
        finally:
            cap.release()
            if hdr_source is not None:
                hdr_source.close()

    new_photos = [extracted_by_rank[r] for r in sorted(extracted_by_rank.keys())]
    if len(new_photos) != len(selected_entries):
        raise RuntimeError("Xuất ảnh chưa đủ. Giữ nguyên album cũ.")
    photos_out = new_photos + kept_photos
    for idx_r, p_item in enumerate(photos_out, start=1):
        p_item["rank"] = int(idx_r)
    _, dup_count = dedupe_similar_photos(project_root, photos_out)
    state_data = {
        "updated_at": int(time.time()),
        "focus": focus,
        "count_mode": count_mode,
        "save_mode": save_mode,
        "min_score": float(min_score),
        "enhance_mode": enh_mode,
        "ai_used": bool(ai_used),
        "ai_channel": ai_channel,
        "ai_note": ai_note,
        "apply_privacy": bool(apply_privacy),
        "duplicate_count": int(dup_count),
        "photos": photos_out,
        "skipped_clips": skipped_clips,
    }
    _write_manifest(project_root, state_data)
    for old in replaced:
        for folder in (out_dir,orig_dir,thumbs_dir,out_dir/"_before_hdr"):
            file = folder / old["filename"]
            if file.suffix.lower() == ".jpg" and file.resolve().parent == folder and file.is_file():
                try:
                    file.unlink()
                except OSError:
                    pass
    _rep(100, f"Hoàn tất! Thêm {len(new_photos)} ảnh (tổng {len(photos_out)} ảnh đẹp).")
    return {"ok": True, "new_count": len(new_photos)-len(reserves), "reserve_count":len(reserves), **state_data}


@_album_writer
def curate_album(project_root, *, count, use_ai, min_score, focus, progress_cb, **ai):
    """Re-evaluate saved JPEGs only. Never send hidden images or replace files."""
    state = load_best_photos_state(project_root)
    cv2 = _fp._ensure_cv2()
    rows = [p for p in state["photos"] if p.get("selection") not in ("favorite","hidden")]
    if not rows:
        raise ValueError("Không còn ảnh để tuyển lại.")
    engine = None if focus=="scenic" else _fp._FaceEngine()
    batch, winners = [], []
    count = max(1,min(50,int(count)))
    threshold = min(9.5,max(0.,float(min_score)))
    for i,item in enumerate(rows,1):
        progress_cb(round(90*i/len(rows)),f"Đang tuyển lại {i}/{len(rows)} ảnh…")
        img = cv2.imdecode(np.fromfile(str(ensure_best_photo_thumb(project_root,item["filename"])),np.uint8),1)
        if img is None:
            raise ValueError("Không đọc được ảnh. Chưa đổi album.")
        metrics = _score_candidate_frame(cv2,img,engine,focus)
        tile = _make_candidate_tile(cv2,img,metrics["best_face_norm"],img.shape[0]>img.shape[1])
        batch.append(dict(metrics,cid=i,item=item,clip_rel=item.get("clip_rel") or item["filename"],
                          tile=cv2.imencode(".jpg",tile)[1]))
        if len(batch)<27 and i<len(rows):
            continue
        if use_ai:
            picks,used,channel,note = _select_with_ai(batch,count=count,focus=focus,min_score=threshold,
                is_back_view=False,rules_text=load_photo_taste_rules()+f"\nGu {focus}. Xét biểu cảm tất cả chủ thể, loại dáng lặp, tóc che mặt và ánh sáng cháy.",
                tmp_dir=Path(project_root)/"04_workspace"/"_best_photos_tmp",**ai)
            if not used:
                raise ValueError("AI chưa chấm được ảnh. Giữ nguyên album. Có thể chọn Nhanh để chấm local.")
            scores = {int(pk["id"]):(float(pk["score"]),pk["reason"]) for pk in picks}
        else:
            scores = {c["cid"]:(round(5.4+c["local_score"]*3.8,1),"Local · nét, sáng và bố cục") for c in batch}
        for c in batch:
            c.pop("tile")
            score,reason = scores.get(c["cid"],(-1,""))
            if threshold<=score<=10:
                winners.append((c,score,reason))
        batch.clear()
    chosen = _diverse(winners,count)
    if not chosen:
        raise ValueError("Không có ảnh đạt ngưỡng. Giữ nguyên album.")
    for p in rows:
        p["selection"]="reserve"
    for rank,(c,score,reason) in enumerate(chosen):
        c["item"].update(selection="picked",score=score,reason=reason,rank=rank+1)
    state["photos"].sort(key=lambda x:(x.get("selection")!="picked",x.get("rank",0)))
    msg=f"Tuyển lại {len(chosen)}/{len(rows)} ảnh. Đã giữ ảnh thích và ảnh ẩn."
    state.update(updated_at=int(time.time()),count_mode="total",ai_note=msg,ai_used=use_ai,
                 ai_channel=channel if use_ai else "local",focus=focus,min_score=threshold)
    _write_manifest(project_root,state)
    return dict(state,message=msg,new_count=0)


def _repair_groups(root,state):
    sources = {rel:vp for vp,rel in _collect_source_videos(root)}
    groups = {}
    for item in state["photos"]:
        path = sources.get(item.get("clip_rel"))
        if (not path or item.get("color_profile") or item.get("selection")=="hidden"
                or item.get("privacy",state["apply_privacy"]) or item.get("enhanced","none")!="none"
                or item.get("timestamp_sec") is None):
            continue
        groups.setdefault(path,[]).append(item)
    return groups


@_album_writer
def repair_album(project_root, *, undo, progress_cb):
    """Commit one recoverable JPEG at a time. Retry resumes on the remaining sources."""
    cv2 = _fp._ensure_cv2()
    state = load_best_photos_state(project_root)
    out = _best_photos_dir(project_root).absolute()
    backup = out/"_before_hdr"
    if any(p.resolve()!=p for p in (out,backup,out/"_thumbs",out/"_orig")):
        raise ValueError("Thư mục ảnh không hợp lệ.")
    backup.mkdir(exist_ok=True)
    def commit(item,frame=None):
        name = item["filename"]
        photo, old = out/name, backup/name
        if old.resolve()!=old or (out/"_orig"/name).exists():
            return False
        if undo:
            if not old.is_file():
                return False
            content = old.read_bytes()
        else:
            if frame.shape[:2] != (item.get("height"),item.get("width")):
                return False
            ok,buf = cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,95])
            if not ok:
                raise ValueError("Lỗi lưu màu HDR.")
            content = buf.tobytes()
            if old.exists() and old.read_bytes()!=photo.read_bytes():
                raise ValueError(f"Đã có bản lưu khác của {name}. Dừng để bảo vệ ảnh.")
            if not old.exists():
                shutil.copy2(photo,old)
        original = photo.read_bytes()
        tmp = photo.with_suffix(".tmp")
        if tmp.resolve()!=tmp:
            raise ValueError("Tệp tạm không hợp lệ.")
        try:
            tmp.write_bytes(content)
            os.replace(tmp,photo)
            (out/"_thumbs"/name).unlink(missing_ok=True)
            if undo:
                item.pop("before_hdr",None)
                item.pop("color_profile",None)
            else:
                item.update(before_hdr=True,color_profile=pf.PROFILE)
            item.update(size_bytes=len(content),updated_at=max(int(time.time()),item["updated_at"]+1))
            state["updated_at"]=item["updated_at"]
            _write_manifest(project_root,state)
        except Exception:
            tmp.write_bytes(original)
            os.replace(tmp,photo)
            raise
        if undo:
            old.unlink()
        return True

    changed = 0
    if undo:
        for item in state["photos"]:
            if item.get("before_hdr"):
                changed += commit(item)
        msg=f"Đã khôi phục {changed} ảnh trước sửa màu."
    else:
        groups = _repair_groups(project_root,state)
        for i,(vp,items) in enumerate(groups.items(),1):
            progress_cb(round(95*(i-1)/len(groups)),f"Chuyển màu HDR · video {i}/{len(groups)}")
            vf = pf.hdr_filter(vp)
            if not vf:
                continue
            cap=cv2.VideoCapture(str(vp))
            targets={}
            try:
                fps=cap.get(cv2.CAP_PROP_FPS)
                if not fps or not 1<=fps<=120:
                    continue
                # Old manifests have no per-image mask provenance. Reproduce the old
                # JPEG byte-for-byte before allowing any re-extraction from raw.
                for item in items:
                    idx=int(item.get("frame_idx",round(float(item["timestamp_sec"])*fps)))
                    cap.set(cv2.CAP_PROP_POS_FRAMES,idx)
                    ok,legacy=cap.read()
                    if not ok:
                        continue
                    ok,jpg=cv2.imencode(".jpg",legacy,[cv2.IMWRITE_JPEG_QUALITY,95])
                    if ok and jpg.tobytes()==(out/item["filename"]).read_bytes():
                        targets.setdefault(idx,[]).append(item)
            finally:
                cap.release()
            if not targets:
                continue
            with closing(pf.frames(vp,targets,vf)) as source:
                for idx,frame in source:
                    for item in targets[idx]:
                        changed+=commit(item,frame)
        msg=f"Đã sửa {changed} ảnh HDR. Giữ nguyên {len(state['photos'])-changed} ảnh khác."
    return dict(state,message=msg,new_count=0)
