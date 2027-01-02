from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import urllib.request
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageSequence, ImageOps

# Allow modern 48–100 MP smartphone/DSLR photos safely (crop-first + downscale <= 2400px before IS-Net)
Image.MAX_IMAGE_PIXELS = max(int(Image.MAX_IMAGE_PIXELS or 0), 125_000_000)

ROOT_DIR = Path(__file__).resolve().parents[1]
DIR_CUSTOM_STICKERS = ROOT_DIR / "assets" / "stickers"
DIR_LOTTIE_STICKERS = ROOT_DIR / "assets" / "lottie_stickers"
DIR_ANIMATED_STICKERS = ROOT_DIR / "assets" / "animated_stickers"
FILE_LOTTIE_MANIFEST = ROOT_DIR / "remotion_studio" / "src" / "components" / "lottieStickerManifest.ts"

CUSTOM_STICKER_EXTS = {".png", ".webp", ".gif", ".json"}
SKIN_TONE_TOKENS = {"1f3fb", "1f3fc", "1f3fd", "1f3fe", "1f3ff"}
EFFECTS_META_FILENAME = "sticker_effects.json"

STICKER_EFFECTS: list[dict[str, str]] = [
    {"id": "wiggle", "label": "🎀 Lắc dễ thương"},
    {"id": "bounce_squash", "label": "🏀 Nhún nhảy đàn hồi"},
    {"id": "talk_bob", "label": "🗣️ Gật gù đang nói"},
    {"id": "float_sway", "label": "☁️ Lơ lửng êm"},
    {"id": "pop_shake", "label": "⚡ Cà khịa / Bất ngờ"},
    {"id": "tape_scrapbook", "label": "📎 Dán băng keo sổ tay"},
]
VALID_STICKER_EFFECT_IDS = {item["id"] for item in STICKER_EFFECTS}

STICKER_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "label": "Tất cả"},
    {"id": "faces", "label": "😀 Biểu cảm"},
    {"id": "animals", "label": "🐾 Động vật"},
    {"id": "hands_people", "label": "👋 Tay & Người"},
    {"id": "food", "label": "🍜 Đồ ăn"},
    {"id": "travel_nature", "label": "✈️ Du lịch & Thiên nhiên"},
    {"id": "effects_other", "label": "🔥 Hiệu ứng & Khác"},
]

_CATEGORY_KEYWORDS: dict[str, str] = {
    "faces": "biểu cảm mặt cười cảm xúc trái tim tim icon",
    "animals": "động vật thú cưng con vật pet",
    "hands_people": "tay bàn tay người hành động cơ thể",
    "food": "đồ ăn thức ăn đồ uống món ăn ẩm thực",
    "travel_nature": "du lịch thiên nhiên thời tiết xe cộ cây cối",
    "effects_other": "hiệu ứng nổi bật trang trí đồ vật khác",
}

