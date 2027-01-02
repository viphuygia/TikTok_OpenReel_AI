"""Local still-image cutout. Never send image pixels to the model host."""
import hashlib
import os
import tempfile
import threading
import time
import urllib.request
from collections import OrderedDict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops

MODES = ("auto", "solid", "ai", "keep")
QUALITY = {"auto": 768, "fast": 512, "standard": 768, "high": 1024}
_MODEL = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache") / "OpenReel/models/isnet-general-use.onnx"
_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
_SHA = "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"
_FACE = Path(__file__).resolve().parents[1] / "03_voice_clone/model/opencv_face/face_detection_yunet_2023mar.onnx"
_lock = threading.Lock()
_masks = OrderedDict()
_session = _timer = None


class CutoutError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def validate(mode, quality):
    if mode not in MODES or not isinstance(quality, str) or quality not in QUALITY:
        raise CutoutError("CUTOUT_OPTIONS", "Kiểm tra cách tách nền và chất lượng sticker.")


def _verified_model():
    if _MODEL.is_file():
        with _MODEL.open("rb") as stream:
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if digest.hexdigest() == _SHA:
                return _MODEL
    _MODEL.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=_MODEL.parent, delete=False)
    try:
        digest = hashlib.sha256()
        deadline = time.monotonic() + 180
        with tmp, urllib.request.urlopen(_URL, timeout=25) as response:
            while chunk := response.read(1024 * 1024):
                if tmp.tell() + len(chunk) > 178648008 or time.monotonic() > deadline:
                    raise ValueError("model size/time")
                digest.update(chunk)
                tmp.write(chunk)
        if digest.hexdigest() != _SHA:
            raise ValueError("model checksum")
        os.replace(tmp.name, _MODEL)
        return _MODEL
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _release():
    global _session, _timer
    with _lock:
        if threading.current_thread() is _timer:
            _session = _timer = None


