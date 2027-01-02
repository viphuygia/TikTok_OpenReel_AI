#!/usr/bin/env python3
"""Local ONNX 3D Model Face Replacement Engine (inswapper_128_fp16 + w600k_r50 + YuNet).

Zero C++ `insightface` build dependency: uses existing `onnxruntime`, `cv2`, `numpy`, and
the repository's local `face_detection_yunet_2023mar.onnx` for 5-point facial landmarks.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[1]
FACE_SWAP_MODEL_DIR = _REPO_ROOT / "03_voice_clone" / "model" / "face_swap"
FACE_MODELS_ASSET_DIR = _REPO_ROOT / "scripts" / "webapp" / "static" / "face_models"
YUNET_PATH = _REPO_ROOT / "03_voice_clone" / "model" / "opencv_face" / "face_detection_yunet_2023mar.onnx"

SWAPPER_PATHS = (
    FACE_SWAP_MODEL_DIR / "inswapper_128_fp16.onnx",
    FACE_SWAP_MODEL_DIR / "inswapper_128.onnx",
)
ARCFACE_PATH = FACE_SWAP_MODEL_DIR / "w600k_r50.onnx"
EMAP_CACHE_PATH = FACE_SWAP_MODEL_DIR / "emap.npy"

FACE_MODEL_CATALOG: dict[str, dict[str, str]] = {
    "virtual_girl_3d": {
        "label": "✨ Nữ Nhân Vật Ảo 3D",
        "file": "virtual_girl_3d.jpg",
    },
    "virtual_boy_3d": {
        "label": "✨ Nam Nhân Vật Ảo 3D",
        "file": "virtual_boy_3d.jpg",
    },
}

DEFAULT_FACE_MODEL = "virtual_girl_3d"


def resolve_face_model_id(model_id: str | None) -> str:
    """Map any legacy or unknown model ID cleanly to the 2 stylized 3D virtual character models."""
    raw = str(model_id or "").strip().lower()
    if raw in FACE_MODEL_CATALOG:
        return raw
    if any(k in raw for k in ("boy", "prince", "male", "nam")):
        return "virtual_boy_3d"
    return DEFAULT_FACE_MODEL

# Standard InsightFace ArcFace 112x112 5-point landmark reference template
_ARCFACE_DST_112 = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)
# Scaled to 128x128 for inswapper_128 (+8px horizontal offset matching insightface INSwapper)
_ARCFACE_DST_128 = _ARCFACE_DST_112.copy()
_ARCFACE_DST_128[:, 0] += 8.0
_ARCFACE_DST_128 *= (128.0 / 128.0)

_LOCK = threading.Lock()
_SWAPPER_SESS: Any = None
_SWAPPER_IN_TGT = "target"
_SWAPPER_IN_SRC = "source"
_ARCFACE_SESS: Any = None
_ARCFACE_IN = "input.1"
_YUNET_DET: Any = None
_EMAP: np.ndarray | None = None
_SOURCE_EMB_CACHE: dict[str, np.ndarray] = {}


def _find_swapper_path() -> Path | None:
    for p in SWAPPER_PATHS:
        if p.is_file() and p.stat().st_size > 10_000_000:
            return p
    return None


def is_available() -> bool:
    return _find_swapper_path() is not None and ARCFACE_PATH.is_file() and YUNET_PATH.is_file()


def release_face_swap_cache() -> None:
    """Unload ONNX face-swap sessions & embeddings to free GPU VRAM and RAM."""
    import gc

    global _SWAPPER_SESS, _ARCFACE_SESS, _YUNET_DET, _EMAP
    with _LOCK:
        _SWAPPER_SESS = None
        _ARCFACE_SESS = None
        _YUNET_DET = None
        _EMAP = None
        _SOURCE_EMB_CACHE.clear()
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _extract_emap_from_onnx(onnx_path: Path) -> np.ndarray:
    """Extract the 512x512 latent projection matrix (`emap`) directly from ONNX protobuf."""
    def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
        val = 0
        shift = 0
        while True:
            b = buf[pos]
            pos += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val, pos
            shift += 7

    def _parse_tensor(buf: bytes) -> tuple[list[int], int, bytes]:
        pos = 0
        dims: list[int] = []
        dtype = 0
        raw = b""
        while pos < len(buf):
            tag, pos = _read_varint(buf, pos)
            fn, wt = tag >> 3, tag & 7
            if wt == 0:
                v, pos = _read_varint(buf, pos)
                if fn == 1:
                    dims.append(v)
                elif fn == 2:
                    dtype = v
            elif wt == 2:
                ln, pos = _read_varint(buf, pos)
                sl = buf[pos : pos + ln]
                pos += ln
                if fn == 9:
                    raw = sl
            elif wt == 5:
                pos += 4
            elif wt == 1:
                pos += 8
        return dims, dtype, raw

    data = onnx_path.read_bytes()
    pos = 0
    graph = None
    while pos < len(data):
        tag, pos = _read_varint(data, pos)
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            _, pos = _read_varint(data, pos)
        elif wt == 2:
            ln, pos = _read_varint(data, pos)
            if fn == 7:
                graph = data[pos : pos + ln]
                break
            pos += ln
        elif wt == 5:
            pos += 4
        elif wt == 1:
            pos += 8
    if graph is None:
        raise RuntimeError("ONNX graph not found")

    pos = 0
    while pos < len(graph):
        tag, pos = _read_varint(graph, pos)
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            _, pos = _read_varint(graph, pos)
        elif wt == 2:
            ln, pos = _read_varint(graph, pos)
            if fn == 5 and ln >= 500_000:
                dims, dtype, raw = _parse_tensor(graph[pos : pos + ln])
                if dims == [512, 512] and raw:
                    arr = np.frombuffer(raw, dtype=np.float32 if dtype == 1 else np.float16).astype(np.float32)
                    return arr.reshape(512, 512)
            pos += ln
        elif wt == 5:
            pos += 4
        elif wt == 1:
            pos += 8
    raise RuntimeError("512x512 emap initializer not found in ONNX model")


def _ensure_sessions(cv2: Any) -> bool:
    global _SWAPPER_SESS, _SWAPPER_IN_TGT, _SWAPPER_IN_SRC, _ARCFACE_SESS, _ARCFACE_IN, _YUNET_DET, _EMAP
    if _SWAPPER_SESS is not None and _ARCFACE_SESS is not None and _YUNET_DET is not None and _EMAP is not None:
        return True
    sw_p = _find_swapper_path()
    if sw_p is None or not ARCFACE_PATH.is_file() or not YUNET_PATH.is_file():
        return False
    try:
        import os
        import onnxruntime as ort

        # Expose PyTorch's bundled CUDA/cuDNN DLLs on Windows so onnxruntime-gpu loads cleanly.
        try:
            import torch

            torch_lib = Path(torch.__file__).resolve().parent / "lib"
            if torch_lib.is_dir() and hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(torch_lib))
        except Exception:
            pass
        if hasattr(ort, "preload_dlls"):
            try:
                ort.preload_dlls()
            except Exception:
                pass

        avail = list(ort.get_available_providers() or [])
        if "CUDAExecutionProvider" in avail:
            cuda_opts = {
                "gpu_mem_limit": 768 * 1024 * 1024,
                "arena_extend_strategy": "kSameAsRequested",
            }
            providers: list[Any] = [("CUDAExecutionProvider", cuda_opts), "CPUExecutionProvider"]
        else:
            providers = ["CPUExecutionProvider"]

        if _SWAPPER_SESS is None:
            try:
                sess = ort.InferenceSession(str(sw_p), providers=providers)
            except Exception as cuda_exc:
                log.warning("face_swap_3d: CUDA init failed (%s), falling back to CPU.", cuda_exc)
                sess = ort.InferenceSession(str(sw_p), providers=["CPUExecutionProvider"])
            ins = sess.get_inputs()
            _SWAPPER_IN_TGT = ins[0].name if ins else "target"
            _SWAPPER_IN_SRC = ins[1].name if len(ins) > 1 else "source"
            _SWAPPER_SESS = sess

        if _ARCFACE_SESS is None:
            asess = ort.InferenceSession(str(ARCFACE_PATH), providers=["CPUExecutionProvider"])
            ains = asess.get_inputs()
            _ARCFACE_IN = ains[0].name if ains else "input.1"
            _ARCFACE_SESS = asess

        if _YUNET_DET is None and hasattr(cv2, "FaceDetectorYN"):
            _YUNET_DET = cv2.FaceDetectorYN.create(str(YUNET_PATH), "", (320, 320), 0.55)

        if _EMAP is None:
            if EMAP_CACHE_PATH.is_file():
                _EMAP = np.load(str(EMAP_CACHE_PATH)).astype(np.float32)
            else:
                _EMAP = _extract_emap_from_onnx(sw_p)
                try:
                    np.save(str(EMAP_CACHE_PATH), _EMAP)
                except Exception:
                    pass
        return _YUNET_DET is not None
    except Exception as exc:
        log.warning("face_swap_3d: failed to initialize ONNX sessions: %s", exc)
        return False


_SCRFD_DET: Any = None
_SCRFD_TRIED = False


def _ensure_scrfd_kps_detector(cv2: Any) -> Any:
    global _SCRFD_DET, _SCRFD_TRIED
    if _SCRFD_TRIED:
        return _SCRFD_DET
    _SCRFD_TRIED = True
    scrfd_p = _REPO_ROOT / "03_voice_clone" / "model" / "opencv_face" / "det_10g.onnx"
    if not scrfd_p.is_file() or scrfd_p.stat().st_size < 10_000_000:
        return None
    try:
        import face_privacy as _fp
        _SCRFD_DET = _fp._ScrfdDetector(scrfd_p, cv2, score_threshold=0.45)
    except Exception:
        _SCRFD_DET = None
    return _SCRFD_DET


def _detect_best_kps(cv2: Any, bgr_img: np.ndarray, score_thresh: float = 0.52) -> np.ndarray | None:
    """Return 5x2 float32 landmarks (right_eye, left_eye, nose, mouth_right, mouth_left) for largest face.
    Tries fast YuNet first (~1.5ms on ROI crop), falling back to SCRFD (det_10g.onnx) for hard 3/4 & tilted faces.
    """
    if bgr_img is None or bgr_img.size == 0:
        return None
    h, w = bgr_img.shape[:2]
    if h < 16 or w < 16:
        return None
    faces = None
    if _YUNET_DET is not None:
        _YUNET_DET.setInputSize((w, h))
        if hasattr(_YUNET_DET, "setScoreThreshold"):
            _YUNET_DET.setScoreThreshold(float(score_thresh))
        _, faces = _YUNET_DET.detect(bgr_img)
    if faces is None or len(faces) == 0:
        scrfd = _ensure_scrfd_kps_detector(cv2)
        if scrfd is not None:
            try:
                scrfd.setScoreThreshold(max(0.32, float(score_thresh)))
                _, faces = scrfd.detect(bgr_img)
            except Exception:
                faces = None
    if faces is None or len(faces) == 0:
        return None
    # Prefer largest face closest to center of ROI
    best = max(
        faces,
        key=lambda f: float(f[2]) * float(f[3]) * (1.0 - 0.35 * abs((float(f[0]) + float(f[2]) * 0.5) / max(1, w) - 0.5)),
    )
    # 5 keypoints start at index 4: [re_x, re_y, le_x, le_y, nt_x, nt_y, rm_x, rm_y, lm_x, lm_y]
    kps = np.array(
        [
            [best[4], best[5]],
            [best[6], best[7]],
            [best[8], best[9]],
            [best[10], best[11]],
            [best[12], best[13]],
        ],
        dtype=np.float32,
    )
    return kps


def _align_crop(cv2: Any, bgr_img: np.ndarray, kps: np.ndarray, dst_template: np.ndarray, out_size: int) -> tuple[np.ndarray, np.ndarray] | None:
    m, _ = cv2.estimateAffinePartial2D(kps, dst_template, method=cv2.LMEDS)
    if m is None:
        return None
    warped = cv2.warpAffine(bgr_img, m, (out_size, out_size), borderMode=cv2.BORDER_REPLICATE)
    return warped, m


def _get_source_latent(cv2: Any, model_id: str) -> np.ndarray | None:
    mk = resolve_face_model_id(model_id)
    if mk in _SOURCE_EMB_CACHE:
        return _SOURCE_EMB_CACHE[mk]

    npy_p = FACE_SWAP_MODEL_DIR / f"source_emb_{mk}.npy"
    if npy_p.is_file():
        try:
            arr = np.load(str(npy_p)).astype(np.float32).reshape(1, 512)
            _SOURCE_EMB_CACHE[mk] = arr
            return arr
        except Exception:
            pass

    img_p = FACE_MODELS_ASSET_DIR / FACE_MODEL_CATALOG[mk]["file"]
    if not img_p.is_file():
        return None
    bgr = cv2.imread(str(img_p), cv2.IMREAD_COLOR)
    if bgr is None:
        return None
    kps = _detect_best_kps(cv2, bgr, score_thresh=0.40)
    if kps is None:
        log.warning("face_swap_3d: no face landmarks detected on preset %s", mk)
        return None
    aligned = _align_crop(cv2, bgr, kps, _ARCFACE_DST_112, 112)
    if aligned is None:
        return None
    crop_112, _ = aligned
    rgb = cv2.cvtColor(crop_112, cv2.COLOR_BGR2RGB).astype(np.float32)
    blob = np.transpose((rgb - 127.5) / 127.5, (2, 0, 1))[None, :, :, :]
    emb = _ARCFACE_SESS.run(None, {_ARCFACE_IN: blob})[0].astype(np.float32).reshape(1, 512)
    nrm = float(np.linalg.norm(emb))
    if nrm < 1e-6:
        return None
    emb /= nrm
    latent = emb @ _EMAP
    ln = float(np.linalg.norm(latent))
    if ln < 1e-6:
        return None
    latent = (latent / ln).astype(np.float32)
    _SOURCE_EMB_CACHE[mk] = latent
    try:
        np.save(str(npy_p), latent)
    except Exception:
        pass
    return latent


def _apply_dreamy_doll_beauty(bgr: np.ndarray, cv2: Any) -> np.ndarray:
    """Soft dreamy porcelain skin + subtle Orton glow for jp_kawaii_* beauty masks (no harsh unsharp)."""
    if bgr is None or bgr.size == 0:
        return bgr
    out = bgr.copy()
    try:
        smooth = cv2.bilateralFilter(out, 7, 42, 42)
        out = cv2.addWeighted(out, 0.48, smooth, 0.52, 0.0)
        glow = cv2.GaussianBlur(out, (0, 0), 2.2)
        f_out = out.astype(np.float32) / 255.0
        f_glow = glow.astype(np.float32) / 255.0
        screen = 1.0 - (1.0 - f_out) * (1.0 - f_glow)
        blended = f_out * 0.87 + screen * 0.13
        # Gentle warm rosy-peach tint (BGR: slight R boost, tiny B trim)
        blended[:, :, 2] = np.clip(blended[:, :, 2] * 1.03 + 0.012, 0.0, 1.0)
        blended[:, :, 1] = np.clip(blended[:, :, 1] * 1.005, 0.0, 1.0)
        blended[:, :, 0] = np.clip(blended[:, :, 0] * 0.985, 0.0, 1.0)
        return np.clip(blended * 255.0, 0, 255).astype(np.uint8)
    except Exception:
        return bgr


def _apply_virtual_character_shader(swapped_bgr: np.ndarray, cv2: Any) -> np.ndarray:
    """Give swapped face an unmistakable stylized TikTok 3D Doll matte-porcelain finish (v115C).
    Operates purely in 128x128 canonical ArcFace space — zero jaw warping, zero painted eye dots,
    zero asymmetric blink artifacts! Keeps crisp natural iris sparkle & eyelashes while adding silky
    porcelain skin, soft rosy-peach cheekbone blush, and subtle satin rose-pink lip warmth.
    """
    try:
        sh, sw = swapped_bgr.shape[:2]
        # 1. Silky matte-porcelain skin smoothing (bilateral 5, 28, 28) strictly on skin pixels
        smooth = cv2.bilateralFilter(swapped_bgr, 5, 28, 28)
        hsv = cv2.cvtColor(swapped_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        val = hsv[:, :, 2]
        sat = hsv[:, :, 1]
        # Blend weight: 1.0 on bright/mid skin, 0.0 on dark eyes/brows/lashes & vivid lips
        skin_w = np.clip((val - 68.0) / 55.0, 0.0, 1.0) * np.clip((130.0 - sat) / 60.0, 0.0, 1.0)
        # Keep center eye-band sharper so iris catchlights & natural blinks stay 100% crisp
        yy = np.linspace(0.0, 1.0, sh, dtype=np.float32)[:, None]
        eye_protect = np.exp(-((yy - 0.42) / 0.10) ** 2)
        skin_w = np.clip(skin_w * (1.0 - 0.72 * eye_protect), 0.0, 1.0)
        skin_w3 = cv2.GaussianBlur(skin_w, (5, 5), 0)[:, :, None]

        # Crisp unsharp detail on eyes/lips/brows, silky porcelain on cheeks/forehead/chin
        crisp = cv2.addWeighted(swapped_bgr, 1.28, cv2.GaussianBlur(swapped_bgr, (0, 0), 0.8), -0.28, 0)
        out_f = smooth.astype(np.float32) * skin_w3 + crisp.astype(np.float32) * (1.0 - skin_w3)

        # 2. Gentle rosy-peach TikTok cheekbone blush at canonical cheeks (34, 72) & (94, 72)
        gy, gx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        sx = sw / 128.0
        sy = sh / 128.0
        sig2 = 2.0 * ((13.0 * sx) ** 2)
        blush_l = np.exp(-(((gx - 34.0 * sx) ** 2 + (gy - 72.0 * sy) ** 2) / max(1.0, sig2)))
        blush_r = np.exp(-(((gx - 94.0 * sx) ** 2 + (gy - 72.0 * sy) ** 2) / max(1.0, sig2)))
        blush_m = (np.maximum(blush_l, blush_r) * skin_w3[:, :, 0] * 0.18)[:, :, None]
        peach_bgr = np.array([150.0, 144.0, 236.0], dtype=np.float32)[None, None, :]
        out_f = out_f * (1.0 - blush_m) + (out_f * 0.40 + peach_bgr * 0.60) * blush_m

        # 3. Subtle satin rose-pink lip warmth around canonical mouth (64, 94), rx=18, ry=9
        mouth_d2 = ((gx - 64.0 * sx) / max(1.0, 18.0 * sx)) ** 2 + ((gy - 94.0 * sy) / max(1.0, 9.0 * sy)) ** 2
        mouth_roi = np.exp(-1.4 * mouth_d2)
        # Gate strictly to mid-luminance lip pixels so dark inner mouth & bright teeth remain natural
        lip_gate = np.clip((val - 62.0) / 38.0, 0.0, 1.0) * np.clip((195.0 - val) / 45.0, 0.0, 1.0)
        lip_m = (cv2.GaussianBlur(mouth_roi * lip_gate, (5, 5), 0) * 0.16)[:, :, None]
        rose_bgr = np.array([132.0, 108.0, 224.0], dtype=np.float32)[None, None, :]
        out_f = out_f * (1.0 - lip_m) + rose_bgr * lip_m

        out_u8 = np.clip(out_f, 0, 255).astype(np.uint8)
        lab = cv2.cvtColor(out_u8, cv2.COLOR_BGR2LAB).astype(np.float32)
        lab[:, :, 0] = np.clip(lab[:, :, 0] + 4.5, 0.0, 255.0)
        lab[:, :, 1] = np.clip(lab[:, :, 1] + 2.5, 0.0, 255.0)
        return cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2BGR)
    except Exception:
        return swapped_bgr


def _soft_color_match(src_bgr: np.ndarray, ref_bgr: np.ndarray, strength: float = 0.28, cv2: Any = None) -> np.ndarray:
    """Lab-space skin-tone/luminance matching so swapped faces blend naturally with scene lighting."""
    if cv2 is not None:
        try:
            src_lab = cv2.cvtColor(src_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
            ref_lab = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
            s_mean = src_lab.mean(axis=(0, 1), keepdims=True)
            s_std = src_lab.std(axis=(0, 1), keepdims=True) + 1e-4
            r_mean = ref_lab.mean(axis=(0, 1), keepdims=True)
            r_std = ref_lab.std(axis=(0, 1), keepdims=True) + 1e-4
            ratio = np.clip(r_std / s_std, 0.72, 1.38)
            matched_lab = (src_lab - s_mean) * ratio + r_mean
            blended_lab = np.clip(src_lab * (1.0 - strength) + matched_lab * strength, 0, 255).astype(np.uint8)
            return cv2.cvtColor(blended_lab, cv2.COLOR_LAB2BGR)
        except Exception:
            pass
    out = src_bgr.astype(np.float32)
    ref = ref_bgr.astype(np.float32)
    s_mean = out.mean(axis=(0, 1), keepdims=True)
    s_std = out.std(axis=(0, 1), keepdims=True) + 1e-4
    r_mean = ref.mean(axis=(0, 1), keepdims=True)
    r_std = ref.std(axis=(0, 1), keepdims=True) + 1e-4
    matched = (out - s_mean) * (r_std / s_std) + r_mean
    blended = out * (1.0 - strength) + matched * strength
    return np.clip(blended, 0, 255).astype(np.uint8)


def swap_face_in_roi(
    cv2: Any,
    frame_bgr: np.ndarray,
    box_xyxy: tuple[int, int, int, int],
    *,
    model_id: str = "pixar_girl_sweet",
    hint_kps: Any = None,
) -> bool:
    """Replace a face inside `box_xyxy` with the selected 3D model preset in-place.

    Returns True on success, or False if landmarks/models are unavailable (caller falls back to Gaussian blur).
    """
    if frame_bgr is None or frame_bgr.size == 0:
        return False
    fh, fw = frame_bgr.shape[:2]
    x1, y1, x2, y2 = (int(box_xyxy[0]), int(box_xyxy[1]), int(box_xyxy[2]), int(box_xyxy[3]))
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    if bw < 16 or bh < 16:
        return False

    # Expand search region slightly so YuNet catches all 5 landmarks reliably
    pad_x = int(round(bw * 0.36))
    pad_y = int(round(bh * 0.38))
    rx1 = max(0, x1 - pad_x)
    ry1 = max(0, y1 - pad_y)
    rx2 = min(fw, x2 + pad_x)
    ry2 = min(fh, y2 + pad_y)
    roi = frame_bgr[ry1:ry2, rx1:rx2]
    if roi.shape[0] < 24 or roi.shape[1] < 24:
        return False

    with _LOCK:
        if not _ensure_sessions(cv2):
            return False
        latent = _get_source_latent(cv2, model_id)
        if latent is None:
            return False
        det_scale = min(1.0, 320.0 / float(max(roi.shape[0], roi.shape[1])))
        if det_scale < 1.0:
            roi_det = cv2.resize(
                roi,
                (max(24, int(round(roi.shape[1] * det_scale))), max(24, int(round(roi.shape[0] * det_scale)))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            roi_det = roi
        kps_roi = _detect_best_kps(cv2, roi_det, score_thresh=0.40)
        if kps_roi is None:
            # Stage-2 fallback: CLAHE luminance boost for backlit/HDR/dim faces
            try:
                ycrcb = cv2.cvtColor(roi_det, cv2.COLOR_BGR2YCrCb)
                clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(6, 6))
                ycrcb[:, :, 0] = clahe.apply(ycrcb[:, :, 0])
                roi_boost = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
                kps_roi = _detect_best_kps(cv2, roi_boost, score_thresh=0.26)
            except Exception:
                kps_roi = None
        used_hint_kps = False
        if kps_roi is None and isinstance(hint_kps, (list, tuple, np.ndarray)) and len(hint_kps) == 5:
            try:
                rw_roi, rh_roi = float(roi.shape[1]), float(roi.shape[0])
                pts_h = np.array([[float(p[0]) - float(rx1), float(p[1]) - float(ry1)] for p in hint_kps], dtype=np.float32)
                if np.all(np.isfinite(pts_h)) and np.all(
                    (pts_h[:, 0] >= -0.15 * rw_roi)
                    & (pts_h[:, 0] <= 1.15 * rw_roi)
                    & (pts_h[:, 1] >= -0.15 * rh_roi)
                    & (pts_h[:, 1] <= 1.15 * rh_roi)
                ):
                    kps_roi = pts_h
                    used_hint_kps = True
            except Exception:
                kps_roi = None
        if kps_roi is None:
            return False
        if (not used_hint_kps) and det_scale < 1.0:
            kps_roi = kps_roi / float(det_scale)

        # Reject extreme near-90° side profile while keeping natural 3/4 angles (~65° yaw) on the 3D model
        eye_dist = float(np.linalg.norm(kps_roi[0] - kps_roi[1]))
        eye_mid_x = float(0.5 * (kps_roi[0][0] + kps_roi[1][0]))
        eye_mid_y = float(0.5 * (kps_roi[0][1] + kps_roi[1][1]))
        mouth_mid_y = float(0.5 * (kps_roi[3][1] + kps_roi[4][1]))
        nose_x = float(kps_roi[2][0])
        yaw_asym = abs(nose_x - eye_mid_x) / max(1.0, 0.5 * eye_dist)
        if (
            eye_dist < max(5.0, bw * 0.11)
            or eye_dist < 4.0
            or (mouth_mid_y - eye_mid_y) < max(5.0, bh * 0.11)
            or (mouth_mid_y - eye_mid_y) < 4.0
            or yaw_asym > 1.18
        ):
            return False

        aligned = _align_crop(cv2, roi, kps_roi, _ARCFACE_DST_128, 128)
        if aligned is None:
            return False
        crop_128, mat = aligned

        rgb_128 = cv2.cvtColor(crop_128, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        blob_tgt = np.transpose(rgb_128, (2, 0, 1))[None, :, :, :].astype(np.float32)
        try:
            out_rgb = _SWAPPER_SESS.run(None, {_SWAPPER_IN_TGT: blob_tgt, _SWAPPER_IN_SRC: latent})[0][0]
        except Exception as exc:
            log.warning("face_swap_3d: inference error: %s", exc)
            return False

    swapped_rgb = np.clip(np.transpose(out_rgb, (1, 2, 0)) * 255.0, 0, 255).astype(np.uint8)
    swapped_bgr = cv2.cvtColor(swapped_rgb, cv2.COLOR_RGB2BGR)
    # Stylized matte-porcelain 3D virtual-character finish (unmistakably virtual, not raw deepfake)
    swapped_bgr = _apply_virtual_character_shader(swapped_bgr, cv2)
    swapped_bgr = _soft_color_match(swapped_bgr, crop_128, strength=0.28, cv2=cv2)

    # Inverse warp onto ROI with smooth feathered elliptical face mask
    inv_mat = cv2.invertAffineTransform(mat)
    rh, rw = roi.shape[:2]
    warped_face = cv2.warpAffine(swapped_bgr, inv_mat, (rw, rh), borderMode=cv2.BORDER_REPLICATE)

    mask_128 = np.zeros((128, 128), dtype=np.float32)
    cv2.ellipse(mask_128, (64, 66), (50, 58), 0, 0, 360, 1.0, -1)
    mask_128 = cv2.GaussianBlur(mask_128, (19, 19), 0)
    warped_mask = cv2.warpAffine(mask_128, inv_mat, (rw, rh), flags=cv2.INTER_LINEAR, borderValue=0.0)
    mask_3 = np.clip(warped_mask, 0.0, 1.0)[:, :, None]

    blended = warped_face.astype(np.float32) * mask_3 + roi.astype(np.float32) * (1.0 - mask_3)
    frame_bgr[ry1:ry2, rx1:rx2] = np.clip(blended, 0, 255).astype(np.uint8)
    return True