_VN_KEYWORDS_BY_STEM: dict[str, str] = {
    "1f431": "mèo con mèo cat",
    "1f638": "mèo cười nhe răng cat",
    "1f639": "mèo cười chảy nước mắt cat",
    "1f63a": "mèo cười tươi cat",
    "1f63b": "mèo yêu mắt tim cat",
    "1f63c": "mèo nhếch mép ngầu cat",
    "1f63d": "mèo hôn chu môi cat",
    "1f63e": "mèo giận dỗi cat",
    "1f63f": "mèo khóc buồn cat",
    "1f640": "mèo hoảng hốt bất ngờ cat",
    "1f648": "khỉ che mắt ngại ngùng monkey",
    "1f649": "khỉ che tai không nghe monkey",
    "1f64a": "khỉ che miệng im lặng monkey",
    "1f41f": "cá con cá biển fish",
    "1f980": "cua ghẹ hải sản crab",
    "1f436": "chó cún dog",
    "1f43b": "gấu bear",
    "1f423": "gà vịt chim chick",
    "1f41d": "ong mật bee",
    "1f98b": "bướm butterfly",
    "1f602": "cười khóc hài hước lol haha",
    "1f923": "cười lăn lộn hài haha",
    "1f60d": "mê tim mắt tim yêu",
    "1f970": "yêu thương tim dễ thương",
    "1f60e": "ngầu kính râm cool",
    "1f973": "tiệc chúc mừng party",
    "1f62d": "khóc hu hu buồn",
    "1f621": "giận dữ tức",
    "1f62e": "bất ngờ wow ngạc nhiên",
    "1f631": "hoảng hốt hét",
    "1f929": "ngôi sao mắt sáng xịn đỉnh",
    "1f914": "suy nghĩ thắc mắc",
    "1f92f": "nổ não bất ngờ sốc",
    "2764": "trái tim yêu thích heart",
    "1f525": "lửa cháy hot deal",
    "2728": "lấp lánh sao sparkle",
    "26a1": "sét nhanh điện pin năng lượng",
    "1f4af": "100 điểm chuẩn tuyệt đối",
    "1f44d": "like thích ok đồng ý",
    "1f44f": "vỗ tay chúc mừng",
    "1f4aa": "cơ bắp mạnh mẽ khỏe",
    "1f64c": "tung hô giơ tay ăn mừng",
    "1f440": "mắt nhìn soi xem kìa",
    "2615": "cà phê cafe coffee",
    "1f9cb": "trà sữa boba",
    "1f37b": "bia cụng ly nhậu",
    "1f35c": "phở bún mì lẩu tô",
    "1f354": "burger bánh mì kẹp",
    "1f355": "pizza bánh",
    "1f382": "bánh kem sinh nhật",
    "1f381": "quà hộp quà tặng",
    "1f389": "pháo giấy chúc mừng lễ",
    "1f3c6": "cúp giải nhất top",
    "1f514": "chuông thông báo nhắc",
    "1f4b8": "tiền bay giá rẻ deal",
    "1f4f8": "máy ảnh chụp hình check in",
    "1f680": "tên lửa bay đi du lịch",
    "1f697": "xe hơi ô tô lái xe",
    "1f6d2": "xe đẩy giỏ hàng mua sắm shopee",
    "1f30a": "sóng biển đại dương",
    "1f308": "cầu vồng đẹp",
    "1f31e": "mặt trời nắng sáng",
    "1f31b": "trăng đêm tối",
    "1f31f": "ngôi sao sáng",
    "1f338": "hoa anh đào nở",
    "1f340": "cỏ bốn lá may mắn thiên nhiên",
    "1f4a7": "giọt nước mưa ướt",
    "1f3d5": "lều cắm trại núi rừng",
    "2705": "tích xanh đúng chuẩn ok",
    "1f4a1": "bóng đèn ý tưởng mẹo",
    "2b50": "ngôi sao vàng review",
}

_FACE_HEX_OVERRIDE = {
    0x2639, 0x263A, 0x2665, 0x2763, 0x2764,
    0x1F5A4, 0x1F90D, 0x1F90E, 0x1F9E1, 0x1FAC2,
}
_ANIMAL_HEX_EXTRA = {
    0x1F436, 0x1F431, 0x1F41F, 0x1F980, 0x1F9A0,
    0x1F638, 0x1F639, 0x1F63A, 0x1F63B, 0x1F63C, 0x1F63D, 0x1F63E, 0x1F63F, 0x1F640,
    0x1F648, 0x1F649, 0x1F64A,
}
_FOOD_HEX_EXTRA = {0x2615}
_TRAVEL_NATURE_HEX_EXTRA = {0x2600, 0x2601, 0x2602, 0x2603, 0x2604, 0x2614, 0x26C4, 0x26C5, 0x2744, 0x1FAB4}
_HANDS_HEX_EXTRA = {0x1F590, 0x1F596, 0x1F5E3, 0x1F645, 0x1F646, 0x1F647, 0x1F64B, 0x1F64C, 0x1F64D, 0x1F64E, 0x1F64F, 0x1FAC0, 0x1FAC6}


def _slug_stem(raw: str) -> str:
    norm = unicodedata.normalize("NFKD", str(raw or "").strip())
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", ascii_str.lower()).strip("_-")
    return slug[:36] or "sticker"


def _hex_to_emoji(stem: str) -> str:
    chars: list[str] = []
    for part in re.split(r"[_-]", str(stem or "")):
        part = part.strip()
        if not part:
            continue
        try:
            cp = int(part, 16)
        except ValueError:
            return ""
        if 0x20 <= cp <= 0x10FFFF:
            chars.append(chr(cp))
    return "".join(chars)


def is_skin_tone_variant(stem: str) -> bool:
    tokens = {p.strip().lower() for p in re.split(r"[_-]", str(stem or "")) if p.strip()}
    return bool(tokens & SKIN_TONE_TOKENS)


