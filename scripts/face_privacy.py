#!/usr/bin/env python3
"""
OpenCV YuNet + SFace Face Detection, Clustering & Selective Face Masking Engine.

Stores lightweight ONNX models in shared `03_voice_clone/model/opencv_face/`
and per-project face clusters / config / thumbnails in `<project_root>/04_workspace/face_privacy/`.
"""

from __future__ import annotations

import difflib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
FACE_MODEL_DIR = REPO_ROOT / "03_voice_clone" / "model" / "opencv_face"
MEDIA_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")


def _safe_replace(src: Path | str, dst: Path | str, retries: int = 12, base_delay: float = 0.2) -> None:
    """Windows-safe os.replace retrying transient WinError 32 / PermissionError locks."""
    import gc

    src_s = str(src)
    dst_s = str(dst)
    last_exc: PermissionError | None = None
    for attempt in range(max(1, int(retries))):
        try:
            os.replace(src_s, dst_s)
            return
        except PermissionError as exc:
            last_exc = exc
            if attempt + 1 >= retries:
                break
            gc.collect()
            time.sleep(min(1.5, float(base_delay) * (1.35 ** attempt)))
    if last_exc is not None:
        raise last_exc

YUNET_MODEL_NAME = "face_detection_yunet_2023mar.onnx"
SCRFD_MODEL_NAME = "det_10g.onnx"
SFACE_MODEL_NAME = "face_recognition_sface_2021dec.onnx"
PLATE_MODEL_NAME = "license_plate_v1s_vn.onnx"
PLATE_OCR_MODEL_NAME = "cct_xs_v1_global.onnx"

YUNET_URLS = [
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
]
SFACE_URLS = [
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
]
PLATE_URLS = [
    "https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/main/license-plate-finetune-v1s.onnx",
    "https://huggingface.co/neitpm/vn-plate-detection-benchmark/resolve/main/weights/yolov8l_server.onnx",
    "https://huggingface.co/joker5914/yolov8n-license-plate/resolve/main/best.onnx",
    "https://huggingface.co/ml-debi/yolov8-license-plate-detection/resolve/main/best.onnx",
]
PLATE_OCR_URLS = [
    "https://github.com/ankandrew/fast-plate-ocr/releases/download/arg-plates/cct_xs_v1_global.onnx",
]
PLATE_OCR_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"

FACE_EMOJI_CATALOG: dict[str, str] = {
    "cool": "1f60e.webp",
    "disguise": "1f978.webp",
    "laugh": "1f602.webp",
    "giggle": "1f92d.webp",
    "hearts": "1f970.webp",
    "cat": "1f638.webp",
    "cat_love": "1f63b.webp",
    "dog": "1f415.webp",
    "pig": "1f416.webp",
    "panda": "1f43c.webp",
    "rabbit": "1f407.webp",
    "fox": "1f98a.webp",
    "frog": "1f438.webp",
    "bear": "1f43b.webp",
    "monkey": "1f648.webp",
    "chick": "1f425.webp",
    "lion": "1f981.webp",
    "cow": "1f42e.webp",
    "penguin": "1f427.webp",
    "unicorn": "1f984.webp",
    "robot": "1f916.webp",
}

ANIMAL_EMOJI_KEYS: list[str] = [
    "cat", "cat_love", "dog", "pig", "panda", "rabbit", "fox",
    "frog", "bear", "monkey", "chick", "lion", "cow", "penguin", "unicorn",
]

DEFAULT_FACE_PRIVACY_CONFIG: dict[str, Any] = {
    "enabled": False,
    "mode": "blur_selected",  # "blur_selected" | "keep_selected"
    "style": "emoji",         # "gaussian" | "pixelate" | "emoji" | "ai_face_3d"
    "icon": "random_person",  # key in FACE_EMOJI_CATALOG or "random_person" | "random_animal"
    "face_model": "pixar_girl_sweet",  # key in face_swap_3d.FACE_MODEL_CATALOG
    "face_overrides": {},  # {face_id: {"style": ..., "icon": ..., "face_model": ...}}
    "padding": 1.25,
    "hold_sec": 0.65,
    "selected_face_ids": [],
    "force_blur_clips": [],
    "plate_blur_enabled": False,
    "plate_blur_mode": "blur_all",   # "blur_all" | "blur_selected" | "keep_selected"
    "plate_blur_style": "pixelate",  # "pixelate" | "gaussian" | "solid"
    "selected_plate_ids": [],
}

_CV2_MOD: Any = None
_CV2_LOCK = threading.Lock()
_MODEL_LOCK = threading.Lock()
_PLATE_ENGINE_LOCK = threading.Lock()
_PLATE_ENGINE_CACHE: "_PlateEngine | None" = None
_PLATE_OCR_LOCK = threading.Lock()
_PLATE_OCR_CACHE: "_PlateOcrEngine | None" = None
_HW_ENC_CACHE: tuple[str, list[str]] | None = None
_EMOJI_BGRA_CACHE: np.ndarray | None = None
_EMOJI_ICON_CACHE: dict[str, np.ndarray] = {}
_EMOJI_FRAMES_CACHE: dict[str, tuple[list[np.ndarray], float]] = {}


def release_privacy_models() -> None:
    """Unload cached ONNX sessions and animated sticker frame buffers to free RAM and GPU VRAM."""
    global _PLATE_ENGINE_CACHE, _PLATE_OCR_CACHE, _EMOJI_BGRA_CACHE
    with _PLATE_ENGINE_LOCK:
        _PLATE_ENGINE_CACHE = None
    with _PLATE_OCR_LOCK:
        _PLATE_OCR_CACHE = None
    with _MODEL_LOCK:
        _EMOJI_BGRA_CACHE = None
        _EMOJI_ICON_CACHE.clear()
        _EMOJI_FRAMES_CACHE.clear()
    try:
        import face_swap_3d as _fs3d
        _fs3d.release_face_swap_cache()
    except Exception:
        pass
    try:
        import gc
        gc.collect()
    except Exception:
        pass
    try:
        import sys as _sys
        if "torch" in _sys.modules:
            _torch = _sys.modules["torch"]
            if _torch.cuda.is_available():
                _torch.cuda.empty_cache()
    except Exception:
        pass


def _ensure_cv2() -> Any:
    global _CV2_MOD
    if _CV2_MOD is not None:
        return _CV2_MOD
    with _CV2_LOCK:
        if _CV2_MOD is not None:
            return _CV2_MOD
        try:
            import cv2  # type: ignore
            _CV2_MOD = cv2
            return _CV2_MOD
        except ImportError:
            print("[FacePrivacy] Đang tự động cài đặt opencv-contrib-python...")
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "opencv-contrib-python"],
                check=False,
                timeout=300,
            )
            importlib.invalidate_caches()
            import cv2  # type: ignore
            _CV2_MOD = cv2
            return _CV2_MOD


def _download_file(urls: list[str], dest: Path, min_bytes: int = 50_000) -> bool:
    if dest.exists() and dest.stat().st_size >= min_bytes:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    for url in urls:
        try:
            try:
                import requests
                with requests.get(url, stream=True, timeout=60, allow_redirects=True) as resp:
                    if resp.status_code != 200:
                        continue
                    with tmp.open("wb") as f:
                        for chunk in resp.iter_content(chunk_size=131072):
                            if chunk:
                                f.write(chunk)
            except ImportError:
                import urllib.request
                with urllib.request.urlopen(url, timeout=60) as resp:
                    tmp.write_bytes(resp.read())
            if tmp.exists() and tmp.stat().st_size >= min_bytes:
                os.replace(tmp, dest)
                return True
        except Exception:
            pass
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    return dest.exists() and dest.stat().st_size >= min_bytes


def _ensure_face_models() -> tuple[Path | None, Path | None]:
    with _MODEL_LOCK:
        yunet_p = FACE_MODEL_DIR / YUNET_MODEL_NAME
        sface_p = FACE_MODEL_DIR / SFACE_MODEL_NAME
        ok_yn = _download_file(YUNET_URLS, yunet_p, min_bytes=50_000)
        ok_sf = _download_file(SFACE_URLS, sface_p, min_bytes=1_000_000)
        return (yunet_p if ok_yn else None, sface_p if ok_sf else None)


def _ensure_plate_model() -> Path | None:
    with _MODEL_LOCK:
        plate_p = FACE_MODEL_DIR / PLATE_MODEL_NAME
        ok = _download_file(PLATE_URLS, plate_p, min_bytes=1_000_000)
        return plate_p if ok else None


def _runtime():
    try:
        import gpu_runtime
    except ImportError:
        from scripts import gpu_runtime
    return gpu_runtime


def _plate_runtime():
    runtime = _runtime()
    runtime.READY.wait()
    if runtime.STATE["phase"] == "ready":
        import torch  # Preload CUDA and cuDNN DLLs before ORT.
    return runtime


def _run_plate(engine, tensor):
    try:
        result = engine.session.run(None, {engine.input_name: tensor})
    except Exception:
        if "CUDAExecutionProvider" not in engine.session.get_providers():
            raise
        engine.session.set_providers(["CPUExecutionProvider"])
        result = engine.session.run(None, {engine.input_name: tensor})
    gpu = "CUDAExecutionProvider" in engine.session.get_providers()
    engine.runtime.report("OCR" if isinstance(engine, _PlateOcrEngine) else "Biển số", "CUDA" if gpu else "CPU")
    return result


class _PlateEngine:
    """YOLOv8/YOLO11 ONNX license plate detector running via onnxruntime."""

    def __init__(self, model_path: Path) -> None:
        self.runtime = _plate_runtime()
        import onnxruntime as ort  # type: ignore

        self.cv2 = _ensure_cv2()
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
        ih = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], (int, np.integer)) and int(shape[2]) > 0 else 640
        iw = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], (int, np.integer)) and int(shape[3]) > 0 else 640
        self.in_h = ih
        self.in_w = iw

    def _detect_single(
        self,
        bgr_img: np.ndarray,
        conf_threshold: float,
        nms_threshold: float,
        min_bw: float = 15.0,
        min_bh: float = 9.0,
        min_ar: float = 0.92,
    ) -> list[dict[str, float]]:
        cv2 = self.cv2
        oh, ow = bgr_img.shape[:2]
        if oh <= 0 or ow <= 0:
            return []

        ratio = min(float(self.in_w) / float(ow), float(self.in_h) / float(oh))
        nw = max(1, int(round(ow * ratio)))
        nh = max(1, int(round(oh * ratio)))
        pad_x = (self.in_w - nw) // 2
        pad_y = (self.in_h - nh) // 2

        resized = cv2.resize(
            bgr_img,
            (nw, nh),
            interpolation=cv2.INTER_AREA if ratio < 1.0 else cv2.INTER_LINEAR,
        )
        canvas = np.full((self.in_h, self.in_w, 3), 114, dtype=np.uint8)
        canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized

        rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) * (1.0 / 255.0)
        blob = np.transpose(rgb, (2, 0, 1))[None, ...]

        with self._run_lock:
            outputs = _run_plate(self, blob)
        if not outputs:
            return []

        arr = np.asarray(outputs[0], dtype=np.float32)
        if arr.ndim == 3:
            arr = arr[0]
        if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] < 5:
            return []

        if arr.shape[0] < arr.shape[1] and arr.shape[0] <= 64:
            arr = arr.T

        if arr.shape[1] == 6 and arr.shape[0] <= 300 and np.all(arr[:, 2] >= arr[:, 0]) and np.all(arr[:, 3] >= arr[:, 1]):
            results: list[dict[str, float]] = []
            for row in arr:
                score = float(row[4])
                if score < conf_threshold:
                    continue
                x1, y1, x2, y2 = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                if max(x2, y2) <= 1.5 and self.in_w > 32:
                    x1, x2 = x1 * self.in_w, x2 * self.in_w
                    y1, y2 = y1 * self.in_h, y2 * self.in_h
                ox1 = (x1 - pad_x) / ratio
                oy1 = (y1 - pad_y) / ratio
                ox2 = (x2 - pad_x) / ratio
                oy2 = (y2 - pad_y) / ratio
                bw = ox2 - ox1
                bh = oy2 - oy1
                ar = bw / max(1.0, bh)
                if bw < min_bw or bh < min_bh or bw > ow * 0.65 or bh > oh * 0.45 or ar < min_ar or ar > 5.8:
                    continue
                results.append({"cx": (ox1 + ox2) * 0.5, "cy": (oy1 + oy2) * 0.5, "w": bw, "h": bh, "score": score})
            return results

        scores = arr[:, 4] if arr.shape[1] == 5 else arr[:, 4:].max(axis=1)
        keep = scores >= conf_threshold
        if not np.any(keep):
            return []

        cand = arr[keep]
        cand_scores = scores[keep]
        if float(cand[:, 2:4].max()) <= 1.5 and self.in_w > 32:
            cand = cand.copy()
            cand[:, 0] *= self.in_w
            cand[:, 1] *= self.in_h
            cand[:, 2] *= self.in_w
            cand[:, 3] *= self.in_h

        xywh_boxes: list[list[float]] = []
        valid_scores: list[float] = []
        parsed: list[tuple[float, float, float, float, float]] = []

        for row, sc in zip(cand, cand_scores):
            cx = (float(row[0]) - pad_x) / ratio
            cy = (float(row[1]) - pad_y) / ratio
            bw = float(row[2]) / ratio
            bh = float(row[3]) / ratio
            ar = bw / max(1.0, bh)
            if bw < min_bw or bh < min_bh or bw > ow * 0.65 or bh > oh * 0.45 or ar < min_ar or ar > 5.8:
                continue
            if cx + bw * 0.5 <= 0 or cy + bh * 0.5 <= 0 or cx - bw * 0.5 >= ow or cy - bh * 0.5 >= oh:
                continue
            xywh_boxes.append([cx - bw * 0.5, cy - bh * 0.5, bw, bh])
            valid_scores.append(float(sc))
            parsed.append((cx, cy, bw, bh, float(sc)))

        if not xywh_boxes:
            return []

        idxs = cv2.dnn.NMSBoxes(xywh_boxes, valid_scores, float(conf_threshold), float(nms_threshold))
        if len(idxs) == 0:
            return []

        flat_idxs = np.asarray(idxs).reshape(-1).tolist()
        return [
            {
                "cx": parsed[i][0],
                "cy": parsed[i][1],
                "w": parsed[i][2],
                "h": parsed[i][3],
                "score": parsed[i][4],
            }
            for i in flat_idxs
        ]

    def detect(
        self,
        bgr_img: np.ndarray,
        conf_threshold: float = 0.45,
        nms_threshold: float = 0.45,
    ) -> list[dict[str, float]]:
        cv2 = self.cv2
        oh, ow = bgr_img.shape[:2]
        if oh <= 0 or ow <= 0:
            return []

        # Pass 1: Standard full-frame detection (lower min-size + AR catches VN 2-line motorbike plates)
        merged = self._detect_single(bgr_img, conf_threshold=conf_threshold, nms_threshold=nms_threshold)

        # Pass 2: CLAHE contrast-boosted pass for glare/night/backlit street plates
        if conf_threshold <= 0.36:
            try:
                ycrcb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2YCrCb)
                clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
                ycrcb[:, :, 0] = clahe.apply(ycrcb[:, :, 0])
                boosted = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
                merged.extend(self._detect_single(boosted, conf_threshold=max(0.18, conf_threshold - 0.04), nms_threshold=nms_threshold))
            except Exception:
                pass

        # Pass 3: Lower-65% zoomed ROI fallback for distant plates on wide road shots
        if not merged and oh >= 480 and conf_threshold <= 0.48:
            try:
                y_off = int(oh * 0.35)
                roi = bgr_img[y_off:, :]
                roi_dets = self._detect_single(roi, conf_threshold=max(0.20, conf_threshold - 0.05), nms_threshold=nms_threshold)
                for rd in roi_dets:
                    rd["cy"] = float(rd["cy"]) + float(y_off)
                    merged.append(rd)
            except Exception:
                pass

        if len(merged) <= 1:
            return merged
        xywh = [[d["cx"] - d["w"] * 0.5, d["cy"] - d["h"] * 0.5, d["w"], d["h"]] for d in merged]
        scs = [float(d["score"]) for d in merged]
        idxs = cv2.dnn.NMSBoxes(xywh, scs, float(min(scs)) * 0.99, float(nms_threshold))
        if len(idxs) == 0:
            return merged[:1]
        return [merged[int(i)] for i in np.asarray(idxs).reshape(-1).tolist()]


def _get_plate_engine() -> _PlateEngine | None:
    global _PLATE_ENGINE_CACHE
    if _PLATE_ENGINE_CACHE is not None:
        return _PLATE_ENGINE_CACHE
    with _PLATE_ENGINE_LOCK:
        if _PLATE_ENGINE_CACHE is not None:
            return _PLATE_ENGINE_CACHE
        model_p = _ensure_plate_model()
        if model_p is None:
            print("[PlatePrivacy WARN] Không tải được model nhận diện biển số ONNX.")
            return None
        try:
            _PLATE_ENGINE_CACHE = _PlateEngine(model_p)
            return _PLATE_ENGINE_CACHE
        except Exception as exc:
            print(f"[PlatePrivacy WARN] Không khởi tạo được ONNXRuntime cho biển số ({exc}).")
            return None


def _ensure_plate_ocr_model() -> Path | None:
    with _MODEL_LOCK:
        ocr_p = FACE_MODEL_DIR / PLATE_OCR_MODEL_NAME
        ok = _download_file(PLATE_OCR_URLS, ocr_p, min_bytes=500_000)
        return ocr_p if ok else None


class _PlateOcrEngine:
    """Lightweight ONNX license plate OCR recognizer (`cct_xs_v1_global.onnx`)."""

    def __init__(self, model_path: Path) -> None:
        self.runtime = _plate_runtime()
        import onnxruntime as ort  # type: ignore

        self.cv2 = _ensure_cv2()
        self._run_lock = threading.Lock()
        avail = ort.get_available_providers()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in avail else ["CPUExecutionProvider"]
        try:
            self.session = ort.InferenceSession(str(model_path), providers=providers)
        except Exception:
            self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])

        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_type = str(inp.type or "")
        shape = inp.shape
        # Check NHWC (B, 64, 128, 3) vs NCHW (B, 3, 64, 128)
        self.nchw = bool(len(shape) == 4 and shape[1] in (1, 3))
        if self.nchw:
            self.in_h = int(shape[2]) if isinstance(shape[2], (int, np.integer)) and int(shape[2]) > 0 else 64
            self.in_w = int(shape[3]) if isinstance(shape[3], (int, np.integer)) and int(shape[3]) > 0 else 128
            self.channels = int(shape[1]) if isinstance(shape[1], (int, np.integer)) and int(shape[1]) > 0 else 3
        else:
            self.in_h = int(shape[1]) if len(shape) == 4 and isinstance(shape[1], (int, np.integer)) and int(shape[1]) > 0 else 64
            self.in_w = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], (int, np.integer)) and int(shape[2]) > 0 else 128
            self.channels = int(shape[3]) if len(shape) == 4 and isinstance(shape[3], (int, np.integer)) and int(shape[3]) > 0 else 3
        self.expect_uint8 = "uint8" in self.input_type.lower()

    def read_text(self, bgr_crop: np.ndarray) -> str:
        if bgr_crop is None or bgr_crop.size == 0:
            return ""
        cv2 = self.cv2
        resized = cv2.resize(bgr_crop, (self.in_w, self.in_h), interpolation=cv2.INTER_LINEAR)
        if self.channels == 1:
            arr_img = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)[..., None]
        else:
            arr_img = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)

        if self.expect_uint8:
            tensor = arr_img.astype(np.uint8)
        else:
            tensor = arr_img.astype(np.float32) * (1.0 / 255.0)

        if self.nchw:
            tensor = np.transpose(tensor, (2, 0, 1))
        batch = tensor[None, ...]

        with self._run_lock:
            outputs = _run_plate(self, batch)
        if not outputs:
            return ""

        raw = np.asarray(outputs[0], dtype=np.float32)
        if raw.ndim >= 3:
            raw = raw[0]
        if raw.ndim == 2 and raw.shape[1] == len(PLATE_OCR_ALPHABET):
            logits = raw
        else:
            flat = raw.reshape(-1)
            n_alpha = len(PLATE_OCR_ALPHABET)
            if flat.size == 0 or flat.size % n_alpha != 0:
                return ""
            logits = flat.reshape(-1, n_alpha)

        idxs = np.argmax(logits, axis=1)
        chars: list[str] = []
        for idx in idxs:
            ii = int(idx)
            if 0 <= ii < len(PLATE_OCR_ALPHABET):
                ch = PLATE_OCR_ALPHABET[ii]
                if ch != "_" and ch.isalnum():
                    chars.append(ch)
        return "".join(chars).upper()