def _segment(rgb):
    global _session, _timer
    if _session is None:
        try:
            path = _verified_model()
        except Exception as exc:
            raise CutoutError("CUTOUT_MODEL_DOWNLOAD", "Chưa tải hoặc xác minh được IS-Net. Kiểm tra mạng hoặc chọn Giữ nền.") from exc
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        _session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
    if _timer:
        _timer.cancel()
    _timer = threading.Timer(180, _release)
    _timer.daemon = True
    _timer.start()
    x = cv2.resize(rgb, (1024, 1024), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    x = x / 255.0 - 0.5
    pred = _session.run([_session.get_outputs()[0].name],
                        {_session.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    if not np.isfinite(pred).all() or np.ptp(pred) < 0.25:
        return None
    mask = cv2.normalize(pred, None, 0, 255, cv2.NORM_MINMAX, cv2.CV_8U)
    mask[mask < 6] = 0
    mask[mask > 249] = 255
    return cv2.resize(mask, (rgb.shape[1], rgb.shape[0]))


def _solid(rgb):
    # Only erase edge-connected nearly white pixels, never enclosed eyes/teeth.
    low = rgb.min(axis=2)
    white = (low >= 228) & (rgb.max(axis=2) - low <= 22)
    _, labels = cv2.connectedComponents(white.astype(np.uint8), connectivity=4)
    edge = np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    if np.count_nonzero(edge) < edge.size * .82:
        return None
    bg = np.isin(labels, np.unique(edge[edge > 0]))
    mask = (~bg).astype(np.uint8) * 255
    return cv2.GaussianBlur(mask, (3, 3), .65)


def _valid(mask):
    return mask is not None and .01 < np.mean(mask > 127) < .985


def _faces(rgb, mask):
    if min(rgb.shape[:2]) < 16 or not _FACE.is_file() or not hasattr(cv2, "FaceDetectorYN"):
        return "unavailable"
    try:
        scale = min(1, 640 / max(rgb.shape[:2]))
        small = cv2.resize(rgb, None, fx=scale, fy=scale)
        detector = cv2.FaceDetectorYN.create(str(_FACE), "", small.shape[1::-1], .72)
        _, faces = detector.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
        if faces is None:
            return "none_detected"
        for x, y, w, h in faces[:, :4] / scale:
            core = mask[max(0,int(y+.18*h)):int(y+.82*h), max(0,int(x+.18*w)):int(x+.82*w)]
            if not core.size or np.mean(core > 190) < .93:
                return "at_risk"
        return "passed"
    except (cv2.error, AttributeError):
        return "unavailable"


def cutout(img, mode="auto"):
    start = time.monotonic()
    validate(mode, "auto")
    info = dict(requested=mode, method="keep", cache_hit=False, face_check="skipped",
                needs_review=False, device="cpu")
    def done():
        info["elapsed_ms"] = round((time.monotonic()-start)*1000)
        return img, info

    alpha = img.getchannel("A")
    lo, hi = alpha.getextrema()
    if not hi:
        raise CutoutError("CUTOUT_EMPTY", "Ảnh hoàn toàn trong suốt.")
    if mode == "keep":
        return done()
    if mode == "auto" and lo < 255:
        info["method"] = "alpha"
        return done()
    # Bound working memory and concurrent inference across UI and MCP.
    with _lock:
        work = img.convert("RGB")
        work.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
        rgb = np.asarray(work)
        if mode == "auto" and all(b-a <= 3 for a,b in work.getextrema()):
            info["needs_review"] = True
            return done()
        key = (mode, work.size, hashlib.sha256(rgb).digest())
        if key in _masks:
            mask, method, faces = _masks[key]
            _masks.move_to_end(key)
            info["cache_hit"] = True
        else:
            for method in (("solid", "ai") if mode == "auto" else (mode,)):
                try:
                    mask = _solid(rgb) if method == "solid" else _segment(rgb)
                except CutoutError:
                    raise
                except Exception as exc:
                    raise CutoutError("CUTOUT_FAILED", "Không chạy được tách nền local. Thử Giữ nền.") from exc
                if not _valid(mask):
                    continue
                faces = _faces(rgb, mask)
                if faces != "at_risk":
                    break
            else:
                raise CutoutError("CUTOUT_UNCERTAIN", "Không tách được chủ thể an toàn. Thử AI local hoặc Giữ nền.")
            _masks[key] = (mask, method, faces)
            if len(_masks) > 8:
                _masks.popitem(last=False)
        info.update(method=method, face_check=faces, needs_review=faces=="unavailable")
        if method == "ai":
            info["model"] = "isnet-general-use"
        matte = Image.fromarray(mask).resize(img.size, Image.Resampling.BILINEAR)
        img.putalpha(ImageChops.multiply(alpha, matte))
        if not img.getbbox():
            raise CutoutError("CUTOUT_EMPTY", "Tách nền làm mất chủ thể. Chọn Giữ nền.")
        return done()


def detect_faces_for_crop(img: Image.Image) -> list[dict]:
    """Detect faces locally via YuNet and return normalized face & upper-body crop boxes."""
    if img is None or min(img.size) < 32 or not _FACE.is_file() or not hasattr(cv2, "FaceDetectorYN"):
        return []
    try:
        rgb = np.asarray(img.convert("RGB"))
        orig_h, orig_w = rgb.shape[:2]
        scale = min(1.0, 960.0 / max(orig_w, orig_h))
        small = cv2.resize(rgb, None, fx=scale, fy=scale) if scale < 1.0 else rgb
        det = cv2.FaceDetectorYN.create(str(_FACE), "", small.shape[1::-1], 0.68)
        _, faces = det.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
        if faces is None or len(faces) == 0:
            return []
        rows = []
        for f in faces:
            fx, fy, fw, fh = [float(v) / scale for v in f[:4]]
            conf = float(f[14]) if len(f) > 14 else 0.0
            if fw < 16 or fh < 16:
                continue
            cx = fx + fw * 0.5
            x0 = max(0.0, min(1.0, (cx - fw * 1.85) / orig_w))
            x1 = max(0.0, min(1.0, (cx + fw * 1.85) / orig_w))
            y0 = max(0.0, min(1.0, (fy - fh * 0.75) / orig_h))
            y1 = max(0.0, min(1.0, (fy + fh * 2.85) / orig_h))
            fx0 = max(0.0, min(1.0, fx / orig_w))
            fy0 = max(0.0, min(1.0, fy / orig_h))
            fx1 = max(0.0, min(1.0, (fx + fw) / orig_w))
            fy1 = max(0.0, min(1.0, (fy + fh) / orig_h))
            rows.append({
                "conf": round(conf, 2),
                "face_box": [round(fx0, 4), round(fy0, 4), round(fx1, 4), round(fy1, 4)],
                "crop_box": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)],
            })
        rows.sort(key=lambda r: (r["face_box"][0], r["face_box"][1]))
        out = []
        for i, r in enumerate(rows[:8], start=1):
            out.append({"face_idx": i, **r})
        return out
    except (cv2.error, AttributeError, ValueError):
        return []