def classify_emoji_category(stem: str, emoji: str = "") -> str:
    parts = [p.strip().lower() for p in re.split(r"[_-]", str(stem or "")) if p.strip()]
    base_cp = 0
    if parts:
        try:
            base_cp = int(parts[0], 16)
        except ValueError:
            base_cp = 0
    if not base_cp and emoji:
        base_cp = ord(emoji[0])

    if base_cp in _ANIMAL_HEX_EXTRA or (0x1F400 <= base_cp <= 0x1F43F) or (0x1F980 <= base_cp <= 0x1F9AF) or (0x1FAB0 <= base_cp <= 0x1FABF and base_cp != 0x1FAB4):
        return "animals"
    if base_cp in _FOOD_HEX_EXTRA or (0x1F32D <= base_cp <= 0x1F37F) or (0x1F950 <= base_cp <= 0x1F96F) or (0x1F9C0 <= base_cp <= 0x1F9CB) or (0x1FAD0 <= base_cp <= 0x1FADF):
        return "food"
    if base_cp in _HANDS_HEX_EXTRA or (0x1F440 <= base_cp <= 0x1F487 and base_cp != 0x1F451) or base_cp == 0x1F4AA or (0x1F918 <= base_cp <= 0x1F91F) or (0x1F930 <= base_cp <= 0x1F93F) or (0x1F9B4 <= base_cp <= 0x1F9BF) or (0x1F9D0 <= base_cp <= 0x1F9DF) or (0x1FAF0 <= base_cp <= 0x1FAF8) or (0x270A <= base_cp <= 0x270D) or base_cp in (0x1F3C3, 0x1F6B6):
        return "hands_people"
    if base_cp in _FACE_HEX_OVERRIDE or (0x1F48B <= base_cp <= 0x1F49F) or (0x1F479 <= base_cp <= 0x1F480) or (0x1F600 <= base_cp <= 0x1F644) or (0x1F910 <= base_cp <= 0x1F917) or (0x1F920 <= base_cp <= 0x1F92F) or (0x1F970 <= base_cp <= 0x1F97A) or (0x1FA75 <= base_cp <= 0x1FA77) or (0x1FAE0 <= base_cp <= 0x1FAEA):
        return "faces"
    if base_cp in _TRAVEL_NATURE_HEX_EXTRA or (0x1F300 <= base_cp <= 0x1F32C) or (0x1F330 <= base_cp <= 0x1F344) or (0x1F3D4 <= base_cp <= 0x1F3DF) or (0x1F680 <= base_cp <= 0x1F6CF) or (0x1F6E0 <= base_cp <= 0x1F6FF):
        return "travel_nature"
    return "effects_other"


def _keywords_for_stem(stem: str, category: str) -> str:
    parts = [p.strip().lower() for p in re.split(r"[_-]", str(stem or "")) if p.strip()]
    base = parts[0] if parts else stem.lower()
    specific = _VN_KEYWORDS_BY_STEM.get(stem.lower()) or _VN_KEYWORDS_BY_STEM.get(base) or ""
    cat_kw = _CATEGORY_KEYWORDS.get(category, "")
    return f"{specific} {cat_kw}".strip()


def _resolve_custom_sticker_path(filename: str, stickers_dir: Path | None = None) -> Path:
    base = Path(stickers_dir or DIR_CUSTOM_STICKERS).resolve()
    name = str(filename or "").strip()
    if not name or name in (".", "..") or any(sep in name for sep in ("/", "\\", ":")):
        raise ValueError("Tên tệp sticker không hợp lệ.")
    target = (base / name).resolve()
    try:
        inside = target.is_relative_to(base)
    except AttributeError:
        inside = str(target).lower().startswith(str(base).lower() + os.sep)
    if not inside or target == base:
        raise ValueError("Đường dẫn sticker vượt ngoài thư mục cho phép.")
    return target


def _find_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if exe:
        return exe
    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.is_dir():
        for cand in winget_root.rglob("ffmpeg.exe"):
            if cand.is_file():
                return str(cand)
    return ""