def _get_plate_ocr_engine() -> _PlateOcrEngine | None:
    global _PLATE_OCR_CACHE
    if _PLATE_OCR_CACHE is not None:
        return _PLATE_OCR_CACHE
    with _PLATE_OCR_LOCK:
        if _PLATE_OCR_CACHE is not None:
            return _PLATE_OCR_CACHE
        ocr_p = _ensure_plate_ocr_model()
        if ocr_p is None:
            print("[PlatePrivacy WARN] Không tải được model OCR biển số ONNX.")
            return None
        try:
            _PLATE_OCR_CACHE = _PlateOcrEngine(ocr_p)
            return _PLATE_OCR_CACHE
        except Exception as exc:
            print(f"[PlatePrivacy WARN] Không khởi tạo được OCR biển số ({exc}).")
            return None


def _is_plausible_vn_plate_text(text: str) -> bool:
    """Validate whether OCR text structurally matches a realistic Vietnamese license plate."""
    clean = re.sub(r"[^A-Z0-9]", "", str(text or "").upper())
    if len(clean) < 4 or len(set(clean)) < 3:
        return False
    counts: dict[str, int] = {}
    for ch in clean:
        counts[ch] = counts.get(ch, 0) + 1
    if (max(counts.values()) / float(len(clean))) >= 0.55:
        return False
    n_digits = sum(1 for ch in clean if ch.isdigit())
    n_alpha = sum(1 for ch in clean if ch.isalpha())
    if n_digits < 2:
        return False
    vn_prefix = bool(re.match(r"^(?:\d{2}[A-Z0-9]|[A-Z]{2}\d{2}|[0-9][A-Z][0-9])", clean))
    return vn_prefix or (n_digits >= 3 and n_alpha >= 1)


def _compute_skin_ratio(cv2: Any, bgr_patch: np.ndarray) -> float:
    """Return fraction of pixels falling within YCrCb human skin tone gamut."""
    if bgr_patch is None or bgr_patch.size == 0:
        return 0.0
    ycrcb = cv2.cvtColor(bgr_patch, cv2.COLOR_BGR2YCrCb)
    y = ycrcb[:, :, 0]
    cr = ycrcb[:, :, 1]
    cb = ycrcb[:, :, 2]
    skin = (y > 60) & (cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)
    return float(np.mean(skin))


def _compute_border_skin_ratio(
    cv2: Any,
    orig_frame: np.ndarray,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
) -> float:
    """Return skin-tone pixel fraction strictly in the outer border surrounding the candidate box."""
    oh, ow = orig_frame.shape[:2]
    ring_x1 = max(0, int(round(cx - bw * 0.80)))
    ring_y1 = max(0, int(round(cy - bh * 0.85)))
    ring_x2 = min(ow, int(round(cx + bw * 0.80)))
    ring_y2 = min(oh, int(round(cy + bh * 0.85)))
    if ring_x2 - ring_x1 < 6 or ring_y2 - ring_y1 < 6:
        return 0.0
    patch = orig_frame[ring_y1:ring_y2, ring_x1:ring_x2]
    mask = np.ones(patch.shape[:2], dtype=bool)
    in_x1 = max(0, int(round(cx - bw * 0.5)) - ring_x1)
    in_y1 = max(0, int(round(cy - bh * 0.5)) - ring_y1)
    in_x2 = min(patch.shape[1], int(round(cx + bw * 0.5)) - ring_x1)
    in_y2 = min(patch.shape[0], int(round(cy + bh * 0.5)) - ring_y1)
    if in_x2 > in_x1 and in_y2 > in_y1:
        mask[in_y1:in_y2, in_x1:in_x2] = False
    if not np.any(mask):
        return 0.0
    ycrcb = cv2.cvtColor(patch, cv2.COLOR_BGR2YCrCb)
    y = ycrcb[:, :, 0]
    cr = ycrcb[:, :, 1]
    cb = ycrcb[:, :, 2]
    skin = (y > 60) & (cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)
    return float(np.mean(skin[mask]))


def _filter_plate_detections(
    cv2: Any,
    orig_frame: np.ndarray,
    raw_dets: list[dict[str, float]],
    *,
    face_boxes: list[tuple[float, float, float, float]] | None = None,
    ocr_engine: "_PlateOcrEngine | None" = None,
) -> list[dict[str, Any]]:
    """Apply 3 per-frame anti-false-positive gates (face exclusion, VN geometry + skin rejection, OCR check)."""
    if not raw_dets or orig_frame is None or orig_frame.size == 0:
        return []
    oh, ow = orig_frame.shape[:2]
    if oh <= 0 or ow <= 0:
        return []

    expanded_faces: list[tuple[float, float, float, float]] = []
    for fbox in (face_boxes or []):
        fx1, fy1, fx2, fy2 = float(fbox[0]), float(fbox[1]), float(fbox[2]), float(fbox[3])
        fw = max(1.0, fx2 - fx1)
        fh = max(1.0, fy2 - fy1)
        expanded_faces.append(
            (fx1 - 0.12 * fw, fy1 - 0.12 * fh, fx2 + 0.12 * fw, fy2 + 0.22 * fh)
        )

    kept: list[dict[str, Any]] = []
    for d in raw_dets:
        cx, cy = float(d["cx"]), float(d["cy"])
        bw, bh = float(d["w"]), float(d["h"])
        score = float(d["score"])

        # Gate 2a: Vietnamese plate proportions & minimum size
        ar = bw / max(1.0, bh)
        if bw < 22.0 or bh < 10.0 or ar < 1.05 or ar > 5.8:
            continue

        px1 = cx - bw * 0.5
        py1 = cy - bh * 0.5
        px2 = cx + bw * 0.5
        py2 = cy + bh * 0.5
        p_area = max(1.0, bw * bh)

        # Gate 1: Reject detections overlapping an expanded detected face region (catches teeth, mouths, chin)
        on_face = False
        for fx1, fy1, fx2, fy2 in expanded_faces:
            if fx1 <= cx <= fx2 and fy1 <= cy <= fy2:
                on_face = True
                break
            ix1 = max(px1, fx1)
            iy1 = max(py1, fy1)
            ix2 = min(px2, fx2)
            iy2 = min(py2, fy2)
            if ix2 > ix1 and iy2 > iy1:
                if ((ix2 - ix1) * (iy2 - iy1)) / p_area >= 0.20:
                    on_face = True
                    break
        if on_face:
            continue

        # Gate 2b: Skin-tone & contrast check on tight crop + surrounding context ring
        crop = _extract_plate_crop(orig_frame, cx, cy, bw, bh)
        if crop is None or crop.size == 0:
            continue
        gray_std = float(np.std(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)))
        if gray_std < 18.0:
            continue

        crop_skin = _compute_skin_ratio(cv2, crop)
        if crop_skin >= 0.40:
            continue

        border_skin = _compute_border_skin_ratio(cv2, orig_frame, cx, cy, bw, bh)
        if border_skin >= 0.52 and score < 0.85:
            continue

        # Gate 3: VN OCR structural verification + dual-confidence threshold
        ptxt = ""
        if ocr_engine is not None and bw >= 36.0:
            try:
                ptxt = ocr_engine.read_text(crop)
            except Exception:
                ptxt = ""
        ocr_ok = _is_plausible_vn_plate_text(ptxt)

        accepted = (
            score >= 0.72
            or (ocr_ok and score >= 0.45)
            or (bw < 56.0 and score >= 0.58 and crop_skin < 0.16 and border_skin < 0.30 and gray_std >= 26.0)
        )
        if not accepted:
            continue

        kept.append({**d, "ocr_text": ptxt, "ocr_ok": ocr_ok})

    return kept


