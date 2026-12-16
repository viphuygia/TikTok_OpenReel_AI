from __future__ import annotations

import io
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parents[1]
DIR_CUSTOM_STICKERS = ROOT_DIR / "assets" / "stickers"
DIR_LOTTIE_STICKERS = ROOT_DIR / "assets" / "lottie_stickers"
CUSTOM_STICKER_EXTS = {".png", ".webp", ".gif"}


def _slug_stem(raw: str) -> str:
    norm = unicodedata.normalize("NFKD", str(raw or "").strip())
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", ascii_str.lower()).strip("_-")
    return slug[:36] or "sticker"


def _hex_to_emoji(stem: str) -> str:
    chars: list[str] = []
    for part in str(stem or "").split("-"):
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


def create_diecut_sticker(
    src_bytes: bytes,
    filename_hint: str = "sticker.png",
    *,
    stickers_dir: Path | None = None,
    border_px: int = 12,
    max_dim: int = 512,
) -> dict[str, Any]:
    """Build a crisp transparent die-cut PNG sticker with white border and subtle drop shadow."""
    if not src_bytes:
        raise ValueError("Tệp ảnh tải lên đang rỗng.")
    out_dir = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    out_dir.mkdir(parents=True, exist_ok=True)

    b_px = max(4, min(28, int(border_px or 12)))
    cap_dim = max(128, min(1024, int(max_dim or 512)))

    with Image.open(io.BytesIO(src_bytes)) as opened:
        img = opened.convert("RGBA")

    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)

    pad = b_px + 14
    inner_cap = max(64, cap_dim - pad * 2)
    w, h = img.size
    scale = min(inner_cap / max(1, w), inner_cap / max(1, h), 1.0)
    if scale < 1.0 or max(w, h) < 160:
        target_scale = min(inner_cap / max(1, w), inner_cap / max(1, h)) if max(w, h) < 160 else scale
        new_w = max(16, int(round(w * target_scale)))
        new_h = max(16, int(round(h * target_scale)))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    cw, ch = img.width + pad * 2, img.height + pad * 2
    padded = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    padded.paste(img, (pad, pad), img)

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
    canvas.save(str(out_path), format="PNG", optimize=True)

    return {
        "id": f"custom:{out_name}",
        "filename": out_name,
        "url": f"/assets/stickers/{out_name}",
        "width": canvas.width,
        "height": canvas.height,
    }


def list_custom_stickers(stickers_dir: Path | None = None) -> list[dict[str, Any]]:
    base = Path(stickers_dir or DIR_CUSTOM_STICKERS)
    if not base.is_dir():
        return []
    files = [
        p for p in base.iterdir()
        if p.is_file() and p.suffix.lower() in CUSTOM_STICKER_EXTS
    ]
    files.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    return [
        {
            "id": f"custom:{p.name}",
            "filename": p.name,
            "url": f"/assets/stickers/{p.name}",
            "size_bytes": p.stat().st_size,
        }
        for p in files
    ]


def delete_custom_sticker(filename: str, stickers_dir: Path | None = None) -> bool:
    target = _resolve_custom_sticker_path(filename, stickers_dir=stickers_dir)
    if not target.exists() or not target.is_file():
        return False
    target.unlink()
    return True


def list_lottie_stickers(
    lottie_dir: Path | None = None,
    *,
    q: str = "",
    limit: int = 120,
) -> list[dict[str, Any]]:
    base = Path(lottie_dir or DIR_LOTTIE_STICKERS)
    if not base.is_dir():
        return []
    needle = str(q or "").strip().lower()
    cap = max(1, min(500, int(limit or 120)))
    items: list[dict[str, Any]] = []
    for jf in sorted(base.glob("*.json"), key=lambda p: p.stem):
        stem = jf.stem
        emoji = _hex_to_emoji(stem)
        if needle and needle not in stem.lower() and needle not in emoji:
            continue
        items.append(
            {
                "id": f"lottie:{stem}",
                "stem": stem,
                "emoji": emoji or "✨",
                "url": f"/assets/lottie_stickers/{jf.name}",
            }
        )
        if len(items) >= cap:
            break
    return items