def _convert_animated_image_to_webm(src_path: Path, dst_webm: Path) -> bool:
    """Convert animated GIF/WebP into VP9 alpha WebM via Pillow frames so Remotion renders exact frames."""
    ffmpeg_exe = _find_ffmpeg_exe()
    if not ffmpeg_exe:
        return False
    try:
        with Image.open(src_path) as im:
            n_frames = int(getattr(im, "n_frames", 1) or 1)
            if n_frames <= 1:
                return False
            durations_ms: list[float] = []
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                idx = 0
                for frame in ImageSequence.Iterator(im):
                    rgba = frame.convert("RGBA")
                    w, h = rgba.size
                    if max(w, h) > 512 and w > 0 and h > 0:
                        scale = 512.0 / float(max(w, h))
                        rgba = rgba.resize(
                            (max(2, int(round(w * scale))), max(2, int(round(h * scale)))),
                            Image.Resampling.LANCZOS,
                        )
                    # Ensure even dimensions for VP9
                    nw, nh = rgba.size
                    ew = nw if nw % 2 == 0 else nw + 1
                    eh = nh if nh % 2 == 0 else nh + 1
                    if (ew, eh) != (nw, nh):
                        padded = Image.new("RGBA", (ew, eh), (0, 0, 0, 0))
                        padded.paste(rgba, (0, 0))
                        rgba = padded
                    rgba.save(td_path / f"f_{idx:05d}.png", format="PNG")
                    try:
                        d_ms = float(frame.info.get("duration") or 40.0)
                    except Exception:
                        d_ms = 40.0
                    if 10.0 <= d_ms <= 500.0:
                        durations_ms.append(d_ms)
                    idx += 1
                if idx <= 1:
                    return False
                avg_ms = (sum(durations_ms) / len(durations_ms)) if durations_ms else 41.67
                fps = max(6.0, min(30.0, 1000.0 / max(15.0, avg_ms)))
                tmp_out = dst_webm.with_suffix(".tmp.webm")
                cmd = [
                    ffmpeg_exe,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-framerate",
                    f"{fps:.2f}",
                    "-i",
                    str(td_path / "f_%05d.png"),
                    "-c:v",
                    "libvpx-vp9",
                    "-pix_fmt",
                    "yuva420p",
                    "-auto-alt-ref",
                    "0",
                    "-b:v",
                    "0",
                    "-crf",
                    "32",
                    str(tmp_out),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if proc.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 200:
                    tmp_out.replace(dst_webm)
                    return True
                tmp_out.unlink(missing_ok=True)
    except Exception:
        return False
    return False


def create_diecut_sticker(
    src_bytes: bytes,
    filename_hint: str = "sticker.png",
    *,
    stickers_dir: Path | None = None,
    border_px: int = 12,
    max_dim: int | None = None,
    background_mode: str = "auto",
    quality: str = "auto",
    crop_box: tuple[float, float, float, float] | list[float] | None = None,
    effect: str = "",
) -> dict[str, Any]:
    """Build a crisp transparent die-cut PNG sticker with white border and subtle drop shadow."""
    if not src_bytes:
        raise ValueError("Tệp ảnh tải lên đang rỗng.")
    out_dir = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    out_dir.mkdir(parents=True, exist_ok=True)

    b_px = max(4, min(28, int(border_px or 12)))
    import sticker_background as bg
    bg.validate(background_mode, quality)
    cap_dim = max(128, min(1024, int(max_dim or bg.QUALITY[quality])))

    with Image.open(io.BytesIO(src_bytes)) as opened:
        if opened.width * opened.height > 120_000_000:
            raise ValueError("Ảnh vượt 120 MP.")
        if getattr(opened, "is_animated", False):
            raise ValueError("Hãy dùng mục tải sticker động.")
        img = ImageOps.exif_transpose(opened).convert("RGBA")
    if isinstance(crop_box, (tuple, list)) and len(crop_box) == 4:
        try:
            x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in crop_box]
            if x1 > x0 + 0.03 and y1 > y0 + 0.03:
                iw, ih = img.size
                px0, py0 = int(round(x0 * iw)), int(round(y0 * ih))
                px1, py1 = int(round(x1 * iw)), int(round(y1 * ih))
                if (px1 - px0) >= 32 and (py1 - py0) >= 32:
                    img = img.crop((px0, py0, px1, py1))
        except (TypeError, ValueError):
            pass
    # Downscale safely AFTER cropping so 48MP group shots preserve crisp detail per person and stay fast/RAM-safe
    if max(img.size) > 2400 or (img.width * img.height) > 6_000_000:
        scale_pre = min(2400.0 / max(1, max(img.size)), (6_000_000.0 / max(1, img.width * img.height)) ** 0.5, 1.0)
        if scale_pre < 0.999:
            img = img.resize(
                (max(1, int(round(img.width * scale_pre))), max(1, int(round(img.height * scale_pre)))),
                Image.Resampling.LANCZOS,
            )
    img, background = bg.cutout(img, background_mode)
    background.update(quality=quality, max_dim=cap_dim)

    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)

    pad = b_px + 14
    inner_cap = max(64, cap_dim - pad * 2)
    w, h = img.size
    scale = min(inner_cap / max(1, w), inner_cap / max(1, h), 1.0)
    if scale < 1.0:
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    cw, ch = img.width + pad * 2, img.height + pad * 2
    padded = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    padded.paste(img, (pad, pad))

    arr = np.array(padded)
    alpha = arr[:, :, 3]

    kernel_sz = b_px * 2 + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_sz, kernel_sz))
    dilated = cv2.dilate(alpha, kernel, iterations=1)
    # Soften jagged cutout edges cleanly while keeping opaque core intact
    blurred_outline = cv2.GaussianBlur(dilated, (5, 5), 0)
    border_alpha = np.maximum(dilated, blurred_outline)

    shadow_shift = max(3, b_px // 3)
    shadow_alpha = np.zeros_like(border_alpha, dtype=np.uint8)
    if ch > shadow_shift and cw > shadow_shift:
        shadow_alpha[shadow_shift:, shadow_shift:] = border_alpha[: ch - shadow_shift, : cw - shadow_shift]
    shadow_alpha = (cv2.GaussianBlur(shadow_alpha, (9, 9), 0).astype(np.float32) * 0.36).astype(np.uint8)

    shadow_rgba = np.zeros((ch, cw, 4), dtype=np.uint8)
    shadow_rgba[:, :, 3] = shadow_alpha

    white_rgba = np.full((ch, cw, 4), 255, dtype=np.uint8)
    white_rgba[:, :, 3] = border_alpha

    canvas = Image.alpha_composite(Image.fromarray(shadow_rgba, "RGBA"), Image.fromarray(white_rgba, "RGBA"))
    canvas = Image.alpha_composite(canvas, padded)

    stem = _slug_stem(Path(filename_hint or "sticker").stem)
    out_name = f"{stem}_{int(time.time() * 1000) % 100000000}.png"
    out_path = _resolve_custom_sticker_path(out_name, stickers_dir=out_dir)
    with io.BytesIO() as output:
        canvas.save(output, format="PNG", optimize=True)
        _publish_sticker(out_path, output.getvalue())

    saved_effect = "wiggle"
    eff_clean = str(effect or "").strip()
    if eff_clean in VALID_STICKER_EFFECT_IDS:
        try:
            saved_effect = set_sticker_effect(out_name, eff_clean, stickers_dir=out_dir)
        except Exception:
            saved_effect = "wiggle"

    return {
        "id": f"custom:{out_name}",
        "filename": out_name,
        "kind": "diecut",
        "effect": saved_effect,
        "url": f"/assets/stickers/{out_name}",
        "render_video_url": "",
        "width": canvas.width,
        "height": canvas.height,
        "background": background,
    }


def _effects_file_for_dir(stickers_dir: Path | None = None) -> Path:
    base = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    return base / EFFECTS_META_FILENAME


def load_sticker_effects(stickers_dir: Path | None = None) -> dict[str, str]:
    fp = _effects_file_for_dir(stickers_dir)
    if not fp.is_file():
        return {}
    try:
        raw = json.loads(fp.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    clean: dict[str, str] = {}
    for k, v in raw.items():
        name = str(k or "").strip()
        eff = str(v or "").strip()
        if name and eff in VALID_STICKER_EFFECT_IDS:
            clean[name] = eff
    return clean


def get_sticker_effect(filename: str, stickers_dir: Path | None = None) -> str:
    name = str(filename or "").strip()
    if not name:
        return "wiggle"
    return load_sticker_effects(stickers_dir).get(name, "wiggle")


_sticker_metadata_lock = RLock()


def _serialize_sticker_metadata(func):
    @wraps(func)
    def locked(*args, **kwargs):
        with _sticker_metadata_lock:
            return func(*args, **kwargs)
    return locked


def _publish_sticker(path, data):
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        scratch = Path(handle.name)
    try:
        scratch.write_bytes(data)
        with _sticker_metadata_lock:
            if path.exists():
                raise FileExistsError(path)
            scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


@_serialize_sticker_metadata
def set_sticker_effect(filename: str, effect: str, stickers_dir: Path | None = None) -> str:
    target = _resolve_custom_sticker_path(filename, stickers_dir=stickers_dir)
    if target.name == EFFECTS_META_FILENAME or not target.is_file():
        raise ValueError(f"Không tìm thấy sticker `{filename}`.")
    eff = str(effect or "wiggle").strip()
    if eff not in VALID_STICKER_EFFECT_IDS:
        raise ValueError(f"Hiệu ứng `{eff}` không hợp lệ.")
    eff_map = load_sticker_effects(stickers_dir)
    if eff == "wiggle":
        eff_map.pop(target.name, None)
    else:
        eff_map[target.name] = eff
    fp = _effects_file_for_dir(stickers_dir)
    fp.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=fp.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        pending.write_text(json.dumps(eff_map, ensure_ascii=False, indent=2), encoding="utf-8")
        pending.replace(fp)
    finally:
        pending.unlink(missing_ok=True)
    return eff


def save_animated_sticker(
    src_bytes: bytes,
    filename_hint: str = "sticker.json",
    *,
    stickers_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate and store a user-uploaded animated sticker (.json Lottie or animated .webp/.gif)."""
    if not src_bytes:
        raise ValueError("Tệp sticker tải lên đang rỗng.")
    out_dir = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    out_dir.mkdir(parents=True, exist_ok=True)

    raw_path = Path(str(filename_hint or "sticker.json"))
    ext = raw_path.suffix.lower()
    if ext not in {".json", ".webp", ".gif"}:
        raise ValueError("Chỉ hỗ trợ tệp sticker động .json (Lottie), .webp hoặc .gif.")

    stem = _slug_stem(raw_path.stem)
    ts_part = int(time.time() * 1000) % 100000000
    out_name = f"{stem}_{ts_part}{ext}"
    out_path = _resolve_custom_sticker_path(out_name, stickers_dir=out_dir)

    if ext == ".json":
        try:
            parsed = json.loads(src_bytes.decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Tệp JSON không hợp lệ: {exc}") from exc
        if not isinstance(parsed, dict) or sum(k in parsed for k in ("v", "fr", "layers", "op")) < 2:
            raise ValueError("Tệp JSON không đúng cấu trúc Lottie (thiếu v/fr/layers/op).")
        _publish_sticker(out_path, src_bytes)
        return {
            "id": f"custom:{out_name}",
            "filename": out_name,
            "kind": "lottie",
            "url": f"/assets/stickers/{out_name}",
            "render_video_url": "",
        }

    # Animated WebP or GIF
    try:
        with Image.open(io.BytesIO(src_bytes)) as opened:
            opened.verify()
        with Image.open(io.BytesIO(src_bytes)) as opened:
            n_frames = int(getattr(opened, "n_frames", 1) or 1)
            width, height = opened.size
    except Exception as exc:
        raise ValueError(f"Tệp ảnh động không hợp lệ: {exc}") from exc

    _publish_sticker(out_path, src_bytes)
    render_video_url = ""
    if n_frames > 1:
        webm_name = f"{out_path.stem}.webm"
        webm_path = _resolve_custom_sticker_path(webm_name, stickers_dir=out_dir)
        if _convert_animated_image_to_webm(out_path, webm_path):
            render_video_url = f"/assets/stickers/{webm_name}"

    return {
        "id": f"custom:{out_name}",
        "filename": out_name,
        "kind": "animated",
        "url": f"/assets/stickers/{out_name}",
        "render_video_url": render_video_url,
        "width": width,
        "height": height,
        "frames": n_frames,
    }


def _reaction_record(path):
    import hashlib
    version = f"{path.name}:{path.stat().st_size}:{path.stat().st_mtime_ns}"
    return path.parent/"_reaction"/(hashlib.sha256(version.encode()).hexdigest()+".json")


def read_reaction(path):
    try:
        return validate_reaction(json.loads(_reaction_record(path).read_text("utf8")))
    except (OSError,ValueError,TypeError):
        return {}


def validate_reaction(data):
    fields = {"character","expression","triggers","avoid","enabled","role","motion"}
    if not isinstance(data,dict) or set(data)-fields or type(data.get("enabled",False)) is not bool:
        raise ValueError("Thông tin sticker không hợp lệ.")
    out = {}
    for key in fields-{"enabled"}:
        value = data.get(key,"")
        if not isinstance(value,str) or len(value)>180:
            raise ValueError("Mô tả tối đa 180 ký tự.")
        out[key] = " ".join(value.split())
    out["enabled"] = data.get("enabled",False)
    if out["role"] not in ("","reaction","meme") or out["motion"] not in ("","peek","pop","slide","tilt","shock","run","snapshot","spin","hide","double"):
        raise ValueError("Kiểu phản ứng không hợp lệ.")
    if out["enabled"] and not any(len(t.strip())>=2 for t in out["triggers"].split(",")):
        raise ValueError("Nhập từ khóa tình huống trước khi bật tự chèn.")
    return out


@_serialize_sticker_metadata
def save_reaction(filename, data):
    from uuid import uuid4
    path = _resolve_custom_sticker_path(filename)
    if (not path.is_file() or path.name!=filename or path.suffix.lower() not in CUSTOM_STICKER_EXTS
            or filename==EFFECTS_META_FILENAME or path.parent != DIR_CUSTOM_STICKERS.resolve()):
        raise ValueError("Không tìm thấy sticker.")
    record = _reaction_record(path)
    if record.parent.resolve()!=record.parent:
        raise ValueError("Thư mục không hợp lệ.")
    record.parent.mkdir(exist_ok=True)
    meta = validate_reaction(data)
    tmp = record.with_suffix("."+uuid4().hex+".tmp")
    tmp.write_text(json.dumps(meta,ensure_ascii=False),encoding="utf8")
    tmp.replace(record)
    return meta


@_serialize_sticker_metadata
def list_custom_stickers(stickers_dir: Path | None = None) -> list[dict[str, Any]]:
    base = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    if not base.is_dir():
        return []
    files = [
        p for p in base.iterdir()
        if p.is_file() and p.name != EFFECTS_META_FILENAME and p.suffix.lower() in CUSTOM_STICKER_EXTS
    ]
    files.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    eff_map = load_sticker_effects(base)
    out: list[dict[str, Any]] = []
    for p in files:
        ext = p.suffix.lower()
        kind = "lottie" if ext == ".json" else ("animated" if ext in {".gif", ".webp"} else "diecut")
        companion_webm = p.with_suffix(".webm")
        render_video_url = (
            f"/assets/stickers/{companion_webm.name}"
            if ext in {".gif", ".webp"} and companion_webm.is_file()
            else ""
        )
        out.append(
            {
                "id": f"custom:{p.name}",
                "reaction": read_reaction(p),
                "filename": p.name,
                "kind": kind,
                "effect": eff_map.get(p.name, "wiggle") if kind == "diecut" else "",
                "url": f"/assets/stickers/{p.name}",
                "render_video_url": render_video_url,
                "size_bytes": p.stat().st_size,
            }
        )
    return out


@_serialize_sticker_metadata
def delete_custom_sticker(filename: str, stickers_dir: Path | None = None) -> bool:
    target = _resolve_custom_sticker_path(filename, stickers_dir=stickers_dir)
    if target.name == EFFECTS_META_FILENAME or not target.exists() or not target.is_file():
        return False
    target.unlink()
    if target.suffix.lower() in {".gif", ".webp"}:
        companion = target.with_suffix(".webm")
        if companion.is_file():
            companion.unlink(missing_ok=True)
    eff_map = load_sticker_effects(stickers_dir)
    if eff_map.pop(target.name, None) is not None:
        fp = _effects_file_for_dir(stickers_dir)
        if fp.parent.is_dir():
            fp.write_text(json.dumps(eff_map, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def list_lottie_stickers(
    lottie_dir: Path | None = None,
    *,
    animated_dir: Path | None = None,
    q: str = "",
    category: str = "",
    hide_skin_tones: bool = False,
    limit: int = 1200,
) -> list[dict[str, Any]]:
    base = Path(lottie_dir or DIR_LOTTIE_STICKERS)
    if not base.is_dir():
        return []
    anim_base = Path(animated_dir or DIR_ANIMATED_STICKERS)
    needle = str(q or "").strip().lower()
    cat_filter = str(category or "").strip().lower()
    if cat_filter in ("", "all"):
        cat_filter = ""
    cap = max(1, min(2500, int(limit or 1200)))
    items: list[dict[str, Any]] = []
    for jf in sorted(base.glob("*.json"), key=lambda p: p.stem):
        stem = jf.stem
        skin = is_skin_tone_variant(stem)
        if hide_skin_tones and skin:
            continue
        emoji = _hex_to_emoji(stem)
        cat = classify_emoji_category(stem, emoji)
        if cat_filter and cat != cat_filter:
            continue
        keywords = _keywords_for_stem(stem, cat)
        if needle and needle not in stem.lower() and needle not in emoji and needle not in keywords:
            continue
        webp_path = anim_base / f"{stem}.webp"
        items.append(
            {
                "id": f"lottie:{stem}",
                "stem": stem,
                "emoji": emoji or "✨",
                "category": cat,
                "is_skin_tone": skin,
                "keywords": keywords,
                "url": f"/assets/lottie_stickers/{jf.name}",
                "preview_webp": f"/assets/animated_stickers/{stem}.webp" if webp_path.is_file() else "",
            }
        )
        if len(items) >= cap:
            break
    return items


def regenerate_lottie_manifest(
    lottie_dir: Path | None = None,
    manifest_path: Path | None = None,
) -> int:
    """Regenerate remotion_studio/src/components/lottieStickerManifest.ts from all .json stems."""
    src_dir = Path(lottie_dir or DIR_LOTTIE_STICKERS)
    dst_file = Path(manifest_path or FILE_LOTTIE_MANIFEST)
    stems = sorted(p.stem for p in src_dir.glob("*.json") if p.is_file()) if src_dir.is_dir() else []
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "// Auto-generated from assets/lottie_stickers/*.json\n"
        f"export const AVAILABLE_LOTTIE_STEMS: ReadonlySet<string> = new Set<string>({json.dumps(stems)});\n"
    )
    dst_file.write_text(content, encoding="utf-8")
    return len(stems)


def _fetch_bytes(url: str, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "TikTokOpenReelAI/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sync_google_noto_stickers(
    lottie_dir: Path | None = None,
    animated_dir: Path | None = None,
    manifest_path: Path | None = None,
    *,
    max_new: int = 80,
    include_skin_tones: bool = False,
) -> dict[str, Any]:
    """Download missing official Google Noto Animated Emojis (.json + 512.webp) and rebuild manifest."""
    lot_dir = Path(lottie_dir or DIR_LOTTIE_STICKERS)
    anim_dir = Path(animated_dir or DIR_ANIMATED_STICKERS)
    lot_dir.mkdir(parents=True, exist_ok=True)
    anim_dir.mkdir(parents=True, exist_ok=True)

    api_url = "https://googlefonts.github.io/noto-emoji-animation/data/api.json"
    raw_catalog = _fetch_bytes(api_url, timeout=15.0)
    catalog = json.loads(raw_catalog.decode("utf-8"))
    icons = catalog.get("icons") if isinstance(catalog, dict) else None
    if not isinstance(icons, list):
        raise RuntimeError("Danh mục Google Noto Emoji Animation trả về dữ liệu không hợp lệ.")

    cap = max(1, min(300, int(max_new or 80)))
    added_stems: list[str] = []
    failed = 0
    existing = {p.stem for p in lot_dir.glob("*.json") if p.is_file()}

    for item in icons:
        if len(added_stems) >= cap:
            break
        if not isinstance(item, dict):
            continue
        code = str(item.get("codepoint") or "").strip().lower().replace("-", "_")
        if not code or not re.fullmatch(r"[0-9a-f_]+", code):
            continue
        if not include_skin_tones and is_skin_tone_variant(code):
            continue
        if code in existing and (anim_dir / f"{code}.webp").is_file():
            continue

        lottie_url = f"https://fonts.gstatic.com/s/e/notoemoji/latest/{code}/lottie.json"
        webp_url = f"https://fonts.gstatic.com/s/e/notoemoji/latest/{code}/512.webp"
        try:
            need_json = code not in existing
            if need_json:
                lot_bytes = _fetch_bytes(lottie_url, timeout=10.0)
                parsed = json.loads(lot_bytes.decode("utf-8"))
                if not isinstance(parsed, dict) or "layers" not in parsed:
                    failed += 1
                    continue
                (lot_dir / f"{code}.json").write_bytes(lot_bytes)
                existing.add(code)

            webp_dst = anim_dir / f"{code}.webp"
            if not webp_dst.is_file():
                try:
                    webp_bytes = _fetch_bytes(webp_url, timeout=10.0)
                    if len(webp_bytes) > 500:
                        webp_dst.write_bytes(webp_bytes)
                except Exception:
                    pass

            if need_json:
                added_stems.append(code)
        except Exception:
            failed += 1

    total_lottie = regenerate_lottie_manifest(lot_dir, manifest_path)
    return {
        "added": len(added_stems),
        "failed": failed,
        "total_lottie": total_lottie,
        "catalog_total": len(icons),
        "added_stems": added_stems,
    }