def _plate_visual_embed(cv2: Any, crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0:
        return np.zeros((160,), dtype=np.float32)
    small = cv2.resize(crop, (48, 24), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    patch = cv2.resize(gray, (12, 6), interpolation=cv2.INTER_AREA).astype(np.float32).flatten() / 255.0
    patch = patch - float(patch.mean())
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    edge_patch = cv2.resize(mag, (8, 4), interpolation=cv2.INTER_AREA).flatten()
    edge_patch = edge_patch / (float(edge_patch.max()) + 1e-6)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist_h = cv2.calcHist([hsv], [0], None, [24], [0, 180]).flatten()
    hist_s = cv2.calcHist([hsv], [1], None, [32], [0, 256]).flatten()
    vec = np.concatenate(
        [
            patch,
            edge_patch,
            hist_h / (hist_h.sum() + 1e-6),
            hist_s / (hist_s.sum() + 1e-6),
        ]
    ).astype(np.float32)
    return _l2_norm(vec)


def _plate_text_similarity(a: str, b: str) -> float:
    sa = re.sub(r"[^A-Z0-9]", "", str(a or "").upper())
    sb = re.sub(r"[^A-Z0-9]", "", str(b or "").upper())
    if len(sa) < 4 or len(sb) < 4:
        return 0.0
    ratio = difflib.SequenceMatcher(None, sa, sb).ratio()
    if len(sa) >= 5 and len(sb) >= 5 and sa[-4:] == sb[-4:]:
        ratio = max(ratio, 0.82)
    return float(ratio)


def _match_plate_cluster_id(
    text: str,
    emb: np.ndarray,
    plate_items: list[dict[str, Any]],
    text_thresh: float = 0.68,
    vis_thresh: float = 0.86,
) -> tuple[str | None, float]:
    best_id: str | None = None
    best_score = -1.0
    clean_t = re.sub(r"[^A-Z0-9]", "", str(text or "").upper())
    for item in plate_items:
        pid = str(item.get("id") or "")
        ptxt = str(item.get("plate_text") or "")
        pemb = item.get("emb")
        if len(clean_t) >= 4 and len(ptxt) >= 4:
            sc = _plate_text_similarity(clean_t, ptxt)
            ok = sc >= text_thresh
        elif isinstance(pemb, np.ndarray) and pemb.size == emb.size and emb.size > 0:
            sc = _cosine_sim(emb, pemb)
            ok = sc >= vis_thresh
        else:
            continue
        if ok and sc > best_score:
            best_score = sc
            best_id = pid
    return best_id, best_score


def _l2_norm(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-8:
        return vec
    return (vec / norm).astype(np.float32)


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))


def _is_valid_face_geometry(bx: float, by: float, bw: float, bh: float, row: Any) -> bool:
    """Reject non-face false positives (soup bowls, plates, back-of-head) while accepting 3/4 & side profiles."""
    if bw < 6.0 or bh < 6.0:
        return False
    ratio = bw / max(1.0, bh)
    if ratio < 0.40 or ratio > 1.90:
        return False
    if row is None or len(row) < 14:
        return True
    try:
        re_x, re_y = float(row[4]), float(row[5])
        le_x, le_y = float(row[6]), float(row[7])
        nt_x, nt_y = float(row[8]), float(row[9])
        rm_x, rm_y = float(row[10]), float(row[11])
        lm_x, lm_y = float(row[12]), float(row[13])
        score = float(row[14]) if len(row) > 14 else 0.65
    except (TypeError, ValueError):
        return False
    eye_span = abs(le_x - re_x)
    # Allow narrower horizontal eye span on high-confidence 3/4 and side-profile detections
    min_eye_ratio = 0.05 if score >= 0.54 else 0.11
    if eye_span < min_eye_ratio * bw:
        return False
    eye_mid_y = 0.5 * (re_y + le_y)
    mouth_mid_y = 0.5 * (rm_y + lm_y)
    if (mouth_mid_y - eye_mid_y) < 0.14 * bh:
        return False
    mx1, my1 = bx - 0.25 * bw, by - 0.25 * bh
    mx2, my2 = bx + 1.25 * bw, by + 1.25 * bh
    inside = sum(
        1
        for px, py in ((re_x, re_y), (le_x, le_y), (nt_x, nt_y), (rm_x, rm_y), (lm_x, lm_y))
        if mx1 <= px <= mx2 and my1 <= py <= my2
    )
    return inside >= 4


class _ScrfdDetector:
    """Pure ONNXRuntime InsightFace SCRFD (det_10g.onnx) returning YuNet-compatible 15-float rows."""

    def __init__(self, model_path: Path, cv2: Any, score_threshold: float = 0.50, input_size: tuple[int, int] = (640, 640)) -> None:
        import onnxruntime as ort

        self.cv2 = cv2
        self.input_size = input_size
        self.score_threshold = float(score_threshold)
        self.nms_threshold = 0.40
        self.strides = (8, 16, 32)
        self.num_anchors = 2
        self._center_cache: dict[tuple[int, int, int], np.ndarray] = {}
        self.sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.input_name = self.sess.get_inputs()[0].name

    def setInputSize(self, size: tuple[int, int]) -> None:
        # Fixed 640x640 letterbox yields optimal SCRFD accuracy
        pass

    def setScoreThreshold(self, threshold: float) -> None:
        self.score_threshold = float(threshold)

    def _anchor_centers(self, h: int, w: int, stride: int) -> np.ndarray:
        key = (h, w, stride)
        cached = self._center_cache.get(key)
        if cached is not None:
            return cached
        centers = np.stack(np.mgrid[:h, :w][::-1], axis=-1).astype(np.float32)
        centers = (centers * stride).reshape((-1, 2))
        centers = np.stack([centers] * self.num_anchors, axis=1).reshape((-1, 2))
        if len(self._center_cache) < 32:
            self._center_cache[key] = centers
        return centers

    def detect(self, bgr_img: np.ndarray) -> tuple[int, np.ndarray | None]:
        ih, iw = bgr_img.shape[:2]
        if ih <= 0 or iw <= 0:
            return 1, None
        in_w, in_h = self.input_size
        scale = min(in_h / float(ih), in_w / float(iw))
        nw = max(1, int(round(iw * scale)))
        nh = max(1, int(round(ih * scale)))
        resized = self.cv2.resize(bgr_img, (nw, nh), interpolation=self.cv2.INTER_LINEAR)
        canvas = np.zeros((in_h, in_w, 3), dtype=np.uint8)
        canvas[:nh, :nw, :] = resized
        blob = self.cv2.dnn.blobFromImage(canvas, 1.0 / 128.0, (in_w, in_w), (127.5, 127.5, 127.5), swapRB=True)
        outs = self.sess.run(None, {self.input_name: blob})
        fmc = 3
        scores_list: list[np.ndarray] = []
        boxes_list: list[np.ndarray] = []
        kps_list: list[np.ndarray] = []
        for idx, stride in enumerate(self.strides):
            scores = outs[idx].reshape(-1)
            bbox_preds = outs[idx + fmc] * stride
            kps_preds = outs[idx + fmc * 2] * stride
            pos = np.where(scores >= self.score_threshold)[0]
            if pos.size == 0:
                continue
            centers = self._anchor_centers(in_h // stride, in_w // stride, stride)
            pos_c = centers[pos]
            bp = bbox_preds[pos]
            x1 = (pos_c[:, 0] - bp[:, 0]) / scale
            y1 = (pos_c[:, 1] - bp[:, 1]) / scale
            x2 = (pos_c[:, 0] + bp[:, 2]) / scale
            y2 = (pos_c[:, 1] + bp[:, 3]) / scale
            boxes = np.stack([x1, y1, x2 - x1, y2 - y1], axis=-1)
            kp = kps_preds[pos].reshape((-1, 5, 2))
            kpx = (pos_c[:, 0:1] + kp[:, :, 0]) / scale
            kpy = (pos_c[:, 1:2] + kp[:, :, 1]) / scale
            kps = np.stack([kpx, kpy], axis=-1).reshape((-1, 10))
            scores_list.append(scores[pos])
            boxes_list.append(boxes)
            kps_list.append(kps)
        if not scores_list:
            return 1, None
        all_scores = np.concatenate(scores_list, axis=0)
        all_boxes = np.concatenate(boxes_list, axis=0)
        all_kps = np.concatenate(kps_list, axis=0)
        idxs = self.cv2.dnn.NMSBoxes(
            all_boxes.tolist(),
            all_scores.astype(float).tolist(),
            self.score_threshold,
            self.nms_threshold,
        )
        if idxs is None or len(idxs) == 0:
            return 1, None
        keep = np.array(idxs).reshape(-1)
        rows = np.concatenate(
            [all_boxes[keep], all_kps[keep], all_scores[keep, None]],
            axis=1,
        ).astype(np.float32)
        return 1, rows


class _FaceEngine:
    """Wrapper over SCRFD (det_10g) / YuNet + SFace with offline Haar+HSV/HOG fallback."""

    def __init__(self) -> None:
        self.cv2 = _ensure_cv2()
        yunet_p, sface_p = _ensure_face_models()
        scrfd_p = FACE_MODEL_DIR / SCRFD_MODEL_NAME
        self.use_onnx = False
        self.use_scrfd = False
        self.cpu_pair = None
        self.detector: Any = None
        self.recognizer: Any = None
        self.haar: Any = None

        if (
            sface_p is not None
            and hasattr(self.cv2, "FaceRecognizerSF")
            and (scrfd_p.is_file() or (yunet_p is not None and hasattr(self.cv2, "FaceDetectorYN")))
        ):
            try:
                self.recognizer = self.cv2.FaceRecognizerSF.create(str(sface_p), "")
                if scrfd_p.is_file() and scrfd_p.stat().st_size > 10_000_000:
                    try:
                        self.detector = _ScrfdDetector(scrfd_p, self.cv2, score_threshold=0.50)
                        self.use_scrfd = True
                        self.use_onnx = True
                        _runtime().report("Khuôn mặt", "SCRFD-ONNX")
                    except Exception as scrfd_exc:
                        print(f"[FacePrivacy WARN] SCRFD init lỗi ({scrfd_exc}), fallback YuNet.")
                        self.use_scrfd = False
                if not self.use_onnx and yunet_p is not None and hasattr(self.cv2, "FaceDetectorYN"):
                    self.detector = self.cv2.FaceDetectorYN.create(
                        str(yunet_p),
                        "",
                        (320, 320),
                        0.62,
                        0.3,
                        5000,
                    )
                    self.use_onnx = True
                    _runtime().report("Khuôn mặt", "CPU")
                    try:
                        cv = self.cv2
                        backend, target = cv.dnn.DNN_BACKEND_CUDA, cv.dnn.DNN_TARGET_CUDA
                        if cv.cuda.getCudaEnabledDeviceCount() and target in cv.dnn.getAvailableTargets(backend):
                            detector = cv.FaceDetectorYN.create(str(yunet_p), "", (320, 320), 0.62, 0.3, 5000, backend, target)
                            recognizer = cv.FaceRecognizerSF.create(str(sface_p), "", backend, target)
                            detector.detect(np.zeros((320, 320, 3), np.uint8))
                            recognizer.feature(np.zeros((112, 112, 3), np.uint8))
                            self.cpu_pair = self.detector, self.recognizer
                            self.detector, self.recognizer = detector, recognizer
                            _runtime().report("Khuôn mặt", "CUDA")
                    except Exception:
                        pass  # Retain initialized CPU detectors on non-CUDA OpenCV builds.
            except Exception as exc:
                print(f"[FacePrivacy WARN] Không khởi tạo được SCRFD/YuNet/SFace ({exc}), chuyển sang fallback.")
                self.use_onnx = False

        if not self.use_onnx:
            haar_xml = Path(self.cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            self.haar = self.cv2.CascadeClassifier(str(haar_xml))

    def _face_call(self, image, threshold=None):
        def run():
            if threshold is None:
                return self.recognizer.feature(image)
            self.detector.setInputSize((image.shape[1], image.shape[0]))
            if hasattr(self.detector, "setScoreThreshold"):
                self.detector.setScoreThreshold(float(threshold))
            return self.detector.detect(image)
        try:
            return run()
        except Exception:
            if self.cpu_pair is None:
                raise
            self.detector, self.recognizer = self.cpu_pair
            self.cpu_pair = None
            _runtime().report("Khuôn mặt", "CPU")
            return run()

    def _fallback_embed(self, bgr_img: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
        cv2 = self.cv2
        ih, iw = bgr_img.shape[:2]
        x1, y1 = max(0, x), max(0, y)
        x2, y2 = min(iw, x + w), min(ih, y + h)
        crop = bgr_img[y1:y2, x1:x2]
        if crop.size == 0:
            return np.zeros((128,), dtype=np.float32)
        small = cv2.resize(crop, (32, 32), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist_h = cv2.calcHist([hsv], [0], None, [32], [0, 180]).flatten()
        hist_s = cv2.calcHist([hsv], [1], None, [32], [0, 256]).flatten()
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        patch = cv2.resize(gray, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
        vec = np.concatenate([hist_h / (hist_h.sum() + 1e-6), hist_s / (hist_s.sum() + 1e-6), patch / 255.0]).astype(np.float32)
        return _l2_norm(vec)

    @staticmethod
    def _dedupe_overlapping_face_boxes(
        items: list[dict[str, Any]],
        iou_thresh: float = 0.35,
    ) -> list[dict[str, Any]]:
        """Keep only the strongest detection when multiple boxes overlap or point to the same face."""
        if len(items) <= 1:
            return items
        ordered = sorted(items, key=lambda d: (float(d.get("score") or 0.0), float(d.get("area") or 0.0)), reverse=True)
        kept: list[dict[str, Any]] = []
        for cand in ordered:
            x1, y1, x2, y2 = cand["xyxy"]
            cw = max(1.0, x2 - x1)
            ch = max(1.0, y2 - y1)
            cx = 0.5 * (x1 + x2)
            cy = 0.5 * (y1 + y2)
            dup = False
            for prev in kept:
                px1, py1, px2, py2 = prev["xyxy"]
                pw = max(1.0, px2 - px1)
                ph = max(1.0, py2 - py1)
                px = 0.5 * (px1 + px2)
                py = 0.5 * (py1 + py2)
                ix1, iy1 = max(x1, px1), max(y1, py1)
                ix2, iy2 = min(x2, px2), min(y2, py2)
                iw_box = max(0.0, ix2 - ix1)
                ih_box = max(0.0, iy2 - iy1)
                inter = iw_box * ih_box
                union = (cw * ch) + (pw * ph) - inter
                iou = (inter / union) if union > 0 else 0.0
                center_dist = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
                min_dim = min(cw, ch, pw, ph)
                if iou >= iou_thresh or center_dist < 0.45 * min_dim:
                    dup = True
                    break
            if not dup:
                kept.append(cand)
        return kept

    def detect_boxes(
        self,
        bgr_img: np.ndarray,
        score_threshold: float = 0.62,
        min_box_px: int = 18,
    ) -> list[tuple[float, float, float, float]]:
        """Lightweight face-only bounding box detection without SFace embedding computation."""
        cv2 = self.cv2
        ih, iw = bgr_img.shape[:2]
        boxes: list[tuple[float, float, float, float]] = []
        if ih <= 0 or iw <= 0:
            return boxes
        if self.use_onnx and self.detector is not None:
            _, faces = self._face_call(bgr_img, score_threshold)
            raw_items: list[dict[str, Any]] = []
            if faces is not None and len(faces) > 0:
                for row in faces:
                    bx, by, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                    score = float(row[14]) if len(row) > 14 else 0.75
                    if score < score_threshold or bw < min_box_px or bh < min_box_px:
                        continue
                    raw_items.append({"xyxy": (bx, by, bx + bw, by + bh), "score": score, "area": bw * bh})
            return [tuple(it["xyxy"]) for it in self._dedupe_overlapping_face_boxes(raw_items)]
        if self.haar is not None and not self.haar.empty():
            gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
            dets = self.haar.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(min_box_px, min_box_px))
            raw_items = [
                {"xyxy": (float(bx), float(by), float(bx + bw), float(by + bh)), "score": 0.7, "area": float(bw * bh)}
                for bx, by, bw, bh in dets
            ]
            return [tuple(it["xyxy"]) for it in self._dedupe_overlapping_face_boxes(raw_items)]
        return boxes

    def detect_and_embed(
        self,
        bgr_img: np.ndarray,
        score_threshold: float = 0.66,
        min_box_px: int = 20,
        enable_tilt_recovery: bool = False,
    ) -> list[dict[str, Any]]:
        cv2 = self.cv2
        ih, iw = bgr_img.shape[:2]
        results: list[dict[str, Any]] = []

        if self.use_onnx and self.detector is not None and self.recognizer is not None:
            _, faces = self._face_call(bgr_img, score_threshold)
            eff_score_thresh = score_threshold
            raw_cands: list[dict[str, Any]] = []

            def _collect_rows(arr: Any, min_sc: float, inv_scale: float = 1.0) -> None:
                if arr is None or len(arr) == 0:
                    return
                for row_in in arr:
                    row = row_in.copy() if inv_scale != 1.0 else row_in
                    if inv_scale != 1.0:
                        for idx_c in range(min(14, len(row))):
                            row[idx_c] = float(row[idx_c]) * inv_scale
                    bx, by, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                    score = float(row[14]) if len(row) > 14 else 0.75
                    if score < min_sc or bw < min_box_px or bh < min_box_px:
                        continue
                    if bx + bw <= 0 or by + bh <= 0 or bx >= iw or by >= ih:
                        continue
                    if not _is_valid_face_geometry(bx, by, bw, bh, row):
                        continue
                    raw_cands.append({"xyxy": (bx, by, bx + bw, by + bh), "score": score, "area": bw * bh, "row": row})

            _collect_rows(faces, score_threshold, 1.0)
            if score_threshold <= 0.50 and (not raw_cands or score_threshold <= 0.40):
                # Run CLAHE luminance boost pass only when primary pass missed or static low-threshold scan
                try:
                    ycrcb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2YCrCb)
                    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
                    ycrcb[:, :, 0] = clahe.apply(ycrcb[:, :, 0])
                    boosted = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
                    eff_score_thresh = max(0.40, score_threshold - 0.06)
                    _, faces_b = self._face_call(boosted, eff_score_thresh)
                    _collect_rows(faces_b, eff_score_thresh, 1.0)
                except Exception:
                    pass
            # Tilted-head / looking-down recovery pass (±22°) only for static/opt-in scans when primary+CLAHE missed
            if (enable_tilt_recovery or score_threshold <= 0.40) and not raw_cands and max(ih, iw) <= 1280:
                try:
                    cx_r, cy_r = iw * 0.5, ih * 0.5
                    tilt_floor = max(0.46, score_threshold - 0.02)
                    for angle in (-22.0, 22.0):
                        m_rot = cv2.getRotationMatrix2D((cx_r, cy_r), angle, 1.0)
                        rot_img = cv2.warpAffine(bgr_img, m_rot, (iw, ih), borderMode=cv2.BORDER_REPLICATE)
                        _, faces_r = self._face_call(rot_img, tilt_floor)
                        if faces_r is None or len(faces_r) == 0:
                            continue
                        m_inv = cv2.invertAffineTransform(m_rot)
                        for r_row in faces_r:
                            r_sc = float(r_row[14]) if len(r_row) > 14 else 0.0
                            if r_sc < tilt_floor:
                                continue
                            r_copy = r_row.copy()
                            rx, ry, rw, rh = float(r_row[0]), float(r_row[1]), float(r_row[2]), float(r_row[3])
                            corners = np.array(
                                [[rx, ry, 1.0], [rx + rw, ry, 1.0], [rx, ry + rh, 1.0], [rx + rw, ry + rh, 1.0]],
                                dtype=np.float32,
                            )
                            orig_c = corners @ m_inv.T
                            ox1 = float(max(0.0, np.min(orig_c[:, 0])))
                            oy1 = float(max(0.0, np.min(orig_c[:, 1])))
                            ox2 = float(min(iw, np.max(orig_c[:, 0])))
                            oy2 = float(min(ih, np.max(orig_c[:, 1])))
                            ow, oh = ox2 - ox1, oy2 - oy1
                            if ow < min_box_px or oh < min_box_px:
                                continue
                            r_copy[0], r_copy[1], r_copy[2], r_copy[3] = ox1, oy1, ow, oh
                            for kp_i in range(4, 14, 2):
                                px_r, py_r = float(r_row[kp_i]), float(r_row[kp_i + 1])
                                op = np.array([px_r, py_r, 1.0], dtype=np.float32) @ m_inv.T
                                r_copy[kp_i], r_copy[kp_i + 1] = float(op[0]), float(op[1])
                            if _is_valid_face_geometry(ox1, oy1, ow, oh, r_copy):
                                raw_cands.append({"xyxy": (ox1, oy1, ox2, oy2), "score": r_sc, "area": ow * oh, "row": r_copy})
                except Exception:
                    pass
            if not raw_cands and score_threshold <= 0.46 and max(ih, iw) <= 1080:
                # 1.35x upscaled fallback pass catches small/distant faces on wide shots
                try:
                    up_s = 1.35
                    up_img = cv2.resize(bgr_img, (max(1, int(round(iw * up_s))), max(1, int(round(ih * up_s)))), interpolation=cv2.INTER_CUBIC)
                    eff_up = max(0.34, score_threshold - 0.06)
                    _, faces_u = self._face_call(up_img, eff_up)
                    _collect_rows(faces_u, eff_up, 1.0 / up_s)
                except Exception:
                    pass
            if not raw_cands:
                return []
            for cand in self._dedupe_overlapping_face_boxes(raw_cands):
                row = cand["row"]
                bx, by, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                score = float(cand["score"])
                # Frontal symmetry check using eye + nose landmarks
                rx, lx, nx = float(row[4]), float(row[6]), float(row[8])
                eye_span = abs(lx - rx)
                frontal = 0.7
                if eye_span > 4.0:
                    mid_x = 0.5 * (rx + lx)
                    asym = abs(nx - mid_x) / (0.5 * eye_span)
                    frontal = max(0.3, 1.0 - min(0.7, asym * 0.45))
                try:
                    aligned = self.recognizer.alignCrop(bgr_img, row)
                    feat = self._face_call(aligned).reshape(-1).astype(np.float32)
                    emb = _l2_norm(feat)
                except Exception:
                    emb = self._fallback_embed(bgr_img, int(bx), int(by), int(bw), int(bh))
                area_bonus = min(1.0, (bw * bh) / float(max(1, (min(iw, ih) * 0.28) ** 2)))
                quality = float(score * (0.55 + 0.25 * frontal + 0.20 * area_bonus))
                lap_var = 100.0
                try:
                    cx1, cy1 = max(0, int(round(bx))), max(0, int(round(by)))
                    cx2, cy2 = min(iw, int(round(bx + bw))), min(ih, int(round(by + bh)))
                    if cx2 - cx1 >= 8 and cy2 - cy1 >= 8:
                        g_crop = cv2.cvtColor(bgr_img[cy1:cy2, cx1:cx2], cv2.COLOR_BGR2GRAY)
                        lap_var = float(cv2.Laplacian(g_crop, cv2.CV_64F).var())
                except Exception:
                    lap_var = 100.0
                kps_pts = (
                    [
                        [round(float(row[4]), 2), round(float(row[5]), 2)],
                        [round(float(row[6]), 2), round(float(row[7]), 2)],
                        [round(float(row[8]), 2), round(float(row[9]), 2)],
                        [round(float(row[10]), 2), round(float(row[11]), 2)],
                        [round(float(row[12]), 2), round(float(row[13]), 2)],
                    ]
                    if len(row) >= 14
                    else None
                )
                results.append(
                    {
                        "box": (bx, by, bw, bh),
                        "score": score,
                        "quality": quality,
                        "emb": emb,
                        "lap_var": lap_var,
                        "kps": kps_pts,
                    }
                )
            return results

        if self.haar is not None and not self.haar.empty():
            gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            rects = self.haar.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(min_box_px, min_box_px))
            for (x, y, w, h) in rects:
                emb = self._fallback_embed(bgr_img, int(x), int(y), int(w), int(h))
                quality = 0.7 + 0.3 * min(1.0, (w * h) / float(max(1, (min(iw, ih) * 0.28) ** 2)))
                lap_var = 100.0
                try:
                    cx1, cy1 = max(0, int(x)), max(0, int(y))
                    cx2, cy2 = min(iw, int(x + w)), min(ih, int(y + h))
                    if cx2 - cx1 >= 8 and cy2 - cy1 >= 8:
                        lap_var = float(cv2.Laplacian(gray[cy1:cy2, cx1:cx2], cv2.CV_64F).var())
                except Exception:
                    lap_var = 100.0
                results.append(
                    {
                        "box": (float(x), float(y), float(w), float(h)),
                        "score": 0.75,
                        "quality": float(quality),
                        "emb": emb,
                        "lap_var": lap_var,
                        "kps": None,
                    }
                )
        return results


def _privacy_dir(project_root: Path) -> Path:
    return Path(project_root) / "04_workspace" / "face_privacy"


VALID_FACE_MODELS: tuple[str, ...] = (
    "virtual_girl_3d",
    "virtual_boy_3d",
)


def _resolve_face_model_compat(model_id: str | None) -> str:
    try:
        import face_swap_3d as _fs3d
        return _fs3d.resolve_face_model_id(model_id)
    except Exception:
        raw = str(model_id or "").strip().lower()
        if raw in VALID_FACE_MODELS:
            return raw
        return "virtual_boy_3d" if any(k in raw for k in ("boy", "prince", "male", "nam")) else "virtual_girl_3d"


def normalize_face_config(cfg: dict[str, Any] | None) -> dict[str, Any]:
    raw = cfg if isinstance(cfg, dict) else {}
    mode = str(raw.get("mode") or "blur_selected").strip()
    if mode not in ("blur_selected", "keep_selected", "blur_all"):
        mode = "blur_selected"
    style = str(raw.get("style") or "emoji").strip()
    if style not in ("gaussian", "pixelate", "emoji", "ai_face_3d"):
        style = "emoji"
    icon = str(raw.get("icon") or "random_person").strip()
    if icon not in ("random_person", "random_animal") and icon not in FACE_EMOJI_CATALOG:
        icon = "random_person"
    face_model = _resolve_face_model_compat(raw.get("face_model"))
    try:
        padding = float(raw.get("padding") or 1.25)
    except (TypeError, ValueError):
        padding = 1.25
    padding = round(max(1.0, min(2.2, padding)), 2)

    try:
        hold_sec = float(raw.get("hold_sec") if raw.get("hold_sec") is not None else 0.65)
    except (TypeError, ValueError):
        hold_sec = 0.65
    hold_sec = round(max(0.15, min(2.5, hold_sec)), 2)

    plate_mode = str(raw.get("plate_blur_mode") or "blur_all").strip()
    if plate_mode not in ("blur_all", "blur_selected", "keep_selected"):
        plate_mode = "blur_all"

    plate_style = str(raw.get("plate_blur_style") or "pixelate").strip()
    if plate_style not in ("pixelate", "gaussian", "solid"):
        plate_style = "pixelate"

    raw_ids = raw.get("selected_face_ids")
    if not isinstance(raw_ids, list):
        raw_ids = []
    seen: set[str] = set()
    sel_ids: list[str] = []
    for x in raw_ids:
        sx = str(x or "").strip()
        if sx and sx not in seen:
            seen.add(sx)
            sel_ids.append(sx)

    raw_plate_ids = raw.get("selected_plate_ids")
    if not isinstance(raw_plate_ids, list):
        raw_plate_ids = []
    seen_p: set[str] = set()
    sel_plate_ids: list[str] = []
    for x in raw_plate_ids:
        sx = str(x or "").strip()
        if sx and sx not in seen_p:
            seen_p.add(sx)
            sel_plate_ids.append(sx)

    raw_fbc = raw.get("force_blur_clips")
    if not isinstance(raw_fbc, list):
        raw_fbc = []
    seen_fbc: set[str] = set()
    fbc_list: list[str] = []
    for x in raw_fbc:
        sx = str(x or "").strip()
        if sx and sx not in seen_fbc:
            seen_fbc.add(sx)
            fbc_list.append(sx)

    raw_ov = raw.get("face_overrides")
    face_overrides: dict[str, dict[str, str]] = {}
    if isinstance(raw_ov, dict):
        for fid, ov in raw_ov.items():
            fid_s = str(fid or "").strip()
            if not fid_s or not isinstance(ov, dict):
                continue
            ov_style = str(ov.get("style") or "").strip()
            if ov_style not in ("gaussian", "pixelate", "emoji", "ai_face_3d"):
                continue
            entry: dict[str, str] = {"style": ov_style}
            ov_icon = str(ov.get("icon") or "").strip()
            if ov_icon and (ov_icon in ("random_person", "random_animal") or ov_icon in FACE_EMOJI_CATALOG):
                entry["icon"] = ov_icon
            ov_model = str(ov.get("face_model") or "").strip()
            if ov_model:
                entry["face_model"] = _resolve_face_model_compat(ov_model)
            face_overrides[fid_s] = entry

    return {
        "enabled": bool(raw.get("enabled", False)),
        "mode": mode,
        "style": style,
        "icon": icon,
        "face_model": face_model,
        "face_overrides": face_overrides,
        "padding": padding,
        "hold_sec": hold_sec,
        "selected_face_ids": sel_ids,
        "force_blur_clips": fbc_list,
        "plate_blur_enabled": bool(raw.get("plate_blur_enabled", False)),
        "plate_blur_mode": plate_mode,
        "plate_blur_style": plate_style,
        "selected_plate_ids": sel_plate_ids,
    }


def _strip_embeddings_for_ui(faces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in faces:
        if not isinstance(f, dict):
            continue
        out.append(
            {
                "id": str(f.get("id") or ""),
                "label": str(f.get("label") or ""),
                "appearances": int(f.get("appearances") or 0),
                "clip_count": int(f.get("clip_count") or 0),
                "clip_names": list(f.get("clip_names") or []),
                "thumb_name": str(f.get("thumb_name") or ""),
                "score": float(f.get("score") or 0.0),
            }
        )
    return out


def _strip_plates_for_ui(plates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pl in plates:
        if not isinstance(pl, dict):
            continue
        out.append(
            {
                "id": str(pl.get("id") or ""),
                "label": str(pl.get("label") or ""),
                "plate_text": str(pl.get("plate_text") or ""),
                "appearances": int(pl.get("appearances") or 0),
                "clip_count": int(pl.get("clip_count") or 0),
                "clip_names": list(pl.get("clip_names") or []),
                "thumb_name": str(pl.get("thumb_name") or ""),
                "score": float(pl.get("score") or 0.0),
            }
        )
    return out


def load_face_privacy_state(project_root: Path) -> dict[str, Any]:
    p_dir = _privacy_dir(project_root)
    json_p = p_dir / "faces.json"
    if not json_p.exists():
        return {
            "updated_at": 0,
            "clip_signature": [],
            "faces": [],
            "plate_updated_at": 0,
            "plate_clip_signature": [],
            "plates": [],
            "config": dict(DEFAULT_FACE_PRIVACY_CONFIG),
            "has_saved_config": False,
        }
    try:
        data = json.loads(json_p.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Invalid faces.json")
    except Exception:
        return {
            "updated_at": 0,
            "clip_signature": [],
            "faces": [],
            "plate_updated_at": 0,
            "plate_clip_signature": [],
            "plates": [],
            "config": dict(DEFAULT_FACE_PRIVACY_CONFIG),
            "has_saved_config": False,
        }
    raw_cfg = data.get("config") if isinstance(data.get("config"), dict) else {}
    if "config_customized" in data:
        has_saved = bool(data.get("config_customized"))
    else:
        # Backward compatibility for pre-flag faces.json created before emoji/random defaults
        has_saved = bool(
            raw_cfg
            and (
                raw_cfg.get("enabled")
                or raw_cfg.get("plate_blur_enabled")
                or raw_cfg.get("selected_face_ids")
                or raw_cfg.get("selected_plate_ids")
                or str(raw_cfg.get("mode") or "blur_selected") != "blur_selected"
                or str(raw_cfg.get("style") or "gaussian") != "gaussian"
                or str(raw_cfg.get("icon") or "cool") != "cool"
            )
        )
    return {
        "updated_at": int(data.get("updated_at") or 0),
        "clip_signature": data.get("clip_signature") if isinstance(data.get("clip_signature"), list) else [],
        "faces": data.get("faces") if isinstance(data.get("faces"), list) else [],
        "plate_updated_at": int(data.get("plate_updated_at") or 0),
        "plate_clip_signature": data.get("plate_clip_signature") if isinstance(data.get("plate_clip_signature"), list) else [],
        "plates": data.get("plates") if isinstance(data.get("plates"), list) else [],
        "config": normalize_face_config(raw_cfg),
        "has_saved_config": has_saved,
    }


def _write_faces_json(project_root: Path, state_data: dict[str, Any]) -> None:
    p_dir = _privacy_dir(project_root)
    p_dir.mkdir(parents=True, exist_ok=True)
    json_p = p_dir / "faces.json"
    payload = dict(state_data)
    if "config_customized" not in payload:
        if "has_saved_config" in payload:
            payload["config_customized"] = bool(payload.pop("has_saved_config"))
        elif json_p.exists():
            try:
                old = json.loads(json_p.read_text(encoding="utf-8-sig"))
                if isinstance(old, dict) and old.get("config_customized"):
                    payload["config_customized"] = True
            except Exception:
                pass
    else:
        payload.pop("has_saved_config", None)
    tmp_p = p_dir / "faces.tmp.json"
    tmp_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_p, json_p)


def save_face_privacy_config(project_root: Path, cfg_patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_face_privacy_state(project_root)
    merged_cfg = normalize_face_config({**(cur.get("config") or {}), **(cfg_patch or {})})
    cur["config"] = merged_cfg
    cur["config_customized"] = True
    _write_faces_json(project_root, cur)
    return {
        "updated_at": cur["updated_at"],
        "clip_signature": cur["clip_signature"],
        "faces": _strip_embeddings_for_ui(cur["faces"]),
        "plate_updated_at": cur["plate_updated_at"],
        "plate_clip_signature": cur["plate_clip_signature"],
        "plates": _strip_plates_for_ui(cur["plates"]),
        "config": merged_cfg,
    }


def _collect_raw_videos(project_root: Path) -> list[Path]:
    raw_dir = Path(project_root) / "02_video_tho"
    if not raw_dir.exists():
        return []
    files = [
        p
        for p in raw_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in MEDIA_VIDEO_EXTS
    ]
    files.sort(key=lambda p: p.relative_to(raw_dir).as_posix().lower())
    return files


def _build_clip_signature(videos: list[Path], raw_dir: Path) -> list[dict[str, Any]]:
    sig: list[dict[str, Any]] = []
    for p in videos:
        try:
            st = p.stat()
            sig.append(
                {
                    "name": p.relative_to(raw_dir).as_posix(),
                    "size": int(st.st_size),
                    "mtime": int(st.st_mtime),
                }
            )
        except OSError:
            pass
    return sig


def _crop_face_avatar(cv2: Any, orig_frame: np.ndarray, box_orig: tuple[float, float, float, float]) -> np.ndarray | None:
    oh, ow = orig_frame.shape[:2]
    bx, by, bw, bh = box_orig
    cx = bx + bw * 0.5
    cy = by + bh * 0.48
    side = max(bw, bh) * 1.68  # ~35% extra margin around head/hair
    x1 = max(0, int(round(cx - side * 0.5)))
    y1 = max(0, int(round(cy - side * 0.5)))
    x2 = min(ow, int(round(cx + side * 0.5)))
    y2 = min(oh, int(round(cy + side * 0.5)))
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    crop = orig_frame[y1:y2, x1:x2]
    ch, cw = crop.shape[:2]
    if abs(ch - cw) > 2:
        sq = max(ch, cw)
        canvas = np.zeros((sq, sq, 3), dtype=np.uint8)
        yo = (sq - ch) // 2
        xo = (sq - cw) // 2
        canvas[yo : yo + ch, xo : xo + cw] = crop
        crop = canvas
    return cv2.resize(crop, (160, 160), interpolation=cv2.INTER_AREA if max(ch, cw) > 160 else cv2.INTER_CUBIC)


def _sample_video_frames(cv2: Any, video_path: Path, max_samples: int = 10) -> list[tuple[int, np.ndarray]]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []
    frames: list[tuple[int, np.ndarray]] = []
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps < 1.0 or fps > 120.0:
            fps = 30.0
        if total > 0:
            dur = total / fps
            want = min(max_samples, max(2, int(round(dur / 1.1)) + 1)) if dur > 1.5 else min(4, total)
            if total <= want:
                indices = list(range(total))
            else:
                lo = min(total - 1, max(0, int(total * 0.03)))
                hi = max(lo, int(total * 0.96))
                indices = sorted(set(int(round(x)) for x in np.linspace(lo, hi, num=want)))
            idx_set = set(indices)
            max_idx = indices[-1]
            # Sequential grab/retrieve avoids slow H264 random keyframe seeks when short
            for fi in range(max_idx + 1):
                if fi in idx_set:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    frames.append((fi, fr))
                else:
                    if not cap.grab():
                        break
        else:
            step = max(1, int(round(fps * 1.2)))
            fi = 0
            while len(frames) < max_samples:
                if fi % step == 0:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    frames.append((fi, fr))
                else:
                    if not cap.grab():
                        break
                fi += 1
    finally:
        cap.release()
    return frames


def scan_project_faces(
    project_root: Path,
    force: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Scan raw clips in `02_video_tho/`, cluster unique faces, and save thumbnails + `faces.json`."""
    def _report(done: int, total: int, clip_name: str = "") -> None:
        if progress_cb is not None:
            try:
                progress_cb(int(done), int(total), str(clip_name or ""))
            except Exception:
                pass

    project_root = Path(project_root)
    raw_dir = project_root / "02_video_tho"
    p_dir = _privacy_dir(project_root)
    thumbs_dir = p_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    videos = _collect_raw_videos(project_root)
    clip_sig = _build_clip_signature(videos, raw_dir)
    prev_state = load_face_privacy_state(project_root)
    prev_cfg = normalize_face_config(prev_state.get("config"))

    if not force and prev_state.get("clip_signature") == clip_sig and prev_state.get("updated_at"):
        faces_prev = prev_state.get("faces") or []
        thumbs_ok = all(
            (thumbs_dir / str(f.get("thumb_name") or "")).exists()
            for f in faces_prev
            if f.get("thumb_name")
        )
        if thumbs_ok:
            _report(len(videos), len(videos), "")
            return {
                "ok": True,
                "cached": True,
                "updated_at": prev_state["updated_at"],
                "clip_count": len(videos),
                "faces": _strip_embeddings_for_ui(faces_prev),
                "config": prev_cfg,
            }

    if not videos:
        for old_img in thumbs_dir.glob("face_*.jpg"):
            old_img.unlink(missing_ok=True)
        if prev_state.get("clip_signature") != clip_sig:
            prev_cfg["selected_face_ids"] = []
        state_data = {
            "updated_at": int(time.time()),
            "clip_signature": clip_sig,
            "faces": [],
            "plate_updated_at": prev_state.get("plate_updated_at", 0),
            "plate_clip_signature": prev_state.get("plate_clip_signature", []),
            "plates": prev_state.get("plates", []),
            "config": prev_cfg,
        }
        _write_faces_json(project_root, state_data)
        _report(0, 0, "")
        return {
            "ok": True,
            "cached": False,
            "updated_at": state_data["updated_at"],
            "clip_count": 0,
            "faces": [],
            "config": prev_cfg,
        }

    _report(0, len(videos), "")
    engine = _FaceEngine()
    cv2 = engine.cv2
    sim_threshold = 0.35 if engine.use_onnx else 0.78

    clusters: list[dict[str, Any]] = []

    for idx, vp in enumerate(videos, start=1):
        rel_name = vp.relative_to(raw_dir).as_posix()
        _report(idx - 1, len(videos), rel_name)
        sampled = _sample_video_frames(cv2, vp, max_samples=10)
        for fi, orig_frame in sampled:
            oh, ow = orig_frame.shape[:2]
            if oh <= 0 or ow <= 0:
                continue
            scale = min(1.0, 640.0 / float(max(oh, ow)))
            scan_frame = (
                cv2.resize(orig_frame, (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))), interpolation=cv2.INTER_AREA)
                if scale < 1.0
                else orig_frame
            )
            dets = engine.detect_and_embed(scan_frame, score_threshold=0.62, min_box_px=24)
            if not dets:
                continue

            # Assign each face in this frame without collapsing 2 people in the same frame into 1 cluster
            used_cidx: set[int] = set()
            # Match strongest/highest quality detections first
            dets_sorted = sorted(dets, key=lambda d: d["quality"], reverse=True)
            for det in dets_sorted:
                emb: np.ndarray = det["emb"]
                best_ci = -1
                best_sim = -1.0
                for ci, cl in enumerate(clusters):
                    if ci in used_cidx:
                        continue
                    sim = _cosine_sim(emb, cl["emb"])
                    if sim > best_sim:
                        best_sim = sim
                        best_ci = ci

                bx, by, bw, bh = det["box"]
                orig_box = (bx / scale, by / scale, bw / scale, bh / scale)
                q = float(det["quality"])
                f_key = (rel_name, fi)

                if best_ci >= 0 and best_sim >= sim_threshold:
                    used_cidx.add(best_ci)
                    cl = clusters[best_ci]
                    cl["count"] += 1
                    cl["clips"].add(rel_name)
                    cl["frame_keys"].add(f_key)
                    cl["emb_sum"] = cl["emb_sum"] + emb
                    cl["emb"] = _l2_norm(cl["emb_sum"])
                    cl["best_score"] = max(cl["best_score"], float(det["score"]))
                    if q > cl["best_quality"] or cl["avatar"] is None:
                        av = _crop_face_avatar(cv2, orig_frame, orig_box)
                        if av is not None:
                            cl["best_quality"] = q
                            cl["avatar"] = av
                else:
                    av = _crop_face_avatar(cv2, orig_frame, orig_box)
                    if av is None:
                        continue
                    new_idx = len(clusters)
                    used_cidx.add(new_idx)
                    clusters.append(
                        {
                            "emb_sum": emb.copy(),
                            "emb": emb.copy(),
                            "count": 1,
                            "clips": {rel_name},
                            "frame_keys": {f_key},
                            "best_score": float(det["score"]),
                            "best_quality": q,
                            "avatar": av,
                        }
                    )
        _report(idx, len(videos), rel_name)

    # Conservative post-merge across poses if embeddings converged and they never co-occur in the same frame
    merge_thresh = 0.42 if engine.use_onnx else 0.85
    merged = True
    while merged and len(clusters) > 1:
        merged = False
        best_pair: tuple[int, int, float] | None = None
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                if clusters[i]["frame_keys"] & clusters[j]["frame_keys"]:
                    continue
                sim = _cosine_sim(clusters[i]["emb"], clusters[j]["emb"])
                if sim >= merge_thresh and (best_pair is None or sim > best_pair[2]):
                    best_pair = (i, j, sim)
        if best_pair is not None:
            i, j, _ = best_pair
            ci, cj = clusters[i], clusters[j]
            ci["count"] += cj["count"]
            ci["clips"] |= cj["clips"]
            ci["frame_keys"] |= cj["frame_keys"]
            ci["emb_sum"] = ci["emb_sum"] + cj["emb_sum"]
            ci["emb"] = _l2_norm(ci["emb_sum"])
            ci["best_score"] = max(ci["best_score"], cj["best_score"])
            if cj["best_quality"] > ci["best_quality"] and cj["avatar"] is not None:
                ci["best_quality"] = cj["best_quality"]
                ci["avatar"] = cj["avatar"]
            clusters.pop(j)
            merged = True

    clusters.sort(
        key=lambda c: (len(c["clips"]), c["count"], c["best_quality"]),
        reverse=True,
    )

    for old_img in thumbs_dir.glob("face_*.jpg"):
        old_img.unlink(missing_ok=True)

    faces_out: list[dict[str, Any]] = []
    valid_new_ids: set[str] = set()
    for idx, cl in enumerate(clusters, start=1):
        fid = f"face_{idx:02d}"
        thumb_name = f"{fid}.jpg"
        av = cl.get("avatar")
        if av is not None:
            ok_enc, buf = cv2.imencode(".jpg", av, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            if ok_enc:
                (thumbs_dir / thumb_name).write_bytes(buf.tobytes())
        valid_new_ids.add(fid)
        faces_out.append(
            {
                "id": fid,
                "label": f"Người #{idx}",
                "appearances": int(cl["count"]),
                "clip_count": len(cl["clips"]),
                "clip_names": sorted(cl["clips"]),
                "thumb_name": thumb_name,
                "score": round(float(cl["best_score"]), 3),
                "embedding": [round(float(v), 6) for v in cl["emb"].tolist()],
            }
        )

    # Re-read latest config so concurrent UI edits / plate scans aren't overwritten
    latest_state = load_face_privacy_state(project_root)
    latest_cfg = normalize_face_config(latest_state.get("config"))
    if prev_state.get("clip_signature") != clip_sig:
        latest_cfg["selected_face_ids"] = []
    else:
        latest_cfg["selected_face_ids"] = [x for x in latest_cfg["selected_face_ids"] if x in valid_new_ids]

    state_data = {
        "updated_at": int(time.time()),
        "clip_signature": clip_sig,
        "faces": faces_out,
        "plate_updated_at": latest_state.get("plate_updated_at", 0),
        "plate_clip_signature": latest_state.get("plate_clip_signature", []),
        "plates": latest_state.get("plates", []),
        "config": latest_cfg,
    }
    _write_faces_json(project_root, state_data)
    return {
        "ok": True,
        "cached": False,
        "updated_at": state_data["updated_at"],
        "clip_count": len(videos),
        "faces": _strip_embeddings_for_ui(faces_out),
        "config": latest_cfg,
    }


def _crop_plate_thumb(cv2: Any, orig_frame: np.ndarray, cx: float, cy: float, bw: float, bh: float) -> np.ndarray | None:
    oh, ow = orig_frame.shape[:2]
    ew = bw * 1.24
    eh = bh * 1.32
    x1 = max(0, int(round(cx - ew * 0.5)))
    y1 = max(0, int(round(cy - eh * 0.5)))
    x2 = min(ow, int(round(cx + ew * 0.5)))
    y2 = min(oh, int(round(cy + eh * 0.5)))
    if x2 - x1 < 8 or y2 - y1 < 6:
        return None
    crop = orig_frame[y1:y2, x1:x2]
    tw, th = 180, 96
    ch, cw = crop.shape[:2]
    ratio = min(float(tw) / float(cw), float(th) / float(ch))
    nw = max(1, int(round(cw * ratio)))
    nh = max(1, int(round(ch * ratio)))
    resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if ratio < 1.0 else cv2.INTER_CUBIC)
    canvas = np.full((th, tw, 3), 18, dtype=np.uint8)
    xo = (tw - nw) // 2
    yo = (th - nh) // 2
    canvas[yo : yo + nh, xo : xo + nw] = resized
    return canvas


def _extract_plate_crop(orig_frame: np.ndarray, cx: float, cy: float, bw: float, bh: float) -> np.ndarray | None:
    oh, ow = orig_frame.shape[:2]
    ew = bw * 1.06
    eh = bh * 1.08
    x1 = max(0, int(round(cx - ew * 0.5)))
    y1 = max(0, int(round(cy - eh * 0.5)))
    x2 = min(ow, int(round(cx + ew * 0.5)))
    y2 = min(oh, int(round(cy + eh * 0.5)))
    if x2 - x1 < 10 or y2 - y1 < 6:
        return None
    return orig_frame[y1:y2, x1:x2]


def scan_project_plates(
    project_root: Path,
    force: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Scan raw clips in `02_video_tho/`, detect + OCR + cluster unique license plates, and save thumbs into `faces.json`."""
    def _report(done: int, total: int, clip_name: str = "") -> None:
        if progress_cb is not None:
            try:
                progress_cb(int(done), int(total), str(clip_name or ""))
            except Exception:
                pass

    project_root = Path(project_root)
    raw_dir = project_root / "02_video_tho"
    p_dir = _privacy_dir(project_root)
    thumbs_dir = p_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    videos = _collect_raw_videos(project_root)
    clip_sig = _build_clip_signature(videos, raw_dir)
    prev_state = load_face_privacy_state(project_root)
    prev_cfg = normalize_face_config(prev_state.get("config"))

    if not force and prev_state.get("plate_clip_signature") == clip_sig and prev_state.get("plate_updated_at"):
        plates_prev = prev_state.get("plates") or []
        thumbs_ok = all(
            (thumbs_dir / str(pl.get("thumb_name") or "")).exists()
            for pl in plates_prev
            if pl.get("thumb_name")
        )
        if thumbs_ok:
            _report(len(videos), len(videos), "")
            return {
                "ok": True,
                "cached": True,
                "plate_updated_at": prev_state["plate_updated_at"],
                "clip_count": len(videos),
                "plates": _strip_plates_for_ui(plates_prev),
                "config": prev_cfg,
            }

    if not videos:
        for old_img in thumbs_dir.glob("plate_*.jpg"):
            old_img.unlink(missing_ok=True)
        latest_state = load_face_privacy_state(project_root)
        latest_cfg = normalize_face_config(latest_state.get("config"))
        if prev_state.get("plate_clip_signature") != clip_sig:
            latest_cfg["selected_plate_ids"] = []
        state_data = {
            "updated_at": int(latest_state.get("updated_at") or 0),
            "clip_signature": latest_state.get("clip_signature") or [],
            "faces": latest_state.get("faces") or [],
            "plate_updated_at": int(time.time()),
            "plate_clip_signature": clip_sig,
            "plates": [],
            "config": latest_cfg,
        }
        _write_faces_json(project_root, state_data)
        _report(0, 0, "")
        return {
            "ok": True,
            "cached": False,
            "plate_updated_at": state_data["plate_updated_at"],
            "clip_count": 0,
            "plates": [],
            "config": latest_cfg,
        }

    _report(0, len(videos), "")
    plate_engine = _get_plate_engine()
    if plate_engine is None:
        raise RuntimeError("Không khởi tạo được model nhận diện biển số ONNX.")
    ocr_engine = _get_plate_ocr_engine()
    face_guard = _FaceEngine()
    cv2 = plate_engine.cv2

    clusters: list[dict[str, Any]] = []

    def _pick_cluster_text(cl_item: dict[str, Any]) -> str:
        votes: dict[str, int] = cl_item.get("text_votes") or {}
        if not votes:
            return ""
        # Prefer longest/most frequent clean OCR text
        return max(votes.items(), key=lambda kv: (kv[1], len(kv[0])))[0]

    for idx, vp in enumerate(videos, start=1):
        rel_name = vp.relative_to(raw_dir).as_posix()
        _report(idx - 1, len(videos), rel_name)
        sampled = _sample_video_frames(cv2, vp, max_samples=12)
        for fi, orig_frame in sampled:
            oh, ow = orig_frame.shape[:2]
            if oh <= 0 or ow <= 0:
                continue
            raw_dets = plate_engine.detect(orig_frame, conf_threshold=0.45, nms_threshold=0.45)
            if not raw_dets:
                continue
            f_scale = min(1.0, 640.0 / float(max(oh, ow)))
            f_scan = cv2.resize(
                orig_frame,
                (max(1, int(round(ow * f_scale))), max(1, int(round(oh * f_scale)))),
                interpolation=cv2.INTER_AREA,
            ) if f_scale < 1.0 else orig_frame
            raw_fboxes = face_guard.detect_boxes(f_scan, score_threshold=0.52, min_box_px=16)
            face_boxes = [
                (fx1 / f_scale, fy1 / f_scale, fx2 / f_scale, fy2 / f_scale)
                for fx1, fy1, fx2, fy2 in raw_fboxes
            ]
            dets = _filter_plate_detections(
                cv2, orig_frame, raw_dets, face_boxes=face_boxes, ocr_engine=ocr_engine
            )
            if not dets:
                continue

            used_cidx: set[int] = set()
            dets_sorted = sorted(dets, key=lambda d: float(d["score"]) * (d["w"] * d["h"]), reverse=True)
            for d in dets_sorted:
                cx, cy, bw, bh, score = float(d["cx"]), float(d["cy"]), float(d["w"]), float(d["h"]), float(d["score"])
                crop = _extract_plate_crop(orig_frame, cx, cy, bw, bh)
                if crop is None:
                    continue
                text = str(d.get("ocr_text") or "")
                if not text and ocr_engine is not None:
                    text = ocr_engine.read_text(crop)
                emb = _plate_visual_embed(cv2, crop)
                area_bonus = min(1.0, (bw * bh) / float(max(1, (min(ow, oh) * 0.16) ** 2)))
                q = float(score * (0.55 + 0.30 * area_bonus + (0.15 if len(text) >= 5 else 0.0)))

                best_ci = -1
                best_sc = -1.0
                for ci, cl in enumerate(clusters):
                    if ci in used_cidx:
                        continue
                    cl_text = _pick_cluster_text(cl)
                    if len(text) >= 4 and len(cl_text) >= 4:
                        sc = _plate_text_similarity(text, cl_text)
                        ok = sc >= 0.68
                    else:
                        sc = _cosine_sim(emb, cl["emb"])
                        ok = sc >= 0.86
                    if ok and sc > best_sc:
                        best_sc = sc
                        best_ci = ci

                f_key = (rel_name, fi)
                if best_ci >= 0:
                    used_cidx.add(best_ci)
                    cl = clusters[best_ci]
                    cl["count"] += 1
                    cl["clips"].add(rel_name)
                    cl["frame_keys"].add(f_key)
                    cl["emb_sum"] = cl["emb_sum"] + emb
                    cl["emb"] = _l2_norm(cl["emb_sum"])
                    cl["best_score"] = max(cl["best_score"], score)
                    if len(text) >= 4:
                        cl["text_votes"][text] = cl["text_votes"].get(text, 0) + 1
                    if q > cl["best_quality"] or cl["thumb"] is None:
                        th_img = _crop_plate_thumb(cv2, orig_frame, cx, cy, bw, bh)
                        if th_img is not None:
                            cl["best_quality"] = q
                            cl["thumb"] = th_img
                else:
                    th_img = _crop_plate_thumb(cv2, orig_frame, cx, cy, bw, bh)
                    if th_img is None:
                        continue
                    new_idx = len(clusters)
                    used_cidx.add(new_idx)
                    votes = {text: 1} if len(text) >= 4 else {}
                    clusters.append(
                        {
                            "emb_sum": emb.copy(),
                            "emb": emb.copy(),
                            "text_votes": votes,
                            "count": 1,
                            "clips": {rel_name},
                            "frame_keys": {f_key},
                            "best_score": score,
                            "best_quality": q,
                            "thumb": th_img,
                        }
                    )
        _report(idx, len(videos), rel_name)

    # Post-merge clusters sharing strong OCR text and never co-occurring in the same frame
    merged = True
    while merged and len(clusters) > 1:
        merged = False
        best_pair: tuple[int, int, float] | None = None
        for i in range(len(clusters)):
            ti = _pick_cluster_text(clusters[i])
            for j in range(i + 1, len(clusters)):
                if clusters[i]["frame_keys"] & clusters[j]["frame_keys"]:
                    continue
                tj = _pick_cluster_text(clusters[j])
                if len(ti) >= 4 and len(tj) >= 4:
                    sc = _plate_text_similarity(ti, tj)
                    ok = sc >= 0.72
                else:
                    sc = _cosine_sim(clusters[i]["emb"], clusters[j]["emb"])
                    ok = sc >= 0.90
                if ok and (best_pair is None or sc > best_pair[2]):
                    best_pair = (i, j, sc)
        if best_pair is not None:
            i, j, _ = best_pair
            ci, cj = clusters[i], clusters[j]
            ci["count"] += cj["count"]
            ci["clips"] |= cj["clips"]
            ci["frame_keys"] |= cj["frame_keys"]
            ci["emb_sum"] = ci["emb_sum"] + cj["emb_sum"]
            ci["emb"] = _l2_norm(ci["emb_sum"])
            ci["best_score"] = max(ci["best_score"], cj["best_score"])
            for k_txt, k_cnt in cj["text_votes"].items():
                ci["text_votes"][k_txt] = ci["text_votes"].get(k_txt, 0) + k_cnt
            if cj["best_quality"] > ci["best_quality"] and cj["thumb"] is not None:
                ci["best_quality"] = cj["best_quality"]
                ci["thumb"] = cj["thumb"]
            clusters.pop(j)
            merged = True

    clusters.sort(
        key=lambda c: (len(c["clips"]), c["count"], c["best_quality"]),
        reverse=True,
    )

    for old_img in thumbs_dir.glob("plate_*.jpg"):
        old_img.unlink(missing_ok=True)

    plates_out: list[dict[str, Any]] = []
    valid_new_ids: set[str] = set()
    for idx, cl in enumerate(clusters, start=1):
        pid = f"plate_{idx:02d}"
        thumb_name = f"{pid}.jpg"
        th_img = cl.get("thumb")
        if th_img is not None:
            ok_enc, buf = cv2.imencode(".jpg", th_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            if ok_enc:
                (thumbs_dir / thumb_name).write_bytes(buf.tobytes())
        valid_new_ids.add(pid)
        best_text = _pick_cluster_text(cl)
        label = best_text if best_text else f"Biển #{idx}"
        plates_out.append(
            {
                "id": pid,
                "label": label,
                "plate_text": best_text,
                "appearances": int(cl["count"]),
                "clip_count": len(cl["clips"]),
                "clip_names": sorted(cl["clips"]),
                "thumb_name": thumb_name,
                "score": round(float(cl["best_score"]), 3),
                "embedding": [round(float(v), 6) for v in cl["emb"].tolist()],
            }
        )

    latest_state = load_face_privacy_state(project_root)
    latest_cfg = normalize_face_config(latest_state.get("config"))
    if prev_state.get("plate_clip_signature") != clip_sig:
        latest_cfg["selected_plate_ids"] = []
    else:
        latest_cfg["selected_plate_ids"] = [x for x in latest_cfg["selected_plate_ids"] if x in valid_new_ids]

    state_data = {
        "updated_at": int(latest_state.get("updated_at") or 0),
        "clip_signature": latest_state.get("clip_signature") or [],
        "faces": latest_state.get("faces") or [],
        "plate_updated_at": int(time.time()),
        "plate_clip_signature": clip_sig,
        "plates": plates_out,
        "config": latest_cfg,
    }
    _write_faces_json(project_root, state_data)
    return {
        "ok": True,
        "cached": False,
        "plate_updated_at": state_data["plate_updated_at"],
        "clip_count": len(videos),
        "plates": _strip_plates_for_ui(plates_out),
        "config": latest_cfg,
    }


def _detect_h264_encoder_fast(ffmpeg_bin: str, width: int) -> tuple[str, list[str]]:
    global _HW_ENC_CACHE
    if _HW_ENC_CACHE is not None:
        enc, base_args = _HW_ENC_CACHE
    else:
        enc, base_args = ("libx264", ["-preset", "fast", "-crf", "14"])
        try:
            probe = subprocess.run(
                [
                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                    "-c:v", "h264_nvenc", "-f", "null", "-",
                ],
                capture_output=True,
                timeout=10,
            )
            if probe.returncode == 0:
                enc = "h264_nvenc"
                base_args = ["-preset", "p5", "-rc", "vbr", "-cq", "13"]
        except Exception:
            pass
        _HW_ENC_CACHE = (enc, base_args)

    if width >= 3000:
        b_target, b_max, b_buf = ("42M", "65M", "80M")
    elif width >= 2200:
        b_target, b_max, b_buf = ("26M", "38M", "48M")
    else:
        b_target, b_max, b_buf = ("16M", "24M", "30M")
    return enc, [*base_args, "-b:v", b_target, "-maxrate", b_max, "-bufsize", b_buf]


def _get_sunglasses_emoji_bgra(cv2: Any) -> np.ndarray:
    """Create a crisp 256x256 vector-style cool sunglasses emoji BGRA sticker."""
    global _EMOJI_BGRA_CACHE
    if _EMOJI_BGRA_CACHE is not None:
        return _EMOJI_BGRA_CACHE

    sz = 256
    img = np.zeros((sz, sz, 4), dtype=np.uint8)
    cx, cy, r = sz // 2, sz // 2, 112

    # Radial gradient yellow circle
    yy, xx = np.mgrid[0:sz, 0:sz]
    dx = xx - cx
    dy = yy - cy
    dist = np.sqrt(dx * dx + dy * dy)
    inside = dist <= r
    t = np.clip(dist / float(r), 0.0, 1.0)
    # Center bright warm yellow -> edge amber gold (BGR)
    b = (70 * (1.0 - t) + 12 * t).astype(np.uint8)
    g = (228 * (1.0 - t) + 168 * t).astype(np.uint8)
    red = (254 * (1.0 - t) + 245 * t).astype(np.uint8)
    img[inside, 0] = b[inside]
    img[inside, 1] = g[inside]
    img[inside, 2] = red[inside]
    alpha = np.clip((r - dist + 1.5) * 180.0, 0.0, 255.0).astype(np.uint8)
    img[:, :, 3] = alpha

    # Subtle top shine
    cv2.ellipse(img, (cx - 24, cy - 62), (46, 20), -18, 0, 360, (205, 250, 255, 110), -1, cv2.LINE_AA)
    # Outer rim
    cv2.circle(img, (cx, cy), r - 1, (8, 128, 210, 255), 4, cv2.LINE_AA)

    # Dark stylish sunglasses bridge + temples + lenses (BGR + A)
    dark = (28, 22, 15, 255)
    cv2.line(img, (cx - 98, cy - 18), (cx + 98, cy - 18), dark, 12, cv2.LINE_AA)
    cv2.line(img, (cx - 20, cy - 12), (cx + 20, cy - 12), dark, 10, cv2.LINE_AA)

    for sign in (-1, 1):
        lx = cx + sign * 48
        ly = cy - 6
        pts = np.array(
            [
                [lx - 40, ly - 18],
                [lx + 40, ly - 18],
                [lx + 36, ly + 14],
                [lx + 20, ly + 26],
                [lx - 20, ly + 26],
                [lx - 36, ly + 14],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(img, [pts], (24, 18, 12, 255), cv2.LINE_AA)
        cv2.polylines(img, [pts], True, (52, 42, 30, 255), 3, cv2.LINE_AA)
        # Diagonal glossy lens glare
        cv2.line(img, (lx - 22, ly - 10), (lx - 6, ly + 12), (245, 245, 245, 150), 5, cv2.LINE_AA)
        cv2.line(img, (lx - 8, ly - 10), (lx + 2, ly + 4), (245, 245, 245, 110), 3, cv2.LINE_AA)

    # Confident smirk smile
    cv2.ellipse(img, (cx + 4, cy + 32), (46, 28), 0, 18, 150, (35, 38, 92, 255), 8, cv2.LINE_AA)

    _EMOJI_BGRA_CACHE = img
    return img


def _get_emoji_frames_bgra(cv2: Any, icon_id: str) -> tuple[list[np.ndarray], float]:
    """Load full animated Noto emoji .webp frame sequence (BGRA <=256px) + playback FPS, auto-downloading if needed."""
    clean_id = icon_id if icon_id in FACE_EMOJI_CATALOG else "cool"
    cached = _EMOJI_FRAMES_CACHE.get(clean_id)
    if cached is not None:
        return cached
    with _MODEL_LOCK:
        cached = _EMOJI_FRAMES_CACHE.get(clean_id)
        if cached is not None:
            return cached
        fname = FACE_EMOJI_CATALOG.get(clean_id, "1f60e.webp")
        sticker_dir = REPO_ROOT / "assets" / "animated_stickers"
        icon_path = sticker_dir / fname
        if not icon_path.exists():
            noto_code = Path(fname).stem
            noto_url = f"https://fonts.gstatic.com/s/e/notoemoji/latest/{noto_code}/512.webp"
            try:
                sticker_dir.mkdir(parents=True, exist_ok=True)
                _download_file([noto_url], icon_path, min_bytes=5_000)
            except Exception:
                pass
        if icon_path.exists():
            try:
                from PIL import Image, ImageSequence

                frames_out: list[np.ndarray] = []
                dur_ms_list: list[float] = []
                with Image.open(str(icon_path)) as im:
                    for fr in ImageSequence.Iterator(im):
                        rgba = fr.convert("RGBA")
                        arr = np.asarray(rgba, dtype=np.uint8)
                        bgra = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA)
                        bh, bw = bgra.shape[:2]
                        if max(bh, bw) > 256 and bh > 0 and bw > 0:
                            sc = 256.0 / float(max(bh, bw))
                            bgra = cv2.resize(
                                bgra,
                                (max(2, int(round(bw * sc))), max(2, int(round(bh * sc)))),
                                interpolation=cv2.INTER_AREA,
                            )
                        frames_out.append(bgra)
                        try:
                            d_ms = float(fr.info.get("duration") or 40.0)
                        except Exception:
                            d_ms = 40.0
                        if 10.0 <= d_ms <= 500.0:
                            dur_ms_list.append(d_ms)
                if frames_out:
                    avg_ms = (sum(dur_ms_list) / len(dur_ms_list)) if dur_ms_list else 41.67
                    anim_fps = max(8.0, min(30.0, 1000.0 / max(15.0, avg_ms)))
                    res_tup = (frames_out, anim_fps)
                    _EMOJI_FRAMES_CACHE[clean_id] = res_tup
                    _EMOJI_ICON_CACHE[clean_id] = frames_out[0]
                    return res_tup
            except Exception:
                pass
            try:
                raw_bytes = np.fromfile(str(icon_path), dtype=np.uint8)
                decoded = cv2.imdecode(raw_bytes, cv2.IMREAD_UNCHANGED)
                if decoded is not None and decoded.ndim == 3:
                    if decoded.shape[2] == 3:
                        alpha_ch = np.full((decoded.shape[0], decoded.shape[1], 1), 255, dtype=np.uint8)
                        decoded = np.concatenate([decoded, alpha_ch], axis=2)
                    if decoded.shape[2] == 4:
                        res_tup = ([decoded], 24.0)
                        _EMOJI_FRAMES_CACHE[clean_id] = res_tup
                        _EMOJI_ICON_CACHE[clean_id] = decoded
                        return res_tup
            except Exception:
                pass
        fallback = _get_sunglasses_emoji_bgra(cv2)
        res_fb = ([fallback], 24.0)
        _EMOJI_FRAMES_CACHE[clean_id] = res_fb
        _EMOJI_ICON_CACHE[clean_id] = fallback
        return res_fb


def _get_emoji_icon_bgra(cv2: Any, icon_id: str) -> np.ndarray:
    """Return representative first frame of a face emoji sticker."""
    frames, _ = _get_emoji_frames_bgra(cv2, icon_id)
    return frames[0]


def _draw_emoji_in_box(
    cv2: Any,
    frame: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    icon_id: str,
    box_i: int = 0,
    frame_idx: int = 0,
    fps: float = 30.0,
) -> None:
    fh, fw = frame.shape[:2]
    frames_seq, anim_fps = _get_emoji_frames_bgra(cv2, icon_id)
    n_anim = len(frames_seq)
    if n_anim > 1:
        phase = (sum(ord(ch) for ch in icon_id) + box_i * 13) % n_anim
        step_i = int(round(max(0, int(frame_idx)) * anim_fps / max(1.0, float(fps))))
        emoji_src = frames_seq[(step_i + phase) % n_anim]
    else:
        emoji_src = frames_seq[0]
    cx = (x1 + x2) * 0.5
    cy = (y1 + y2) * 0.5
    full_size = max(x2 - x1, y2 - y1)
    d = max(12, int(round(full_size * 1.04)))
    ex1 = int(round(cx - d * 0.5))
    ey1 = int(round(cy - d * 0.5))
    ex2 = ex1 + d
    ey2 = ey1 + d
    fx1 = max(0, ex1)
    fy1 = max(0, ey1)
    fx2 = min(fw, ex2)
    fy2 = min(fh, ey2)
    if fx2 - fx1 < 4 or fy2 - fy1 < 4:
        return
    resized = cv2.resize(
        emoji_src,
        (d, d),
        interpolation=cv2.INTER_AREA if d < emoji_src.shape[0] else cv2.INTER_LINEAR,
    )
    sx1 = fx1 - ex1
    sy1 = fy1 - ey1
    sx2 = sx1 + (fx2 - fx1)
    sy2 = sy1 + (fy2 - fy1)
    crop_e = resized[sy1:sy2, sx1:sx2]
    alpha = (crop_e[:, :, 3:4].astype(np.float32)) / 255.0
    roi = frame[fy1:fy2, fx1:fx2].astype(np.float32)
    blended = crop_e[:, :, :3].astype(np.float32) * alpha + roi * (1.0 - alpha)
    frame[fy1:fy2, fx1:fx2] = np.clip(blended, 0, 255).astype(np.uint8)


def _dedupe_frame_boxes(frame_boxes: dict[int, list[tuple[Any, ...]]]) -> dict[int, list[tuple[Any, ...]]]:
    """Deduplicate overlapping face masks per frame, preferring real detections and stronger styles."""
    style_rank = {"ai_face_3d": 3, "gaussian": 2, "pixelate": 2, "emoji": 1}
    deduped: dict[int, list[tuple[Any, ...]]] = {}
    for fi, boxes in frame_boxes.items():
        if not boxes:
            continue
        ranked: list[tuple[tuple[int, int, int], tuple[Any, ...]]] = []
        for b in boxes:
            x1, y1, x2, y2 = int(b[0]), int(b[1]), int(b[2]), int(b[3])
            icon_id = str(b[4] or "cool") if len(b) >= 5 else "cool"
            b_style = str(b[5] or "gaussian") if len(b) >= 6 else "gaussian"
            b_model = str(b[6] or "virtual_girl_3d") if len(b) >= 7 else "virtual_girl_3d"
            is_pad = bool(b[7]) if len(b) >= 8 else False
            b_kps = b[8] if len(b) >= 9 else None
            area = max(0, x2 - x1) * max(0, y2 - y1)
            ranked.append(((0 if is_pad else 1, style_rank.get(b_style, 0), area), (x1, y1, x2, y2, icon_id, b_style, b_model, is_pad, b_kps)))
        ranked.sort(key=lambda item: item[0], reverse=True)
        kept: list[tuple[Any, ...]] = []
        for _, cand in ranked:
            cx1, cy1, cx2, cy2 = cand[0], cand[1], cand[2], cand[3]
            cw, ch = max(1, cx2 - cx1), max(1, cy2 - cy1)
            ccx, ccy = 0.5 * (cx1 + cx2), 0.5 * (cy1 + cy2)
            overlaps = False
            for k in kept:
                kx1, ky1, kx2, ky2 = k[0], k[1], k[2], k[3]
                kw, kh = max(1, kx2 - kx1), max(1, ky2 - ky1)
                ix1, iy1 = max(cx1, kx1), max(cy1, ky1)
                ix2, iy2 = min(cx2, kx2), min(cy2, ky2)
                inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
                union = (cw * ch) + (kw * kh) - inter
                iou = (inter / float(union)) if union > 0 else 0.0
                kcx, kcy = 0.5 * (kx1 + kx2), 0.5 * (ky1 + ky2)
                cdist = ((ccx - kcx) ** 2 + (ccy - kcy) ** 2) ** 0.5
                min_dim = float(min(min(cw, ch), min(kw, kh)))
                if iou >= 0.30 or cdist < 0.55 * min_dim:
                    overlaps = True
                    break
            if not overlaps:
                kept.append(cand)
        if kept:
            deduped[fi] = kept
    return deduped


def _apply_roi_mask(
    cv2: Any,
    frame: np.ndarray,
    boxes: list[tuple[Any, ...]],
    style: str,
    frame_idx: int = 0,
    fps: float = 30.0,
    face_model: str = "pixar_girl_sweet",
    frame_stats: dict[str, int] | None = None,
) -> None:
    fh, fw = frame.shape[:2]

    for box_i, box in enumerate(boxes):
        if len(box) >= 5:
            x1, y1, x2, y2, icon_id = int(box[0]), int(box[1]), int(box[2]), int(box[3]), str(box[4] or "cool")
        else:
            x1, y1, x2, y2, icon_id = int(box[0]), int(box[1]), int(box[2]), int(box[3]), "cool"
        box_style = str(box[5] or style) if len(box) >= 6 else style
        box_model = str(box[6] or face_model) if len(box) >= 7 else face_model
        box_kps = box[8] if len(box) >= 9 else None
        x1c = max(0, min(fw - 1, x1))
        y1c = max(0, min(fh - 1, y1))
        x2c = max(0, min(fw, x2))
        y2c = max(0, min(fh, y2))
        rw = x2c - x1c
        rh = y2c - y1c
        if rw < 6 or rh < 6:
            continue

        if frame_stats is not None:
            frame_stats["valid_boxes"] = frame_stats.get("valid_boxes", 0) + 1

        if box_style == "emoji":
            _draw_emoji_in_box(cv2, frame, x1, y1, x2, y2, icon_id, box_i=box_i, frame_idx=frame_idx, fps=fps)
            if frame_stats is not None:
                frame_stats["emoji_used"] = frame_stats.get("emoji_used", 0) + 1
            continue

        if box_style == "ai_face_3d":
            if frame_stats is not None:
                frame_stats["ai_3d_req"] = frame_stats.get("ai_3d_req", 0) + 1
            try:
                import face_swap_3d as _fs3d
                if _fs3d.swap_face_in_roi(cv2, frame, (x1c, y1c, x2c, y2c), model_id=box_model, hint_kps=box_kps):
                    if frame_stats is not None:
                        frame_stats["ai_3d_ok"] = frame_stats.get("ai_3d_ok", 0) + 1
                    continue
            except Exception:
                pass
            # Fall back to smooth Gaussian blur (or pixelate) on steep profiles instead of flashing an emoji sticker.
            eff_fallback_style = "pixelate" if style == "pixelate" else "gaussian"
            if frame_stats is not None:
                frame_stats["gauss_fallback"] = frame_stats.get("gauss_fallback", 0) + 1
        else:
            eff_fallback_style = box_style
            if frame_stats is not None:
                frame_stats["blur_direct"] = frame_stats.get("blur_direct", 0) + 1

        roi = frame[y1c:y2c, x1c:x2c]
        if eff_fallback_style == "pixelate":
            pw = max(6, min(14, rw // 12))
            ph = max(6, min(14, rh // 12))
            small = cv2.resize(roi, (pw, ph), interpolation=cv2.INTER_LINEAR)
            effect = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)
            feather_k = max(3, (min(rw, rh) // 10) | 1)
        else:
            # Ultra-fast strong Gaussian blur: downscale -> blur -> upscale
            sw = max(10, min(36, rw // 9))
            sh = max(10, min(36, rh // 9))
            small = cv2.resize(roi, (sw, sh), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (11, 11), 0)
            effect = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_LINEAR)
            feather_k = max(7, (min(rw, rh) // 4) | 1)

        mask = np.zeros((rh, rw), dtype=np.float32)
        ax_x = max(2, int(round(rw * 0.43)))
        ax_y = max(2, int(round(rh * 0.45)))
        cv2.ellipse(mask, (rw // 2, rh // 2), (ax_x, ax_y), 0, 0, 360, 1.0, -1)
        mask = cv2.GaussianBlur(mask, (feather_k, feather_k), 0)
        mask_3 = mask[:, :, None]
        blended = effect.astype(np.float32) * mask_3 + roi.astype(np.float32) * (1.0 - mask_3)
        frame[y1c:y2c, x1c:x2c] = np.clip(blended, 0, 255).astype(np.uint8)


def _apply_plate_mask(
    cv2: Any,
    frame: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
    plate_style: str,
) -> None:
    """Apply strong rectangular feathered privacy masking to detected license plates."""
    fh, fw = frame.shape[:2]
    for (x1, y1, x2, y2) in boxes:
        x1c = max(0, min(fw - 1, int(x1)))
        y1c = max(0, min(fh - 1, int(y1)))
        x2c = max(0, min(fw, int(x2)))
        y2c = max(0, min(fh, int(y2)))
        rw = x2c - x1c
        rh = y2c - y1c
        if rw < 8 or rh < 6:
            continue

        roi = frame[y1c:y2c, x1c:x2c]
        if plate_style == "solid":
            effect = np.full((rh, rw, 3), (24, 24, 28), dtype=np.uint8)
        elif plate_style == "gaussian":
            sw = max(6, min(20, rw // 14))
            sh = max(4, min(14, rh // 12))
            small = cv2.resize(roi, (sw, sh), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (15, 15), 0)
            effect = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_LINEAR)
        else:
            pw = max(4, min(10, rw // 14))
            ph = max(3, min(8, rh // 10))
            small = cv2.resize(roi, (pw, ph), interpolation=cv2.INTER_LINEAR)
            effect = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)

        mask = np.ones((rh, rw), dtype=np.float32)
        border = max(1, min(4, min(rw, rh) // 10))
        if border > 1 and rw > border * 2 and rh > border * 2:
            mask[:border, :] = 0.0
            mask[-border:, :] = 0.0
            mask[:, :border] = 0.0
            mask[:, -border:] = 0.0
            k = (border * 2 + 1) | 1
            mask = cv2.GaussianBlur(mask, (k, k), 0)
        mask_3 = mask[:, :, None]
        blended = effect.astype(np.float32) * mask_3 + roi.astype(np.float32) * (1.0 - mask_3)
        frame[y1c:y2c, x1c:x2c] = np.clip(blended, 0, 255).astype(np.uint8)


def _build_plate_frame_boxes(
    plate_keyframes: list[tuple[int, list[dict[str, Any]]]],
    *,
    orig_w: int,
    orig_h: int,
    fps: float,
    total_frames: int,
    hold_sec: float = 0.65,
    mode: str = "blur_all",
    selected_ids: set[str] | None = None,
) -> dict[int, list[tuple[int, int, int, int]]]:
    """Link detected license plates into spatial tracks, filter by mode if selective, and interpolate per frame."""
    if not plate_keyframes:
        return {}

    max_gap_frames = max(8, int(round(fps * max(0.55, hold_sec * 0.90))))
    pad_edge_frames = max(3, int(round(fps * min(0.80, max(0.30, hold_sec * 0.70)))))
    id_hold_frames = max(10, int(round(fps * max(0.90, hold_sec * 1.40))))
    sel_set = set(selected_ids or set())

    try:
        import bytetrack_kalman as _btk
        tracks = _btk.link_detections_bytetrack(
            plate_keyframes,
            fps=fps,
            high_thresh=0.38,
            low_thresh=0.18,
            max_gap_frames=max_gap_frames,
            iou_weight=0.58,
            base_dist_mult=1.75,
        )
    except Exception:
        tracks = []
        for f_idx, dets in plate_keyframes:
            unmatched = set(range(len(tracks)))
            candidates: list[tuple[float, int, int]] = []
            for di, d in enumerate(dets):
                dcx, dcy, dw, dh = float(d["cx"]), float(d["cy"]), float(d["w"]), float(d["h"])
                diag = max(24.0, (dw + dh) * 0.5)
                for ti in unmatched:
                    last = tracks[ti][-1]
                    f_gap = f_idx - int(last["frame"])
                    if f_gap <= 0 or f_gap > max_gap_frames:
                        continue
                    dist = float(np.hypot(dcx - float(last["cx"]), dcy - float(last["cy"])))
                    ref_size = max(diag, (float(last["w"]) + float(last["h"])) * 0.5)
                    allowed_dist = ref_size * (1.65 + 0.30 * (f_gap / max(1.0, fps * 0.15)))
                    if dist <= allowed_dist:
                        candidates.append((dist / ref_size, di, ti))
            candidates.sort(key=lambda x: x[0])

            matched_d: set[int] = set()
            matched_t: set[int] = set()
            for _, di, ti in candidates:
                if di in matched_d or ti in matched_t:
                    continue
                matched_d.add(di)
                matched_t.add(ti)
                tracks[ti].append({"frame": float(f_idx), **dets[di]})

            for di, d in enumerate(dets):
                if di not in matched_d:
                    tracks.append([{"frame": float(f_idx), **d}])

    # Layer 4 (Temporal Persistence): reject single-keyframe low-confidence phantom flickers
    tracks = [
        trk
        for trk in tracks
        if len(trk) >= 2
        or max(float(n.get("score") or 0.0) for n in trk) >= 0.72
        or any(bool(n.get("ocr_ok")) for n in trk)
    ]
    if not tracks:
        return {}

    target_segments: list[list[dict[str, Any]]] = []
    if mode == "blur_all":
        target_segments = tracks
    else:
        for trk in tracks:
            cur_seg: list[dict[str, Any]] = []
            for node in trk:
                pid = node.get("best_id")
                if pid is None:
                    best_neighbor_dist = id_hold_frames + 1
                    for other in trk:
                        opid = other.get("best_id")
                        if opid is not None:
                            fdist = abs(int(other["frame"]) - int(node["frame"]))
                            if fdist < best_neighbor_dist:
                                best_neighbor_dist = fdist
                                pid = opid
                if mode == "blur_selected":
                    should_mask = bool(pid is not None and pid in sel_set)
                else:
                    # keep_selected: keep ONLY matched selected plates; mask everything else including unrecognized/blurry plates
                    should_mask = True if not sel_set else not (pid is not None and pid in sel_set)

                if should_mask:
                    cur_seg.append(node)
                else:
                    if cur_seg:
                        target_segments.append(cur_seg)
                        cur_seg = []
            if cur_seg:
                target_segments.append(cur_seg)

    if not target_segments:
        return {}

    frame_boxes: dict[int, list[tuple[int, int, int, int]]] = {}
    max_frame_idx = max(0, total_frames - 1) if total_frames > 0 else 10**7

    def _add_pbox(fi: int, cx: float, cy: float, bw: float, bh: float) -> None:
        ew = bw * 1.25
        eh = bh * 1.30
        x1 = max(0, int(round(cx - ew * 0.5)))
        y1 = max(0, int(round(cy - eh * 0.5)))
        x2 = min(orig_w, int(round(cx + ew * 0.5)))
        y2 = min(orig_h, int(round(cy + eh * 0.5)))
        if x2 - x1 >= 8 and y2 - y1 >= 6:
            frame_boxes.setdefault(fi, []).append((x1, y1, x2, y2))

    for trk in target_segments:
        first = trk[0]
        f0 = int(first["frame"])
        for fi in range(max(0, f0 - pad_edge_frames), f0):
            _add_pbox(fi, float(first["cx"]), float(first["cy"]), float(first["w"]), float(first["h"]))
        for k in range(len(trk) - 1):
            a = trk[k]
            b = trk[k + 1]
            fa = int(a["frame"])
            fb = int(b["frame"])
            span = max(1, fb - fa)
            for fi in range(fa, fb):
                alpha = (fi - fa) / float(span)
                _add_pbox(
                    fi,
                    float(a["cx"]) * (1.0 - alpha) + float(b["cx"]) * alpha,
                    float(a["cy"]) * (1.0 - alpha) + float(b["cy"]) * alpha,
                    float(a["w"]) * (1.0 - alpha) + float(b["w"]) * alpha,
                    float(a["h"]) * (1.0 - alpha) + float(b["h"]) * alpha,
                )
        last = trk[-1]
        fl = int(last["frame"])
        _add_pbox(fl, float(last["cx"]), float(last["cy"]), float(last["w"]), float(last["h"]))
        for fi in range(fl + 1, min(max_frame_idx + 1, fl + 1 + pad_edge_frames)):
            _add_pbox(fi, float(last["cx"]), float(last["cy"]), float(last["w"]), float(last["h"]))

    return frame_boxes


def _match_cluster_id(
    emb: np.ndarray,
    cluster_items: list[tuple[str, np.ndarray]],
    match_thresh: float,
    *,
    selected_ids: set[str] | None = None,
    margin_thresh: float = 0.04,
    strong_thresh: float = 0.36,
) -> tuple[str | None, float]:
    best_id: str | None = None
    best_sim = -1.0
    best_sel_sim = -1.0
    best_unsel_sim = -1.0
    for cid, cemb in cluster_items:
        sim = _cosine_sim(emb, cemb)
        if sim > best_sim:
            best_sim = sim
            best_id = cid
        if selected_ids is not None:
            if cid in selected_ids:
                if sim > best_sel_sim:
                    best_sel_sim = sim
            else:
                if sim > best_unsel_sim:
                    best_unsel_sim = sim
    if best_id is None or best_sim < match_thresh:
        return None, best_sim
    # Opposite-group margin guard: reject ambiguous cross-group borderline matches
    if selected_ids is not None and best_sim < strong_thresh:
        opp_sim = best_unsel_sim if best_id in selected_ids else best_sel_sim
        if opp_sim >= 0.0 and (best_sim - opp_sim) < margin_thresh:
            return None, best_sim
    return best_id, best_sim


def _build_masked_frame_boxes(
    keyframes: list[tuple[int, list[dict[str, Any]]]],
    *,
    mode: str,
    selected_ids: set[str],
    padding: float,
    orig_w: int,
    orig_h: int,
    fps: float,
    total_frames: int,
    onnx_mode: bool,
    icon_mode: str = "cool",
    hold_sec: float = 0.65,
    face_overrides: dict[str, dict[str, str]] | None = None,
    default_style: str = "emoji",
    default_face_model: str = "pixar_girl_sweet",
    active_roi_norm: tuple[float, float, float, float] | None = None,
) -> dict[int, list[tuple[Any, ...]]]:
    """Link detections into smooth spatial tracks, classify target identities, and interpolate per frame."""
    if not keyframes:
        return {}

    # v95: Drop detections inside blurred pillarbox/letterbox padding outside active foreground ROI
    if (
        isinstance(active_roi_norm, (tuple, list))
        and len(active_roi_norm) == 4
    ):
        try:
            rx0, ry0, rx1, ry1 = (float(active_roi_norm[0]), float(active_roi_norm[1]), float(active_roi_norm[2]), float(active_roi_norm[3]))
            if rx1 > rx0 and ry1 > ry0:
                iw_f = float(max(1, orig_w))
                ih_f = float(max(1, orig_h))
                filtered_kfs: list[tuple[int, list[dict[str, Any]]]] = []
                for f_i, dets_i in keyframes:
                    kept = [
                        d for d in dets_i
                        if rx0 <= (float(d["cx"]) / iw_f) <= rx1
                        and ry0 <= (float(d["cy"]) / ih_f) <= ry1
                    ]
                    if kept:
                        filtered_kfs.append((f_i, kept))
                keyframes = filtered_kfs
                if not keyframes:
                    return {}
        except (TypeError, ValueError):
            pass

    sim_thresh = 0.30 if onnx_mode else 0.72
    strong_thresh = 0.36 if onnx_mode else 0.80
    hold_sec = max(0.15, min(2.5, float(hold_sec or 0.65)))
    max_gap_frames = max(16, int(round(fps * max(1.60, hold_sec * 2.5))))
    pad_edge_frames = max(2, int(round(fps * min(0.25, hold_sec))))

    # 1. Link detections across keyframes into Kalman-filtered ByteTrack trajectories
    try:
        import bytetrack_kalman as _btk
        spatial_tracks = _btk.link_detections_bytetrack(
            keyframes,
            fps=fps,
            high_thresh=0.42 if onnx_mode else 0.60,
            low_thresh=0.22 if onnx_mode else 0.45,
            max_gap_frames=max_gap_frames,
            iou_weight=0.55,
            base_dist_mult=1.55,
        )
    except Exception:
        spatial_tracks = []
        for f_idx, dets in keyframes:
            unmatched_tracks = set(range(len(spatial_tracks)))
            # Match nearest active track from recent frames
            candidates: list[tuple[float, int, int]] = []
            for di, d in enumerate(dets):
                dcx, dcy, dw, dh = d["cx"], d["cy"], d["w"], d["h"]
                diag = max(20.0, (dw + dh) * 0.5)
                for ti in unmatched_tracks:
                    last = spatial_tracks[ti][-1]
                    f_gap = f_idx - last["frame"]
                    if f_gap <= 0 or f_gap > max_gap_frames:
                        continue
                    dist = float(np.hypot(dcx - last["cx"], dcy - last["cy"]))
                    ref_size = max(diag, (last["w"] + last["h"]) * 0.5)
                    allowed_dist = ref_size * (1.45 + 0.18 * (f_gap / max(1.0, fps * 0.15)))
                    if dist <= allowed_dist:
                        candidates.append((dist / ref_size, di, ti))
            candidates.sort(key=lambda x: x[0])

            matched_dets: set[int] = set()
            matched_trks: set[int] = set()
            for _, di, ti in candidates:
                if di in matched_dets or ti in matched_trks:
                    continue
                matched_dets.add(di)
                matched_trks.add(ti)
                d = dets[di]
                spatial_tracks[ti].append({"frame": f_idx, **d})

            for di, d in enumerate(dets):
                if di not in matched_dets:
                    spatial_tracks.append([{"frame": f_idx, **d}])

    # 2. Classify each track observation (inheriting identity cleanly across brief head turns)
    # Layer 4 (Temporal Persistence): reject single-keyframe low-confidence phantom flickers
    _min_single_score = 0.54 if mode == "blur_all" else 0.72
    spatial_tracks = [
        trk
        for trk in spatial_tracks
        if len(trk) >= 2
        or max(float(n.get("score") or n.get("best_sim") or 0.0) for n in trk) >= _min_single_score
    ]
    if not spatial_tracks:
        return {}

    target_segments: list[list[dict[str, Any]]] = []
    id_hold_frames = max(20, int(round(fps * max(2.40, hold_sec * 3.8))))

    for trk in spatial_tracks:
        # Sticky whole-track identity consensus prevents mid-clip mask drops on head turns
        votes: dict[str, list[float]] = {}
        for nd in trk:
            if nd["best_id"] is not None and nd["best_sim"] >= sim_thresh:
                votes.setdefault(str(nd["best_id"]), []).append(float(nd["best_sim"]))
        consensus_cid: str | None = None
        if votes:
            total_voted = sum(len(vs) for vs in votes.values())
            top_cid, top_sims = max(votes.items(), key=lambda kv: (len(kv[1]), max(kv[1])))
            if (max(top_sims) >= strong_thresh or len(top_sims) >= 2) and len(top_sims) >= 0.60 * total_voted:
                consensus_cid = top_cid

        cur_seg: list[dict[str, Any]] = []
        for i, node in enumerate(trk):
            cid = node["best_id"] if (node["best_id"] is not None and node["best_sim"] >= sim_thresh) else None
            if cid is None:
                # Look at nearest strong identification along this continuous spatial track
                best_neighbor_dist = id_hold_frames + 1
                for j, other in enumerate(trk):
                    if other["best_id"] is not None and other["best_sim"] >= strong_thresh:
                        fdist = abs(other["frame"] - node["frame"])
                        if fdist < best_neighbor_dist:
                            best_neighbor_dist = fdist
                            cid = other["best_id"]
            if cid is None and consensus_cid is not None:
                cid = consensus_cid

            if mode == "blur_all":
                should_mask = True
            elif mode == "blur_selected":
                should_mask = bool(cid is not None and cid in selected_ids)
            else:
                if not selected_ids:
                    should_mask = True
                else:
                    should_mask = not (cid is not None and cid in selected_ids)

            if should_mask:
                cur_seg.append({**node, "resolved_cid": cid})
            else:
                if cur_seg:
                    target_segments.append(cur_seg)
                    cur_seg = []
        if cur_seg:
            # v95: In blur_all mode, skip blurry/tiny background bystander tracks that do NOT match any selected/override person
            if mode == "blur_all":
                _ov_keys = set(face_overrides.keys()) if isinstance(face_overrides, dict) else set()
                _matched_vip = any(
                    (it.get("resolved_cid") is not None)
                    and (str(it.get("resolved_cid")) in selected_ids or str(it.get("resolved_cid")) in _ov_keys)
                    for it in cur_seg
                )
                if not _matched_vip:
                    _max_lap = max(float(n.get("lap_var", 100.0)) for n in cur_seg)
                    _max_min_dim = max(min(float(n.get("w", 0.0)), float(n.get("h", 0.0))) for n in cur_seg)
                    _max_sc = max(float(n.get("score") or n.get("best_sim") or 0.0) for n in cur_seg)
                    _min_px_req = max(26.0, float(min(orig_w, orig_h)) * 0.035)
                    if _max_lap < 28.0 or _max_min_dim < _min_px_req or _max_sc < 0.58:
                        cur_seg = []
                        continue
            target_segments.append(cur_seg)

    if not target_segments:
        return {}

    # 3. Interpolate frame-by-frame boxes + add temporal & spatial padding
    frame_boxes: dict[int, list[tuple[Any, ...]]] = {}
    icon_keys = list(FACE_EMOJI_CATALOG.keys())

    def _dominant_cid(seg: list[dict[str, Any]]) -> str | None:
        counts: dict[str, int] = {}
        for item in seg:
            c = item.get("resolved_cid")
            if c:
                cs = str(c)
                counts[cs] = counts.get(cs, 0) + 1
        if not counts:
            return None
        return max(counts.items(), key=lambda kv: kv[1])[0]

    def _pick_seg_icon(seg: list[dict[str, Any]], seg_idx: int, override_icon: str | None = None) -> str:
        eff_icon = str(override_icon or icon_mode or "cool").strip()
        if eff_icon not in ("random_person", "random_animal"):
            return eff_icon if eff_icon in FACE_EMOJI_CATALOG else "cool"
        pool = ANIMAL_EMOJI_KEYS if eff_icon == "random_animal" else icon_keys
        dom = _dominant_cid(seg)
        if dom:
            digits = "".join(ch for ch in dom if ch.isdigit())
            idx_pick = (int(digits) - 1) if digits else sum(ord(ch) for ch in dom)
            return pool[idx_pick % len(pool)]
        return pool[seg_idx % len(pool)]

    def _valid_kps(kps_raw: Any) -> list[list[float]] | None:
        if not isinstance(kps_raw, (list, tuple)) or len(kps_raw) != 5:
            return None
        out: list[list[float]] = []
        for pt in kps_raw:
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                return None
            out.append([float(pt[0]), float(pt[1])])
        return out

    def _shift_kps(kps_raw: Any, dx: float, dy: float) -> list[list[float]] | None:
        pts = _valid_kps(kps_raw)
        if pts is None:
            return None
        return [[round(p[0] + dx, 2), round(p[1] + dy, 2)] for p in pts]

    def _interp_kps(node_a: dict[str, Any], node_b: dict[str, Any], alpha: float, cur_cx: float, cur_cy: float) -> list[list[float]] | None:
        ka = _valid_kps(node_a.get("kps"))
        kb = _valid_kps(node_b.get("kps"))
        if ka is not None and kb is not None:
            return [
                [
                    round(ka[i][0] * (1.0 - alpha) + kb[i][0] * alpha, 2),
                    round(ka[i][1] * (1.0 - alpha) + kb[i][1] * alpha, 2),
                ]
                for i in range(5)
            ]
        if ka is not None:
            return _shift_kps(ka, cur_cx - float(node_a["cx"]), cur_cy - float(node_a["cy"]))
        if kb is not None:
            return _shift_kps(kb, cur_cx - float(node_b["cx"]), cur_cy - float(node_b["cy"]))
        return None

    def _add_box(
        fi: int,
        cx: float,
        cy: float,
        bw: float,
        bh: float,
        icon_id: str,
        seg_style: str,
        seg_model: str,
        is_pad: bool = False,
        kps: list[list[float]] | None = None,
    ) -> None:
        ew = bw * padding
        eh = bh * padding * 1.06
        x1 = max(0, int(round(cx - ew * 0.5)))
        y1 = max(0, int(round(cy - eh * 0.48)))
        x2 = min(orig_w, int(round(cx + ew * 0.5)))
        y2 = min(orig_h, int(round(cy + eh * 0.52)))
        if x2 - x1 >= 4 and y2 - y1 >= 4:
            frame_boxes.setdefault(fi, []).append((x1, y1, x2, y2, icon_id, seg_style, seg_model, bool(is_pad), kps))

    max_frame_idx = max(0, total_frames - 1) if total_frames > 0 else 10**7

    for seg_idx, seg in enumerate(target_segments):
        # Forward-backward EMA smoothing eliminates box jitter while preserving crisp tracking
        if len(seg) >= 3:
            _alpha = 0.52
            _sm = [dict(n) for n in seg]
            _raw_centers = [(float(n["cx"]), float(n["cy"])) for n in seg]
            for _k_s in ("cx", "cy", "w", "h"):
                _fwd = [float(_sm[0][_k_s])]
                for _ii in range(1, len(_sm)):
                    _fwd.append(_alpha * float(_sm[_ii][_k_s]) + (1.0 - _alpha) * _fwd[-1])
                _bwd = [0.0] * len(_sm)
                _bwd[-1] = _fwd[-1]
                for _ii in range(len(_sm) - 2, -1, -1):
                    _bwd[_ii] = _alpha * _fwd[_ii] + (1.0 - _alpha) * _bwd[_ii + 1]
                for _ii in range(len(_sm)):
                    _sm[_ii][_k_s] = _bwd[_ii]
            for _ii in range(len(_sm)):
                if _sm[_ii].get("kps") is not None:
                    _sm[_ii]["kps"] = _shift_kps(
                        _sm[_ii]["kps"],
                        float(_sm[_ii]["cx"]) - _raw_centers[_ii][0],
                        float(_sm[_ii]["cy"]) - _raw_centers[_ii][1],
                    )
            seg = _sm
        dom_cid = _dominant_cid(seg)
        ov = (face_overrides or {}).get(dom_cid) if (dom_cid and isinstance(face_overrides, dict)) else None
        seg_style = str((ov or {}).get("style") or default_style)
        seg_model = str((ov or {}).get("face_model") or default_face_model)
        seg_icon = _pick_seg_icon(seg, seg_idx, override_icon=(ov or {}).get("icon"))
        first = seg[0]
        first_kps = _valid_kps(first.get("kps"))
        f0 = int(first["frame"])
        for fi in range(max(0, f0 - pad_edge_frames), f0):
            _add_box(fi, first["cx"], first["cy"], first["w"], first["h"], seg_icon, seg_style, seg_model, is_pad=True, kps=first_kps)

        for k in range(len(seg) - 1):
            a = seg[k]
            b = seg[k + 1]
            fa = int(a["frame"])
            fb = int(b["frame"])
            span = max(1, fb - fa)
            for fi in range(fa, fb):
                alpha = (fi - fa) / float(span)
                icx = a["cx"] * (1.0 - alpha) + b["cx"] * alpha
                icy = a["cy"] * (1.0 - alpha) + b["cy"] * alpha
                _add_box(
                    fi,
                    icx,
                    icy,
                    a["w"] * (1.0 - alpha) + b["w"] * alpha,
                    a["h"] * (1.0 - alpha) + b["h"] * alpha,
                    seg_icon,
                    seg_style,
                    seg_model,
                    is_pad=False,
                    kps=_interp_kps(a, b, alpha, icx, icy),
                )

        last = seg[-1]
        last_kps = _valid_kps(last.get("kps"))
        fl = int(last["frame"])
        _add_box(fl, last["cx"], last["cy"], last["w"], last["h"], seg_icon, seg_style, seg_model, is_pad=False, kps=last_kps)
        for fi in range(fl + 1, min(max_frame_idx + 1, fl + 1 + pad_edge_frames)):
            _add_box(fi, last["cx"], last["cy"], last["w"], last["h"], seg_icon, seg_style, seg_model, is_pad=True, kps=last_kps)

    return _dedupe_frame_boxes(frame_boxes)


def _probe_clip_fps_and_duration(clip_path: Path, ffmpeg_bin: str = "ffmpeg") -> tuple[float, float]:
    """Probe exact video stream FPS and container/audio duration via ffprobe."""
    import json as _json
    import shutil as _shutil

    ff_p = Path(str(ffmpeg_bin or "ffmpeg"))
    ffprobe_exe = "ffprobe"
    if ff_p.name.lower().startswith("ffmpeg"):
        cand = ff_p.with_name(ff_p.name.replace("ffmpeg", "ffprobe").replace("FFMPEG", "ffprobe"))
        if cand.exists():
            ffprobe_exe = str(cand)
    if ffprobe_exe == "ffprobe" and not _shutil.which("ffprobe"):
        return 0.0, 0.0

    try:
        out = subprocess.check_output(
            [
                ffprobe_exe,
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(clip_path),
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        info = _json.loads(out)
    except Exception:
        return 0.0, 0.0

    fps_val = 0.0
    v_dur = 0.0
    a_dur = 0.0
    for st in info.get("streams") or []:
        ctype = str(st.get("codec_type") or "")
        if ctype == "video" and fps_val <= 0.0:
            for rate_key in ("avg_frame_rate", "r_frame_rate"):
                raw_r = str(st.get(rate_key) or "").strip()
                if "/" in raw_r:
                    try:
                        num_s, den_s = raw_r.split("/", 1)
                        num, den = float(num_s), float(den_s)
                        if den > 0 and num > 0:
                            r = num / den
                            if 1.0 <= r <= 120.0:
                                fps_val = r
                                break
                    except Exception:
                        pass
            try:
                v_dur = float(st.get("duration") or 0.0)
            except Exception:
                v_dur = 0.0
        elif ctype == "audio" and a_dur <= 0.0:
            try:
                a_dur = float(st.get("duration") or 0.0)
            except Exception:
                a_dur = 0.0
    try:
        fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
    except Exception:
        fmt_dur = 0.0
    dur_val = a_dur if a_dur > 0.1 else (v_dur if v_dur > 0.1 else fmt_dur)
    return fps_val, max(0.0, dur_val)


def apply_face_privacy_to_clip(
    clip_path: Path,
    project_root: Path,
    override_cfg: dict[str, Any] | None = None,
    ffmpeg_bin: str = "ffmpeg",
    stats_out: dict[str, Any] | None = None,
) -> bool:
    """
    Detect, track & mask selected (or bystander) faces and/or license plates inside `clip_path` in-place.
    Returns True if masking was applied, False if skipped (disabled or no target regions found).
    When `stats_out` dict is passed, populates exact face-frame masking telemetry (for Gate 3 QA).
    """
    clip_path = Path(clip_path)
    if isinstance(stats_out, dict):
        stats_out.update(
            {
                "clip_id": clip_path.name,
                "total_frames": 0,
                "fps": 30.0,
                "face_detected_frames": 0,
                "ai_face_3d_requested_frames": 0,
                "ai_face_3d_success_frames": 0,
                "gaussian_fallback_frames": 0,
                "flicker_transitions": 0,
                "max_blur_streak_frames": 0,
                "max_blur_streak_sec": 0.0,
            }
        )
    if not clip_path.exists() or not clip_path.is_file():
        return False

    state = load_face_privacy_state(project_root)
    merged_raw = {**(state.get("config") or {})}
    if isinstance(override_cfg, dict):
        if "face_blur_enabled" in override_cfg:
            merged_raw["enabled"] = override_cfg["face_blur_enabled"]
        if "face_blur_mode" in override_cfg:
            merged_raw["mode"] = override_cfg["face_blur_mode"]
        if "face_blur_style" in override_cfg:
            merged_raw["style"] = override_cfg["face_blur_style"]
        if "face_blur_icon" in override_cfg:
            merged_raw["icon"] = override_cfg["face_blur_icon"]
        if "face_blur_model" in override_cfg:
            merged_raw["face_model"] = override_cfg["face_blur_model"]
        if isinstance(override_cfg.get("face_blur_overrides"), dict):
            merged_raw["face_overrides"] = dict(override_cfg["face_blur_overrides"])
        if "face_blur_padding" in override_cfg:
            merged_raw["padding"] = override_cfg["face_blur_padding"]
        if "face_blur_hold_sec" in override_cfg:
            merged_raw["hold_sec"] = override_cfg["face_blur_hold_sec"]
        if "face_blur_ids" in override_cfg:
            merged_raw["selected_face_ids"] = override_cfg["face_blur_ids"]
        if "plate_blur_ids" in override_cfg:
            merged_raw["selected_plate_ids"] = override_cfg["plate_blur_ids"]
        for k in (
            "enabled",
            "mode",
            "style",
            "icon",
            "face_model",
            "face_overrides",
            "padding",
            "hold_sec",
            "selected_face_ids",
            "plate_blur_enabled",
            "plate_blur_mode",
            "plate_blur_style",
            "selected_plate_ids",
        ):
            if k in override_cfg:
                merged_raw[k] = override_cfg[k]

    cfg = normalize_face_config(merged_raw)
    force_blur_all = bool(isinstance(override_cfg, dict) and override_cfg.get("force_blur_all"))
    face_active = bool(cfg["enabled"]) or force_blur_all
    plate_active = bool(cfg["plate_blur_enabled"])
    if not face_active and not plate_active:
        return False

    mode = "keep_selected" if force_blur_all else cfg["mode"]
    style = cfg["style"]
    face_model = str(cfg.get("face_model") or "pixar_girl_sweet")
    padding = float(cfg["padding"])
    hold_sec = float(cfg["hold_sec"])
    plate_mode = cfg["plate_blur_mode"]
    plate_style = cfg["plate_blur_style"]
    selected_ids = set() if force_blur_all else set(cfg["selected_face_ids"])
    selected_plate_ids = set(cfg["selected_plate_ids"])

    cluster_items: list[tuple[str, np.ndarray]] = []
    if face_active and not force_blur_all:
        if mode == "blur_selected" and not selected_ids:
            face_active = False
        else:
            for f in state.get("faces") or []:
                fid = str(f.get("id") or "").strip()
                emb_list = f.get("embedding")
                if fid and isinstance(emb_list, list) and emb_list:
                    vec = _l2_norm(np.array(emb_list, dtype=np.float32))
                    cluster_items.append((fid, vec))
            if mode == "blur_selected":
                cluster_ids_present = {cid for cid, _ in cluster_items}
                if not (selected_ids & cluster_ids_present):
                    face_active = False

    plate_clusters: list[dict[str, Any]] = []
    if plate_active and plate_mode != "blur_all":
        for pl in state.get("plates") or []:
            pid = str(pl.get("id") or "").strip()
            ptxt = re.sub(r"[^A-Z0-9]", "", str(pl.get("plate_text") or "").upper())
            emb_list = pl.get("embedding")
            emb_vec = _l2_norm(np.array(emb_list, dtype=np.float32)) if isinstance(emb_list, list) and emb_list else np.zeros((0,), dtype=np.float32)
            if pid and (len(ptxt) >= 4 or emb_vec.size > 0):
                plate_clusters.append({"id": pid, "plate_text": ptxt, "emb": emb_vec})
        if plate_mode == "blur_selected":
            plate_ids_present = {str(x["id"]) for x in plate_clusters}
            if not (selected_plate_ids & plate_ids_present):
                plate_active = False

    if not face_active and not plate_active:
        return False

    face_engine = _FaceEngine() if face_active else None
    plate_engine = _get_plate_engine() if plate_active else None
    if plate_engine is None:
        plate_active = False
    face_guard_engine = face_engine if face_engine is not None else (_FaceEngine() if plate_active else None)
    plate_ocr_engine = _get_plate_ocr_engine() if plate_active else None
    if not face_active and not plate_active:
        return False

    cv2 = face_engine.cv2 if face_engine is not None else _ensure_cv2()
    match_thresh = (0.30 if face_engine.use_onnx else 0.72) if face_engine is not None else 0.30

    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        return False

    probed_fps, probed_dur = _probe_clip_fps_and_duration(clip_path, ffmpeg_bin=ffmpeg_bin)
    orig_w = 0
    orig_h = 0
    fps = probed_fps if 1.0 <= probed_fps <= 120.0 else 30.0
    total_frames = 0
    keyframes: list[tuple[int, list[dict[str, Any]]]] = []
    plate_keyframes: list[tuple[int, list[dict[str, Any]]]] = []
    try:
        orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if probed_fps <= 0.0:
            cv_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            fps = cv_fps if (1.0 <= cv_fps <= 120.0) else 30.0
        known_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if orig_w <= 0 or orig_h <= 0:
            return False

        scale = min(1.0, 960.0 / float(max(orig_h, orig_w)))
        sw = max(1, int(round(orig_w * scale)))
        sh = max(1, int(round(orig_h * scale)))
        step = max(2, int(round(fps / 10.0)))
        fi = 0
        while True:
            is_sample = (fi % step == 0) or (known_total > 0 and fi == known_total - 1)
            if not is_sample:
                if not cap.grab():
                    break
                fi += 1
                continue
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            cur_face_boxes: list[tuple[float, float, float, float]] = []
            if face_active and face_engine is not None:
                scan_frame = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
                dets = face_engine.detect_and_embed(scan_frame, score_threshold=0.46, min_box_px=13)
                if dets:
                    kf_list: list[dict[str, Any]] = []
                    for d in dets:
                        bx, by, bw, bh = d["box"]
                        cur_face_boxes.append((bx / scale, by / scale, (bx + bw) / scale, (by + bh) / scale))
                        cid, sim = (
                            _match_cluster_id(d["emb"], cluster_items, match_thresh, selected_ids=selected_ids)
                            if cluster_items
                            else (None, -1.0)
                        )
                        raw_kps = d.get("kps")
                        scaled_kps = (
                            [[round(float(pt[0]) / scale, 2), round(float(pt[1]) / scale, 2)] for pt in raw_kps]
                            if isinstance(raw_kps, (list, tuple)) and len(raw_kps) == 5
                            else None
                        )
                        kf_list.append(
                            {
                                "cx": (bx + bw * 0.5) / scale,
                                "cy": (by + bh * 0.5) / scale,
                                "w": bw / scale,
                                "h": bh / scale,
                                "score": float(d.get("score") or 0.75),
                                "best_id": cid,
                                "best_sim": sim,
                                "kps": scaled_kps,
                            }
                        )
                    keyframes.append((fi, kf_list))

            if plate_active and plate_engine is not None:
                raw_p_dets = plate_engine.detect(frame, conf_threshold=0.22, nms_threshold=0.45)
                if raw_p_dets:
                    if not face_active and face_guard_engine is not None:
                        scan_f_p = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
                        raw_fb = face_guard_engine.detect_boxes(scan_f_p, score_threshold=0.52, min_box_px=16)
                        cur_face_boxes = [
                            (fx1 / scale, fy1 / scale, fx2 / scale, fy2 / scale)
                            for fx1, fy1, fx2, fy2 in raw_fb
                        ]
                    p_dets = _filter_plate_detections(
                        cv2, frame, raw_p_dets, face_boxes=cur_face_boxes, ocr_engine=plate_ocr_engine
                    )
                    if p_dets:
                        if plate_mode != "blur_all" and plate_clusters:
                            enriched: list[dict[str, Any]] = []
                            for pd in p_dets:
                                pcrop = _extract_plate_crop(frame, pd["cx"], pd["cy"], pd["w"], pd["h"])
                                ptxt = str(pd.get("ocr_text") or "")
                                if not ptxt and plate_ocr_engine is not None and pcrop is not None:
                                    ptxt = plate_ocr_engine.read_text(pcrop)
                                pemb = _plate_visual_embed(cv2, pcrop) if pcrop is not None else np.zeros((0,), dtype=np.float32)
                                pid, _ = _match_plate_cluster_id(ptxt, pemb, plate_clusters)
                                enriched.append({**pd, "best_id": pid})
                            plate_keyframes.append((fi, enriched))
                        else:
                            plate_keyframes.append((fi, p_dets))

            fi += 1
        total_frames = fi
    finally:
        cap.release()

    if total_frames <= 0 or (not keyframes and not plate_keyframes):
        return False

    _active_roi_norm = override_cfg.get("active_roi_norm") if isinstance(override_cfg, dict) else None
    frame_boxes: dict[int, list[tuple[int, int, int, int, str]]] = (
        _build_masked_frame_boxes(
            keyframes,
            mode=mode,
            selected_ids=selected_ids,
            padding=padding,
            orig_w=orig_w,
            orig_h=orig_h,
            fps=fps,
            total_frames=total_frames,
            onnx_mode=bool(face_engine.use_onnx if face_engine is not None else True),
            icon_mode=cfg["icon"],
            hold_sec=hold_sec,
            face_overrides=cfg.get("face_overrides"),
            default_style=style,
            default_face_model=face_model,
            active_roi_norm=_active_roi_norm,
        )
        if (face_active and keyframes)
        else {}
    )
    plate_frame_boxes: dict[int, list[tuple[int, int, int, int]]] = (
        _build_plate_frame_boxes(
            plate_keyframes,
            orig_w=orig_w,
            orig_h=orig_h,
            fps=fps,
            total_frames=total_frames,
            hold_sec=hold_sec,
            mode=plate_mode,
            selected_ids=selected_plate_ids,
        )
        if (plate_active and plate_keyframes)
        else {}
    )
    if not frame_boxes and not plate_frame_boxes:
        if isinstance(stats_out, dict):
            stats_out.update(
                {
                    "clip_id": clip_path.name,
                    "total_frames": int(total_frames),
                    "fps": round(float(fps), 3),
                }
            )
        return False

    # Pass 2: Apply face + plate ROI masking and stream to FFmpeg encoder preserving audio & bt709 color profile
    vcodec, vargs = _detect_h264_encoder_fast(ffmpeg_bin, max(orig_w, orig_h))
    _cp_ext = clip_path.suffix or ".mp4"
    tmp_out = clip_path.with_name(f"{clip_path.stem}.fmask.tmp{_cp_ext}")
    if tmp_out.exists():
        tmp_out.unlink(missing_ok=True)

    _out_fps = 30.0 if abs(fps - 30.0) < 0.25 else fps
    expected_frames = int(round(probed_dur * _out_fps)) if probed_dur > 0.1 else 0
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{orig_w}x{orig_h}",
        "-r",
        f"{_out_fps:.3f}",
        "-i",
        "-",
        "-i",
        str(clip_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a?",
        "-vf",
        "scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=full:out_range=tv",
        "-c:v",
        vcodec,
        *vargs,
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-c:a",
        "copy",
        *(["-movflags", "+faststart"] if _cp_ext.lower() in (".mp4", ".mov", ".m4v") else []),
        str(tmp_out),
    ]

    cap2 = cv2.VideoCapture(str(clip_path))
    if not cap2.isOpened():
        return False

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    broken_pipe = False
    last_frame: np.ndarray | None = None
    _st_face_frames = 0
    _st_3d_req_frames = 0
    _st_3d_ok_frames = 0
    _st_gauss_fb_frames = 0
    _st_flickers = 0
    _st_cur_blur_streak = 0
    _st_max_blur_streak = 0
    _st_last_3d_mode: str | None = None
    _st_last_3d_fi = -10
    try:
        fi = 0
        while True:
            if expected_frames > 0 and fi >= expected_frames:
                break
            ok, frame = cap2.read()
            if not ok or frame is None:
                break
            if frame.shape[0] != orig_h or frame.shape[1] != orig_w:
                frame = cv2.resize(frame, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR)
            boxes = frame_boxes.get(fi)
            if boxes:
                f_st: dict[str, int] = {}
                _apply_roi_mask(
                    cv2,
                    frame,
                    boxes,
                    style,
                    frame_idx=fi,
                    fps=_out_fps,
                    face_model=face_model,
                    frame_stats=f_st,
                )
                if f_st.get("valid_boxes", 0) > 0:
                    _st_face_frames += 1
                if f_st.get("ai_3d_req", 0) > 0:
                    _st_3d_req_frames += 1
                    is_fb = f_st.get("gauss_fallback", 0) > 0
                    if is_fb:
                        _st_gauss_fb_frames += 1
                        _st_cur_blur_streak = (_st_cur_blur_streak + 1) if (fi - _st_last_3d_fi <= 2 and _st_last_3d_mode == "blur") else 1
                        if _st_cur_blur_streak > _st_max_blur_streak:
                            _st_max_blur_streak = _st_cur_blur_streak
                        cur_mode = "blur"
                    else:
                        _st_3d_ok_frames += 1
                        _st_cur_blur_streak = 0
                        cur_mode = "3d"
                    if _st_last_3d_mode is not None and cur_mode != _st_last_3d_mode and (fi - _st_last_3d_fi) <= 3:
                        _st_flickers += 1
                    _st_last_3d_mode = cur_mode
                    _st_last_3d_fi = fi
            pboxes = plate_frame_boxes.get(fi)
            if pboxes:
                _apply_plate_mask(cv2, frame, pboxes, plate_style)
            if not frame.flags["C_CONTIGUOUS"]:
                frame = np.ascontiguousarray(frame)
            last_frame = frame
            if proc.stdin is not None:
                try:
                    proc.stdin.write(memoryview(frame))
                except BrokenPipeError:
                    broken_pipe = True
                    break
            fi += 1
        if isinstance(stats_out, dict):
            stats_out.update(
                {
                    "clip_id": clip_path.name,
                    "total_frames": int(fi),
                    "fps": round(float(_out_fps), 3),
                    "face_detected_frames": int(_st_face_frames),
                    "ai_face_3d_requested_frames": int(_st_3d_req_frames),
                    "ai_face_3d_success_frames": int(_st_3d_ok_frames),
                    "gaussian_fallback_frames": int(_st_gauss_fb_frames),
                    "flicker_transitions": int(_st_flickers),
                    "max_blur_streak_frames": int(_st_max_blur_streak),
                    "max_blur_streak_sec": round(_st_max_blur_streak / max(1.0, float(_out_fps)), 2),
                }
            )
        if (
            not broken_pipe
            and expected_frames > 0
            and 0 < fi < expected_frames
            and last_frame is not None
            and (expected_frames - fi) <= int(round(_out_fps * 1.5))
            and proc.stdin is not None
        ):
            while fi < expected_frames:
                try:
                    proc.stdin.write(memoryview(last_frame))
                except BrokenPipeError:
                    broken_pipe = True
                    break
                fi += 1
    finally:
        cap2.release()
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except Exception:
                pass
        stderr_data = b""
        if proc.stderr is not None:
            try:
                stderr_data = proc.stderr.read() or b""
            except Exception:
                pass
        ret = proc.wait(timeout=240)

    if broken_pipe or ret != 0 or not tmp_out.exists() or tmp_out.stat().st_size <= 1024:
        err_msg = stderr_data.decode("utf-8", errors="replace").strip()[-400:]
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg lỗi khi xuất video che riêng tư ({ret}): {err_msg}")

    _safe_replace(tmp_out, clip_path)
    return True


def apply_force_blur_ranges_to_video(
    src_mp4: Path,
    dst_mp4: Path,
    ranges: list[tuple[float, float]],
    project_root: Path,
    override_cfg: dict[str, Any] | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> bool:
    """Cắt nhanh các khoảng thời gian cần che mặt, áp dụng force_blur_all và ghép đè lại lên src_mp4."""
    import shutil
    import subprocess

    norm_ranges: list[tuple[float, float]] = []
    for item in ranges or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            st = max(0.0, float(item[0]))
            en = float(item[1])
        except Exception:
            continue
        if en <= st + 0.1:
            continue
        norm_ranges.append((st, en))
    if not norm_ranges:
        return False

    norm_ranges.sort(key=lambda x: x[0])
    merged: list[tuple[float, float]] = []
    for st, en in norm_ranges:
        if merged and st <= merged[-1][1] + 0.2:
            merged[-1] = (merged[-1][0], max(merged[-1][1], en))
        else:
            merged.append((st, en))

    cv2 = _ensure_cv2()
    cap = cv2.VideoCapture(str(src_mp4))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được video nguồn: {src_mp4}")
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    cap.release()

    vcodec, vargs = _detect_h264_encoder_fast(ffmpeg_bin, max(orig_w, orig_h))
    tmp_dir = dst_mp4.parent / f".fbr_{dst_mp4.stem}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_out = dst_mp4.with_suffix(".fbr.tmp.mp4")
    if tmp_out.exists():
        tmp_out.unlink(missing_ok=True)

    try:
        patched: list[tuple[float, float, Path]] = []
        base_override = dict(override_cfg or {})
        base_override["force_blur_all"] = True

        for idx, (st, en) in enumerate(merged):
            dur = max(0.2, en - st)
            seg_p = tmp_dir / f"seg_{idx:02d}.mp4"
            cut_cmd = [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{st:.3f}",
                "-i",
                str(src_mp4),
                "-t",
                f"{dur:.3f}",
                "-c:v",
                vcodec,
                *vargs,
                "-pix_fmt",
                "yuv420p",
                "-an",
                str(seg_p),
            ]
            r_cut = subprocess.run(cut_cmd, capture_output=True, text=True, timeout=180)
            if r_cut.returncode != 0 or not seg_p.exists() or seg_p.stat().st_size <= 512:
                raise RuntimeError(f"FFmpeg cắt đoạn che mặt lỗi ({r_cut.returncode}): {(r_cut.stderr or '')[-300:]}")
            if apply_face_privacy_to_clip(
                seg_p,
                project_root,
                override_cfg=base_override,
                ffmpeg_bin=ffmpeg_bin,
            ):
                patched.append((st, en, seg_p))

        if not patched:
            return False

        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_mp4)]
        fc_parts: list[str] = []
        cur_label = "0:v"
        for i, (st, en, seg_p) in enumerate(patched, start=1):
            cmd.extend(["-i", str(seg_p)])
            ov_label = f"ov{i}"
            out_label = f"v{i}"
            fc_parts.append(f"[{i}:v]setpts=PTS-STARTPTS+{st:.3f}/TB[{ov_label}]")
            fc_parts.append(
                f"[{cur_label}][{ov_label}]overlay=0:0:eof_action=pass:shortest=0:enable='between(t,{st:.3f},{en:.3f})'[{out_label}]"
            )
            cur_label = out_label

        cmd.extend([
            "-filter_complex",
            ";".join(fc_parts),
            "-map",
            f"[{cur_label}]",
            "-map",
            "0:a?",
            "-c:v",
            vcodec,
            *vargs,
            "-pix_fmt",
            "yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(tmp_out),
        ])
        r_ov = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if r_ov.returncode != 0 or not tmp_out.exists() or tmp_out.stat().st_size <= 1024:
            raise RuntimeError(f"FFmpeg ghép đoạn che mặt lỗi ({r_ov.returncode}): {(r_ov.stderr or '')[-400:]}")

        _safe_replace(tmp_out, dst_mp4)
        return True
    finally:
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def mask_single_rgb_frame_for_project(
    rgb_img: np.ndarray,
    project_root: Path | str,
    override_cfg: dict[str, Any] | None = None,
    *,
    strict_privacy: bool = True,
) -> np.ndarray:
    """Apply project face-privacy masking (3D model / emoji / blur / per-person overrides) to a single RGB still.

    Used by After Effects cutout extraction so AE freeze-frames/popouts never leak a masked person's real face.
    Fail-soft: returns `rgb_img` unchanged if disabled, no targets selected, or no face clusters exist.
    """
    if rgb_img is None or rgb_img.size == 0:
        return rgb_img
    p_root = Path(project_root)
    state = load_face_privacy_state(p_root)
    merged_raw = {**(state.get("config") or {})}
    if isinstance(override_cfg, dict):
        for src_k, dst_k in (
            ("face_blur_enabled", "enabled"),
            ("face_blur_mode", "mode"),
            ("face_blur_style", "style"),
            ("face_blur_icon", "icon"),
            ("face_blur_model", "face_model"),
            ("face_blur_padding", "padding"),
            ("face_blur_hold_sec", "hold_sec"),
            ("face_blur_ids", "selected_face_ids"),
        ):
            if src_k in override_cfg:
                merged_raw[dst_k] = override_cfg[src_k]
        if isinstance(override_cfg.get("face_blur_overrides"), dict):
            merged_raw["face_overrides"] = dict(override_cfg["face_blur_overrides"])
        for k in ("enabled", "mode", "style", "icon", "face_model", "face_overrides", "padding", "hold_sec", "selected_face_ids"):
            if k in override_cfg:
                merged_raw[k] = override_cfg[k]

    cfg = normalize_face_config(merged_raw)
    if not bool(cfg.get("enabled")):
        return rgb_img

    mode = str(cfg.get("mode") or "blur_selected")
    selected_ids = set(cfg.get("selected_face_ids") or [])
    if mode == "blur_selected" and not selected_ids:
        return rgb_img

    cluster_items: list[tuple[str, np.ndarray]] = []
    for f in state.get("faces") or []:
        fid = str(f.get("id") or "").strip()
        emb_list = f.get("embedding")
        if fid and isinstance(emb_list, list) and emb_list:
            arr = np.asarray(emb_list, dtype=np.float32)
            if arr.size > 0:
                cluster_items.append((fid, _l2_norm(arr)))
    if mode == "blur_selected" and not cluster_items:
        return rgb_img

    engine = _FaceEngine()
    cv2 = engine.cv2
    bgr = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2BGR).copy()
    fh, fw = bgr.shape[:2]
    scale = min(1.0, 960.0 / float(max(fh, fw, 1)))
    scan_bgr = cv2.resize(bgr, (max(1, int(round(fw * scale))), max(1, int(round(fh * scale)))), interpolation=cv2.INTER_AREA) if scale < 1.0 else bgr
    dets = engine.detect_and_embed(scan_bgr, score_threshold=0.36, min_box_px=12)
    if not dets:
        return rgb_img

    match_thresh = 0.30 if engine.use_onnx else 0.72
    icon_keys = list(FACE_EMOJI_CATALOG.keys())
    default_style = str(cfg.get("style") or "emoji")
    default_model = str(cfg.get("face_model") or "pixar_girl_sweet")
    default_icon = str(cfg.get("icon") or "random_person")
    padding = float(cfg.get("padding") or 1.25)
    ov_map = cfg.get("face_overrides") if isinstance(cfg.get("face_overrides"), dict) else {}

    boxes: list[tuple[Any, ...]] = []
    for di, d in enumerate(dets):
        cid, _sim = (
            _match_cluster_id(d["emb"], cluster_items, match_thresh, selected_ids=selected_ids)
            if cluster_items
            else (None, -1.0)
        )
        # Strict AE privacy: rescue tilted/partial masked faces (0.24..0.29) ONLY when clearly closer to selected group
        if strict_privacy and cid is None and mode == "blur_selected" and selected_ids and cluster_items:
            best_sel_id: str | None = None
            best_sel_sim = -1.0
            best_unsel_sim = -1.0
            for c_fid, c_emb in cluster_items:
                c_sim = _cosine_sim(d["emb"], c_emb)
                if c_fid in selected_ids:
                    if c_sim > best_sel_sim:
                        best_sel_sim = c_sim
                        best_sel_id = c_fid
                elif c_sim > best_unsel_sim:
                    best_unsel_sim = c_sim
            if best_sel_id is not None and best_sel_sim >= 0.24 and best_sel_sim > best_unsel_sim + 0.015:
                cid = best_sel_id
        if mode == "blur_all":
            should_mask = True
        elif mode == "blur_selected":
            should_mask = bool(cid is not None and cid in selected_ids)
        else:
            should_mask = (not selected_ids) or not (cid is not None and cid in selected_ids)
        if not should_mask:
            continue
        bx, by, bw, bh = d["box"]
        cx = (bx + bw * 0.5) / scale
        cy = (by + bh * 0.5) / scale
        ew = (bw / scale) * padding
        eh = (bh / scale) * padding * 1.06
        x1 = max(0, int(round(cx - ew * 0.5)))
        y1 = max(0, int(round(cy - eh * 0.48)))
        x2 = min(fw, int(round(cx + ew * 0.5)))
        y2 = min(fh, int(round(cy + eh * 0.52)))
        if x2 - x1 < 4 or y2 - y1 < 4:
            continue
        ov = ov_map.get(cid) if cid else None
        box_style = str((ov or {}).get("style") or default_style)
        box_model = str((ov or {}).get("face_model") or default_model)
        eff_icon = str((ov or {}).get("icon") or default_icon)
        if eff_icon in ("random_person", "random_animal"):
            pool = ANIMAL_EMOJI_KEYS if eff_icon == "random_animal" else icon_keys
            if cid:
                digits = "".join(ch for ch in cid if ch.isdigit())
                idx_pick = (int(digits) - 1) if digits else sum(ord(ch) for ch in cid)
                icon_id = pool[idx_pick % len(pool)]
            else:
                icon_id = pool[di % len(pool)]
        else:
            icon_id = eff_icon if eff_icon in FACE_EMOJI_CATALOG else "cool"
        boxes.append((x1, y1, x2, y2, icon_id, box_style, box_model))

    changed = False
    if boxes:
        _apply_roi_mask(cv2, bgr, boxes, default_style, frame_idx=0, fps=30.0, face_model=default_model)
        changed = True

    # Inherit license-plate masking into every AE still / cutout / freeze-frame / MiHu flash frame
    if bool(cfg.get("plate_blur_enabled")):
        try:
            p_eng = _get_plate_engine()
            if p_eng is not None:
                raw_p = p_eng.detect(bgr, conf_threshold=0.26, nms_threshold=0.45)
                if raw_p:
                    face_xyxy = [(float(d["box"][0]) / scale, float(d["box"][1]) / scale, (float(d["box"][0]) + float(d["box"][2])) / scale, (float(d["box"][1]) + float(d["box"][3])) / scale) for d in dets]
                    p_filt = _filter_plate_detections(cv2, bgr, raw_p, face_boxes=face_xyxy, ocr_engine=None)
                    if p_filt:
                        p_boxes = [
                            (
                                max(0, int(round(pd["cx"] - pd["w"] * 0.55))),
                                max(0, int(round(pd["cy"] - pd["h"] * 0.60))),
                                min(fw, int(round(pd["cx"] + pd["w"] * 0.55))),
                                min(fh, int(round(pd["cy"] + pd["h"] * 0.60))),
                            )
                            for pd in p_filt
                        ]
                        _apply_plate_mask(cv2, bgr, p_boxes, str(cfg.get("plate_blur_style") or "pixelate"))
                        changed = True
        except Exception:
            pass

    if not changed:
        return rgb_img
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

