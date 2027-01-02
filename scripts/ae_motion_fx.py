"""After-Effects-grade local motion helpers for TikTok OpenReel AI (cue_version: 67).

Provides two fail-soft, fully local utilities:
1. extract_subject_popout_assets(): Freeze-frame subject cutout + blurred background pair
   using the existing local `sticker_background.cutout(..., mode="ai")` engine.
2. track_face_callout_keyframes(): Lightweight OpenCV Haar face tracking returning smoothed
   percentage keyframes `[{"t": 0.0..1.0, "x": 14..86, "y": 14..78}, ...]`.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_FACE_CASCADE_CACHE: Any = None
_FACE_CASCADE_TRIED = False
_YUNET_MODEL_PATH = Path(__file__).resolve().parents[1] / "03_voice_clone" / "model" / "opencv_face" / "face_detection_yunet_2023mar.onnx"
_YUNET_CACHE: Any = None
_YUNET_TRIED = False

_NO_POPOUT_VIBES: set[str] = set()

ALL_AE_CUTOUT_STYLES: tuple[str, ...] = (
    "popout",
    "mag_cover",
    "polaroid_scatter",
    "ripped_paper",
    "neon_hud",
    "vhs_rewind",
    "film_freeze",
    "split_cutout",
    "comic_halftone",
    "glass_receipt",
    "spotlight_dossier",
    "camera_viewfinder",
    "breaking_news",
    "scrapbook_tape",
    "cinema_letterbox",
)

VIBE_CUTOUT_POOLS: dict[str, tuple[str, ...]] = {
    "refined": (
        "cinema_letterbox", "film_freeze", "camera_viewfinder",
        "polaroid_scatter", "mag_cover", "scrapbook_tape",
    ),
    "comedy": (
        "comic_halftone", "breaking_news", "spotlight_dossier", "glass_receipt",
        "split_cutout", "ripped_paper", "neon_hud", "popout", "vhs_rewind",
        "cinema_letterbox", "mag_cover", "camera_viewfinder", "polaroid_scatter",
        "scrapbook_tape", "film_freeze",
    ),
    "lifestyle": (
        "glass_receipt", "camera_viewfinder", "scrapbook_tape", "polaroid_scatter",
        "cinema_letterbox", "mag_cover", "film_freeze", "spotlight_dossier",
        "popout", "ripped_paper", "vhs_rewind", "split_cutout",
        "breaking_news", "comic_halftone", "neon_hud",
    ),
}

_REFINED_VIBES = frozenset({
    "retro_nostalgia", "cinematic_deep", "docu_natgeo", "healing_aesthetic", "minimal_lifestyle",
})
_COMEDY_VIBES = frozenset({
    "pov_comedy", "vlog_genz", "couple_debate", "street_roast",
})
_LIFESTYLE_VIBES = frozenset({
    "food_cafe", "travel_vlog", "outdoor_picnic", "family_warm",
})


def select_cutout_styles_for_vibe(content_vibe: str, seed_text: str = "") -> list[str]:
    """Return a deterministic vibe-matched rotation list of AE cutout style keys (no loud styles on refined vibes)."""
    import hashlib

    vk = str(content_vibe or "").strip().lower()
    if vk in _REFINED_VIBES:
        pool = list(VIBE_CUTOUT_POOLS["refined"])
    elif vk in _COMEDY_VIBES:
        pool = list(VIBE_CUTOUT_POOLS["comedy"])
    elif vk in _LIFESTYLE_VIBES:
        pool = list(VIBE_CUTOUT_POOLS["lifestyle"])
    else:
        pool = list(ALL_AE_CUTOUT_STYLES)
    seed_hex = hashlib.md5(f"{vk}:{seed_text}".encode("utf-8", errors="ignore")).hexdigest()
    off = int(seed_hex[:6], 16) % len(pool)
    return pool[off:] + pool[:off]


def _get_yunet_detector() -> Any:
    global _YUNET_CACHE, _YUNET_TRIED
    if _YUNET_TRIED:
        return _YUNET_CACHE
    _YUNET_TRIED = True
    try:
        import cv2

        if _YUNET_MODEL_PATH.is_file() and hasattr(cv2, "FaceDetectorYN"):
            _YUNET_CACHE = cv2.FaceDetectorYN.create(str(_YUNET_MODEL_PATH), "", (320, 320), 0.62)
    except Exception:
        _YUNET_CACHE = None
    return _YUNET_CACHE


def _detect_faces_yunet(rgb_img: Any, score_thresh: float = 0.62) -> list[tuple[int, int, int, int, float]] | None:
    """Detect faces using local YuNet ONNX. Returns list of (x, y, w, h, conf), or None if YuNet unavailable."""
    det = _get_yunet_detector()
    if det is None or rgb_img is None:
        return None
    try:
        import cv2

        h, w = rgb_img.shape[:2]
        scale = min(1.0, 640.0 / float(max(w, h, 1)))
        small = cv2.resize(rgb_img, (max(1, int(round(w * scale))), max(1, int(round(h * scale))))) if scale < 0.99 else rgb_img
        sh, sw = small.shape[:2]
        bgr = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
        det.setInputSize((sw, sh))
        if hasattr(det, "setScoreThreshold"):
            det.setScoreThreshold(float(score_thresh))
        _, faces = det.detect(bgr)
        inv = 1.0 / max(1e-6, scale)
        out: list[tuple[int, int, int, int, float]] = []
        if faces is not None and len(faces) > 0:
            for f in faces:
                fx, fy, fw, fh = int(round(f[0] * inv)), int(round(f[1] * inv)), int(round(f[2] * inv)), int(round(f[3] * inv))
                conf = float(f[14]) if len(f) >= 15 else 0.75
                if fw >= 18 and fh >= 18 and conf >= score_thresh:
                    out.append((fx, fy, fw, fh, conf))
        if not out and float(score_thresh) <= 0.65:
            # Inherit backlit/HDR CLAHE luminance-boost fallback from face_privacy
            try:
                ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
                clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
                ycrcb[:, :, 0] = clahe.apply(ycrcb[:, :, 0])
                boosted = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
                eff_s = max(0.34, float(score_thresh) - 0.10)
                if hasattr(det, "setScoreThreshold"):
                    det.setScoreThreshold(eff_s)
                _, faces_b = det.detect(boosted)
                if faces_b is not None and len(faces_b) > 0:
                    for f in faces_b:
                        fx, fy, fw, fh = int(round(f[0] * inv)), int(round(f[1] * inv)), int(round(f[2] * inv)), int(round(f[3] * inv))
                        conf = float(f[14]) if len(f) >= 15 else 0.75
                        if fw >= 18 and fh >= 18 and conf >= eff_s:
                            out.append((fx, fy, fw, fh, conf))
            except Exception:
                pass
        return out
    except Exception:
        return None


def _get_face_cascade() -> Any:
    global _FACE_CASCADE_CACHE, _FACE_CASCADE_TRIED
    if _FACE_CASCADE_TRIED:
        return _FACE_CASCADE_CACHE
    _FACE_CASCADE_TRIED = True
    try:
        import cv2

        xml_p = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        cas = cv2.CascadeClassifier(xml_p)
        _FACE_CASCADE_CACHE = cas if not cas.empty() else None
    except Exception:
        _FACE_CASCADE_CACHE = None
    return _FACE_CASCADE_CACHE


_HDR_CACHE: dict[str, bool] = {}


def _is_hdr_video(abs_path: str) -> bool:
    """Detect 10-bit HLG/PQ/BT.2020 HDR clips (e.g. iPhone IMG_*.MOV) via cached ffprobe."""
    key = str(abs_path or "")
    if key in _HDR_CACHE:
        return _HDR_CACHE[key]
    is_hdr = False
    try:
        import subprocess
        import shutil

        ffprobe = shutil.which("ffprobe") or "ffprobe"
        res = subprocess.run(
            [
                ffprobe, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=pix_fmt,color_transfer,color_primaries,color_space,codec_tag_string",
                "-of", "default=noprint_wrappers=1:nokey=1", key,
            ],
            capture_output=True, text=True, timeout=6,
        )
        txt = (res.stdout or "").lower()
        if any(tok in txt for tok in ("arib-std-b67", "smpte2084", "bt2020", "p010", "10le", "dvhe", "dvh1")):
            is_hdr = True
    except Exception:
        is_hdr = False
    _HDR_CACHE[key] = is_hdr
    return is_hdr


def _read_video_frame_rgb_hdr_ffmpeg(abs_path: str, time_sec: float, max_dim: int = 1280) -> Any | None:
    """Extract a single HDR->SDR Hable-tonemapped RGB frame using FFmpeg so AE cutouts match BT.709 video."""
    try:
        import io
        import shutil
        import subprocess
        from PIL import Image
        import numpy as np

        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        vf = (
            "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable:desat=0,"
            "zscale=p=bt709:t=bt709:m=bt709:r=tv,format=rgb24,"
            f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease"
        )
        res = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error",
                "-ss", f"{max(0.0, float(time_sec)):.3f}", "-i", str(abs_path),
                "-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-vcodec", "png", "pipe:1",
            ],
            capture_output=True, timeout=12,
        )
        if res.returncode == 0 and res.stdout:
            im = Image.open(io.BytesIO(res.stdout)).convert("RGB")
            return np.asarray(im, dtype=np.uint8)
    except Exception:
        pass
    return None


def _read_video_frame_rgb(abs_path: str, time_sec: float, max_dim: int = 1280) -> Any | None:
    """Decode a single BGR->RGB frame at time_sec (HDR HLG/PQ tonemapped via FFmpeg, SDR via OpenCV)."""
    if not abs_path or not Path(abs_path).is_file():
        return None
    if _is_hdr_video(abs_path):
        hdr_rgb = _read_video_frame_rgb_hdr_ffmpeg(abs_path, time_sec, max_dim=max_dim)
        if hdr_rgb is not None:
            return hdr_rgb
    try:
        import cv2

        cap = cv2.VideoCapture(str(abs_path))
        if not cap.isOpened():
            return None
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(time_sec)) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None or frame.size == 0:
                return None
            h, w = frame.shape[:2]
            scale = min(1.0, float(max_dim) / float(max(w, h, 1)))
            if scale < 0.999:
                frame = cv2.resize(
                    frame,
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    interpolation=cv2.INTER_AREA,
                )
            return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        finally:
            cap.release()
    except Exception:
        return None


def _measure_face_prominence(rgb_img: Any) -> tuple[int, float, float]:
    """Return (num_faces, largest_face_area_ratio, max_conf) using YuNet ONNX (fallback Haar)."""
    if rgb_img is None:
        return (0, 0.0, 0.0)
    h, w = rgb_img.shape[:2]
    area_total = float(max(1, w * h))
    yunet_faces = _detect_faces_yunet(rgb_img, score_thresh=0.62)
    if yunet_faces is not None:
        if not yunet_faces:
            return (0, 0.0, 0.0)
        largest = max((float(fw) * float(fh) for (_fx, _fy, fw, fh, _cf) in yunet_faces), default=0.0)
        max_conf = max((float(cf) for (_fx, _fy, _fw, _fh, cf) in yunet_faces), default=0.0)
        return (len(yunet_faces), largest / area_total, max_conf)
    cas = _get_face_cascade()
    if cas is None:
        return (0, 0.0, 0.0)
    try:
        import cv2

        scale = min(1.0, 480.0 / float(max(w, h, 1)))
        small = cv2.resize(rgb_img, (max(1, int(w * scale)), max(1, int(h * scale)))) if scale < 0.99 else rgb_img
        sh, sw = small.shape[:2]
        gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        faces = cas.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(28, 28))
        if faces is None or len(faces) == 0:
            return (0, 0.0, 0.0)
        largest = max((float(fw) * float(fh) for (_fx, _fy, fw, fh) in faces), default=0.0)
        return (int(len(faces)), largest / float(max(1, sw * sh)), 0.72)
    except Exception:
        return (0, 0.0, 0.0)


def _measure_vibrancy(rgb_img: Any) -> tuple[float, float]:
    """Return (mean_saturation_0_1, mean_value_0_1) for aesthetic scene prioritization."""
    if rgb_img is None:
        return (0.0, 0.5)
    try:
        import cv2

        hsv = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2HSV)
        return (float(hsv[:, :, 1].mean()) / 255.0, float(hsv[:, :, 2].mean()) / 255.0)
    except Exception:
        return (0.0, 0.5)


def _count_faces(rgb_img: Any) -> int:
    return _measure_face_prominence(rgb_img)[0]


_VI_DANGLING_TAIL_WORDS: frozenset[str] = frozenset({
    "của", "và", "với", "cho", "từ", "đến", "ở", "tại", "trong", "ngoài",
    "trên", "dưới", "như", "là", "bị", "được", "đang", "sẽ", "đã", "rất",
    "quá", "hơi", "toàn", "nhân", "cắt", "một", "những", "các", "cái", "chiếc",
    "người", "câu", "chuyện", "mà", "thì", "nên", "vì", "khi", "lúc", "nhưng",
    "hoặc", "hay", "để", "nếu", "thật", "rồi", "vừa", "mới", "chỉ", "còn",
    "sát", "gần", "tới", "về", "sang", "vào", "theo", "bằng", "cùng", "vẫn",
    "cũng", "đều", "chưa", "không", "chẳng", "đừng", "hãy", "phải", "cần",
    "muốn", "biết", "thấy", "tổ", "chức", "chuẩn", "bắt", "đầu", "từng",
    "mọi", "tất", "cả",
})

_VI_COMPOUND_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("nhân", "viên"), ("nhân", "vật"), ("nhân", "tài"), ("cắt", "cảnh"),
    ("điện", "ảnh"), ("hậu", "trường"), ("gương", "mẫu"), ("bạn", "thân"),
    ("đồng", "nghiệp"), ("tiệc", "tối"), ("sảnh", "tiệc"), ("lật", "kèo"),
    ("cà", "khịa"), ("tâm", "điểm"), ("chủ", "mưu"), ("ngoại", "hạng"),
    ("siêu", "phẩm"), ("hết", "cứu"), ("bể", "kèo"), ("xuyên", "đêm"),
    ("phá", "sản"),
})


def _norm_vi_word(word: str) -> str:
    return re.sub(r"^[^\wÀ-ỹ]+|[^\wÀ-ỹ]+$", "", str(word or ""), flags=re.UNICODE).lower()


def smart_vi_headline(
    raw_text: str,
    *,
    max_words: int = 5,
    max_chars: int = 30,
    fallback: str = "TÂM ĐIỂM",
    allow_mid_chop: bool = True,
) -> str:
    """Build a crisp Vietnamese headline without splitting compound words or leaving dangling tails."""
    txt = re.sub(r"\[[^\]]*\]", "", str(raw_text or "")).strip()
    txt = re.sub(r"^\s*\d+[hH]?\s*[:\-·]?\s*", "", txt).strip()
    txt = re.sub(r"[\"'`~()]+", " ", txt).strip()
    if not txt:
        return fallback

    # Prefer a complete short clause before punctuation when it has >= 2 words
    clauses = [c.strip() for c in re.split(r"[!?,;:\-–—]+", txt) if c.strip()]
    chosen_clause = ""
    for cl in clauses:
        cl_words = [w for w in re.sub(r"[.]+", " ", cl).split() if w]
        if 2 <= len(cl_words) <= max_words and len(" ".join(cl_words)) <= max_chars:
            if _norm_vi_word(cl_words[-1]) not in _VI_DANGLING_TAIL_WORDS:
                chosen_clause = " ".join(cl_words)
                break
    if chosen_clause:
        return chosen_clause.upper()

    base_txt = clauses[0] if clauses else txt
    words = [w for w in re.sub(r"[.!?]+", " ", base_txt).split() if w]
    if not words:
        return fallback

    # When allow_mid_chop=False, refuse to chop inside a long unbroken clause (prevents "CÔNG TY TỔ CHỨC SÁT")
    if not allow_mid_chop and len(words) > (max_words + 1):
        return fallback

    # If the first clause is too short (e.g. single word), include the full text words
    if len(words) < 2 and len(clauses) > 1:
        words = [w for w in re.sub(r"[.!?,;:\-–—]+", " ", txt).split() if w]
        if not allow_mid_chop and len(words) > (max_words + 1):
            return fallback

    picked = list(words[:max_words])
    if len(words) > max_words and picked:
        prev_w = _norm_vi_word(picked[-1])
        next_w = _norm_vi_word(words[max_words])
        if (prev_w, next_w) in _VI_COMPOUND_PAIRS:
            ext = picked + [words[max_words]]
            if len(ext) <= max_words + 1 and len(" ".join(ext)) <= max_chars + 6:
                picked = ext
            elif len(picked) > 2:
                picked.pop()

    # Drop trailing dangling words (while keeping >= 2 words when possible)
    while len(picked) > 2 and _norm_vi_word(picked[-1]) in _VI_DANGLING_TAIL_WORDS:
        picked.pop()

    # Fit max_chars strictly by dropping whole trailing words (never slicing mid-word)
    while len(picked) > 2 and len(" ".join(picked)) > max_chars:
        picked.pop()
        while len(picked) > 2 and _norm_vi_word(picked[-1]) in _VI_DANGLING_TAIL_WORDS:
            picked.pop()

    out = " ".join(picked).strip().upper()
    if len(picked) < 2 or len(out) < 4:
        return fallback
    return out


def is_truncated_vi_headline(headline: str) -> bool:
    """Return True if a >=2-word Vietnamese headline ends with ellipsis or a dangling incomplete word."""
    raw = str(headline or "").strip()
    if not raw:
        return False
    if raw.endswith("...") or raw.endswith("…"):
        return True
    words = [w for w in raw.split() if _norm_vi_word(w)]
    if len(words) < 2:
        return False
    return _norm_vi_word(words[-1]) in _VI_DANGLING_TAIL_WORDS


def _clean_popout_headline(raw_text: str, fallback: str = "TÂM ĐIỂM") -> str:
    return smart_vi_headline(raw_text, max_words=5, max_chars=30, fallback=fallback)


def remap_track_points_for_canvas(
    track_points: list[dict[str, float]],
    *,
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    layout_mode: str = "fit",
) -> list[dict[str, float]]:
    """Remap raw-clip percentage tracking coords into the centered pillarbox/letterbox video band."""
    if not track_points or src_w <= 0 or src_h <= 0 or target_w <= 0 or target_h <= 0:
        return list(track_points or [])
    mode = str(layout_mode or "fit").strip().lower()
    if mode not in ("auto", "fit"):
        return list(track_points)
    src_ar = float(src_w) / float(src_h)
    tgt_ar = float(target_w) / float(target_h)
    out: list[dict[str, float]] = []
    if target_w > target_h and src_h > src_w:
        fg_ratio = max(0.25, min(0.96, src_ar / tgt_ar))
        mx_pct = (1.0 - fg_ratio) * 50.0
        for pt in track_points:
            x_raw = float(pt.get("x") or 50.0)
            y_raw = float(pt.get("y") or 50.0)
            out.append({
                "t": round(float(pt.get("t") or 0.0), 3),
                "x": round(mx_pct + (x_raw / 100.0) * (fg_ratio * 100.0), 2),
                "y": round(y_raw, 2),
            })
        return out
    if target_h > target_w and src_w > src_h:
        fg_ratio = max(0.25, min(0.96, tgt_ar / src_ar))
        my_pct = (1.0 - fg_ratio) * 50.0
        for pt in track_points:
            x_raw = float(pt.get("x") or 50.0)
            y_raw = float(pt.get("y") or 50.0)
            out.append({
                "t": round(float(pt.get("t") or 0.0), 3),
                "x": round(x_raw, 2),
                "y": round(my_pct + (y_raw / 100.0) * (fg_ratio * 100.0), 2),
            })
        return out
    return list(track_points)


def _pick_headline_for_time(
    chapter_script: dict[str, Any] | None,
    t_sec: float,
    fallback_idx: int,
    *,
    caption_sentences: list[Any] | None = None,
    used_headlines: set[str] | None = None,
) -> str:
    defaults = ("LÊN ĐỒ CHÁY!", "PLOT TWIST!", "BỂ KÈO RỒI!", "CHẤN ĐỘNG!", "ĐỈNH NÓC!")
    used = used_headlines if used_headlines is not None else set()

    def _register(cand: str) -> str | None:
        c = str(cand or "").strip().upper()
        if len(c) >= 4 and c not in used:
            used.add(c)
            return c
        return None

    # 1. Prefer a punchy 2-4 word slice from the nearest spoken caption sentence (unique per popout)
    if caption_sentences:
        best_dist = 999.0
        best_txt = ""
        for cs in caption_sentences:
            if not isinstance(cs, (list, tuple)) or len(cs) < 3:
                continue
            try:
                cs_st = float(cs[0] or 0.0)
                cs_en = float(cs[1] or cs_st)
                txt = str(cs[2] or "").strip()
            except (TypeError, ValueError):
                continue
            if not txt:
                continue
            dist = 0.0 if cs_st <= t_sec <= cs_en else min(abs(cs_st - t_sec), abs(cs_en - t_sec))
            if dist < best_dist:
                best_dist = dist
                best_txt = txt
        if best_txt and best_dist <= 4.5:
            cleaned = smart_vi_headline(best_txt, max_words=5, max_chars=30, fallback="", allow_mid_chop=False)
            if reg := _register(cleaned):
                return reg

    # 2. Fall back to chapter title if not already used
    if isinstance(chapter_script, dict):
        for ch in (chapter_script.get("chapters") or []):
            if not isinstance(ch, dict):
                continue
            st = float(ch.get("start_sec") or 0.0)
            en = float(ch.get("end_sec") or 0.0)
            if st - 0.5 <= t_sec <= en + 0.5:
                title = str(ch.get("chapter_title") or ch.get("title") or "").strip()
                cleaned = _clean_popout_headline(title, fallback="")
                if reg := _register(cleaned):
                    return reg

    # 3. Guarantee distinct punchy fallback
    for offset in range(len(defaults)):
        cand = defaults[(fallback_idx + offset) % len(defaults)]
        if reg := _register(cand):
            return reg
    return defaults[fallback_idx % len(defaults)]


def extract_subject_popout_assets(
    plan: dict[str, Any],
    chapter_script: dict[str, Any] | None,
    out_dir: Path,
    *,
    max_popouts: int = 2,
    content_vibe: str = "pov_comedy",
    min_gap_sec: float = 7.0,
    duration_sec: float = 1.65,
    mode: str = "ai",
    blocked_windows: list[tuple[float, float]] | None = None,
    caption_sentences: list[Any] | None = None,
    face_mask_fn: Any = None,
    allow_any_vibe: bool = False,
) -> list[dict[str, Any]]:
    """Extract freeze-frame bg/fg cutout pairs for VlogSubjectPopout (fail-soft).

    Returns list of dicts:
      {
        "at_sec": float,
        "duration_sec": float,
        "bg_path": Path,
        "fg_path": Path,
        "headline": str,
        "sublabel": str,
        "aspect": float,
      }
    """
    vibe_k = str(content_vibe or "").strip().lower()
    if max_popouts <= 0 or (not allow_any_vibe and vibe_k in _NO_POPOUT_VIBES):
        return []
    clips = [
        c for c in ((plan or {}).get("segments") or (plan or {}).get("clips") or [])
        if isinstance(c, dict) and c.get("abs_path")
    ]
    if not clips:
        return []
    total_dur = float((plan or {}).get("target_duration_sec") or (plan or {}).get("total_duration") or 0.0)
    if total_dur <= 0.0:
        total_dur = max((float(c.get("timeline_end") or 0.0) for c in clips), default=0.0)
    if total_dur <= 12.0:
        return []

    lo_t = total_dur * 0.12
    hi_t = total_dur * 0.88
    blk_list = [(float(a), float(b)) for a, b in (blocked_windows or []) if float(b) > float(a)]

    # Gather candidate moments inside 12%-88% band, skipping overview, very short cuts, and blocked_windows
    candidates: list[dict[str, Any]] = []
    for cl in clips:
        if cl.get("is_overview"):
            continue
        t_st = float(cl.get("timeline_start") or 0.0)
        t_en = float(cl.get("timeline_end") or t_st)
        c_dur = t_en - t_st
        if c_dur < 1.25:
            continue
        mid_t = t_st + c_dur * 0.42
        if mid_t < lo_t or mid_t + duration_sec > min(hi_t + 1.0, total_dur - 1.5):
            continue
        if any(mid_t < b_en and mid_t + duration_sec > b_st for b_st, b_en in blk_list):
            continue
        candidates.append(
            {
                "timeline_t": round(mid_t, 2),
                "timeline_st": t_st,
                "c_dur": c_dur,
                "abs_path": str(cl["abs_path"]),
                "src_start": float(cl.get("start") or 0.0),
                "has_speech": bool(cl.get("has_speech")),
                "golden": bool(cl.get("must_keep_golden")),
            }
        )
    if not candidates:
        return []

    # Sample up to 18 evenly spread unblocked candidates; pick best front-face frame among 3 timestamps per clip
    if len(candidates) > 18:
        step = len(candidates) / 18.0
        sampled = [candidates[min(len(candidates) - 1, int(i * step))] for i in range(18)]
    else:
        sampled = candidates

    scored_all: list[tuple[float, float, int, dict[str, Any], Any, tuple[int, int, int, int, float] | None]] = []
    for cand in sampled:
        best_rgb = None
        best_face_info = (0, 0.0, 0.0)
        best_face_box: tuple[int, int, int, int, float] | None = None
        best_t_frac = 0.50
        for frac in (0.25, 0.50, 0.75):
            probe_src_t = cand["src_start"] + cand["c_dur"] * frac
            rgb_p = _read_video_frame_rgb(cand["abs_path"], probe_src_t, max_dim=1280)
            if rgb_p is None:
                continue
            nf_p, fr_p, mc_p = _measure_face_prominence(rgb_p)
            if best_rgb is None or (fr_p, mc_p) > (best_face_info[1], best_face_info[2]):
                best_rgb = rgb_p
                best_face_info = (nf_p, fr_p, mc_p)
                best_t_frac = frac
                yf = _detect_faces_yunet(rgb_p, score_thresh=0.62)
                best_face_box = max(yf, key=lambda r: int(r[2]) * int(r[3])) if yf else None
        if best_rgb is None:
            continue
        rgb = best_rgb
        n_faces, face_ratio, max_conf = best_face_info
        cand_best = dict(cand)
        best_tl_t = round(cand["timeline_st"] + min(max(0.1, cand["c_dur"] * best_t_frac), max(0.1, cand["c_dur"] - duration_sec * 0.5)), 2)
        cand_best["timeline_t"] = max(round(lo_t, 2), min(round(total_dur - duration_sec - 0.5, 2), best_tl_t))
        sat, val = _measure_vibrancy(rgb)
        vibrancy = (sat * 140.0) + (20.0 if 0.34 <= val <= 0.85 else 0.0)
        sc = (
            (face_ratio * 2400.0)
            + (max_conf * 30.0)
            + (min(3, n_faces) * 18.0)
            + vibrancy
            + (20.0 if cand["golden"] else 0.0)
            + (8.0 if cand["has_speech"] else 0.0)
        )
        if n_faces == 0:
            sc += 0.5
        scored_all.append((sc, face_ratio, n_faces, cand_best, rgb, best_face_box))

    if not scored_all:
        return []
    # Prefer rich close-up/medium person shots (largest face >= 0.40% of frame area); skip faceless/back-turned shots
    preferred = [it for it in scored_all if it[1] >= 0.0040 and it[2] >= 1]
    preferred.sort(key=lambda item: item[0], reverse=True)
    fallback_faces = [it for it in scored_all if it[1] < 0.0040 and it[2] >= 1]
    fallback_faces.sort(key=lambda item: item[1], reverse=True)
    scored_pick = preferred + fallback_faces
    scored = [(item[0], item[3], item[4], item[5]) for item in scored_pick]

    try:
        from PIL import Image
        import numpy as np
        import sticker_background as _sb
    except Exception as exc:
        log.warning("ae_motion_fx: cutout deps unavailable: %s", exc)
        return []

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    picked_times: list[float] = []
    used_headlines: set[str] = set()
    for _sc, cand, rgb, face_box in scored:
        if len(results) >= max_popouts:
            break
        t_cur = float(cand["timeline_t"])
        if any(abs(t_cur - pt) < min_gap_sec for pt in picked_times):
            continue
        if callable(face_mask_fn):
            try:
                rgb_masked = face_mask_fn(rgb)
                if rgb_masked is not None and rgb_masked.size == rgb.size:
                    rgb = rgb_masked
            except Exception as _fm_exc:
                log.info("ae_motion_fx: face_mask_fn error at %.2fs: %s", t_cur, _fm_exc)
        try:
            pil_rgb = Image.fromarray(rgb, mode="RGB")
            pil_rgba = pil_rgb.convert("RGBA")
            used_fallback = False
            try:
                fg_img, _info = _sb.cutout(pil_rgba, mode=mode)
            except _sb.CutoutError as c_exc:
                # For multi-person/group shots where a tiny background face triggers CUTOUT_UNCERTAIN,
                # segment directly and rely on our strict main-foreground face_alpha guard below.
                if getattr(c_exc, "code", "") == "CUTOUT_UNCERTAIN" and mode == "ai" and face_box is not None:
                    with _sb._lock:
                        mask = _sb._segment(rgb)
                    matte = Image.fromarray(mask).resize(pil_rgba.size, Image.Resampling.BILINEAR)
                    fg_img = pil_rgba.copy()
                    fg_img.putalpha(matte)
                    used_fallback = True
                else:
                    raise
            alpha_arr = np.asarray(fg_img.getchannel("A"), dtype=np.float32)
            ah, aw = alpha_arr.shape[:2]
            cov = float((alpha_arr > 128.0).mean())
            # Reject tiny subjects OR giant blobs (like someone's back covering the screen & hiding typography)
            if cov < 0.06 or cov > 0.62:
                log.info("ae_motion_fx: skip popout at %.2fs (alpha coverage=%.3f)", t_cur, cov)
                continue
            # Reject tiny cropped fragments with very short vertical alpha span
            ys = np.where((alpha_arr > 128.0).any(axis=1))[0]
            if len(ys) == 0 or (float(ys[-1] - ys[0]) / float(max(1, ah))) < 0.24:
                log.info("ae_motion_fx: skip popout at %.2fs (alpha vertical span too small)", t_cur)
                continue
            # Require a clear front face inside the segmented foreground (rejects back-turned foreground people!)
            if face_box is None:
                log.info("ae_motion_fx: skip popout at %.2fs (no detected face)", t_cur)
                continue
            min_face_alpha = 175.0 if used_fallback else 165.0
            fx, fy, fw, fh, f_conf = face_box
            if float(f_conf or 0.0) < 0.72:
                log.info("ae_motion_fx: skip popout at %.2fs (low face_conf=%.2f)", t_cur, float(f_conf or 0.0))
                continue
            face_cx = ((float(fx) + float(fw) * 0.5) / float(max(1, aw))) * 100.0
            face_cy = ((float(fy) + float(fh) * 0.5) / float(max(1, ah))) * 100.0
            if face_cy > 80.0 or face_cy < 8.0:
                log.info("ae_motion_fx: skip popout at %.2fs (face_cy=%.1f%% clipped near edge)", t_cur, face_cy)
                continue
            y0, y1 = max(0, fy), min(ah, fy + fh)
            x0, x1 = max(0, fx), min(aw, fx + fw)
            if y1 > y0 and x1 > x0:
                face_roi_a = alpha_arr[y0:y1, x0:x1]
                face_alpha = float(face_roi_a.mean())
                if face_alpha < min_face_alpha:
                    log.info("ae_motion_fx: skip popout at %.2fs (face_alpha=%.1f < %.1f)", t_cur, face_alpha, min_face_alpha)
                    continue
                fg_pixels = max(1, int((alpha_arr > 128.0).sum()))
                face_pixels_in_fg = int((face_roi_a > 128.0).sum())
                face_to_fg = float(face_pixels_in_fg) / float(fg_pixels)
                if face_to_fg < 0.022:
                    log.info("ae_motion_fx: skip popout at %.2fs (face_to_fg=%.4f too small — likely back-turned foreground)", t_cur, face_to_fg)
                    continue
            idx = len(results) + 1
            bg_path = out_dir / f"popout_{idx:02d}_bg.jpg"
            fg_path = out_dir / f"popout_{idx:02d}_fg.png"
            pil_rgb.save(bg_path, format="JPEG", quality=88, optimize=True)
            fg_img.save(fg_path, format="PNG", optimize=False)
            w, h = pil_rgb.size
            headline = _pick_headline_for_time(
                chapter_script, t_cur, len(results),
                caption_sentences=caption_sentences,
                used_headlines=used_headlines,
            )
            results.append(
                {
                    "at_sec": t_cur,
                    "duration_sec": round(float(duration_sec), 2),
                    "bg_path": bg_path,
                    "fg_path": fg_path,
                    "headline": headline,
                    "sublabel": "FRAME FREEZE",
                    "aspect": round(float(w) / float(max(1, h)), 4),
                    "face_cx": round(face_cx, 1),
                    "face_cy": round(face_cy, 1),
                    "source_clip": Path(str(cand["abs_path"])).name,
                }
            )
            picked_times.append(t_cur)
        except Exception as exc:
            log.info("ae_motion_fx: cutout failed at %.2fs: %s", t_cur, exc)
            continue

    return results


def track_face_callout_keyframes(
    abs_path: str,
    start_sec: float,
    duration_sec: float,
    *,
    fps: int = 8,
    max_width: int = 640,
    min_detections: int = 3,
    target_w: int = 0,
    target_h: int = 0,
    layout_mode: str = "fit",
) -> list[dict[str, float]]:
    """Track largest face across a clip slice using YuNet ONNX (fallback Haar cascade).

    Returns smoothed percentage keyframes `[{"t": 0..1, "x": 14..86, "y": 14..78}]`,
    or `[]` when fewer than `min_detections` frames contain a face.
    """
    if not abs_path or not Path(abs_path).is_file() or duration_sec <= 0.25:
        return []
    use_yunet = _get_yunet_detector() is not None
    cas = None if use_yunet else _get_face_cascade()
    if not use_yunet and cas is None:
        return []
    try:
        import cv2
    except Exception:
        return []

    raw_pts: list[tuple[float, float, float]] = []
    ae_keyframes: list[tuple[int, list[dict[str, float]]]] = []
    src_w_orig, src_h_orig = 0, 0
    n_steps = max(4, min(28, int(round(float(duration_sec) * max(2, fps)))))
    cap = cv2.VideoCapture(str(abs_path))
    if not cap.isOpened():
        return []
    try:
        for i in range(n_steps):
            t_norm = float(i) / float(max(1, n_steps - 1))
            t_ms = max(0.0, (float(start_sec) + t_norm * float(duration_sec)) * 1000.0)
            cap.set(cv2.CAP_PROP_POS_MSEC, t_ms)
            ok, frame = cap.read()
            if not ok or frame is None or frame.size == 0:
                continue
            h, w = frame.shape[:2]
            if src_w_orig <= 0 and w > 0 and h > 0:
                src_w_orig, src_h_orig = int(w), int(h)
            scale = min(1.0, float(max_width) / float(max(w, h, 1)))
            small = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale)))) if scale < 0.99 else frame
            sh, sw = small.shape[:2]
            if use_yunet:
                rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                y_faces = _detect_faces_yunet(rgb_small, score_thresh=0.44)
                if not y_faces:
                    continue
                step_dets: list[dict[str, float]] = []
                for fx, fy, fw, fh, cf in y_faces:
                    if (float(fw) * float(fh)) / float(max(1, sw * sh)) < 0.0040:
                        continue
                    step_dets.append({
                        "t_norm": t_norm,
                        "cx": float(fx) + float(fw) * 0.5,
                        "cy": float(fy) + float(fh) * 0.5,
                        "w": float(fw),
                        "h": float(fh),
                        "sw": float(max(1, sw)),
                        "sh": float(max(1, sh)),
                        "score": float(cf),
                    })
                if step_dets:
                    ae_keyframes.append((i, step_dets))
            else:
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                faces = cas.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(26, 26))
                if faces is None or len(faces) == 0:
                    continue
                fx, fy, fw, fh = max(faces, key=lambda r: int(r[2]) * int(r[3]))
                cx_pct = max(14.0, min(86.0, ((float(fx) + float(fw) * 0.5) / float(max(1, sw))) * 100.0))
                cy_pct = max(14.0, min(78.0, ((float(fy) + float(fh) * 0.14) / float(max(1, sh))) * 100.0))
                raw_pts.append((t_norm, cx_pct, cy_pct))
    except Exception:
        return []
    finally:
        cap.release()

    # Inherit MIT ByteTrack + Kalman Filter for rock-solid primary-subject lock
    if use_yunet and ae_keyframes:
        try:
            import bytetrack_kalman as _btk
            bt_tracks = _btk.link_detections_bytetrack(
                ae_keyframes,
                fps=float(max(2, fps)),
                high_thresh=0.58,
                low_thresh=0.34,
                max_gap_frames=max(4, int(round(max(2, fps) * 0.8))),
                iou_weight=0.55,
                base_dist_mult=1.65,
            )
            if bt_tracks:
                best_trk = max(
                    bt_tracks,
                    key=lambda trk: (len(trk), sum(float(n["w"]) * float(n["h"]) for n in trk) / max(1, len(trk))),
                )
                for n in best_trk:
                    cx_pct = max(14.0, min(86.0, (float(n["cx"]) / float(n["sw"])) * 100.0))
                    cy_pct = max(14.0, min(78.0, ((float(n["cy"]) - float(n["h"]) * 0.36) / float(n["sh"])) * 100.0))
                    raw_pts.append((float(n["t_norm"]), cx_pct, cy_pct))
        except Exception:
            for _, dets in ae_keyframes:
                best_d = max(dets, key=lambda d: float(d["w"]) * float(d["h"]))
                cx_pct = max(14.0, min(86.0, (float(best_d["cx"]) / float(best_d["sw"])) * 100.0))
                cy_pct = max(14.0, min(78.0, ((float(best_d["cy"]) - float(best_d["h"]) * 0.36) / float(best_d["sh"])) * 100.0))
                raw_pts.append((float(best_d["t_norm"]), cx_pct, cy_pct))

    req_min = max(min_detections, int(n_steps * 0.55)) if use_yunet else max(1, min_detections)
    if len(raw_pts) < req_min:
        return []

    # Exponential moving average smoothing for steady After-Effects tracking feel
    smoothed: list[dict[str, float]] = []
    alpha = 0.42
    sx, sy = raw_pts[0][1], raw_pts[0][2]
    for idx, (tn, rx, ry) in enumerate(raw_pts):
        if idx > 0:
            sx = alpha * rx + (1.0 - alpha) * sx
            sy = alpha * ry + (1.0 - alpha) * sy
        smoothed.append(
            {
                "t": round(float(tn), 3),
                "x": round(max(14.0, min(86.0, sx)), 2),
                "y": round(max(14.0, min(78.0, sy)), 2),
            }
        )
    if target_w > 0 and target_h > 0 and src_w_orig > 0 and src_h_orig > 0:
        return remap_track_points_for_canvas(
            smoothed,
            src_w=src_w_orig,
            src_h=src_h_orig,
            target_w=target_w,
            target_h=target_h,
            layout_mode=layout_mode,
        )
    return smoothed
