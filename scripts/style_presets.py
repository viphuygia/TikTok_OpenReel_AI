"""Style DNA v2 — Multi-preset reference style library, local metrics & Contact Sheet builder."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parents[1]
DIR_STYLE_PRESETS = ROOT_DIR / "assets" / "style_presets"

VALID_TARGET_FORMATS = ("both", "long_vlog", "short_tiktok")


def _slug_id(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")[:48]
    return slug or f"style_{int(time.time())}"


def _preset_dir(presets_dir: Path | None = None) -> Path:
    return Path(presets_dir) if presets_dir is not None else DIR_STYLE_PRESETS


def _safe_preset_path(preset_id: str, presets_dir: Path | None = None) -> Path:
    clean_id = re.sub(r"[^a-z0-9_-]", "", str(preset_id or "").strip().lower())
    if not clean_id:
        raise ValueError("Mã Style Preset không hợp lệ.")
    base = _preset_dir(presets_dir).resolve()
    target = (base / f"{clean_id}.json").resolve()
    if not target.is_relative_to(base):
        raise ValueError("Đường dẫn Style Preset vượt phạm vi cho phép.")
    return target


def normalize_style_preset(raw: dict[str, Any]) -> dict[str, Any]:
    name = str(raw.get("name") or "Style mẫu mới").strip()[:80]
    pid = re.sub(r"[^a-z0-9_-]", "", str(raw.get("id") or _slug_id(name)).strip().lower())[:56]
    if not pid:
        pid = _slug_id(name)
    fmt = str(raw.get("target_format") or "both").strip().lower()
    if fmt not in VALID_TARGET_FORMATS:
        fmt = "both"

    raw_metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    raw_dna = raw.get("director_dna") if isinstance(raw.get("director_dna"), dict) else {}
    raw_cfg = raw.get("recommended_config") if isinstance(raw.get("recommended_config"), dict) else {}

    accent = str(raw_cfg.get("accent_color") or raw_metrics.get("recommended_accent_color") or "#F59E0B").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = "#F59E0B"

    return {
        "id": pid,
        "name": name,
        "target_format": fmt,
        "source_video": str(raw.get("source_video") or "")[:200],
        "source_url": str(raw.get("source_url") or "")[:400],
        "created_at": str(raw.get("created_at") or time.strftime("%Y-%m-%d %H:%M:%S")),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "metrics": {
            "duration_sec": round(float(raw_metrics.get("duration_sec") or 0.0), 2),
            "width": int(raw_metrics.get("width") or 0),
            "height": int(raw_metrics.get("height") or 0),
            "aspect_ratio": str(raw_metrics.get("aspect_ratio") or "9:16"),
            "cut_count": int(raw_metrics.get("cut_count") or 0),
            "avg_shot_sec": round(float(raw_metrics.get("avg_shot_sec") or 0.0), 2),
            "measured_wps": round(float(raw_metrics.get("measured_wps") or 0.0), 2),
            "recommended_cut_pace": str(raw_metrics.get("recommended_cut_pace") or "linked"),
            "recommended_pacing_preset": str(raw_metrics.get("recommended_pacing_preset") or "auto"),
            "recommended_accent_color": accent,
        },
        "director_dna": {
            "hook_formula": str(raw_dna.get("hook_formula") or "").strip()[:500],
            "narrative_arc": str(raw_dna.get("narrative_arc") or "").strip()[:500],
            "dialogue_tone": str(raw_dna.get("dialogue_tone") or "").strip()[:400],
            "emotion_style": str(raw_dna.get("emotion_style") or "").strip()[:400],
            "visual_rhythm": str(raw_dna.get("visual_rhythm") or "").strip()[:400],
            "cta_style": str(raw_dna.get("cta_style") or "").strip()[:300],
            "prompt_rules": str(raw_dna.get("prompt_rules") or "").strip()[:1000],
        },
        "recommended_config": {
            "content_vibe": str(raw_cfg.get("content_vibe") or "").strip(),
            "cut_pace": str(raw_cfg.get("cut_pace") or raw_metrics.get("recommended_cut_pace") or "linked").strip(),
            "pacing_preset": str(raw_cfg.get("pacing_preset") or raw_metrics.get("recommended_pacing_preset") or "auto").strip(),
            "title_style": str(raw_cfg.get("title_style") or "auto").strip(),
            "subtitle_style": str(raw_cfg.get("subtitle_style") or "auto").strip(),
            "accent_color": accent,
            "sticker_density": str(raw_cfg.get("sticker_density") or "normal").strip(),
            "bgm_mood": str(raw_cfg.get("bgm_mood") or "auto").strip(),
        },
    }


def list_style_presets(presets_dir: Path | None = None) -> list[dict[str, Any]]:
    base = _preset_dir(presets_dir)
    if not base.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(base.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                items.append(normalize_style_preset({**data, "id": data.get("id") or p.stem}))
        except Exception:
            continue
    items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    return items


def load_style_preset(preset_id: str, presets_dir: Path | None = None) -> dict[str, Any] | None:
    if not str(preset_id or "").strip():
        return None
    try:
        fp = _safe_preset_path(preset_id, presets_dir=presets_dir)
    except ValueError:
        return None
    if not fp.is_file():
        return None
    try:
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        return normalize_style_preset({**data, "id": fp.stem}) if isinstance(data, dict) else None
    except Exception:
        return None


def save_style_preset(preset: dict[str, Any], presets_dir: Path | None = None) -> dict[str, Any]:
    clean = normalize_style_preset(preset)
    base = _preset_dir(presets_dir)
    base.mkdir(parents=True, exist_ok=True)
    fp = _safe_preset_path(clean["id"], presets_dir=base)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, fp)
    return clean


def delete_style_preset(preset_id: str, presets_dir: Path | None = None) -> bool:
    try:
        fp = _safe_preset_path(preset_id, presets_dir=presets_dir)
    except ValueError:
        return False
    if not fp.is_file():
        return False
    fp.unlink()
    return True


def format_style_preset_prompt_block(preset_id: str, *, presets_dir: Path | None = None) -> str:
    p = load_style_preset(preset_id, presets_dir=presets_dir)
    if not p:
        return ""
    m = p.get("metrics") or {}
    d = p.get("director_dna") or {}
    lines = [
        f"\n=== STYLE DNA V2 ĐÃ CHỌN: {p['name']} ===",
        f"- Thông số đo thật từ kênh mẫu: ~{m.get('avg_shot_sec') or 0}s/cảnh · {m.get('measured_wps') or 0} từ/giây · Tỷ lệ gốc {m.get('aspect_ratio') or '9:16'}",
    ]
    if d.get("hook_formula"):
        lines.append(f"- Công thức Hook mở đầu: {d['hook_formula']}")
    if d.get("narrative_arc"):
        lines.append(f"- Cấu trúc mạch truyện: {d['narrative_arc']}")
    if d.get("dialogue_tone"):
        lines.append(f"- Văn phong & cách dẫn thoại: {d['dialogue_tone']}")
    if d.get("emotion_style"):
        lines.append(f"- Cách phân cảm xúc & nhấn nhá: {d['emotion_style']}")
    if d.get("visual_rhythm"):
        lines.append(f"- Nhịp hình & điểm cắt: {d['visual_rhythm']}")
    if d.get("cta_style"):
        lines.append(f"- Kiểu chốt / CTA: {d['cta_style']}")
    if d.get("prompt_rules"):
        lines.append(f"- Quy tắc bổ sung: {d['prompt_rules']}")
    return "\n".join(lines) + "\n"


def _sample_dominant_accent_hex(video_path: Path, duration_sec: float) -> str:
    default_hex = "#F59E0B"
    try:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return default_hex
        hue_scores = np.zeros(18, dtype=np.float64)
        hue_rgbs = [[] for _ in range(18)]
        dur = max(1.0, float(duration_sec or 1.0))
        for frac in (0.12, 0.30, 0.50, 0.70, 0.88):
            cap.set(cv2.CAP_PROP_POS_MSEC, dur * frac * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            sat = hsv[:, :, 1].astype(np.float32)
            val = hsv[:, :, 2].astype(np.float32)
            mask = (sat >= 95.0) & (val >= 70.0) & (val <= 245.0)
            if not np.any(mask):
                continue
            h_vals = hsv[:, :, 0][mask]
            s_vals = sat[mask]
            rgb_vals = rgb[mask]
            bins = np.clip((h_vals // 10).astype(np.int32), 0, 17)
            for b in range(18):
                sel = bins == b
                if np.any(sel):
                    hue_scores[b] += float(np.sum(s_vals[sel]))
                    hue_rgbs[b].append(np.mean(rgb_vals[sel], axis=0))
        cap.release()
        best_b = int(np.argmax(hue_scores))
        if hue_scores[best_b] <= 0 or not hue_rgbs[best_b]:
            return default_hex
        mean_rgb = np.mean(np.stack(hue_rgbs[best_b], axis=0), axis=0)
        r, g, b_ch = [max(0, min(255, int(round(c)))) for c in mean_rgb]
        return f"#{r:02X}{g:02X}{b_ch:02X}"
    except Exception:
        return default_hex


def measure_reference_video_metrics(
    video_path: Path,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    transcript_text: str = "",
) -> dict[str, Any]:
    """Measure real cut rhythm (ASL), spoken WPS, aspect ratio, and dominant accent color locally."""
    dur = 0.0
    w, h = 0, 0
    try:
        pr = subprocess.run(
            [
                ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json", str(video_path),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        if pr.returncode == 0 and pr.stdout.strip():
            data = json.loads(pr.stdout)
            streams = data.get("streams") or []
            if streams:
                w = int(streams[0].get("width") or 0)
                h = int(streams[0].get("height") or 0)
            dur = float((data.get("format") or {}).get("duration") or 0.0)
    except Exception:
        pass

    aspect = "9:16" if h > w else "16:9"
    analyzed_dur = min(dur, 180.0) if dur > 0 else 60.0
    cut_count = 0
    try:
        sc = subprocess.run(
            [
                ffmpeg_bin, "-hide_banner", "-t", f"{analyzed_dur:.1f}",
                "-i", str(video_path),
                "-vf", "select='gt(scene,0.28)',showinfo",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
        )
        pts_hits = re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", sc.stderr or "")
        # Debounce rapid flash cuts within 0.35s
        last_t = -10.0
        for raw_t in pts_hits:
            t_val = float(raw_t)
            if t_val - last_t >= 0.35:
                cut_count += 1
                last_t = t_val
    except Exception:
        cut_count = 0

    avg_shot_sec = round(analyzed_dur / max(1, cut_count + 1), 2)
    if avg_shot_sec <= 2.3:
        rec_cut_pace = "fast"
    elif avg_shot_sec >= 4.5:
        rec_cut_pace = "chill"
    else:
        rec_cut_pace = "linked"

    words = len(str(transcript_text or "").split())
    measured_wps = round(words / max(1.0, dur), 2) if (words > 0 and dur > 0) else 0.0
    if measured_wps >= 3.4:
        rec_pacing = "nonstop"
    elif measured_wps >= 2.6:
        rec_pacing = "fast"
    elif 0.1 < measured_wps <= 1.6:
        rec_pacing = "chill"
    else:
        rec_pacing = "auto"

    accent_hex = _sample_dominant_accent_hex(video_path, dur) if video_path.exists() else "#F59E0B"
    return {
        "duration_sec": round(dur, 2),
        "width": w,
        "height": h,
        "aspect_ratio": aspect,
        "cut_count": cut_count,
        "avg_shot_sec": avg_shot_sec,
        "measured_wps": measured_wps,
        "recommended_cut_pace": rec_cut_pace,
        "recommended_pacing_preset": rec_pacing,
        "recommended_accent_color": accent_hex,
    }


def build_style_contact_sheet(
    video_path: Path,
    out_jpg: Path,
    ffmpeg_bin: str,
    duration_sec: float,
    cols: int = 3,
    rows: int = 3,
) -> Path | None:
    """Build a crisp timestamped Contact Sheet JPEG (~1280px wide) for single-call Vision analysis."""
    n = max(1, cols * rows)
    dur = max(1.0, float(duration_sec or 10.0))
    lo = min(0.5, dur * 0.05)
    hi = max(lo + 0.5, dur - min(0.5, dur * 0.05))
    timestamps = [lo + (hi - lo) * (i / max(1, n - 1)) for i in range(n)] if n > 1 else [dur * 0.5]

    tile_w = 420
    tile_h = 260
    tiles: list[Image.Image] = []
    font = ImageFont.load_default()
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        for i, ts in enumerate(timestamps):
            fr_p = td / f"f_{i:02d}.jpg"
            try:
                subprocess.run(
                    [
                        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{ts:.2f}", "-i", str(video_path),
                        "-frames:v", "1", "-vf", f"scale={tile_w}:-2", "-q:v", "4", str(fr_p),
                    ],
                    capture_output=True, timeout=20,
                )
            except Exception:
                pass
            if fr_p.is_file() and fr_p.stat().st_size > 128:
                with Image.open(fr_p) as im:
                    im_rgb = im.convert("RGB")
                    # Fit cleanly inside tile_w x tile_h with dark padding
                    im_rgb.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
                    canvas = Image.new("RGB", (tile_w, tile_h), (12, 14, 20))
                    canvas.paste(im_rgb, ((tile_w - im_rgb.width) // 2, (tile_h - im_rgb.height) // 2))
            else:
                canvas = Image.new("RGB", (tile_w, tile_h), (20, 22, 28))
            draw = ImageDraw.Draw(canvas)
            mm, ss = divmod(int(round(ts)), 60)
            label = f"{mm:02d}:{ss:02d}"
            draw.rectangle([8, 8, 66, 28], fill=(0, 0, 0))
            draw.text((14, 12), label, fill=(245, 220, 120), font=font)
            tiles.append(canvas)

    sheet = Image.new("RGB", (tile_w * cols, tile_h * rows), (8, 9, 13))
    for idx, tile in enumerate(tiles):
        r, c = divmod(idx, cols)
        sheet.paste(tile, (c * tile_w, r * tile_h))
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, format="JPEG", quality=86, optimize=True)
    return out_jpg if out_jpg.is_file() and out_jpg.stat().st_size > 512 else None
