#!/usr/bin/env python3
"""Broadcast-Quality Long-Form Vlog Engine (>90s to 20m) — Hybrid Remotion Overlays + 4K FFmpeg Master."""

from __future__ import annotations

import asyncio
import base64
from bisect import bisect_left
import copy
from difflib import SequenceMatcher
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
import wave

import numpy as np
import vlog_cuts
from narration_coverage import (
    auto_duck_background, detect_foreground_audio, foreground_phrases, narration_windows,
    flexible_budget, flexible_target, flexible_status, flexible_quiet_voice, measure_flexible_overlay,
    quiet_untranscribed_speech, schedule_dense, voice_rates,
)
import soundfile as sf

import style_dna as _sd
import voice_engine as _ve
import gpu_runtime
from narration_coverage import DENSE_TARGET, free_windows, is_empty_commentary, measure_narration, original_speech_windows
from narration_alignment import place_visually_anchored_turns
from source_audio import treatment_filters, required_filters, filter_intel
from prepare_clips import find_binary, probe_duration

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIR_REMOTION = PROJECT_ROOT / "remotion_studio"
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

DUO_COLOR_PALETTES: dict[str, tuple[str, str]] = {
    "amber_coral": ("#F59E0B", "#FB7185"),
    "gold_cyan": ("#FACC15", "#38BDF8"),
    "orange_teal": ("#F97316", "#14B8A6"),
    "rose_mint": ("#FB7185", "#34D399"),
    "emerald_gold": ("#22C55E", "#FACC15"),
    "violet_cyan": ("#A855F7", "#22D3EE"),
}

VIBE_DUO_PALETTES: dict[str, tuple[str, str]] = {
    "vlog_genz": ("#FACC15", "#38BDF8"),
    "travel_vlog": ("#F59E0B", "#38BDF8"),
    "outdoor_picnic": ("#22C55E", "#FACC15"),
    "food_cafe": ("#FB923C", "#F43F5E"),
    "daily_story": ("#FB7185", "#FACC15"),
    "creative_internet": ("#E879F9", "#38BDF8"),
    "couple_podcast": ("#F59E0B", "#FB7185"),
    "couple_debate": ("#EF4444", "#3B82F6"),
    "rpg_quest": ("#A855F7", "#22D3EE"),
    "movie_recap": ("#DC2626", "#FACC15"),
    "docu_natgeo": ("#EAB308", "#38BDF8"),
    "retro_nostalgia": ("#F59E0B", "#FB7185"),
    "detective_mystery": ("#EAB308", "#94A3B8"),
    "field_report": ("#F59E0B", "#22D3EE"),
    "cinematic_deep": ("#E2E8F0", "#94A3B8"),
    "pov_comedy": ("#F97316", "#22D3EE"),
}


def resolve_duo_color_palette(
    color_palette: str = "auto",
    content_vibe: str = "",
    fallback_primary: str = "#F59E0B",
    rotate: bool = False,
) -> tuple[str, str]:
    """Return harmonized (primary_hex, secondary_hex) Duo-Tone colors for the selected palette or Vibe."""
    cp = str(color_palette or "auto").strip().lower()
    if cp in DUO_COLOR_PALETTES:
        return DUO_COLOR_PALETTES[cp]
    vb = str(content_vibe or "").strip().lower()
    if rotate:
        calm_vibes = ("cinematic_deep", "retro_nostalgia", "docu_natgeo", "outdoor_picnic", "couple_podcast")
        pool_keys = (
            ("amber_coral", "rose_mint", "emerald_gold", "orange_teal")
            if vb in calm_vibes
            else tuple(DUO_COLOR_PALETTES.keys())
        )
        return DUO_COLOR_PALETTES[pool_keys[time.time_ns() % len(pool_keys)]]
    if vb in VIBE_DUO_PALETTES:
        return VIBE_DUO_PALETTES[vb]
    fb = str(fallback_primary or "#F59E0B").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", fb):
        fb = "#F59E0B"
    return (fb, "#38BDF8")

FALLBACK_VLOG_POOL: dict[str, list[str]] = {
    "opening": [
        "Mở đầu đoạn phim là toàn cảnh công việc và sự chuẩn bị của mọi người ngay từ những phút đầu tiên.",
        "Tất cả cùng bắt tay vào sắp xếp lại từng hạng mục để mọi thứ diễn ra suôn sẻ và đúng tiến độ.",
        "Những khung hình đầu tiên ghi lại trọn vẹn không khí tất bật nhưng rất hào hứng của cả nhà.",
        "Mọi người đều tập trung kiểm tra lại hiện trạng trước khi bước vào phần việc chính hôm nay.",
    ],
    "journey": [
        "Từng bước thực hiện được nối tiếp nhịp nhàng, mỗi người một tay nên tiến độ trôi chảy hơn hẳn.",
        "Quan sát kỹ từng góc quay có thể thấy rõ sự thay đổi dần qua từng công đoạn thực tế.",
        "Dù có nhiều chi tiết nhỏ cần xử lý, không khí chung vẫn giữ được sự thoải mái và gắn kết.",
        "Những khoảnh khắc trao đổi ngắn giữa các thành viên giúp mọi thứ ăn ý và gọn gàng hơn.",
    ],
    "discovery": [
        "Điểm đáng chú ý ở chặng này là các chi tiết bắt đầu hiện lên rõ nét hơn qua từng góc máy cận.",
        "Nhìn tổng thể từ góc rộng sang góc cận giúp người xem dễ hình dung quy mô thực tế của buổi làm việc.",
        "Từng khâu được kiểm tra lại cẩn thận để đảm bảo độ chắc chắn và thẩm mỹ lâu dài.",
        "Đây là lúc mọi thứ chuyển biến rõ rệt nhất so với trạng thái ban đầu.",
    ],
    "activity": [
        "Cả nhà phối hợp ăn ý ở từng công đoạn chính, vừa làm vừa chia sẻ kinh nghiệm thực tế.",
        "Từng phần việc nhỏ được hoàn thiện nối tiếp nhau, nhìn thành quả hiện rõ từng chút một.",
        "Những cảnh quay tự nhiên không dàn dựng luôn mang lại cảm giác chân thật và gần gũi nhất.",
        "Không khí làm việc chung tuy bận rộn nhưng đầy tiếng cười và sự sẻ chia giữa mọi người.",
    ],
    "relaxation": [
        "Sau khi hoàn thành phần việc chính, mọi người dành ít phút nghỉ ngơi và ngắm lại thành quả vừa làm.",
        "Những khoảng lặng ngắn giúp cân bằng lại nhịp độ trước khi bước vào khâu hoàn thiện cuối cùng.",
        "Nhìn lại từng chi tiết đã xong xuôi khiến ai cũng thấy xứng đáng với công sức bỏ ra.",
        "Sự gọn gàng và chỉn chu hiện rõ trong từng khung hình cuối buổi.",
    ],
    "golden_hour": [
        "Ánh sáng cuối ngày dịu lại làm nổi bật toàn bộ không gian sau khi các hạng mục dần hoàn thiện.",
        "Những góc quay tổng kết ghi lại trọn vẹn sự khác biệt rõ rệt từ đầu tới cuối.",
        "Từng chi tiết nhỏ đều đã vào đúng vị trí, tạo nên cảm giác trọn vẹn và ấm áp.",
    ],
    "closing": [
        "Khép lại một ngày làm việc và trải nghiệm đáng nhớ cùng những thước phim chân thực nhất.",
        "Cảm ơn bạn đã theo dõi trọn vẹn câu chuyện từ đầu tới cuối video hôm nay.",
        "Nếu thấy thích không khí chân thực này, đừng quên lưu lại và hẹn gặp bạn ở video tiếp theo nhé.",
    ],
}


def _natural_sort_key(name: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", name)]


def _parse_iso_to_ts(raw_dt: str) -> tuple[float, str]:
    from datetime import datetime

    s = str(raw_dt or "").strip()
    if not s:
        return 0.0, ""
    try:
        norm = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(norm)
        ts = dt.timestamp()
        local_dt = dt.astimezone() if dt.tzinfo else dt
        return round(ts, 3), local_dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        m = re.search(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})", s)
        if m:
            try:
                dt2 = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S")
                return round(dt2.timestamp(), 3), f"{m.group(1)} {m.group(2)}"
            except Exception:
                pass
    return 0.0, s[:19]


def _probe_video_meta(ffprobe_bin: str, video_path: Path) -> dict[str, Any]:
    st = video_path.stat()
    meta: dict[str, Any] = {
        "duration_sec": 5.0,
        "width": 1920,
        "height": 1080,
        "codec": "",
        "fps": 0.0,
        "recorded_ts": 0.0,
        "recorded_display": "",
        "device_model": "",
        "encoder": "",
        "size_mb": round(st.st_size / (1024 * 1024), 2),
        "mtime": int(st.st_mtime),
    }
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,codec_name,r_frame_rate,avg_frame_rate:stream_tags=creation_time,rotate:stream_side_data=rotation:format=duration,format_name:format_tags=creation_time,com.apple.quicktime.creationdate,com.apple.quicktime.model,com.apple.quicktime.make,encoder,major_brand",
                "-of",
                "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout:
            parsed = json.loads(res.stdout)
            streams = parsed.get("streams") or []
            s_tags: dict[str, Any] = {}
            if streams:
                st0 = streams[0]
                meta["width"] = int(st0.get("width") or 1920)
                meta["height"] = int(st0.get("height") or 1080)
                meta["codec"] = str(st0.get("codec_name") or "").upper()
                s_tags = st0.get("tags") or {}
                rotation = next((row["rotation"] for row in st0.get("side_data_list", []) if "rotation" in row),
                                s_tags.get("rotate", 0))
                try:
                    meta["rotation"] = int(float(rotation)) % 360
                except (ValueError, TypeError, OverflowError):
                    meta["rotation"] = 0
                fps_raw = str(st0.get("avg_frame_rate") or st0.get("r_frame_rate") or "").strip()
                if "/" in fps_raw:
                    num, den = fps_raw.split("/", 1)
                    if float(den or 0) > 0:
                        meta["fps"] = round(float(num) / float(den), 1)
            fmt = parsed.get("format") or {}
            dur = float(fmt.get("duration") or 0.0)
            if dur > 0:
                meta["duration_sec"] = round(dur, 2)
            tags = fmt.get("tags") or {}
            raw_rec = (
                tags.get("com.apple.quicktime.creationdate")
                or tags.get("creation_time")
                or s_tags.get("creation_time")
                or ""
            )
            rec_ts, rec_disp = _parse_iso_to_ts(str(raw_rec))
            meta["recorded_ts"] = rec_ts
            meta["recorded_display"] = rec_disp
            mk = str(tags.get("com.apple.quicktime.make") or "").strip()
            md = str(tags.get("com.apple.quicktime.model") or "").strip()
            meta["device_model"] = f"{mk} {md}".strip() if (mk and md and mk.lower() not in md.lower()) else (md or mk)
            meta["encoder"] = str(tags.get("encoder") or tags.get("major_brand") or "").strip()
            return meta
    except Exception:
        pass
    try:
        meta["duration_sec"] = max(0.5, round(float(probe_duration(ffprobe_bin, video_path)), 2))
    except Exception:
        pass
    return meta


def _display_orientation(width, height, rotation):
    if rotation is None:
        return "unknown"
    if rotation in (90, 270):
        width, height = height, width
    return "portrait" if height > width else "landscape" if width > height else "square"


def collect_ordered_raw_clips(
    raw_dir: Path,
    ordered_names: list[str] | None = None,
    *, include_orientation: bool = False,
) -> list[dict[str, Any]]:
    """Collect raw video files in strict chronological / user-specified order with resolution metadata."""
    if not raw_dir.exists():
        return []
    ffprobe_bin = find_binary("ffprobe")
    all_files: dict[str, Path] = {}
    raw_candidates = [
        p for p in raw_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in MEDIA_VIDEO_EXTS
    ]
    raw_candidates.sort(
        key=lambda x: (int(x.stat().st_mtime), _natural_sort_key(x.relative_to(raw_dir).as_posix()))
    )
    for p in raw_candidates:
        rel = p.relative_to(raw_dir).as_posix()
        all_files[rel] = p

    ordered_rels: list[str] = []
    if ordered_names:
        for nm in ordered_names:
            clean_nm = str(nm or "").strip().replace("\\", "/")
            if clean_nm in all_files and clean_nm not in ordered_rels:
                ordered_rels.append(clean_nm)
    for rel in all_files:
        if rel not in ordered_rels:
            ordered_rels.append(rel)

    cache_path = raw_dir.parent / "04_workspace" / "raw_meta_cache.json"
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        try:
            loaded_c = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded_c, dict):
                cache = loaded_c
        except Exception:
            cache = {}

    cache_dirty = False
    out: list[dict[str, Any]] = []
    for idx, rel in enumerate(ordered_rels, start=1):
        p = all_files[rel]
        st = p.stat()
        c_key = f"{rel}|{st.st_size}|{int(st.st_mtime)}"
        info = cache.get(c_key)
        if not isinstance(info, dict) or (include_orientation and "rotation" not in info):
            info = _probe_video_meta(ffprobe_bin, p)
            cache[c_key] = info
            cache_dirty = True
        w = int(info.get("width") or 1920)
        h = int(info.get("height") or 1080)
        out.append(
            {
                "order": idx,
                "rel_path": rel,
                "abs_path": str(p),
                "name": p.name,
                "duration_sec": max(0.5, float(info.get("duration_sec") or 5.0)),
                "width": w,
                "height": h,
                **({"orientation": _display_orientation(w, h, info.get("rotation"))} if include_orientation else {}),
                "is_4k": max(w, h) >= 3000,
                "codec": str(info.get("codec") or ""),
                "fps": float(info.get("fps") or 0.0),
                "size_bytes": int(st.st_size),
                "size_mb": float(info.get("size_mb") or round(st.st_size / (1024 * 1024), 2)),
                "recorded_ts": float(info.get("recorded_ts") or 0.0),
                "recorded_display": str(info.get("recorded_display") or ""),
                "device_model": str(info.get("device_model") or ""),
                "encoder": str(info.get("encoder") or ""),
                "mtime": int(st.st_mtime),
            }
        )
    if cache_dirty:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return out


def _fast_file_signature(path: Path, chunk_size: int = 65536) -> str:
    """Compute a fast content signature (size + SHA1 of head/mid/tail chunks) for exact duplicate checks."""
    import hashlib

    st = path.stat()
    size = int(st.st_size)
    h = hashlib.sha1()
    h.update(f"{size}:".encode("ascii"))
    with path.open("rb") as fh:
        if size <= chunk_size * 3:
            h.update(fh.read())
        else:
            h.update(fh.read(chunk_size))
            fh.seek(max(0, (size // 2) - (chunk_size // 2)))
            h.update(fh.read(chunk_size))
            fh.seek(max(0, size - chunk_size))
            h.update(fh.read(chunk_size))
    return f"{size}:{h.hexdigest()[:20]}"


def find_duplicate_raw_clips(clips: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect exact byte duplicates and near-duplicates (same original recording timestamp + duration)."""
    if not clips:
        return {"groups": [], "by_rel": {}, "duplicate_count": 0}

    def _keep_rank(c: dict[str, Any]) -> tuple[int, int, int, int]:
        area = int(c.get("width") or 0) * int(c.get("height") or 0)
        sz = int(c.get("size_bytes") or 0)
        has_rec = 1 if float(c.get("recorded_ts") or 0.0) > 0 else 0
        order_neg = -int(c.get("order") or 999999)
        return (area, sz, has_rec, order_neg)

    groups: list[dict[str, Any]] = []
    assigned_rels: set[str] = set()

    # Pass 1: Exact duplicates (same size_bytes + fast head/mid/tail SHA1)
    by_size: dict[int, list[dict[str, Any]]] = {}
    for c in clips:
        sb = int(c.get("size_bytes") or 0)
        if sb <= 0:
            p_str = str(c.get("abs_path") or "")
            if p_str and Path(p_str).is_file():
                sb = int(Path(p_str).stat().st_size)
                c["size_bytes"] = sb
        if sb > 0:
            by_size.setdefault(sb, []).append(c)

    for sb, candidates in by_size.items():
        if len(candidates) < 2:
            continue
        by_sig: dict[str, list[dict[str, Any]]] = {}
        for c in candidates:
            p = Path(str(c.get("abs_path") or ""))
            if not p.is_file():
                continue
            try:
                sig = _fast_file_signature(p)
            except Exception:
                continue
            by_sig.setdefault(sig, []).append(c)
        for sig, items in by_sig.items():
            if len(items) < 2:
                continue
            keep = max(items, key=_keep_rank)
            gid = f"dup_{len(groups) + 1}"
            groups.append(
                {
                    "group_id": gid,
                    "kind": "exact",
                    "label": "Trùng 100% file (giống từng byte)",
                    "keep_rel": str(keep.get("rel_path") or ""),
                    "items": [str(x.get("rel_path") or "") for x in items],
                }
            )
            for x in items:
                assigned_rels.add(str(x.get("rel_path") or ""))

    # Pass 2: Near-duplicates via embedded recording timestamp + duration
    rec_buckets: dict[int, list[dict[str, Any]]] = {}
    for c in clips:
        rel = str(c.get("rel_path") or "")
        if rel in assigned_rels:
            continue
        rts = float(c.get("recorded_ts") or 0.0)
        if rts > 0:
            rec_buckets.setdefault(int(round(rts)), []).append(c)

    for _, items in rec_buckets.items():
        if len(items) < 2:
            continue
        used = [False] * len(items)
        for i in range(len(items)):
            if used[i]:
                continue
            cluster = [items[i]]
            used[i] = True
            d_i = float(items[i].get("duration_sec") or 0.0)
            for j in range(i + 1, len(items)):
                if used[j]:
                    continue
                d_j = float(items[j].get("duration_sec") or 0.0)
                if abs(d_i - d_j) <= 0.35:
                    cluster.append(items[j])
                    used[j] = True
            if len(cluster) >= 2:
                keep = max(cluster, key=_keep_rank)
                gid = f"dup_{len(groups) + 1}"
                groups.append(
                    {
                        "group_id": gid,
                        "kind": "recorded_meta",
                        "label": f"Trùng cảnh quay gốc ({keep.get('recorded_display') or 'cùng giờ quay'})",
                        "keep_rel": str(keep.get("rel_path") or ""),
                        "items": [str(x.get("rel_path") or "") for x in cluster],
                    }
                )

    by_rel: dict[str, dict[str, Any]] = {}
    dup_count = 0
    for g in groups:
        keep_rel = g["keep_rel"]
        for rel in g["items"]:
            is_del = rel != keep_rel
            if is_del:
                dup_count += 1
            by_rel[rel] = {
                "group_id": g["group_id"],
                "kind": g["kind"],
                "label": g["label"],
                "keep_rel": keep_rel,
                "is_recommended_delete": is_del,
            }
    return {"groups": groups, "by_rel": by_rel, "duplicate_count": dup_count}


def resolve_target_resolution(
    ordered_clips: list[dict[str, Any]],
    aspect_ratio: str = "16:9",
    quality_preset: str = "auto_source",
) -> tuple[int, int, str]:
    """Choose 4K / 2K / 1080p / 480p output resolution matching source quality or explicit preset."""
    qp = (quality_preset or "auto_source").strip().lower()
    is_landscape = aspect_ratio == "16:9"
    max_src_dim = max([max(int(c.get("width") or 0), int(c.get("height") or 0)) for c in ordered_clips] or [1920])

    if qp == "auto_source":
        if max_src_dim >= 3000:
            qp = "4k"
        elif max_src_dim >= 2200:
            qp = "2k"
        else:
            qp = "1080p"

    if qp in ("360p_draft", "360p"):
        return (640, 360, "360p Siêu Nháp") if is_landscape else (360, 640, "360p Siêu Nháp")
    if qp == "480p":
        return (854, 480, "480p Nháp") if is_landscape else (480, 854, "480p Nháp")
    if qp == "4k":
        return (3840, 2160, "4K UHD") if is_landscape else (2160, 3840, "4K UHD")
    if qp == "2k":
        return (2560, 1440, "2K QHD") if is_landscape else (1440, 2560, "2K QHD")
    return (1920, 1080, "Full HD 1080p") if is_landscape else (1080, 1920, "Full HD 1080p")


VIBE_EDITING_PROFILES: dict[str, dict[str, Any]] = {
    "detective_mystery": {
        "shot_sec": 3.1,
        "sentence_pause_sec": 0.30,
        "voice_rate_offset": "+4%",
        "word_multiplier": 1.80,
        "blocks_per_chap": 4,
        "tight_pacing": True,
        "max_block_gap_sec": 1.5,
        "lead_gap_cap_sec": 0.8,
        "tail_reserve_ratio": 0.08,
        "sfx_theme": "detective",
        "rec_hud": True,
        "bgm_drop_on_twist": True,
        "color_preset": "cinema_contrast",
        "title_style": "detective_noir",
        "subtitle_style": "cinema_box",
        "accent_color": "#EF4444",
        "force_vfx": True,
        "motion_zoom": True,
        "vignette": True,
        "chapter_sfx": True,
    },
    "field_report": {
        "shot_sec": 3.3,
        "sentence_pause_sec": 0.32,
        "voice_rate_offset": "+4%",
        "word_multiplier": 1.70,
        "blocks_per_chap": 4,
        "tight_pacing": True,
        "max_block_gap_sec": 1.4,
        "lead_gap_cap_sec": 0.8,
        "tail_reserve_ratio": 0.08,
        "sfx_theme": "field_report",
        "rec_hud": True,
        "bgm_drop_on_twist": False,
        "color_preset": "cinema_contrast",
        "title_style": "detective_noir",
        "subtitle_style": "highlight_bold",
        "accent_color": "#F59E0B",
        "force_vfx": True,
        "motion_zoom": True,
        "vignette": True,
        "chapter_sfx": True,
    },
    "pov_comedy": {
        "shot_sec": 2.9,
        "sentence_pause_sec": 0.28,
        "voice_rate_offset": "+3%",
        "word_multiplier": 2.15,
        "blocks_per_chap": 5,
        "tight_pacing": True,
        "max_block_gap_sec": 0.85,
        "lead_gap_cap_sec": 0.55,
        "tail_reserve_ratio": 0.04,
        "sfx_theme": "comedy",
        "punch_zoom_on_sfx": True,
        "bgm_drop_on_twist": True,
        "color_preset": "fresh_cool",
        "title_style": "comic_pop",
        "subtitle_style": "highlight_bold",
        "accent_color": "#FACC15",
        "force_vfx": True,
        "motion_zoom": True,
        "vignette": False,
        "chapter_sfx": True,
    },
    "creative_internet": {
        "shot_sec": 3.2,
        "sentence_pause_sec": 0.30,
        "voice_rate_offset": "+6%",
        "word_multiplier": 1.70,
        "blocks_per_chap": 4,
        "tight_pacing": True,
        "max_block_gap_sec": 1.4,
        "lead_gap_cap_sec": 0.8,
        "tail_reserve_ratio": 0.08,
        "sfx_theme": "comedy",
        "punch_zoom_on_sfx": True,
        "color_preset": "fresh_cool",
        "title_style": "comic_pop",
        "subtitle_style": "highlight_bold",
        "accent_color": "#E879F9",
        "force_vfx": True,
        "motion_zoom": True,
        "vignette": False,
        "chapter_sfx": True,
    },
    "cinematic_deep": {
        "shot_sec": 6.4,
        "sentence_pause_sec": 0.95,
        "voice_rate_offset": "-4%",
        "word_multiplier": 0.95,
        "ambient_swell": True,
        "film_grain": True,
        "sfx_theme": "cinematic",
        "color_preset": "soft_film",
        "title_style": "cinema_letterbox",
        "subtitle_style": "cinema_box",
        "accent_color": "#A78BFA",
        "force_vfx": True,
    },
    "outdoor_picnic": {
        "shot_sec": 5.8,
        "sentence_pause_sec": 0.80,
        "voice_rate_offset": "",
        "word_multiplier": 1.05,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "warm_sunset",
        "title_style": "campfire_warm",
        "subtitle_style": "warm_vlog_gold",
        "accent_color": "#F59E0B",
        "force_vfx": True,
        "chapter_sfx": True,
    },
    "travel_vlog": {
        "shot_sec": 4.8,
        "sentence_pause_sec": 0.62,
        "voice_rate_offset": "+2%",
        "word_multiplier": 1.18,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "warm_sunset",
        "title_style": "cinematic_glass",
        "subtitle_style": "aesthetic_clean",
        "accent_color": "#F59E0B",
        "force_vfx": True,
        "chapter_sfx": True,
    },
    "vlog_genz": {
        "shot_sec": 3.6,
        "sentence_pause_sec": 0.40,
        "voice_rate_offset": "+5%",
        "word_multiplier": 1.40,
        "blocks_per_chap": 4,
        "tight_pacing": True,
        "max_block_gap_sec": 1.3,
        "lead_gap_cap_sec": 0.75,
        "tail_reserve_ratio": 0.06,
        "sfx_theme": "comedy",
        "punch_zoom_on_sfx": True,
        "color_preset": "fresh_cool",
        "title_style": "adventure_bold",
        "subtitle_style": "mint_nature",
        "accent_color": "#FACC15",
        "force_vfx": True,
        "motion_zoom": True,
        "chapter_sfx": True,
    },
    "food_cafe": {
        "shot_sec": 5.0,
        "sentence_pause_sec": 0.65,
        "voice_rate_offset": "+1%",
        "word_multiplier": 1.12,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "warm_sunset",
        "title_style": "pastel_soft",
        "subtitle_style": "warm_vlog_gold",
        "accent_color": "#FB7185",
        "force_vfx": True,
        "chapter_sfx": True,
    },
    "daily_story": {
        "shot_sec": 5.8,
        "sentence_pause_sec": 0.78,
        "voice_rate_offset": "",
        "word_multiplier": 1.04,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "natural",
        "title_style": "editorial_minimal",
        "subtitle_style": "editorial_clean",
        "accent_color": "#34D399",
        "force_vfx": True,
    },
    "couple_podcast": {
        "shot_sec": 5.0,
        "sentence_pause_sec": 0.45,
        "voice_rate_offset": "+0%",
        "word_multiplier": 1.45,
        "blocks_per_chap": 5,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "soft_film",
        "title_style": "editorial_minimal",
        "subtitle_style": "editorial_clean",
        "accent_color": "#F59E0B",
        "force_vfx": True,
        "chapter_sfx": True,
    },
    "couple_debate": {
        "shot_sec": 3.3,
        "sentence_pause_sec": 0.24,
        "voice_rate_offset": "+5%",
        "word_multiplier": 1.90,
        "blocks_per_chap": 5,
        "tight_pacing": True,
        "max_block_gap_sec": 1.0,
        "lead_gap_cap_sec": 0.6,
        "tail_reserve_ratio": 0.05,
        "sfx_theme": "comedy",
        "punch_zoom_on_sfx": True,
        "bgm_drop_on_twist": True,
        "color_preset": "fresh_cool",
        "title_style": "comic_pop",
        "subtitle_style": "highlight_bold",
        "accent_color": "#F97316",
        "force_vfx": True,
        "motion_zoom": True,
        "chapter_sfx": True,
    },
    "rpg_quest": {
        "shot_sec": 3.2,
        "sentence_pause_sec": 0.28,
        "voice_rate_offset": "+5%",
        "word_multiplier": 1.75,
        "blocks_per_chap": 5,
        "tight_pacing": True,
        "max_block_gap_sec": 1.2,
        "lead_gap_cap_sec": 0.7,
        "tail_reserve_ratio": 0.06,
        "sfx_theme": "comedy",
        "punch_zoom_on_sfx": True,
        "bgm_drop_on_twist": True,
        "color_preset": "cinema_contrast",
        "title_style": "adventure_bold",
        "subtitle_style": "highlight_bold",
        "accent_color": "#A855F7",
        "force_vfx": True,
        "motion_zoom": True,
        "chapter_sfx": True,
    },
    "movie_recap": {
        "shot_sec": 2.8,
        "sentence_pause_sec": 0.22,
        "voice_rate_offset": "+7%",
        "word_multiplier": 2.20,
        "blocks_per_chap": 6,
        "tight_pacing": True,
        "max_block_gap_sec": 0.75,
        "lead_gap_cap_sec": 0.45,
        "tail_reserve_ratio": 0.04,
        "sfx_theme": "detective",
        "bgm_drop_on_twist": True,
        "color_preset": "cinema_contrast",
        "title_style": "detective_noir",
        "subtitle_style": "cinema_box",
        "accent_color": "#EF4444",
        "force_vfx": True,
        "motion_zoom": True,
        "vignette": True,
        "chapter_sfx": True,
    },
    "docu_natgeo": {
        "shot_sec": 4.8,
        "sentence_pause_sec": 0.58,
        "voice_rate_offset": "-2%",
        "word_multiplier": 1.35,
        "blocks_per_chap": 4,
        "ambient_swell": True,
        "sfx_theme": "cinematic",
        "color_preset": "cinema_contrast",
        "title_style": "cinema_letterbox",
        "subtitle_style": "cinema_box",
        "accent_color": "#EAB308",
        "force_vfx": True,
        "vignette": True,
        "chapter_sfx": True,
    },
    "retro_nostalgia": {
        "shot_sec": 6.0,
        "sentence_pause_sec": 0.88,
        "voice_rate_offset": "-3%",
        "word_multiplier": 1.0,
        "ambient_swell": True,
        "film_grain": True,
        "grain_strength": 9,
        "vignette": True,
        "sfx_theme": "cinematic",
        "color_preset": "vintage_film",
        "title_style": "campfire_warm",
        "subtitle_style": "warm_vlog_gold",
        "accent_color": "#F59E0B",
        "force_vfx": True,
    },
}


def _detect_clip_audio_pauses_and_speech(
    clip_path: Path,
    ffmpeg_bin: str,
    clip_dur: float = 0.0,
) -> tuple[list[float], list[tuple[float, float]]]:
    """Detect silence pause midpoints and active speech intervals using FFmpeg silencedetect."""
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-hide_banner",
                "-nostats",
                "-i",
                str(clip_path),
                "-vn",
                "-af",
                "silencedetect=n=-30dB:d=0.28",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=25,
        )
    except Exception:
        return [], []

    stderr = proc.stderr or ""
    if "Audio:" not in stderr:
        return [], []

    pauses: list[float] = []
    speech_intervals: list[tuple[float, float]] = []
    cur_sil_start: float | None = None
    prev_sil_end = 0.0
    re_start = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
    re_end = re.compile(r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)")

    for line in stderr.splitlines():
        m_st = re_start.search(line)
        if m_st:
            s_st = float(m_st.group(1))
            if s_st - prev_sil_end >= 0.55:
                speech_intervals.append((round(prev_sil_end, 3), round(s_st, 3)))
            cur_sil_start = s_st
            continue
        m_en = re_end.search(line)
        if m_en:
            s_en = float(m_en.group(1))
            if cur_sil_start is not None:
                pauses.append(round((cur_sil_start + s_en) / 2.0, 3))
                cur_sil_start = None
            prev_sil_end = s_en

    if cur_sil_start is not None and clip_dur > cur_sil_start + 0.1:
        pauses.append(round((cur_sil_start + clip_dur) / 2.0, 3))
    elif cur_sil_start is None and clip_dur > prev_sil_end + 0.55:
        speech_intervals.append((round(prev_sil_end, 3), round(clip_dur, 3)))

    return pauses, speech_intervals


def _pick_best_visual_start(clip_path: Path, slot_start: float, slot_end: float, dur_s: float) -> float:
    """Quickly score 3 candidate offsets with OpenCV (sharpness + exposure) to avoid blurry/dark starts."""
    default_st = slot_start + max(0.0, ((slot_end - slot_start) - dur_s) * 0.35)
    span_free = (slot_end - slot_start) - dur_s
    if span_free < 1.2 or not clip_path.exists():
        return default_st
    try:
        import cv2  # type: ignore
    except Exception:
        return default_st

    cands = [
        slot_start + span_free * 0.15,
        slot_start + span_free * 0.50,
        slot_start + span_free * 0.85,
    ]
    best_st = default_st
    best_score = -1.0
    cap = None
    try:
        cap = cv2.VideoCapture(str(clip_path))
        if not cap.isOpened():
            return default_st
        for cst in cands:
            probe_t = max(0.0, cst + min(dur_s * 0.4, 1.5))
            cap.set(cv2.CAP_PROP_POS_MSEC, probe_t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            h, w = frame.shape[:2]
            if w > 240:
                scale = 240.0 / float(w)
                frame = cv2.resize(frame, (240, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            mean_b = float(gray.mean())
            if mean_b < 32.0:
                exp_f = 0.25
            elif mean_b > 235.0:
                exp_f = 0.45
            else:
                exp_f = 1.0 - min(0.35, abs(mean_b - 128.0) / 280.0)
            score = sharp * exp_f
            if score > best_score:
                best_score = score
                best_st = cst
    except Exception:
        return default_st
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
    return best_st


def _snap_segments_to_speech_pauses(segments: list[dict[str, Any]], ffmpeg_bin: str) -> None:
    """Snap segment end boundaries to nearby audio pauses and annotate has_speech."""
    if not segments:
        return
    from concurrent.futures import ThreadPoolExecutor

    unique_clips: dict[str, tuple[Path, float]] = {}
    for seg in segments:
        ap = str(seg.get("abs_path") or "").strip()
        if not ap or ap in unique_clips:
            continue
        p = Path(ap)
        if p.exists() and p.is_file():
            unique_clips[ap] = (p, float(seg.get("clip_duration_sec") or seg.get("end") or 0.0))

    audio_map: dict[str, tuple[list[float], list[tuple[float, float]]]] = {}
    if unique_clips:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {
                ap: pool.submit(_detect_clip_audio_pauses_and_speech, cp, ffmpeg_bin, cdur)
                for ap, (cp, cdur) in unique_clips.items()
            }
            for ap, fut in futs.items():
                try:
                    audio_map[ap] = fut.result(timeout=30)
                except Exception:
                    audio_map[ap] = ([], [])

    n_segs = len(segments)
    for i, seg in enumerate(segments):
        ap = str(seg.get("abs_path") or "").strip()
        pauses, speech_intervals = audio_map.get(ap, ([], []))
        st = float(seg.get("start") or 0.0)
        en = float(seg.get("end") or st)
        clip_dur = float(seg.get("clip_duration_sec") or 0.0)
        upper_bound = clip_dur if clip_dur > st else (en + 1.8)

        new_en = en
        if pauses:
            cands = [p for p in pauses if (en - 1.2) <= p <= min(upper_bound, en + 1.8) and (p - st) >= 1.6]
            if cands:
                fwd = [p for p in cands if p >= en - 0.5]
                pick_pool = fwd if fwd else cands
                new_en = min(pick_pool, key=lambda p: abs(p - en))

        if i + 1 < n_segs:
            nxt = segments[i + 1]
            if str(nxt.get("abs_path") or "").strip() == ap:
                nxt_st = float(nxt.get("start") or 0.0)
                if nxt_st > st and new_en > nxt_st and (nxt_st - st) >= 1.6:
                    new_en = nxt_st

        new_en = max(st + 1.5, min(upper_bound, new_en))
        seg_dur = max(0.1, new_en - st)
        seg["end"] = round(new_en, 2)
        seg["duration"] = round(seg_dur, 2)

        ov_total = 0.0
        has_long_speech = False
        for sp_st, sp_en in speech_intervals:
            ov = min(new_en, sp_en) - max(st, sp_st)
            if ov > 0.0:
                ov_total += ov
                if ov >= 0.8:
                    has_long_speech = True
        if speech_intervals:
            seg["next_audio_sec"] = min((max(en, a) for a, b in speech_intervals if b > en), default=clip_dur)
        seg["has_speech"] = bool(has_long_speech and ov_total >= 0.35 * seg_dur)


PACING_PRESET_OVERRIDES: dict[str, dict[str, Any]] = {
    "auto": {},
    "chill": {
        "shot_sec": 6.0,
        "sentence_pause_sec": 0.90,
        "voice_rate_offset": "-4%",
        "word_multiplier": 1.0,
        "blocks_per_chap": 2,
        "tight_pacing": False,
        "pacing_preset": "chill",
    },
    "balanced": {
        "shot_sec": 3.4,
        "sentence_pause_sec": 0.42,
        "voice_rate_offset": "+2%",
        "word_multiplier": 1.45,
        "blocks_per_chap": 4,
        "tight_pacing": False,
        "max_block_gap_sec": 1.65,
        "lead_gap_cap_sec": 0.90,
        "tail_reserve_ratio": 0.06,
        "pacing_preset": "balanced",
    },
    "fast": {
        "shot_sec": 2.8,
        "sentence_pause_sec": 0.32,
        "voice_rate_offset": "+2%",
        "word_multiplier": 1.85,
        "blocks_per_chap": 5,
        "tight_pacing": True,
        "max_block_gap_sec": 0.70,
        "lead_gap_cap_sec": 0.45,
        "tail_reserve_ratio": 0.03,
        "pacing_preset": "fast",
    },
    "turbo": {
        "shot_sec": 2.1,
        "sentence_pause_sec": 0.28,
        "voice_rate_offset": "+3%",
        "word_multiplier": 2.05,
        "blocks_per_chap": 5,
        "tight_pacing": True,
        "max_block_gap_sec": 0.30,
        "lead_gap_cap_sec": 0.25,
        "tail_reserve_ratio": 0.01,
        "pacing_preset": "turbo",
    },
    "nonstop": {
        "shot_sec": 1.9,
        "sentence_pause_sec": 0.12,
        "voice_rate_offset": "+4%",
        "word_multiplier": 4.45,
        "blocks_per_chap": 15,
        "tight_pacing": True,
        "max_block_gap_sec": 0.20,
        "lead_gap_cap_sec": 0.18,
        "tail_reserve_ratio": 0.01,
        "pacing_preset": "nonstop",
    },
}

# Curated Lottie JSON stems verified on disk AND in remotion_studio/src/components/lottieStickerManifest.ts
# (Confetti 1f389 intentionally excluded per user preference.)
CURATED_LOTTIE_STICKERS: dict[str, str] = {
    # Emotion & meme reactions
    "laugh_cry": "1f602", "rofl": "1f923", "mind_blown": "1f92f", "skull_dead": "1f480",
    "shocked": "1f631", "clap": "1f44f", "heart_eyes": "1f60d", "angry": "1f621",
    "sweat_smile": "1f605", "shush": "1f92b", "thinking": "1f914", "star_struck": "1f929",
    "melting": "1fae0", "cry_loud": "1f62d", "cool": "1f60e", "clown": "1f921",
    "eyes": "1f440", "see_no_evil": "1f648", "gasp": "1f62e", "partying_face": "1f973",
    "wink_tongue": "1f61c", "steam_nose": "1f624", "face_hand_mouth": "1f92d", "eye_roll": "1f644",
    "woozy": "1f974", "sleeping": "1f634", "dizzy": "1f635", "vomit": "1f92e",
    "hot_face": "1f975", "cold_face": "1f976", "zany": "1f92a", "kiss_heart": "1f618",
    "pleading": "1f97a", "unamused": "1f612", "smirk": "1f60f", "raised_brow": "1f928",
    "flushed": "1f633", "smiling_tear": "1f972", "upside_down": "1f643", "halo": "1f607",
    "grin": "1f601", "beam": "1f604", "wink": "1f609", "blush": "1f60a",
    "yum": "1f60b", "relieved": "1f60c", "neutral": "1f610", "expressionless": "1f611",
    "downcast": "1f613", "pensive": "1f614", "confused": "1f615", "sad_cry": "1f622",
    "fearful": "1f628", "devil_smile": "1f608", "devil_angry": "1f47f",
    # Action, highlight & gestures
    "fire": "1f525", "boom": "1f4a5", "sparkles": "2728", "hundred": "1f4af",
    "crown": "1f451", "trophy": "1f3c6", "target": "1f3af", "bulb": "1f4a1",
    "money": "1f911", "money_wings": "1f4b8", "gem": "1f48e", "rocket": "1f680",
    "dizzy_star": "1f4ab", "zap": "26a1", "bell": "1f514", "thumbs_up": "1f44d",
    "thumbs_down": "1f44e", "flex": "1f4aa", "point_right": "1f449", "point_up": "1f446",
    "wave": "1f44b", "ok_hand": "1f44c", "punch": "1f44a", "footprints": "1f463",
    "droplet": "1f4a7",
    # Party, food & romance
    "cake": "1f382", "gift": "1f381", "ticket": "1f39f", "heart": "2764_fe0f",
    "broken_heart": "1f494", "sparkling_heart": "1f496", "two_hearts": "1f495",
    "heart_ribbon": "1f49d", "kiss_mark": "1f48b", "love_letter": "1f48c",
    "grape": "1f347", "watermelon": "1f349", "strawberry": "1f353", "cherry": "1f352",
    "pineapple": "1f34d", "apple": "1f34e",
    # Travel, nature & weather
    "rainbow": "1f308", "ocean_wave": "1f30a", "glow_star": "1f31f", "sun_face": "1f31e",
    "moon_face": "1f31d", "tulip": "1f337", "cherry_blossom": "1f338", "four_leaf": "1f340",
    "leaf_wind": "1f343",
    # Fun characters / meme vibes
    "ghost": "1f47b", "alien": "1f47d", "robot": "1f916", "game_alien": "1f47e", "ogre": "1f479",
}

LOTTIE_GROUPS: dict[str, tuple[str, ...]] = {
    "comedy_meme": (
        "laugh_cry", "rofl", "mind_blown", "skull_dead", "shocked", "clown", "eyes",
        "see_no_evil", "gasp", "face_hand_mouth", "eye_roll", "woozy", "dizzy", "zany",
        "raised_brow", "smirk", "unamused", "flushed", "upside_down", "steam_nose",
        "sweat_smile", "vomit", "hot_face", "cold_face", "fire", "boom", "hundred", "money_wings",
    ),
    "party_social": (
        "partying_face", "clap", "fire", "sparkles", "crown", "trophy", "cake", "gift",
        "ticket", "star_struck", "wink_tongue", "cool", "thumbs_up", "flex", "wave",
        "ok_hand", "rocket", "zap", "bell", "gem", "kiss_heart", "heart_eyes",
    ),
    "food_taste": (
        "yum", "heart_eyes", "star_struck", "fire", "sparkles", "hundred", "thumbs_up",
        "ok_hand", "cake", "grape", "watermelon", "strawberry", "cherry", "pineapple",
        "apple", "money", "money_wings", "droplet", "smiling_tear", "hot_face", "cold_face",
    ),
    "travel_nature": (
        "rainbow", "ocean_wave", "glow_star", "sun_face", "moon_face", "tulip",
        "cherry_blossom", "four_leaf", "leaf_wind", "sparkles", "rocket", "footprints",
        "target", "bulb", "relieved", "blush", "grin", "beam", "cool", "wave",
    ),
    "mystery_drama": (
        "eyes", "shush", "thinking", "raised_brow", "shocked", "gasp", "fearful",
        "mind_blown", "skull_dead", "devil_smile", "devil_angry", "ghost", "alien",
        "robot", "game_alien", "ogre", "bulb", "target", "point_right", "point_up",
        "zap", "boom", "droplet", "neutral", "expressionless", "confused",
    ),
    "warm_emotion": (
        "heart", "sparkling_heart", "two_hearts", "heart_ribbon", "broken_heart",
        "kiss_heart", "kiss_mark", "love_letter", "smiling_tear", "pleading", "relieved",
        "blush", "halo", "glow_star", "sparkles", "rainbow", "tulip", "cherry_blossom",
        "four_leaf", "pensive", "sad_cry", "downcast", "cry_loud",
    ),
}

VIBE_LOTTIE_GROUPS: dict[str, tuple[str, ...]] = {
    "pov_comedy": ("comedy_meme", "party_social"),
    "vlog_genz": ("comedy_meme", "party_social"),
    "creative_internet": ("comedy_meme", "mystery_drama"),
    "detective_mystery": ("mystery_drama", "comedy_meme"),
    "field_report": ("mystery_drama", "travel_nature"),
    "movie_recap": ("mystery_drama", "warm_emotion"),
    "rpg_quest": ("mystery_drama", "party_social"),
    "travel_vlog": ("travel_nature", "party_social"),
    "outdoor_picnic": ("travel_nature", "food_taste"),
    "food_cafe": ("food_taste", "warm_emotion"),
    "daily_story": ("warm_emotion", "comedy_meme"),
    "couple_podcast": ("warm_emotion", "party_social"),
    "couple_debate": ("comedy_meme", "warm_emotion"),
    "cinematic_deep": ("warm_emotion", "travel_nature"),
    "retro_nostalgia": ("warm_emotion", "travel_nature"),
    "docu_natgeo": ("travel_nature", "mystery_drama"),
}

VIBE_BGM_POOLS: dict[str, tuple[str, ...]] = {
    "pov_comedy": ("bgm_tiktok_dance_bounce.wav", "bgm_funky_groove.wav", "bgm_happy_ukulele.wav", "bgm_upbeat_tiktok.wav", "bgm_tiktok_electro_pop.wav"),
    "vlog_genz": ("bgm_tiktok_electro_pop.wav", "bgm_kpop_sparkle.wav", "bgm_tiktok_future_bass.wav", "bgm_tiktok_dance_bounce.wav", "bgm_tropical_house.wav", "bgm_upbeat_default.wav"),
    "creative_internet": ("bgm_tiktok_retro_synth.wav", "bgm_cyber_pulse.wav", "bgm_tiktok_mega_deal.wav", "bgm_funky_groove.wav"),
    "detective_mystery": ("bgm_deep_focus.wav", "bgm_cyber_pulse.wav", "bgm_cinematic_rise.wav", "bgm_tech_minimal.wav"),
    "field_report": ("bgm_tech_minimal.wav", "bgm_deep_focus.wav", "bgm_cinematic_rise.wav", "bgm_trap_hype.wav"),
    "movie_recap": ("bgm_cinematic_rise.wav", "bgm_trap_hype.wav", "bgm_deep_focus.wav", "bgm_ambient_starry_night.wav"),
    "rpg_quest": ("bgm_trap_hype.wav", "bgm_tiktok_future_bass.wav", "bgm_flash_sale.wav", "bgm_cyber_pulse.wav"),
    "travel_vlog": ("bgm_travel_coastal_drive.wav", "bgm_travel_golden_horizon.wav", "bgm_travel_island_breeze.wav", "bgm_travel_mountain_pass.wav", "bgm_travel_train_window.wav", "bgm_tropical_house.wav"),
    "outdoor_picnic": ("bgm_vlog_weekend_picnic.wav", "bgm_vlog_campfire_guitar.wav", "bgm_vlog_forest_breeze.wav", "bgm_vlog_morning_mist.wav", "bgm_vlog_sunset_acoustic.wav"),
    "food_cafe": ("bgm_bossa_cafe.wav", "bgm_lofi_coffee_corner.wav", "bgm_lifestyle_kitchen_vibe.wav", "bgm_jazz_evening_lounge.wav", "bgm_lifestyle_skincare_silk.wav"),
    "daily_story": ("bgm_vlog_sunset_acoustic.wav", "bgm_lifestyle_clean_morning.wav", "bgm_acoustic_warm.wav", "bgm_lofi_vinyl_sunday.wav"),
    "couple_podcast": ("bgm_jazz_evening_lounge.wav", "bgm_lofi_late_night.wav", "bgm_piano_midnight_letters.wav", "bgm_bossa_cafe.wav", "bgm_lifestyle_skincare_silk.wav"),
    "couple_debate": ("bgm_funky_groove.wav", "bgm_lifestyle_fashion_walk.wav", "bgm_upbeat_default.wav", "bgm_lifestyle_unbox_clean.wav"),
    "cinematic_deep": ("bgm_piano_rainy_window.wav", "bgm_piano_soft_sunrise.wav", "bgm_ambient_warm_horizon.wav", "bgm_luxury_piano.wav"),
    "retro_nostalgia": ("bgm_lofi_vinyl_sunday.wav", "bgm_lofi_study_clouds.wav", "bgm_chill_lofi.wav", "bgm_piano_midnight_letters.wav"),
    "docu_natgeo": ("bgm_ambient_warm_horizon.wav", "bgm_ambient_starry_night.wav", "bgm_cinematic_rise.wav", "bgm_acoustic_warm.wav"),
}

VIBE_SFX_PROFILES: dict[str, dict[str, Any]] = {
    "pov_comedy": {"cycle": ("boing", "record_scratch", "vine_boom", "rimshot", "sad_trombone", "bruh_drop", "gasp_pop", "tape_rewind", "cricket", "bubble_pop", "pop"), "max_gain": 0.42, "calm": False},
    "vlog_genz": {"cycle": ("whoosh_impact", "pop", "bubble_pop", "boing", "gasp_pop", "tape_rewind", "sparkle_chime", "ding"), "max_gain": 0.36, "calm": False},
    "creative_internet": {"cycle": ("record_scratch", "vine_boom", "bruh_drop", "rimshot", "notification", "pop", "typewriter_tick", "ding"), "max_gain": 0.28, "calm": False},
    "detective_mystery": {"cycle": ("suspense_sting", "whoosh_impact", "heartbeat_low", "clock_tick", "dramatic_boom", "riser_short"), "max_gain": 0.26, "calm": False},
    "field_report": {"cycle": ("typewriter_tick", "notification", "clock_tick", "dramatic_boom", "swoosh_soft", "snap_finger"), "max_gain": 0.25, "calm": False},
    "movie_recap": {"cycle": ("whoosh_impact", "dramatic_boom", "tape_rewind", "riser_short", "bass_drop_soft", "suspense_sting"), "max_gain": 0.27, "calm": False},
    "rpg_quest": {"cycle": ("coin_clink", "cash_register", "sparkle_chime", "dramatic_boom", "ding", "pop"), "max_gain": 0.28, "calm": False},
    "travel_vlog": {"cycle": ("whoosh", "swoosh_soft", "camera_shutter", "sparkle_chime", "pop"), "max_gain": 0.24, "calm": False},
    "outdoor_picnic": {"cycle": ("swoosh_soft", "camera_shutter", "pop", "sparkle_chime", "ding"), "max_gain": 0.22, "calm": False},
    "food_cafe": {"cycle": ("pop", "bubble_pop", "camera_shutter", "sparkle_chime", "ding"), "max_gain": 0.22, "calm": False},
    "daily_story": {"cycle": ("swoosh_soft", "camera_shutter", "bubble_pop", "pop"), "max_gain": 0.20, "calm": False},
    "couple_podcast": {"cycle": ("bubble_pop", "swoosh_soft", "pop", "ding"), "max_gain": 0.20, "calm": False},
    "couple_debate": {"cycle": ("record_scratch", "whoosh_impact", "cash_register", "sad_trombone", "rimshot", "ding", "boing", "vine_boom", "snap_finger"), "max_gain": 0.36, "calm": False},
    "cinematic_deep": {"cycle": ("swoosh_soft", "camera_shutter"), "max_gain": 0.18, "calm": True},
    "retro_nostalgia": {"cycle": ("camera_shutter", "swoosh_soft"), "max_gain": 0.18, "calm": True},
    "docu_natgeo": {"cycle": ("swoosh_soft", "typewriter_tick"), "max_gain": 0.18, "calm": True},
}

PHOTO_CARD_SFX: dict[str, str] = {
    "polaroid": "camera_shutter",
    "film": "camera_shutter",
    "pip": "pop",
    "tabloid_cover": "notification",
    "wanted_card": "snap_finger",
    "character_card": "sparkle_chime",
    "ig_story": "bubble_pop",
    "ticket_pass": "camera_shutter",
    "magazine_quote": "sparkle_chime",
    "dual_collage": "camera_shutter",
}

PHOTO_CARD_FRAMES: tuple[str, ...] = (
    "polaroid",
    "pip",
    "film",
    "tabloid_cover",
    "character_card",
    "wanted_card",
    "ig_story",
    "ticket_pass",
    "magazine_quote",
    "dual_collage",
)


def get_photo_aspect(img_path: Path | None) -> float:
    """Return oriented width/height ratio for a photo card image (0.0 if unreadable)."""
    if not img_path or not Path(img_path).is_file():
        return 0.0
    try:
        from PIL import Image, ImageOps
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            if w > 0 and h > 0:
                return round(float(w) / float(h), 4)
    except Exception:
        return 0.0
    return 0.0


VIBE_VISUAL_SIGNATURES: dict[str, dict[str, Any]] = {
    "pov_comedy": {"suppress_pop_text": False, "max_dir_stickers": 28, "max_bgm_drops": 3, "intro_pool": ("tabloid_stamp", "kinetic_slam", "kinetic_grid_meme"), "duo_palette": ("#F97316", "#22D3EE"), "photo_frame_pool": ("ig_story", "character_card", "wanted_card", "dual_collage", "ticket_pass")},
    "vlog_genz": {"suppress_pop_text": False, "max_dir_stickers": 28, "max_bgm_drops": 3, "intro_pool": ("kinetic_slam", "magazine_photo", "kinetic_grid_meme"), "duo_palette": ("#A855F7", "#22D3EE"), "photo_frame_pool": ("ig_story", "dual_collage", "ticket_pass", "character_card", "magazine_quote")},
    "couple_debate": {"suppress_pop_text": False, "max_dir_stickers": 28, "max_bgm_drops": 3, "intro_pool": ("tabloid_stamp",), "duo_palette": ("#EF4444", "#3B82F6"), "photo_frame_pool": ("tabloid_cover", "wanted_card", "dual_collage", "ig_story", "character_card")},
    "creative_internet": {"suppress_pop_text": False, "max_dir_stickers": 28, "max_bgm_drops": 3, "intro_pool": ("kinetic_slam", "tabloid_stamp", "kinetic_grid_meme"), "duo_palette": ("#E879F9", "#38BDF8"), "photo_frame_pool": ("ig_story", "tabloid_cover", "dual_collage", "character_card", "ticket_pass")},
    "movie_recap": {"suppress_pop_text": False, "max_dir_stickers": 22, "max_bgm_drops": 3, "intro_pool": ("kinetic_slam", "tabloid_stamp"), "duo_palette": ("#DC2626", "#FACC15"), "photo_frame_pool": ("tabloid_cover", "magazine_quote", "dual_collage", "ticket_pass")},
    "rpg_quest": {"suppress_pop_text": False, "max_dir_stickers": 22, "max_bgm_drops": 3, "intro_pool": ("kinetic_slam",), "duo_palette": ("#A855F7", "#22D3EE"), "photo_frame_pool": ("character_card", "wanted_card", "ticket_pass", "dual_collage")},
    "detective_mystery": {"suppress_pop_text": False, "max_dir_stickers": 18, "max_bgm_drops": 3, "intro_pool": ("tabloid_stamp",), "duo_palette": ("#EAB308", "#94A3B8"), "photo_frame_pool": ("wanted_card", "tabloid_cover", "polaroid", "magazine_quote")},
    "field_report": {"suppress_pop_text": False, "max_dir_stickers": 16, "max_bgm_drops": 3, "intro_pool": ("tabloid_stamp", "kinetic_slam"), "duo_palette": ("#F59E0B", "#22D3EE"), "photo_frame_pool": ("tabloid_cover", "ticket_pass", "magazine_quote", "polaroid")},
    "travel_vlog": {"suppress_pop_text": False, "max_dir_stickers": 14, "max_bgm_drops": 2, "intro_pool": ("magazine_photo", "kinetic_slam"), "duo_palette": ("#0EA5E9", "#FACC15"), "photo_frame_pool": ("ticket_pass", "ig_story", "magazine_quote", "polaroid")},
    "food_cafe": {"suppress_pop_text": False, "max_dir_stickers": 14, "max_bgm_drops": 2, "intro_pool": ("magazine_photo", "kinetic_slam"), "duo_palette": ("#FB923C", "#F43F5E"), "photo_frame_pool": ("ig_story", "polaroid", "magazine_quote", "ticket_pass")},
    "outdoor_picnic": {"suppress_pop_text": False, "max_dir_stickers": 12, "max_bgm_drops": 1, "intro_pool": ("magazine_photo", "classic"), "duo_palette": ("#10B981", "#FACC15"), "photo_frame_pool": ("polaroid", "ticket_pass", "magazine_quote", "film")},
    "daily_story": {"suppress_pop_text": False, "max_dir_stickers": 12, "max_bgm_drops": 1, "intro_pool": ("magazine_photo", "classic"), "duo_palette": ("#FB7185", "#FACC15"), "photo_frame_pool": ("polaroid", "magazine_quote", "ig_story", "film")},
    "couple_podcast": {"suppress_pop_text": True, "max_dir_stickers": 8, "max_bgm_drops": 1, "intro_pool": ("classic",), "duo_palette": ("#F59E0B", "#FB7185"), "photo_frame_pool": ("magazine_quote", "polaroid", "ig_story", "dual_collage")},
    "docu_natgeo": {"suppress_pop_text": False, "max_dir_stickers": 8, "max_bgm_drops": 0, "intro_pool": ("classic",), "duo_palette": ("#EAB308", "#38BDF8"), "photo_frame_pool": ("magazine_quote", "film", "polaroid", "ticket_pass")},
    "cinematic_deep": {"suppress_pop_text": True, "max_dir_stickers": 3, "max_bgm_drops": 0, "intro_pool": ("classic",), "duo_palette": ("#E2E8F0", "#94A3B8"), "photo_frame_pool": ("magazine_quote", "film", "polaroid")},
    "retro_nostalgia": {"suppress_pop_text": True, "max_dir_stickers": 3, "max_bgm_drops": 0, "intro_pool": ("classic",), "duo_palette": ("#F59E0B", "#FB7185"), "photo_frame_pool": ("film", "polaroid", "magazine_quote")},
}

VIBE_STAKES_TRACKERS: dict[str, tuple[str, str, tuple[tuple[str, int], ...]]] = {
    "pov_comedy": ("ĐỘ BẤT ỔN", "🔥", (("25%", 25), ("72%", 72), ("100%!", 100))),
    "vlog_genz": ("ĐỘ HYPE", "⚡", (("30%", 30), ("75%", 75), ("MAX!", 100))),
    "couple_debate": ("TỈ SỐ PHE", "⚖️", (("1 - 0", 35), ("1 - 1", 65), ("CHỐT!", 100))),
    "creative_internet": ("ĐỘ XOẮN", "🌀", (("LV.1", 30), ("LV.2", 68), ("BOSS!", 100))),
    "detective_mystery": ("MANH MỐI", "🕵️", (("1 / 3", 33), ("2 / 3", 67), ("PHÁ ÁN!", 100))),
    "movie_recap": ("KỊCH TÍNH", "🎬", (("MỞ MÀN", 28), ("CAO TRÀO", 72), ("CÚ LẬT!", 100))),
    "rpg_quest": ("QUEST", "🎮", (("ẢI 1", 33), ("ẢI 2", 66), ("CLEAR!", 100))),
    "field_report": ("TIẾN ĐỘ", "📡", (("BẢN TIN 1", 30), ("CẬP NHẬT", 68), ("KẾT LUẬN", 100))),
    "travel_vlog": ("HÀNH TRÌNH", "✈️", (("CHẶNG 1", 33), ("CHẶNG 2", 67), ("ĐÍCH!", 100))),
    "food_cafe": ("CHẤM ĐIỂM", "🍜", (("7.5/10", 60), ("8.5/10", 80), ("9.5/10!", 95))),
    "outdoor_picnic": ("CHILL METER", "🏕️", (("40%", 40), ("75%", 75), ("100%", 100))),
    "daily_story": ("NHỊP NGÀY", "☀️", (("SÁNG", 30), ("CHIỀU", 65), ("ĐÊM", 100))),
}

_VALID_STICKER_MOTIONS: tuple[str, ...] = (
    "bounce_pop", "stamp_slam", "drop_bounce", "orbit_peek", "double_combo", "float_drift", "flip_reveal",
)

# 100% verified stems present in assets/lottie_stickers/
_VLOG_LOTTIE_KW_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("cười", "hài", "mắc cười", "bể kèo", "lầy"), "1f602", "laugh_cry"),
    (("cà khịa", "khó đỡ", "chết cười", "troll"), "1f923", "rofl"),
    (("rén", "sốc", "hoảng", "hết cứu", "toang", "chạy ngay"), "1f631", "shocked"),
    (("ủa", "khoan", "nghi", "lạ", "kỳ vậy"), "1f914", "thinking"),
    (("soi", "nhìn kìa", "để ý", "thấy chưa", "bí mật"), "1f440", "eyes"),
    (("bất ngờ", "không ngờ", "quay xe", "nổ não"), "1f92f", "mind_blown"),
    (("đỉnh", "xuất sắc", "cháy", "nóng", "quá đã"), "1f525", "fire"),
    (("tiền", "tính kỹ", "đắt", "chi phí", "giá"), "1f4b8", "money_wings"),
    (("xỉu", "mệt", "hết pin", "khó thở", "bó tay"), "1f480", "skull_dead"),
    (("tiệc", "quẩy", "uống", "ly", "rượu", "thật hay thách"), "1f973", "partying_face"),
    (("bánh kem", "bánh ngọt", "sinh nhật", "thổi nến", "cắt bánh"), "1f382", "cake"),
    (("món ngon", "đồ ăn", "bàn tiệc", "nhậu", "gà rán", "ăn sáng"), "1f60b", "yum"),
    (("thương", "ấm", "nhớ", "dễ thương", "vui vẻ"), "2764_fe0f", "heart"),
    (("ngầu", "thần thái", "sang", "vai phụ", "đẹp"), "1f60e", "cool"),
    (("vô địch", "hạng nhất", "thắng", "thăng chức"), "1f3c6", "trophy"),
    (("hạng nhì", "chốt", "ok", "chuẩn", "đúng rồi"), "1f44d", "thumbs_up"),
    (("trễ", "nhanh", "chạy", "đúng giờ", "lên đường"), "1f680", "rocket"),
    (("tóc", "váy", "lên đồ", "lấp lánh", "sửa soạn"), "2728", "sparkles"),
    (("khán giả", "né", "trốn", "giả bộ"), "1f648", "see_no_evil"),
    (("thử thách", "kèo", "mục tiêu", "chọn"), "1f3af", "target"),
    (("tự tin", "chiến", "cân", "mạnh"), "1f4aa", "flex"),
    (("suỵt", "im", "bớt nói", "lén"), "1f92b", "shush"),
    (("thua", "buồn", "tiếc", "lỡ"), "1f62d", "cry_loud"),
)


def _enrich_vlog_director_cues(
    director_cues: list[dict[str, Any]] | None,
    caption_sentences: list[Any] | None,
    content_vibe: str = "",
    *,
    min_gap_sec: float = 2.6,
) -> list[dict[str, Any]]:
    """Fill uncovered playful vlog caption moments with verified context-matched Lottie stickers."""
    cues = [dict(c) for c in (director_cues or []) if isinstance(c, dict)]
    vibe_k = str(content_vibe or "").strip().lower()
    if vibe_k in ("cinematic_deep", "retro_nostalgia", "docu_natgeo", "couple_podcast"):
        return cues
    if not caption_sentences:
        return cues

    lottie_dir = Path(PROJECT_ROOT) / "assets" / "lottie_stickers"
    # Track occupied times for cues that ALREADY have a Lottie stem
    stem_times = [float(c.get("at_sec") or 0.0) for c in cues if str(c.get("stem") or "").strip()]
    recent_stems: list[str] = [str(c.get("stem") or "").strip().lower() for c in cues if c.get("stem")][-4:]

    def _match_kw(txt_low: str) -> tuple[str, str]:
        for kws, stem, sid in _VLOG_LOTTIE_KW_RULES:
            if stem in recent_stems[-2:]:
                continue
            if any(kw in txt_low for kw in kws) and (lottie_dir / f"{stem}.json").is_file():
                return stem, sid
        return "", ""

    # 1. Backfill missing stem on existing director cues that only had pop_text/sfx_mood
    for c in cues:
        if str(c.get("stem") or "").strip():
            continue
        at_t = float(c.get("at_sec") or 0.0)
        if any(abs(at_t - ot) < min_gap_sec for ot in stem_times):
            continue
        match_txt = f"{c.get('pop_text') or ''} {c.get('comic_burst') or ''}".lower()
        if not match_txt.strip():
            continue
        st_hit, sid_hit = _match_kw(match_txt)
        if st_hit:
            c["stem"] = st_hit
            c["sticker_id"] = sid_hit
            stem_times.append(at_t)
            recent_stems.append(st_hit)

    # 2. Scan caption sentences for moments without a nearby sticker
    for row in caption_sentences:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        try:
            st_s = float(row[0])
            en_s = float(row[1])
            txt = str(row[2] or "").strip()
        except Exception:
            continue
        if len(txt) < 6:
            continue
        mid_t = round(compute_director_beat_time(st_s, en_s, "amused", ""), 2)
        if any(abs(mid_t - ot) < min_gap_sec for ot in stem_times):
            continue
        st_hit, sid_hit = _match_kw(txt.lower())
        if st_hit:
            cues.append({
                "at_sec": mid_t,
                "end_sec": round(en_s, 2),
                "sticker_id": sid_hit,
                "stem": st_hit,
                "pop_text": "",
                "emotion": "amused",
                "auto_enriched": True,
            })
            stem_times.append(mid_t)
            recent_stems.append(st_hit)

    cues.sort(key=lambda x: float(x.get("at_sec") or 0.0))
    return cues


def resolve_photo_card_frame(
    pc: dict[str, Any],
    idx: int = 0,
    content_vibe: str = "",
    prev_frame: str = "",
    aspect: float = 0.0,
    seed: str = "",
) -> str:
    """Resolve explicit or 'auto'/'random' photo card frame deterministically.

    Shared between SFX scheduling and Remotion overlay rendering so sound and
    frame style always match.
    """
    raw = str((pc or {}).get("frame_style") or "auto").strip().lower()
    if raw in PHOTO_CARD_FRAMES:
        return raw
    eff_aspect = float(aspect or (pc or {}).get("aspect") or 0.0)
    is_portrait = 0.1 < eff_aspect < 0.9
    vibe_k = str(content_vibe or "").strip().lower()
    sig = VIBE_VISUAL_SIGNATURES.get(vibe_k)
    if sig and sig.get("photo_frame_pool"):
        sig_pool = tuple(f for f in sig["photo_frame_pool"] if f in PHOTO_CARD_FRAMES)
        if sig_pool:
            pool = tuple(f for f in sig_pool if not (is_portrait and f == "tabloid_cover")) or sig_pool
        else:
            pool = ("magazine_quote", "polaroid", "ticket_pass")
    else:
        pool = ("ig_story", "magazine_quote", "ticket_pass", "dual_collage", "polaroid") if is_portrait else ("ticket_pass", "magazine_quote", "dual_collage", "ig_story", "polaroid")
    import hashlib as _hl
    h_src = f"{seed}|{(pc or {}).get('id') or ''}|{(pc or {}).get('filename') or ''}|{idx}|{vibe_k}"
    digest = int(_hl.md5(h_src.encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
    pick = pool[(digest + idx) % len(pool)]
    if prev_frame and pick == prev_frame and len(pool) > 1:
        pick = pool[(digest + idx + 1) % len(pool)]
    return pick

VIBE_STORY_ARCS: dict[str, str] = {
    "pov_comedy": "Hook nghịch lý/biến cố hài -> Setup cực tự tin -> Plot-twist lật kèo cà khịa duyên -> Callback cuối chương nhắc lại chi tiết Chương 1 + câu hỏi mở.",
    "vlog_genz": "Hook bắt trend 0-3s ngược kỳ vọng -> Nhịp nhanh tung hứng đời thường -> Cú bẻ lái mặn mà -> Punchline lầy + Callback khép vòng & rủ tương tác.",
    "creative_internet": "Hook ngược đời gây sốc nhẹ -> Bóc tách bằng meme/so sánh hài duyên -> Cú twist bất ngờ giữa chương -> Chốt bằng callback dí dỏm.",
    "daily_story": "Hook chi tiết nhỏ mà buồn cười/bất ngờ -> Kể tự nhiên ấm áp -> Cú lật nhẹ duyên dáng (tưởng vậy mà không phải vậy) -> Kết ấm & câu hỏi mở.",
    "detective_mystery": "Hook nghi vấn tréo ngoe -> Lần manh mối nghiêm túc hài hước (Bằng chứng #1 -> #2) -> Plot-twist thủ phạm/kết luận không ai ngờ + callback.",
    "field_report": "Hook hiện trường nóng hổi -> Ghi nhận tỉnh bơ (deadpan) đối lập diễn biến thực tế -> Plot-twist hiện trường & báo cáo chốt hài duyên.",
    "movie_recap": "Hook cao trào giả định -> Tóm tắt kịch tính nhưng chêm bình luận tỉnh bơ -> Cú bẻ lái (plot-twist) cực gắt -> Dư âm hài & callback.",
    "travel_vlog": "Hook khoảnh khắc đắt giá (kèm 1 sự cố nhỏ hài hước) -> Hành trình & trải nghiệm thật -> Plot-twist lịch trình (tưởng chill mà bất ổn vui) -> Gợi ý thật & callback.",
    "outdoor_picnic": "Hook vibe chill thơ mộng -> Diễn biến chuẩn bị & sinh hoạt nhóm -> Cú lật thực tế nhẹ nhàng đáng yêu -> Cảm xúc ấm + nụ cười cuối buổi.",
    "food_cafe": "Hook món/góc quán gây tò mò -> Review vị giác & không gian thật (có khen/chê duyên dáng) -> Plot-twist giá/khẩu vị/khoảnh khắc ăn -> Chấm điểm & chốt kèo.",
    "cinematic_deep": "Hook chiêm nghiệm bất ngờ ngắn (chừa khoảng thở) -> Kể sâu giàu hình ảnh -> Cú lật cảm xúc tinh tế (không làm lố, duyên nhẹ ấm áp) -> Kết lắng đọng.",
    "retro_nostalgia": "Hook gợi ký ức cũ dễ thương -> Từng lát cắt ấm áp (CẤM troll thô) -> Mẩu chuyện lật lại dí dỏm thời xưa vs nay -> Dư âm hoài niệm mỉm cười.",
    "docu_natgeo": "Hook quan sát nghiêm túc kiểu tài liệu -> Phân tích hành vi đời thường như sinh vật quý hiếm (tạo duyên hài deadpan) -> Plot-twist hành vi -> Đúc kết dí dỏm.",
    "couple_podcast": "Hook câu hỏi đời thường hơi xoáy -> Tung hứng tâm sự 2 góc nhìn đối lập vui -> Cú twist thật lòng dễ thương -> Chốt thông điệp ấm áp.",
    "couple_debate": "Hook kèo tranh luận rõ phe -> Đối đáp qua lại sắc bén kèm bằng chứng hài -> Plot-twist tự 'phản dam' -> Chấm điểm thắng/thua & callback.",
    "rpg_quest": "Hook nhận nhiệm vụ chính oai phong -> Mỗi chương là 1 ải/boss nhỏ cực bất ổn -> Plot-twist boss ẩn -> Tổng kết loot/exp hài hước.",
}


HOOK_FORMULAS: tuple[tuple[str, str], ...] = (
    (
        "flash_forward",
        "FLASH-FORWARD (KẾT QUẢ TRƯỚC): Mở 3 giây đầu bằng cao trào/cảnh hài nhất rồi tua ngược về đầu buổi (VD: 'Mới vài tiếng trước tụi tui còn chỉn chu lắm...').",
    ),
    (
        "countdown",
        "COUNTDOWN (ĐẾM NGƯỢC ÁP LỰC): Mở bằng mốc đếm ngược tới giờ G (VD: 'Còn đúng 2 tiếng tới giờ tiệc mà phòng vẫn như bãi chiến trường!').",
    ),
    (
        "ranking",
        "RANKING / BÓC PHỐT: Mở bằng lời hứa xếp hạng/bóc 3 pha đáng nhớ nhất (VD: '3 pha khó đỡ nhất đêm nay — pha cuối không ai ngờ tới!').",
    ),
    (
        "cold_banter",
        "ĐỐI ĐÁP NGAY GIÂY 0: Mở thẳng bằng 1 câu hỏi xoáy hoặc cà khịa giữa 2 nhân vật trước khi nói tới bối cảnh.",
    ),
    (
        "sensory_immersion",
        "GIÁC QUAN TRỰC TIẾP: Mở 3 giây đầu bằng chi tiết hình ảnh/âm thanh/mùi vị đắt giá nhất ngay khung hình để kéo người xem nhập cuộc tức thì.",
    ),
    (
        "mystery_question",
        "CÂU HỎI BÍ ẨN / NGHI VẤN: Mở bằng 1 chi tiết lạ hoặc thắc mắc cụ thể thấy trong clip khiến người xem phải ở lại chờ lời giải.",
    ),
    (
        "relatable_confession",
        "THÚ NHẬN ĐỒNG CẢM: Mở bằng 1 câu chia sẻ thật đời thường chạm đúng cảm xúc người xem ('Có những hôm...' / 'Lúc đó mới thấy...').",
    ),
    (
        "stakes_challenge",
        "KÈO THỬ THÁCH / RỦI RO: Mở bằng mục tiêu rõ ràng + cái giá nếu fail ngay 3 giây đầu để giữ tension xuyên suốt.",
    ),
)


VIBE_HOOK_POOL: dict[str, tuple[str, ...]] = {
    "pov_comedy": ("cold_banter", "flash_forward", "countdown"),
    "vlog_genz": ("flash_forward", "cold_banter", "ranking", "stakes_challenge"),
    "creative_internet": ("mystery_question", "ranking", "flash_forward", "stakes_challenge"),
    "daily_story": ("relatable_confession", "sensory_immersion", "flash_forward"),
    "detective_mystery": ("mystery_question", "flash_forward", "ranking", "countdown"),
    "field_report": ("countdown", "stakes_challenge", "mystery_question", "flash_forward"),
    "movie_recap": ("flash_forward", "mystery_question", "stakes_challenge", "ranking"),
    "travel_vlog": ("sensory_immersion", "flash_forward", "ranking", "relatable_confession"),
    "outdoor_picnic": ("sensory_immersion", "relatable_confession", "flash_forward"),
    "food_cafe": ("sensory_immersion", "ranking", "relatable_confession", "mystery_question"),
    "cinematic_deep": ("relatable_confession", "sensory_immersion", "flash_forward"),
    "retro_nostalgia": ("relatable_confession", "sensory_immersion", "flash_forward"),
    "docu_natgeo": ("mystery_question", "sensory_immersion", "ranking"),
    "couple_podcast": ("cold_banter", "relatable_confession", "mystery_question"),
    "couple_debate": ("cold_banter", "stakes_challenge", "ranking", "flash_forward"),
    "rpg_quest": ("stakes_challenge", "countdown", "flash_forward", "ranking"),
}


POV_ANGLES: tuple[tuple[str, str], ...] = (
    ("host", "CHỦ XỊ BÀY KÈO: Kể từ góc nhìn người đứng ra rủ rê, bày trò và gồng gánh cả hội."),
    ("victim", "NẠN NHÂN BỊ PHẠT: Kể giọng dở khóc dở cười như người xui nhất đêm nay, bị cả hội cà khịa."),
    ("observer", "NGƯỜI ĐỨNG NGOÀI SOI: Quan sát lầy lội, bóc từng chi tiết nhỏ hài hước mà người trong cuộc không để ý."),
    ("director", "ĐẠO DIỄN HIỆN TRƯỜNG: Dẫn nhanh như hậu trường phim, bình luận góc quay & phản ứng thật của từng người."),
)


_CREATIVE_HISTORY_PATH = PROJECT_ROOT / "04_workspace" / "_creative_diversity_history.json"


def _load_recent_creative_keys(bucket: str, max_items: int = 6) -> list[str]:
    try:
        if _CREATIVE_HISTORY_PATH.exists():
            data = json.loads(_CREATIVE_HISTORY_PATH.read_text(encoding="utf-8-sig"))
            items = data.get(bucket) if isinstance(data, dict) else []
            if isinstance(items, list):
                return [str(x) for x in items if str(x).strip()][-max_items:]
    except Exception:
        pass
    return []


def _record_creative_key(bucket: str, key_val: str, max_items: int = 6) -> None:
    try:
        data: dict[str, Any] = {}
        if _CREATIVE_HISTORY_PATH.exists():
            loaded = json.loads(_CREATIVE_HISTORY_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                data = loaded
        hist = [str(x) for x in (data.get(bucket) or []) if str(x).strip()]
        if key_val in hist:
            hist.remove(key_val)
        hist.append(key_val)
        data[bucket] = hist[-max_items:]
        _CREATIVE_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CREATIVE_HISTORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def pick_hook_formula(content_vibe: str = "", seed: str = "") -> tuple[str, str]:
    """Rotate opening hook formulas matched to vibe tone; avoids last 3 used formulas when seed is empty."""
    import hashlib as _hf
    vibe_k = str(content_vibe or "").strip().lower()
    allowed_ids = VIBE_HOOK_POOL.get(vibe_k)
    candidates = [item for item in HOOK_FORMULAS if item[0] in allowed_ids] if allowed_ids else list(HOOK_FORMULAS)
    if not candidates:
        candidates = list(HOOK_FORMULAS)
    explicit_seed = str(seed or "").strip()
    eff_seed = explicit_seed or str(time.time_ns())
    key = f"{vibe_k}|{eff_seed}"
    digest = int(_hf.md5(key.encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
    if explicit_seed:
        return candidates[digest % len(candidates)]
    recent = set(_load_recent_creative_keys("hooks")[-3:])
    pool = [item for item in candidates if item[0] not in recent] or candidates
    try:
        import performance_loop as _pl
        winners = set(_pl.get_top_hooks_for_vibe(vibe_k, limit=2))
        win_pool = [item for item in pool if item[0] in winners]
        if win_pool and (digest % 10) < 7:
            pool = win_pool
    except Exception:
        pass
    chosen = pool[digest % len(pool)]
    _record_creative_key("hooks", chosen[0])
    return chosen


def pick_pov_angle(content_vibe: str = "", seed: str = "") -> tuple[str, str]:
    """Pick a distinct storytelling POV angle; avoids last 3 used angles when seed is empty."""
    import hashlib as _hf
    explicit_seed = str(seed or "").strip()
    eff_seed = explicit_seed or str(time.time_ns())
    key = f"pov|{str(content_vibe or '').strip().lower()}|{eff_seed}"
    digest = int(_hf.md5(key.encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
    if explicit_seed:
        return POV_ANGLES[digest % len(POV_ANGLES)]
    recent = set(_load_recent_creative_keys("povs")[-3:])
    pool = [item for item in POV_ANGLES if item[0] not in recent] or list(POV_ANGLES)
    chosen = pool[digest % len(pool)]
    _record_creative_key("povs", chosen[0])
    return chosen


def _compute_punchline_bgm_drops(
    director_cues: list[dict[str, Any]] | None,
    sfx_events: list[dict[str, Any]] | None,
    total_dur: float,
    content_vibe: str = "",
    max_drops: int = 3,
    drop_sec: float = 0.65,
    min_gap: float = 14.0,
) -> list[tuple[float, float]]:
    """Select crisp dramatic BGM silence drops before top punchlines, capped by VIBE_VISUAL_SIGNATURES."""
    vibe_k = str(content_vibe or "").strip().lower()
    sig = VIBE_VISUAL_SIGNATURES.get(vibe_k)
    if sig is not None:
        max_drops = min(max_drops, int(sig.get("max_bgm_drops", max_drops)))
    if max_drops <= 0 or vibe_k in ("cinematic_deep", "retro_nostalgia", "docu_natgeo"):
        return []
    candidates: list[float] = []
    for ev in (sfx_events or []):
        if isinstance(ev, dict) and str(ev.get("sfx") or "").strip().lower() in ("record_scratch", "vine_boom", "dramatic_boom"):
            t = float(ev.get("time_sec") or 0.0)
            if 6.0 < t < total_dur - 8.0:
                candidates.append(t)
    for dc in (director_cues or []):
        if isinstance(dc, dict) and (
            str(dc.get("emotion") or "").strip().lower() in ("surprised", "dramatic")
            or str(dc.get("sfx_mood") or "").strip().lower() in ("record_scratch", "vine_boom", "dramatic_boom")
        ):
            t = float(dc.get("at_sec") or 0.0)
            if 6.0 < t < total_dur - 8.0:
                candidates.append(t)
    candidates.sort()
    drops: list[tuple[float, float]] = []
    for t in candidates:
        st = round(max(4.5, t - 0.12), 2)
        en = round(min(total_dur - 5.0, st + drop_sec), 2)
        if en - st < 0.35:
            continue
        if any(abs(st - ds) < min_gap for ds, _ in drops):
            continue
        drops.append((st, en))
        if len(drops) >= max_drops:
            break
    return drops


def get_vibe_lottie_ids(content_vibe: str | None, limit: int = 52) -> list[str]:
    key = str(content_vibe or "pov_comedy").strip()
    groups = VIBE_LOTTIE_GROUPS.get(key, ("comedy_meme", "party_social"))
    out: list[str] = []
    for g in groups:
        for sid in LOTTIE_GROUPS.get(g, ()):
            if sid in CURATED_LOTTIE_STICKERS and sid not in out:
                out.append(sid)
                if len(out) >= limit:
                    return out
    for sid in CURATED_LOTTIE_STICKERS:
        if sid not in out:
            out.append(sid)
            if len(out) >= limit:
                break
    return out


def get_vibe_bgm_pool(content_vibe: str | None) -> list[str]:
    key = str(content_vibe or "outdoor_picnic").strip()
    if key == "learned_dna":
        key = "outdoor_picnic"
    return [f for f in VIBE_BGM_POOLS.get(key, VIBE_BGM_POOLS["outdoor_picnic"]) if (PROJECT_ROOT / "06_assets_audio" / "bgm" / f).is_file()]


def _select_director_bgm_sample(bgm_catalog: list[str], content_vibe: str | None, limit: int = 36) -> list[str]:
    """Prioritize vibe-matched BGM tracks first, then spread evenly across remaining catalog."""
    clean_cat = [str(x).strip() for x in (bgm_catalog or []) if str(x).strip()]
    if not clean_cat or limit <= 0:
        return []
    cat_set = set(clean_cat)
    seen: set[str] = set()
    ordered: list[str] = []
    for fn in get_vibe_bgm_pool(content_vibe):
        if fn in cat_set and fn not in seen:
            ordered.append(fn)
            seen.add(fn)
            if len(ordered) >= limit:
                return ordered
    remaining = sorted(x for x in cat_set if x not in seen)
    slots_left = limit - len(ordered)
    if len(remaining) <= slots_left:
        ordered.extend(remaining)
    elif slots_left > 0:
        # Even stride sampling across sorted catalog avoids blind alphabetical truncation
        step = len(remaining) / float(slots_left)
        for i in range(slots_left):
            idx = min(len(remaining) - 1, int(i * step))
            cand = remaining[idx]
            if cand not in seen:
                ordered.append(cand)
                seen.add(cand)
    return ordered[:limit]


def compute_director_beat_time(abs_st: float, abs_en: float, emotion: str = "neutral", pop_text: str = "") -> float:
    """Shift sticker trigger slightly toward the punchline beat on longer sentences while staying strictly inside [abs_st, abs_en]."""
    dur = max(0.0, float(abs_en) - float(abs_st))
    if dur < 2.4:
        return round(float(abs_st), 2)
    emo = str(emotion or "neutral").strip().lower()
    if pop_text or emo in ("surprised", "amused", "excited"):
        ratio = 0.42
    else:
        ratio = 0.25
    shift = min(dur - 0.85, max(0.0, dur * ratio))
    return round(float(abs_st) + shift, 2)


def resolve_photo_card_time(
    pc: dict[str, Any],
    idx: int,
    total_cards: int,
    chapters_list: list[dict[str, Any]],
    main_st: float,
    main_en: float,
    fx_lo: float,
    fx_hi: float,
    blocked: list[tuple[float, float]],
    plan: dict[str, Any] | None = None,
) -> float:
    """Place a photo card by explicit at_sec, chapter, EXIF time match (+/-30m of raw clips), or even fallback."""
    pc_dur = max(1.8, min(5.0, float(pc.get("duration_sec") or 2.9)))
    mode_t = str(pc.get("timing_mode") or "auto").strip().lower()
    if mode_t == "at_sec" and pc.get("at_sec") is not None:
        try:
            return round(max(main_st + 0.5, min(main_en - pc_dur - 0.5, float(pc["at_sec"]))), 2)
        except (TypeError, ValueError):
            pass
    if mode_t == "chapter" and chapters_list:
        try:
            ci_want = int(pc.get("chapter_index") or 1)
        except (TypeError, ValueError):
            ci_want = 1
        ch_match = next((c for c in chapters_list if int(c.get("index") or 0) == ci_want), None)
        if ch_match:
            cs = float(ch_match.get("start_sec") or main_st)
            ce = float(ch_match.get("end_sec") or main_en)
            for frac in (0.35, 0.58, 0.22, 0.72):
                cand = round(cs + (ce - cs) * frac, 2)
                if fx_lo <= cand and cand + pc_dur <= fx_hi and not any(cand < b + 0.3 and cand + pc_dur > a - 0.3 for a, b in blocked):
                    return cand
            return round(max(fx_lo, min(fx_hi - pc_dur, cs + (ce - cs) * 0.4)), 2)

    # EXIF time-matched placement (only when photo captured_at falls within +/-30 min of actual raw clip timestamps)
    cap_raw = str(pc.get("captured_at") or "").strip()
    segs = (plan or {}).get("segments") or []
    if cap_raw and segs:
        try:
            import datetime as _dt
            cap_clean = (cap_raw[:10].replace(":", "-") + cap_raw[10:16]).strip()
            cap_ts = _dt.datetime.strptime(cap_clean, "%Y-%m-%d %H:%M").timestamp()
            best_seg = None
            best_diff = 1801.0
            for sg in segs:
                if not isinstance(sg, dict):
                    continue
                rec_ts = float(sg.get("recorded_ts") or 0.0)
                if rec_ts <= 0:
                    continue
                diff = abs(rec_ts - cap_ts)
                if diff < best_diff:
                    best_diff = diff
                    best_seg = sg
            if best_seg is not None and best_diff <= 1800.0:
                seg_mid = (float(best_seg.get("timeline_start") or 0.0) + float(best_seg.get("timeline_end") or 0.0)) * 0.5
                cand = round(max(fx_lo, min(fx_hi - pc_dur, seg_mid - pc_dur * 0.5)), 2)
                if not any(cand < b + 0.35 and cand + pc_dur > a - 0.35 for a, b in blocked):
                    return cand
        except Exception:
            pass

    span_pc = max(1.0, fx_hi - fx_lo)
    base_t = fx_lo + (span_pc * (idx + 0.5) / max(1, total_cards))
    for shift in (0.0, 3.5, -3.5, 7.0, -7.0, 11.0, -11.0):
        cand = round(base_t + shift, 2)
        if fx_lo <= cand and cand + pc_dur <= fx_hi and not any(cand < b + 0.35 and cand + pc_dur > a - 0.35 for a, b in blocked):
            return cand
    return round(max(fx_lo, min(fx_hi - pc_dur, base_t)), 2)


def get_vibe_editing_profile(
    content_vibe: str | None,
    pacing_preset: str | None = "auto",
) -> dict[str, Any]:
    key = str(content_vibe or "outdoor_picnic").strip()
    if key == "learned_dna":
        key = "outdoor_picnic"
    prof = dict(VIBE_EDITING_PROFILES.get(key) or VIBE_EDITING_PROFILES["outdoor_picnic"])
    p_key = str(pacing_preset or "auto").strip().lower()
    if p_key in PACING_PRESET_OVERRIDES and p_key != "auto":
        pacing = PACING_PRESET_OVERRIDES[p_key]
        vibe_shot_sec = float(prof["shot_sec"])
        vibe_pause_sec = float(prof.get("sentence_pause_sec", 0.42))
        vibe_gap_sec = float(prof.get("max_block_gap_sec", 1.65))
        prof.update(pacing)
        # Preserve each vibe's relative rhythm when a pacing preset is chosen
        # (Turbo raises density/energy without flattening every vibe into the same beat).
        balanced_ref = PACING_PRESET_OVERRIDES["balanced"]
        prof["shot_sec"] = round(vibe_shot_sec * pacing["shot_sec"] / balanced_ref["shot_sec"], 2)
        prof["sentence_pause_sec"] = round(
            max(0.12, min(1.25, vibe_pause_sec * pacing["sentence_pause_sec"] / balanced_ref["sentence_pause_sec"])),
            2,
        )
        if "max_block_gap_sec" in pacing:
            prof["max_block_gap_sec"] = round(
                max(0.25, min(2.50, vibe_gap_sec * pacing["max_block_gap_sec"] / balanced_ref["max_block_gap_sec"])),
                2,
            )
        prof["pacing_preset"] = p_key
        prof["force_pacing"] = True
    else:
        prof["pacing_preset"] = "auto"
        prof["force_pacing"] = False
    return prof


_MEDIA_INTEL_HALLUCINATION_RE = re.compile(
    r"(?:"
    r"subscribe|ghiền mì gõ|đăng ký kênh|like\s*(?:và|&)?\s*share|bấm chuông|"
    r"cảm ơn các bạn đã xem|cảm ơn bạn đã xem|hẹn gặp lại các bạn|nhớ nhấn nút|"
    r"thank you for watching|thanks for watching|am nhac|âm nhạc|nhạc nền|vỗ tay|tiếng cười"
    r")",
    flags=re.IGNORECASE,
)


def _is_whisper_hallucination(text: str, no_speech_prob: float = 0.0) -> bool:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return True
    if no_speech_prob > 0.65:
        return True
    if _MEDIA_INTEL_HALLUCINATION_RE.search(clean):
        return True
    # Filter degenerate repeated single-token loops like "à à à à" or "la la la"
    words = [w.strip(".,!?;:\"'()[]{}") for w in clean.split()]
    words = [w for w in words if w]
    if len(words) < 2 and len(clean) < 8:
        return True
    if len(words) >= 4 and len(set(w.lower() for w in words)) <= 1:
        return True
    return False


def _inspect_clip_visual_quality(clip_path: Path, duration_sec: float) -> tuple[float, float, bool]:
    """Sample up to 3 frames with OpenCV to measure sharpness, brightness, and unusable dark/blurry trash."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return 100.0, 110.0, False

    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        return 100.0, 110.0, False
    try:
        dur = max(0.2, float(duration_sec or 0.0))
        ratios = (0.2, 0.5, 0.8) if dur >= 1.5 else (0.5,)
        sharp_vals: list[float] = []
        bright_vals: list[float] = []
        for r in ratios:
            cap.set(cv2.CAP_PROP_POS_MSEC, dur * r * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharp_vals.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
            bright_vals.append(float(np.mean(gray)))
        if not sharp_vals:
            return 100.0, 110.0, False
        sharpness = round(sum(sharp_vals) / len(sharp_vals), 2)
        brightness = round(sum(bright_vals) / len(bright_vals), 2)
        is_trash = bool((sharpness < 14.0 and brightness < 65.0) or brightness < 18.0)
        return sharpness, brightness, is_trash
    except Exception:
        return 100.0, 110.0, False
    finally:
        cap.release()


def compute_audio_energy_profile(
    pcm_f32: np.ndarray,
    sample_rate: int = 16000,
) -> dict[str, Any]:
    """Compute lightweight CPU DSP audio energy metrics without extra VRAM models."""
    arr = np.asarray(pcm_f32, dtype=np.float32).ravel()
    if arr.size == 0 or sample_rate <= 0:
        return {
            "rms_db": -96.0,
            "peak_db": -96.0,
            "silence_ratio": 1.0,
            "dynamic_range_db": 0.0,
            "high_energy": False,
        }
    arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    rms = float(np.sqrt(np.mean(np.square(arr))))
    peak = float(np.max(np.abs(arr)))
    rms_db = round(20.0 * math.log10(max(rms, 1e-5)), 2)
    peak_db = round(20.0 * math.log10(max(peak, 1e-5)), 2)

    hop = max(1, int(sample_rate * 0.1))
    n_frames = max(1, arr.size // hop)
    trimmed = arr[: n_frames * hop].reshape(n_frames, hop) if arr.size >= hop else arr.reshape(1, -1)
    frame_rms = np.sqrt(np.mean(np.square(trimmed), axis=1))
    silence_ratio = round(float(np.mean(frame_rms < 0.01)), 3)
    dynamic_range_db = round(max(0.0, peak_db - rms_db), 2)
    return {
        "rms_db": rms_db,
        "peak_db": peak_db,
        "silence_ratio": silence_ratio,
        "dynamic_range_db": dynamic_range_db,
        "high_energy": bool(rms_db > -20.0 or peak_db > -6.0),
    }


def analyze_project_media_intel(
    ordered_clips: list[dict[str, Any]],
    cache_dir: Path | str | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
    whisper_model_size: str = "base",
    complete_profiles: bool = False,
    classify_quiet_speech: bool = False,
    profile_flexible_voice: bool = False,
) -> dict[str, dict[str, Any]]:
    """Pre-analyze every raw clip once (Whisper speech transcript + visual quality) and cache by file size+mtime."""
    if not ordered_clips:
        return {}

    def _chk_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("PIPELINE_CANCELLED: Người dùng đã bấm Dừng ngay.")

    def _emit_progress(done_n: int, tot_n: int, msg_lbl: str) -> None:
        if not callable(progress_cb):
            return
        try:
            progress_cb(done_n, tot_n, msg_lbl)
        except Exception as cb_exc:
            if type(cb_exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(cb_exc):
                raise
            _chk_cancel()

    cache_path: Path | None = (Path(cache_dir) / "_media_intel_cache.json") if cache_dir else None
    cached_clips: dict[str, dict[str, Any]] = {}
    if cache_path is not None and cache_path.exists():
        try:
            raw_obj = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(raw_obj, dict) and isinstance(raw_obj.get("clips"), dict):
                cached_clips = {
                    str(k): v for k, v in raw_obj["clips"].items() if isinstance(v, dict)
                }
        except Exception:
            cached_clips = {}

    results_by_abs: dict[str, dict[str, Any]] = {}
    pending: list[tuple[dict[str, Any], Path, str]] = []
    for clip in ordered_clips:
        _chk_cancel()
        abs_str = str(clip.get("abs_path") or "").strip()
        if not abs_str:
            continue
        cp = Path(abs_str)
        if not cp.exists() or not cp.is_file():
            continue
        try:
            st = cp.stat()
            relative_name = clip.get("rel_path") or cp.name
            cache_key = f"{relative_name}|{st.st_size}|{st.st_mtime_ns}"
        except Exception:
            cache_key = cp.name
        rule = clip.get("clip_rule") or {}
        if rule.get("mode") == "off" or not rule.get("allow_ai", True):
            results_by_abs[abs_str] = filter_intel(cached_clips.get(cache_key) or {"has_audio": False}, rule)
            continue
        cached = cached_clips.get(cache_key)
        if isinstance(cached, dict) and "speech_segments" in cached and "is_trash" in cached:
            results_by_abs[abs_str] = cached
        else:
            pending.append((clip, cp, cache_key))

    needs_audio = any(entry.get("has_audio") and ("foreground_v2" not in entry
                      or (complete_profiles and "audio_profile_v1" not in entry)
                      or (classify_quiet_speech and "quiet_speech_v1" not in entry)
                      or (profile_flexible_voice and "flexible_quiet_voice_v1" not in entry))
                      for entry in results_by_abs.values())
    if not pending and not needs_audio:
        _emit_progress(len(ordered_clips), len(ordered_clips), "Đã nạp cache phân tích nghe-nhìn toàn bộ clip")
        return results_by_abs

    ffmpeg_bin = find_binary("ffmpeg")
    ffprobe_bin = find_binary("ffprobe")
    dirty = False
    audio_pending: list[tuple[dict[str, Any], Path, str, dict[str, Any]]] = []

    total_n = len(ordered_clips)
    cached_n = total_n - len(pending)
    for idx_p, (clip, cp, cache_key) in enumerate(pending, start=1):
        _chk_cancel()
        dur_c = float(clip.get("duration_sec") or 0.0)
        sharpness, brightness, is_trash = _inspect_clip_visual_quality(cp, dur_c)
        has_aud = _has_audio_stream(ffprobe_bin, cp) if ffprobe_bin else True
        entry: dict[str, Any] = {
            "clip_name": cp.name,
            "duration_sec": round(dur_c, 2),
            "sharpness": sharpness,
            "brightness": brightness,
            "is_trash": is_trash,
            "has_audio": bool(has_aud),
            "speech_segments": [],
            "speech_sec": 0.0,
        }
        results_by_abs[str(clip.get("abs_path") or cp)] = entry
        cached_clips[cache_key] = entry
        dirty = True
        if has_aud and ffmpeg_bin:
            audio_pending.append((clip, cp, cache_key, entry))
        else:
            _emit_progress(cached_n + idx_p, total_n, f"Phân tích hình ảnh {cp.name} ({cached_n + idx_p}/{total_n})")

    if audio_pending and ffmpeg_bin:
        w_model = None
        tmp_dir = Path(tempfile.mkdtemp(prefix="lf_media_intel_"))
        try:
            try:
                w_model = _ve.load_whisper(whisper_model_size)
            except Exception:
                try:
                    w_model = _ve.load_whisper("small")
                except Exception:
                    w_model = None

            if w_model is not None:
                for a_idx, (clip, cp, cache_key, entry) in enumerate(audio_pending, start=1):
                    _chk_cancel()
                    _emit_progress(
                        min(total_n, cached_n + a_idx),
                        total_n,
                        f"Nghe & chép lời thoại clip {cp.name} ({a_idx}/{len(audio_pending)})",
                    )
                    wav_p = tmp_dir / f"clip_{a_idx:03d}.wav"
                    try:
                        r = subprocess.run(
                            [
                                ffmpeg_bin,
                                "-y",
                                "-hide_banner",
                                "-loglevel",
                                "error",
                                "-i",
                                str(cp),
                                "-vn",
                                "-ar",
                                "16000",
                                "-ac",
                                "1",
                                str(wav_p),
                            ],
                            capture_output=True,
                            timeout=max(45, float(clip.get("duration_sec") or 0) / 15),
                        )
                        if r.returncode != 0 or not wav_p.exists() or wav_p.stat().st_size <= 1024:
                            continue
                        segs_gen, _ = _ve.transcribe_checked(w_model,
                            str(wav_p), check_cancel=_chk_cancel,
                            language="vi",
                            vad_filter=True,
                            beam_size=1,
                        )
                        utterances: list[dict[str, Any]] = []
                        sp_sec = 0.0
                        for ws in segs_gen:
                            _chk_cancel()
                            txt = re.sub(r"\s+", " ", str(getattr(ws, "text", "") or "")).strip()
                            no_sp = float(getattr(ws, "no_speech_prob", 0.0) or 0.0)
                            if _is_whisper_hallucination(txt, no_speech_prob=no_sp):
                                continue
                            u_st = round(max(0.0, float(getattr(ws, "start", 0.0) or 0.0)), 2)
                            u_en = round(max(u_st + 0.1, float(getattr(ws, "end", u_st) or u_st)), 2)
                            utterances.append({"start": u_st, "end": u_en, "text": txt[:240]})
                            sp_sec += max(0.0, u_en - u_st)
                        entry["speech_segments"] = utterances
                        entry["speech_sec"] = round(sp_sec, 2)
                        cached_clips[cache_key] = entry
                        dirty = True
                    except Exception:
                        _chk_cancel()
                        continue
        finally:
            if w_model is not None:
                try:
                    del w_model
                except Exception:
                    pass
            try:
                import gc
                gc.collect()
            except Exception:
                pass
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # Upgrade older media caches without transcribing the same source again.
    if ffmpeg_bin:
        private_sources = {str(c["abs_path"]) for c in ordered_clips
                           if not (c.get("clip_rule") or {}).get("allow_ai", True)
                           or (c.get("clip_rule") or {}).get("mode") == "off"}
        for i, (name, entry) in enumerate(results_by_abs.items(), 1):
            has_profiles = ("foreground_v2" in entry and not (complete_profiles and "audio_profile_v1" not in entry)
                            and not (classify_quiet_speech and "quiet_speech_v1" not in entry)
                            and not (profile_flexible_voice and "flexible_quiet_voice_v1" not in entry))
            if not entry.get("has_audio") or has_profiles or (profile_flexible_voice and name in private_sources):
                continue
            _chk_cancel()
            _emit_progress(i, total_n, f"Phân biệt tiếng nói, giai điệu và âm nền · {Path(name).name}")
            try:
                pcm = subprocess.check_output(
                    [ffmpeg_bin, "-v", "error", "-i", name, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                    timeout=max(45, float(entry.get("duration_sec") or 0)/15), stderr=subprocess.DEVNULL)
                pcm_arr = np.frombuffer(pcm, dtype=np.float32)
                if "foreground_v2" not in entry:
                    entry["foreground_v2"] = detect_foreground_audio(pcm_arr)
                if classify_quiet_speech and "quiet_speech_v1" not in entry:
                    entry["quiet_speech_v1"] = quiet_untranscribed_speech(
                        pcm_arr, entry["foreground_v2"], entry.get("speech_segments") or [])
                if profile_flexible_voice and "flexible_quiet_voice_v1" not in entry:
                    entry["flexible_quiet_voice_v1"] = flexible_quiet_voice(pcm_arr, entry["foreground_v2"])
                entry["audio_profile_v1"] = compute_audio_energy_profile(pcm_arr, sample_rate=16000)
                dirty = True
            except (OSError, subprocess.SubprocessError, ImportError, RuntimeError, ValueError) as exc:
                _emit_progress(i, total_n, f"Dùng mốc lời gốc đã chép · {type(exc).__name__}")

    if dirty and cache_path is not None:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_cache = cache_path.with_suffix(".tmp")
            tmp_cache.write_text(
                json.dumps({"version": 1, "clips": cached_clips}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp_cache.replace(cache_path)
        except Exception:
            pass

    return results_by_abs


def _score_segment_visual_quality(abs_path: str, time_sec: float) -> float:
    """Fast frame aesthetic scorer (0-100): rewards crisp, bright, colorful scenes; penalizes dark/blurry/ground shots."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return 50.0
    try:
        cap = cv2.VideoCapture(str(abs_path))
        if not cap.isOpened():
            return 50.0
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(time_sec)) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                cap.set(cv2.CAP_PROP_POS_MSEC, 0.0)
                ok, frame = cap.read()
        finally:
            cap.release()
        if not ok or frame is None:
            return 50.0
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sharp_score = min(34.0, (lap_var / 220.0) * 34.0)
        mean_luma = float(gray.mean())
        if mean_luma < 42.0:
            bright_score = max(0.0, (mean_luma / 42.0) * 14.0)
        elif mean_luma > 235.0:
            bright_score = 12.0
        else:
            bright_score = 28.0 - min(14.0, abs(mean_luma - 128.0) / 110.0 * 14.0)
        sat_mean = float(hsv[:, :, 1].mean())
        sat_score = min(24.0, (sat_mean / 95.0) * 24.0)
        edges = cv2.Canny(gray, 50, 140)
        h_cut = max(1, int(edges.shape[0] * 0.6))
        top_edges = float(edges[:h_cut, :].mean())
        bot_edges = float(edges[h_cut:, :].mean())
        top_score = 14.0 if (top_edges >= bot_edges * 0.68 or bot_edges < 5.0) else 5.0
        center_edges = float(edges[20:70, 35:125].mean())
        raw_score = sharp_score + bright_score + sat_score + top_score
        if lap_var < 35.0:
            raw_score *= 0.25
        elif lap_var < 65.0:
            raw_score *= 0.55
        if center_edges < 4.5:
            raw_score = max(0.0, raw_score - 22.0)
        return round(min(100.0, max(0.0, raw_score)), 2)
    except Exception:
        return 50.0


_FACE_CASCADE_CACHE: Any = None
_FACE_CASCADE_TRIED: bool = False


def _score_frame_has_face(abs_path: str, time_sec: float) -> float:
    """Fast fail-soft face bonus (35.0 if >=1 frontal face detected, else 0.0) for 00:00 hook selection."""
    global _FACE_CASCADE_CACHE, _FACE_CASCADE_TRIED
    try:
        import cv2
    except Exception:
        return 0.0
    try:
        if not _FACE_CASCADE_TRIED:
            _FACE_CASCADE_TRIED = True
            xml_p = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            cas = cv2.CascadeClassifier(xml_p)
            _FACE_CASCADE_CACHE = cas if not cas.empty() else None
        if _FACE_CASCADE_CACHE is None:
            return 0.0
        cap = cv2.VideoCapture(str(abs_path))
        if not cap.isOpened():
            return 0.0
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(time_sec)) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                return 0.0
        finally:
            cap.release()
        h, w = frame.shape[:2]
        if w <= 0 or h <= 0:
            return 0.0
        scale = 320.0 / float(w)
        small = cv2.resize(frame, (320, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        faces = _FACE_CASCADE_CACHE.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(26, 26))
        return 35.0 if len(faces) > 0 else 0.0
    except Exception:
        return 0.0


def select_series_trailer_shots(
    clips: list[dict[str, Any]], pinned_paths: list[str], duration: float = 6.0,
) -> list[dict[str, Any]]:
    """Select a short hook from ordered footage of the next episode."""
    eligible = {str(c["rel_path"]): c for c in clips if float(c.get("duration_sec") or 0) >= 1.0}
    pinned = [eligible[path] for path in dict.fromkeys(pinned_paths) if path in eligible][:3]
    selected = list(pinned)
    if len(pinned) < 2:
        available = [c for c in eligible.values() if c not in pinned]
        count = len(available)
        indices = sorted(set(range(min(4, count))) | {round((count - 1) * i / 4) for i in range(1, 5)}) if count else []
        scores = []
        for index in indices:
            clip = available[index]
            seek = min(2.0, float(clip["duration_sec"]) * 0.2)
            score = _score_segment_visual_quality(clip["abs_path"], seek)
            if score >= 24:
                scores.append((score, index, clip))
        if scores and not selected:
            opener = max(scores, key=lambda item: item[0] + (15 if item[1] < 4 else 0))
            selected.append(opener[2])
            scores.remove(opener)
        position = {rel: index for index, rel in enumerate(eligible)}
        while scores and len(selected) < 3:
            used_positions = [position[c["rel_path"]] for c in selected]
            best = max(scores, key=lambda item: item[0] + 12 * min(
                abs(position[item[2]["rel_path"]] - used) for used in used_positions
            ) / max(1, len(eligible) - 1))
            selected.append(best[2])
            scores.remove(best)

    weights = {1: (1.0,), 2: (0.35, 0.65), 3: (0.25, 0.42, 0.33)}
    shots = []
    for clip, weight in zip(selected, weights.get(len(selected), ())):
        length = float(clip["duration_sec"])
        span = min(duration * weight, length)
        start = min(2.0, length * 0.2, length - span)
        shots.append({**clip, "trailer_start_sec": round(start, 2), "trailer_span_sec": round(span, 2)})
    return shots


def _subtract_skip_ranges(
    start: float,
    end: float,
    skip_ranges: list[Any] | None,
    min_piece: float = 1.0,
) -> list[tuple[float, float]]:
    """Return kept [st, en] sub-intervals of [start, end] after removing skip_ranges."""
    if not skip_ranges:
        return [(start, end)] if (end - start) >= min_piece else []
    pieces = [(float(start), float(end))]
    for raw_r in skip_ranges:
        try:
            ra, rb = float(raw_r[0]), float(raw_r[1])
        except (TypeError, ValueError, IndexError):
            continue
        if rb <= ra:
            continue
        next_pieces: list[tuple[float, float]] = []
        for pa, pb in pieces:
            if rb <= pa or ra >= pb:
                next_pieces.append((pa, pb))
            else:
                if ra - pa >= min_piece:
                    next_pieces.append((pa, ra))
                if pb - rb >= min_piece:
                    next_pieces.append((rb, pb))
        pieces = next_pieces
        if not pieces:
            break
    return [(round(a, 2), round(b, 2)) for a, b in pieces if (b - a) >= min_piece]


def build_longform_timeline_plan(
    ordered_clips: list[dict[str, Any]],
    target_duration_sec: float = 300.0,
    auto_fit_duration: bool = False,
    aspect_ratio: str = "16:9",
    quality_preset: str = "auto_source",
    shot_jitter_sec: float = 0.0,
    target_shot_sec: float = 6.2,
    overview_enabled: bool = False,
    overview_duration_sec: float = 5.0,
    overview_mode: str = "trailer_montage",
    trailer_enabled: bool = False,
    trailer_clips: list[dict[str, Any]] | None = None,
    trailer_duration_sec: float = 6.0,
    trailer_label: str = "TẬP TIẾP THEO",
    trailer_title: str = "",
    cache_dir: Path | str | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
    series_ending: dict[str, Any] | None = None,
    duck_distant: bool = False,
    flexible_audio: bool = False,
    close_duration: bool = False,
    external_insert_sec: float = 0.0,
    content_vibe: str = "",
    topic_note: str = "",
    golden_ai_fn: Any = None,
    disable_golden_moments: bool = False,
    max_clip_share_override: float | None = None,
) -> dict[str, Any]:
    """Slice raw clips into crisp chronological 4.5-8.5s vlog highlight cuts grouped into chapters."""
    if not ordered_clips:
        raise RuntimeError("Chưa có video thô nào trong 02_video_tho/ để dựng Timeline dài.")

    total_raw = sum(float(c.get("duration_sec") or 0.0) for c in ordered_clips)
    if auto_fit_duration or target_duration_sec <= 0:
        eff_target = max(55.0, min(1200.0, total_raw))
    else:
        eff_target = max(55.0, min(1200.0, float(target_duration_sec)))

    requested_total = eff_target if close_duration and not auto_fit_duration else None
    if requested_total is not None:
        # Title overlays the main footage. Only overview and trailer add timeline time.
        overhead = 0.0
        if overview_enabled:
            if overview_mode == "flash_cut":
                overhead = max(2.2, min(3.4, overview_duration_sec if overview_duration_sec <= 3.6 else 2.8))
            elif overview_mode in ("ae_hook_intro", "mihu_brand_intro"):
                overhead = max(3.0, min(4.0, overview_duration_sec if overview_duration_sec <= 4.2 else 3.5))
            else:
                overhead = max(3.5, min(7.0, overview_duration_sec))
        if trailer_enabled and trailer_clips:
            overhead += max(3.5, min(12.0, trailer_duration_sec))
        eff_target = max(15.0, eff_target - overhead - max(0.0, external_insert_sec))

    intel_by_path: dict[str, dict[str, Any]] = {}
    try:
        intel_by_path = analyze_project_media_intel(
            ordered_clips,
            cache_dir=cache_dir,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            classify_quiet_speech=duck_distant,
        )
    except Exception as exc:
        if type(exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(exc):
            raise
        intel_by_path = {}

    source_rules = {str(c["abs_path"]): c.get("clip_rule") or {} for c in ordered_clips if c.get("clip_rule")}
    intel_by_path = {name: filter_intel(entry, source_rules.get(name)) for name, entry in intel_by_path.items()}
    intel_by_path = {name: {**entry, "speech_segments": foreground_phrases(entry)}
                     for name, entry in intel_by_path.items()}
    working_clips = list(ordered_clips)
    if duck_distant or flexible_audio:
        for name, entry in intel_by_path.items():
            rule = source_rules.get(name, {})
            mode = rule.get("mode", "inherit")
            if flexible_audio and mode in ("inherit", "lower"):
                # Preserve transcript evidence for storytelling independently of voice placement.
                intel_by_path[name] = {**entry, "overlay_source_windows": [
                    [a, b] for a, b, kind in entry.get("foreground_v2") or [] if kind != "melody"
                ] + [[row["start"], row["end"]] for row in entry.get("speech_segments") or []]}
            elif duck_distant and mode != "raw_full":
                intel_by_path[name] = auto_duck_background(entry)
    if total_raw >= eff_target * 1.15 and len(working_clips) >= 3 and intel_by_path:
        non_trash = [
            c for c in working_clips
            if not bool((intel_by_path.get(str(c.get("abs_path") or "")) or {}).get("is_trash"))
        ]
        if len(non_trash) >= max(2, int(math.ceil(len(working_clips) * 0.5))):
            working_clips = non_trash

    # AI Must-Keep Golden Moment Finder: locate user-noted highlights (speech + singing/response)
    matched_golden_raw: list[dict[str, Any]] = []
    if not disable_golden_moments and str(topic_note or "").strip() and intel_by_path:
        try:
            try:
                import golden_moments as _gm
            except ImportError:
                from scripts import golden_moments as _gm
            matched_golden_raw = _gm.find_golden_moments(
                ordered_clips, intel_by_path, topic_note, max_moments=2, ai_selector_fn=golden_ai_fn,
            )
            if matched_golden_raw:
                working_paths = {str(c.get("abs_path") or "") for c in working_clips}
                for gm in matched_golden_raw:
                    if gm["abs_path"] not in working_paths:
                        orig_c = next((c for c in ordered_clips if str(c.get("abs_path") or "") == gm["abs_path"]), None)
                        if orig_c is not None:
                            working_clips.append(orig_c)
                            working_paths.add(gm["abs_path"])
                working_clips.sort(key=lambda x: int(x.get("order") or 0))
        except Exception:
            matched_golden_raw = []
    total_raw_working = sum(float(c.get("duration_sec") or 0.0) for c in working_clips)

    target_w, target_h, quality_label = resolve_target_resolution(
        working_clips, aspect_ratio=aspect_ratio, quality_preset=quality_preset
    )
    segments: list[dict[str, Any]] = []

    # Explicit per-source preferences never impose a master duration.
    manual_cuts = any(r.get("cut") in ("highlights","15","30","60") for r in source_rules.values())
    if requested_total is not None or total_raw_working >= eff_target * 0.92 or manual_cuts:
        ratio = eff_target / max(1.0, total_raw_working)
        if requested_total is not None:
            ratio = min(1.0, ratio)
        shot_step = max(1.6, min(9.0, float(target_shot_sec or 6.2)))
        min_alloc = max(1.75, min(3.5, round(shot_step * 0.84, 2)))
        apply_dom_cap = len(working_clips) >= 8
        share_cap = max(0.08, min(0.20, float(max_clip_share_override or 0.12)))
        cap_ceiling = 11.0 if max_clip_share_override is not None else 14.0
        per_clip_cap_sec = max(min_alloc * 2.0, min(cap_ceiling, round(eff_target * share_cap, 2)))
        max_shots_per_clip = 3 if max_clip_share_override is not None else 4
        if apply_dom_cap:
            # 2-pass water-filling: redistribute excess budget from capped long clips to other clips
            max_ratio = 1.0 if requested_total is not None else 2.0
            for _ in range(3):
                used_est = 0.0
                uncapped_raw = 0.0
                for _wc in working_clips:
                    _wd = float(_wc["duration_sec"])
                    _wcut = (_wc.get("clip_rule") or {}).get("cut", "auto")
                    _wa = max(min_alloc, min(_wd, _wd * ratio))
                    if _wcut in ("15", "30", "60"):
                        _wa = min(_wa, float(_wcut))
                    if _wcut == "auto" and _wa >= per_clip_cap_sec - 1e-6:
                        used_est += per_clip_cap_sec
                    elif _wcut in ("15", "30", "60") and _wa >= float(_wcut) - 1e-6:
                        used_est += float(_wcut)
                    else:
                        uncapped_raw += _wd
                rem_target = eff_target - used_est
                if uncapped_raw <= 1.0 or rem_target <= 0.0:
                    break
                new_ratio = max(ratio, min(max_ratio, rem_target / uncapped_raw))
                if abs(new_ratio - ratio) < 0.01:
                    break
                ratio = new_ratio
        for c in working_clips:
            c_dur = float(c["duration_sec"])
            alloc_dur = max(min_alloc, min(c_dur, c_dur * ratio))
            cut = (c.get("clip_rule") or {}).get("cut", "auto")
            if cut in ("15", "30", "60"):
                alloc_dur = min(alloc_dur, float(cut))
            elif apply_dom_cap and cut == "auto":
                alloc_dur = min(alloc_dur, per_clip_cap_sec)
            # Trim shaky camera start/stop edges on longer raw clips
            edge_trim = min(1.1, c_dur * 0.08) if c_dur > 10.0 else 0.0
            usable_start = edge_trim
            usable_end = max(usable_start + 1.0, c_dur - edge_trim)
            usable_span = usable_end - usable_start

            min_shot = max(1.5, shot_step * 0.65)
            max_shot = max(2.8 if shot_step <= 2.6 else 4.2, shot_step * 1.35)
            if alloc_dur <= max(4.2 if shot_step <= 2.6 else 6.5, shot_step * 1.4):
                n_shots = 1
            else:
                n_shots = max(2, int(round(alloc_dur / shot_step)))
            if apply_dom_cap and cut == "auto":
                n_shots = min(n_shots, max_shots_per_clip)

            per_shot = max(min_shot, min(max_shot, alloc_dur / n_shots))
            selections = None
            speech = (intel_by_path.get(str(c["abs_path"])) or {}).get("speech_segments") or []
            if (c_dur >= 45 or cut == "highlights") and n_shots > 1:
                per_shot = min(per_shot, usable_span / n_shots)
                if callable(progress_cb):
                    progress_cb(c["order"], len(ordered_clips), f"Tìm cảnh trong {c['rel_path']}")
                frames = vlog_cuts.source_samples(Path(c["abs_path"]), cache_dir, find_binary("ffmpeg"), cancel_event)
                if frames is not None and len(frames) >= c_dur * .9:
                    selections = vlog_cuts.select_shots(frames, usable_start, usable_span, n_shots, per_shot, speech)
                    adaptive = (
                        cut == "auto"
                        and len(working_clips) > 1
                        and (
                            (not auto_fit_duration and (c_dur > 600 or c_dur > total_raw_working * .30))
                            or (len(working_clips) >= 4 and c_dur >= 45.0 and n_shots >= 3)
                        )
                    )
                    if cut == "highlights" or adaptive:
                        picks = vlog_cuts.diverse_shots(frames, list(selections), speech)
                        if not picks and selections:
                            picks = list(selections)[:1]
                        if callable(progress_cb) and len(picks) < n_shots:
                            progress_cb(c["order"], len(ordered_clips),
                                        f"{c['rel_path']} · giữ {len(picks)}/{n_shots} cảnh sau lọc góc lặp")
                        selections, n_shots = iter(picks), len(picks)
            for si in range(n_shots):
                if selections is not None:
                    st, dur_s = next(selections)
                elif usable_span <= per_shot * n_shots + 0.5:
                    st = usable_start + si * (usable_span / n_shots)
                    dur_s = min(per_shot, usable_end - st)
                else:
                    slot = usable_span / n_shots
                    max_shift = max(0.0, slot - per_shot)
                    jitter = min(max_shift, max(0.0, float(shot_jitter_sec or 0.0)))
                    if jitter <= 0.05 and content_vibe and max_shift > 0.25:
                        # Give each vibe its own deterministic cut offset so multi-vibe batches don't share identical cuts
                        import hashlib as _vh
                        _v_hash = int(_vh.md5(f"{content_vibe}:{c['rel_path']}:{si}".encode("utf-8")).hexdigest()[:6], 16)
                        jitter = min(max_shift, ((_v_hash % 100) / 100.0) * max_shift * 0.85)
                    slot_st = usable_start + si * slot
                    slot_en = min(usable_end, slot_st + slot)
                    if jitter > 0.05:
                        st = min(usable_end - per_shot, slot_st + jitter)
                    else:
                        st = _pick_best_visual_start(Path(c["abs_path"]), slot_st, slot_en, per_shot)
                    dur_s = min(per_shot, usable_end - st)
                min_clip_sec = 1.6 if shot_step <= 2.6 else 2.5
                dur_s = round(max(1.6 if selections else min_clip_sec, dur_s), 2)
                en = round(min(c_dur, st + dur_s), 2)
                if en - st < 1.5:
                    continue
                _skip_r = (c.get("clip_rule") or {}).get("skip_ranges") or []
                for _ka, _kb in _subtract_skip_ranges(st, en, _skip_r, min_piece=1.2):
                    segments.append(
                        {
                            "index": len(segments) + 1,
                            "source": c["rel_path"],
                            "abs_path": c["abs_path"],
                            "clip_order": c["order"],
                            "start": round(_ka, 2),
                            "end": round(_kb, 2),
                            "duration": round(_kb - _ka, 2),
                            "clip_duration_sec": round(c_dur, 2),
                            "recorded_ts": float(c.get("recorded_ts") or 0.0),
                            "speed": 1.0,
                        }
                    )
    else:
        # Raw footage is shorter than target: cycle chronologically in highlight 5-8s shots
        needed = eff_target
        pass_idx = 0
        while needed > 1.5 and pass_idx < 8:
            pass_idx += 1
            for c in working_clips:
                if needed <= 1.2:
                    break
                c_dur = float(c["duration_sec"])
                n_shots = max(1, min(6, int(round(c_dur / 6.5))))
                shot_len = min(8.0, max(3.0, c_dur / n_shots), needed)
                sub_offset = ((pass_idx - 1) * 1.7) % max(0.5, c_dur - shot_len)
                for si in range(n_shots):
                    if needed <= 1.2:
                        break
                    st = round(min(max(0.0, c_dur - 2.0), sub_offset + si * (c_dur / n_shots)), 2)
                    use_dur = round(min(shot_len, c_dur - st, needed), 2)
                    if use_dur < 1.5:
                        continue
                    _skip_r = (c.get("clip_rule") or {}).get("skip_ranges") or []
                    for _ka, _kb in _subtract_skip_ranges(st, round(st + use_dur, 2), _skip_r, min_piece=1.2):
                        segments.append(
                            {
                                "index": len(segments) + 1,
                                "source": c["rel_path"],
                                "abs_path": c["abs_path"],
                                "clip_order": c["order"],
                                "start": round(_ka, 2),
                                "end": round(_kb, 2),
                                "duration": round(_kb - _ka, 2),
                                "clip_duration_sec": round(c_dur, 2),
                                "recorded_ts": float(c.get("recorded_ts") or 0.0),
                                "speed": 1.0,
                            }
                        )
                        needed -= (_kb - _ka)

    # Smart Cut: snap shot boundaries to nearby audio pauses & mark speech shots (fast FFmpeg silencedetect)
    try:
        _snap_segments_to_speech_pauses(segments, ffmpeg_bin=find_binary("ffmpeg"))
    except Exception:
        pass

    # Inject unbroken must_keep_golden segments (replacing any overlapping generic slices of the same clip)
    if matched_golden_raw:
        for gm in matched_golden_raw:
            gm_ap = str(gm["abs_path"])
            gm_st = float(gm["start_sec"])
            gm_en = float(gm["end_sec"])
            orig_c = next((c for c in ordered_clips if str(c.get("abs_path") or "") == gm_ap), None)
            if orig_c is None:
                continue
            c_dur = float(orig_c.get("duration_sec") or gm_en)
            gm_st = max(0.0, round(gm_st, 2))
            gm_en = min(c_dur, round(gm_en, 2))
            if eff_target <= 125.0:
                gm_cap = max(4.5, min(7.5, round(eff_target * 0.085, 2)))
                if (gm_en - gm_st) > gm_cap:
                    gm_en = round(min(c_dur, gm_st + gm_cap), 2)
            if gm_en <= gm_st + 1.0:
                continue
            new_segs: list[dict[str, Any]] = []
            inserted = False
            for s in segments:
                if str(s.get("abs_path") or "") == gm_ap:
                    s_st, s_en = float(s.get("start") or 0.0), float(s.get("end") or 0.0)
                    if s_en > gm_st - 0.5 and s_st < gm_en + 0.5:
                        if not inserted:
                            new_segs.append({
                                "index": 0,
                                "source": orig_c["rel_path"],
                                "abs_path": gm_ap,
                                "clip_order": int(orig_c.get("order") or 0),
                                "start": gm_st,
                                "end": gm_en,
                                "duration": round(gm_en - gm_st, 2),
                                "clip_duration_sec": round(c_dur, 2),
                                "recorded_ts": float(orig_c.get("recorded_ts") or 0.0),
                                "speed": 1.0,
                                "has_speech": True,
                                "keep_original_speech": True,
                                "must_keep_golden": True,
                                "force_raw_audio": True,
                                "golden_reason": gm.get("reason") or "Khoảnh khắc đắt giá",
                                "golden_transcript": gm.get("transcript") or "",
                                "golden_has_melody": bool(gm.get("has_melody")),
                            })
                            inserted = True
                        continue
                new_segs.append(s)
            if not inserted:
                new_segs.append({
                    "index": 0,
                    "source": orig_c["rel_path"],
                    "abs_path": gm_ap,
                    "clip_order": int(orig_c.get("order") or 0),
                    "start": gm_st,
                    "end": gm_en,
                    "duration": round(gm_en - gm_st, 2),
                    "clip_duration_sec": round(c_dur, 2),
                    "recorded_ts": float(orig_c.get("recorded_ts") or 0.0),
                    "speed": 1.0,
                    "has_speech": True,
                    "keep_original_speech": True,
                    "must_keep_golden": True,
                    "force_raw_audio": True,
                    "golden_reason": gm.get("reason") or "Khoảnh khắc đắt giá",
                    "golden_transcript": gm.get("transcript") or "",
                    "golden_has_melody": bool(gm.get("has_melody")),
                })
            new_segs.sort(key=lambda x: (int(x.get("clip_order") or 0), float(x.get("start") or 0.0)))
            segments = new_segs
        for i_g, s_g in enumerate(segments, 1):
            s_g["index"] = i_g

    for seg in segments:
        rule = source_rules.get(str(seg["abs_path"]), {})
        if rule.get("mode") == "off" or not rule.get("allow_ai", True) or rule.get("ranges"):
            seg["has_speech"] = False
            seg.pop("speech_windows_tl", None)
            seg.pop("keep_original_speech", None)

    # Audio-Visual First Phrase Preservation: prevent cutting mid-sentence (extend <= 2.2s when safe)
    if intel_by_path and segments:
        n_segs_i = len(segments)
        for i_seg, seg in enumerate(segments):
            ap = str(seg.get("abs_path") or "").strip()
            utterances = (intel_by_path.get(ap) or {}).get("speech_segments") or []
            if not utterances:
                continue
            if flexible_audio and source_rules.get(ap, {}).get("mode", "inherit") not in ("raw_full", "auto_duck"):
                continue
            st = float(seg.get("start") or 0.0)
            en = float(seg.get("end") or st)
            clip_dur = float(seg.get("clip_duration_sec") or en)
            upper_b = clip_dur if clip_dur > st else en
            if i_seg + 1 < n_segs_i:
                nxt = segments[i_seg + 1]
                if str(nxt.get("abs_path") or "").strip() == ap:
                    nxt_st = float(nxt.get("start") or 0.0)
                    if nxt_st > st:
                        upper_b = min(upper_b, nxt_st)
            best_en = en
            for utt in utterances:
                u_st = float(utt.get("start") or 0.0)
                u_en = float(utt.get("end") or u_st)
                if u_st < best_en - 0.12 < u_en:
                    cand_en = min(upper_b, u_en + 0.18)
                    if 0.05 < (cand_en - best_en) <= 2.2:
                        best_en = cand_en
            if best_en > en + 0.04:
                seg["end"] = round(best_en, 2)
                seg["duration"] = round(max(0.5, best_en - st), 2)

    # Respect explicit clip limits even after snapping to speech pauses.
    if manual_cuts:
        used, kept = {}, []
        for shot in segments:
            path = str(shot["abs_path"])
            cut = source_rules.get(path, {}).get("cut")
            if cut in ("15","30","60"):
                remaining = round(float(cut) - used.get(path, 0), 2)
                if remaining < 1.5:
                    continue
                shot["duration"] = min(remaining, shot["duration"])
                shot["end"] = round(shot["start"] + shot["duration"], 2)
                used[path] = used.get(path, 0) + shot["duration"]
            shot["index"] = len(kept) + 1
            kept.append(shot)
        segments = kept

    if requested_total is not None:
        # Remove whole low-value shots before chapters and narration are built.
        # Spoken material and explicit clip limits may justify a longer cut.
        total = sum(s["duration"] for s in segments)
        tolerance = max(5.0, requested_total / 12.0) if eff_target <= 68.0 else max(10.0, requested_total / 12.0)
        if total > eff_target + tolerance:
            from collections import Counter
            counts = Counter(str(s["abs_path"]) for s in segments)
            removable = {}
            phase_count = min(8, max(1, len(segments) // 6))
            phase_by_index = [i * phase_count // len(segments) for i in range(len(segments))]
            phase_sizes = Counter(phase_by_index)
            previous = list(range(-1, len(segments) - 1))
            following = list(range(1, len(segments) + 1))
            broll_seconds = 0.
            repeated_speech = set()
            for i, shot in enumerate(segments):
                path = str(shot["abs_path"])
                intel = intel_by_path.get(path, {})
                phrases = intel.get("speech_segments") or []
                detected = intel.get("foreground_v2")
                has_speech = shot.get("has_speech") if not (duck_distant or flexible_audio) or detected is None else any(
                    b > shot["start"] and a < shot["end"] for a, b, _ in detected)
                spoken = has_speech or any(p["start"] < shot["end"] and p["end"] > shot["start"] for p in phrases)
                rule = source_rules.get(path, {})
                if flexible_audio:
                    mode = rule.get("mode", "inherit")
                    spoken = mode == "raw_full" or (mode == "auto_duck" and (
                        spoken or not rule.get("allow_ai", True)))
                if not spoken:
                    broll_seconds += shot["duration"]
                if i in (0, len(segments) - 1) or shot.get("must_keep_golden") or rule.get("cut", "auto") != "auto" or rule.get("ranges"):
                    continue
                if spoken:
                    # Keep dialogue intact. Only a separated excerpt of a long source
                    # with several other appearances may leave the edit as a whole.
                    if not duck_distant or counts[path] < 4 or shot["clip_duration_sec"] < 60:
                        continue
                    neighbors = (segments[i-1], segments[i+1])
                    if any(str(n["abs_path"]) == path and n["start"] <= shot["end"] + 1.2
                           and n["end"] >= shot["start"] - 1.2 for n in neighbors):
                        continue
                    repeated_speech.add(i)
                _vis_q = float(
                    intel.get("visual_score")
                    or intel.get("energy_score")
                    or (min(100.0, float(intel.get("sharpness") or 0.0) * 0.5) + min(30.0, float(intel.get("brightness") or 0.0) * 0.2))
                )
                removable[i] = (path, bool(intel.get("is_trash")), shot["duration"], _vis_q)
            dropped = set()
            exchange_by_source = {}
            for i in repeated_speech:
                path, _, duration, _ = removable[i]
                exchange_by_source.setdefault(path, []).append(duration)
            exchange_budget = sum(
                sum(sorted(durations, reverse=True)[:max(0, counts[path] - 3)])
                for path, durations in exchange_by_source.items()
            )
            spoken_total = total - broll_seconds
            broll_budget = max(0., eff_target - spoken_total + exchange_budget,
                               min(eff_target * .20, exchange_budget * .65))
            broll_floor = min(broll_seconds, eff_target * .30, broll_budget) if duck_distant or flexible_audio else 0.
            duration_ceiling = max(eff_target + tolerance, spoken_total)
            while removable and total > eff_target + tolerance:
                i = min(removable, key=lambda j: (
                    not removable[j][1],
                    (1 if j in repeated_speech else
                     2 if broll_seconds - removable[j][2] < broll_floor else 0),
                    1 if counts[removable[j][0]] <= 1 else 0,
                    (round(removable[j][3], 1) if eff_target <= 68.0 else 0.0),
                    following[j] - previous[j],
                    -phase_sizes[phase_by_index[j]],
                    -counts[removable[j][0]],
                    -removable[j][2],
                    j,
                ))
                path, _, duration, _ = removable.pop(i)
                if total - duration < eff_target - tolerance:
                    continue
                if i in repeated_speech:
                    if counts[path] <= 3:
                        continue
                else:
                    if broll_seconds - duration < broll_floor and total <= duration_ceiling:
                        continue
                    broll_seconds -= duration
                following[previous[i]] = following[i]
                previous[following[i]] = previous[i]
                counts[path] -= 1
                phase_sizes[phase_by_index[i]] -= 1
                dropped.add(i)
                total -= duration
            segments = [s for i, s in enumerate(segments) if i not in dropped]
            for i, shot in enumerate(segments, 1):
                shot["index"] = i

    for pos, shot in enumerate(segments):
        intel = intel_by_path.get(str(shot["abs_path"])) or {}
        foreground = intel.get("foreground_v2")
        if flexible_audio:
            rule = source_rules.get(str(shot["abs_path"]), {})
            mode = rule.get("mode", "inherit")
            if mode in ("auto_duck", "raw_full") and not rule.get("allow_ai", True):
                # Keep undisclosed source speech audible without adding it to AI context.
                foreground = [[a, b, "voice"] for a, b in free_windows(
                    rule.get("ranges", []), shot["start"], shot["clip_duration_sec"])]
            source_overlay = intel.get("overlay_source_windows", [])
            if mode == "lower" and intel.get("has_audio"):
                source_overlay = free_windows(rule.get("ranges", []), shot["start"], shot["end"])
            overlay = [[max(a, shot["start"]), min(b, shot["end"])]
                       for a, b in source_overlay
                       if min(b, shot["end"]) > max(a, shot["start"])]
            if overlay:
                shot["overlay_source_windows"] = overlay
        noisy_boundary = shot.pop("next_audio_sec", shot["clip_duration_sec"])
        boundary = noisy_boundary if foreground is None else shot["clip_duration_sec"]
        if foreground is not None:
            shot["has_speech"] = False
            for left, right, kind in foreground:
                if right > shot["end"]:
                    boundary = min(boundary, left)
                a, b = max(shot["start"], left), min(shot["end"], right)
                if b-a > .3:
                    shot.setdefault("foreground", []).append([a, b, kind])
                    shot["has_speech"] = True
        if pos+1 < len(segments) and segments[pos+1]["abs_path"] == shot["abs_path"]:
            boundary = min(boundary, segments[pos+1]["start"])
        for phrase in (intel_by_path.get(str(shot["abs_path"])) or {}).get("speech_segments") or []:
            if phrase["end"] > shot["end"]:
                boundary = min(boundary, phrase["start"])
        limited = source_rules.get(str(shot["abs_path"]), {}).get("cut") in ("15","30","60")
        shot["hold_room"] = 0 if limited else max(0, round(boundary - shot["end"], 2))

    # Assign timeline timestamps and clean Chapters
    cursor = 0.0
    for seg in segments:
        seg["timeline_start"] = round(cursor, 2)
        cursor += float(seg["duration"])
        seg["timeline_end"] = round(cursor, 2)
        ap = str(seg.get("abs_path") or "").strip()
        utterances = (intel_by_path.get(ap) or {}).get("speech_segments") or []
        if utterances:
            st = float(seg.get("start") or 0.0)
            en = float(seg.get("end") or st)
            tl_st = float(seg["timeline_start"])
            seg_dur = max(0.1, float(seg["duration"]))
            ov_windows: list[list[float]] = []
            ov_texts: list[str] = []
            ov_items: list[dict[str, Any]] = []
            ov_speech_sec = 0.0
            for utt in utterances:
                u_st = float(utt.get("start") or 0.0)
                u_en = float(utt.get("end") or u_st)
                ov_s = max(st, u_st)
                ov_e = min(en, u_en)
                if ov_e - ov_s >= 0.35:
                    ov_speech_sec += ov_e - ov_s
                    ov_windows.append([
                        round(tl_st + (ov_s - st), 2),
                        round(tl_st + (ov_e - st), 2),
                    ])
                    u_txt = str(utt.get("text") or "").strip()
                    if u_txt:
                        ov_texts.append(u_txt)
                        u_dur = max(0.2, u_en - u_st)
                        is_full = bool(
                            u_st >= st - 0.18
                            and u_en <= en + 0.18
                            and (ov_e - ov_s) >= 0.85 * u_dur
                        )
                        ov_items.append({
                            "rel_start": round(ov_s - st, 2),
                            "rel_end": round(ov_e - st, 2),
                            "text": u_txt,
                            "full": is_full,
                        })
            if ov_items:
                seg["speech_items"] = ov_items
            if ov_windows:
                seg["speech_windows_tl"] = ov_windows
                seg["speech_text"] = " ".join(ov_texts)[:280]
                if ov_speech_sec >= 0.7 or ov_speech_sec >= 0.25 * seg_dur:
                    seg["has_speech"] = True
                    seg["keep_original_speech"] = True

        if seg.get("foreground"):
            seg["keep_original_speech"] = True
            for left, right, _ in seg["foreground"]:
                seg.setdefault("speech_windows_tl", []).append([
                    round(seg["timeline_start"] + t - seg["start"], 3) for t in (left, right)
                ])

    golden_moments_tl: list[dict[str, Any]] = []
    for seg in segments:
        if seg.get("must_keep_golden"):
            gm_tl_st = round(float(seg["timeline_start"]), 2)
            gm_tl_en = round(float(seg["timeline_end"]), 2)
            seg["keep_original_speech"] = True
            seg["has_speech"] = True
            seg.setdefault("speech_windows_tl", []).append([gm_tl_st, gm_tl_en])
            golden_moments_tl.append({
                "abs_path": seg["abs_path"],
                "source": seg.get("source", ""),
                "start_sec": seg["start"],
                "end_sec": seg["end"],
                "tl_start": gm_tl_st,
                "tl_end": gm_tl_en,
                "duration_sec": round(gm_tl_en - gm_tl_st, 2),
                "reason": seg.get("golden_reason") or "Khoảnh khắc đắt giá",
                "transcript": seg.get("golden_transcript") or "",
                "has_melody": bool(seg.get("golden_has_melody")),
            })

    actual_total = round(cursor, 2)
    if actual_total <= 68.0:
        num_chapters = 2
    elif actual_total <= 105.0:
        num_chapters = 2 if len(segments) < 6 else 3
    else:
        num_chapters = min(6, max(3, int(round(actual_total / 60.0))))
    num_chapters = min(num_chapters, max(1, len(segments)))
    chapter_len_target = actual_total / float(num_chapters)

    chapters: list[dict[str, Any]] = []
    cur_chap = 1
    chap_start = 0.0
    chap_shots: list[dict[str, Any]] = []
    for si, seg in enumerate(segments):
        should_split = (
            cur_chap < num_chapters
            and chap_shots
            and float(seg["timeline_start"]) >= cur_chap * chapter_len_target
            and (len(segments) - si) >= (num_chapters - cur_chap)
        )
        if should_split:
            chapters.append(
                {
                    "index": cur_chap,
                    "start_sec": round(chap_start, 2),
                    "end_sec": round(float(chap_shots[-1]["timeline_end"]), 2),
                    "shot_count": len(chap_shots),
                    "lead_clip": chap_shots[0]["abs_path"],
                    "lead_duration": float(chap_shots[0]["duration"]),
                }
            )
            cur_chap += 1
            chap_start = float(seg["timeline_start"])
            chap_shots = []
        seg["chapter_index"] = cur_chap
        seg["is_chapter_start"] = len(chap_shots) == 0
        chap_shots.append(seg)

    if chap_shots:
        chapters.append(
            {
                "index": cur_chap,
                "start_sec": round(chap_start, 2),
                "end_sec": round(actual_total, 2),
                "shot_count": len(chap_shots),
                "lead_clip": chap_shots[0]["abs_path"],
                "lead_duration": float(chap_shots[0]["duration"]),
            }
        )

    main_start = 0.0
    main_end = actual_total
    # Escalating Climax Pacing: tighten the climax band (58%–last 2 shots) slightly for high-energy vibes
    _climax_vibes = ("couple_debate", "pov_comedy", "detective_mystery", "movie_recap", "vlog_genz")
    _escalated_climax = False
    if str(content_vibe or "").strip().lower() in _climax_vibes and len(segments) >= 12:
        _clx_lo = max(2, int(len(segments) * 0.58))
        _clx_hi = max(_clx_lo, len(segments) - 2)
        _any_shrunk = False
        for _ci in range(_clx_lo, _clx_hi):
            _cs = segments[_ci]
            if _cs.get("must_keep_golden"):
                continue
            _cd = float(_cs.get("duration") or 0.0)
            if _cd > 1.35:
                _new_d = round(max(1.25, _cd * 0.86), 2)
                if _new_d < _cd - 0.05:
                    _cs["duration"] = _new_d
                    _any_shrunk = True
        if _any_shrunk:
            _escalated_climax = True
            _pk_cur = 0.0
            _ch_bounds: dict[int, list[float]] = {}
            for _cs in segments:
                _old_ts = float(_cs.get("timeline_start") or 0.0)
                _cs["timeline_start"] = round(_pk_cur, 2)
                _cd = float(_cs.get("duration") or 0.0)
                _pk_cur += _cd
                _cs["timeline_end"] = round(_pk_cur, 2)
                if _cs.get("speech_windows_tl"):
                    _delta = _cs["timeline_start"] - _old_ts
                    _cs["speech_windows_tl"] = [
                        [round(max(_cs["timeline_start"], l + _delta), 2), round(min(_cs["timeline_end"], r + _delta), 2)]
                        for l, r in _cs["speech_windows_tl"]
                        if min(_cs["timeline_end"], r + _delta) > max(_cs["timeline_start"], l + _delta)
                    ]
                _ch_i = int(_cs.get("chapter_index") or 1)
                if _ch_i not in _ch_bounds:
                    _ch_bounds[_ch_i] = [_cs["timeline_start"], _cs["timeline_end"]]
                else:
                    _ch_bounds[_ch_i][1] = _cs["timeline_end"]
            for _ch in chapters:
                _ci_k = int(_ch.get("index") or _ch.get("chapter_index") or 1)
                if _ci_k in _ch_bounds:
                    _ch["start_sec"], _ch["end_sec"] = _ch_bounds[_ci_k]
            actual_total = round(_pk_cur, 2)

    overview_window: list[float] | None = None
    trailer_window: list[float] | None = None
    overview_mode_clean = str(overview_mode or "trailer_montage").strip().lower()
    if overview_mode_clean not in ("flash_cut", "trailer_montage", "ae_hook_intro", "mihu_brand_intro"):
        overview_mode_clean = "trailer_montage"

    if bool(overview_enabled) and segments:
        _visual_score_cache: dict[tuple[str, float], float] = {}

        def _get_seg_vis_score(seg_obj: dict[str, Any], offset_sec: float) -> float:
            ap = str(seg_obj.get("abs_path") or "")
            k = (ap, round(float(offset_sec), 1))
            if k not in _visual_score_cache:
                _visual_score_cache[k] = _score_segment_visual_quality(ap, float(offset_sec))
            return _visual_score_cache[k]

        ov_picks: list[dict[str, Any]] = []
        if overview_mode_clean == "flash_cut":
            ov_target_raw = float(overview_duration_sec or 2.8)
            ov_target = max(2.2, min(3.4, ov_target_raw if ov_target_raw <= 3.6 else 2.8))
            n_ov = max(5, min(7, int(round(ov_target / 0.43))))
            ov_per = max(0.36, min(0.50, round(ov_target / float(n_ov), 2)))
            bucket_n = len(segments) / float(max(1, n_ov))
            used_keys: set[tuple[str, float]] = set()
            ov_picks = []
            # Tease the first must-keep golden moment in trailer_montage opening hook
            _gm_seg_ov = next((s for s in segments if s.get("must_keep_golden")), None)
            if _gm_seg_ov is not None:
                _gm_ov_st = float(_gm_seg_ov.get("start") or 0.0)
                _gm_ov_dur = round(min(2.4, max(1.3, float(_gm_seg_ov.get("duration") or 2.0))), 2)
                ov_picks.append({
                    "source": _gm_seg_ov.get("source", ""),
                    "abs_path": _gm_seg_ov["abs_path"],
                    "start": round(_gm_ov_st, 2),
                    "duration": _gm_ov_dur,
                    "timeline_start": 0.0,
                    "timeline_end": 0.0,
                    "chapter_index": 0,
                    "is_chapter_start": True,
                    "is_overview": True,
                    "is_golden_hook": True,
                })
            for oi in range(max(1, n_ov - len(ov_picks))):
                b_lo = min(len(segments) - 1, int(oi * bucket_n))
                b_hi = min(len(segments), max(b_lo + 1, int((oi + 1) * bucket_n)))
                cand_idxs = list(range(b_lo, b_hi))
                if len(cand_idxs) > 3:
                    step_c = max(1, len(cand_idxs) // 3)
                    cand_idxs = [cand_idxs[0], cand_idxs[len(cand_idxs) // 2], cand_idxs[-1]]
                best_seg = segments[cand_idxs[0]]
                best_st = float(best_seg.get("start") or 0.0)
                best_score = -1.0
                for j in cand_idxs:
                    cs = segments[j]
                    c_dur = max(0.25, float(cs.get("duration") or 1.0))
                    c_st = float(cs.get("start") or 0.0) + min(0.65, c_dur * 0.28)
                    c_st = max(0.0, min(c_st, float(cs.get("start") or 0.0) + max(0.0, c_dur - ov_per - 0.05)))
                    sc_v = _get_seg_vis_score(cs, c_st)
                    if cs.get("has_speech"):
                        sc_v += 4.0
                    key_u = (str(cs.get("abs_path") or ""), round(c_st, 1))
                    if key_u in used_keys:
                        sc_v -= 25.0
                    if sc_v > best_score:
                        best_score = sc_v
                        best_seg = cs
                        best_st = c_st
                # Offset slightly if same clip got picked due to very few segments
                key_u = (str(best_seg.get("abs_path") or ""), round(best_st, 1))
                if key_u in used_keys:
                    alt_st = best_st + max(0.35, float(best_seg.get("duration") or 1.0) * 0.3)
                    max_allowed = float(best_seg.get("start") or 0.0) + max(0.0, float(best_seg.get("duration") or 1.0) - ov_per - 0.05)
                    if alt_st <= max_allowed:
                        best_st = alt_st
                used_keys.add((str(best_seg.get("abs_path") or ""), round(best_st, 1)))
                ov_dur_s = min(ov_per, max(0.32, float(best_seg.get("duration") or ov_per)))
                ov_picks.append(
                    {
                        "source": best_seg.get("source", ""),
                        "abs_path": best_seg["abs_path"],
                        "start": round(best_st, 2),
                        "duration": round(ov_dur_s, 2),
                        "timeline_start": 0.0,
                        "timeline_end": 0.0,
                        "chapter_index": 0,
                        "is_chapter_start": oi == 0,
                        "is_overview": True,
                        "is_flash_cut": True,
                    }
                )
        else:
            ov_target = max(3.5, min(7.0, float(overview_duration_sec or 5.0)))
            if float(target_shot_sec or 5.0) <= 3.5:
                ov_target = min(ov_target, 3.6)
            _is_rapid_hook_vibe = str(content_vibe or "").strip().lower() in (
                "pov_comedy", "vlog_genz", "couple_debate",
            )
            if _is_rapid_hook_vibe and len(segments) >= 5:
                ov_target = min(ov_target, 3.2)
                n_ov = min(len(segments), 5)
            else:
                n_ov = min(len(segments), max(3, min(4, int(round(ov_target / 1.35)))))
            ov_per = round(ov_target / max(1, n_ov), 2)
            bucket_n = len(segments) / float(max(1, n_ov))
            ov_picks = []
            # Tease the first must-keep golden moment in trailer_montage opening hook
            _gm_seg_ov = next((s for s in segments if s.get("must_keep_golden")), None)
            if _gm_seg_ov is not None:
                _gm_ov_st = float(_gm_seg_ov.get("start") or 0.0)
                _gm_ov_dur = round(min(2.4, max(1.3, float(_gm_seg_ov.get("duration") or 2.0))), 2)
                ov_picks.append({
                    "source": _gm_seg_ov.get("source", ""),
                    "abs_path": _gm_seg_ov["abs_path"],
                    "start": round(_gm_ov_st, 2),
                    "duration": _gm_ov_dur,
                    "timeline_start": 0.0,
                    "timeline_end": 0.0,
                    "chapter_index": 0,
                    "is_chapter_start": True,
                    "is_overview": True,
                    "is_golden_hook": True,
                })
            _used_ov_paths = {str(p.get("abs_path") or "") for p in ov_picks}
            for oi in range(max(1, n_ov - len(ov_picks))):
                if oi == 0 and not ov_picks and len(segments) >= 6:
                    # Visual Hook-First: Flash-Forward Shot #1 from climax band (50%–92%)
                    c_lo = max(1, int(len(segments) * 0.50))
                    c_hi = min(len(segments), max(c_lo + 1, int(len(segments) * 0.92)))
                    cand_idxs = list(range(c_lo, c_hi))
                    if len(cand_idxs) > 6:
                        step_cl = max(1, len(cand_idxs) // 6)
                        cand_idxs = cand_idxs[::step_cl][:6]
                    is_climax_pick = True
                else:
                    b_lo = int(oi * bucket_n)
                    b_hi = min(len(segments), max(b_lo + 1, int((oi + 1) * bucket_n)))
                    cand_idxs = list(range(b_lo, b_hi))
                    if len(cand_idxs) > 4:
                        cand_idxs = [
                            cand_idxs[0],
                            cand_idxs[len(cand_idxs) // 3],
                            cand_idxs[(2 * len(cand_idxs)) // 3],
                            cand_idxs[-1],
                        ]
                    is_climax_pick = False
                best_seg = segments[cand_idxs[0]]
                best_score = -1.0
                _want_face_all = str(content_vibe or "").strip().lower() in (
                    "pov_comedy", "vlog_genz", "couple_debate",
                )
                for j in cand_idxs:
                    cs = segments[j]
                    c_st = float(cs.get("start") or 0.0) + min(0.5, float(cs.get("duration") or 1.0) * 0.2)
                    bonus_sp = 6.0 if cs.get("has_speech") else 0.0
                    bonus_face = _score_frame_has_face(str(cs.get("abs_path") or ""), c_st) if (is_climax_pick or _want_face_all) else 0.0
                    pen_dup = -25.0 if str(cs.get("abs_path") or "") in _used_ov_paths else 0.0
                    sc_v = _get_seg_vis_score(cs, c_st) + bonus_sp + bonus_face + pen_dup
                    if sc_v > best_score:
                        best_score = sc_v
                        best_seg = cs
                _used_ov_paths.add(str(best_seg.get("abs_path") or ""))
                ov_start_in_clip = float(best_seg.get("start") or 0.0)
                ov_dur_s = min(ov_per, max(1.1, float(best_seg.get("duration") or ov_per)))
                ov_picks.append(
                    {
                        "source": best_seg.get("source", ""),
                        "abs_path": best_seg["abs_path"],
                        "start": round(ov_start_in_clip, 2),
                        "duration": round(ov_dur_s, 2),
                        "timeline_start": 0.0,
                        "timeline_end": 0.0,
                        "chapter_index": 0,
                        "is_chapter_start": oi == 0,
                        "is_overview": True,
                        "is_flash_cut": False,
                        **({"is_climax_hook": True} if is_climax_pick else {}),
                    }
                )
        ov_cur = 0.0
        for s in ov_picks:
            s["timeline_start"] = round(ov_cur, 2)
            ov_cur += float(s["duration"])
            s["timeline_end"] = round(ov_cur, 2)
        ov_total = round(ov_cur, 2)
        for s in segments:
            s["timeline_start"] = round(float(s["timeline_start"]) + ov_total, 2)
            s["timeline_end"] = round(float(s["timeline_end"]) + ov_total, 2)
            if s.get("speech_windows_tl"):
                s["speech_windows_tl"] = [
                    [round(left + ov_total, 2), round(right + ov_total, 2)]
                    for left, right in s["speech_windows_tl"]
                ]
        for ch in chapters:
            ch["start_sec"] = round(float(ch["start_sec"]) + ov_total, 2)
            ch["end_sec"] = round(float(ch["end_sec"]) + ov_total, 2)
        segments = ov_picks + segments
        overview_window = [0.0, ov_total]
        main_start = ov_total
        main_end = round(actual_total + ov_total, 2)
        actual_total = main_end

    if bool(trailer_enabled):
        tr_target = max(3.5, min(12.0, float(trailer_duration_sec or 6.0)))
        tr_src_clips = list(trailer_clips or [])
        tr_picks: list[dict[str, Any]] = []
        if tr_src_clips:
            n_tr = min(3, len(tr_src_clips))
            tr_per = round(tr_target / n_tr, 2)
            for ti in range(n_tr):
                ci = min(len(tr_src_clips) - 1, int(round(ti * (len(tr_src_clips) - 1) / max(1, n_tr - 1)))) if n_tr > 1 else 0
                tc = tr_src_clips[ci]
                tc_dur = float(tc.get("duration_sec") or 4.0)
                st_in = float(tc.get("trailer_start_sec", min(tc_dur * 0.2, max(0.0, tc_dur - tr_per))))
                dur_t = round(float(tc.get("trailer_span_sec", min(tr_per, tc_dur - st_in))), 2)
                tr_picks.append(
                    {
                        "source": str(tc.get("rel_path") or tc.get("name") or ""),
                        "abs_path": str(tc["abs_path"]),
                        "start": st_in,
                        "duration": dur_t,
                        "timeline_start": 0.0,
                        "timeline_end": 0.0,
                        "chapter_index": 999,
                        "is_chapter_start": ti == 0,
                        "is_trailer": True,
                    }
                )
        if tr_picks:
            tr_start = round(actual_total, 2)
            tr_cur = tr_start
            for s in tr_picks:
                s["timeline_start"] = round(tr_cur, 2)
                tr_cur += float(s["duration"])
                s["timeline_end"] = round(tr_cur, 2)
            tr_end = round(tr_cur, 2)
            segments.extend(tr_picks)
            trailer_window = [tr_start, tr_end]
            actual_total = tr_end

    # Build token-budgeted chronological speech summary across chapters (max 28 entries)
    media_intel_summary: list[dict[str, Any]] = []
    per_chap_cap = 5
    chap_seen_cnt: dict[int, int] = {}
    for seg in segments:
        if not seg.get("speech_windows_tl") or not seg.get("speech_text"):
            continue
        c_idx = int(seg.get("chapter_index") or 1)
        if chap_seen_cnt.get(c_idx, 0) >= per_chap_cap:
            continue
        wins = seg.get("speech_windows_tl") or []
        t_st = float(wins[0][0]) if wins else float(seg.get("timeline_start") or 0.0)
        t_en = float(wins[-1][1]) if wins else float(seg.get("timeline_end") or t_st)
        media_intel_summary.append(
            {
                "chapter_index": c_idx,
                "timeline_sec": round(t_st, 2),
                "end_sec": round(t_en, 2),
                "clip_name": Path(str(seg.get("source") or seg.get("abs_path") or "")).name,
                "text": str(seg.get("speech_text") or "")[:180],
            }
        )
        chap_seen_cnt[c_idx] = chap_seen_cnt.get(c_idx, 0) + 1
        if len(media_intel_summary) >= 28:
            break

    return {
        "mode": "long_vlog",
        **({"flexible_audio": True, "flexible_audio_version": 3, "clip_rules": source_rules} if flexible_audio else {}),
        "aspect_ratio": aspect_ratio,
        "quality_preset": quality_preset,
        "quality_label": quality_label,
        "target_resolution": [target_w, target_h],
        "target_duration_sec": actual_total,
        "raw_total_duration_sec": round(total_raw, 2),
        "requested_main_sec": eff_target,
        "requested_total_sec": requested_total,
        "estimated_external_insert_sec": external_insert_sec if requested_total is not None else 0,
        "main_window": [round(main_start, 2), round(main_end, 2)],
        "overview_window": overview_window,
        "overview_mode": overview_mode_clean,
        "trailer_window": trailer_window,
        **({"golden_moments": golden_moments_tl} if golden_moments_tl else {}),
        "series_ending": series_ending,
        "trailer_label": (
            (lambda s: s if len(s) <= 84 else (s[:84].rsplit(" ", 1)[0] or s[:84]))(
                str(trailer_label or "TẬP TIẾP THEO").strip()
            )
        ),
        "trailer_title": str(trailer_title or "").strip()[:84],
        "segments": segments,
        "chapters": chapters,
        "media_intel_summary": media_intel_summary,
        "trash_skipped_count": max(0, len(ordered_clips) - len(working_clips)),
    }


def _extract_clip_preview_frame_b64(clip_abs_path: str, duration_sec: float, seek_sec: float | None = None) -> str:
    """Grab 1 lightweight 360px JPEG frame at seek_sec (or 35% of clip duration) as base64 for AI vision."""
    ffmpeg_bin = find_binary("ffmpeg")
    seek_t = round(max(0.0, float(seek_sec)) if seek_sec is not None else max(0.0, float(duration_sec or 1.0) * 0.35), 2)
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{seek_t:.2f}",
                "-i",
                str(clip_abs_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=360:-1",
                "-f",
                "image2",
                "-c:v",
                "mjpeg",
                "pipe:1",
            ],
            capture_output=True,
            timeout=12,
        )
        if proc.returncode == 0 and proc.stdout:
            return base64.b64encode(proc.stdout).decode("ascii")
    except Exception:
        pass
    return ""


def _extract_clip_preview_frame_jpg(
    clip_abs_path: str,
    duration_sec: float,
    out_jpg: Path,
    seek_sec: float | None = None,
) -> bool:
    """Save 1 lightweight 480px JPEG frame at seek_sec (or 35% of clip duration) to disk for agy CLI vision."""
    ffmpeg_bin = find_binary("ffmpeg")
    seek_t = round(max(0.0, float(seek_sec)) if seek_sec is not None else max(0.0, float(duration_sec or 1.0) * 0.35), 2)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{seek_t:.2f}",
                "-i",
                str(clip_abs_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=480:-1",
                str(out_jpg),
            ],
            capture_output=True,
            timeout=12,
        )
        return proc.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size > 200
    except Exception:
        return False


def _build_chapter_contact_sheet_jpg(
    specs: list[dict[str, Any]],
    out_sheet_jpg: Path,
) -> bool:
    """Stitch up to 4 chapter frames into a single 2x2 labeled contact sheet JPG to cut CLI Vision calls 4x."""
    if not specs:
        return False
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return False

    tiles: list[tuple[dict[str, Any], Image.Image]] = []
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        for idx, sp in enumerate(specs[:4], start=1):
            tmp_jpg = td_p / f"tile_{idx}.jpg"
            if _extract_clip_preview_frame_jpg(
                str(sp.get("abs_path") or ""),
                float(sp.get("duration_sec") or 2.0),
                tmp_jpg,
                seek_sec=sp.get("seek_sec"),
            ):
                try:
                    with Image.open(tmp_jpg) as im:
                        tiles.append((sp, im.convert("RGB")))
                except Exception:
                    pass
    if not tiles:
        return False

    tile_w, tile_h = 480, 270
    cols = 2 if len(tiles) >= 2 else 1
    rows = 2 if len(tiles) >= 3 else 1
    sheet = Image.new("RGB", (tile_w * cols, tile_h * rows), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)

    for i, (sp, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x0, y0 = c * tile_w, r * tile_h
        im_fit = im.copy()
        im_fit.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        ox = x0 + (tile_w - im_fit.width) // 2
        oy = y0 + (tile_h - im_fit.height) // 2
        sheet.paste(im_fit, (ox, oy))
        lbl = (
            f"{sp.get('frame_id', f'F{i+1:02d}')} | Ch{sp.get('chapter_index', 1)} "
            f"{float(sp.get('tl_start', 0.0)):.0f}s-{float(sp.get('tl_end', 4.0)):.0f}s"
        )
        draw.rectangle([x0 + 6, y0 + 6, x0 + min(tile_w - 6, 8 + len(lbl) * 7), y0 + 26], fill=(0, 0, 0))
        draw.text((x0 + 10, y0 + 10), lbl, fill=(255, 229, 92))

    out_sheet_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_sheet_jpg), format="JPEG", quality=86)
    return out_sheet_jpg.exists() and out_sheet_jpg.stat().st_size > 1024


def _build_batch_contact_sheets(
    specs: list[dict[str, Any]],
    preview_dir: Path,
    max_sheets: int = 2,
) -> list[dict[str, Any]]:
    """Build labelled sheets, sharing the frame budget across chapters."""
    if not specs:
        return []
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return []

    preview_dir.mkdir(parents=True, exist_ok=True)
    chapters: dict[int, list[dict[str, Any]]] = {}
    for spec in specs:
        chapters.setdefault(spec.get("chapter_index", 1), []).append(spec)
    budget = max(16, len(chapters))
    chosen = [
        id(group[depth]) for depth in range(max(map(len, chapters.values())))
        for group in chapters.values() if depth < len(group)
    ][:budget]
    selected = set(chosen)
    trimmed = [spec for spec in specs if id(spec) in selected]
    n_sheets = max(1, min(max_sheets, 2), math.ceil(len(trimmed) / 8)) if len(trimmed) > 8 else 1
    size = math.ceil(len(trimmed) / n_sheets)
    chunks = [trimmed[i:i + size] for i in range(0, len(trimmed), size)]

    results: list[dict[str, Any]] = []
    for s_idx, chunk in enumerate(chunks, start=1):
        if not chunk:
            continue
        tiles: list[tuple[dict[str, Any], Image.Image]] = []
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            for idx, sp in enumerate(chunk, start=1):
                tmp_jpg = td_p / f"tile_{idx}.jpg"
                if _extract_clip_preview_frame_jpg(
                    str(sp.get("abs_path") or ""),
                    float(sp.get("duration_sec") or 2.0),
                    tmp_jpg,
                    seek_sec=sp.get("seek_sec"),
                ):
                    try:
                        with Image.open(tmp_jpg) as im:
                            tiles.append((sp, im.convert("RGB")))
                    except Exception:
                        pass
        if not tiles:
            continue

        tile_w, tile_h = 440, 248
        cols = 3 if len(tiles) >= 5 else (2 if len(tiles) >= 2 else 1)
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (tile_w * cols, tile_h * rows), (18, 18, 22))
        draw = ImageDraw.Draw(sheet)

        for i, (sp, im) in enumerate(tiles):
            r, c = divmod(i, cols)
            x0, y0 = c * tile_w, r * tile_h
            im_fit = im.copy()
            im_fit.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            ox = x0 + (tile_w - im_fit.width) // 2
            oy = y0 + (tile_h - im_fit.height) // 2
            sheet.paste(im_fit, (ox, oy))
            lbl = (
                f"{sp.get('frame_id', f'F{i+1:02d}')} | Ch{sp.get('chapter_index', 1)} "
                f"{float(sp.get('tl_start', 0.0)):.0f}s-{float(sp.get('tl_end', 4.0)):.0f}s"
            )
            draw.rectangle([x0 + 6, y0 + 6, x0 + min(tile_w - 6, 8 + len(lbl) * 7), y0 + 26], fill=(0, 0, 0))
            draw.text((x0 + 10, y0 + 10), lbl, fill=(255, 229, 92))

        out_jpg = preview_dir / f"vision_batch_{s_idx:02d}.jpg"
        sheet.save(str(out_jpg), format="JPEG", quality=85)
        if out_jpg.exists() and out_jpg.stat().st_size > 1024:
            ch_nums = sorted({int(sp.get("chapter_index") or 1) for sp, _ in tiles})
            f_ids = ", ".join(str(sp.get("frame_id") or "") for sp, _ in tiles)
            results.append(
                {
                    "path": out_jpg,
                    "chapters": ch_nums,
                    "frame_ids": f_ids,
                }
            )
    return results


def build_scene_inspection_sheet(
    clip_path: str | Path,
    duration_sec: float,
    out_path: Path,
    sample_fractions: tuple[float, ...] = (0.1, 0.3, 0.5, 0.7, 0.9),
    tile_size: tuple[int, int] = (640, 360),
) -> dict[str, Any] | None:
    """Stitch up to 5 timestamped keyframes of a single scene into one inspection JPEG."""
    cp = Path(clip_path)
    dur = max(0.2, float(duration_sec or 0.0))
    fractions = tuple(float(f) for f in sample_fractions[:5] if 0.0 <= float(f) <= 1.0) or (0.1, 0.3, 0.5, 0.7, 0.9)
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    tiles: list[tuple[int, float, Image.Image]] = []
    with tempfile.TemporaryDirectory(prefix="openreel_inspect_") as td:
        td_p = Path(td)
        for idx, frac in enumerate(fractions, start=1):
            seek_t = round(min(max(0.0, dur - 0.05), dur * frac), 2)
            tmp_jpg = td_p / f"k_{idx}.jpg"
            if _extract_clip_preview_frame_jpg(str(cp), dur, tmp_jpg, seek_sec=seek_t):
                try:
                    with Image.open(tmp_jpg) as im:
                        tiles.append((idx, seek_t, im.convert("RGB")))
                except Exception:
                    pass
    if not tiles:
        return None

    tw, th = max(160, int(tile_size[0])), max(90, int(tile_size[1]))
    cols = min(len(tiles), 3)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, th * rows), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    frame_map: list[dict[str, Any]] = []

    for i, (idx, ts, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x0, y0 = c * tw, r * th
        im_fit = im.copy()
        im_fit.thumbnail((tw, th), Image.Resampling.LANCZOS)
        ox = x0 + (tw - im_fit.width) // 2
        oy = y0 + (th - im_fit.height) // 2
        sheet.paste(im_fit, (ox, oy))
        lbl = f"T{idx} @ {ts:.2f}s"
        draw.rectangle([x0 + 8, y0 + 8, x0 + min(tw - 8, 12 + len(lbl) * 7), y0 + 28], fill=(0, 0, 0))
        draw.text((x0 + 12, y0 + 12), lbl, fill=(255, 229, 92))
        frame_map.append({"frame_id": f"T{idx}", "timestamp_sec": ts})

    out_jpg = Path(out_path)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_jpg), format="JPEG", quality=88)
    if not out_jpg.exists() or out_jpg.stat().st_size == 0:
        return None
    return {"path": out_jpg, "clip_name": cp.name, "frames": frame_map}


_SFX_TAG_RE = re.compile(r"\[SFX:([a-z0-9_]+)\]", re.IGNORECASE)
VALID_INLINE_SFX: set[str] = {
    "dramatic_boom",
    "heartbeat_low",
    "clock_tick",
    "suspense_sting",
    "vine_boom",
    "record_scratch",
    "boing",
    "cricket",
    "whoosh",
    "pop",
    "ding",
    "camera_shutter",
    "typewriter_tick",
    "riser_short",
    "bass_drop_soft",
}


def _strip_inline_sfx_tags(text: str) -> tuple[str, list[str]]:
    """Extract `[SFX:...]` tags cleanly from narration text before TTS and subtitle generation."""
    raw = str(text or "")
    tags: list[str] = []
    for m in _SFX_TAG_RE.finditer(raw):
        key = str(m.group(1) or "").strip().lower()
        if key in VALID_INLINE_SFX:
            tags.append(key)
    cleaned = _SFX_TAG_RE.sub(" ", raw)
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, tags


def _clip_words(text: str, limit: int) -> str:
    """Trim text to <= limit chars on a word boundary so Vietnamese words are never cut mid-syllable."""
    s = str(text or "").strip()
    if len(s) <= limit:
        return s
    cut = s[:limit].rstrip()
    if limit < len(s) and not s[limit].isspace():
        sp = cut.rfind(" ")
        if sp >= max(8, limit // 2):
            cut = cut[:sp].rstrip()
    return cut.rstrip(".,;:!?-–— ")


def _build_vibe_director_rules(content_vibe: str, n_chap: int) -> str:
    """Return genre-specific storytelling, pacing, and `[SFX:...]` cue instructions."""
    key = str(content_vibe or "outdoor_picnic").strip()
    if key == "pov_comedy":
        return (
            "- POV HÀI: Chọn một tình huống có thật làm mạch chính. Gài kỳ vọng, dùng phản ứng trong hình để bẻ hướng, rồi chốt gọn. "
            "Có thể gọi lại một chi tiết đầu video ở phần kết nếu cảnh cuối làm nó có nghĩa mới. Không ép mỗi chương phải có một cú chốt.\n"
            "- ĐỐI ĐÁP: Mỗi người có góc nhìn riêng. Lượt đáp có thể rất ngắn nếu làm thay đổi tình huống. "
            "Cho hình ảnh hoặc tiếng hiện trường trả lời khi hiệu quả hơn lời kể. Không giải thích lại cú đùa.\n"
            "- HIỆU ỨNG: Nếu bật SFX, chỉ gắn thẻ ở cú chốt hoặc phản ứng đáng nhấn, theo danh sách âm có sẵn.\n"
        )
    if key == "detective_mystery":
        return (
            f"- CẤU TRÚC PHÁ ÁN {n_chap} HỒI (DETECTIVE MYSTERY): Chương 1 mở màn bằng Cold Open đặt nghi vấn lớn ngay lập tức; các chương giữa soi từng chi tiết nhỏ trong khung hình như manh mối + đánh lạc hướng; chương áp chót tạo Plot Twist lật ngược suy đoán; chương cuối kết mở gây tò mò.\n"
            "- SOI BẰNG CHỨNG: Dùng `visual_cues` kiểu `pointer` chỉ thẳng vào đồ vật thật trong ảnh với nhãn kiểu `BẰNG CHỨNG #01`, `DẤU HIỆU LẠ`.\n"
            "- HIỆU ỨNG CĂNG THẲNG (BẮT BUỘC): Chèn 1 đến 2 thẻ `[SFX:clock_tick]`, `[SFX:heartbeat_low]`, `[SFX:suspense_sting]`, hoặc `[SFX:dramatic_boom]` (ngay trước/sau cú twist để hệ thống tự ngắt nhạc nền tạo áp lực).\n"
        )
    if key == "field_report":
        return (
            "- PHONG CÁCH PHÓNG SỰ HIỆN TRƯỜNG (BREAKING NEWS): Văn phong phóng viên dứt khoát, nêu mốc thời gian / tình huống đang diễn ra trước ống kính, dẫn dắt mạch lạc giàu thông tin.\n"
            "- HIỆU ỨNG BẢN TIN: Chèn tối đa 1-2 thẻ `[SFX:camera_shutter]` hoặc `[SFX:typewriter_tick]` khi chuyển số liệu hoặc bằng chứng mới.\n"
        )
    if key == "cinematic_deep":
        return (
            "- CHẤT THƠ ĐIỆN ẢNH (CINEMATIC DEEP): Câu văn tinh tế, giàu hình ảnh, tránh kể lể thừa thãi để nhường chỗ cho âm thanh môi trường và hình ảnh tự kể chuyện.\n"
            "- SIGNATURE QUOTE: Ở chương cao trào giữa video, cài 1 câu chiêm nghiệm sâu sắc, ngắn gọn (<= 14 từ) có sức đọng lại lâu.\n"
        )
    if key == "travel_vlog":
        return (
            "- CẤU TRÚC HÀNH TRÌNH DU LỊCH (TRAVEL VLOG): Chương 1 mở bằng ấn tượng đầu tiên khi tới địa điểm; các chương giữa dẫn chuyện theo từng chặng trải nghiệm (cảnh đẹp - di chuyển - ăn uống/góc check-in) kèm 1 mẹo thực tế nhỏ; chương cuối đúc kết kỷ niệm đáng nhớ nhất.\n"
            "- CHỐNG VĂN SẾN: TUYỆT ĐỐI KHÔNG dùng sáo ngữ như 'bức tranh thủy mặc', 'chốn bồng lai', 'hành trình tìm lại chính mình', 'chữa lành tâm hồn'. Kể tự nhiên, sinh động như chia sẻ với bạn đi cùng.\n"
            "- HIỆU ỨNG CHUYỂN CHẶNG: Chèn 1 thẻ `[SFX:camera_shutter]` hoặc `[SFX:whoosh]` ở khoảnh khắc ngắm cảnh đẹp hoặc đổi địa điểm.\n"
        )
    if key == "vlog_genz":
        return (
            "- GIỌNG VLOG GENZ VUI TƯƠI, KHÔNG SẾN: Kể chuyện thoải mái như đang nhắn tin thoại kể cho bạn thân — câu ngắn vừa tai, có năng lượng vui vẻ, quan sát tinh tế & duyên dáng các chi tiết thật trong khung hình (biểu cảm, đồ ăn, thời tiết, tình huống bất ngờ).\n"
            "- HOOK 3–5 GIÂY ĐẦU CỰC MẠNH (KHÔNG CHỈNH VIDEO THÔ): Tuyệt đối CẤM mở đầu chào hỏi chung chung ('Xin chào mọi người...', 'Hôm nay cả nhà mình đi...'). Câu `overview_hook` (<= 12 từ) và câu mở Chương 1 phải lao thẳng vào 1 trong 3 kiểu: (1) Tương phản / Plot twist ('Tưởng đi ăn nhẹ thôi, ai ngờ...'), (2) Kết quả ngược gợi tò mò, hoặc (3) Bắt ngay vào cao trào có thật trong ảnh/Brief (phối hợp `hook_headline` tối đa 2 dòng ngắn gọn).\n"
            "- CẤM SẾN & CẤM LỐ: Tuyệt đối KHÔNG viết văn thơ mộng sáo rỗng ('chữa lành', 'thanh xuân rực rỡ', 'lắng đọng'), cũng KHÔNG nhồi quá đà từ lóng vô nghĩa gây gượng khi đọc voice AI.\n"
            "- HIỆU ỨNG NHỊP TƯƠI: Chèn 1 đến 2 thẻ `[SFX:pop]`, `[SFX:camera_shutter]` hoặc `[SFX:whoosh]` ở những câu phản ứng thú vị.\n"
        )
    if key == "food_cafe":
        return (
            "- REVIEW ẨM THỰC / CAFE CHÂN THẬT: Tập trung tả đúng thứ thấy trong khung hình (kết cấu giòn/mềm, độ béo/thanh, ánh sáng & góc ngồi của quán), nói rõ món nào hợp vị / lưu ý nhỏ nếu có.\n"
            "- HIỆU ỨNG NHẸ: Chèn tối đa 1 thẻ `[SFX:pop]` hoặc `[SFX:camera_shutter]` khi lên món hoặc góc quán đẹp.\n"
        )
    if key == "outdoor_picnic":
        return (
            "- NHẬT KÝ DÃ NGOẠI TỰ NHIÊN: Kể chân thực quá trình chuẩn bị, không khí ngoài trời, đồ ăn và tương tác vui vẻ với mọi người; tránh lời văn giáo điều hoặc sến súa.\n"
            "- HIỆU ỨNG CHILL: Có thể chèn 1 thẻ `[SFX:camera_shutter]` hoặc `[SFX:whoosh]` nhẹ lúc chuyển cảnh không gian.\n"
        )
    if key == "daily_story":
        return (
            "- KỂ CHUYỆN ĐỜI THƯỜNG CÓ ĐIỂM NHẤN (DAILY VLOG): Mở đầu bằng bối cảnh rõ ràng, giữ giọng ấm áp gần gũi, mỗi chương nêu 1 chi tiết nhỏ đáng nhớ thay vì liệt kê.\n"
            "- CHUYỂN CẢNH MƯỢT: Tối đa 1 thẻ `[SFX:whoosh]` nhẹ khi sang hoạt động mới.\n"
        )
    if key == "creative_internet":
        return (
            "- NHỊP VIRAL TREND / REVIEW SÁNG TẠO: Mở đầu bằng hook tò mò ngay câu đầu tiên, đưa ra nhận xét thú vị / xếp hạng / góc nhìn độc đáo; có thể chèn `[SFX:pop]`, `[SFX:whoosh]`, hoặc `[SFX:vine_boom]` ở điểm nhấn.\n"
        )
    if key == "couple_podcast":
        return (
            "- PHONG CÁCH PODCAST TÂM SỰ: Viết như buổi thu podcast ôn lại chuyến đi — hỏi sâu cảm giác thật lúc đó ('Lúc đấy trong đầu nghĩ gì?'), trêu nhau nhẹ nhàng, nhường khoảng thở âm thanh tự nhiên.\n"
        )
    if key == "couple_debate":
        return (
            "- PHONG CÁCH TRANH LUẬN CẶP ĐÔI (1 KHEN – 1 BÓC PHỐT): Luôn giữ hai góc nhìn đối lập dễ thương (một người lạc quan khen hết lời, người kia soi thực tế & chấm điểm gắt), chèn `[SFX:boing]` hoặc `[SFX:record_scratch]` ở pha cãi yêu.\n"
        )
    if key == "rpg_quest":
        return (
            "- PHONG CÁCH NHIỆM VỤ GAME (RPG QUEST): Coi mỗi chương là 1 Quest cụ thể (VD: Quest 1: Mở khóa sân bay, Boss ẩn: Cơn mưa cố đô), nhắc nhẹ chỉ số thể lực/tinh thần/vật phẩm trong khung hình, chèn `[SFX:pop]` khi hoàn thành màn.\n"
        )
    if key == "movie_recap":
        return (
            "- PHONG CÁCH REVIEW PHIM BOM TẤN: Dẫn chuyện nhịp nhanh, câu ngắn gọn kịch tính như tóm tắt phim điện ảnh ('Ngỡ tưởng chuyến đi sẽ êm đềm, nhưng không ngờ...'), chèn `[SFX:dramatic_boom]` hoặc `[SFX:suspense_sting]` ngay bước ngoặt.\n"
        )
    if key == "docu_natgeo":
        return (
            "- PHONG CÁCH PHIM TÀI LIỆU KHÁM PHÁ: Giọng điệu bình luận khoa học 'nghiêm túc quá mức' khi mô tả thói quen, thời tiết, phương tiện di chuyển và món ăn đời thường, tạo nét hài trí tuệ duyên dáng.\n"
        )
    if key == "retro_nostalgia":
        return (
            "- PHONG CÁCH HOÀI NIỆM PHIM NHỰA: Văn phong mộc mạc, chậm rãi như cuốn băng kỷ niệm viết gửi nhiều năm sau, không dùng tiếng lóng gấp gáp.\n"
        )
    return "- GIỮ NHỊP KỂ TỰ NHIÊN: Bám sát diễn biến từng chương một cách gần gũi, chân thực.\n"


def _deduplicate_sentences(text: str, seen: list[str]) -> str:
    """Remove duplicate or near-duplicate sentences (SequenceMatcher > 0.78) across chapters."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]
    kept: list[str] = []
    for s in sents:
        plain = _SFX_TAG_RE.sub(" ", s).strip()
        if not plain and kept:
            kept[-1] = f"{kept[-1]} {s}".strip()
            continue
        norm = re.sub(r"[^\w\s]", "", plain.lower()).strip()
        if not norm:
            continue
        is_dup = any(SequenceMatcher(None, norm, prev).ratio() >= 0.78 for prev in seen)
        if not is_dup:
            seen.append(norm)
            kept.append(s)
    return " ".join(kept)


def _extract_json_block(raw: str) -> dict[str, Any] | None:
    cleaned = (raw or "").strip()
    cleaned = re.sub(r"```json\s*|```\s*", "", cleaned).strip()
    m = re.search(r"\{.*\}", cleaned, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _extract_on_camera_speech_snippets(
    plan: dict[str, Any],
    ffmpeg_bin: str,
    max_shots: int = 6,
) -> list[str]:
    """Sample up to max_shots on-camera has_speech shots and transcribe short Vietnamese cues via Whisper."""
    raw_segs = [
        s for s in (plan.get("segments") or [])
        if isinstance(s, dict)
        and s.get("has_speech")
        and not (plan.get("clip_rules") or {}).get(s.get("abs_path"))
        and str(s.get("abs_path") or "").strip()
        and Path(str(s["abs_path"])).exists()
    ]
    if not raw_segs:
        return []

    chapters = plan.get("chapters") or []
    def _chap_for_t(t_sec: float) -> int:
        for ci, ch in enumerate(chapters):
            st_c = float(ch.get("start_sec") or 0.0)
            en_c = float(ch.get("end_sec") or 0.0)
            if st_c <= t_sec <= en_c:
                return int(ch.get("index") or (ci + 1))
        return 1

    # Distribute evenly across chapters (at most 2 per chapter)
    picked: list[dict[str, Any]] = []
    chap_counts: dict[int, int] = {}
    step = max(1, len(raw_segs) // max(1, max_shots))
    for seg in raw_segs[::step]:
        c_idx = _chap_for_t(float(seg.get("timeline_start") or 0.0))
        if chap_counts.get(c_idx, 0) >= 2:
            continue
        chap_counts[c_idx] = chap_counts.get(c_idx, 0) + 1
        picked.append(seg)
        if len(picked) >= max_shots:
            break
    if not picked:
        picked = raw_segs[:max_shots]

    tmp_dir = Path(tempfile.mkdtemp(prefix="lf_speech_"))
    w_model = None
    snippets: list[str] = []
    try:
        try:
            w_model = _ve.load_whisper("base")
        except Exception:
            try:
                w_model = _ve.load_whisper("small")
            except Exception:
                return []

        for idx, seg in enumerate(picked):
            src_p = Path(str(seg["abs_path"]))
            st_s = max(0.0, float(seg.get("start") or 0.0))
            dur_s = min(8.0, max(1.5, float(seg.get("duration") or 4.0)))
            wav_p = tmp_dir / f"sp_{idx:02d}.wav"
            try:
                r = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{st_s:.3f}",
                        "-t",
                        f"{dur_s:.3f}",
                        "-i",
                        str(src_p),
                        "-vn",
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        str(wav_p),
                    ],
                    capture_output=True,
                    timeout=15,
                )
                if r.returncode != 0 or not wav_p.exists() or wav_p.stat().st_size <= 1024:
                    continue
                segs_gen, _ = _ve.transcribe_checked(w_model,
                    str(wav_p),
                    language="vi",
                    vad_filter=True,
                    beam_size=1,
                )
                txt = " ".join(
                    str(getattr(ws, "text", "") or "").strip()
                    for ws in segs_gen
                ).strip()
                txt = re.sub(r"\s+", " ", txt)
                if len(txt.split()) >= 3:
                    tl_st = float(seg.get("timeline_start") or 0.0)
                    c_idx = _chap_for_t(tl_st)
                    snippets.append(f'- Chương {c_idx} ({tl_st:.0f}s): "{txt[:120]}"')
            except Exception:
                continue
    except Exception:
        return []
    finally:
        if w_model is not None:
            try:
                del w_model
            except Exception:
                pass
        try:
            import gc
            gc.collect()
        except Exception:
            pass
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return snippets


def _normalize_speaker_token(label: str) -> str:
    s = str(label or "").split("(", 1)[0].strip().lower()
    s = re.sub(r"[^a-zA-Z0-9\u00C0-\u1EF9]+", " ", s).strip()
    return s


def _resolve_explicit_speaker_names(
    dialogue_persona: str = "",
    speaker_a_name: str = "",
    speaker_b_name: str = "",
) -> tuple[str, str]:
    """Return explicit persona names (clean display strings) for primary speaker A and secondary speaker B."""
    exp_a = str(speaker_a_name or "").strip()
    exp_b = str(speaker_b_name or "").strip()
    if (not exp_a or not exp_b) and str(dialogue_persona or "").strip():
        # Keep the dashboard's legacy "Name & Name" form. Free-form prose
        # can contain commas, slashes and conjunctions without naming speakers.
        parts = [p.strip() for p in str(dialogue_persona).split("&")]
        if len(parts) == 2 and all(re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,3}(?: \([^(),&]+\))?", p)
                                   and len(p) <= 28 for p in parts):
            exp_a = exp_a or parts[0]
            exp_b = exp_b or parts[1]
    return exp_a[:40], exp_b[:40]


def _enforce_speaker_cast_order(
    chapters: list[dict[str, Any]],
    clean_cast: dict[str, dict[str, str]],
    expected_a: str,
    expected_b: str,
) -> bool:
    """Detect and auto-swap AI speaker A/B assignments if AI inverted user's A vs B voices."""
    if not isinstance(clean_cast, dict):
        return False
    disp_a = str(expected_a or "").split("(", 1)[0].strip()[:14]
    disp_b = str(expected_b or "").split("(", 1)[0].strip()[:14]
    tok_a = _normalize_speaker_token(expected_a)
    tok_b = _normalize_speaker_token(expected_b)
    ai_a = _normalize_speaker_token((clean_cast.get("A") or {}).get("name", ""))
    ai_b = _normalize_speaker_token((clean_cast.get("B") or {}).get("name", ""))

    swapped = False
    if tok_a and tok_b and tok_a != tok_b:
        a_matches_b = ai_a == tok_b or (tok_b in ai_a.split() and tok_a not in ai_a.split())
        b_matches_a = ai_b == tok_a or (tok_a in ai_b.split() and tok_b not in ai_b.split())
        if a_matches_b and b_matches_a:
            clean_cast["A"], clean_cast["B"] = clean_cast.get("B", {}), clean_cast.get("A", {})
            for ch in chapters or []:
                if not isinstance(ch, dict):
                    continue
                for blk in ch.get("narration_blocks") or []:
                    if not isinstance(blk, dict):
                        continue
                    sp = str(blk.get("speaker") or "").strip().upper()
                    if sp == "A":
                        blk["speaker"] = "B"
                    elif sp == "B":
                        blk["speaker"] = "A"
            swapped = True

    if disp_a and isinstance(clean_cast.get("A"), dict):
        clean_cast["A"]["name"] = disp_a
    if disp_b and isinstance(clean_cast.get("B"), dict):
        clean_cast["B"]["name"] = disp_b
    return swapped


def _punch_up_comedy_script(
    *,
    video_title: str,
    overview_hook: str,
    chapters: list[dict[str, Any]],
    dialogue_cast: dict[str, dict[str, str]] | None,
    content_vibe: str,
    topic_note: str,
    text_caller: Any,
    banned_words: tuple[str, ...] | list[str] = (),
    director_emo_profile: str = "f5",
    serious_ctx: bool = False,
    polish_mode: str = "comedy",
) -> tuple[bool, str, str, list[dict[str, Any]]]:
    """Fail-soft text-only writer's room polish pass (comedy banter OR story_soul depth)."""
    if text_caller is None or not chapters:
        return False, video_title, overview_hook, chapters
    cast = dialogue_cast if isinstance(dialogue_cast, dict) else {}
    valid_speakers = {str(k).strip().upper() for k in cast.keys() if str(k).strip()} or {"A", "B"}
    cast_lines = [
        f"- {k}: {str((v or {}).get('name') or k).strip()}"
        for k, v in cast.items()
        if isinstance(v, dict)
    ]
    _eff_polish_mode = str(polish_mode or "comedy").strip().lower()
    _def_emo_pu = "chill" if _eff_polish_mode == "story_soul" else "amused"
    draft_payload = {
        "video_title": video_title,
        "overview_hook": overview_hook,
        "chapters": [
            {
                "index": int(ch.get("index") or (i + 1)),
                "narration_blocks": [
                    {
                        "speaker": str(b.get("speaker") or "A").strip().upper(),
                        "offset_ratio": float(b.get("offset_ratio") or 0.0),
                        "frame_id": str(b.get("frame_id") or "").strip().upper(),
                        "delivery": str(b.get("delivery") or "normal").strip().lower(),
                        "emotion": str(b.get("emotion") or _def_emo_pu).strip().lower(),
                        "sfx_mood": str(b.get("sfx_mood") or "").strip().lower(),
                        "camera_fx": str(b.get("camera_fx") or "").strip().lower(),
                        "text": str(b.get("text") or "").strip(),
                    }
                    for b in (ch.get("narration_blocks") or [])
                    if isinstance(b, dict) and str(b.get("text") or "").strip()
                ],
            }
            for i, ch in enumerate(chapters)
            if isinstance(ch, dict)
        ],
    }
    has_guests = any(k in valid_speakers for k in ("C", "D"))
    guest_rule = (
        f"- DÀN NHÂN VẬT CÓ KHÁCH ({', '.join(sorted(valid_speakers))}): BẮT BUỘC lồng tiếng C/D chen câu phản ứng khô (deadpan) hoặc cà khịa ngắn đúng chất từng người trong mỗi chương, KHÔNG để C/D im lặng!\n"
        if has_guests
        else ""
    )
    draft_ch_stats: list[tuple[int, int, int]] = []
    for i, ch in enumerate(chapters):
        if not isinstance(ch, dict):
            continue
        blks_s = [b for b in (ch.get("narration_blocks") or []) if isinstance(b, dict) and str(b.get("text") or "").strip()]
        w_s = sum(len(str(b.get("text") or "").split()) for b in blks_s)
        draft_ch_stats.append((int(ch.get("index") or (i + 1)), len(blks_s), w_s))
    orig_total_blocks = sum(s[1] for s in draft_ch_stats)
    orig_total_words = sum(s[2] for s in draft_ch_stats)
    min_total_words_req = max(1, int(round(orig_total_words * 0.92)))
    per_ch_lock_str = ", ".join(
        f"Ch{ci}: >= {max(2, nb)} lượt / >= {max(12, int(round(nw * 0.92)))} từ"
        for ci, nb, nw in draft_ch_stats
    )

    _pu_emo_prof = str(director_emo_profile or "f5").strip().lower()
    if _pu_emo_prof in ("gemini", "mixed"):
        if serious_ctx:
            _pu_emo_rule = (
                "- BIỂU CẢM GIỌNG THẬT (GEMINI / ĐA ENGINE · TRẦM): Bắt buộc gán `emotion` (`\"chill\"`, `\"sigh\"`, `\"dramatic\"`, `\"whisper\"`, `\"throat_clear\"`) cho từng câu. "
                "TUYỆT ĐỐI KHÔNG dùng `[cười]`; giữ nguyên hoặc chèn rất tiết chế `[thở dài]`, `[hắng giọng]`, `[thì thầm]`.\n"
            )
        else:
            _pu_emo_rule = (
                "- BIỂU CẢM GIỌNG THẬT (GEMINI / ĐA ENGINE): Bắt buộc gán `emotion` đa dạng (`\"amused\"`, `\"excited\"`, `\"surprised\"`, `\"dramatic\"`, `\"sigh\"`, `\"whisper\"`, `\"throat_clear\"`, `\"chill\"`) cho từng câu. "
                "GIỮ NGUYÊN mọi thẻ cảm xúc đang có và chủ động chèn tự nhiên `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` (~1 thẻ mỗi 2–3 câu đúng điểm nhấn hài/bất ngờ/tâm sự; hệ thống tự lọc cho nhân vật không hỗ trợ `[...]`).\n"
            )
    elif _pu_emo_prof == "vieneu":
        if serious_ctx:
            _pu_emo_rule = (
                "- BIỂU CẢM GIỌNG THẬT (VIENEU-TTS · TRẦM): Bắt buộc gán `emotion` cho từng câu. "
                "TUYỆT ĐỐI KHÔNG dùng `[cười]`; chỉ giữ/chèn `[thở dài]` tiết chế.\n"
            )
        else:
            _pu_emo_rule = (
                "- BIỂU CẢM GIỌNG THẬT (VIENEU-TTS): Bắt buộc gán `emotion` (`\"amused\"`, `\"excited\"`, `\"surprised\"`, `\"dramatic\"`, `\"sigh\"`, `\"chill\"`) cho từng câu. "
                "GIỮ NGUYÊN và chủ động chèn tự nhiên 2 thẻ bản địa `[cười]`, `[thở dài]` (~1 thẻ mỗi 2–3 câu đúng điểm nhấn hài/bất lực; KHÔNG bịa thẻ khác).\n"
            )
    else:
        _pu_emo_rule = (
            "- BIỂU CẢM GIỌNG THẬT (VIETVOICE / F5-TTS): Bắt buộc gán `emotion` chi tiết (`\"amused\"`, `\"excited\"`, `\"surprised\"`, `\"dramatic\"`, `\"sigh\"`, `\"chill\"`) cho từng câu. "
            "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]`; thay bằng từ cảm thán & dấu câu Nam Bộ tự nhiên (`!`, `?!`, `...`).\n"
        )
    banned_list = [str(w).strip() for w in (banned_words or ()) if str(w).strip()]
    banned_line = f"- TỪ CẤM DỰ ÁN: {', '.join(banned_list[:30])}\n" if banned_list else ""
    if _eff_polish_mode == "story_soul":
        prompt = (
            "=== PHÒNG BIÊN TẬP CẢM XÚC & CHIỀU SÂU (STORY & SOUL POLISH PASS) ===\n"
            f"Bạn là biên tập viên kịch bản giàu cảm xúc cho vibe `{content_vibe}`.\n"
            f"Bối cảnh thật (GIỮ ĐÚNG SỰ KIỆN, KHÔNG BỊA THÊM):\n{str(topic_note or '').strip()[:800]}\n"
            + ("Nhân vật:\n" + "\n".join(cast_lines) + "\n" if cast_lines else "")
            + "\nBẢN NHÁP HIỆN TẠI (cần trau chuốt cho CÓ HỒN, GỢI CẢM GIÁC & DƯ ÂM, đúng tinh thần vibe):\n"
            + json.dumps(draft_payload, ensure_ascii=False)
            + "\n\nNHIỆM VỤ BẮT BUỘC:\n"
            "- GIỮ NGUYÊN SỐ LƯỢT & TỪ: Giữ nguyên số chương, `index`, và mọi `frame_id` hợp lệ đang có trong bản nháp.\n"
            "- KHÔNG ÉP HÀI / KHÔNG CÀ KHỊA / KHÔNG NHỒI MEME: Giữ trọn màu sắc tự nhiên của vibe đã chọn (sâu lắng, hoài niệm, du lịch, ẩm thực, tài liệu, đời thường hoặc podcast).\n"
            "- NÂNG CẤP TỪ 'KỂ SỰ VIỆC' LÊN 'CÓ HỒN':\n"
            "  1) Thay câu liệt kê khô bằng chi tiết gợi giác quan (ánh sáng, nhiệt độ, mùi vị, âm thanh, cảm giác thật trong khoảnh khắc).\n"
            "  2) Dùng nhịp câu có độ thở tự nhiên (dấu phẩy `,`, dấu ba chấm `...` hợp lý) để giọng đọc có lắng đọng thay vì nói dồn dập máy móc.\n"
            "  3) Tạo mạch cảm xúc rõ ràng từ mở đầu → khoảnh khắc chạm lòng → câu kết có dư âm (nhẹ nhàng, chân thật, KHÔNG sến, KHÔNG văn mẫu sáo rỗng).\n"
            "  4) Nếu có nhân vật phụ, giữ đúng cá tính riêng (trầm ấm, tò mò hoặc đồng cảm), KHÔNG biến thành vai tấu hài.\n"
            + _pu_emo_rule
            + "- `overview_hook` BẮT BUỘC gọn **8–12 từ** gợi tò mò/cảm xúc tự nhiên để đọc trọn trong 3.6 giây đầu tiên.\n"
            f"- KHÓA CỨNG MẬT ĐỘ THOẠI (KHÔNG ĐƯỢC CẮT NGẮN): Bản nháp đang có tổng **{orig_total_blocks} lượt / {orig_total_words} từ**. BẮT BUỘC giữ tối thiểu **{orig_total_blocks} lượt** và **>= {min_total_words_req} từ** ({per_ch_lock_str}). CHỈ viết lại cho sâu và mượt hơn!\n"
            + ("- DÀN NHÂN VẬT CÓ KHÁCH (" + ", ".join(sorted(valid_speakers)) + "): Giữ sự góp mặt tự nhiên của từng nhân vật theo đúng giọng điệu.\n" if has_guests else "")
            + "- Tinh chỉnh `emotion` (`\"chill\"`, `\"sigh\"`, `\"dramatic\"`, `\"whisper\"`, `\"excited\"`, `\"surprised\"`) và `delivery` (`\"soft\"`, `\"normal\"`, `\"strong\"`) cho đúng cung bậc. Với khoảnh khắc đắt giá, có thể gắn `camera_fx: \"slow_push_in\"` (zoom êm điện ảnh) hoặc `\"soft_bw_memory\"` (hoài niệm nhẹ); KHÔNG rải `\"vine_boom\"`/`\"boing\"`/`\"punch_zoom\"` nếu lệch mood.\n"
            + banned_line
            + "Chỉ trả về đúng 1 JSON object hợp lệ (không giải thích ngoài JSON) theo cấu trúc:\n"
            '{"video_title":"...","overview_hook":"...","chapters":[{"index":1,"narration_blocks":[{"speaker":"A","offset_ratio":0.05,"frame_id":"F01","delivery":"soft","emotion":"chill","sfx_mood":"","camera_fx":"slow_push_in","text":"..."}]}]}'
        )
    else:
        prompt = (
            "=== PHÒNG BIÊN KỊCH HÀI VIRAL TIKTOK (COMEDY PUNCH-UP PASS) ===\n"
            f"Bạn là trưởng phòng biên kịch hài đời thường Việt Nam cho vibe `{content_vibe}`.\n"
            f"Bối cảnh thật (GIỮ ĐÚNG SỰ KIỆN, KHÔNG BỊA THÊM):\n{str(topic_note or '').strip()[:800]}\n"
            + ("Nhân vật:\n" + "\n".join(cast_lines) + "\n" if cast_lines else "")
            + "\nBẢN NHÁP HIỆN TẠI (đang hơi hiền/đều, cần viết lại cho THỰC SỰ BUỒN CƯỜI & SẮC):\n"
            + json.dumps(draft_payload, ensure_ascii=False)
            + "\n\nNHIỆM VỤ BẮT BUỘC:\n"
            "- NHỊP CÂU NGẮN SẮC (v95): Ưu tiên **7–14 từ/câu**, cấm câu dài lê thê; mở câu `0–3s` bằng câu hỏi hoặc mâu thuẫn gây tò mò tức thì.\n"
            "- OPEN-LOOP RETENTION ARCHITECTURE (v94):\n"
        "  * **0–3s Pattern-Interrupt Hook:** `overview_hook` & Ch1 lượt đầu PHẢI mở bằng một câu hỏi mở hoặc kèo đối lập gắt (6–11 từ) mà phải tới Ch3 mới có lời giải.\n"
        "  * **Micro-Cliffhanger Bridges:** Lượt cuối của Ch1 và Ch2 PHẢI nhá hàng biến cố/màn lật kèo tiếp theo (ngăn người xem lướt bỏ ở mốc 30% & 65%).\n"
        "  * **CẤM kể nhật ký đều đều:** Bỏ lối tường thuật mốc giờ/hành động phẳng ('Đúng 6h đi tiệc...', 'Sáng ra quán ngồi...') — mỗi câu phải mang thái độ, đối lập hoặc phản ứng cà khịa.\n"
        "- NHỊP & MẠCH NHÂN-QUẢ (GIỮ CỐT TRUYỆN v93): CẤM bẻ lái thành các câu đùa rời rạc mất mạch! Mọi câu punch-up vẫn phải giữ nguyên chuỗi nhân–quả (`Vì… nên… / Nhưng… / Hóa ra…`) và `story_spine` từ bản nháp; mỗi lượt sau phải nối tiếp hoặc phản biện ý lượt trước.\n"
        "- GIỮ NGUYÊN SỐ LƯỢT & TỪ: Giữ nguyên số chương, `index`, và mọi `frame_id` hợp lệ đang có trong bản nháp.\n"
        "- DIỆT SẠCH lối 'nói thay vì diễn hài', văn mẫu công sở & câu đệm nhạt: cấm 'cười ra nước mắt', 'hết cứu nổi', 'mất hình tượng', 'bảng xếp hạng', 'hạng 3', 'hạng 2', 'hạng 1', 'đố ai đỡ kịp', 'ấm áp ghê', 'soi slide', 'tiện quá tiện', 'cười muốn xỉu', 'mệt rã', 'chạy trời không khỏi', 'sang như tổng tài', 'mặt bất ổn', 'năm sau lại bày đặt', 'mệt mà vui'.\n"
        "- MẪU GIỌNG HÀI VIRAL THAM KHẢO (FEW-SHOT — học nhịp, KHÔNG chép y nguyên):\n"
        "  * Setup nhạt ❌: 'Thuê phòng sát Landmark để đi tiệc cho tiện.' → Phóng đại phi lý ✅: 'Thuê phòng sát vách tiệc, đi bộ ba bước mà dặm phấn như chuẩn bị lên sao Hỏa.'\n"
        "  * Setup nhạt ❌: 'Khuya rồi chưa ngủ, chơi thật hay thách vui lắm.' → Tự vả + nội tâm ✅: 'Chín giờ còn thề về sớm, mười hai giờ đã tự khai sạch lịch sử tình trường.'\n"
        "  * Chốt nhạt ❌: 'Mệt nhưng đi cùng nhau rất vui.' → Callback chốt khô phũ ✅: 'Kèo giữ nết: phá sản từ gửi xe.'\n"
        "- Áp dụng đúng 4 cơ chế hài TikTok Việt:\n"
        "  1) Lồng tiếng suy nghĩ nội tâm thật (cà khịa đúng tâm lý nhân vật ngay khoảnh khắc đó).\n"
        "  2) Tương phản 2 mặt gắt (kỳ vọng vs thực tế, lúc 18h vs 1h sáng, miệng nói khác tay làm khác).\n"
        "  3) Tự vả duyên dáng (mới tuyên bố câu trước, câu sau lật kèo ngay lập tức).\n"
        "  4) Cú chốt khô (deadpan) cực ngắn 4–8 từ làm người xem phì cười.\n"
        "- VĂN NÓI SÀI GÒN ĐỜI THẬT (SPOKEN BANTER, NOT WRITTEN CAPTIONS): Cấm văn viết kiểu caption Facebook ('kèo ngủ sớm lung lay', 'nét sang tồn tại ba giây', 'không khí đặc mùi...', 'sải bước như đi tuần'). Dùng đúng khẩu ngữ bạn thân nói chuyện ngoài đời ('ủa alo', 'thôi xin', 'bày đặt', 'gì vậy trời', 'ai mượn', 'nín liền', 'chịu luôn á', 'nghe mắc mệt').\n"
        + _pu_emo_rule
        + "- KỸ THUẬT HÀI TIKTOK 2026: Dùng Contrast Humor ('ngoan hiền nhưng bất ổn'), In-Media-Res Hook (ném thẳng vào câu đắt nhất ngay giây 0), và Rule-of-Three Twist (nhắc 2 lần bình thường, lần 3 bẻ lái).\n"
        "- RUNNING GAG & MỒI TIẾNG THẬT: Bám 1 mô-típ hài leo thang xuyên suốt video (không kể nhật ký theo giờ); nếu chương có câu thoại/tiếng cười thật trong clip gốc thì viết 1 câu mồi ngắn trước khi nhường sân cho tiếng thật!\n"
        "- `overview_hook` BẮT BUỘC gọn **8–12 từ** để đọc trọn trong 3.6 giây đầu tiên (không bao giờ bị cắt mất tiếng!).\n"
        f"- KHÓA CỨNG MẬT ĐỘ THOẠI (KHÔNG ĐƯỢC CẮT NGẮN): Bản nháp đang có tổng **{orig_total_blocks} lượt / {orig_total_words} từ**. BẮT BUỘC giữ tối thiểu **{orig_total_blocks} lượt** và **>= {min_total_words_req} từ** ({per_ch_lock_str}). CHỈ được viết lại câu cho mặn và duyên hơn — TUYỆT ĐỐI CẤM gộp, xóa lượt hoặc rút ngắn làm tụt mật độ lời thoại!\n"
        "- CẤU TRÚC CẢM XÚC 'CƯỜI 75% – THẤM 20% – CHỐT DUYÊN 5%' (HEARTFELT COMEDY ARC): 75% đầu cà khịa tung hứng cực mặn; ~20% cuối (nhất là khúc ngồi tâm sự / deep talk / sáng hôm sau nếu có trong bối cảnh) PHẢI có **1–2 câu chân thành, gần gũi** về tình bạn/đồng nghiệp (cả năm chạy deadline quay cuồng, hiếm lắm mới có đêm xả vai ngồi nghe nhau kể chuyện đời); kết bằng **1 câu callback ấm áp pha cười duyên** (KHÔNG sến, KHÔNG văn mẫu).\n"
        + guest_rule
        + "- Đánh dấu điểm rơi hài bằng `delivery` (`\"fast\"` hoặc `\"strong\"`), `sfx_mood` (`\"vine_boom\"`, `\"record_scratch\"`, `\"boing\"`, `\"cricket\"`, `\"sad_trombone\"`, `\"rimshot\"`, `\"bruh_drop\"`, `\"gasp_pop\"`) và `camera_fx: \"punch_zoom\"` cho các câu đắt nhất.\n"
        + banned_line
        + "Chỉ trả về đúng 1 JSON object hợp lệ (không giải thích ngoài JSON) theo cấu trúc:\n"
        '{"video_title":"...","overview_hook":"...","chapters":[{"index":1,"narration_blocks":[{"speaker":"A","offset_ratio":0.05,"frame_id":"F01","delivery":"fast","emotion":"amused","sfx_mood":"vine_boom","camera_fx":"punch_zoom","text":"..."}]}]}'
    )
    try:
        raw = str(text_caller(prompt) or "").strip()
        if not raw:
            return False, video_title, overview_hook, chapters
        parsed = _extract_json_block(raw)
        if not isinstance(parsed, dict):
            return False, video_title, overview_hook, chapters
        new_chs = parsed.get("chapters")
        if not isinstance(new_chs, list) or len(new_chs) != len(chapters):
            return False, video_title, overview_hook, chapters
        banned_lower = [w.lower() for w in banned_list]

        def _has_banned(txt: str) -> bool:
            tl = txt.lower()
            return any(bw in tl for bw in banned_lower)

        merged_chapters: list[dict[str, Any]] = []
        valid_deliveries = {"fast", "strong", "soft", "normal"}
        valid_emotions = {"excited", "amused", "surprised", "dramatic", "sigh", "chill", "whisper", "throat_clear"}
        valid_sfx = {"vine_boom", "record_scratch", "boing", "cricket", "sad_trombone", "rimshot", "bruh_drop", "gasp_pop", "dramatic_boom", "suspense_sting", "whoosh_impact", "camera_shutter", "sparkle_chime", "bubble_pop", "cash_register", "tape_rewind", "notification"}
        valid_cam_fx = {"punch_zoom", "dramatic_bw", "flash_impact", "rgb_glitch", "slow_push_in", "soft_bw_memory"}
        changed_chapters = 0
        for orig_ch, ai_ch in zip(chapters, new_chs):
            if not isinstance(orig_ch, dict) or not isinstance(ai_ch, dict):
                return False, video_title, overview_hook, chapters
            orig_blocks = [b for b in (orig_ch.get("narration_blocks") or []) if isinstance(b, dict)]
            orig_ch_words = sum(len(str(b.get("text") or "").split()) for b in orig_blocks)
            orig_fids = {str(b.get("frame_id") or "").strip().upper() for b in orig_blocks if str(b.get("frame_id") or "").strip()}
            orig_fid_offsets = {
                str(b.get("frame_id") or "").strip().upper(): float(b.get("offset_ratio") or 0.0)
                for b in orig_blocks
                if str(b.get("frame_id") or "").strip()
            }
            raw_blks = ai_ch.get("narration_blocks")
            if not isinstance(raw_blks, list) or len(raw_blks) < 2:
                return False, video_title, overview_hook, chapters
            cleaned_blks: list[dict[str, Any]] = []
            prev_off = -0.05
            for bi, rb in enumerate(raw_blks[:max(24, len(orig_blocks) + 6)]):
                if not isinstance(rb, dict):
                    continue
                txt = re.sub(r"\s+", " ", str(rb.get("text") or "")).strip()
                if not txt or len(txt.split()) < 2 or _has_banned(txt):
                    continue
                spk = str(rb.get("speaker") or "A").strip().upper()
                if spk not in valid_speakers:
                    spk = sorted(valid_speakers)[bi % len(valid_speakers)]
                try:
                    off_r = max(0.0, min(0.95, float(rb.get("offset_ratio") if rb.get("offset_ratio") is not None else (bi / max(1, len(raw_blks))))))
                except (TypeError, ValueError):
                    off_r = round(bi / max(1, len(raw_blks)), 2)
                fid = str(rb.get("frame_id") or "").strip().upper()
                if fid and fid not in orig_fids:
                    fid = ""
                if fid and fid in orig_fid_offsets:
                    cand_off = float(orig_fid_offsets[fid])
                    if cand_off >= prev_off + 0.03:
                        off_r = max(0.0, min(0.95, cand_off))
                    else:
                        off_r = max(prev_off + 0.04, min(0.94, off_r))
                elif off_r < prev_off + 0.02:
                    off_r = max(prev_off + 0.04, min(0.94, off_r))
                off_r = max(0.0, min(0.95, off_r))
                prev_off = off_r
                deliv = str(rb.get("delivery") or "normal").strip().lower()
                if deliv not in valid_deliveries:
                    deliv = "normal"
                emo_v = str(rb.get("emotion") or _def_emo_pu).strip().lower()
                if emo_v not in valid_emotions:
                    emo_v = _def_emo_pu
                sfx_m = str(rb.get("sfx_mood") or "").strip().lower()
                if sfx_m not in valid_sfx:
                    sfx_m = ""
                cfx = str(rb.get("camera_fx") or "").strip().lower()
                if cfx not in valid_cam_fx:
                    cfx = ""
                item: dict[str, Any] = {
                    "speaker": spk,
                    "offset_ratio": round(off_r, 3),
                    "text": txt,
                    "delivery": deliv,
                    "emotion": emo_v,
                }
                if fid:
                    item["frame_id"] = fid
                if sfx_m:
                    item["sfx_mood"] = sfx_m
                if cfx:
                    item["camera_fx"] = cfx
                cleaned_blks.append(item)
            new_ch_words = sum(len(b["text"].split()) for b in cleaned_blks)
            if len(cleaned_blks) < 2 or (
                orig_ch_words >= 25
                and (new_ch_words < int(orig_ch_words * 0.85) or len(cleaned_blks) < max(2, len(orig_blocks) - 1))
            ):
                # Preserve dense original chapter rather than letting punch-up hollow it out
                merged_chapters.append(dict(orig_ch))
                continue
            ch_copy = dict(orig_ch)
            ch_copy["narration_blocks"] = cleaned_blks
            merged_chapters.append(ch_copy)
            changed_chapters += 1

        if changed_chapters == 0:
            return False, video_title, overview_hook, chapters
        merged_total_words = sum(
            len(str(b.get("text") or "").split())
            for ch in merged_chapters
            for b in (ch.get("narration_blocks") or [])
            if isinstance(b, dict)
        )
        if orig_total_words >= 60 and merged_total_words < int(orig_total_words * 0.88):
            return False, video_title, overview_hook, chapters

        new_title = _clip_words(str(parsed.get("video_title") or video_title).strip(), 54)
        new_hook = " ".join(str(parsed.get("overview_hook") or overview_hook).strip().split()[:12])
        if _has_banned(new_title):
            new_title = video_title
        if _has_banned(new_hook):
            new_hook = overview_hook
        return True, (new_title or video_title), (new_hook or overview_hook), merged_chapters
    except Exception:
        return False, video_title, overview_hook, chapters


def _expand_underdense_script(
    *,
    chapters: list[dict[str, Any]],
    budgets: dict[int, dict[str, Any]],
    dialogue_cast: dict[str, dict[str, str]] | None,
    content_vibe: str,
    topic_note: str,
    text_caller: Any,
    banned_words: tuple[str, ...] | list[str] = (),
    max_attempts: int = 2,
    director_emo_profile: str = "f5",
    serious_ctx: bool = False,
) -> tuple[bool, list[dict[str, Any]]]:
    """Universal fail-soft density & spacing guard: top up under-dense or sparse-gap chapters."""
    if text_caller is None or not chapters or not isinstance(budgets, dict):
        return False, chapters
    cast = dialogue_cast if isinstance(dialogue_cast, dict) else {}
    valid_speakers = {str(k).strip().upper() for k in cast.keys() if str(k).strip()} or {"A", "B"}
    banned_lower = [str(w).strip().lower() for w in (banned_words or ()) if str(w).strip()]
    valid_emotions = {"excited", "amused", "surprised", "dramatic", "sigh", "chill", "whisper", "throat_clear"}
    _dg_emo_prof = str(director_emo_profile or "f5").strip().lower()
    if _dg_emo_prof in ("gemini", "mixed"):
        _dg_emo_rule = (
            "Không dùng `[cười]`; giữ nguyên `[thở dài]`, `[hắng giọng]`, `[thì thầm]` nếu hợp cảnh.\n"
            if serious_ctx
            else "GIỮ NGUYÊN thẻ cảm xúc đang có và chèn tự nhiên `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` ở câu thêm mới khi hợp ngữ cảnh.\n"
        )
    elif _dg_emo_prof == "vieneu":
        _dg_emo_rule = (
            "Không dùng `[cười]`; giữ `[thở dài]` nếu hợp cảnh.\n"
            if serious_ctx
            else "GIỮ NGUYÊN và chèn tự nhiên `[cười]`, `[thở dài]` ở câu thêm mới khi hợp ngữ cảnh (KHÔNG bịa thẻ khác).\n"
        )
    else:
        _dg_emo_rule = "TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông `[...]` (dùng từ cảm thán và dấu câu tự nhiên để giữ cảm xúc).\n"

    def _has_wide_offset_gap(blks: list[dict[str, Any]]) -> bool:
        if not blks:
            return True
        ratios = sorted(max(0.0, min(1.0, float(b.get("offset_ratio") or 0.0))) for b in blks)
        if ratios[0] > 0.28 or (1.0 - ratios[-1]) > 0.36:
            return True
        return any((ratios[j + 1] - ratios[j]) > 0.36 for j in range(len(ratios) - 1))

    def _find_under_targets(cur_chapters: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        found: dict[int, dict[str, Any]] = {}
        for i, ch in enumerate(cur_chapters):
            if not isinstance(ch, dict):
                continue
            ci = int(ch.get("index") or (i + 1))
            binfo = budgets.get(ci) or budgets.get(str(ci))
            if not isinstance(binfo, dict):
                continue
            tgt_w = int(binfo.get("target_words") or 0)
            tgt_t = max(3, int(binfo.get("target_turns") or 3))
            blks = [b for b in (ch.get("narration_blocks") or []) if isinstance(b, dict) and str(b.get("text") or "").strip()]
            act_w = sum(len(str(b.get("text") or "").split()) for b in blks)
            is_under_words = tgt_w >= 35 and act_w < int(tgt_w * 0.90)
            is_sparse_turns = tgt_w >= 25 and len(blks) < max(3, tgt_t - 1)
            is_wide_gap = tgt_w >= 25 and _has_wide_offset_gap(blks)
            if is_under_words or is_sparse_turns or is_wide_gap:
                found[ci] = {
                    "target_words": tgt_w,
                    "actual_words": act_w,
                    "target_turns": max(len(blks) + 1, tgt_t),
                    "chapter": ch,
                }
        return found

    def _normalize_offsets(blks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        n = len(blks)
        if n <= 0:
            return blks
        lo, hi = 0.04, 0.90
        step = (hi - lo) / max(1, n - 1) if n > 1 else 0.0
        for idx_b, b in enumerate(blks):
            b["offset_ratio"] = round(lo if n == 1 else (lo + idx_b * step), 3)
        return blks

    cur_chapters = list(chapters)
    updated_any = False
    for _attempt in range(max(1, int(max_attempts))):
        under_targets = _find_under_targets(cur_chapters)
        if not under_targets:
            break
        payload_chs = [
            {
                "index": ci,
                "actual_words": meta["actual_words"],
                "target_words": meta["target_words"],
                "target_turns": meta["target_turns"],
                "narration_blocks": [
                    {
                        "speaker": str(b.get("speaker") or "A").strip().upper(),
                        "offset_ratio": float(b.get("offset_ratio") or 0.0),
                        "frame_id": str(b.get("frame_id") or "").strip().upper(),
                        "emotion": str(b.get("emotion") or "amused").strip().lower(),
                        "text": str(b.get("text") or "").strip(),
                    }
                    for b in (meta["chapter"].get("narration_blocks") or [])
                    if isinstance(b, dict) and str(b.get("text") or "").strip()
                ],
            }
            for ci, meta in sorted(under_targets.items())
        ]
        prompt = (
            "=== BỔ SUNG MẬT ĐỘ THOẠI (DENSITY GUARD — NONSTOP/TURBO) ===\n"
            f"Vibe: `{content_vibe}` | Bối cảnh thật (không bịa sự kiện): {str(topic_note or '').strip()[:650]}\n"
            "Các chương dưới đây đang bị THƯA thoại hoặc CÓ KHOẢNG LẶNG DÀI so với ngân sách. Hãy GIỮ NGUYÊN ý hay hiện có và **bổ sung thêm các lượt tung hứng/bình luận sắc sảo, ngắn gọn (9–15 từ/lượt)** "
            "rải đều `offset_ratio` (0.04..0.90) để mỗi chương đạt **92%–105% `target_words`** và không có khoảng lặng quá dài.\n"
            f"Dàn nhân vật hợp lệ: {', '.join(sorted(valid_speakers))}\n"
            f"{_dg_emo_rule}"
            f"CHƯƠNG CẦN BỔ SUNG:\n{json.dumps(payload_chs, ensure_ascii=False)}\n"
            'Chỉ trả về 1 JSON object: {"chapters":[{"index":1,"narration_blocks":[{"speaker":"A","offset_ratio":0.1,"frame_id":"F01","emotion":"amused","text":"..."}]}]}'
        )
        try:
            raw = str(text_caller(prompt) or "").strip()
            parsed = _extract_json_block(raw) if raw else None
            ai_chs = parsed.get("chapters") if isinstance(parsed, dict) else None
            if not isinstance(ai_chs, list):
                continue
            by_idx = {int(c.get("index") or 0): c for c in ai_chs if isinstance(c, dict)}
            out_chapters: list[dict[str, Any]] = []
            attempt_updated = False
            for i, ch in enumerate(cur_chapters):
                if not isinstance(ch, dict):
                    out_chapters.append(ch)
                    continue
                ci = int(ch.get("index") or (i + 1))
                if ci not in under_targets or ci not in by_idx:
                    out_chapters.append(ch)
                    continue
                meta = under_targets[ci]
                orig_blocks = [b for b in (ch.get("narration_blocks") or []) if isinstance(b, dict)]
                orig_fids = {str(b.get("frame_id") or "").strip().upper() for b in orig_blocks if str(b.get("frame_id") or "").strip()}
                raw_blks = by_idx[ci].get("narration_blocks")
                if not isinstance(raw_blks, list) or len(raw_blks) < len(orig_blocks):
                    out_chapters.append(ch)
                    continue
                cleaned: list[dict[str, Any]] = []
                for bi, rb in enumerate(raw_blks[:max(24, meta["target_turns"] + 4)]):
                    if not isinstance(rb, dict):
                        continue
                    txt = re.sub(r"\s+", " ", str(rb.get("text") or "")).strip()
                    if not txt or len(txt.split()) < 2:
                        continue
                    if banned_lower and any(bw in txt.lower() for bw in banned_lower):
                        continue
                    spk = str(rb.get("speaker") or "A").strip().upper()
                    if spk not in valid_speakers:
                        spk = sorted(valid_speakers)[bi % len(valid_speakers)]
                    try:
                        off_r = max(0.0, min(0.95, float(rb.get("offset_ratio") if rb.get("offset_ratio") is not None else (bi / max(1, len(raw_blks))))))
                    except (TypeError, ValueError):
                        off_r = round(bi / max(1, len(raw_blks)), 2)
                    fid = str(rb.get("frame_id") or "").strip().upper()
                    if fid and fid not in orig_fids:
                        fid = ""
                    emo_v = str(rb.get("emotion") or "amused").strip().lower()
                    if emo_v not in valid_emotions:
                        emo_v = "amused"
                    it: dict[str, Any] = {"speaker": spk, "offset_ratio": round(off_r, 3), "text": txt, "emotion": emo_v}
                    if fid:
                        it["frame_id"] = fid
                    cleaned.append(it)
                if not cleaned:
                    out_chapters.append(ch)
                    continue
                tgt_w = int(meta["target_words"] or 0)
                new_w = sum(len(b["text"].split()) for b in cleaned)
                # Trim trailing turns instead of discarding slightly verbose expansions
                if tgt_w > 0 and new_w > int(tgt_w * 1.45):
                    while len(cleaned) > 3 and sum(len(b["text"].split()) for b in cleaned) > int(tgt_w * 1.38):
                        cleaned.pop()
                    new_w = sum(len(b["text"].split()) for b in cleaned)
                if new_w >= meta["actual_words"] and (new_w > meta["actual_words"] or len(cleaned) >= len(orig_blocks)):
                    _normalize_offsets(cleaned)
                    ch_copy = dict(ch)
                    ch_copy["narration_blocks"] = cleaned
                    out_chapters.append(ch_copy)
                    updated_any = True
                    attempt_updated = True
                else:
                    out_chapters.append(ch)
            if attempt_updated:
                cur_chapters = out_chapters
        except Exception:
            continue
    return updated_any, (cur_chapters if updated_any else chapters)


def _heal_script_silent_gaps(
    chapters: list[dict[str, Any]],
    chapters_plan: list[dict[str, Any]],
    dialogue_cast: dict[str, dict[str, str]] | None = None,
) -> tuple[bool, list[dict[str, Any]]]:
    """Deterministic anti-gap guard: ensure no chapter >= 10s can leave a >= 12s silent hole."""
    if not chapters or not chapters_plan:
        return False, chapters
    plan_by_idx: dict[int, dict[str, Any]] = {}
    for pi, cp in enumerate(chapters_plan, start=1):
        if isinstance(cp, dict):
            plan_by_idx[int(cp.get("index") or pi)] = cp
    cast = dialogue_cast if isinstance(dialogue_cast, dict) else {}
    spk_order = sorted(str(k).strip().upper() for k in cast.keys() if str(k).strip()) or ["A"]
    fallback_keys = ("journey", "discovery", "activity", "opening")
    used_texts: set[str] = {
        str(b.get("text") or "").strip()
        for ch in chapters
        if isinstance(ch, dict)
        for b in (ch.get("narration_blocks") or [])
        if isinstance(b, dict) and str(b.get("text") or "").strip()
    }
    pool_all = [
        line
        for key in fallback_keys
        for line in (FALLBACK_VLOG_POOL.get(key) or [])
        if isinstance(line, str) and line.strip()
    ]
    pool_cursor = 0
    healed_any = False
    out_chapters: list[dict[str, Any]] = []
    for i, ch in enumerate(chapters):
        if not isinstance(ch, dict):
            out_chapters.append(ch)
            continue
        ci = int(ch.get("index") or (i + 1))
        cp = plan_by_idx.get(ci) or {}
        try:
            ch_dur = max(0.0, float(cp.get("end_sec") or 0.0) - float(cp.get("start_sec") or 0.0))
        except (TypeError, ValueError):
            ch_dur = 0.0
        if ch_dur < 10.0:
            out_chapters.append(ch)
            continue
        blks = [
            dict(b)
            for b in (ch.get("narration_blocks") or [])
            if isinstance(b, dict) and str(b.get("text") or "").strip()
        ]
        min_turns = max(2, int(math.ceil(ch_dur / 8.5)))
        ch_changed = False
        while len(blks) < min_turns and pool_all:
            picked_line = ""
            for _ in range(len(pool_all)):
                cand = pool_all[pool_cursor % len(pool_all)]
                pool_cursor += 1
                if cand not in used_texts:
                    picked_line = cand
                    used_texts.add(cand)
                    break
            if not picked_line:
                picked_line = pool_all[pool_cursor % len(pool_all)]
                pool_cursor += 1
            blks.append(
                {
                    "speaker": spk_order[len(blks) % len(spk_order)],
                    "offset_ratio": 0.5,
                    "emotion": "chill",
                    "text": picked_line,
                }
            )
            ch_changed = True
        if blks:
            ratios = [max(0.0, min(1.0, float(b.get("offset_ratio") or 0.0))) for b in blks]
            lead_gap = ratios[0] * ch_dur
            tail_gap = (1.0 - ratios[-1]) * ch_dur
            mid_gaps = [(ratios[j + 1] - ratios[j]) * ch_dur for j in range(len(ratios) - 1)]
            needs_respace = ch_changed or lead_gap >= 6.0 or tail_gap >= 9.0 or any(g >= 9.0 for g in mid_gaps)
            if needs_respace:
                n = len(blks)
                lo, hi = 0.04, 0.88
                step = (hi - lo) / max(1, n - 1) if n > 1 else 0.0
                for j, b in enumerate(blks):
                    b["offset_ratio"] = round(lo if n == 1 else (lo + j * step), 3)
                ch_changed = True
        if ch_changed:
            ch_copy = dict(ch)
            ch_copy["narration_blocks"] = blks
            out_chapters.append(ch_copy)
            healed_any = True
        else:
            out_chapters.append(ch)
    return healed_any, (out_chapters if healed_any else chapters)


def _resolve_director_emotion_profile(
    voice_preset: str = "",
    secondary_voice_preset: str = "",
    dialogue_guests: list[dict[str, str]] | None = None,
    expressive_voice_mode: str = "off",
) -> str:
    """Determine AI Director emotion/tag strategy from active character TTS engines."""
    eff_expr = str(expressive_voice_mode or "off").strip().lower()
    raw_ids: list[str] = []
    if str(voice_preset or "").strip():
        raw_ids.append(str(voice_preset).strip())
    sec = str(secondary_voice_preset or "").strip()
    if sec and sec.lower() not in ("off", "none"):
        raw_ids.append(sec)
    for g in (dialogue_guests or []):
        if isinstance(g, dict) and str(g.get("voice_preset") or "").strip():
            raw_ids.append(str(g["voice_preset"]).strip())
    if not raw_ids:
        return "vieneu" if eff_expr == "vieneu" else "f5"
    buckets: set[str] = set()
    for vp in raw_ids:
        low = vp.lower()
        if low.startswith("random_"):
            buckets.add("f5")
            continue
        spec = _ve.resolve_voice_preset(vp)
        eng = str(spec.get("tts_engine") or "edge_tts").strip().lower()
        if eng == "gemini_tts":
            buckets.add("gemini")
        elif eng == "vieneu_preset":
            buckets.add("vieneu")
        elif eng == "vietvoice_tts":
            buckets.add("vietvoice")
        elif eng == "f5_tts":
            buckets.add("vieneu" if eff_expr == "vieneu" else "f5")
        else:
            buckets.add("f5")
    if len(buckets) == 1:
        return next(iter(buckets))
    return "mixed"


def generate_longform_chapter_script(
    plan: dict[str, Any],
    ordered_clips: list[dict[str, Any]],
    topic_note: str = "",
    content_vibe: str = "outdoor_picnic",
    vlog_title: str = "",
    gemini_api_key: str = "",
    agy_caller: Any = None,
    preview_dir: Path | None = None,
    avoid_title_style: str = "",
    preferred_title_style: str = "",
    preferred_subtitle_style: str = "",
    preferred_accent_color: str = "",
    preferred_color_palette: str = "auto",
    pacing_preset: str = "auto",
    overview_enabled: bool = False,
    overview_hook_text: str = "",
    hook_style: str = "auto",
    trailer_enabled: bool = False,
    trailer_hook_text: str = "",
    next_project_title: str = "",
    next_project_brief: str = "",
    prev_project_title: str = "",
    prev_project_brief: str = "",
    prev_project_ending: str = "",
    series_shared_brief: str = "",
    series_episode_focus: str = "",
    series_prev_recap_hook: str = "",
    series_name: str = "",
    series_ep_index: int = 0,
    series_ep_total: int = 0,
    show_series_badge: bool = True,
    dialogue_mode: bool = False,
    ai_auto_director: bool = False,
    dialogue_persona: str = "",
    speaker_a_name: str = "",
    speaker_b_name: str = "",
    speaker_a_personality: str = "",
    speaker_b_personality: str = "",
    strict_ai: bool = True,
    cli_vision_caller: Any = None,
    cli_retry_caller: Any = None,
    record_api_call: Any = None,
    keep_original_speech_for_coverage: bool = True,
    words_per_sec: float = 4.6,
    sfx_level: str = "subtle",
    dialogue_guests: list[dict[str, str]] | None = None,
    dialogue_cast_balance: str = "hosts_guests",
    opening_catchphrase: str = "",
    raw_speech_pops: str = "auto",
    expressive_voice_mode: str = "off",
    voice_preset: str = "",
    secondary_voice_preset: str = "",
    style_preset_id: str = "",
) -> dict[str, Any]:
    """Generate structured non-repeating Vlog chapters with Intro/Chapter cards/Outro & breathing narration."""
    _sp_block = ""
    _eff_vibe = content_vibe
    if str(style_preset_id or "").strip():
        try:
            import style_presets as _sp_mod
        except ImportError:
            try:
                from scripts import style_presets as _sp_mod
            except Exception:
                _sp_mod = None
        if _sp_mod is not None:
            _sp_data = _sp_mod.load_style_preset(str(style_preset_id).strip())
            if _sp_data:
                _sp_rec_vibe = str((_sp_data.get("recommended_config") or {}).get("content_vibe") or "").strip()
                if _eff_vibe == "learned_dna" and _sp_rec_vibe:
                    _eff_vibe = _sp_rec_vibe
                _sp_block = _sp_mod.format_style_preset_prompt_block(str(style_preset_id).strip())
    vibe_meta = _sd.get_content_vibe_meta(_eff_vibe if _eff_vibe != "learned_dna" else "outdoor_picnic")
    vp_prof = get_vibe_editing_profile(_eff_vibe, pacing_preset=pacing_preset)
    topic = (topic_note or "").strip() or "Chuyến dã ngoại trải nghiệm thiên nhiên cuối tuần"
    chapters_plan = plan.get("chapters") or [
        {"index": 1, "start_sec": 0.0, "end_sec": float(plan.get("target_duration_sec") or 300.0)}
    ]
    n_chap = len(chapters_plan)
    total_dur = float(plan.get("target_duration_sec") or 300.0)
    # Scale narration density by Vibe Editing Profile & Pacing Preset
    word_mult = float(vp_prof.get("word_multiplier") or 1.0)
    target_total_words = max(120, min(3400, int(round(total_dur * 1.05 * word_mult))))
    words_per_chap = max(38, int(round(target_total_words / max(1, n_chap))))
    blocks_per_chap = int(vp_prof.get("blocks_per_chap") or (4 if word_mult >= 1.35 else 2))
    director_rules = _build_vibe_director_rules(_eff_vibe, n_chap)
    if _sp_block:
        director_rules = director_rules + _sp_block
    if sfx_level == "off":
        director_rules = "\n".join(re.sub(r"[,;] (?:có thể )?chèn .*", "", rule)
                                   for rule in director_rules.splitlines() if "[SFX:" not in rule
                                   or not rule.startswith("- HIỆU ỨNG")) + "\n"
    guests = dict(zip("CD", dialogue_guests or []))
    dialogue_mode = dialogue_mode or bool(guests)
    sfx_rule = (
        "- SFX TẮT: Bỏ qua mọi gợi ý âm thanh của vibe. Không chèn thẻ [SFX:...] và đặt sfx_transition=none. "
        "Vẫn dùng được cắt phản ứng, khoảng nghỉ và sticker khi cảnh cần.\n"
        if sfx_level == "off" else
        "- SFX: Gợi ý âm thanh của vibe đều là tùy chọn. Chỉ đặt hiệu ứng khi làm rõ phản ứng hoặc chuyển ý.\n"
    )
    eff_pacing = str(vp_prof.get("pacing_preset") or "auto").strip().lower()
    pacing_prompt_rule = ""
    word_range_hint = "18-28 từ/đoạn"
    if eff_pacing == "fast":
        word_range_hint = "24-32 từ/đoạn"
        pacing_prompt_rule = (
            f"- MẬT ĐỘ THOẠI NHANH & DÀY (FAST): BẮT BUỘC viết đủ {blocks_per_chap} đoạn (`narration_blocks`) cho MỖI chương, mỗi đoạn dài {word_range_hint}, câu văn cuốn hút liên tiếp nhau, hạn chế tối đa khoảng trống im lặng.\n"
        )
    elif eff_pacing == "turbo":
        word_range_hint = "10–16 từ/lượt"
        pacing_prompt_rule = (
            f"- MẬT ĐỘ THOẠI DỒN DẬP: Dùng các lượt {word_range_hint} ở cả một giọng và đối thoại, phân bổ số lượt theo ngân sách B-roll từng chương bên dưới.\n"
        )
    elif eff_pacing == "nonstop":
        word_range_hint = "12–20 từ/lượt"
        pacing_prompt_rule = (
            f"- MẬT ĐỘ THOẠI LIÊN TỤC (NON-STOP TIKTOK TREND): Viết đủ {blocks_per_chap} lượt ({word_range_hint}) mỗi chương để thoại AI gần như LIÊN TỤC xuyên suốt 80–90% video, hạn chế tối đa khoảng im lặng, tung hứng nhanh gọn và giàu miếng hài.\n"
        )
    elif eff_pacing == "chill":
        word_range_hint = "16-22 từ/đoạn"
        pacing_prompt_rule = (
            f"- MẬT ĐỘ THOẠI CHẬM RÃI (CHILL): Viết {blocks_per_chap} đoạn gọn tinh tế ({word_range_hint}) mỗi chương để nhường khoảng thở B-roll và âm thanh môi trường.\n"
        )
    elif eff_pacing in ("balanced", "auto"):
        word_range_hint = "18-26 từ/đoạn"
        pacing_prompt_rule = (
            f"- MẬT ĐỘ THOẠI NĂNG ĐỘNG VỪA ({eff_pacing.upper()}): Viết đủ {blocks_per_chap} đoạn ({word_range_hint}) mỗi chương phân bố hợp lý trên cảnh B-roll, tránh để trống im lặng quá 8–10 giây liên tiếp.\n"
        )

    _eff_ch_durs: list[float] = []
    _is_flex_audio = bool(plan.get("flexible_audio"))
    for _ch_p in chapters_plan:
        _c0 = float(_ch_p.get("start_sec") or 0.0)
        _c1 = float(_ch_p.get("end_sec") or _c0)
        _cdur = max(0.0, _c1 - _c0)
        if _cdur <= 0.0:
            continue
        _elig_explicit = _ch_p.get("eligible_sec")
        if _elig_explicit is not None:
            _eff_ch_durs.append(max(12.0, float(_elig_explicit)))
            continue
        _prot_sec = 0.0
        if keep_original_speech_for_coverage and (plan.get("segments") or []):
            _p_wins: list[tuple[float, float]] = []
            for _sg in plan.get("segments") or []:
                if _sg.get("is_overview") or not (_sg.get("keep_original_speech") or _sg.get("speech_windows_tl")):
                    continue
                for _w in (_sg.get("speech_windows_tl") or []):
                    if isinstance(_w, (list, tuple)) and len(_w) == 2:
                        _w0, _w1 = max(_c0, float(_w[0])), min(_c1, float(_w[1]))
                        if _w1 > _w0:
                            _p_wins.append((_w0, _w1))
            if _p_wins:
                _p_wins.sort()
                _m0, _m1 = _p_wins[0]
                for _w0, _w1 in _p_wins[1:]:
                    if _w0 <= _m1:
                        _m1 = max(_m1, _w1)
                    else:
                        _prot_sec += _m1 - _m0
                        _m0, _m1 = _w0, _w1
                _prot_sec += _m1 - _m0
        # Flexible V3 narrates over most background speech and only protects ~20-25% (up to ~20% of chapter)
        _sub_sec = min(_prot_sec * 0.25, _cdur * 0.20) if _is_flex_audio else min(_prot_sec, _cdur * 0.55)
        _eff_ch_durs.append(max(12.0, _cdur - _sub_sec))
    avg_ch_dur = (sum(_eff_ch_durs) / len(_eff_ch_durs)) if _eff_ch_durs else (total_dur / max(1, n_chap))
    if eff_pacing == "chill":
        dlg_turns_target = max(4, min(7, int(round(avg_ch_dur / 13.0))))
    elif eff_pacing == "nonstop":
        dlg_turns_target = max(8, min(16, int(round(avg_ch_dur / 3.8))))
    elif eff_pacing in ("fast", "turbo"):
        dlg_turns_target = max(8, min(12, int(round(avg_ch_dur / 6.5))))
    else:
        dlg_turns_target = max(6, min(10, int(round(avg_ch_dur / 8.5))))

    segments_plan = plan.get("segments") or []
    clip_summary = ", ".join(
        f"Cảnh {c['order']}: {Path(c['name']).stem} ({c['duration_sec']:.0f}s)" for c in ordered_clips[:24]
    )

    # Discover real BGM tracks so AI director can assign per-chapter mood BGM
    bgm_dir_p = PROJECT_ROOT / "06_assets_audio" / "bgm"
    bgm_catalog: list[str] = []
    if bgm_dir_p.exists():
        bgm_catalog = sorted(
            p.name
            for p in bgm_dir_p.iterdir()
            if p.is_file() and p.suffix.lower() in (".wav", ".mp3", ".m4a", ".aac", ".ogg")
        )
    bgm_catalog_set = set(bgm_catalog)
    bgm_stem_map = {Path(fn).stem.lower(): fn for fn in bgm_catalog}

    # Group timeline segments & representative frames strictly by Chapter so AI sees what happens in EACH chapter
    chapter_frame_specs: list[dict[str, Any]] = []
    chap_desc_lines: list[str] = []
    flexible_v3 = plan.get("flexible_audio_version") == 3
    protected = original_speech_windows(plan, keep_original_speech_for_coverage)
    frames_per_chap = 6 if (eff_pacing in ("fast", "turbo", "nonstop") or vp_prof.get("tight_pacing")) else (4 if n_chap <= 4 else 3)
    for ch in chapters_plan:
        ch_idx = int(ch.get("index") or 1)
        ch_st = float(ch.get("start_sec") or 0.0)
        ch_en = float(ch.get("end_sec") or total_dur)
        ch_segs = [s for s in segments_plan if int(s.get("chapter_index") or 0) == ch_idx]
        if not ch_segs and segments_plan:
            ch_segs = [
                s for s in segments_plan
                if float(s.get("timeline_end") or 0.0) > ch_st and float(s.get("timeline_start") or 0.0) < ch_en
            ]
        ch_clip_names: list[str] = []
        for s in ch_segs:
            nm = Path(str(s.get("source") or s.get("abs_path") or "")).stem
            if nm and nm not in ch_clip_names:
                ch_clip_names.append(nm)
        ch_span_s = max(1.0, ch_en - ch_st)
        free_sec = sum(b-a for a,b in free_windows(protected, ch_st, ch_en))
        speech_cue_tag = f" [Còn {free_sec:.1f}s ngoài âm gốc cần giữ]"
        clip_tag = f" [Cảnh quay: {', '.join(ch_clip_names[:5])}]" if ch_clip_names else ""
        chap_desc_lines.append(f"- Chương {ch_idx} ({ch_st:.0f}s -> {ch_en:.0f}s | {len(ch_segs)} shot){clip_tag}{speech_cue_tag}")

        if ch_segs:
            if frames_per_chap >= 6:
                ratios = [0.06, 0.24, 0.44, 0.64, 0.82, 0.94]
            elif ch_span_s >= 35.0 or frames_per_chap >= 4:
                ratios = [0.08, 0.34, 0.62, 0.86]
            elif frames_per_chap == 3:
                ratios = [0.16, 0.50, 0.84]
            else:
                ratios = [0.22, 0.72]
            picked_indices: list[int] = []
            for r in ratios:
                target_t = ch_st + r * ch_span_s
                si = next(
                    (
                        idx_seg
                        for idx_seg, seg_cand in enumerate(ch_segs)
                        if float(seg_cand.get("timeline_start") or 0.0) <= target_t <= float(seg_cand.get("timeline_end") or 0.0)
                    ),
                    -1,
                )
                if si < 0:
                    si = min(
                        range(len(ch_segs)),
                        key=lambda idx_seg: abs(
                            0.5 * (float(ch_segs[idx_seg].get("timeline_start") or 0.0) + float(ch_segs[idx_seg].get("timeline_end") or 0.0))
                            - target_t
                        ),
                    )
                if si not in picked_indices or len(ch_segs) == 1:
                    picked_indices.append(si)
                    seg = ch_segs[si]
                    seg_dur = float(seg.get("duration") or 2.0)
                    seek_in_clip = float(seg.get("start") or 0.0) + seg_dur * (0.25 if len(picked_indices) == 1 else 0.55)
                    tl_st = float(seg.get("timeline_start") or ch_st)
                    tl_en = float(seg.get("timeline_end") or (tl_st + seg_dur))
                    tl_t = tl_st + seg_dur * 0.5
                    off_r = round(max(0.02, min(0.92, (tl_st - ch_st) / ch_span_s)), 2)
                    chapter_frame_specs.append(
                        {
                            "frame_id": f"F{len(chapter_frame_specs) + 1:02d}",
                            "chapter_index": ch_idx,
                            "segment_index": int(seg.get("index") or 0),
                            "ch_start": ch_st,
                            "ch_end": ch_en,
                            "tl_start": tl_st,
                            "tl_end": tl_en,
                            "timeline_sec": tl_t,
                            "offset_ratio": off_r,
                            "abs_path": str(seg.get("abs_path") or ""),
                            "duration_sec": seg_dur,
                            "seek_sec": seek_in_clip,
                            "clip_name": Path(str(seg.get("source") or seg.get("abs_path") or "")).name,
                        }
                    )

    if not chapter_frame_specs:
        # Fallback if plan has no segments
        sample_clips = ordered_clips[:8]
        if len(ordered_clips) > 8:
            step = len(ordered_clips) / 8.0
            sample_clips = [ordered_clips[int(i * step)] for i in range(8)]
        for i, sc in enumerate(sample_clips):
            ch_idx = min(n_chap, 1 + int(i * n_chap / max(1, len(sample_clips))))
            chapter_frame_specs.append(
                {
                    "chapter_index": ch_idx,
                    "ch_start": 0.0,
                    "ch_end": total_dur,
                    "timeline_sec": 0.0,
                    "abs_path": str(sc.get("abs_path") or ""),
                    "duration_sec": float(sc.get("duration_sec") or 2.0),
                    "seek_sec": None,
                    "clip_name": str(sc.get("name") or ""),
                }
            )

    chapter_desc = "\n".join(chap_desc_lines)

    extra_teaser_rules = ""
    trailer_frames = [seg for seg in plan.get("segments", []) if seg.get("is_trailer")][:3]
    hook_style_clean = str(hook_style or "auto").strip().lower()
    hook_style_guide = {
        "contrast": "ƯU TIÊN KIỂU HOOK TƯƠNG PHẢN / BẤT NGỜ (VD: 'Tưởng đi chơi nhẹ nhàng, ai ngờ gặp ngay cảnh này...').",
        "curiosity": "ƯU TIÊN KIỂU HOOK CÂU HỎI TÒ MÒ (VD: 'Đố bạn biết thứ nằm ngay góc kia là gì...').",
        "peak_moment": "ƯU TIÊN KIỂU HOOK CAO TRÀO / ĐỈNH ĐIỂM (VD: 'Khoảnh khắc ở cuối chuyến đi mới thật sự khiến cả hai đứng hình...').",
    }.get(hook_style_clean, "Tự chọn kiểu Hook cuốn nhất theo Vibe (tương phản, câu hỏi tò mò hoặc khoảnh khắc đỉnh điểm).")
    if overview_enabled:
        extra_teaser_rules += (
            f'- THÊM FIELD "overview_hook": 1 câu HOOK 3 GIÂY CỰC CUỐN (8-12 từ — bắt buộc gọn để đọc trọn trong 3.6s) cho đoạn Overview đầu clip. {hook_style_guide} TUYỆT ĐỐI KHÔNG viết kiểu báo cáo nhạt như "Hôm nay cùng mình đi khám phá...", "Lần đầu bay và lái..." hay liệt kê tên file.\n'
            '- THÊM FIELD "hook_headline": 3-6 chữ NGẮN GỌN, ĐẬM CHẤT VLOG NHẬT KÝ / GỢI TÒ MÒ để hiện chữ lớn không hộp (boxless) mở màn video. CẤM tuyệt đối tiêu đề kiểu báo cáo khô khan như "LẦN ĐẦU BAY VÀ LÁI VF3", "HÀNH TRÌNH ĐÀ NẴNG". Hãy viết tự nhiên/hút mắt như: "VLOG 4N3Đ: ĐÀ NẴNG · HUẾ", "MƯA HUẾ THỬ THÁCH VF3", "CHUYẾN ĐI BẤT ỔN NHẤT NĂM?", "6.5 ĐIỂM HAY ĐỈNH NÓC?".\n'
            '- THÊM FIELD "hook_frame_id": đúng 1 mã frame_id (VD: "F04") trong bảng ảnh thể hiện rõ nhất lời hứa của tiêu đề; '
            'ưu tiên cảnh cận/trung có NGƯỜI, biểu cảm hài hoặc hành động cao trào rõ nét. '
            'TRÁNH chọn cảnh ban công trống, view xa, cảnh quay lưng hoặc cảnh chuyển tiếp mờ nhòe làm Cold Open.\n'
        )
    _catchphrase_clean = str(opening_catchphrase or "").strip()[:160]
    _vibe_open_k = str(content_vibe or "").strip().lower()
    _serious_open_vibe = _vibe_open_k in ("cinematic_deep", "detective_mystery", "movie_recap", "docu_natgeo", "retro_nostalgia")
    extra_teaser_rules += (
        "- AI-DIRECTED OPENING (TỰ QUYẾT MỞ MÀN SÁNG TẠO): Ở Chương 1, AI tự chọn đúng 1 cách vào bài đắt nhất theo cảnh đầu & vibe: "
        "(a) vào thẳng giữa cuộc đối đáp đang dở, (b) phản xạ cảm xúc tức thì với chi tiết thật trên hình, "
        "(c) tuyên bố ngược đời / câu hỏi chia phe, hoặc (d) biến tấu câu chào theo đúng bối cảnh clip. "
        "KHÔNG lặp mô-típ mở bài giống máy giữa các video.\n"
    )
    if _catchphrase_clean:
        if _serious_open_vibe:
            extra_teaser_rules += (
                f'- CÂU CHÀO THƯƠNG HIỆU (TÙY CHỌN Ở VIBE NÀY): chủ kênh có câu quen "{_catchphrase_clean}", '
                "nhưng với vibe trầm/trinh thám/review phim hiện tại, AI được **TỰ DO BỎ QUA HOÀN TOÀN** để vào thẳng không khí vụ án/điện ảnh tự nhiên nhất.\n"
            )
        else:
            extra_teaser_rules += (
                f'- CHẤT GIỌNG MỞ ĐẦU GỢI Ý (AI TỰ QUYẾT, KHÔNG ÉP NGUYÊN VĂN): "{_catchphrase_clean}" — '
                "AI có thể biến tấu sáng tạo theo bối cảnh clip (VD lồng ghép tên sự kiện/địa điểm) ở đầu Chương 1 (SAU Hook 0–3.5s) "
                "hoặc bỏ qua để vào thẳng đối đáp nếu câu vào bài tự nhiên và hút hơn.\n"
            )
    _director_emo_profile = _resolve_director_emotion_profile(
        voice_preset=voice_preset,
        secondary_voice_preset=secondary_voice_preset,
        dialogue_guests=dialogue_guests,
        expressive_voice_mode=expressive_voice_mode,
    )
    _serious_emo = bool(
        str(content_vibe or "").strip() in ("cinematic_deep", "retro_nostalgia", "docu_natgeo")
        or re.search(r"đám giỗ|đám tang|tưởng niệm|tang lễ|qua đời|mất mát|chia buồn|trang nghiêm|funeral|condolence", str(topic or ""), re.IGNORECASE)
    )
    if _director_emo_profile == "gemini":
        if _serious_emo:
            extra_teaser_rules += (
                "- CHẾ ĐỘ CẢM XÚC GIỌNG (GEMINI 3.8 TTS · BỐI CẢNH TRANG NGHIÊM / TRẦM): Bắt buộc gán `emotion` phù hợp (`\"chill\"`, `\"sigh\"`, `\"dramatic\"`, `\"whisper\"`, `\"throat_clear\"`) và `delivery` cho từng câu. "
                "TUYỆT ĐỐI KHÔNG dùng `[cười]`; chỉ dùng `[thở dài]`, `[hắng giọng]`, `[thì thầm]` rất tiết chế khi hợp cảnh.\n"
            )
        else:
            extra_teaser_rules += (
                "- CHẾ ĐỘ CẢM XÚC GIỌNG (GEMINI 3.8 TTS): Bắt buộc gán `emotion` đa dạng (`\"amused\"`, `\"excited\"`, `\"surprised\"`, `\"dramatic\"`, `\"sigh\"`, `\"whisper\"`, `\"throat_clear\"`, `\"chill\"`) và `delivery` cho TỪNG câu. "
                "Chủ động chèn tự nhiên 5 thẻ `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` vào đúng điểm nhấn hài/bất ngờ/tâm sự (~1 thẻ mỗi 2 câu, KHÔNG bịa thẻ khác ngoài 5 thẻ này).\n"
            )
    elif _director_emo_profile == "vieneu":
        if _serious_emo:
            extra_teaser_rules += (
                "- CHẾ ĐỘ GIỌNG CẢM XÚC TỰ NHIÊN (VIENEU-TTS · BỐI CẢNH TRANG NGHIÊM / TRẦM): TUYỆT ĐỐI KHÔNG dùng `[cười]`. "
                "Chỉ được dùng `[thở dài]` hoặc `[hắng giọng]` rất tiết chế khi thật sự hợp cảm xúc.\n"
            )
        else:
            extra_teaser_rules += (
                "- CHẾ ĐỘ GIỌNG CẢM XÚC TỰ NHIÊN (VIENEU-TTS): Bắt buộc gán `emotion` + `delivery` rõ ràng và chủ động chèn tự nhiên 2 thẻ bản địa `[cười]`, `[thở dài]` "
                "vào đúng điểm nhấn hài/bất lực (~1 thẻ mỗi 2–3 câu để giọng sống động rõ rệt, KHÔNG bịa thẻ khác ngoài 2 thẻ này).\n"
            )
    elif _director_emo_profile == "vietvoice":
        extra_teaser_rules += (
            "- CHẾ ĐỘ CẢM XÚC GIỌNG (VIETVOICE-TTS MIỀN NAM): TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` (engine này không đọc thẻ `[...]`). "
            "Thay vào đó, BẮT BUỘC phân loại `emotion` chi tiết cho TỪNG câu (`\"amused\"`, `\"excited\"`, `\"surprised\"`, `\"dramatic\"`, `\"sigh\"`, `\"chill\"`) để hệ thống chọn đúng sắc thái cảm xúc miền Nam gốc, "
            "và viết lời thoại bằng từ cảm thán & dấu câu Nam Bộ tự nhiên (VD: \"Trời đất ơi!\", \"Ủa alo?!\", \"Haha thiệt luôn á...\").\n"
        )
    elif _director_emo_profile == "mixed":
        if _serious_emo:
            extra_teaser_rules += (
                "- CHẾ ĐỘ CẢM XÚC GIỌNG (ĐA ENGINE · TRANG NGHIÊM / TRẦM): Bắt buộc gán `emotion` + `delivery` đầy đủ cho MỌI nhân vật. "
                "TUYỆT ĐỐI KHÔNG dùng `[cười]`; có thể chèn `[thở dài]` rất tiết chế (hệ thống tự lọc bỏ thẻ cho nhân vật không hỗ trợ thẻ `[...]`).\n"
            )
        else:
            extra_teaser_rules += (
                "- CHẾ ĐỘ CẢM XÚC GIỌNG (ĐA ENGINE): Bắt buộc gán `emotion` + `delivery` sinh động cho TỪNG câu của MỌI nhân vật. "
                "Chủ động chèn tự nhiên `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` (~1 thẻ mỗi 2–3 câu cho các câu hài/bất ngờ/tâm sự) "
                "kèm từ cảm thán tự nhiên; hệ thống tự động lọc sạch thẻ `[...]` cho nhân vật dùng engine không hỗ trợ.\n"
            )
    else:
        extra_teaser_rules += (
            "- CHẾ ĐỘ CẢM XÚC GIỌNG (F5-TTS / NHỊP TỰ NHIÊN): TUYỆT ĐỐI KHÔNG chèn thẻ ngoặc vuông `[cười]`, `[thở dài]`, `[hắng giọng]`, `[thì thầm]`, `[ngạc nhiên]` (engine này không đọc thẻ `[...]`). "
            "Thay vào đó, BẮT BUỘC gán `emotion` + `delivery` rõ ràng cho TỪNG câu và viết lời thoại giàu nhịp điệu, từ cảm thán và dấu câu tự nhiên (`!`, `?!`, `...`) để giọng mẫu giữ đúng khẩu âm vùng miền và cảm xúc.\n"
        )
    _vibe_arc = VIBE_STORY_ARCS.get(str(content_vibe or "pov_comedy").strip(), VIBE_STORY_ARCS["pov_comedy"])
    _hook_key, _hook_guide = pick_hook_formula(str(content_vibe or ""))
    _pov_key, _pov_guide = pick_pov_angle(str(content_vibe or ""))
    _stk_ids_txt = ", ".join(get_vibe_lottie_ids(content_vibe, limit=52))
    _plan_dur_sec = float(plan.get("target_duration_sec") or 300.0)
    if _plan_dur_sec <= 105.0:
        extra_teaser_rules += (
            f"- CHẾ ĐỘ SHORT-VLOG SIÊU HOOK ({int(round(_plan_dur_sec))}s · TREND TIKTOK/REELS 2025–2026 ĐỂ TĂNG FOLLOW):\n"
            "  + 0–3 GIÂY ĐẦU (COLD OPEN + OPEN LOOP): Tuyệt đối CẤM chào hỏi dài dòng ('Xin chào mọi người', 'Hôm nay mình đi...'). Thả ngay 1 tình huống gay cấn/bất ngờ/câu hỏi bỏ ngỏ (Open Loop) khiến người xem PHẢI ở lại đến cuối mới biết kết quả.\n"
            "  + NHỊP GIỮ CHÂN (PATTERN INTERRUPT): Mỗi 10–14 giây phải có 1 bước ngoặt nhỏ, câu cảm thán, hoặc chuyển góc nhìn để giữ tỷ lệ xem hết > 70%.\n"
            "  + MID-VIDEO MICRO-HOOK: Giữa clip (đầu Chương 2) thả 1 câu kéo tò mò ngắn (VD: 'Và khúc sau mới thật sự bất ổn...', 'Khoan, tưởng vậy là xong nhưng chưa đâu...').\n"
            "  + PAYOFF & FOLLOW TRIGGER CUỐI CLIP: Trả lời thỏa mãn vòng lặp Open Loop đầu clip, sau đó khéo léo chốt bằng 1 câu kích thích Follow hoặc tranh luận comment tự nhiên (VD: 'Tập sau còn pha căng hơn nữa, bấm follow khỏi lỡ nha!' hoặc hỏi ý kiến người xem — TUYỆT ĐỐI KHÔNG nhắc giỏ hàng/bán hàng).\n"
        )
    else:
        extra_teaser_rules += (
            "- RETENTION & FOLLOW GROWTH (VLOG DÀI): Mở đầu bằng Open Loop rõ ràng; cuối mỗi chương dẫn tò mò mượt sang chương sau; câu kết Chương cuối khéo léo để lại 1 câu hỏi gợi comment hoặc lời hẹn tự nhiên kéo Follow cho kênh (KHÔNG sến, KHÔNG bán hàng).\n"
        )
    _vibe_hook_3s = str(vibe_meta.get("hook_3s") or "").strip()
    _vibe_ret_rule = str(vibe_meta.get("retention_rule") or "").strip()
    extra_teaser_rules += _sd.format_vibe_showrunner_prompt_block(content_vibe)
    _gm_list_p = plan.get("golden_moments") or []
    if isinstance(_gm_list_p, list) and _gm_list_p:
        _gm_lines = "\n".join(
            f"  * [{float(g['tl_start']):.1f}s -> {float(g['tl_end']):.1f}s] {g.get('reason') or 'Điểm nhấn gốc'}"
            + (f" — \"{str(g.get('transcript') or '')[:120]}\"" if g.get("transcript") else "")
            for g in _gm_list_p
            if isinstance(g, dict)
        )
        extra_teaser_rules += (
            "- KHOẢNH KHẮC ĐẮT GIÁ BẮT BUỘC GIỮ ÂM GỐC (MUST-KEEP GOLDEN MOMENTS):\n"
            f"{_gm_lines}\n"
            "  * TUYỆT ĐỐI KHÔNG viết lời thuyết minh AI đè vào các khung giây trên — hãy nhường trọn âm thanh gốc (tiếng nói/hát thật) cho người xem thưởng thức!\n"
            "  * Viết 1 câu dẫn mồi cực cuốn NGAY TRƯỚC mốc bắt đầu và 1 câu bình luận cà khịa/cảm xúc NGAY SAU khi kết thúc khoảnh khắc đó.\n"
        )
    if _vibe_hook_3s:
        extra_teaser_rules += f"- HOOK 0–3S ĐÚNG VIBE ({content_vibe}): {_vibe_hook_3s}\n"
    if _vibe_ret_rule:
        extra_teaser_rules += f"- NHỊP GIỮ CHÂN ĐÚNG VIBE ({content_vibe}): {_vibe_ret_rule}\n"
    if n_chap >= 2:
        _calm_bridge = str(content_vibe or "").strip() in ("cinematic_deep", "retro_nostalgia", "docu_natgeo", "outdoor_picnic", "couple_podcast")
        extra_teaser_rules += (
            "- CẦU NỐI TÒ MÒ GIỮA CÁC CHƯƠNG (CURIOSITY BRIDGE): Cuối mỗi chương chưa phải chương kết phải khép bằng 1 câu gợi mở tự nhiên sang chặng sau "
            + ("(nhẹ nhàng, tinh tế, không giật gân)." if _calm_bridge else "(nhá nhẹ pha bất ổn/twist kế tiếp để người xem không lướt đi).")
            + "\n"
        )
    extra_teaser_rules += (
        f"- CÔNG THỨC MỞ BÀI KHÁC BIỆT (`{_hook_key}`): {_hook_guide}\n"
        f"- GÓC NHÌN KỂ CHUYỆN (`{_pov_key}`): {_pov_guide}\n"
        "- KÈO GIỮ CHÂN XUYÊN SUỐT (OPEN LOOP): Ngay mở đầu đặt ra 1 câu hỏi hoặc kèo vui cụ thể (VD: 'Ai tỉnh táo tới cuối?', 'Kèo nào làm cả hội vỡ trận?'), nhắc lại nhẹ ở giữa video, và CHỐT đáp án thật ở cuối kèm câu hỏi rủ người xem bình luận.\n"
        "- CÚ CHUYỂN CẢM XÚC CUỐI VIDEO (CÓ HỒN): Không đùa phẳng từ đầu tới cuối — ở 1–2 câu cuối cùng của chương cuối, hãy lắng lại 1 nhịp chân thành, ấm áp về việc cả hội tụ họp bên nhau (cười → ấm) để người xem nhớ lâu.\n"
        "- PHẢN ỨNG VỚI TIẾNG THẬT: Khi clip gốc có đoạn thoại/tiếng cười thật rõ ràng, hãy bình luận nối đuôi tự nhiên đúng phản ứng vừa nghe thay vì đọc lại từ đầu.\n"
        "- CẤM TIÊU ĐỀ / PHỤ ĐỀ KHUÔN MẪU LẶP LẠI: TUYỆT ĐỐI tránh lặp các cụm sáo như 'từ sang chảnh tới hết cứu', 'quay xe tại phòng', 'hơi bất ổn', 'không thể tin nổi', 'một ngày đáng nhớ', 'chưa dừng lại ở đó'. Hãy viết `video_title`, `video_subtitle`, `chapter_subtitle` và tóm tắt lời thoại giàu cảm xúc, mang giọng kể thật của nhóm bạn.\n"
        "- BIỂU CẢM GIỌNG ĐỌC RÕ RỆT: Chủ động gắn `\"emotion\"` đa dạng (`excited`, `amused`, `surprised`, `sigh`, `dramatic`, `chill`) theo từng câu — tránh để đa số câu rơi vào `neutral`. Dùng tự nhiên dấu `!`, `?`, `...` và thán từ đời thường ('Ủa trời ơi!', 'Thôi xong rồi...', 'Khoan đã nha!') để giọng đọc lên xuống có hồn.\n"
        f"- CẤU TRÚC KỂ CHUYỆN THEO VIBE ({content_vibe}): {_vibe_arc}\n"
        "- NHỊP THOẠI PING-PONG TỰ NHIÊN: Xen kẽ câu dẫn 12–16 từ với câu ngắt lời/chốt siêu ngắn 2–5 từ (VD: \"Ủa alo?\", \"Thôi xong!\", \"Nghe mùi xui\"). "
        "Tránh văn mẫu AI lặp lại (\"tưởng... ai ngờ...\", \"không thể tin nổi\", \"một ngày đáng nhớ\", \"chưa dừng lại ở đó\").\n"
        "- ĐẠO DIỄN STICKER ĐỘNG, CHỮ BAY & SFX TREND (TRỰC TIẾP TRONG `narration_blocks`, 0 LƯỢT AI THÊM):\n"
        "  * VISUAL GROUNDING & STICKER ĐÚNG NGỮ CẢNH: Mỗi câu thoại phải neo chặt vào chi tiết THẬT thấy trong khung hình (màu sắc, thao tác tay, biểu cảm, đồ vật, bối cảnh). Gắn `sticker_id` PHẢI khớp 1-1 với ngữ cảnh đó (đồ ăn → sticker đồ ăn, bất ngờ → sticker bất ngờ, di chuyển → sticker xe/máy bay), tuyệt đối không bịa cảnh hay gắn sticker lạc quẻ.\n"
        f"  * Chỉ gắn `\"sticker_id\"` khi THẤY RÕ 1 hành động/vật thể/cảm xúc cụ thể từ danh sách: [{_stk_ids_txt}] (khoảng 40–60% lượt đắt giá; THÀ ÍT MÀ ĐÚNG còn hơn rải emoji chung chung như mặt cười/kính râm lạc quẻ). "
        "KHÔNG chọn mặt ngủ hay sticker lạc quẻ với cảnh đang quay.\n"
        "  * Với khoảng 30–45% lượt thoại đắt giá (setup/punchline/reaction), gắn `\"pop_text\"` (2–5 từ tiếng Việt bắt trend, VD: \"MẤT HÌNH TƯỢNG!\", \"CỨU TUI!\", \"TOANG RỒI!\", \"Ủa alo??\", \"ĐỈNH NÓC!\").\n"
        "  * Tùy chọn `\"sticker_motion\"`: chọn 1 chuyển động khớp cảm xúc câu trong [\"bounce_pop\", \"stamp_slam\", \"drop_bounce\", \"orbit_peek\", \"double_combo\", \"float_drift\", \"flip_reveal\"].\n"
        "  * Tối đa 2–3 pha cao trào/lật kèo đắt nhất, có thể gắn `\"comic_burst\"` (chữ nổ truyện tranh 1–3 từ, VD: \"TOANG!\", \"BỂ KÈO!\", \"GẮT!\", \"ĐỈNH!\").\n"
        "  * Tùy chọn `\"sfx_mood\"`: chọn 1 trong [\"boing\", \"cricket\", \"record_scratch\", \"vine_boom\", \"suspense_sting\", \"dramatic_boom\", \"clock_tick\", \"camera_shutter\", \"sparkle_chime\", \"whoosh_impact\", \"tape_rewind\", \"cash_register\", \"notification\"] khi thật sự khớp câu đắt giá.\n"
        "  * Tối đa 1–2 lượt cao trào cả video, có thể gắn `\"mood_meter\": {\"label\": \"ĐỘ BẤT ỔN\", \"percent\": 96, \"sticker_id\": \"fire\"}` (nhãn 2–4 từ hợp cảnh).\n"
        "  * QUYỀN AI SHOWRUNNER (0 lượt AI phụ):\n"
        "    - Cấp video, thêm `\"channel_direction\": {\"hud_tag\": \"NHÃN KÊNH NGẮN <= 24 ký tự\", \"hook_style\": \"meme_pop|case_file|cinema_trailer|debate_vs|foodie_guide|travel_stamp|a24_minimal|podcast_warm\", \"running_gag\": \"câu đùa/manh mối lặp xuyên suốt\"}`.\n"
        "    - Cấp câu (`narration_blocks`), tùy chọn `\"camera_fx\"`: `\"punch_zoom\"` (nhấn phản ứng), `\"dramatic_bw\"` (tối đa 2–3 pha fail/sốc/phản bội đen trắng), `\"flash_impact\"` (tối đa 3–4 cú punchline chớp sáng), `\"rgb_glitch\"` (giật lệch màu RGB 0.24s ở cú lật kèo/twist), `\"slow_push_in\"` (zoom êm 1.0→1.06 điện ảnh cho khoảnh khắc cảm xúc/phong cảnh, tối đa 4), hoặc `\"soft_bw_memory\"` (tông hoài niệm giảm bão hòa dịu mắt, tối đa 3). Vibe trầm/sâu lắng ưu tiên `\"slow_push_in\"` và `\"soft_bw_memory\"`.\n"
        "    - Cấp câu (`narration_blocks`), tùy chọn `\"overlay_card\"`: `{\"type\": \"rating_card|vs_scoreboard|context_note\", \"label\": \"TIÊU ĐỀ <= 24 ký tự\", \"value\": \"GIÁ TRỊ <= 18 ký tự\"}` (tối đa 2–3 thẻ cả video).\n"
    )
    if trailer_enabled:
        next_ctx = ""
        if next_project_title or next_project_brief:
            next_ctx = f" (Thông tin Tập tiếp theo: Tiêu đề='{next_project_title}', Brief='{next_project_brief[:220]}')"
        extra_teaser_rules += (
            f'- THÊM FIELD "trailer_hook": câu hỏi hoặc chi tiết tương phản gợi tò mò (8–14 từ) cho đoạn nhá hàng{next_ctx}. '
            'Bám brief tập sau và ảnh nhá hàng T1–T3 nếu có. Ảnh này chỉ dùng cho trailer. '
            'Không lặp câu chào cuối tập hiện tại, không bịa diễn biến. Để trống nếu thiếu căn cứ.\n'
        )
    series_ctx_lines: list[str] = []
    if series_name.strip():
        ep_tag = (
            f"Tập {series_ep_index}/{series_ep_total}"
            if series_ep_index > 0 and series_ep_total > 0
            else (f"Tập {series_ep_index}" if series_ep_index > 0 else "")
        )
        series_ctx_lines.append(
            f"- Đây là {ep_tag + ' của ' if ep_tag else ''}Series '{series_name.strip()}'."
        )
    if show_series_badge and series_ep_index > 0:
        series_ctx_lines.append(
            "- CHUẨN TIÊU ĐỀ SERIES: Nhãn góc và Intro ĐÃ HIỆN SẴN số tập (VD: 'TẬP X/N'). "
            "TUYỆT ĐỐI KHÔNG viết lặp lại 'TẬP 1:', 'TẬP 2:', 'NGÀY 1:', 'NGÀY 2:' ở đầu `video_title`. "
            "Chỉ đặt `video_title` ngắn gọn nêu thẳng điểm nhấn nội dung tập này và giữ cùng cấu trúc/văn phong với tiêu đề Tập trước (nếu có)."
        )
    if series_shared_brief.strip():
        series_ctx_lines.append(f"- Bối cảnh chung cả Series: {series_shared_brief.strip()[:320]}")
    if prev_project_title.strip() or prev_project_brief.strip():
        series_ctx_lines.append(
            f"- Tập trước: '{prev_project_title.strip()}' (Brief: {prev_project_brief.strip()[:220]}). Hãy mở đầu nối mạch tự nhiên với tập trước, tránh lặp lại lời chào/mở bài giống hệt tập trước."
        )
    if prev_project_ending.strip():
        series_ctx_lines.append(
            f"- Lời kết thực tế của Tập trước: \"{prev_project_ending.strip()[:260]}\" (hãy tiếp nối mạch cảm xúc từ câu kết này)."
        )
    if series_prev_recap_hook.strip():
        series_ctx_lines.append(
            f"- Gợi ý câu nối đầu tập: \"{series_prev_recap_hook.strip()[:200]}\" (lồng ghép tự nhiên ở đoạn mở đầu Chương 1)."
        )
    if series_episode_focus.strip():
        series_ctx_lines.append(
            f"- Trọng tâm riêng của tập này (không giẫm sang tập khác): {series_episode_focus.strip()[:240]}"
        )
    if next_project_title.strip() or next_project_brief.strip():
        series_ctx_lines.append(
            f"- Tập sau: '{next_project_title.strip()}' (Brief: {next_project_brief.strip()[:220]}). Phần kết tập này cần để mở nhẹ sang tập sau, nhưng TUYỆT ĐỐI KHÔNG tự bịa cảnh quay của tập khác vào phần thân."
        )
    if series_ctx_lines:
        extra_teaser_rules += "\nNGỮ CẢNH LIÊN KẾT SERIES NHIỀU TẬP:\n" + "\n".join(series_ctx_lines) + "\n"
    if str(content_vibe or "").strip() not in ("retro_nostalgia", "cinematic_deep", "couple_podcast", "docu_natgeo"):
        extra_teaser_rules += (
            "- 3-ACT VIRAL RETENTION ARCHITECTURE (0 lượt AI phụ — BẮT BUỘC):\n"
            "  1) **0–3.5s Hook (`overview_narration`):** Tối đa 14 từ, mở bằng Pattern Interrupt (đối lập mạnh, tự trào sắc hoặc tình huống oái oăm bám chi tiết THẬT ở cao trào). TUYỆT ĐỐI KHÔNG chào hỏi ở 0–3.5s (chào hội chỉ đặt ở đầu Chương 1).\n"
            "  2) **Natural Micro-Transitions cuối mỗi chương (trừ chương cuối):** CẤM câu sáo rỗng kiểu 'bất ngờ thật sự nằm ở...' hay 'chưa dừng lại ở đó'; nối nhẹ bằng 6–10 từ duyên dáng gọi đích danh 1 chi tiết/mốc THẬT sắp tới.\n"
            "  3) **Callback Payoff 8 giây cuối:** Câu kết bắt buộc trả lời/callback trực tiếp tình huống hoặc câu mở ở 0–3.5s bằng tiếng cười hoặc sự ấm áp tự nhiên (TUYỆT ĐỐI KHÔNG ép câu hỏi chia phe giả tạo kiểu 'còn bạn chọn phe nào?' hay 'comment bên dưới').\n"
            "- CHUẨN KHÁN GIẢ KHÓ TÍNH (DUYÊN, ĐỜI THƯỜNG, KHÔNG GỒNG — ANTI-CRINGE):\n"
            "  * **CẤM tả lại đồ vật hiển nhiên trong hình** (ví dụ cấm: 'áo quần treo một góc', 'mặt bàn trắng bày kín đồ', 'đường cây xanh mát rượi', 'người ngồi kín giường'). Thay vào đó hãy nói **ý ngầm / nỗi lòng / pha cà khịa duyên dáng** đằng sau khung hình.\n"
            "  * **CẤM văn mẫu AI & sáo rỗng:** 'chấm X điểm', 'phe phản biện', 'bằng chứng sống', 'chốt lại nha', 'còn bạn chọn phe nào?', 'ai đồng ý comment', 'không thể tin được', 'cực kỳ mãn nhãn'.\n"
            "  * Câu ngắn gọn **6–13 từ**, nhịp tự nhiên như bạn thân ngồi xem lại clip rồi trêu nhau; ưu tiên đối lập hài hước (lúc lên đồ vs lúc tàn tiệc, hẹn giờ vs thực tế, mặt tỉnh bơ vs bên trong rén ngang), chừa khoảng thở cho tiếng cười và không khí thật.\n"
            "- ĐỦ NGỮ CẢNH & ĐIỂM NHẤN (CONTEXT-FIRST STORYTELLING):\n"
            "  * Người xem chưa đi cùng vẫn phải hiểu rõ **Ai · Ở đâu/dịp gì · Chuyện gì đang xảy ra · Điểm nhấn gây cười** ở mỗi chặng.\n"
            "  * **CẤM dồn quá 45% số câu vào chặng chuẩn bị đầu tiên** rồi lướt nhanh cao trào (tiệc / trò chơi / tương tác chính) trong 1–2 câu; mọi sự kiện chính trong Brief phải có ít nhất 2–3 câu rõ tình huống và điểm rơi hài.\n"
            "  * Câu kết cuối cùng **gọn 8–12 từ** để khớp trọn cuối clip, không bị tràn `timing_conflict`.\n"
            "- CƯỜI 75% – THẤM 20% – CHỐT DUYÊN 5%: Nếu bối cảnh có deep talk / đêm khuya / tụ họp cả năm mới gặp, hãy dành **1–2 câu thật lòng, đời thường** ở 20% cuối để câu chuyện có chiều sâu và đáng nhớ (tránh sến súa văn mẫu), rồi chốt bằng 1 câu duyên dáng ấm áp.\n"
            "- ĐỦ MẬT ĐỘ THOẠI (`78%–88%`): Không để khoảng trống im lặng 4–5 giây giữa các cảnh không có tiếng gốc; phân bổ đều câu ngắn gọn dọc theo cả chương.\n"
        )
    if float(total_dur or 0.0) <= 68.0:
        extra_teaser_rules += (
            "- CHẾ ĐỘ CÔ ĐỌNG 1 PHÚT (<= 68s): Video chỉ ~1 phút — MỌI câu thoại phải có độ mặn, duyên hoặc cảm xúc thật; cắt sạch câu đệm kể lể, không lặp ý, để lại khoảng thở cho tiếng cười hiện trường.\n"
        )
    try:
        intel_summary = plan.get("media_intel_summary") or []
        if intel_summary:
            speech_snips = [
                f'- Chương {int(item.get("chapter_index") or 1)} ({float(item.get("timeline_sec") or 0.0):.1f}s -> {float(item.get("end_sec") or 0.0):.1f}s | {item.get("clip_name") or "clip"}): "{str(item.get("text") or "").strip()}"'
                for item in intel_summary
                if str(item.get("text") or "").strip()
            ]
        else:
            speech_snips = _extract_on_camera_speech_snippets(plan, find_binary("ffmpeg"), max_shots=6)
        if speech_snips and flexible_v3:
            extra_teaser_rules += "\nTranscript tham khảo ngữ cảnh, có thể sai. AI được phép nói trên tiếng gốc.\n" + "\n".join(speech_snips) + "\n"
        elif speech_snips:
            extra_teaser_rules += (
                "\nLỜI THOẠI THẬT NHÂN VẬT NÓI TRONG CLIP GỐC (hãy bám sát tình huống thật, tung hứng tự nhiên, không nói đè lên câu thoại và có thể gắn sticker động 'at_sec' đúng khoảnh khắc thoại đắt giá):\n"
                + "\n".join(speech_snips)
                + "\n"
            )
    except Exception:
        pass
    _raw_pop_mode_s2 = _normalize_raw_speech_pops_mode(raw_speech_pops)
    _raw_pop_cands_s2: list[dict[str, Any]] = []
    if _raw_pop_mode_s2 != "off":
        try:
            _raw_pop_cands_s2 = _extract_raw_speech_pop_candidates(plan, clip_audio_mode="auto_duck")[:15]
            if _raw_pop_cands_s2:
                _cand_lines = [f'  - "{c["id"]}": {c["text"]} ({c["at_sec"]:.1f}s)' for c in _raw_pop_cands_s2]
                extra_teaser_rules += (
                    '\nỨNG VIÊN CHỮ BAY TỪ LỜI NÓI THẬT (tùy chọn — chỉ CHỌN từ danh sách, KHÔNG bịa mới, bỏ qua câu nghe nhầm/vô nghĩa):\n'
                    'Nếu thấy câu thật sự tự nhiên/hài/đắt giá, trả thêm `"raw_quote_picks": ["RQ1", ...]` (tối đa 5 mã, có thể để []):\n'
                    + "\n".join(_cand_lines) + "\n"
                )
        except Exception:
            _raw_pop_cands_s2 = []

    vibe_writing_dna = {
        "vlog_genz": (
            "- DNA VĂN PHONG VLOG GENZ: Ngôi xưng gần gũi ('tụi mình' / 'hai đứa' / 'mình'), câu ngắn gọn 8-15 từ, tự nhiên như kể bạn thân, có chút dí dỏm tinh tế (KHÔNG sến, KHÔNG văn mẫu du lịch). "
            "3-5 giây đầu BẮT BUỘC mở bằng tình huống bất ngờ / tương phản hoặc câu hỏi tò mò gắn đúng khung hình thật; nếu là Tập 2+ của Series thì nối thẳng mạch tò mò từ Tập trước chứ không chào lại từ đầu. "
            "Ví dụ gu chuẩn: 'Tưởng sáng nay đi nhẹ nhàng thôi, ai ngờ bước xuống bến đã thấy kèo căng rồi.'\n"
        ),
        "creative_internet": (
            "- DNA VĂN PHONG SÁNG TẠO INTERNET: Nhịp nhanh, cú bẻ lái (plot-twist) bất ngờ, nhấn vào chi tiết hài hước/độc lạ trên khung hình, mở câu bằng tình huống ngược đời + callback dí dỏm. "
            "Ví dụ gu chuẩn: 'Khoan đã, nhìn kỹ góc bên phải xem — tưởng sang chảnh ai ngờ có cú lật cực gắt nha.'\n"
        ),
        "pov_comedy": (
            "- DNA VĂN PHONG POV HÀI HƯỚC: Tự trào duyên, mặn mà, không gồng, không làm lố; nói tỉnh bơ (deadpan) kiểu bạn thân trêu nhau rồi đặt cú twist so sánh kỳ vọng với thực tế, câu ngắn gãy gọn có điểm rơi gây cười thật + callback cuối chương. "
            "Ví dụ gu chuẩn: 'Hẹn nhau đi cho sang, tới nơi đứa nào cũng bận cứu cái nết mình trước.'\n"
        ),
        "outdoor_picnic": (
            "- DNA VĂN PHONG DÃ NGOẠI / NGOÀI TRỜI: Mộc mạc, gần gũi thiên nhiên, nhấn gió nắng thật rồi cài 1 cú lật thực tế đáng yêu/hài nhẹ (VD: chuẩn bị kỹ lắm mà gió/mưa bẻ lái kèo), tránh khoa trương. "
            "Ví dụ gu chuẩn: 'Trời lất phất mưa nhẹ tưởng bể kèo, ai ngờ cái không khí này lại thành điểm cộng đỉnh nhất.'\n"
        ),
        "travel_vlog": (
            "- DNA VĂN PHONG DU LỊCH KHÁM PHÁ: Dẫn dắt mạch lạc như người đi thật chia sẻ mẹo + 1 sự cố/plot-twist nhỏ cực vui ở mỗi chặng (tưởng đi chill ai ngờ thành thử thách sinh tồn nhẹ), chuyển cảnh mượt. "
            "Ví dụ gu chuẩn: 'Tính ghé check-in 5 phút thôi, ai ngờ đứng trú mưa hết luôn buổi chiều mà cười muốn xỉu.'\n"
        ),
        "food_cafe": (
            "- DNA VĂN PHONG ẨM THỰC / CAFE: Tập trung mô tả vị giác, không gian thật kèm cú twist hài về khẩu vị/giá/món bất ngờ nhất (có khen/chê duyên dáng), tuyệt đối không quảng cáo sáo rỗng.\n"
        ),
        "daily_story": (
            "- DNA VĂN PHONG NHẬT KÝ ĐỜI THƯỜNG: Ấm áp, chân thành, như tâm sự cuối ngày nhưng luôn cài 1 cú bẻ lái nhỏ dễ thương & hài hước giữa các nhân vật để người xem bật cười rồi nhớ mãi.\n"
        ),
        "cinematic_deep": (
            "- DNA VĂN PHONG ĐIỆN ẢNH SÂU LẮNG: Ít chữ, giàu hình ảnh và nhịp lắng, chừa khoảng thở cho âm thanh thực; tạo plot-twist cảm xúc tinh tế & nét duyên nhẹ ấm áp (không làm lố, không troll thô).\n"
        ),
        "detective_mystery": (
            "- DNA VĂN PHONG THÁM TỬ / BÍ ẨN: Đặt câu hỏi nghi vấn tréo ngoe ngay đầu chương, điều tra nghiêm túc hài hước (deadpan) từng chi tiết nhỏ rồi tung cú plot-twist không ai đoán trước.\n"
        ),
        "field_report": (
            "- DNA VĂN PHONG PHÓNG SỰ HIỆN TRƯỜNG: Khách quan, sắc bén, đọc tỉnh bơ đối lập hoàn toàn diễn biến hài ở hiện trường để tạo tiếng cười duyên & cú bẻ lái bản tin cuối chương.\n"
        ),
        "couple_podcast": (
            "- DNA VĂN PHONG PODCAST TRÒ CHUYỆN: Nhịp tâm sự thân mật, câu hỏi mở hơi xoáy nhưng dễ thương, lồng cú twist thật lòng khiến cả hai bật cười nhớ kỷ niệm.\n"
        ),
        "couple_debate": (
            "- DNA VĂN PHONG TRANH LUẬN CẶP ĐÔI: Đối đáp nhanh 1 người tung 1 người 'bắt bài', lập luận tỉnh bơ rồi cú plot-twist tự 'phản dam' đối lập kỳ vọng với thực tế.\n"
        ),
        "rpg_quest": (
            "- DNA VĂN PHONG NHIỆM VỤ GAME: Gọi tên thử thách như Quest / Ải / Boss ẩn, tường thuật hào hứng hài hước kiểu đồng đội đi phó bản gặp cú twist boss bất ngờ.\n"
        ),
        "movie_recap": (
            "- DNA VĂN PHONG REVIEW PHIM: Kể như kịch bản bom tấn nhưng chêm bình luận thực tế tỉnh bơ, câu hook úp mở rồi tung plot-twist gắt và nhịp gấp gáp lôi cuốn.\n"
        ),
        "docu_natgeo": (
            "- DNA VĂN PHONG TÀI LIỆU KHÁM PHÁ: Quan sát chuẩn xác nghiêm túc như nhà nghiên cứu thiên nhiên mô tả chuyện đời thường — chính sự nghiêm túc đó tạo duyên hài deadpan & plot-twist hành vi.\n"
        ),
        "retro_nostalgia": (
            "- DNA VĂN PHONG HOÀI NIỆM: Nhẹ nhàng, chân phương, trân trọng từng khoảnh khắc nhỏ; cài so sánh lật lại dí dỏm, ấm áp giữa ngày xưa và bây giờ để người xem mỉm cười (CẤM troll thô).\n"
        ),
    }.get(str(content_vibe or "").strip(), "")

    dialogue_rules = ""
    dialogue_blocks_schema = (
        '      "narration_blocks": [\n'
        '        {"frame_id": "F01", "offset_ratio": 0.14, "emotion": "excited", "text": "Đoạn lời bình mở chương bám sát đúng ảnh F01 (~20-26 từ)."},\n'
        '        {"frame_id": "F02", "offset_ratio": 0.58, "emotion": "chill", "text": "Đoạn lời bình tiếp nối bám sát đúng ảnh F02 (~20-26 từ)."}\n'
        '      ]\n'
    )
    if bool(dialogue_mode):
        vibe_duo = {
            "detective_mystery": "Cặp đôi Thám tử chính (A — sắc bén, suy luận, soi chi tiết lạ) & Trợ lý (B — đặt câu hỏi nghi vấn, phát hiện manh mối bất ngờ, phản biện duyên dáng kiểu Holmes & Watson).",
            "field_report": "Phóng viên hiện trường (A — tường thuật sắc bén đúng diễn biến) & Biên tập viên trường quay (B — hỏi xoáy sâu tình tiết & tóm tắt góc nhìn).",
            "travel_vlog": "Hai người bạn đồng hành cùng bình luận hành trình — A dẫn chuyện/kể trải nghiệm, B phản hồi/hỏi xoáy/nhận xét thật tạo cảm giác tung hứng sinh động.",
            "outdoor_picnic": "Hai người bạn đồng hành cùng bình luận hành trình — A dẫn chuyện/kể trải nghiệm, B phản hồi/hỏi xoáy/nhận xét thật tạo cảm giác tung hứng sinh động.",
            "food_cafe": "Hai tín đồ ẩm thực cùng đi review — A mô tả món/không gian, B đặt câu hỏi thật/chấm điểm vị giác/cà khịa nhẹ cho chân thực.",
            "pov_comedy": "Hai người bạn thân cà khịa duyên dáng — người tung miếng người hứng miếng ngắn gọn sắc sảo.",
            "vlog_genz": "Hai người bạn trẻ bắt nhịp nhanh — tung hứng câu ngắn bắt trend, hỏi đáp tự nhiên.",
            "creative_internet": "Hai reviewer bắt trend mạng — A tung góc nhìn mới lạ/xếp hạng nhanh, B hưởng ứng hoặc thả câu chốt hài hước.",
            "cinematic_deep": "Hai người tri kỷ chiêm nghiệm nhẹ nhàng — A gợi nhớ khung cảnh, B chia sẻ cảm xúc tinh tế ngắn gọn.",
            "daily_story": "Hai thành viên gia đình/bạn thân tâm sự đời thường — A kể lại sự việc, B nhắc chi tiết nhỏ dễ thương.",
            "couple_podcast": "Hai Host thu Podcast — A đặt câu hỏi chạm cảm xúc thật về khoảnh khắc trong clip, B chia sẻ suy nghĩ và bật cười ôn kỷ niệm.",
            "couple_debate": "Cặp đôi tranh luận đối lập — A đóng vai 'Phe Lạc Quan' luôn khen và bao dung, B đóng vai 'Phe Thực Tế' soi chi tiết khó ở/chấm điểm gắt một cách duyên dáng.",
            "rpg_quest": "Hai đồng đội đi ải (Player 1 — người cầm lái/mở đường giao nhiệm vụ; Player 2 — hỗ trợ cảnh báo Boss ẩn, kiểm đồ tiếp tế & báo chỉ số năng lượng).",
            "movie_recap": "Hai bình luận viên tóm tắt phim — A dẫn dắt tình huống kịch tính như narrator phim, B chen vào bình luận thực tế/đoán trước cú twist.",
            "docu_natgeo": "Giáo sư tài liệu (A — giọng bình luận nghiêm túc, phân tích hành vi & thời tiết) & Trợ lý thực địa (B — ghi nhận số liệu/phản hồi dí dỏm).",
            "retro_nostalgia": "Hai người kể chuyện ký ức — cùng xem lại thước phim cũ với giọng ấm áp, trân trọng từng khoảnh khắc nhỏ.",
        }.get(
            str(content_vibe or "").strip(),
            "Hai người bạn/người thân trò chuyện ấm áp khi xem lại hành trình — A gợi chuyện, B phản hồi cảm xúc và hỏi đáp tự nhiên.",
        )
        _exp_spk_a, _exp_spk_b = _resolve_explicit_speaker_names(dialogue_persona, speaker_a_name, speaker_b_name)
        _spk_a_pers = str(speaker_a_personality or "").strip()[:600]
        _spk_b_pers = str(speaker_b_personality or "").strip()[:600]
        _persona_txt = str(dialogue_persona or "").strip()
        _lock_cast_rule = (
            f'  * KHÓA CỨNG VAI GIỌNG (CẤM ĐẢO): Speaker "A" (giọng đọc chính) BẮT BUỘC là "{_exp_spk_a or "Người A"}"; '
            f'Speaker "B" (giọng đọc phụ) BẮT BUỘC là "{_exp_spk_b or "Người B"}". '
            'Mọi câu thoại, xưng hô và `"dialogue_cast"` phải giữ đúng thứ tự A và B này.\n'
            if (_exp_spk_a or _exp_spk_b)
            else ""
        )
        _ab_roles = {}
        if _spk_a_pers:
            _ab_roles["A"] = {"name": _exp_spk_a or "Người A", "personality": _spk_a_pers}
        if _spk_b_pers:
            _ab_roles["B"] = {"name": _exp_spk_b or "Người B", "personality": _spk_b_pers}
        _ab_personality_line = (
            f"  * Tính cách & cách nói riêng của A/B: {json.dumps(_ab_roles, ensure_ascii=False)}\n"
            if _ab_roles
            else ""
        )
        persona_line = (
            f"  * Nhân vật & xưng hô bắt buộc bám theo: {_persona_txt[:600]}\n"
            if _persona_txt
            else ""
        )
        dialogue_rules = (
            "- CHẾ ĐỘ KỊCH BẢN ĐỐI THOẠI:\n"
            f"  * Vai diễn cặp đôi: {vibe_duo}\n"
            f"{_lock_cast_rule}"
            f"{_ab_personality_line}"
            f"{persona_line}"
            '  * CẤM SẾN & CẤM SPAM GỌI TÊN + "ƠI": Tối đa 0–1 lần cả chương được gọi tên/kêu "ơi" (`"Huy ơi"`, `"Vy ơi"`, `"Anh ơi"`, `"Em ơi"`). Hai người đang đi cạnh nhau trò chuyện thật nên KHÔNG gọi tên kiểu diễn kịch ở đầu câu.\n'
            '  * Chỉ thêm lượt đáp khi có chi tiết mới, hỏi điều người xem thực sự muốn biết, hoặc tạo tiếng cười từ tình huống. Bỏ lượt chỉ đồng tình, nhắc lại lời vừa nghe hay bảo người xem chờ cảnh kế.\n'
            '  * Dùng đại từ tự nhiên theo quan hệ và tính cách, tránh gọi tên ở mỗi lượt.\n'
            '  * Trong JSON trả về BẮT BUỘC có trường `"dialogue_cast": {"A": {"name": "tên ngắn <=12 ký tự", "emoji": "1 emoji hợp vibe"}, "B": {"name": "tên ngắn <=12 ký tự", "emoji": "1 emoji hợp vibe"}}` để hiển thị nhãn phụ đề & sticker người đang nói.\n'
            f'  * Mỗi lượt phải có speaker thuộc {", ".join(("A", "B", *guests))}.\n'
            '  * Có thể thêm `"visual_highlight"` bằng `"reaction"`, `"comeback"` hoặc `"punchline"` cho một vài câu đắt khi đổi người nói. Chỉ đánh dấu câu tự nhiên đã cần cho kịch bản. Không thêm câu chỉ để tạo hiệu ứng.\n'
            "  * Tạo cụm đối đáp mở–đáp–chốt. A dẫn tình huống, B phản hồi đúng ý bằng góc nhìn khác, có thể đảo vai theo nhân vật đã chọn. Đùa đúng lúc, tôn trọng nghi lễ. Đừng để một câu hỏi treo hoặc hai người đọc hai danh sách.\n"
            "  * KỂ CHUYỆN & CALLBACK (KHÔNG TƯỜNG THUẬT KHÔ): Tránh câu mô tả máy móc kiểu 'Mọi người đang ngồi ăn uống…', 'Sau đó chúng tôi di chuyển…', 'Khung hình tiếp theo…' và tránh lặp cấu trúc 'tưởng… ai ngờ…'. Khi hợp ngữ cảnh, có thể cài chi tiết ở chương đầu và callback nhẹ ở chương sau (setup → punchline → callback), không bịa sự kiện ngoài hình ảnh/brief.\n"
            "  * CHỐNG LẶP CHI TIẾT & VĂN MẪU AI: Mỗi chi tiết cụ thể từ Brief/ảnh (mốc giờ, màu trang phục, đồ uống, đạo cụ trò chơi, deep talk…) chỉ nhắc tối đa 1 lần (cộng tối đa 1 callback ngắn ở chương cuối). CẤM câu mồi sáo rỗng kiểu AI ('Cú quay xe thật sự nằm ở…', 'Khoan yên bình, … mới làm cả phòng đứng hình', 'Khoan nghỉ, tới lượt … mới lộ…', 'ngồi xuống đây mới lộ bản chất thật', 'tâm sự rất thật'). Ưu tiên nói gọn, đời, duyên thay vì nhồi đủ số câu.\n"
            "  * Cho phép câu phản ứng ngắn 1–3 từ có ngữ cảnh thật (VD: 'Ừ.', 'Khoan.', 'Muộn rồi.') để tạo nhịp tự nhiên; cấm câu đệm rỗng không liên quan.\n"
            "  * CHỐT CHẶN VẬT THỂ & ĐỒ ĂN: Chỉ gọi đúng tên món ăn, đồ uống hoặc đạo cụ khi thấy RÕ trong khung hình; nếu mờ/không chắc giữa bia, trà, nước ngọt hay nước chấm thì gọi chung tự nhiên ('ly nước', 'đồ ăn khuya', 'đồ trên bàn'), CẤM đoán mò tên sai lệch.\n"
            "  * KHÓA TÊN NHÂN VẬT: CẤM tự bịa hoặc gọi tên riêng của người không có trong `dialogue_cast` / Brief; không chắc ai thì gọi 'cả hội', 'mọi người', 'bạn này'.\n"
            "  * BÁM SÁT ĐỔI BỐI CẢNH (CHỐNG TRÔI THOẠI): Đọc kỹ toàn bộ khung hình từ đầu tới cuối chương (nhất là 2 ảnh cuối). Nếu chương chuyển bối cảnh (VD: từ phòng/đêm sang ngoài đường/sáng hôm sau), các lượt cuối BẮT BUỘC xoay sang cảnh mới đó thay vì tiếp tục bình luận cảnh cũ.\n"
            '  * Một người có thể dẫn nhiều lượt liên tiếp. Hai người không nói lặp ý nhau. Đặt mã người nói trong speaker và giữ text chỉ gồm lời đọc.\n'
        )
        if bool(ai_auto_director):
            dialogue_rules += (
                "- CHẾ ĐỘ ĐẠO DIỄN TỔNG LỰC (AI SHOWRUNNER 3.0 — TOÀN PHƯƠNG DIỆN):\n"
                "  * KỊCH BẢN & PLOT-TWIST: Mỗi chương BẮT BUỘC có 1 setup tạo kỳ vọng -> 1 cú **bẻ lái (plot-twist)** hoặc so sánh hài duyên -> 1 **callback** nối về mở đầu để khép vòng cảm xúc.\n"
                "  * NHỊP PHÂN VAI: Cảnh mở màn / ăn uống / hài / đông vui / cao trào → **tung hứng hỏi–đáp nhanh** (1–2 câu ngắn, đổi vai A ↔ B liên tục); cảnh đường đi / phong cảnh / tâm sự / kết lắng đọng → để **1 nhân vật hợp mood** kể liền mạch 2–3 câu sâu lắng, KHÔNG chen ngang vô duyên.\n"
                "  * CHỈ ĐẠO GIỌNG & CẢM XÚC: Biến thiên rõ nhịp giọng theo từng lượt (`excited`, `deadpan`, `whisper`, `shocked`, `laugh`, `chill`) — đặt khoảng ngắt tỉnh bơ ngay trước cú twist để điểm rơi gây cười sắc bén.\n"
                "  * ĐẠO DIỄN ÂM THANH & ĐỒ HỌA 3D/AE: Chủ động gài câu nhấn trùng nhịp **BGM drop / SFX punch / hiệu ứng 3D & After Effects** (ví dụ câu lật kèo ngắn <= 6 từ để bung `plot_twist_bolt` / `cyber_mascot` / `gold_trophy` / cutout AE thật đã mắt).\n"
                "  * Chống đơn điệu: đảm bảo cả 2 nhân vật chính đều có đất diễn rõ theo đúng tính cách (không dồn quá ~75% cả video cho 1 giọng).\n"
            )
        if guests:
            guest_roles = {key: {"name": row["name"], "personality": row.get("personality", "")}
                           for key, row in guests.items()}
            _bal_mode = str(dialogue_cast_balance or "hosts_guests").strip().lower()
            if _bal_mode == "even":
                all_slots = ("A", "B", *guests)
                dialogue_rules += (
                    f"- CHẾ ĐỘ CHIA ĐỀU NHÂN VẬT (ĐỒNG DẪN): {', '.join(all_slots)}. "
                    f"Khách mời/thành viên bổ sung: {json.dumps(guest_roles, ensure_ascii=False)}. "
                    "BẮT BUỘC chia lượt gần đều nhau cho TẤT CẢ nhân vật đã chọn (A, B, "
                    f"{', '.join(guests)}); MỖI người phải xuất hiện ít nhất 1–2 lượt trong MỖI chương để cùng dẫn chuyện, "
                    "không để A và B chiếm hết video, không biến C/D thành vai khách mời tùy chọn.\n"
                )
            else:
                dialogue_rules += (
                    f"- Khách mời được chọn: {json.dumps(guest_roles, ensure_ascii=False)}. "
                    "Chỉ cho khách mời lên tiếng khi thêm phản ứng hoặc góc nhìn có ích. "
                    "Có thể để cùng một người nói nhiều lượt, không ép khách mời lên tiếng.\n"
                )
        dialogue_blocks_schema = (
            '      "narration_blocks": [\n'
            '        {"speaker": "A", "offset_ratio": 0.2, "text": "Thử lần nữa nhé?"},\n'
            '        {"speaker": "B", "offset_ratio": 0.25, "text": "Từ từ."}\n'
            '      ]\n'
        )
        dialogue_cast_schema = (
            '  "dialogue_cast": {"A": {"name": "Tên A (<=12 ký tự)", "emoji": "🎙️"}, "B": {"name": "Tên B (<=12 ký tự)", "emoji": "✨"}},\n'
        )
    else:
        dialogue_cast_schema = ""

    bgm_prompt_rule = ""
    if bgm_catalog:
        bgm_sample = _select_director_bgm_sample(bgm_catalog, content_vibe, limit=36)
        bgm_prompt_rule = (
            f"- KHO NHẠC NỀN ĐA TÂM TRẠNG ({len(bgm_sample)} bài gợi ý từ tổng {len(bgm_catalog)} bài): {', '.join(bgm_sample)}.\n"
            "  Bạn toàn quyền chọn `'bgm_track'` riêng cho từng chương khi không khí câu chuyện đổi mood (VD: vui tươi -> chill -> mưa trầm lắng), hoặc đặt `'keep'` nếu giữ bài đang phát.\n"
        )
    _non_review_vibes = {
        "retro_nostalgia", "cinematic_deep", "docu_natgeo",
        "detective_mystery", "field_report", "couple_podcast", "rpg_quest", "movie_recap",
    }
    _tone_rule_line = (
        "- TRUNG THÀNH TUYỆT ĐỐI VỚI VIBE ĐÃ CHỌN: Giữ trọn màu sắc ngôn từ, nhịp kể và tinh thần của đúng Phong cách đã chỉ định ở trên; KHÔNG tự kéo về giọng review vlog đại trà.\n"
        if str(content_vibe or "").strip() in _non_review_vibes
        else "- GIỌNG REVIEW NHẬT KÝ ĐỜI THƯỜNG: Viết như người bạn đang kể lại trải nghiệm thật — câu ngắn gãy gọn, có cảm nhận khen/chê thẳng thắn (VD đồ ăn ổn hay tạm, trời đẹp hay đổ mưa bất ngờ, điểm chấm vui nếu hợp ngữ cảnh), có chi tiết nhỏ đắt giá thay vì liệt kê lịch trình.\n"
    )
    _narration_density_rule = (
        f"- NHỊP ĐỐI THOẠI: Tham khảo {dlg_turns_target} lượt/chương khi đủ chất liệu. Cho một người dẫn câu chuyện; người kia góp chi tiết mới, câu hỏi thật hoặc câu đùa có căn cứ. Chừa khoảng nghe tiếng hiện trường khi cảnh tự kể được.\n"
        if bool(dialogue_mode)
        else f"- ĐỘ DÀI LỜI BÌNH LINH HOẠT: Mục tiêu tổng ~{target_total_words} từ (khoảng ~{words_per_chap} từ/chương ở cảnh B-roll, tham khảo {max(3, blocks_per_chap - 1)} đoạn ngắn {word_range_hint} rải đều tới 0.85 để không bị khoảng trống quá dài; nếu thực sự có nhân vật nói chuyện rõ trong clip thì rút gọn nhẹ lời bình nhường sân cho tiếng thật).\n"
    )
    if flexible_v3:
        tight_budget_eff = bool(vp_prof.get("tight_pacing")) or eff_pacing in ("nonstop", "turbo")
        eff_budget_wps = 4.65 if tight_budget_eff else words_per_sec
        budgets = flexible_budget(plan, eff_pacing, protected, tight_budget_eff, eff_budget_wps)
        low, high = flexible_target(eff_pacing)
        pacing_prompt_rule = f"- Nhịp {eff_pacing}. Tham khảo {low}–{high}% lời dẫn trên toàn video.\n"
        _story_soul_vibes = {
            "cinematic_deep", "retro_nostalgia", "travel_vlog", "food_cafe",
            "docu_natgeo", "outdoor_picnic", "daily_story", "couple_podcast",
        }
        if total_dur >= 70.0 and str(content_vibe or "").strip().lower() in _story_soul_vibes:
            _long_cov_rule = (
                "ĐẶC BIỆT (video dài >= 70s · kể chuyện có chiều sâu): Viết tự nhiên khoảng **8–12 lượt/chương** khớp `budgets`, "
                "đạt ít nhất 85% `target_words` của MỖI chương và CHO PHÉP những khoảng nghỉ **3.5–5.5s** trên cảnh đẹp/cảm xúc để hình ảnh tự thở.\n"
                "Mỗi chương giữ mạch **Mở bối cảnh → Chi tiết gợi cảm giác → Đúc kết có dư âm** bám chi tiết thật thấy trên hình, "
                "và gọi lại (callback) ít nhất 1 hình ảnh/cảm xúc từ Chương 1 sang chương cuối để video trọn vẹn, có hồn.\n"
                "KHÔNG viết vượt quá số lượt tham khảo trong budgets để tránh bị cắt mất câu chốt cuối chương.\n"
            )
        elif total_dur >= 70.0:
            _long_cov_rule = (
                "ĐẶC BIỆT (video dài >= 70s): BẮT BUỘC viết đủ **10–13 lượt tung hứng ngắn/chương** (11–16 từ/lượt), "
                "đạt ít nhất 90% `target_words` của MỖI chương và TUYỆT ĐỐI KHÔNG để khoảng trống im lặng dài quá 3.5s bên trong `windows`.\n"
                "Mỗi chương phải có chuỗi **Setup → Khịa ngược → Lật kèo** bám chi tiết thật thấy trên hình, "
                "đồng thời gọi lại (callback) ít nhất 1 chi tiết từ Chương 1 sang Chương 3 để câu chuyện liền mạch và bật cười tự nhiên.\n"
                "KHÔNG viết vượt quá số lượt tham khảo trong budgets để tránh bị cắt mất câu chốt cuối chương.\n"
            )
        else:
            _long_cov_rule = ""
        _narration_density_rule = (
            f"- Thời gian, số từ và số lượt tham khảo từng chương: {budgets}. "
            "windows là khoảng được dẫn tính bằng giây trên timeline. Viết nhiều lượt trong mỗi khoảng dài, "
            "nối tình huống, kể một mạch qua nhiều cảnh, có thể phát triển ý từ Brief. "
            "Câu chỉ người, vật hay hành động cụ thể phải ngắn và vừa thời gian hiện hình. "
            "Các lượt kể dài dùng ý liên kết theo chương, không mô tả chi tiết ngoài cảnh. "
            "Khi đối thoại, giữ trọn nhịp mở, đáp và chốt. Tránh lặp ý hay bịa sự kiện để đủ số từ.\n"
            + _long_cov_rule
        )
    elif eff_pacing in ("turbo", "nonstop"):
        available = narration_windows(chapters_plan, plan.get("main_window") or [0., total_dur], True)
        budgets = {}
        for i, ch in enumerate(chapters_plan, 1):
            start, end = available[int(ch.get("index") or i)]
            spans = [right-left for left, right in free_windows(protected, start, end) if right-left >= 1.5]
            eligible = sum(spans)
            budgets[int(ch.get("index") or i)] = {
                "broll_sec": round(eligible, 1),
                "target_voice_sec": round(eligible * DENSE_TARGET, 1),
                "target_words": round(eligible * DENSE_TARGET * 4),
                "target_turns": sum(max(1, round(span * DENSE_TARGET * 4 / 14)) for span in spans),
                "turn_word_limits": [int((span-.35)*4) for span in spans],
            }
        _narration_density_rule = (
            f"- DỒN DẬP: Ngân sách theo B-roll đủ điều kiện mỗi chương: {budgets}. "
            "turn_word_limits là số từ tối đa từng khoảng trống theo thứ tự. Chia câu dài thành lượt ngắn, "
            "gộp ý khi ít thời gian, giữ cả câu hỏi lẫn câu trả lời. Khoảng dưới 6 từ chỉ dùng ý ngắn có nghĩa. "
            "Áp dụng giống nhau cho một giọng và đối thoại. Rải câu theo cảnh, ưu tiên bám khung hình. "
            "Mục tiêu phủ 75–85% B-roll; tránh khoảng trống trên 6 giây trừ cảnh có lời gốc/âm cảnh cần giữ. "
            "Khi cạn chi tiết trên hình, phát triển một đoạn chuyện bên lề hợp chủ đề: một quan sát, lựa chọn, kỷ niệm đã có trong Brief "
            "hoặc tình huống giả định ghi rõ bằng câu như ‘nếu…’. Hai người có thể tung hứng thành mở–đáp–chốt, một giọng có thể kể thành một đoạn. "
            "Câu nói về vật hay hành động đang thấy phải khớp cảnh. Chuyện bên lề không cần khớp từng khung hình. "
            "Chỉ thêm khi lời có ý mới, cảm xúc cụ thể hoặc cú đáp có duyên. Tránh bình luận góc máy và nhắc lại câu vừa nghe.\n"
            "Với vlog hài, ưu tiên một chi tiết từ đoạn mở để gọi lại ở cuối. Viết câu dẫn nối các cảnh khi chưa có hình đủ rõ. "
            "Để câu chốt đứng riêng một lượt ngắn, câu trước tạo đà và để người thứ hai phản ứng nếu đang đối thoại.\n"
        )
    flexible_audio_prompt = (
        "- FLEXIBLE: AI dẫn chính, có thể nói liên tiếp ngay cả khi có người nói trong video. "
        "Âm hiện trường sẽ tự hạ. Chỉ nghỉ theo nhịp kể hoặc ngoài khoảng được dẫn.\n"
        if flexible_v3 else
        "- ÂM GỐC FLEXIBLE: Dẫn ngắn giữa những đoạn hiện trường. Mở ý hoặc chốt ý rồi nhường lại cho người trong clip. "
        "Ưu tiên câu chuyển cảnh ở các điểm đổi địa điểm hoặc tình huống. Dùng ngân sách đã tính cho từng chương. "
        "Dùng cảnh nền để nối câu chuyện, bình luận hoặc nhắc lại một chi tiết có ý nghĩa ở đoạn trước. "
        "Khi một khoảnh khắc tự kể được chuyện, để người xem nghe. "
        "Dùng câu ngắn và chừa nhịp sau câu chốt. Đừng đọc lại lời vừa nghe hay bịa chi tiết.\n"
        if plan.get("flexible_audio") else ""
    )
    _formal_vibes = {"docu_natgeo", "cinematic_deep"}
    _spoken_style_rule = (
        '- VĂN NÓI TỰ NHIÊN & NGẮT HƠI (BẮT BUỘC): Viết câu gọn vừa một hơi đọc, dùng dấu phẩy `,` ở chỗ cần ngắt nghỉ để giọng AI có nhịp thở tự nhiên; TUYỆT ĐỐI KHÔNG viết chữ cười/thở than kiểu `"Haha"`, `"Hihi"`, `"Hehe"`, `"Haizz"`, `"Huhu"` trong `"text"`. Mỗi phần tử `"narration_blocks"` chọn thêm trường `"emotion"` (`"neutral" | "chill" | "dramatic" | "surprised"`) khớp tâm trạng câu nói (giữ chuẩn mực từ ngữ của Vibe).\n'
        if str(content_vibe or "").strip() in _formal_vibes
        else '- VĂN NÓI ĐỜI THƯỜNG & CẢM XÚC THẬT (BẮT BUỘC): Viết đúng như người thật đang trò chuyện ngoài đời (độ dài linh hoạt, đặt dấu phẩy `,` đúng nhịp lấy hơi, dùng thán từ tự nhiên khi hợp cảnh như `ủa`, `hên ghê`, `tiếc thiệt`, `thiệt luôn`, `trời ơi` vừa phải — KHÔNG sáo rỗng kiểu văn viết sách). TUYỆT ĐỐI KHÔNG viết thành chữ các tiếng `"Haha"`, `"Hihi"`, `"Hehe"`, `"Haizz"`, `"Huhu"` trong `"text"`. Mỗi phần tử `"narration_blocks"` BẮT BUỘC có trường `"emotion"` thuộc `neutral | excited | surprised | amused | chill | sigh | dramatic` để AI đọc đúng cảm xúc nhấn nhá.\n'
    )
    json_prompt = (
        f"Bạn là Đạo diễn Vlog YouTube & TikTok chuyên nghiệp có TOÀN QUYỀN SÁNG TẠO. Hãy viết kịch bản & chỉ đạo dựng cho video Vlog dài {total_dur:.0f} giây (~{total_dur/60:.1f} phút) "
        f"chia thành {n_chap} Chương theo trình tự thời gian:\n{chapter_desc}\n\n"
        f"Chủ đề / Ghi chú: {topic}\n"
        f"Tiêu đề gợi ý: {vlog_title or topic}\n"
        f"Phong cách: {vibe_meta.get('prompt_hint') or vibe_meta.get('label')}\n"
        f"Danh sách clip thô theo thứ tự: {clip_summary}\n\n"
        "YÊU CẦU CỰC KỲ QUAN TRỌNG:\n"
        f"{extra_teaser_rules}"
        f"{vibe_writing_dna}"
        f"{dialogue_rules}"
        f"{bgm_prompt_rule}"
        "- KỂ CHUYỆN LOGIC & NHÂN-QUẢ (STORY-LOGIC ENGINE v93 — BẮT BUỘC):\n"
        "  * Trước khi viết `chapters`, BẮT BUỘC lập trường `\"story_spine\"`: `{\"premise\": \"Ai/đi đâu/mục đích gì\", \"conflict\": \"Vấn đề hoặc mâu thuẫn chính\", \"chapter_links\": [\"Ch1->Ch2: lý do nối\", \"Ch2->Ch3: lý do đẩy cao trào\"], \"payoff\": \"Cú chốt giải quyết nút thắt mở đầu\"}`.\n"
        "  * 2 CÂU ĐẦU PHẢI NEO BỐI CẢNH THẬT: người lạ chưa từng nghe Brief vẫn hiểu ngay ai đang đi đâu, làm gì, vì sao quay clip này.\n"
        "  * MẠCH NHÂN-QUẢ (`Vì… nên… / Nhưng… / Hóa ra…`): CẤM tả cảnh rời rạc kiểu thấy tô phở nói tô phở, thấy ly nước nói ly nước! Mỗi câu sau PHẢI nối tiếp hoặc phản biện ý câu trước; câu cuối Chương 1 dẫn lý do sang Chương 2; câu cuối Chương 2 đẩy sang cao trào Chương 3; kết Chương cuối giải quyết trọn vẹn nút thắt mở đầu.\n"
        "  * TỶ LỆ 80/20 CHỐNG SÁO RỖNG VIBE: 80% là câu chuyện đời thật tự nhiên giữa người với người, chỉ 20% gia vị vibe (CẤM nhồi lặp từ khóa như 'hồ sơ / nghi phạm / manh mối / phá án' ở mọi câu!).\n"
        "- KỂ CHUYỆN: Lấy Brief làm trục. Mỗi chương giải đáp hoặc mở một câu hỏi về con người, lý do và diễn biến. "
        "Kết bài trở lại chi tiết đầu, cho người xem thấy điều gì thay đổi. Không kết bằng tả phong cảnh hay lời hẹn chung chung. "
        "Vlog gia đình ưu tiên diễn biến (~40%), trao đổi (~25%), cảm nghĩ (~20%), hành động (~10%), thuần tả cảnh tối đa 5%, "
        "điều chỉnh theo vibe và số người. Không bịa lời người thật hoặc ký ức.\n"
        "- MẠCH KỂ: Mở đầu bằng tình huống thật. Mỗi chương có một diễn biến, cảm nhận hoặc chi tiết đáng nhớ giúp người xem theo dõi hành trình. Nối chương khi có sự kiện liên quan. Tránh câu đệm về góc quay, màu ảnh, chất lượng hình, hoặc nhắc lại chữ vừa nghe trong tiếng gốc.\n"
        "- CHỐNG VĂN MẪU SÁO RỖNG (ANTI-CLICHÉ): TUYỆT ĐỐI TRÁNH các cụm nhàm chán như 'chuyến đi đáng nhớ', 'hành trình tuyệt vời', 'một ngày thật ý nghĩa', 'kỷ niệm không thể nào quên', 'hãy cùng mình khám phá'. Chọn chi tiết có tác dụng kể chuyện, tránh đọc danh sách đồ vật.\n"
        f"{_tone_rule_line}"
        f"{_spoken_style_rule}"
        "Biên tập như đang kể cho bạn thân. Mỗi lượt thêm một ý, một cảm giác hoặc đổi góc nhìn. "
        "Các độ dài trên chỉ gợi ý. Cho phép đáp cực ngắn, câu dài khi đáng kể và im lặng đúng lúc. "
        "Cảnh kéo dài cùng góc chỉ cần một ý đắt. Tự bỏ câu nhắc lại ý cũ kể cả khi đổi từ. "
        "Nếu hợp vibe hài, gài kỳ vọng từ chi tiết thật rồi bẻ hướng bằng phản ứng riêng của nhân vật. "
        "Trước khi trả JSON, tự biên tập một lượt: bỏ câu chỉ tả lại hình hoặc nhắc lại lời gốc, giữ các câu có chi tiết riêng, đổi góc nhìn hoặc nối ý. Không kéo dài một câu đùa bằng lời giải thích. "
        "Chốt xong chuyển ý, đừng giải thích trò đùa. Đánh dấu visual_highlight=punchline ở câu chốt. "
        "Dùng delivery=fast khi phản xạ nhanh/cà khịa dồn dập/liệt kê, strong khi nhấn bất ngờ/lật kèo, soft khi thủ thỉ/tâm sự, mặc định normal. "
        "Có thể gài một nhịp ngập ngừng hoặc để người kia đáp gọn. "
        "để yên đoạn cảm xúc hoặc đoạn có tiếng gốc cần nghe. Không đọc chỉ dẫn thành lời.\n"
        "- CHỐNG BỊA CẢNH TUYỆT ĐỐI: CHỈ mô tả sự vật, công đoạn, màu sắc và ánh sáng (ban ngày/ban đêm) thực sự nhìn thấy trong ảnh hoặc có ghi trong Brief. TUYỆT ĐỐI KHÔNG tự bịa thêm công đoạn chưa quay (ví dụ sơn tường trắng, hoàn thiện nội thất, hoàng hôn...) nếu ảnh và Brief không thể hiện.\n"
        "- ĐÚNG NGỮ CẢNH TỪNG CHƯƠNG: Lời bình của Chương nào CHỈ được mô tả đúng hình ảnh thực tế của Chương đó (dựa trên các khung hình được gắn nhãn [Chương X]). TUYỆT ĐỐI không kể trước sự việc của Chương sau (ví dụ chưa đốt lửa thì không được nói lửa tắt).\n"
        "- Chỉ gắn frame_id khi chỉ vào vật hoặc hành động cụ thể. Với lời kể theo Brief, cảm nghĩ hoặc đối đáp, để frame_id trống và cho phép câu chuyện nối qua nhiều cảnh cùng chương.\n"
        "- KỂ CHUYỆN TREND (B-ROLL LÀM NỀN · HOOK 0–4S · KẾT MỞ): Lời thoại ưu tiên bám trục cảm xúc/mâu thuẫn của Brief; KHÔNG cần tả lại mọi cảnh đang chiếu. "
        "Câu mở đầu Chương 1 đánh thẳng vào điểm ngược đời, biến cố, câu hỏi mở hoặc miếng hài đắt nhất (tránh mở bằng liệt kê giờ giấc/địa điểm đơn thuần). "
        "Câu kết Chương cuối phải đồng bộ tinh thần Brief & Outro: ưu tiên callback hài hoặc câu hỏi mở (open loop); "
        "CẤM chốt kiểu phủ định trải nghiệm vui hoặc gây hối hận ngược mood (VD: 'đừng thuê phòng nữa', 'chắc khỏi đi nữa') trừ khi Brief yêu cầu chê.\n"
        "- PHONG CÁCH ĐẠO DIỄN: Nếu Chủ đề/Ghi chú có chỉ định vai diễn đột phá (như Thám tử điều tra, POV Hài hước, Phóng sự kịch tính...), hãy nhập vai TRIỆT ĐỂ giọng điệu đó (đặt câu hỏi bí ẩn, châm biếm duyên dáng hoặc dẫn dắt hồi hộp); nếu không chỉ định thì giữ giọng kể chuyện tự nhiên.\n"
        "- QUYỀN ĐẠO DIỄN TOÀN DIỆN:\n"
        '  * Chỉ thêm `visual_cues` khi giúp người xem bắt kịp tình huống hoặc nhấn phản ứng. '
        'Chọn `pointer`, `route_tracker`, `reaction_bubble`, `rating_card` hoặc `context_note` tùy cảnh. '
        'Có thể để danh sách trống. Khi nhìn RÕ vật thể/địa điểm/nhân vật đáng chú ý trên ảnh, hãy điền tọa độ `target_x` (15–85), `target_y` (18–72) và đặt `show_arrow: true`; nếu không chắc vị trí thì để `show_arrow: false`. '
        'Ghi `at_sec` và `duration_sec` (2.5–5.5 giây).\n'
        "  * `hold_frame_id`: chọn một ID ảnh trong chương cho hành động quan trọng hoặc kết quả cần giữ lâu hơn. Để trống nếu không cần.\n"
        "  * `chapter_shift_shots` (số nguyên `-2..+2`, Chương 1 luôn `0`): dời ranh giới đầu chương nếu thấy cảnh đầu hiện tại vẫn thuộc diễn biến chương trước.\n"

        "  * `speed_cues`: gợi ý tua nhanh `1.5` đến `2.8` (VD: `[{\"frame_id\": \"F03\", \"speed\": 2.0}]`) CHỈ cho cảnh B-roll không thoại như lái xe/di chuyển dài.\n"
        "  * `punch_zoom_at`: danh sách mốc giây timeline (VD: `[18.5]`) để nhấn zoom đột ngột vào khoảnh khắc hài/bất ngờ ở bất kỳ vibe nào.\n"
        f"{director_rules}"
        f"{sfx_rule}"
        f"{pacing_prompt_rule}"
        f"{_narration_density_rule}"
        f"{flexible_audio_prompt}"
        "- Ưu tiên cảnh đáp ứng lời hứa tiêu đề ở Overview nếu bật; chọn điểm nhìn khác nhau trong các cảnh đường lặp. "
        "Không để thêm sticker đè lên giấy tờ hay màn hình và không chép nội dung nhận dạng được trên giấy tờ vào lời hoặc phụ đề.\n"
        "- Viết dàn trải đều theo nhịp câu chuyện tới tận chương cuối, không lặp câu giữa các chương.\n"
        "- TUYỆT ĐỐI KHÔNG nhắc giỏ hàng, chốt đơn, freeship hay bán hàng.\n"
        "- Trả về DUY NHẤT JSON hợp lệ theo đúng cấu trúc sau (không giải thích thêm):\n"
        "{\n"
        '  "video_title": "TIÊU ĐỀ NGẮN GỌN ẤN TƯỢNG (<= 45 ký tự)",\n'
        '  "video_subtitle": "Dòng mô tả ngắn (<= 65 ký tự)",\n'
        '  "outro_title": "CẢM ƠN BẠN ĐÃ ĐỒNG HÀNH!",\n'
        '  "outro_subtitle": "Câu kết ngắn giàu cảm xúc bám sát đúng chuyến đi/chủ đề tập này (<= 65 ký tự)",\n'
        f'  "outro_cta": "{vibe_meta.get("cta_default") or "Theo dõi để xem những hành trình tiếp theo nhé!"}",\n'
        '  "visual_direction": {\n'
        '    "title_style": "cinematic_glass | editorial_minimal | campfire_warm | adventure_bold | pastel_soft",\n'
        '    "subtitle_style": "aesthetic_clean | editorial_clean | warm_vlog_gold | mint_nature | cinema_box | highlight_bold",\n'
        '    "accent_color": "#F59E0B"\n'
        '  },\n'
        '  "channel_direction": {"hud_tag": "NHÃN KÊNH <= 24 ký tự", "hook_style": "meme_pop | case_file | cinema_trailer | debate_vs | foodie_guide | travel_stamp | a24_minimal | podcast_warm", "running_gag": "Câu callback lặp lại (tuỳ chọn)"},\n'
        f"{dialogue_cast_schema}"
        '  "chapters": [\n'
        '    {\n'
        '      "index": 1,\n'
        '      "chapter_title": "TÊN CHƯƠNG NGẮN (<= 26 ký tự)",\n'
        '      "chapter_subtitle": "Mô tả nhanh 1 dòng (<= 45 ký tự)",\n'
        '      "hold_frame_id": "", "chapter_shift_shots": 0,\n'
        '      "bgm_track": "keep",\n'
        '      "sfx_transition": "none",\n'
        '      "speed_cues": [],\n'
        '      "punch_zoom_at": [],\n'
        '      "sticker": {"emoji": "🏕️", "label": "DỰNG TRẠI BÊN HỒ", "sublabel": "Khởi đầu hành trình", "position": "top-right"},\n'
        '      "visual_cues": [\n'
        '        {"frame_id": "F01", "variant": "route_tracker | context_note | reaction_bubble | rating_card | free_pop | pointer", "target_x": 58, "target_y": 62, "show_arrow": false, "emoji": "🚗", "label": "Nếu route_tracker ghi A -> B (VD: Đà Nẵng -> Huế); nếu reaction_bubble/context_note ghi câu cảm thán hoặc giải thích bối cảnh ngắn gọn", "sublabel": "Ghi chú ngắn gọn đúng ngữ cảnh thật", "position": "center-left", "offset_ratio": 0.36, "at_sec": null, "duration_sec": 3.8},\n'
        '        {"frame_id": "F02", "variant": "reaction_bubble | context_note | rating_card | lower_third | free_pop", "show_arrow": false, "emoji": "🌧️", "label": "Điểm nhấn bối cảnh hoặc phản ứng tự nhiên theo ảnh/thoại", "sublabel": "Ghi chú thực tế ngắn", "position": "bottom-left", "offset_ratio": 0.72, "at_sec": null, "duration_sec": 3.5}\n'
        '      ],\n'
        f"{dialogue_blocks_schema}"
        '    }\n'
        '  ]\n'
        '}'
    )

    parsed_ai: dict[str, Any] | None = None
    ai_source = "structured_fallback"
    ai_errors: list[str] = []

    def _parse_ai_response_to_chapters(raw_text: str, source_tag: str, *, strict_json: bool = False) -> tuple[dict[str, Any] | None, str]:
        cand_json = _extract_json_block(raw_text)
        chapters = cand_json.get("chapters") if isinstance(cand_json, dict) else None
        if isinstance(chapters, list) and chapters:
            if not strict_json:
                return cand_json, ""
            expected = [str(ch["index"]) for ch in chapters_plan]
            found = [
                str(ch.get("index")) for ch in chapters if isinstance(ch, dict)
                and isinstance(ch.get("narration_blocks"), list)
                and any(isinstance(block, dict) and str(block.get("text") or "").strip() for block in ch["narration_blocks"])
            ]
            if found == expected and len(chapters) == len(expected):
                return cand_json, ""
        if strict_json:
            return None, f"{source_tag} không trả đủ chương và lời thoại theo timeline."
        if len(raw_text.split()) >= 80:
            clean_prose = re.sub(r"```[a-zA-Z]*\s*", "", raw_text).replace("```", "")
            clean_prose = re.sub(r"^#+\s+.*$", "", clean_prose, flags=re.M).strip()
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_prose) if s.strip()]
            per_c = max(2, len(sents) // max(1, n_chap))
            synth_chapters = []
            for ci, ch in enumerate(chapters_plan):
                chunk = sents[ci * per_c : (ci + 1) * per_c if ci < n_chap - 1 else len(sents)]
                mid = max(1, len(chunk) // 2)
                blocks = []
                if chunk[:mid]:
                    blocks.append({"offset_ratio": 0.14, "text": " ".join(chunk[:mid])})
                if chunk[mid:]:
                    blocks.append({"offset_ratio": 0.58, "text": " ".join(chunk[mid:])})
                synth_chapters.append(
                    {
                        "index": ch["index"],
                        "chapter_title": f"PHẦN {ch['index']}",
                        "chapter_subtitle": "",
                        "narration_blocks": blocks,
                    }
                )
            return {
                "video_title": (vlog_title or topic)[:45],
                "video_subtitle": "Nhật ký ghi hình thực tế",
                "chapters": synth_chapters,
            }, ""
        preview = (raw_text or "").strip().replace("\n", " ")[:120]
        return None, f"{source_tag} trả về không đúng JSON ({len(raw_text.split())} từ): {preview or 'rỗng'}"

    api_key = str(gemini_api_key or "").strip()
    if api_key:
        try:
            import urllib.request

            parts_payload: list[dict[str, Any]] = [{"text": json_prompt}]
            for spec in chapter_frame_specs:
                b64 = _extract_clip_preview_frame_b64(
                    spec["abs_path"],
                    float(spec["duration_sec"]),
                    seek_sec=spec.get("seek_sec"),
                )
                if b64:
                    parts_payload.append(
                        {
                            "text": (
                                f"[{spec.get('frame_id', 'F00')} | Chương {spec['chapter_index']} | "
                                f"Cảnh {spec.get('tl_start', spec['timeline_sec']):.1f}s->{spec.get('tl_end', spec['timeline_sec'] + 4.0):.1f}s "
                                f"| offset={float(spec.get('offset_ratio') or 0.0):.2f} | {spec['clip_name']}]"
                            )
                        }
                    )
                    parts_payload.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
            for index, seg in enumerate(trailer_frames, 1):
                seek = float(seg["start"]) + float(seg["duration"]) / 2
                b64 = _extract_clip_preview_frame_b64(seg["abs_path"], seek + 0.1, seek_sec=seek)
                if b64:
                    parts_payload.append({"text": f"[T{index} | Ảnh nhá hàng tập kế tiếp]"})
                    parts_payload.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
            req = urllib.request.Request(
                url,
                data=json.dumps({"contents": [{"parts": parts_payload}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception:
                if record_api_call:
                    record_api_call("script", "gemini_api", model="gemini-2.5-flash", status="error",
                                    image_count=sum("inline_data" in part for part in parts_payload))
                raise
            if record_api_call:
                call = record_api_call("script", "gemini_api", model="gemini-2.5-flash", status="error",
                                       usage=data.get("usageMetadata"),
                                       image_count=sum("inline_data" in part for part in parts_payload))
            cands = data.get("candidates") or []
            if cands:
                raw_txt = " ".join(
                    str(p.get("text") or "") for p in ((cands[0].get("content") or {}).get("parts") or [])
                )
                parsed_ai, parse_err = _parse_ai_response_to_chapters(raw_txt, "Gemini Vision")
                if parsed_ai is not None:
                    ai_source = "gemini_vision"
                    if record_api_call:
                        call["status"] = "ok"
                elif parse_err:
                    ai_errors.append(f"Bước 2 · {parse_err}")
            else:
                ai_errors.append("Bước 2 · Gemini Vision không trả về candidates.")
        except Exception as exc:
            err_msg = f"Bước 2 · Gemini Vision lỗi: {str(exc)[:180]}"
            ai_errors.append(err_msg)
            print(f"[LongForm] {err_msg}")

    if parsed_ai is None and (agy_caller is not None or cli_vision_caller is not None):
        sheet_lines: list[str] = []
        sheet_paths: list[Path] = []
        pictured_chapters: set[int] = set()
        if preview_dir is not None:
            shutil.rmtree(preview_dir, ignore_errors=True)
            preview_dir.mkdir(parents=True, exist_ok=True)
            batch_sheets = _build_batch_contact_sheets(chapter_frame_specs, preview_dir, max_sheets=2)
            for bs in batch_sheets:
                sheet_paths.append(Path(bs["path"]))
                pictured_chapters.update(bs["chapters"])
                ch_tag = ", ".join(f"C{c}" for c in bs["chapters"])
                sheet_lines.append(f"- [Bảng ảnh tổng hợp {ch_tag} | {bs['frame_ids']}]: {bs['path']}")
            if not sheet_lines:
                by_chap: dict[int, list[dict[str, Any]]] = {}
                for sp in chapter_frame_specs:
                    by_chap.setdefault(int(sp.get("chapter_index") or 1), []).append(sp)
                for ch_k in sorted(by_chap.keys()):
                    for idx_s, spec in enumerate(by_chap[ch_k][:1], start=1):
                        out_jpg = preview_dir / f"ch{ch_k:02d}_scene_{idx_s:02d}.jpg"
                        if _extract_clip_preview_frame_jpg(
                            spec["abs_path"],
                            float(spec["duration_sec"]),
                            out_jpg,
                            seek_sec=spec.get("seek_sec"),
                        ):
                            sheet_paths.append(out_jpg)
                            pictured_chapters.add(ch_k)
                            sheet_lines.append(
                                f"- [{spec.get('frame_id', f'F{idx_s:02d}')} | Chương {ch_k}]: {out_jpg}"
                            )

        agy_prompt = json_prompt
        missing_chapters = [str(ch["index"]) for ch in chapters_plan if ch["index"] not in pictured_chapters]
        if missing_chapters:
            agy_prompt += "\nChưa gửi được ảnh cho chương " + ", ".join(missing_chapters) + ". Chỉ dùng chi tiết đã xác nhận hoặc chừa cảnh tự kể.\n"
        if sheet_lines:
            agy_prompt += (
                "\n\n=== BẮT BUỘC XEM BẢNG ẢNH TỔNG HỢP TRƯỚC KHI TRẢ LỜI ===\n"
                "Các bảng ảnh chứa khung hình đại diện có nhãn F01 | Ch1... "
                "Dùng đúng các mốc ảnh được cung cấp. Với chương thiếu ảnh, chỉ dùng Brief và lời gốc có căn cứ, hoặc để cảnh tự kể.\n"
                + "\n".join(sheet_lines)
            )
        if preview_dir is not None:
            for index, seg in enumerate(trailer_frames, 1):
                seek = float(seg["start"]) + float(seg["duration"]) / 2
                out_jpg = preview_dir / f"trailer_t{index}.jpg"
                if _extract_clip_preview_frame_jpg(seg["abs_path"], seek + 0.1, out_jpg, seek_sec=seek):
                    sheet_paths.append(out_jpg)
                    agy_prompt += f"\n[T{index} | Chỉ dùng cho trailer tập kế tiếp]: {out_jpg}"
        try:
            result = cli_vision_caller(agy_prompt, tuple(sheet_paths)) if cli_vision_caller else {
                "response": agy_caller(agy_prompt), "provider": "agy_cli",
            }
            provider = str(result.get("provider") or "agy_cli")
            raw_text = str(result.get("response") or "").strip()
            parsed_ai, parse_err = _parse_ai_response_to_chapters(raw_text, provider, strict_json=provider == "codex_cli")
            if parsed_ai is not None:
                ai_source = provider if sheet_paths else provider + "_brief_retry"
            elif parse_err:
                ai_errors.append(f"Bước 2 · {parse_err}")
        except Exception as exc:
            err_msg = f"Bước 2 · AI CLI xem ảnh lỗi: {str(exc)[:180]}"
            ai_errors.append(err_msg)
            print(f"[LongForm] {err_msg}")

        # Automatic fast text-only Brief Retry if Vision failed/timed out so script never falls back to wrong topic!
        if parsed_ai is None:
            try:
                brief_retry_prompt = (
                    json_prompt
                    + "\n\n[CHẾ ĐỘ BRIEF RETRY — KHÔNG CẦN ĐỌC FILE ẢNH]: "
                    "Hãy viết JSON kịch bản bám sát 100% Chủ đề / Brief và Tiêu đề ở trên, "
                    "chia đúng số chương và số đoạn theo yêu cầu. TUYỆT ĐỐI KHÔNG tự bịa thêm công đoạn chưa có trong Brief (như sơn tường, hoàn thiện, hoàng hôn). Bỏ qua tọa độ visual_cues nếu chưa xem ảnh."
                )
                result = (cli_retry_caller or cli_vision_caller)(brief_retry_prompt, ()) if cli_vision_caller else {
                    "response": agy_caller(brief_retry_prompt), "provider": "agy_cli",
                }
                provider = str(result.get("provider") or "agy_cli")
                retry_raw = str(result.get("response") or "").strip()
                parsed_ai, retry_err = _parse_ai_response_to_chapters(retry_raw, provider, strict_json=provider == "codex_cli")
                if parsed_ai is not None:
                    ai_source = provider + "_brief_retry"
                elif retry_err:
                    ai_errors.append(f"Bước 2 · {retry_err}")
            except Exception as exc2:
                err_msg2 = f"Bước 2 · AI CLI thử lại bằng Brief lỗi: {str(exc2)[:180]}"
                ai_errors.append(err_msg2)
                print(f"[LongForm] {err_msg2}")

    if parsed_ai is None and strict_ai and (api_key or agy_caller is not None or cli_vision_caller is not None):
        err_summary = " | ".join(ai_errors[-2:]) if ai_errors else "AI không trả về kịch bản hợp lệ"
        raise RuntimeError(f"AI viết kịch bản thất bại (đã dừng để tránh render Fallback mẫu): {err_summary}")

    # Build rich, strictly non-repeating fallback / normalize AI chapters
    seen_norms: list[str] = []
    phase_order = ["opening", "journey", "discovery", "activity", "relaxation", "golden_hour"]
    default_titles = [
        ("PHẦN 1: MỞ ĐẦU", "Bối cảnh & chuẩn bị"),
        ("PHẦN 2: DIỄN BIẾN", "Triển khai từng công đoạn"),
        ("PHẦN 3: CHI TIẾT", "Góc quay thực tế"),
        ("PHẦN 4: HOÀN THIỆN", "Kết quả & ghi nhận"),
        ("PHẦN 5: TỔNG KẾT", "Nhìn lại toàn bộ câu chuyện"),
        ("PHẦN 6: KỶ NIỆM", "Khoảnh khắc đáng nhớ"),
    ]
    used_fallback: set[str] = set()

    def _pick_unique_fallback(phase_key: str, count: int = 2) -> str:
        pool = FALLBACK_VLOG_POOL.get(phase_key, []) + FALLBACK_VLOG_POOL["activity"]
        picked: list[str] = []
        for s in pool:
            if s not in used_fallback:
                used_fallback.add(s)
                picked.append(s)
                if len(picked) >= count:
                    break
        return " ".join(picked)

    all_style_combos = [
        ("campfire_warm", "warm_vlog_gold", "#F59E0B"),
        ("adventure_bold", "mint_nature", "#38BDF8"),
        ("editorial_minimal", "editorial_clean", "#34D399"),
        ("pastel_soft", "cinema_box", "#FB7185"),
        ("cinematic_glass", "highlight_bold", "#A78BFA"),
    ]
    vibe_visual_defaults = {
        "outdoor_picnic": all_style_combos[0],
        "travel_vlog": ("cinematic_glass", "aesthetic_clean", "#F59E0B"),
        "vlog_genz": ("adventure_bold", "highlight_bold", "#FACC15"),
        "daily_story": all_style_combos[2],
        "food_cafe": ("pastel_soft", "warm_vlog_gold", "#FB7185"),
        "creative_internet": ("comic_pop", "highlight_bold", "#E879F9"),
        "couple_podcast": ("editorial_minimal", "aesthetic_clean", "#F59E0B"),
        "couple_debate": ("comic_pop", "highlight_bold", "#F97316"),
        "rpg_quest": ("adventure_bold", "highlight_bold", "#A855F7"),
        "movie_recap": ("detective_noir", "highlight_bold", "#EF4444"),
        "docu_natgeo": ("cinema_letterbox", "cinema_box", "#EAB308"),
        "retro_nostalgia": ("campfire_warm", "warm_vlog_gold", "#F59E0B"),
    }
    def_ts, def_ss, def_ac = vibe_visual_defaults.get(
        content_vibe, all_style_combos[4]
    )
    vibe_style_pools: dict[str, list[str]] = {
        "detective_mystery": ["detective_noir", "cinema_letterbox", "frameless_cinematic", "cinematic_glass", "editorial_minimal"],
        "pov_comedy": ["comic_pop", "adventure_bold", "frameless_cinematic", "pastel_soft", "cinematic_glass"],
        "field_report": ["detective_noir", "adventure_bold", "editorial_minimal", "cinema_letterbox"],
        "cinematic_deep": ["frameless_cinematic", "cinema_letterbox", "cinematic_glass", "editorial_minimal", "pastel_soft"],
        "outdoor_picnic": ["frameless_cinematic", "campfire_warm", "adventure_bold", "cinematic_glass", "editorial_minimal"],
        "travel_vlog": ["cinematic_glass", "frameless_cinematic", "adventure_bold", "campfire_warm", "editorial_minimal"],
        "vlog_genz": ["adventure_bold", "frameless_cinematic", "comic_pop", "cinematic_glass", "pastel_soft"],
        "food_cafe": ["pastel_soft", "frameless_cinematic", "campfire_warm", "editorial_minimal", "cinematic_glass"],
        "daily_story": ["editorial_minimal", "frameless_cinematic", "cinematic_glass", "pastel_soft", "campfire_warm"],
        "creative_internet": ["comic_pop", "frameless_cinematic", "adventure_bold", "cinematic_glass", "editorial_minimal"],
        "couple_podcast": ["editorial_minimal", "cinematic_glass", "pastel_soft", "frameless_cinematic"],
        "couple_debate": ["comic_pop", "adventure_bold", "frameless_cinematic"],
        "rpg_quest": ["adventure_bold", "comic_pop", "detective_noir", "frameless_cinematic"],
        "movie_recap": ["detective_noir", "cinema_letterbox", "adventure_bold"],
        "docu_natgeo": ["cinema_letterbox", "editorial_minimal", "cinematic_glass"],
        "retro_nostalgia": ["campfire_warm", "cinema_letterbox", "pastel_soft", "frameless_cinematic"],
    }
    pool_for_vibe = vibe_style_pools.get(content_vibe, [c[0] for c in all_style_combos])
    if avoid_title_style and def_ts == avoid_title_style:
        if avoid_title_style in pool_for_vibe:
            def_ts = pool_for_vibe[(pool_for_vibe.index(avoid_title_style) + 1) % len(pool_for_vibe)]
        else:
            def_ts = pool_for_vibe[0]
    raw_vd = (parsed_ai or {}).get("visual_direction") if isinstance((parsed_ai or {}).get("visual_direction"), dict) else {}
    valid_title_styles = {
        "frameless_cinematic", "cinematic_glass", "editorial_minimal", "campfire_warm",
        "adventure_bold", "pastel_soft", "detective_noir",
        "comic_pop", "cinema_letterbox",
    }
    valid_sub_styles = {"aesthetic_clean", "editorial_clean", "warm_vlog_gold", "mint_nature", "cinema_box", "highlight_bold"}
    raw_ts = str(raw_vd.get("title_style") or "").strip().split("|")[0].strip()
    raw_ss = str(raw_vd.get("subtitle_style") or "").strip().split("|")[0].strip()
    raw_ac = str(raw_vd.get("accent_color") or "").strip()
    picked_ts = raw_ts if raw_ts in valid_title_styles else def_ts
    picked_ss = raw_ss if raw_ss in valid_sub_styles else def_ss
    picked_ac = raw_ac if re.fullmatch(r"#[0-9a-fA-F]{6}", raw_ac) else def_ac
    pref_ts_clean = str(preferred_title_style or "").strip()
    pref_ss_clean = str(preferred_subtitle_style or "").strip()
    if pref_ts_clean in valid_title_styles:
        picked_ts = pref_ts_clean
    else:
        if vp_prof.get("force_vfx"):
            picked_ts = str(vp_prof.get("title_style") or picked_ts)
            picked_ac = str(vp_prof.get("accent_color") or picked_ac)
        if avoid_title_style and picked_ts == avoid_title_style:
            if avoid_title_style in pool_for_vibe:
                picked_ts = pool_for_vibe[(pool_for_vibe.index(avoid_title_style) + 1) % len(pool_for_vibe)]
            else:
                picked_ts = def_ts
    if pref_ss_clean in valid_sub_styles:
        picked_ss = pref_ss_clean
    else:
        # Unlock auto subtitle style: prefer AI's pick or rotate cleanly instead of locking to one vibe default
        if raw_ss in valid_sub_styles:
            picked_ss = raw_ss
        else:
            _ss_pool = tuple(sorted(valid_sub_styles))
            picked_ss = _ss_pool[time.time_ns() % len(_ss_pool)] if _ss_pool else def_ss
    cp_clean = str(preferred_color_palette or "auto").strip().lower()
    if cp_clean in DUO_COLOR_PALETTES:
        pal_prim, pal_sec = resolve_duo_color_palette(cp_clean, content_vibe, picked_ac, rotate=False)
        picked_ac = pal_prim
    elif re.fullmatch(r"#[0-9a-fA-F]{6}", str(preferred_accent_color or "").strip()):
        picked_ac = str(preferred_accent_color).strip()
        _, pal_sec = resolve_duo_color_palette("auto", content_vibe, picked_ac, rotate=True)
    else:
        # Unlock auto color pair: rotate harmonized 2-color palettes instead of locking one pair per vibe
        pal_prim, pal_sec = resolve_duo_color_palette("auto", content_vibe, picked_ac, rotate=True)
        picked_ac = pal_prim
    final_visual_dir = {
        "title_style": picked_ts,
        "subtitle_style": picked_ss,
        "accent_color": picked_ac,
        "secondary_accent_color": pal_sec,
        "color_palette": cp_clean if cp_clean in DUO_COLOR_PALETTES else "auto",
    }
    default_chapter_stickers = [
        ("🏕️", "KHỞI HÀNH", "Mở đầu chuyến đi", "top-right"),
        ("🚗", "TRÊN ĐƯỜNG", "Khung cảnh dọc đường", "top-left"),
        ("🌿", "KHÁM PHÁ", "Không gian thiên nhiên", "top-right"),
        ("🔥", "TRẢI NGHIỆM", "Khoảnh khắc đáng nhớ", "bottom-right"),
        ("🌅", "THƯ GIÃN", "Nhịp sống chậm lại", "top-right"),
        ("✨", "KỶ NIỆM", "Lưu giữ hành trình", "top-left"),
    ]

    ai_chapters = (parsed_ai or {}).get("chapters") or []
    final_chapters: list[dict[str, Any]] = []
    for ci, ch_plan in enumerate(chapters_plan):
        ai_ch = ai_chapters[ci] if ci < len(ai_chapters) and isinstance(ai_chapters[ci], dict) else {}
        def_t, def_sub = default_titles[min(ci, len(default_titles) - 1)]
        c_title = _clip_words(str(ai_ch.get("chapter_title") or def_t).strip(), 34)
        c_sub = _clip_words(str(ai_ch.get("chapter_subtitle") or def_sub).strip(), 54)
        raw_stk = ai_ch.get("sticker") if isinstance(ai_ch.get("sticker"), dict) else {}
        def_em, def_sl, def_ssub, def_pos = default_chapter_stickers[ci % len(default_chapter_stickers)]
        stk_pos = str(raw_stk.get("position") or def_pos).strip()
        if stk_pos not in {"top-right", "top-left", "bottom-right"}:
            stk_pos = def_pos
        clean_sticker = {
            "emoji": str(raw_stk.get("emoji") or def_em).strip()[:4] or def_em,
            "label": str(raw_stk.get("label") or c_title or def_sl).strip()[:24],
            "sublabel": str(raw_stk.get("sublabel") or def_ssub).strip()[:32],
            "position": stk_pos,
        }
        raw_cues = ai_ch.get("visual_cues") if isinstance(ai_ch.get("visual_cues"), list) else []
        clean_cues: list[dict[str, Any]] = []
        valid_variants = {
            "callout", "lower_third", "floating_lottie", "pill", "pointer", "free_pop",
            "route_tracker", "context_note", "reaction_bubble", "rating_card",
        }
        valid_positions = {"top-right", "top-left", "bottom-right", "bottom-left", "center-left", "center-right"}
        fallback_variants = ["callout", "lower_third", "floating_lottie"]
        fallback_positions = ["center-left", "bottom-left", "center-right", "top-right"]
        for cue_i, rc in enumerate(raw_cues[:7]):
            if not isinstance(rc, dict):
                continue
            cv = str(rc.get("variant") or fallback_variants[(ci + cue_i) % len(fallback_variants)]).strip()
            if cv not in valid_variants:
                cv = fallback_variants[(ci + cue_i) % len(fallback_variants)]
            cp = str(rc.get("position") or fallback_positions[(ci + cue_i) % len(fallback_positions)]).strip()
            if cp not in valid_positions:
                cp = fallback_positions[(ci + cue_i) % len(fallback_positions)]
            cl = str(rc.get("label") or clean_sticker["label"]).strip()[:34]
            csub = str(rc.get("sublabel") or clean_sticker["sublabel"]).strip()[:52]
            if not cl:
                continue
            try:
                off_r = float(rc.get("offset_ratio") or (0.35 + cue_i * 0.35))
            except Exception:
                off_r = 0.35 + cue_i * 0.35
            try:
                tx = float(rc.get("target_x") if rc.get("target_x") is not None else 56)
            except Exception:
                tx = 56.0
            try:
                ty = float(rc.get("target_y") if rc.get("target_y") is not None else 58)
            except Exception:
                ty = 58.0
            fid = str(rc.get("frame_id") or "").strip().upper()
            matched_spec = next((sp for sp in chapter_frame_specs if sp.get("frame_id") == fid), None)
            if matched_spec is None:
                ch_specs = [sp for sp in chapter_frame_specs if int(sp.get("chapter_index") or 0) == int(ch_plan["index"])]
                if ch_specs:
                    matched_spec = ch_specs[min(cue_i, len(ch_specs) - 1)]
            _has_real_target = (rc.get("target_x") is not None and rc.get("target_y") is not None)
            cue_obj: dict[str, Any] = {
                "frame_id": matched_spec.get("frame_id", fid) if matched_spec else fid,
                "variant": cv,
                "emoji": str(rc.get("emoji") or clean_sticker["emoji"]).strip()[:4] or clean_sticker["emoji"],
                "label": cl,
                "sublabel": csub,
                "position": cp,
                "target_x": max(12.0, min(88.0, tx)),
                "target_y": max(16.0, min(82.0, ty)),
                "show_arrow": bool(rc.get("show_arrow")) if ("show_arrow" in rc and _has_real_target) else (cv == "pointer" and _has_real_target),
                "offset_ratio": max(0.22, min(0.84, off_r)),
            }
            if matched_spec and matched_spec.get("tl_start") is not None and matched_spec.get("tl_end") is not None:
                tl_s = float(matched_spec["tl_start"])
                tl_e = float(matched_spec["tl_end"])
                if tl_e - tl_s >= 1.8:
                    cue_obj["start_sec"] = round(tl_s + 0.15, 2)
                    cue_obj["end_sec"] = round(tl_e - 0.1, 2)
            raw_at_sec = rc.get("at_sec")
            if raw_at_sec is not None and str(raw_at_sec).strip() != "":
                try:
                    at_val = float(raw_at_sec)
                    ch_s_v = float(ch_plan.get("start_sec") or 0.0)
                    ch_e_v = float(ch_plan.get("end_sec") or total_dur)
                    if math.isfinite(at_val) and (ch_s_v - 1.5) <= at_val <= (ch_e_v + 1.5):
                        cue_obj["at_sec"] = round(max(0.0, at_val), 2)
                except Exception:
                    pass
            raw_cdur = rc.get("duration_sec")
            if raw_cdur is not None and str(raw_cdur).strip() != "":
                try:
                    cdur_val = float(raw_cdur)
                    if math.isfinite(cdur_val):
                        cue_obj["duration_sec"] = round(max(2.0, min(5.5, cdur_val)), 2)
                except Exception:
                    pass
            clean_cues.append(cue_obj)
        raw_blocks = ai_ch.get("narration_blocks") if isinstance(ai_ch.get("narration_blocks"), list) else []

        clean_blocks: list[dict[str, Any]] = []
        phase_key = phase_order[min(ci, len(phase_order) - 1)]
        if ci == n_chap - 1 and n_chap > 2:
            phase_key = "closing"

        max_blks = max(12 if bool(dialogue_mode) else 6, blocks_per_chap)
        if eff_pacing in ("turbo", "nonstop") or flexible_v3:
            chapter_span = float(ch_plan["end_sec"]) - float(ch_plan["start_sec"])
            max_blks = max(max_blks, math.ceil(chapter_span * 5 / 10))
        for bi, blk in enumerate(raw_blocks[:max_blks]):
            if not isinstance(blk, dict):
                continue
            raw_t_blk = re.sub(r"^(?:[ABCD]|Người\s*[ABCD]|Thám tử|Trợ lý)\s*[:：\-]\s*", "", str(blk.get("text") or "").strip(), flags=re.I)
            if is_empty_commentary(raw_t_blk):
                continue
            deduped = _deduplicate_sentences(raw_t_blk, seen_norms)
            if deduped:
                def_off = round(0.12 + bi * (0.72 / max(1, max_blks - 1)), 2) if max_blks > 1 else 0.14
                raw_spk = str(blk.get("speaker") or "").strip().upper()
                if raw_spk in guests:
                    norm_spk = raw_spk
                elif raw_spk in ("1", "PRIMARY", "HOST", "A"):
                    norm_spk = "A"
                elif raw_spk in ("2", "SECONDARY", "COHOST", "B"):
                    norm_spk = "B"
                elif guests and not raw_spk:
                    _cast_rr = ["A", "B", *sorted(guests)]
                    norm_spk = _cast_rr[len(clean_blocks) % len(_cast_rr)]
                elif guests:
                    raise ValueError(f"Lượt thoại có mã người nói không hợp lệ: {raw_spk!r}")
                elif bool(dialogue_mode):
                    norm_spk = "A" if (len(clean_blocks) % 2 == 0) else "B"
                else:
                    norm_spk = ""
                norm_emo, _, _, _, _ = _resolve_emotion_prosody(str(blk.get("emotion") or ""), deduped)
                blk_clean: dict[str, Any] = {
                    "offset_ratio": float(blk.get("offset_ratio") if blk.get("offset_ratio") is not None else def_off),
                    "emotion": norm_emo,
                    "text": deduped,
                }
                if blk.get("delivery") in ("fast","soft","strong"):
                    blk_clean["delivery"] = blk["delivery"]
                blk_fid = str(blk.get("frame_id") or "").strip().upper()
                if blk_fid:
                    matched_blk_sp = next(
                        (
                            sp
                            for sp in chapter_frame_specs
                            if str(sp.get("frame_id") or "").upper() == blk_fid
                            and int(sp.get("chapter_index") or 0) == int(ch_plan.get("index") or 0)
                        ),
                        None,
                    )
                    if matched_blk_sp is not None:
                        blk_clean["frame_id"] = blk_fid
                        blk_clean["anchor_sec"] = round(
                            float(matched_blk_sp.get("tl_start") if matched_blk_sp.get("tl_start") is not None else (matched_blk_sp.get("timeline_sec") or 0.0)),
                            2,
                        )
                if norm_spk:
                    blk_clean["speaker"] = norm_spk
                if blk.get("visual_highlight") in ("reaction", "comeback", "punchline"):
                    blk_clean["visual_highlight"] = blk["visual_highlight"]
                _blk_sid = str(blk.get("sticker_id") or "").strip().lower()
                if _blk_sid in CURATED_LOTTIE_STICKERS:
                    blk_clean["sticker_id"] = _blk_sid
                _blk_smot = str(blk.get("sticker_motion") or "").strip().lower()
                if _blk_smot in _VALID_STICKER_MOTIONS:
                    blk_clean["sticker_motion"] = _blk_smot
                _blk_burst = re.sub(r"\s+", " ", str(blk.get("comic_burst") or "")).strip().strip("\"'“”")[:24]
                if len(_blk_burst) >= 2 and len(_blk_burst.split()) <= 3:
                    blk_clean["comic_burst"] = _blk_burst.upper()
                _blk_pop = re.sub(r"\s+", " ", str(blk.get("pop_text") or "")).strip().strip("\"'“”")[:42]
                if len(_blk_pop) >= 3 and len(_blk_pop.split()) <= 6:
                    blk_clean["pop_text"] = _blk_pop
                _blk_sfx_mood = str(blk.get("sfx_mood") or "").strip().lower()
                if _blk_sfx_mood in (
                    "boing", "cricket", "record_scratch", "vine_boom", "suspense_sting",
                    "dramatic_boom", "clock_tick", "camera_shutter", "sparkle_chime",
                    "heartbeat_low", "riser_short", "snap_finger", "bubble_pop", "pop", "ding",
                    "notification", "swoosh_soft", "whoosh", "coin_clink", "bass_drop_soft", "typewriter_tick",
                    "cash_register", "tape_rewind", "whoosh_impact",
                ):
                    blk_clean["sfx_mood"] = _blk_sfx_mood
                _blk_mm = blk.get("mood_meter")
                if isinstance(_blk_mm, dict) and str(_blk_mm.get("label") or "").strip():
                    try:
                        _mm_pct = max(5, min(100, int(_blk_mm.get("percent") or 92)))
                    except Exception:
                        _mm_pct = 92
                    _mm_sid = str(_blk_mm.get("sticker_id") or "").strip().lower()
                    blk_clean["mood_meter"] = {
                        "label": str(_blk_mm.get("label")).strip()[:24].upper(),
                        "percent": _mm_pct,
                        "sticker_id": _mm_sid if _mm_sid in CURATED_LOTTIE_STICKERS else "",
                    }
                _blk_cam_fx = str(blk.get("camera_fx") or "").strip().lower()
                if _blk_cam_fx in ("punch_zoom", "dramatic_bw", "flash_impact", "rgb_glitch", "slow_push_in", "soft_bw_memory"):
                    blk_clean["camera_fx"] = _blk_cam_fx
                _blk_ocard = blk.get("overlay_card")
                if isinstance(_blk_ocard, dict):
                    _oc_type = str(_blk_ocard.get("type") or "").strip().lower()
                    _oc_lbl = re.sub(r"\s+", " ", str(_blk_ocard.get("label") or "")).strip()[:28]
                    _oc_val = re.sub(r"\s+", " ", str(_blk_ocard.get("value") or "")).strip()[:22]
                    if _oc_type in ("rating_card", "vs_scoreboard", "context_note") and _oc_lbl:
                        blk_clean["overlay_card"] = {
                            "type": _oc_type,
                            "label": _oc_lbl,
                            "value": _oc_val,
                        }
                clean_blocks.append(blk_clean)

        if not clean_blocks and parsed_ai is None:
            prefix_topic = ""
            if ci == 0 and topic and topic != "Chuyến dã ngoại trải nghiệm thiên nhiên cuối tuần":
                short_tp = topic.splitlines()[0].strip().rstrip(".!?")[:90]
                if short_tp:
                    prefix_topic = f"Hôm nay cùng ghi lại câu chuyện: {short_tp}. "
            t1 = _deduplicate_sentences(prefix_topic + _pick_unique_fallback(phase_key, 2), seen_norms)
            t2 = _deduplicate_sentences(
                _pick_unique_fallback("closing" if ci == n_chap - 1 else phase_order[min(ci + 1, len(phase_order) - 1)], 2),
                seen_norms,
            )
            if t1:
                b1: dict[str, Any] = {"offset_ratio": 0.14, "text": t1}
                if bool(dialogue_mode):
                    b1["speaker"] = "A"
                clean_blocks.append(b1)
            if t2:
                b2: dict[str, Any] = {"offset_ratio": 0.58, "text": t2}
                if bool(dialogue_mode):
                    b2["speaker"] = "B"
                clean_blocks.append(b2)

        try:
            raw_shift = int(ai_ch.get("chapter_shift_shots") or 0)
        except Exception:
            raw_shift = 0
        chap_shift = 0 if ci == 0 else max(-2, min(2, raw_shift))

        raw_bgm_in = str(ai_ch.get("bgm_track") or "").strip()
        if raw_bgm_in.lower() == "keep":
            clean_bgm = "keep"
        elif raw_bgm_in in bgm_catalog_set:
            clean_bgm = raw_bgm_in
        elif Path(raw_bgm_in).stem.lower() in bgm_stem_map:
            clean_bgm = bgm_stem_map[Path(raw_bgm_in).stem.lower()]
        else:
            clean_bgm = ""

        valid_sfx_keys = {
            "whoosh", "swoosh_soft", "pop", "camera_shutter", "vine_boom",
            "dramatic_boom", "record_scratch", "boing", "clock_tick",
            "heartbeat_low", "suspense_sting", "typewriter_tick", "riser_short",
            "cricket", "none",
        }
        raw_sfx_tr = str(ai_ch.get("sfx_transition") or "").strip().lower()
        clean_sfx_tr = raw_sfx_tr if raw_sfx_tr in valid_sfx_keys else ""

        clean_speed_cues: list[dict[str, Any]] = []
        for sc in (ai_ch.get("speed_cues") or [])[:4]:
            if not isinstance(sc, dict):
                continue
            sc_fid = str(sc.get("frame_id") or "").strip().upper()
            try:
                sc_spd = float(sc.get("speed") or 1.0)
            except Exception:
                sc_spd = 1.0
            if not sc_fid or not math.isfinite(sc_spd) or sc_spd <= 1.05:
                continue
            matched_sp = next((sp for sp in chapter_frame_specs if sp.get("frame_id") == sc_fid), None)
            clean_speed_cues.append(
                {
                    "frame_id": sc_fid,
                    "segment_index": int((matched_sp or {}).get("segment_index") or 0),
                    "speed": round(max(1.25, min(3.0, sc_spd)), 2),
                }
            )

        clean_punch_at: list[float] = []
        ch_s_bound = float(ch_plan["start_sec"])
        ch_e_bound = float(ch_plan["end_sec"])
        for pt in (ai_ch.get("punch_zoom_at") or [])[:4]:
            try:
                pt_f = float(pt)
                if math.isfinite(pt_f) and (ch_s_bound - 1.0) <= pt_f <= (ch_e_bound + 1.0):
                    clean_punch_at.append(round(max(0.0, pt_f), 2))
            except Exception:
                continue

        final_chapters.append(
            {
                "index": ch_plan["index"],
                "chapter_title": c_title,
                "chapter_subtitle": c_sub,
                "chapter_shift_shots": chap_shift,
                "hold_frame_id": str(ai_ch.get("hold_frame_id") or "").strip().upper(),
                "bgm_track": clean_bgm,
                "sfx_transition": clean_sfx_tr,
                "speed_cues": clean_speed_cues,
                "punch_zoom_at": clean_punch_at,
                "sticker": clean_sticker,
                "visual_cues": clean_cues,
                "start_sec": ch_s_bound,
                "end_sec": ch_e_bound,
                "narration_blocks": clean_blocks,
            }
        )

    final_title = _clip_words(str(vlog_title or (parsed_ai or {}).get("video_title") or topic).strip(), 54)
    final_sub = _clip_words(str((parsed_ai or {}).get("video_subtitle") or vibe_meta.get("label") or "Nhật ký Vlog").strip(), 72)
    outro_title = _clip_words(str((parsed_ai or {}).get("outro_title") or "CẢM ƠN BẠN ĐÃ ĐỒNG HÀNH!").strip(), 54)
    outro_cta = _clip_words(str((parsed_ai or {}).get("outro_cta") or vibe_meta.get("cta_default") or "Lưu lại & hẹn gặp ở tập sau nha!").strip(), 74)
    outro_subtitle = _clip_words(str((parsed_ai or {}).get("outro_subtitle") or outro_cta or "Hẹn gặp lại trong những hành trình tiếp theo").strip(), 76)

    ov_hook = str(overview_hook_text or (parsed_ai or {}).get("overview_hook") or "").strip()
    if overview_enabled and not ov_hook:
        ov_hook = f"Cùng nhìn qua những khoảnh khắc đắt giá nhất trong {final_title.lower()} hôm nay!"
    hook_headline = _clip_words(str((parsed_ai or {}).get("hook_headline") or "").strip().upper(), 54)
    if overview_enabled and not hook_headline:
        words_h = [w for w in re.split(r"\s+", ov_hook) if w]
        hook_headline = " ".join(words_h[:6]).rstrip(".,!?:;").upper()
    hook_frame_id = str((parsed_ai or {}).get("hook_frame_id") or "").strip().upper()
    hook_clip_path = ""
    hook_seek_sec = 0.0
    if overview_enabled and chapter_frame_specs:
        matched_hf = next((f for f in chapter_frame_specs if str(f.get("frame_id") or "").upper() == hook_frame_id), None)
        if matched_hf is None and len(chapter_frame_specs) > 1:
            matched_hf = chapter_frame_specs[len(chapter_frame_specs) // 2]
        if matched_hf is not None:
            hook_frame_id = str(matched_hf.get("frame_id") or "")
            hook_clip_path = str(matched_hf.get("abs_path") or "")
            hook_seek_sec = float(matched_hf.get("seek_sec") or 0.0)
    tr_hook = " ".join(str(trailer_hook_text or (parsed_ai or {}).get("trailer_hook") or "").split()[:14]) if trailer_enabled else ""

    clean_dialogue_cast: dict[str, dict[str, str]] = {}
    if bool(dialogue_mode):
        _vibe_cast_def = {
            "detective_mystery": ("Thám tử", "🕵️", "Trợ lý", "🔍"),
            "field_report": ("Phóng viên", "🎙️", "BTV", "📡"),
            "food_cafe": ("Review A", "🍜", "Review B", "☕"),
            "pov_comedy": ("Bạn A", "😂", "Bạn B", "💬"),
            "couple_podcast": ("Host A", "🎙️", "Host B", "☕"),
            "couple_debate": ("Phe Khen", "✨", "Phe Bóc", "⚖️"),
            "rpg_quest": ("Player 1", "🎮", "Player 2", "🛡️"),
            "movie_recap": ("Kể Phim", "📺", "Bình Luận", "🍿"),
            "docu_natgeo": ("Giáo Sư", "🌍", "Trợ Lý", "🧭"),
            "retro_nostalgia": ("Ký Ức A", "🎞️", "Ký Ức B", "📻"),
        }.get(str(content_vibe or "").strip(), ("Dẫn A", "🧢", "Dẫn B", "✨"))
        _def_na, _def_ea, _def_nb, _def_eb = _vibe_cast_def
        if _exp_spk_a:
            _def_na = _exp_spk_a.split("(")[0].strip()[:14] or _def_na
        if _exp_spk_b:
            _def_nb = _exp_spk_b.split("(")[0].strip()[:14] or _def_nb
        _raw_cast = (parsed_ai or {}).get("dialogue_cast") if isinstance((parsed_ai or {}).get("dialogue_cast"), dict) else {}
        _ra = _raw_cast.get("A") if isinstance(_raw_cast.get("A"), dict) else {}
        _rb = _raw_cast.get("B") if isinstance(_raw_cast.get("B"), dict) else {}
        clean_dialogue_cast = {
            "A": {
                "name": str(_ra.get("name") or _def_na).strip()[:14] or _def_na,
                "emoji": str(_ra.get("emoji") or _def_ea).strip()[:4] or _def_ea,
            },
            "B": {
                "name": str(_rb.get("name") or _def_nb).strip()[:14] or _def_nb,
                "emoji": str(_rb.get("emoji") or _def_eb).strip()[:4] or _def_eb,
            },
        }
        _enforce_speaker_cast_order(final_chapters, clean_dialogue_cast, _exp_spk_a, _exp_spk_b)
        clean_dialogue_cast.update({k: {"name": row["name"], "sticker": row.get("sticker", "")}
                                    for k, row in guests.items()})

    _valid_rq_ids = {c["id"] for c in _raw_pop_cands_s2}
    _raw_picks_in = (parsed_ai or {}).get("raw_quote_picks")
    _clean_raw_quote_picks: list[str] = []
    if isinstance(_raw_picks_in, list) and _valid_rq_ids:
        for _rq in _raw_picks_in[:8]:
            _rqs = str(_rq or "").strip().upper()
            if _rqs in _valid_rq_ids and _rqs not in _clean_raw_quote_picks:
                _clean_raw_quote_picks.append(_rqs)
    _clean_raw_quote_pick_texts = [
        c["text"] for c in _raw_pop_cands_s2 if c["id"] in _clean_raw_quote_picks
    ]
    _valid_hook_styles_sr = {
        "meme_pop", "case_file", "cinema_trailer", "debate_vs",
        "foodie_guide", "travel_stamp", "a24_minimal", "podcast_warm",
    }
    _sr_bible = _sd.get_vibe_showrunner_bible(content_vibe)
    _raw_ch_dir = (parsed_ai or {}).get("channel_direction") if isinstance((parsed_ai or {}).get("channel_direction"), dict) else {}
    _cd_hud = re.sub(r"[\'\"`:\\%]+", " ", str(_raw_ch_dir.get("hud_tag") or "")).strip()
    _cd_hud = re.sub(r"\s+", " ", _cd_hud)[:28] or str(_sr_bible.get("default_hud_tag") or "VLOG")
    _cd_hook = str(_raw_ch_dir.get("hook_style") or "").strip().lower()
    if _cd_hook not in _valid_hook_styles_sr:
        _cd_hook = str(_sr_bible.get("hook_style") or "meme_pop")
    _cd_gag = re.sub(r"\s+", " ", str(_raw_ch_dir.get("running_gag") or "")).strip()[:80]
    _clean_channel_direction = {
        "hud_tag": _cd_hud,
        "hook_style": _cd_hook,
        "running_gag": _cd_gag,
    }

    _punchup_vibes = ("pov_comedy", "couple_debate", "vlog_genz", "creative_internet", "detective_mystery", "daily_life", "drama", "review", "comedy")
    _story_polish_vibes = ("cinematic_deep", "retro_nostalgia", "travel_vlog", "food_cafe", "docu_natgeo", "outdoor_picnic", "daily_story", "couple_podcast", "field_report", "movie_recap", "rpg_quest")
    _cur_vibe_clean = str(content_vibe or "").strip().lower()
    _sel_polish_mode = (
        "comedy" if _cur_vibe_clean in _punchup_vibes
        else ("story_soul" if _cur_vibe_clean in _story_polish_vibes else "")
    )
    if (
        _sel_polish_mode
        and parsed_ai is not None
        and final_chapters
        and (cli_retry_caller is not None or cli_vision_caller is not None or agy_caller is not None)
    ):
        _pu_caller = (
            (lambda p: str(((cli_retry_caller or cli_vision_caller)(p, ()) or {}).get("response") or ""))
            if (cli_retry_caller or cli_vision_caller)
            else agy_caller
        )
        _pu_ok, _pu_title, _pu_hook, _pu_chapters = _punch_up_comedy_script(
            video_title=final_title,
            overview_hook=ov_hook,
            chapters=final_chapters,
            dialogue_cast=clean_dialogue_cast if bool(dialogue_mode) else None,
            content_vibe=str(content_vibe or ""),
            topic_note=str(topic_note or ""),
            text_caller=_pu_caller,
            banned_words=(),
            director_emo_profile=_director_emo_profile,
            serious_ctx=_serious_emo,
            polish_mode=_sel_polish_mode,
        )
        if _pu_ok:
            final_title = _pu_title
            if overview_enabled and not str(overview_hook_text or "").strip():
                ov_hook = _pu_hook
            final_chapters = _pu_chapters
            _pu_tag = "+punchup" if _sel_polish_mode == "comedy" else "+soul"
            if _pu_tag not in ai_source:
                ai_source = f"{ai_source}{_pu_tag}"

    if (
        eff_pacing in ("nonstop", "turbo")
        and isinstance(locals().get("budgets"), dict)
        and locals().get("budgets")
        and parsed_ai is not None
        and final_chapters
        and (cli_retry_caller is not None or cli_vision_caller is not None or agy_caller is not None)
    ):
        _dg_caller = (
            (lambda p: str(((cli_retry_caller or cli_vision_caller)(p, ()) or {}).get("response") or ""))
            if (cli_retry_caller or cli_vision_caller)
            else agy_caller
        )
        _dg_ok, _dg_chapters = _expand_underdense_script(
            chapters=final_chapters,
            budgets=locals()["budgets"],
            dialogue_cast=clean_dialogue_cast if bool(dialogue_mode) else None,
            content_vibe=str(content_vibe or ""),
            topic_note=str(topic_note or ""),
            text_caller=_dg_caller,
            banned_words=(),
            director_emo_profile=_director_emo_profile,
            serious_ctx=_serious_emo,
        )
        if _dg_ok:
            final_chapters = _dg_chapters
            if "+density" not in ai_source:
                ai_source = f"{ai_source}+density"
            print(f"[Density Guard v84] Expanded under-dense chapters for {content_vibe} ({eff_pacing})", flush=True)

    # Deterministic anti-gap guard: guarantee no chapter >= 10s leaves a >= 12s silent hole
    if final_chapters and chapters_plan:
        _ag_ok, _ag_chapters = _heal_script_silent_gaps(
            final_chapters,
            chapters_plan,
            clean_dialogue_cast if bool(dialogue_mode) else None,
        )
        if _ag_ok:
            final_chapters = _ag_chapters
            if "+antigap" not in ai_source:
                ai_source = f"{ai_source}+antigap"
            print(f"[Anti-Gap Guard] Healed sparse/silent chapter gaps for {content_vibe}", flush=True)

    return {
        "ai_source": ai_source,
        "ai_errors": ai_errors,
        "video_title": final_title,
        "dialogue_cast": clean_dialogue_cast,
        **({"dialogue_guests": list(guests.values())} if guests else {}),
        **({"raw_quote_picks": _clean_raw_quote_picks, "raw_quote_pick_texts": _clean_raw_quote_pick_texts} if _clean_raw_quote_picks else {}),
        "video_subtitle": final_sub,
        "outro_title": outro_title,
        "outro_subtitle": outro_subtitle,
        "outro_cta": outro_cta,
        "overview_hook": ov_hook,
        "hook_headline": hook_headline,
        "hook_style": hook_style_clean,
        "hook_frame_id": hook_frame_id,
        "hook_clip_path": hook_clip_path,
        "hook_seek_sec": hook_seek_sec,
        "trailer_hook": tr_hook,
        "visual_direction": final_visual_dir,
        "channel_direction": _clean_channel_direction,
        "frame_specs": [
            {
                "frame_id": str(sp.get("frame_id") or ""),
                "chapter_index": int(sp.get("chapter_index") or 1),
                "segment_index": int(sp.get("segment_index") or 0),
                "abs_path": str(sp.get("abs_path") or ""),
                "seek_sec": sp.get("seek_sec"),
                "duration_sec": float(sp.get("duration_sec") or 2.0),
                "tl_start": float(sp.get("tl_start") or 0.0),
                "tl_end": float(sp.get("tl_end") or 0.0),
            }
            for sp in chapter_frame_specs
            if sp.get("frame_id")
        ],
        "chapters": final_chapters,
    }


def generate_longform_vlog_script(
    ordered_clips: list[dict[str, Any]],
    target_duration_sec: float,
    topic_note: str = "",
    content_vibe: str = "outdoor_picnic",
    gemini_api_key: str = "",
    agy_caller: Any = None,
    preview_dir: Path | None = None,
) -> tuple[str, str]:
    """Compatibility helper returning flat (display_text, tts_text) from structured chapter script."""
    dummy_plan = build_longform_timeline_plan(ordered_clips, target_duration_sec=target_duration_sec)
    ch_script = generate_longform_chapter_script(
        plan=dummy_plan,
        ordered_clips=ordered_clips,
        topic_note=topic_note,
        content_vibe=content_vibe,
        gemini_api_key=gemini_api_key,
        agy_caller=agy_caller,
        preview_dir=preview_dir,
    )
    disp = " ".join(
        blk["text"]
        for ch in ch_script["chapters"]
        for blk in ch["narration_blocks"]
    ).strip()
    return disp, _sd.convert_display_to_tts_script(disp)


_EDGE_TTS_CACHE_DIR = Path(tempfile.gettempdir()) / "tiktok_openreel_edge_tts_cache"
_EDGE_TTS_CACHE_MAX_FILES = 600
_EDGE_TTS_LAST_NET_TS = 0.0


def _edge_tts_cache_path(text: str, voice: str, rate: str, pitch: str) -> Path:
    import hashlib

    key = hashlib.sha1(f"v1|{voice}|{rate}|{pitch}|{(text or '').strip()}".encode("utf-8")).hexdigest()
    return _EDGE_TTS_CACHE_DIR / f"{key}.wav"


def _prune_edge_tts_cache() -> None:
    try:
        files = sorted(_EDGE_TTS_CACHE_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        excess = len(files) - _EDGE_TTS_CACHE_MAX_FILES
        for old_p in files[: max(0, excess)]:
            old_p.unlink(missing_ok=True)
    except Exception:
        pass


def _synth_edge_tts_wav(text: str, out_wav: Path, voice: str, rate: str, pitch: str, *, retries: int = 5) -> bool:
    global _EDGE_TTS_LAST_NET_TS
    import inspect
    import random
    import socket
    import aiohttp
    import edge_tts

    cached_p = _edge_tts_cache_path(text, voice, rate, pitch)
    try:
        if cached_p.exists() and cached_p.stat().st_size > 1000:
            out_wav.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(cached_p), str(out_wav))
            if out_wav.exists() and out_wav.stat().st_size > 1000:
                return True
    except Exception:
        pass

    init_params = inspect.signature(edge_tts.Communicate.__init__).parameters
    extra_kw: dict[str, Any] = {}
    if "max_retries" in init_params:
        extra_kw["max_retries"] = 2
    if "retry_delay" in init_params:
        extra_kw["retry_delay"] = 1.5

    ffmpeg_bin = find_binary("ffmpeg")
    mp3_p = out_wav.with_suffix(".mp3")
    attempts = max(1, int(retries))
    for attempt in range(1, attempts + 1):
        try:
            mp3_p.unlink(missing_ok=True)
            out_wav.unlink(missing_ok=True)
            min_gap = 0.9 + random.uniform(0.05, 0.30)
            elapsed = time.monotonic() - _EDGE_TTS_LAST_NET_TS
            if _EDGE_TTS_LAST_NET_TS > 0.0 and elapsed < min_gap:
                time.sleep(min_gap - elapsed)

            async def _run() -> None:
                conn = aiohttp.TCPConnector(family=socket.AF_INET)
                try:
                    comm = edge_tts.Communicate(
                        text=text,
                        voice=voice,
                        rate=rate,
                        pitch=pitch,
                        connector=conn,
                        **extra_kw,
                    )
                    await asyncio.wait_for(comm.save(str(mp3_p)), timeout=32.0)
                finally:
                    await conn.close()

            _EDGE_TTS_LAST_NET_TS = time.monotonic()
            asyncio.run(_run())
            _EDGE_TTS_LAST_NET_TS = time.monotonic()
            if not mp3_p.exists() or mp3_p.stat().st_size <= 256:
                raise RuntimeError("Edge-TTS returned empty audio")
            subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                check=True,
                timeout=60,
            )
            if out_wav.exists() and out_wav.stat().st_size > 1000:
                try:
                    _EDGE_TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    tmp_c = cached_p.with_name(f"{cached_p.stem}_{os.getpid()}.tmp.wav")
                    shutil.copy2(str(out_wav), str(tmp_c))
                    _safe_replace(tmp_c, cached_p)
                    _prune_edge_tts_cache()
                except Exception:
                    pass
                return True
            raise RuntimeError("Decoded WAV is empty")
        except Exception as exc:
            _EDGE_TTS_LAST_NET_TS = time.monotonic()
            print(
                f"[LongForm TTS] Edge-TTS attempt {attempt}/{attempts} failed ({voice}): "
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
            if attempt < attempts:
                time.sleep(min(12.0, 1.5 * attempt + random.uniform(0.3, 0.9)))
        finally:
            mp3_p.unlink(missing_ok=True)
    return False


def _synth_piper_wav(text: str, out_wav: Path, model_key: str, length_scale: float, speaker_id: int | None) -> bool:
    try:
        from piper.voice import PiperVoice
        from piper.config import SynthesisConfig

        meta = _ve.PIPER_VOICE_MODELS.get(model_key) or _ve.PIPER_VOICE_MODELS["vi_VN-vais1000-medium"]
        _ve.PIPER_VOICES_DIR.mkdir(parents=True, exist_ok=True)
        onnx_p = _ve.PIPER_VOICES_DIR / meta["filename"]
        if not onnx_p.exists():
            import urllib.request

            urllib.request.urlretrieve(f"{_ve.PIPER_HF_BASE}{meta['hf_path']}", str(onnx_p))
            urllib.request.urlretrieve(f"{_ve.PIPER_HF_BASE}{meta['hf_path']}.json", f"{onnx_p}.json")

        voice = PiperVoice.load(str(onnx_p))
        syn_cfg = SynthesisConfig(length_scale=length_scale, speaker_id=(speaker_id if speaker_id is not None and speaker_id >= 0 else None))
        tmp_raw = out_wav.with_name(f"{out_wav.stem}_raw.wav")
        with wave.open(str(tmp_raw), "wb") as wf:
            voice.synthesize_wav(text, wf, syn_config=syn_cfg)
        ffmpeg_bin = find_binary("ffmpeg")
        subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
            check=True,
            timeout=60,
        )
        tmp_raw.unlink(missing_ok=True)
        return out_wav.exists() and out_wav.stat().st_size > 1000
    except Exception as exc:
        print(f"[LongForm TTS] Piper error: {exc}")
        return False


def _split_display_caption_lines(text: str, max_words: int = 9) -> list[str]:
    words = [w for w in (text or "").strip().split() if w]
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or (len(cur) >= 5 and w.endswith((",", ".", "!", "?"))):
            lines.append(" ".join(cur))
            cur = []
    if cur:
        lines.append(" ".join(cur))
    return lines


_ROBOTIC_ONOMATOPOEIA_RE = re.compile(
    r"\b(?:ha+ha+|hi+hi+|he+he+|haiz+|huhu+|hì+hì+|kaka+)\b",
    re.I,
)

_EMOTION_PROSODY_MAP: dict[str, tuple[int, int, float, float]] = {
    "excited": (10, 6, 0.09, 0.10),
    "surprised": (7, 7, 0.06, 0.11),
    "amused": (8, 4, 0.07, 0.12),
    "dramatic": (-7, -5, -0.06, 0.28),
    "chill": (-6, -3, -0.05, 0.30),
    "sigh": (-10, -5, -0.08, 0.32),
    "whisper": (-8, -4, -0.06, 0.24),
    "throat_clear": (0, -2, 0.0, 0.20),
    "neutral": (2, 0, 0.02, 0.15),
}

_F5_EMOTION_EXPRESSION_MAP: dict[str, tuple[float, float]] = {
    "excited": (0.25, 2.2),
    "surprised": (0.20, 2.6),
    "amused": (0.15, 1.6),
    "dramatic": (0.15, -1.8),
    "chill": (-0.25, -1.2),
    "sigh": (-0.35, -2.4),
    "neutral": (0.0, 0.0),
}

_EMOTION_ALIASES: dict[str, str] = {
    "happy": "excited",
    "hyped": "excited",
    "joy": "excited",
    "laugh": "amused",
    "chuckle": "amused",
    "funny": "amused",
    "playful": "amused",
    "teasing": "amused",
    "calm": "chill",
    "warm": "chill",
    "relaxed": "chill",
    "nostalgic": "chill",
    "sad": "sigh",
    "tired": "sigh",
    "relieved": "sigh",
    "tense": "dramatic",
    "serious": "dramatic",
    "mystery": "dramatic",
    "curious": "surprised",
    "shocked": "surprised",
    "gasp": "surprised",
}


def _resolve_emotion_prosody(emotion: str, text: str = "") -> tuple[str, int, int, float, float]:
    """Map an AI emotion tag (or light punctuation cues) to (emotion, rate_delta_pct, pitch_delta_hz, f5_speed_delta, turn_pause_sec)."""
    emo = str(emotion or "").strip().lower()
    emo = _EMOTION_ALIASES.get(emo, emo)
    if emo not in _EMOTION_PROSODY_MAP or emo == "neutral":
        low = str(text or "").strip().lower()
        if "?" in low and any(k in low for k in ("thiệt", "thật", "ủa", "trời", "sao lại", "gì vậy")):
            emo = "surprised"
        elif "!" in low or any(k in low for k in ("quá trời", "đỉnh", "trời ơi", "hú hồn", "đã quá", "bất ngờ")):
            emo = "excited"
        elif any(k in low for k in ("thở phào", "hú vía", "mệt", "cuối cùng", "may quá", "toang")):
            emo = "sigh"
        elif any(k in low for k in ("yên bình", "nhẹ nhàng", "chiều tà", "hoàng hôn", "chill", "êm đềm")):
            emo = "chill"
        else:
            emo = "neutral"
    return (emo, *_EMOTION_PROSODY_MAP.get(emo, _EMOTION_PROSODY_MAP["neutral"]))


def _shift_edge_param(base_str: str, delta: int, unit: str, lo: int, hi: int) -> str:
    """Shift an Edge-TTS rate/pitch string such as '+4%' or '-2Hz' by delta within [lo, hi]."""
    m = re.search(r"([+-]?\d+)", str(base_str or ""))
    base_val = int(m.group(1)) if m else 0
    clamped = max(int(lo), min(int(hi), base_val + int(delta)))
    return f"{clamped:+d}{unit}"


def _clean_tts_text(text: str) -> str:
    txt = _SFX_TAG_RE.sub(" ", str(text or ""))
    txt = _ROBOTIC_ONOMATOPOEIA_RE.sub(" ", txt)
    txt = re.sub(r"[*_`~#\[\](){}<>]", " ", txt)
    txt = re.sub(r"(?:…|\.{2,})\s*(?=[\wÀ-ỹ\"'])", ", ", txt)
    txt = re.sub(r"(?:…|\.{2,})", ".", txt)
    txt = re.sub(r"!{2,}", "!", txt)
    txt = re.sub(r"\?{2,}", "?", txt)
    txt = re.sub(r"\s+([,.!?])", r"\1", txt)
    txt = re.sub(r"^[\s,]+", "", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _trim_pcm_silence(pcm: np.ndarray, sample_rate: int, thresh: float = 0.008) -> np.ndarray:
    arr = np.asarray(pcm, dtype=np.float32).reshape(-1)
    if len(arr) < int(sample_rate * 0.05):
        return arr
    idx = np.where(np.abs(arr) >= thresh)[0]
    if len(idx) == 0:
        return arr
    pad = int(sample_rate * 0.03)
    st = max(0, int(idx[0]) - pad)
    en = min(len(arr), int(idx[-1]) + pad)
    trimmed = arr[st:en].copy()
    n = len(trimmed)
    fade_in_n = min(int(sample_rate * 0.018), n // 3)
    fade_out_n = min(int(sample_rate * 0.024), n // 3)
    if fade_in_n > 1:
        trimmed[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)
    if fade_out_n > 1:
        trimmed[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n, dtype=np.float32)
    return trimmed


def _gemini_batch_emotion_bucket(emotion: str) -> str:
    """Group Gemini TTS turns by matching vocal-acting direction so batching preserves nuance."""
    low = str(emotion or "").strip().lower()
    if low in ("amused", "laugh", "chuckle"):
        return "amused"
    if low == "excited":
        return "excited"
    if low in ("surprised", "shocked", "gasp"):
        return "surprised"
    if low == "dramatic":
        return "dramatic"
    if low == "whisper":
        return "whisper"
    if low == "sigh":
        return "sigh"
    if low == "throat_clear":
        return "throat_clear"
    return "chill"


def _sanitize_batch_turn_text(text: str) -> str:
    """Replace internal ellipses with commas so DP silence splitting only sees paragraph breaks."""
    cleaned = re.sub(r"(?:\.{2,}|…+)", ", ", str(text or ""))
    cleaned = re.sub(r"\s+,", ",", cleaned)
    cleaned = re.sub(r",\s*,+", ", ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _split_batch_pcm_by_silence(
    pcm: np.ndarray,
    sample_rate: int,
    texts: list[str],
) -> list[np.ndarray] | None:
    """Split a multi-block Gemini TTS waveform into K exact slices using DP over silence valleys.

    Returns None on any ambiguity or duration/rate mismatch so callers fail-soft to Option A.
    """
    arr = np.asarray(pcm, dtype=np.float32).reshape(-1)
    k = len(texts)
    if k == 0 or arr.size < int(sample_rate * 0.25):
        return None
    if k == 1:
        one = _trim_pcm_silence(arr, sample_rate)
        return [one] if one.size >= int(sample_rate * 0.20) else None

    sr = int(sample_rate)
    hop = max(1, int(round(sr * 0.010)))   # 10ms hop
    win = max(hop, int(round(sr * 0.025)))  # 25ms RMS window
    n_frames = (arr.size - win) // hop + 1
    if n_frames < k * 20:
        return None
    sq = arr.astype(np.float64) ** 2
    cs = np.concatenate(([0.0], np.cumsum(sq)))
    starts = np.arange(n_frames) * hop
    rms = np.sqrt(np.maximum(0.0, (cs[starts + win] - cs[starts]) / float(win)))
    p95 = float(np.percentile(rms, 95))
    if p95 < 1e-4:
        return None

    speech_thr = max(0.007, 0.055 * p95)
    sp_idx = np.where(rms >= speech_thr)[0]
    if sp_idx.size < k * 10:
        return None
    st_f = int(sp_idx[0])
    en_f = int(sp_idx[-1])
    total_sp_f = max(1, en_f - st_f)

    def _find_valleys(thr: float, min_frames: int) -> list[tuple[int, int, float]]:
        low = rms[st_f : en_f + 1] < thr
        valleys: list[tuple[int, int, float]] = []
        i = 0
        n = low.size
        while i < n:
            if not low[i]:
                i += 1
                continue
            j = i
            while j < n and low[j]:
                j += 1
            if i > 0 and j < n and (j - i) >= min_frames:
                mid_f = st_f + (i + j) // 2
                dur_s = (j - i) * hop / float(sr)
                valleys.append((mid_f, j - i, dur_s))
            i = j
        return valleys

    # Primary strict search: clear inter-paragraph silence >= 220ms
    cands = _find_valleys(speech_thr, 22)
    if len(cands) < k - 1:
        # Secondary search: slight room tone / shorter breath >= 140ms
        cands = _find_valleys(max(0.014, 0.10 * p95), 14)
    if len(cands) < k - 1:
        return None

    # Weights by non-whitespace character length (better proxy than word count for Vietnamese syllables)
    weights_raw = [max(1.0, float(len(re.sub(r"\s+", "", t)))) for t in texts]
    w_sum = sum(weights_raw)
    weights = [w / w_sum for w in weights_raw]
    cum_w: list[float] = []
    acc = 0.0
    for w in weights[:-1]:
        acc += w
        cum_w.append(acc)
    exp_f = [st_f + cw * total_sp_f for cw in cum_w]

    # Dynamic programming: choose strictly increasing indices c_idx[0] < ... < c_idx[k-2]
    m_c = len(cands)
    need = k - 1
    inf = 1e18
    dp = [[inf] * m_c for _ in range(need)]
    parent = [[-1] * m_c for _ in range(need)]

    for ci in range(m_c):
        cf, _, cdur = cands[ci]
        seg_share = (cf - st_f) / float(total_sp_f)
        if seg_share <= 0.02:
            continue
        dp[0][ci] = (
            abs(cf - exp_f[0]) / float(total_sp_f)
            + 0.65 * abs(seg_share - weights[0])
            - 0.16 * min(1.2, cdur)
        )

    for j in range(1, need):
        for ci in range(j, m_c):
            cf, _, cdur = cands[ci]
            pos_pen = abs(cf - exp_f[j]) / float(total_sp_f) - 0.16 * min(1.2, cdur)
            best_val = inf
            best_p = -1
            for pi in range(j - 1, ci):
                if dp[j - 1][pi] >= inf * 0.5:
                    continue
                pf = cands[pi][0]
                seg_share = (cf - pf) / float(total_sp_f)
                if seg_share <= 0.02:
                    continue
                val = dp[j - 1][pi] + pos_pen + 0.65 * abs(seg_share - weights[j])
                if val < best_val:
                    best_val = val
                    best_p = pi
            dp[j][ci] = best_val
            parent[j][ci] = best_p

    # Add last segment share penalty
    best_last_val = inf
    best_last_ci = -1
    for ci in range(need - 1, m_c):
        if dp[need - 1][ci] >= inf * 0.5:
            continue
        cf = cands[ci][0]
        last_share = (en_f - cf) / float(total_sp_f)
        if last_share <= 0.02:
            continue
        val = dp[need - 1][ci] + 0.65 * abs(last_share - weights[-1])
        if val < best_last_val:
            best_last_val = val
            best_last_ci = ci

    if best_last_ci < 0:
        return None

    chosen_mid_frames: list[int] = []
    cur_ci = best_last_ci
    for j in range(need - 1, -1, -1):
        chosen_mid_frames.append(cands[cur_ci][0])
        cur_ci = parent[j][cur_ci]
    chosen_mid_frames.reverse()

    boundaries = [0] + [min(arr.size, int(mf * hop + win // 2)) for mf in chosen_mid_frames] + [arr.size]
    slices: list[np.ndarray] = []
    durs: list[float] = []
    for i in range(k):
        raw_sl = arr[boundaries[i] : boundaries[i + 1]]
        sl = _trim_pcm_silence(raw_sl, sr)
        if sl.size < int(sr * 0.25):
            return None
        dur_i = sl.size / float(sr)
        wc_i = max(1, len(texts[i].split()))
        min_d = max(0.25, wc_i / 9.5)
        max_d = max(2.2, wc_i / 1.65 + 1.6)
        if dur_i < min_d or dur_i > max_d:
            return None
        slices.append(sl)
        durs.append(dur_i)

    tot_d = sum(durs)
    if tot_d <= 0.0:
        return None
    for i in range(k):
        actual_share = durs[i] / tot_d
        ratio = actual_share / max(1e-4, weights[i])
        if ratio < 0.42 or ratio > 2.35:
            return None
    return slices


def _parse_phonetic_overrides(raw_map: str | dict[str, str] | None) -> list[tuple[str, str]]:
    if isinstance(raw_map, dict):
        return [(str(k).strip(), str(v).strip()) for k, v in raw_map.items() if str(k).strip() and str(v).strip()]
    pairs: list[tuple[str, str]] = []
    for line in str(raw_map or "").splitlines():
        ln = line.strip()
        if not ln or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        if k.strip() and v.strip():
            pairs.append((k.strip(), v.strip()))
    pairs.sort(key=lambda x: len(x[0]), reverse=True)
    return pairs


def _apply_phonetic_overrides(text: str, pairs: list[tuple[str, str]]) -> str:
    out = str(text or "")
    for src, dst in pairs:
        out = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", dst, out, flags=re.IGNORECASE)
    # Built-in Vietnamese phonetic smoothing for common brand acronyms (display subtitles stay untouched)
    out = re.sub(r"\bOPSWAT\b", "Óp-goát", out, flags=re.IGNORECASE)
    return out


def _vlog_edge_rate(raw_rate: str, override_rate: str = "", *, fast_mode: bool = False) -> str:
    ov = str(override_rate or "").strip()
    if re.fullmatch(r"[+-]?\d+%", ov):
        return ov if ov[0] in "+-" else f"+{ov}"
    r = (raw_rate or "+0%").strip()
    m = re.fullmatch(r"([+-]?)(\d+)%", r)
    if fast_mode:
        pct = 0
        if m:
            pct = int(m.group(2)) * (-1 if m.group(1) == "-" else 1)
        eff = max(14, min(24, pct))
        return f"+{eff}%"
    if m and m.group(1) == "-" and int(m.group(2)) > 0:
        return r
    return "-2%"


def _compute_chapter_pacing(
    win_st: float,
    win_en: float,
    ch_blocks: list[dict[str, Any]],
    vp_prof: dict[str, Any],
) -> tuple[float, float]:
    """Compute `(lead_gap, gap_after_each)` honoring tight pacing caps for comedy/thriller vibes."""
    ch_span = max(0.5, win_en - win_st)
    ch_speech = sum(float(b["duration"]) for b in ch_blocks)
    n_c = len(ch_blocks)
    free_pool = max(0.0, ch_span - ch_speech)
    tight = bool(vp_prof.get("tight_pacing"))

    if tight:
        lead_cap = float(vp_prof.get("lead_gap_cap_sec") or 0.65)
        max_gap = float(vp_prof.get("max_block_gap_sec") or 1.2)
        tail_ratio = float(vp_prof.get("tail_reserve_ratio") or 0.06)
        if n_c <= 1:
            off_r = max(0.0, min(0.75, float(ch_blocks[0].get("offset_ratio") or 0.10))) if ch_blocks else 0.10
            lead_gap = min(lead_cap, free_pool * 0.35, ch_span * off_r * 0.35)
            return round(lead_gap, 3), 0.0
        lead_gap = min(lead_cap, free_pool * 0.08)
        tail_reserve = min(lead_cap * 1.4, free_pool * tail_ratio)
        raw_gap = (free_pool - lead_gap - tail_reserve) / float(max(1, n_c - 1))
        gap_after_each = max(0.22, min(max_gap, raw_gap))
        return round(lead_gap, 3), round(gap_after_each, 3)

    if n_c == 1:
        off_r = max(0.0, min(0.75, float(ch_blocks[0].get("offset_ratio") or 0.14)))
        lead_gap = min(free_pool * 0.45, ch_span * off_r * 0.45)
        return round(lead_gap, 3), 0.0

    lead_gap = (free_pool / float(n_c)) * 0.28
    gap_after_each = (free_pool - lead_gap) / float(max(1, n_c - 1)) if n_c > 1 else 0.0
    if n_c >= 2 and free_pool > 2.5:
        lead_gap = free_pool * 0.14
        tail_reserve = free_pool * 0.22
        gap_after_each = max(0.8, (free_pool - lead_gap - tail_reserve) / float(n_c - 1))
    return round(lead_gap, 3), round(gap_after_each, 3)


def _overview_sfx(overview_window, segments, is_flash_ov, content_vibe):
    sfx_events = []
    if isinstance(overview_window, (list, tuple)) and len(overview_window) == 2 and float(overview_window[1]) > float(overview_window[0]):
        ov_s0, ov_e0 = float(overview_window[0]), float(overview_window[1])
        ov_segs_all = [s for s in segments if isinstance(s, dict) and s.get("is_overview")]
        if is_flash_ov:
            cut_sfx_kind = "snap_finger" if str(content_vibe or "").strip() in ("vlog_genz", "pov_comedy") else "camera_shutter"
            sfx_events.append({"time_sec": round(ov_s0 + 0.05, 3), "sfx": "whoosh", "overview": True, "gain": 0.36})
            for ov_seg_item in ov_segs_all[1:]:
                t_cut = float(ov_seg_item.get("timeline_start") or 0.0)
                if t_cut > ov_s0 + 0.12 and t_cut < ov_e0 - 0.18:
                    sfx_events.append({"time_sec": round(t_cut, 3), "sfx": cut_sfx_kind, "overview": True, "gain": 0.34})
            if ov_e0 - ov_s0 >= 1.2:
                sfx_events.append({"time_sec": round(max(ov_s0 + 0.25, ov_e0 - 0.78), 3), "sfx": "riser_short", "overview": True, "gain": 0.35})
            sfx_events.append({"time_sec": round(max(ov_s0 + 0.2, ov_e0 - 0.04), 3), "sfx": "bass_drop_soft", "overview": True, "gain": 0.46})
        else:
            sfx_events.append({"time_sec": round(ov_s0 + 0.12, 3), "sfx": "whoosh", "overview": True, "gain": 0.42})
            for ov_seg_item in ov_segs_all[1:]:
                t_cut = float(ov_seg_item.get("timeline_start") or 0.0)
                if t_cut > ov_s0 + 0.4 and t_cut < ov_e0 - 0.4:
                    sfx_events.append({"time_sec": round(t_cut, 3), "sfx": "swoosh_soft", "overview": True, "gain": 0.26})
            if ov_e0 - ov_s0 >= 2.0:
                sfx_events.append({"time_sec": round(max(ov_s0 + 0.5, ov_e0 - 0.80), 3), "sfx": "riser_short", "overview": True, "gain": 0.30})
            sfx_events.append({"time_sec": round(max(ov_s0 + 0.4, ov_e0 - 0.04), 3), "sfx": "bass_drop_soft", "overview": True, "gain": 0.40})
    return sfx_events


def _filter_longform_sfx(events, protected, total_dur, level):
    if level == "off":
        return []
    filtered = []
    for event in sorted(events, key=lambda item: item["time_sec"]):
        if event.get("balanced_only") and level != "balanced":
            continue
        at = event["time_sec"]
        is_ui_fx = bool(event.get("ui_fx")) and float(event.get("gain") or 1.0) <= 0.28
        if not is_ui_fx and any(a < at + .24 and b > at for a, b in protected):
            continue
        # Flash cuts need room for intentional intro beats close together.
        same_intro = filtered and event.get("overview") and filtered[-1].get("overview")
        spacing = .45 if same_intro else (1.2 if is_ui_fx else (2.0 if level == "balanced" else 4.0))
        if filtered and at - filtered[-1]["time_sec"] < spacing:
            continue
        if is_ui_fx:
            gap = min(1.2, total_dur - at)
        else:
            gap = min([total_dur - at, *(a - at for a, _ in protected if a > at)])
        if gap > 0:
            filtered.append({**event, "gain": min(float(event.get("gain") or 1),
                                                .62 if level == "balanced" else .40),
                             "max_duration": gap})
    return filtered


def _mix_sfx_into_master_wav(
    wav_path: Path,
    sfx_events: list[dict[str, Any]],
    volume_scale: float = 0.62,
) -> int:
    """Overlay scheduled SFX WAVs onto mastered mono WAV without touching Faster-Whisper alignment."""
    if not sfx_events or not wav_path.exists():
        return 0
    try:
        from generate_audio_assets import ensure_audio_assets

        sfx_map = ensure_audio_assets(force_soft=False)
    except Exception:
        return 0

    pcm, sr = sf.read(str(wav_path), dtype="float32")
    arr = np.asarray(pcm, dtype=np.float32)
    if arr.ndim > 1:
        arr = np.mean(arr, axis=1).astype(np.float32)
    n_tot = len(arr)
    if n_tot < int(sr * 0.5):
        return 0

    cache: dict[str, np.ndarray] = {}
    last_placed: dict[str, float] = {}
    mixed = 0
    for ev in sorted(sfx_events, key=lambda x: float(x.get("time_sec") or 0.0)):
        key = str(ev.get("sfx") or "").strip().lower()
        t_sec = max(0.0, float(ev.get("time_sec") or 0.0))
        gain = float(ev.get("gain") or volume_scale)
        p = sfx_map.get(key)
        if not p or not Path(p).exists():
            continue
        if key in last_placed and abs(t_sec - last_placed[key]) < 0.45:
            continue
        if key not in cache:
            try:
                spcm, ssr = sf.read(str(p), dtype="float32")
                sarr = np.asarray(spcm, dtype=np.float32)
                if sarr.ndim > 1:
                    sarr = np.mean(sarr, axis=1).astype(np.float32)
                if int(ssr) != int(sr) and len(sarr) >= 2:
                    new_len = max(1, int(round(len(sarr) * float(sr) / float(ssr))))
                    x_old = np.linspace(0.0, 1.0, len(sarr), endpoint=False)
                    x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
                    sarr = np.interp(x_new, x_old, sarr).astype(np.float32)
                cache[key] = sarr
            except Exception:
                cache[key] = np.zeros(0, dtype=np.float32)
        swav = cache[key]
        if len(swav) == 0:
            continue
        st_idx = int(round(t_sec * sr))
        if st_idx >= n_tot:
            continue
        copy_n = min(len(swav), n_tot - st_idx)
        if ev.get("max_duration") is not None:
            copy_n = min(copy_n, int(sr * ev["max_duration"]))
        if copy_n <= 0:
            continue
        shaped = swav[:copy_n] * gain
        if copy_n < len(swav):
            fade_n = min(copy_n, max(1, int(sr * .045)))
            shaped[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
        arr[st_idx : st_idx + copy_n] += shaped
        last_placed[key] = t_sec
        mixed += 1

    if mixed > 0:
        tmp_out = wav_path.with_name(f"{wav_path.stem}_sfx_tmp.wav")
        sf.write(str(tmp_out), np.clip(arr, -0.96, 0.96), int(sr))
        os.replace(str(tmp_out), str(wav_path))
    return mixed


def _build_audio_cues(
    sfx_events: list[dict[str, Any]],
    vp_prof: dict[str, Any],
    total_dur: float,
    extra_punch_times: list[float] | None = None,
) -> dict[str, Any]:
    """Compute BGM audio drop windows and punch-zoom windows from scheduled SFX events & AI director cues."""
    raw_drops: list[tuple[float, float]] = []
    punch_zooms: list[list[float]] = []

    for ev in sorted(sfx_events, key=lambda x: float(x.get("time_sec") or 0.0)):
        key = str(ev.get("sfx") or "").strip().lower()
        t_sec = float(ev.get("time_sec") or 0.0)
        if key in ("dramatic_boom", "record_scratch", "suspense_sting"):
            ds = max(0.5, round(t_sec - 0.85, 2))
            de = min(max(ds + 0.3, total_dur - 0.3), round(t_sec + 0.15, 2))
            raw_drops.append((ds, de))
        if key in ("vine_boom", "record_scratch", "boing", "cricket", "dramatic_boom", "pop"):
            ps = max(0.0, round(t_sec - 0.15, 2))
            pe = min(total_dur, round(t_sec + 0.60, 2))
            if pe > ps and len(punch_zooms) < 14:
                punch_zooms.append([ps, pe])

    for pt in (extra_punch_times or []):
        try:
            pt_f = float(pt)
        except Exception:
            continue
        ps = max(0.0, round(pt_f - 0.15, 2))
        pe = min(total_dur, round(pt_f + 0.55, 2))
        if pe <= ps or len(punch_zooms) >= 14:
            continue
        if not any(abs(ps - ex[0]) < 0.4 for ex in punch_zooms):
            punch_zooms.append([ps, pe])
    punch_zooms.sort(key=lambda w: w[0])

    merged_drops: list[list[float]] = []
    for ds, de in raw_drops:
        if merged_drops and ds <= merged_drops[-1][1] + 0.2:
            merged_drops[-1][1] = max(merged_drops[-1][1], de)
        elif len(merged_drops) < 8:
            merged_drops.append([ds, de])

    return {"bgm_drops": merged_drops, "punch_zooms": punch_zooms}


def _atempo_pcm_24k(pcm: np.ndarray, sr: int, ratio: float, ffmpeg_bin: str) -> tuple[np.ndarray, float]:
    """Time-compress a mono float32 narration block cleanly with FFmpeg pitch-preserving atempo."""
    arr = np.asarray(pcm, dtype=np.float32).reshape(-1)
    r = float(ratio or 1.0)
    if len(arr) < int(sr * 0.25) or r <= 1.01:
        return arr, 1.0
    eff_r = min(1.25, max(1.01, r))
    try:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            in_w = td_p / "in.wav"
            out_w = td_p / "out.wav"
            sf.write(str(in_w), np.clip(arr, -0.98, 0.98), int(sr))
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(in_w),
                    "-af",
                    f"atempo={eff_r:.4f}",
                    "-ar",
                    str(int(sr)),
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    str(out_w),
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            new_pcm, _ = sf.read(str(out_w), dtype="float32")
            new_arr = np.asarray(new_pcm, dtype=np.float32).reshape(-1)
            if len(new_arr) >= int(sr * 0.15):
                actual_scale = float(len(new_arr)) / float(max(1, len(arr)))
                return new_arr, actual_scale
    except Exception:
        pass
    return arr, 1.0


def _match_voice_rms(pcm: np.ndarray, target_rms: float = 0.085) -> np.ndarray:
    """Normalize non-silent speech loudness so dual voices match volume smoothly."""
    if pcm.size == 0:
        return pcm
    active = pcm[np.abs(pcm) > 0.015]
    if active.size < 64:
        return pcm
    rms = float(np.sqrt(np.mean(np.square(active))))
    if rms <= 1e-5:
        return pcm
    gain = max(0.4, min(2.5, target_rms / rms))
    scaled = pcm * gain
    peak = float(np.max(np.abs(scaled)))
    if peak > 0.95:
        scaled = scaled * (0.95 / peak)
    return scaled.astype(np.float32, copy=False)


def _assign_dual_voice_slot(
    ch_pos: int,
    global_blk_idx: int,
    blk: dict[str, Any] | None,
    dual_mode: str,
    has_secondary: bool,
) -> int:
    """Choose voice slot (0=primary, 1=secondary) according to dual-voice strategy."""
    if not has_secondary:
        return 0
    mode = str(dual_mode or "by_chapter").strip().lower()
    if mode == "by_chapter":
        return 0 if (ch_pos % 2 == 1) else 1
    if mode in ("ai_auto", "dialogue") and isinstance(blk, dict):
        spk = str(blk.get("speaker") or "").strip().lower()
        if spk in ("2", "voice2", "secondary", "b", "cohost", "female", "nu"):
            return 1
        if spk in ("1", "voice1", "primary", "a", "host", "male", "nam"):
            return 0
    return global_blk_idx % 2


def voice_checkpoint_dir(workspace, job_id, resume):
    import hashlib
    import uuid
    if not job_id:
        return None
    root = Path(workspace) / ".voice_progress" / hashlib.sha256(str(job_id).encode()).hexdigest()[:24]
    try:
        root.mkdir(parents=True, exist_ok=True)
        marker = root / "current"
        generation = marker.read_text().strip() if resume and marker.is_file() else ""
        if not re.fullmatch("[0-9a-f]{32}", generation):
            generation = uuid.uuid4().hex
            tmp = root / (generation + ".tmp")
            tmp.write_text(generation)
            tmp.replace(marker)
            for old in root.iterdir():
                if old.is_dir() and old.resolve().parent == root.resolve() and not old.is_symlink():
                    try:
                        finish_voice_checkpoint(old)
                    except OSError:
                        pass
        directory = root / generation
        directory.mkdir(exist_ok=True)
        return directory if directory.resolve().parent == root.resolve() else None
    except OSError:
        return None


def finish_voice_checkpoint(directory):
    if directory and directory.parent.parent.name == ".voice_progress" and re.fullmatch("[0-9a-f]{32}", directory.name):
        for wav in directory.glob("*.wav"):
            if re.fullmatch("[0-9a-f]{64}", wav.stem):
                wav.unlink(missing_ok=True)
        directory.rmdir()


def _sentence_file(directory, ref, settings):
    import hashlib
    if not directory:
        return None
    try:
        signature = hashlib.sha256(Path(ref).read_bytes())
        for p in (_ve.DEFAULT_MODEL_CKPT, _ve.DEFAULT_VOCAB_FILE):
            st = p.stat()
            signature.update(f"{p}:{st.st_size}:{st.st_mtime_ns}".encode())
        signature.update(json.dumps(settings, default=str).encode())
        return directory / (signature.hexdigest() + ".wav")
    except OSError:
        return None


def remix_longform_sfx(clean_wav, output_wav, recipe, level, audio_cues):
    level = resolve_vlog_sfx_level(level, recipe.get("vibe"))
    events = _filter_longform_sfx(recipe["events"], recipe["protected"], recipe["duration"], level)
    with tempfile.TemporaryDirectory(prefix="voice-mix-", dir=output_wav.parent) as scratch:
        mixed_wav = Path(scratch) / output_wav.name
        shutil.copyfile(clean_wav, mixed_wav)
        count = _mix_sfx_into_master_wav(mixed_wav, events, volume_scale=.62 if level == "balanced" else .40)
        cues = _build_audio_cues(events, {}, recipe["duration"], recipe["extra_punch_times"])
        os.replace(mixed_wav, output_wav)
    return {**audio_cues, **cues}, count


def resolve_vlog_sfx_level(level, vibe):
    if level == "auto":
        return "balanced" if vibe in ("pov_comedy", "vlog_genz", "creative_internet") else "subtle"
    return level


def _calc_f5_ref_wps_speed_factor(ref_audio: str | Path | None, target_wps: float = 4.0) -> float:
    """Compute a safe F5-TTS speed factor so slow/fast reference clips align near target_wps."""
    if not ref_audio:
        return 1.0
    try:
        wp = Path(ref_audio)
        if not wp.is_absolute():
            wp = PROJECT_ROOT / wp
        tp = wp.with_suffix(".txt")
        if not wp.exists() or not tp.exists():
            return 1.0
        words = len(tp.read_text(encoding="utf-8", errors="replace").strip().split())
        if words < 6:
            return 1.0
        with wave.open(str(wp), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate() or 24000)
        if dur < 1.0:
            return 1.0
        ref_wps = words / dur
        if ref_wps <= 0.5:
            return 1.0
        # Blend halfway toward target_wps so voices stay natural while removing extreme drag/rush
        ratio = (target_wps / ref_wps) ** 0.7
        return round(max(0.84, min(1.32, ratio)), 3)
    except Exception:
        return 1.0


STUDIO_VOICE_MASTER_AF = (
    "highpass=f=80,lowpass=f=11000,"
    "equalizer=f=220:t=q:w=1.2:g=1.8,"
    "equalizer=f=3100:t=q:w=1.3:g=1.4,"
    "equalizer=f=6800:t=q:w=1.6:g=-2.4,"
    "{eq_prefix}"
    "acompressor=threshold=-18dB:ratio=2.5:attack=10:release=110:makeup=1.8dB,"
    "loudnorm=I=-14:TP=-1.5:LRA=7,"
    "alimiter=limit=0.86:attack=5:release=50:level=false"
)


def build_viral_60s_hook_overrides() -> dict[str, Any]:
    """Canonical 1-click high-retention 60s preset unlocking animated stickers, photo cards & SFX."""
    return {
        "target_duration_sec": 60.0,
        "content_vibe": "pov_comedy",
        "pacing_preset": "nonstop",
        "sticker_density": "meme",
        "sticker_style": "ai_pop_sticker",
        "sticker_reactions": "auto",
        "raw_speech_pops": "rich",
        "enable_extra_overlays": True,
        "disable_photo_cards": False,
        "enable_motion_zoom": True,
        "sfx_level": "auto",
        "speaker_badge_style": "auto_mix",
        "expressive_voice_mode": "vieneu",
        "overview_enabled": True,
        "overview_duration_sec": 4.0,
    }


def _normalize_sentence_tempo_pcm(
    pcm_1d: Any,
    sr: int,
    text: str,
    *,
    min_wps: float = 3.9,
    max_wps: float = 5.1,
    target_wps: float = 4.4,
    min_factor: float = 0.86,
    max_factor: float = 1.28,
) -> Any:
    """Apply gentle pitch-preserving FFmpeg atempo when a spoken sentence is noticeably too slow/fast."""
    words = len(str(text or "").strip().split())
    if words < 3 or sr <= 0:
        return pcm_1d
    dur = len(pcm_1d) / float(sr)
    if dur < 0.6:
        return pcm_1d
    wps = words / dur
    if min_wps <= wps <= max_wps:
        return pcm_1d
    factor = max(min_factor, min(max_factor, target_wps / wps))
    if abs(factor - 1.0) < 0.04:
        return pcm_1d
    try:
        ffmpeg_bin = find_binary("ffmpeg")
        if not ffmpeg_bin:
            return pcm_1d
        with tempfile.TemporaryDirectory(prefix="tempo-") as td:
            src_w = Path(td) / "in.wav"
            dst_w = Path(td) / "out.wav"
            sf.write(str(src_w), pcm_1d, int(sr), subtype="PCM_16")
            subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                 "-i", str(src_w), "-af", f"atempo={factor:.3f}",
                 "-ar", str(int(sr)), "-ac", "1", "-c:a", "pcm_s16le", str(dst_w)],
                check=True, timeout=20,
            )
            out_pcm, _ = sf.read(str(dst_w), dtype="float32")
            out_1d = np.asarray(out_pcm, dtype=np.float32).reshape(-1)
            return out_1d if len(out_1d) >= 300 else pcm_1d
    except Exception:
        return pcm_1d


def _should_apply_emotion_prosody(engine: str, expressive_voice_mode: str = "off") -> bool:
    """Skip synthetic FFmpeg pitch-shift on engines that already render expressive prosody natively."""
    eng = str(engine or "").strip().lower()
    if eng in ("gemini_tts", "vieneu_preset"):
        return False
    if eng == "f5_tts" and str(expressive_voice_mode or "").strip().lower() == "vieneu":
        return False
    return True


def _apply_emotion_prosody_pcm(
    pcm_1d: Any,
    sr: int,
    emotion: str,
    *,
    is_deadpan: bool = False,
) -> Any:
    """Apply subtle pitch+cadence inflection via FFmpeg asetrate+aresample+atempo (cue_version: 67)."""
    if sr <= 0 or len(pcm_1d) < 600:
        return pcm_1d
    emo = str(emotion or "").strip().lower()
    if is_deadpan or emo == "sigh":
        pitch = 0.972
    elif emo in ("excited", "surprised"):
        pitch = 1.032
    elif emo == "amused":
        pitch = 1.018
    else:
        return pcm_1d
    try:
        ffmpeg_bin = find_binary("ffmpeg")
        if not ffmpeg_bin:
            return pcm_1d
        inv_tempo = max(0.85, min(1.18, 1.0 / pitch))
        af_str = f"asetrate={int(round(sr * pitch))},aresample={int(sr)},atempo={inv_tempo:.4f}"
        with tempfile.TemporaryDirectory(prefix="prosody-") as td:
            src_w = Path(td) / "in.wav"
            dst_w = Path(td) / "out.wav"
            sf.write(str(src_w), pcm_1d, int(sr), subtype="PCM_16")
            subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                 "-i", str(src_w), "-af", af_str,
                 "-ar", str(int(sr)), "-ac", "1", "-c:a", "pcm_s16le", str(dst_w)],
                check=True, timeout=20,
            )
            out_pcm, _ = sf.read(str(dst_w), dtype="float32")
            out_1d = np.asarray(out_pcm, dtype=np.float32).reshape(-1)
            return out_1d if len(out_1d) >= 300 else pcm_1d
    except Exception:
        return pcm_1d


def build_longform_voice_and_srt(
    chapter_script: dict[str, Any],
    plan: dict[str, Any],
    out_wav_path: Path,
    out_srt_path: Path,
    voice_preset: str = "edge_hoaimy_koc",
    secondary_voice_preset: str = "",
    dual_voice_mode: str = "by_chapter",
    high_quality_f5: bool = True,
    sentence_pause_sec: float = 0.85,
    voice_rate_override: str = "",
    phonetic_overrides: str | dict[str, str] | None = None,
    content_vibe: str = "outdoor_picnic",
    pacing_preset: str = "auto",
    progress_cb: Any = None,
    cancel_event: Any = None,
    keep_original_speech_for_coverage: bool = True,
    sentence_cache: dict | None = None,
    sentence_dir: Path | None = None,
    sfx_level: str = "subtle",
    save_clean_voice: bool = False,
    allow_ai_overlap: bool = False,
    expressive_voice_mode: str = "off",
    voice_accent: str = "south",
    secondary_voice_accent: str = "",
) -> dict[str, Any]:
    """Synthesize calm sentence-spaced vlog narration (single or dual-voice) distributed evenly across the video."""
    def _build_slot_cfg(vp_id: str, slot_accent: str = "") -> dict[str, Any]:
        pr = _ve.resolve_voice_preset(vp_id)
        eng = str(pr.get("tts_engine") or "edge_tts")
        _fast_edge_vibes = {
            "pov_comedy", "vlog_genz", "couple_debate", "creative_internet",
            "food_cafe", "street_food", "movie_recap", "travel_vlog", "rpg_quest",
        }
        _is_fast_edge = (
            str(pacing_preset or "").strip().lower() in ("nonstop", "turbo", "fast")
            or str(content_vibe or "").strip().lower() in _fast_edge_vibes
        )
        e_rate = _vlog_edge_rate(
            str(pr.get("edge_rate") or "+0%"),
            override_rate=voice_rate_override,
            fast_mode=_is_fast_edge,
        )
        r_pct = 0
        m_r = re.match(r"([+-]?\d+)%", e_rate)
        if m_r:
            r_pct = int(m_r.group(1))
        p_scale = max(0.88, min(1.30, float(pr.get("piper_length_scale") or 1.0) * (1.0 - r_pct / 100.0 + 0.05)))
        b_f5 = float(pr.get("speed") or 1.0) * 0.94
        if str(voice_rate_override or "").strip():
            b_f5 = 1.0 + (r_pct / 100.0)
        if eng == "f5_tts":
            ref_factor = _calc_f5_ref_wps_speed_factor(pr.get("ref_audio"), target_wps=4.0)
            b_f5 *= ref_factor
        f_spd = max(0.82, min(1.34, b_f5))
        is_m = str(pr.get("gender") or "").lower() == "male" or "namminh" in str(pr.get("edge_voice") or "").lower()
        return {
            "preset": pr,
            "acting": _ve.acting_refs(vp_id) if eng == "f5_tts" else {},
            "engine": eng,
            "edge_rate": e_rate,
            "piper_scale": p_scale,
            "f5_speed": f_spd,
            "hybrid_f5_ref": "03_voice_clone/voices/nam_minh_local_ref.wav" if is_m else "03_voice_clone/voices/hoai_my_local_ref.wav",
            "accent": _ve.normalize_voice_accent(slot_accent or voice_accent),
        }

    slot_cfgs: list[dict[str, Any]] = [_build_slot_cfg(voice_preset, voice_accent)]
    sec_clean = str(secondary_voice_preset or "").strip()
    if sec_clean and sec_clean.lower() not in ("off", "none") and sec_clean != str(voice_preset or "").strip():
        slot_cfgs.append(_build_slot_cfg(sec_clean, str(secondary_voice_accent or "").strip() or voice_accent))
    guests = chapter_script.get("dialogue_guests") or []
    if guests:
        known_voices = {row["id"] for row in _ve.list_free_voice_catalog()["presets"]} | {"gemini_sadachbia_nu_hoat"}
        if any(row["voice_preset"] not in known_voices for row in guests):
            raise ValueError("Giọng khách mời không còn trong Giọng Mẫu.")
        if len(slot_cfgs) != 2 or len(guests) > 2 or dual_voice_mode not in ("dialogue", "ai_auto"):
            raise ValueError("Trò chuyện nhóm cần hai giọng chính khác nhau và tối đa hai khách mời.")
        slot_cfgs.extend(_build_slot_cfg(row["voice_preset"], str(row.get("voice_accent") or "").strip() or voice_accent) for row in guests)

    preset = slot_cfgs[0]["preset"]
    preset_2 = slot_cfgs[1]["preset"] if len(slot_cfgs) > 1 else None
    dmode = str(dual_voice_mode or "by_chapter").strip().lower()
    if dmode not in ("by_chapter", "alternate_block", "ai_auto", "dialogue"):
        dmode = "by_chapter"

    sr = 24000
    total_dur = float(plan.get("target_duration_sec") or 300.0)
    master_samples = np.zeros(int(round(total_dur * sr)), dtype=np.float32)

    ffmpeg_bin = find_binary("ffmpeg")
    srt_entries: list[tuple[float, float, str]] = []
    sentence_pause_sec = max(0.12, min(2.5, float(sentence_pause_sec if sentence_pause_sec is not None else 0.85)))
    phonetic_pairs = _parse_phonetic_overrides(phonetic_overrides)

    piper_cache: dict[str, tuple[Any, Any]] = {}
    f5_model = None
    vieneu_model = None
    vieneu_unavailable = False
    vietvoice_used = False
    _eff_expr_mode = "vieneu" if str(expressive_voice_mode or "off").strip().lower() == "vieneu" else "off"
    _is_serious_voice_ctx = bool(
        str(content_vibe or "").strip() in ("cinematic_deep", "retro_nostalgia", "docu_natgeo")
        or re.search(
            r"đám giỗ|đám tang|tưởng niệm|tang lễ|qua đời|mất mát|chia buồn|trang nghiêm|funeral|condolence",
            str(chapter_script.get("video_title") or ""),
            re.IGNORECASE,
        )
    )
    _vieneu_auto_tag_countdown = 0
    _voice_engine_counts: dict[str, int] = {"vieneu": 0, "vietvoice": 0, "f5": 0, "edge": 0, "gemini": 0, "piper": 0}
    _fallback_counts: dict[str, int] = {"gemini_to_edge": 0, "vieneu_to_f5": 0, "vietvoice_to_edge": 0, "vieneu_to_edge": 0}
    _last_synth_meta: dict[str, Any] = {}
    _sentence_meta_cache: dict[Any, dict[str, Any]] = {}
    _voice_line_records: list[dict[str, Any]] = []

    def _default_slot_synth_meta(slot_i: int) -> dict[str, Any]:
        sc = slot_cfgs[slot_i if 0 <= slot_i < len(slot_cfgs) else 0]
        eng = str(sc.get("engine") or "")
        pr = sc.get("preset") or {}
        if eng == "gemini_tts":
            vid = f"gemini:{pr.get('gemini_voice') or 'Kore'}"
        elif eng == "edge_tts":
            vid = f"edge:{pr.get('edge_voice') or 'vi-VN-HoaiMyNeural'}"
        elif eng == "vieneu_preset":
            vid = f"vieneu:{pr.get('vieneu_voice') or 'Adam'}"
        elif eng == "vietvoice_tts":
            vid = str(pr.get("vietvoice_sample_file") or pr.get("id") or "vietvoice")
        else:
            vid = str(pr.get("id") or eng)
        return {"requested_engine": eng, "actual_engine": eng, "actual_voice_id": vid, "rpd_exhausted": False}

    def _merge_block_synth_meta(metas: list[dict[str, Any]], slot_i: int) -> dict[str, Any]:
        valid = [m for m in metas if isinstance(m, dict) and (m.get("actual_engine") or m.get("requested_engine"))]
        if not valid:
            return _default_slot_synth_meta(slot_i)
        # Preserve any fallback or RPD-exhausted sentence inside a multi-sentence block so Gate 2 never misses it
        for m in valid:
            if m.get("rpd_exhausted"):
                return dict(m)
        for m in valid:
            re_m = str(m.get("requested_engine") or "")
            ae_m = str(m.get("actual_engine") or "")
            if re_m and ae_m and re_m != ae_m and not (re_m == "f5_tts" and ae_m == "vieneu_clone"):
                return dict(m)
        return dict(valid[-1])
    _VIENEU_EMOTION_PARAMS: dict[str, tuple[float, float]] = (
        {
            "chill": (0.62, -0.6),
            "sigh": (0.62, -0.8),
            "neutral": (0.66, 0.0),
            "amused": (0.70, 0.6),
            "excited": (0.70, 0.8),
            "surprised": (0.72, 1.0),
            "dramatic": (0.68, -0.6),
        }
        if str(content_vibe or "").strip() in ("cinematic_deep", "retro_nostalgia", "docu_natgeo")
        else {
            "chill": (0.64, -0.8),
            "sigh": (0.64, -1.2),
            "neutral": (0.68, 0.0),
            "amused": (0.72, 1.0),
            "excited": (0.74, 1.2),
            "surprised": (0.74, 1.5),
            "dramatic": (0.70, -1.0),
        }
    )

    def _ensure_vieneu_model(force_preset: bool = False) -> Any:
        nonlocal vieneu_model, vieneu_unavailable
        if vieneu_unavailable or (not force_preset and _eff_expr_mode != "vieneu"):
            return None
        if vieneu_model is not None:
            return vieneu_model
        if not _ve.has_vieneu_tts():
            vieneu_unavailable = True
            return None
        try:
            vieneu_model = _ve.get_cached_vieneu_model()
            return vieneu_model
        except Exception as exc:
            print(f"[LongForm VieNeu-TTS Load WARN] {exc} -> fallback F5-TTS")
            vieneu_unavailable = True
            return None

    def _resolve_ref_audio_path(explicit_ref: str | None) -> Path | None:
        try:
            p = _ve.find_ref_audio(explicit_ref)
            return p if p and p.is_file() else None
        except Exception:
            return None

    def _run_vieneu_infer(
        sent_txt_emo: str,
        out_w: Path,
        ref_wav_p: Path | None,
        emotion: str = "neutral",
        delivery: str = "normal",
        voice_name: str = "",
    ) -> bool:
        nonlocal vieneu_model
        preset_name = str(voice_name or "").strip()
        vm = _ensure_vieneu_model(force_preset=bool(preset_name))
        if vm is None or (not preset_name and (ref_wav_p is None or not ref_wav_p.is_file())):
            return False
        cache_ref = Path(f"preset_{preset_name}.wav") if preset_name else ref_wav_p
        cache_tag = "vieneu-preset-v3" if preset_name else "vieneu-v3turbo-v3"
        for _attempt in range(2):
            try:
                spoken_emo = _ve.apply_default_vlog_phonetics(sent_txt_emo) if hasattr(_ve, "apply_default_vlog_phonetics") else sent_txt_emo
                vn_temp, vn_pitch_pct = _VIENEU_EMOTION_PARAMS.get(str(emotion or "neutral").strip().lower(), (0.68, 0.0))
                if delivery == "strong":
                    vn_temp = min(0.76, vn_temp + 0.02)
                elif delivery == "fast":
                    vn_temp = min(0.76, vn_temp + 0.02)
                elif delivery == "soft":
                    vn_temp = max(0.58, vn_temp - 0.04)
                cache_parts = (
                    [cache_tag, preset_name, spoken_emo, sr, bool(ffmpeg_bin), high_quality_f5, emotion, delivery, round(vn_temp, 2), round(vn_pitch_pct, 2)]
                    if preset_name
                    else [cache_tag, spoken_emo, sr, bool(ffmpeg_bin), high_quality_f5, emotion, delivery, round(vn_temp, 2), round(vn_pitch_pct, 2)]
                )
                saved = _sentence_file(sentence_dir, cache_ref, cache_parts)
                if saved and saved.is_file():
                    try:
                        samples, rate = sf.read(str(saved), dtype="float32")
                        if rate == sr and samples.ndim == 1 and samples.size >= 300 and np.isfinite(samples).all() and samples.any():
                            sf.write(str(out_w), samples, rate, subtype="PCM_16")
                            _voice_engine_counts["vieneu"] += 1
                            return True
                    except (OSError, RuntimeError, ValueError):
                        pass
                if preset_name:
                    part_wav = vm.infer(
                        text=spoken_emo,
                        voice=preset_name,
                        temperature=float(vn_temp),
                        apply_watermark=False,
                    )
                else:
                    part_wav = vm.infer(
                        text=spoken_emo,
                        ref_audio=str(ref_wav_p),
                        temperature=float(vn_temp),
                        denoise=True,
                        apply_watermark=False,
                    )
                if part_wav is not None and len(part_wav) > 0:
                    arr_1d = np.asarray(part_wav, dtype=np.float32).reshape(-1)
                    out_sr = int(getattr(vm, "sample_rate", 48000) or 48000)
                    if ffmpeg_bin:
                        tmp_raw = out_w.with_name(f"{out_w.stem}_vnraw.wav")
                        sf.write(str(tmp_raw), arr_1d, out_sr)
                        ff_args = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw)]
                        vn_filters: list[str] = []
                        if abs(vn_pitch_pct) >= 0.5:
                            pf = 1.0 + (vn_pitch_pct / 100.0)
                            vn_filters.append(f"asetrate={int(round(out_sr * pf))},atempo={1.0 / pf:.5f},aresample={out_sr}")
                        if high_quality_f5:
                            vn_filters.append(
                                "equalizer=f=200:t=q:w=1.2:g=1.4,"
                                "equalizer=f=3600:t=q:w=1.4:g=1.2,"
                                "acompressor=threshold=-18dB:ratio=2.2:attack=12:release=120:makeup=1.5"
                            )
                        if vn_filters:
                            ff_args.extend(["-af", ",".join(vn_filters)])
                        ff_args.extend(["-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(out_w)])
                        subprocess.run(ff_args, check=True, timeout=60)
                        tmp_raw.unlink(missing_ok=True)
                    else:
                        sf.write(str(out_w), arr_1d, out_sr, subtype="PCM_16")
                    if out_w.exists() and out_w.stat().st_size > 800:
                        _voice_engine_counts["vieneu"] += 1
                        if saved:
                            try:
                                tmp = saved.with_suffix(".part")
                                tmp.write_bytes(out_w.read_bytes())
                                tmp.replace(saved)
                            except OSError:
                                pass
                        return True
            except Exception as exc:
                print(f"[LongForm VieNeu-TTS Infer WARN] {exc}")
                if not _attempt and _ve.cuda_failure(exc):
                    try:
                        vieneu_model = _ve.get_cached_vieneu_model(cpu_retry=True)
                        vm = vieneu_model
                    except Exception:
                        return False
        return False
    def _run_vietvoice_infer(
        sent_txt_clean: str,
        out_w: Path,
        preset_cfg: dict[str, Any],
        emotion: str = "neutral",
        speed: float = 1.0,
    ) -> bool:
        nonlocal vietvoice_used
        if not _ve.has_vietvoice_tts():
            return False
        vv_gender = str(preset_cfg.get("vietvoice_gender") or preset_cfg.get("gender") or "male").strip().lower()
        vv_area = str(preset_cfg.get("vietvoice_area") or "southern").strip().lower()
        vv_group = str(preset_cfg.get("vietvoice_group") or "interview").strip().lower()
        vv_sample = str(preset_cfg.get("vietvoice_sample_file") or "").strip()
        vv_emo = _ve.map_emotion_to_vietvoice(emotion, serious_ctx=_is_serious_voice_ctx)
        vv_spd = round(max(0.84, min(1.28, float(speed or 1.0))), 2)
        _vv_emo_key = str(emotion or "neutral").strip().lower()
        if _is_serious_voice_ctx and _vv_emo_key in ("amused", "excited"):
            vv_pitch_pct = 0.0
        elif _vv_emo_key in ("amused", "excited"):
            vv_pitch_pct = 1.2
        elif _vv_emo_key == "surprised":
            vv_pitch_pct = 1.8
        elif _vv_emo_key in ("dramatic", "sigh"):
            vv_pitch_pct = -1.2
        else:
            vv_pitch_pct = 0.0
        cache_ref = Path(f"vietvoice_{vv_gender}_{vv_area}_{vv_group}.wav")
        saved = _sentence_file(sentence_dir, cache_ref, [
            "vietvoice-v2-locked", vv_sample, vv_gender, vv_area, vv_group, vv_emo, vv_spd, round(vv_pitch_pct, 1), sent_txt_clean, sr,
        ])
        if saved and saved.is_file():
            try:
                samples, rate = sf.read(str(saved), dtype="float32")
                if rate == sr and samples.ndim == 1 and samples.size >= 300 and np.isfinite(samples).all() and samples.any():
                    sf.write(str(out_w), samples, rate, subtype="PCM_16")
                    _voice_engine_counts["vietvoice"] += 1
                    return True
            except (OSError, RuntimeError, ValueError):
                pass
        try:
            vietvoice_used = True
            ok_vv = _ve.synth_vietvoice_tts_wav(
                sent_txt_clean,
                out_w,
                gender=vv_gender,
                area=vv_area,
                group=vv_group,
                emotion=vv_emo,
                speed=vv_spd,
                sample_file=vv_sample,
                pitch_pct=vv_pitch_pct,
                sr=sr,
            )
            if ok_vv and out_w.exists() and out_w.stat().st_size > 800:
                _voice_engine_counts["vietvoice"] += 1
                if saved:
                    try:
                        tmp = saved.with_suffix(".part")
                        tmp.write_bytes(out_w.read_bytes())
                        tmp.replace(saved)
                    except OSError:
                        pass
                return True
        except Exception as exc:
            print(f"[LongForm VietVoice-TTS Infer WARN] {exc} -> fallback Edge-TTS")
        return False

    f5_ref_cache: dict[str, tuple[Path, str]] = {}
    f5_tmp_dir_obj = None

    def _ensure_f5_model_and_ref(explicit_ref: str | None = None) -> tuple[Path, str] | None:
        nonlocal f5_model, f5_tmp_dir_obj
        ref_key = str(explicit_ref or "__default__")
        if f5_model is not None and ref_key in f5_ref_cache:
            return f5_ref_cache[ref_key]
        try:
            ref_raw = _ve.find_ref_audio(explicit_ref)
            if f5_tmp_dir_obj is None:
                f5_tmp_dir_obj = tempfile.TemporaryDirectory()
            ref_idx = len(f5_ref_cache)
            ref_norm_p = Path(f5_tmp_dir_obj.name) / f"ref_norm_{ref_idx}.wav"
            norm_wav, was_clipped = _ve.normalize_reference_audio(ref_raw, ref_norm_p)
            r_txt_p = ref_raw.with_suffix(".txt")
            if not r_txt_p.exists() and _ve.DEFAULT_REF_TEXT_FILE.exists():
                r_txt_p = _ve.DEFAULT_REF_TEXT_FILE
            elif not r_txt_p.exists() and _ve.FALLBACK_REF_TEXT_FILE.exists():
                r_txt_p = _ve.FALLBACK_REF_TEXT_FILE
            r_txt = r_txt_p.read_text(encoding="utf-8-sig").strip() if r_txt_p.exists() and not was_clipped else ""
            if not r_txt:
                r_txt = _ve.transcribe_audio_text(norm_wav, model_size="small")
                if not r_txt_p.exists():
                    r_txt_p.write_text(r_txt + "\n", encoding="utf-8")
            ref_txt = r_txt.strip().lower()
            if ref_txt and ref_txt[-1] not in ".!?":
                ref_txt += "."
            if f5_model is None:
                f5_model = _ve.get_cached_f5_model()
            f5_ref_cache[ref_key] = (norm_wav, ref_txt)
            return f5_ref_cache[ref_key]
        except Exception as exc:
            print(f"[LongForm F5-TTS Init WARN] {exc}")
            return None

    def _ensure_piper_for_slot(s_cfg: dict[str, Any]) -> tuple[Any, Any] | None:
        pr = s_cfg["preset"]
        model_key = str(pr.get("piper_model") or "vi_VN-vais1000-medium")
        sp_id = pr.get("piper_speaker")
        p_scale = float(s_cfg["piper_scale"])
        cache_k = f"{model_key}:{sp_id}:{p_scale:.2f}"
        if cache_k in piper_cache:
            return piper_cache[cache_k]
        try:
            from piper.voice import PiperVoice
            from piper.config import SynthesisConfig

            meta = _ve.PIPER_VOICE_MODELS.get(model_key) or _ve.PIPER_VOICE_MODELS["vi_VN-vais1000-medium"]
            _ve.PIPER_VOICES_DIR.mkdir(parents=True, exist_ok=True)
            onnx_p = _ve.PIPER_VOICES_DIR / meta["filename"]
            if not onnx_p.exists():
                import urllib.request

                urllib.request.urlretrieve(f"{_ve.PIPER_HF_BASE}{meta['hf_path']}", str(onnx_p))
                urllib.request.urlretrieve(f"{_ve.PIPER_HF_BASE}{meta['hf_path']}.json", f"{onnx_p}.json")
            p_voice = PiperVoice.load(str(onnx_p))
            p_cfg = SynthesisConfig(
                length_scale=p_scale,
                speaker_id=(sp_id if sp_id is not None and sp_id >= 0 else None),
            )
            piper_cache[cache_k] = (p_voice, p_cfg)
            return piper_cache[cache_k]
        except Exception as exc:
            print(f"[LongForm Piper Init WARN] {exc}")
            return None

    for s_cfg in slot_cfgs:
        if s_cfg["engine"] == "f5_tts":
            if _ensure_f5_model_and_ref(s_cfg["preset"].get("ref_audio")) is None:
                print(f"[LongForm F5-TTS Init WARN] ({s_cfg['preset'].get('id')}) -> fallback Edge-TTS")
        elif s_cfg["engine"] == "piper_tts":
            _ensure_piper_for_slot(s_cfg)

    def _run_f5_infer(
        sent_txt: str,
        out_w: Path,
        ref_wav_p: Path,
        ref_txt_s: str,
        f5_speed: float,
        seed_val: int = 42,
        emotion: str = "neutral",
        delivery: str = "normal",
    ) -> bool:
        nonlocal f5_model
        if f5_model is None:
            return False
        eff_nfe = 32 if high_quality_f5 else 16
        cfg_delta, pitch_pct = _F5_EMOTION_EXPRESSION_MAP.get(str(emotion or "neutral").strip().lower(), (0.0, 0.0))
        if delivery == "strong":
            cfg_delta += .12
            pitch_pct += -.6 if pitch_pct < 0 else .6
        elif delivery == "fast":
            f5_speed = round(max(0.85, min(1.42, float(f5_speed) * 1.07)), 3)
        elif delivery == "soft":
            cfg_delta -= .10
        eff_cfg = round(max(1.5, min(2.75, (2.25 if high_quality_f5 else 2.0) + cfg_delta)), 2)
        for _attempt in range(2):
            try:
                spoken_txt = _ve.apply_default_vlog_phonetics(sent_txt) if hasattr(_ve, "apply_default_vlog_phonetics") else sent_txt
                gen_norm = _ve.normalize_vietnamese_script(spoken_txt)
                saved = _sentence_file(sentence_dir, ref_wav_p, [
                    "f5-v1", ref_txt_s, gen_norm, f5_speed, seed_val, eff_nfe, eff_cfg,
                    pitch_pct, sr, bool(ffmpeg_bin), phonetic_overrides, emotion])
                if saved and saved.is_file():
                    try:
                        samples, rate = sf.read(str(saved), dtype="float32")
                        if rate == sr and samples.ndim == 1 and samples.size >= 300 and np.isfinite(samples).all() and samples.any():
                            sf.write(str(out_w), samples, rate, subtype="PCM_16")
                            return True
                    except (OSError, RuntimeError, ValueError):
                        pass
                part_wav, part_sr, _ = f5_model.infer(
                    ref_file=str(ref_wav_p),
                    ref_text=ref_txt_s,
                    gen_text=gen_norm,
                    speed=f5_speed,
                    nfe_step=eff_nfe,
                    cfg_strength=eff_cfg,
                    sway_sampling_coef=-1.0,
                    seed=int(seed_val),
                    remove_silence=False,
                )
                if part_wav is not None and len(part_wav) > 0:
                    arr_1d = np.asarray(part_wav, dtype=np.float32).reshape(-1)
                    out_sr = int(part_sr or sr)
                    needs_fx = bool(ffmpeg_bin) and (high_quality_f5 or abs(pitch_pct) > 0.1 or out_sr != sr)
                    if not needs_fx:
                        sf.write(str(out_w), arr_1d, sr, subtype="PCM_16")
                    else:
                        tmp_raw = out_w.with_name(f"{out_w.stem}_f5raw.wav")
                        sf.write(str(tmp_raw), arr_1d, out_sr)
                        af_filters: list[str] = []
                        if abs(pitch_pct) > 0.1:
                            pf = 1.0 + (pitch_pct / 100.0)
                            af_filters.append(f"asetrate={int(round(out_sr * pf))},atempo={1.0 / pf:.5f},aresample={out_sr}")
                        if high_quality_f5:
                            af_filters.append(
                                "equalizer=f=200:t=q:w=1.2:g=1.8,"
                                "equalizer=f=3600:t=q:w=1.4:g=1.6,"
                                "equalizer=f=7200:t=q:w=1.8:g=-2.0,"
                                "acompressor=threshold=-18dB:ratio=2.3:attack=12:release=120:makeup=1.8"
                            )
                        ff_args = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw)]
                        if af_filters:
                            ff_args.extend(["-af", ",".join(af_filters)])
                        ff_args.extend(["-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_w)])
                        subprocess.run(ff_args, check=True, timeout=60)
                        tmp_raw.unlink(missing_ok=True)
                    if out_w.exists() and out_w.stat().st_size > 800:
                        try:
                            import voice_studio_enhance as _vse
                            _vse.enhance_studio_voice(out_w, out_w, auto_detect=True)
                            _d48, _sr48 = sf.read(str(out_w), dtype="float32")
                            if int(_sr48) != int(sr) and ffmpeg_bin:
                                _tmp_rs = out_w.with_name(f"{out_w.stem}_rs.wav")
                                subprocess.run(
                                    [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(out_w), "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(_tmp_rs)],
                                    check=True,
                                    timeout=30,
                                )
                                if _tmp_rs.exists() and _tmp_rs.stat().st_size > 800:
                                    os.replace(str(_tmp_rs), str(out_w))
                        except Exception:
                            pass
                        gpu_runtime.report("F5", str(getattr(f5_model, "device", "?")).upper())
                        if saved:
                            try:
                                tmp = saved.with_suffix(".part")
                                tmp.write_bytes(out_w.read_bytes())
                                tmp.replace(saved)
                            except OSError:
                                pass
                        return True
            except Exception as exc:
                print(f"[LongForm F5-TTS Infer WARN] {exc}")
                if not _attempt and str(getattr(f5_model, "device", "")).startswith("cuda") and _ve.cuda_failure(exc):
                    try:
                        f5_model = _ve.get_cached_f5_model(cpu_retry=True)
                    except Exception:
                        return False
        return False

    def _synth_one_sentence(
        sent_txt: str,
        out_w: Path,
        slot_idx: int = 0,
        seed_val: int = 42,
        emotion: str = "neutral",
        delivery: str = "normal",
        spoken_emo_txt: str = "",
    ) -> bool:
        nonlocal edge_consecutive_fails, edge_circuit_open
        s_cfg = slot_cfgs[slot_idx if 0 <= slot_idx < len(slot_cfgs) else 0]
        s_preset = s_cfg["preset"]
        s_engine = s_cfg["engine"]
        norm_emo, rate_delta, pitch_delta, speed_delta, _ = _resolve_emotion_prosody(emotion, sent_txt)
        if delivery == "soft":
            rate_delta -= 3
            pitch_delta -= 1
            speed_delta -= .03
        elif delivery == "fast":
            rate_delta += 6
            speed_delta += .07
        elif delivery == "strong":
            pitch_delta += -2 if pitch_delta < 0 else 2
        s_edge_rate = _shift_edge_param(str(s_cfg["edge_rate"]), max(-4, min(6, rate_delta)), "%", -6, 8)
        s_edge_pitch = _shift_edge_param(str(s_preset.get("edge_pitch") or "+0Hz"), max(-2, min(2, pitch_delta)), "Hz", -2, 2)
        s_f5_speed = round(max(0.80, min(1.36, float(s_cfg["f5_speed"]) + speed_delta)), 3)
        if s_engine == "vieneu_preset":
            vn_voice = str(s_preset.get("vieneu_voice") or "Adam").strip() or "Adam"
            vn_txt = _ve.strip_vieneu_emotion_tags(sent_txt) if not spoken_emo_txt else spoken_emo_txt
            vn_txt = re.sub(r"\[(?:hắng\s+giọng|hang\s+giong|tằng\s+hắng|tang\s+hang|thì\s+thầm|thi\s+tham|ngạc\s+nhiên|ngac\s+nhien|whisper(?:ing)?|surprised|gasp)\]", "", vn_txt, flags=re.IGNORECASE).strip()
            if _is_serious_voice_ctx:
                vn_txt = re.sub(r"\[(?:cười|cuoi|chuckle)\]", "", vn_txt, flags=re.IGNORECASE).strip()
            if _run_vieneu_infer(vn_txt or sent_txt, out_w, None, emotion=norm_emo, delivery=delivery, voice_name=vn_voice):
                _last_synth_meta.clear()
                _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "vieneu_preset", "actual_voice_id": f"vieneu:{vn_voice}", "rpd_exhausted": False})
                return True
            print(f"[LongForm VieNeu Preset WARN] Không tạo được giọng ({vn_voice}) -> fallback sang Edge-TTS cùng giới ({s_preset.get('edge_voice')}).", flush=True)
        if s_engine == "vietvoice_tts":
            s_vv_speed = round(max(0.84, min(1.28, 1.0 + speed_delta)), 3)
            if _run_vietvoice_infer(sent_txt, out_w, s_preset, emotion=norm_emo, speed=s_vv_speed):
                _last_synth_meta.clear()
                _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "vietvoice_tts", "actual_voice_id": str(s_preset.get("vietvoice_sample_file") or s_preset.get("id") or "vietvoice"), "rpd_exhausted": False})
                return True
            print(f"[LongForm VietVoice-TTS WARN] Không tạo được giọng ({s_preset.get('id')}) -> fallback sang Edge-TTS cùng giới ({s_preset.get('edge_voice')}).", flush=True)
        # Lock 1 engine per character: never divert Edge-TTS lines into VieNeu/F5-TTS mid-video
        if _eff_expr_mode == "vieneu" and not vieneu_unavailable and s_engine == "f5_tts":
            vn_ref = None
            if s_engine == "f5_tts":
                mood = {"chill": "warm", "sigh": "warm", "excited": "lively", "amused": "lively",
                        "surprised": "lively", "dramatic": "serious"}.get(norm_emo)
                alternate = s_cfg["acting"].get(mood)
                vn_ref = _resolve_ref_audio_path(alternate) if alternate else None
                if vn_ref is None:
                    vn_ref = _resolve_ref_audio_path(s_preset.get("ref_audio"))
            else:
                vn_ref = _resolve_ref_audio_path(s_cfg.get("hybrid_f5_ref"))
            vn_txt = spoken_emo_txt or sent_txt
            if _is_serious_voice_ctx:
                vn_txt = re.sub(r"\[(?:cười|cuoi|chuckle)\]", "", vn_txt, flags=re.IGNORECASE).strip()
            if vn_ref is not None and _run_vieneu_infer(vn_txt, out_w, vn_ref, emotion=norm_emo, delivery=delivery):
                _last_synth_meta.clear()
                _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "vieneu_clone", "actual_voice_id": str(s_preset.get("id") or "f5_vieneu"), "rpd_exhausted": False})
                return True
        if s_engine == "f5_tts":
            mood = {"chill":"warm","sigh":"warm","excited":"lively","amused":"lively",
                    "surprised":"lively","dramatic":"serious"}.get(norm_emo)
            alternate = s_cfg["acting"].get(mood)
            ref_pair = _ensure_f5_model_and_ref(alternate) if alternate else None
            if ref_pair is None:
                ref_pair = _ensure_f5_model_and_ref(s_preset.get("ref_audio"))
            if ref_pair is not None and _run_f5_infer(sent_txt, out_w, ref_pair[0], ref_pair[1], s_f5_speed, seed_val=seed_val, emotion=norm_emo, delivery=delivery):
                _voice_engine_counts["f5"] += 1
                if _eff_expr_mode == "vieneu":
                    _fallback_counts["vieneu_to_f5"] += 1
                _last_synth_meta.clear()
                _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "f5_tts", "actual_voice_id": str(s_preset.get("id") or "f5_tts"), "rpd_exhausted": False})
                return True
        if guests and s_engine == "f5_tts":
            return False
        if s_engine == "piper_tts":
            p_pair = _ensure_piper_for_slot(s_cfg)
            if p_pair is not None:
                try:
                    tmp_raw = out_w.with_name(f"{out_w.stem}_praw.wav")
                    with wave.open(str(tmp_raw), "wb") as wf:
                        p_pair[0].synthesize_wav(sent_txt, wf, syn_config=p_pair[1])
                    subprocess.run(
                        [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_w)],
                        check=True,
                        timeout=60,
                    )
                    tmp_raw.unlink(missing_ok=True)
                    if out_w.exists() and out_w.stat().st_size > 800:
                        _last_synth_meta.clear()
                        _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "piper_tts", "actual_voice_id": str(s_preset.get("id") or "piper"), "rpd_exhausted": False})
                        return True
                except Exception:
                    pass
        if guests and s_engine == "piper_tts":
            return False
        if s_engine == "gemini_tts":
            g_voice = str(s_preset.get("gemini_voice") or "Kore")
            g_style = str(s_preset.get("gemini_style") or "")
            if _ve.synth_gemini_tts_wav(
                sent_txt,
                out_w,
                voice_name=g_voice,
                style_hint=g_style,
                emotion=norm_emo,
                delivery=delivery,
                accent=s_cfg.get("accent") or voice_accent,
                gender=str(s_preset.get("gender") or ""),
            ):
                _voice_engine_counts["gemini"] = _voice_engine_counts.get("gemini", 0) + 1
                _last_synth_meta.clear()
                _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "gemini_tts", "actual_voice_id": f"gemini:{g_voice}", "rpd_exhausted": False})
                return True
            print(f"[LongForm Gemini TTS WARN] Không tạo được giọng ({g_voice}) -> fallback sang Edge-TTS cùng giới ({s_preset.get('edge_voice')}).", flush=True)
        edge_voice_name = str(s_preset.get("edge_voice") or "vi-VN-HoaiMyNeural")
        if _synth_edge_tts_wav(
            sent_txt,
            out_w,
            edge_voice_name,
            s_edge_rate,
            s_edge_pitch,
            retries=5,
        ):
            edge_consecutive_fails = 0
            _voice_engine_counts["edge"] += 1
            _rpd_now = bool(s_engine == "gemini_tts" and _ve.is_gemini_tts_all_rpd_exhausted())
            if s_engine == "gemini_tts":
                _fallback_counts["gemini_to_edge"] += 1
                if callable(progress_cb) and (_fallback_counts["gemini_to_edge"] == 1 or _fallback_counts["gemini_to_edge"] % 5 == 0):
                    try:
                        progress_cb(
                            done_blocks, max(1, total_blocks),
                            f"⚠️ Gemini hết RPD -> Fallback Edge ({_fallback_counts['gemini_to_edge']} lượt)",
                        )
                    except Exception:
                        pass
            elif s_engine == "vietvoice_tts":
                _fallback_counts["vietvoice_to_edge"] += 1
            elif s_engine == "vieneu_preset":
                _fallback_counts["vieneu_to_edge"] += 1
            _last_synth_meta.clear()
            _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "edge_tts", "actual_voice_id": f"edge:{edge_voice_name}", "rpd_exhausted": _rpd_now})
            return True
        # Never silently fall back to noisy local F5-TTS / Piper when Edge-TTS hiccups — retry clean neutral once
        time.sleep(3.0)
        if _synth_edge_tts_wav(sent_txt, out_w, edge_voice_name, "+0%", "+0Hz", retries=2):
            edge_consecutive_fails = 0
            _voice_engine_counts["edge"] += 1
            _rpd_now = bool(s_engine == "gemini_tts" and _ve.is_gemini_tts_all_rpd_exhausted())
            if s_engine == "gemini_tts":
                _fallback_counts["gemini_to_edge"] += 1
                if callable(progress_cb) and (_fallback_counts["gemini_to_edge"] == 1 or _fallback_counts["gemini_to_edge"] % 5 == 0):
                    try:
                        progress_cb(
                            done_blocks, max(1, total_blocks),
                            f"⚠️ Gemini hết RPD -> Fallback Edge ({_fallback_counts['gemini_to_edge']} lượt)",
                        )
                    except Exception:
                        pass
            elif s_engine == "vietvoice_tts":
                _fallback_counts["vietvoice_to_edge"] += 1
            elif s_engine == "vieneu_preset":
                _fallback_counts["vieneu_to_edge"] += 1
            _last_synth_meta.clear()
            _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "edge_tts", "actual_voice_id": f"edge:{edge_voice_name}", "rpd_exhausted": _rpd_now})
            return True
        if s_engine in ("edge_tts", "gemini_tts", "vietvoice_tts", "vieneu_preset"):
            print(f"[LongForm {s_engine}] Câu thoại tạm lỗi sau retry ({edge_voice_name}) -> KHÔNG tự chuyển sang F5-TTS/Piper.")
            return False
        fb_pair = _ensure_f5_model_and_ref(s_cfg["hybrid_f5_ref"])
        if fb_pair is not None and _run_f5_infer(sent_txt, out_w, fb_pair[0], fb_pair[1], s_f5_speed, seed_val=seed_val):
            _last_synth_meta.clear()
            _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "f5_tts", "actual_voice_id": str(s_preset.get("id") or "f5_fallback"), "rpd_exhausted": False})
            return True
        p_fb = _ensure_piper_for_slot(s_cfg)
        if p_fb is not None:
            try:
                tmp_raw = out_w.with_name(f"{out_w.stem}_pfb.wav")
                with wave.open(str(tmp_raw), "wb") as wf:
                    p_fb[0].synthesize_wav(sent_txt, wf, syn_config=p_fb[1])
                subprocess.run(
                    [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_w)],
                    check=True,
                    timeout=60,
                )
                tmp_raw.unlink(missing_ok=True)
                if out_w.exists() and out_w.stat().st_size > 800:
                    _last_synth_meta.clear()
                    _last_synth_meta.update({"requested_engine": s_engine, "actual_engine": "piper_tts", "actual_voice_id": str(s_preset.get("id") or "piper_fallback"), "rpd_exhausted": False})
                    return True
            except Exception:
                pass
        if slot_idx != 0 and not guests:
            print(f"[LongForm Dual-Voice Fallback] Giọng phụ (slot {slot_idx}) lỗi mọi engine -> fallback về giọng chính (slot 0) để không mất câu thoại & phụ đề.")
            ok_fb0 = _synth_one_sentence(sent_txt, out_w, slot_idx=0, seed_val=seed_val, emotion=emotion, delivery=delivery)
            if ok_fb0 and _last_synth_meta:
                _last_synth_meta["requested_engine"] = s_engine
            return ok_fb0
        return False

    # Pass 1: Synthesize all blocks sentence-by-sentence with 0.85s natural breathing pauses
    edge_consecutive_fails = 0
    edge_circuit_open = False
    chapters_all = list(chapter_script.get("chapters") or [])
    ov_win = plan.get("overview_window")
    tr_win = plan.get("trailer_window")
    extra_teaser_blocks: list[tuple[int, str]] = []
    is_flash_ov = str(plan.get("overview_mode") or "").strip().lower() == "flash_cut"
    if isinstance(ov_win, (list, tuple)) and len(ov_win) == 2 and float(ov_win[1]) > float(ov_win[0]):
        ov_txt = str(chapter_script.get("overview_hook") or "").strip()
        if not ov_txt and is_flash_ov:
            ov_txt = str(chapter_script.get("video_title") or "").strip()
        if ov_txt:
            extra_teaser_blocks.append((0, ov_txt))
    if isinstance(tr_win, (list, tuple)) and len(tr_win) == 2 and float(tr_win[1]) > float(tr_win[0]):
        tr_txt = str(chapter_script.get("trailer_hook") or "").strip()
        if tr_txt:
            extra_teaser_blocks.append((999, tr_txt))

    v3 = plan.get("flexible_audio_version") == 3
    expected_turns = {(index, 1) for index, _ in extra_teaser_blocks}
    expected_turn_speakers: dict[tuple[int, int], str] = {
        (index, 1): "A" for index, _ in extra_teaser_blocks
    }
    if v3:
        seen_chapters = {0, 999}
        for pos, chapter in enumerate(chapters_all, 1):
            idx = int(chapter.get("index", pos))
            if idx in seen_chapters:
                raise ValueError(f"Chỉ số chương thoại trùng hoặc dành riêng cho mở đầu/trailer: {idx}")
            seen_chapters.add(idx)
            for line, block in enumerate(chapter.get("narration_blocks") or [], 1):
                if not isinstance(block, dict) or not str(block.get("text") or "").strip():
                    raise ValueError(f"Chương {idx}, câu {line} thiếu nội dung đọc.")
                expected_turns.add((idx, line))
                expected_turn_speakers[(idx, line)] = str(block.get("speaker") or "A").strip().upper() or "A"

    def _check_voice_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("PIPELINE_CANCELLED: Người dùng đã bấm Dừng ngay.")

    total_blocks = sum(len(ch.get("narration_blocks") or []) for ch in chapters_all) + len(extra_teaser_blocks)
    done_blocks = 0
    voice_started = time.monotonic()
    global_blk_idx = 0
    synthesized_blocks: list[dict[str, Any]] = []
    _fast_vibe = str(pacing_preset or "").strip().lower() == "nonstop" or str(content_vibe or "").strip().lower() in ("pov_comedy", "vlog_genz")
    _energetic_voice_vibe = str(content_vibe or "").strip().lower() in (
        "pov_comedy", "vlog_genz", "couple_debate", "detective_mystery",
        "movie_recap", "food_cafe", "travel_vlog", "creative_internet", "rpg_quest",
    )

    def _resolve_block_slot(ch_pos_i: int, g_blk_idx: int, blk_d: dict[str, Any]) -> int:
        slot_i = _assign_dual_voice_slot(ch_pos_i, g_blk_idx, blk_d, dmode, preset_2 is not None)
        if guests:
            spk_s = str(blk_d.get("speaker") or "").strip().upper()
            allowed_s = "ABCD"[:len(slot_cfgs)]
            if spk_s in ("C", "D") and spk_s in allowed_s:
                slot_i = allowed_s.index(spk_s)
            elif spk_s not in ("A", "B"):
                raise ValueError(f"Lượt thoại có mã người nói không hợp lệ: {spk_s!r}")
        return slot_i

    def _extract_block_meta(ch_idx_i: int, bi_i: int, blk_d: dict[str, Any]) -> dict[str, Any] | None:
        disp_txt = str(blk_d.get("text") or "").strip()
        if not disp_txt:
            return None
        blk_emotion = str(blk_d.get("emotion") or "neutral").strip().lower()
        delivery = str(blk_d.get("delivery") or "normal")
        raw_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", disp_txt) if s.strip()] or [disp_txt]
        sent_meta: list[tuple[str, str, str, list[str]]] = []
        for s_raw in raw_sents:
            s_disp_raw, s_tags = _strip_inline_sfx_tags(s_raw)
            s_disp = _ve.strip_vieneu_emotion_tags(s_disp_raw)
            s_speak = _clean_tts_text(_apply_phonetic_overrides(s_disp, phonetic_pairs))
            s_speak_emo = _apply_phonetic_overrides(s_disp_raw, phonetic_pairs).strip() if _eff_expr_mode == "vieneu" else s_speak
            if not s_speak:
                if s_tags and sent_meta:
                    sent_meta[-1][3].extend(s_tags)
                continue
            sent_meta.append((s_disp, s_speak, s_speak_emo, list(s_tags)))
        if not sent_meta:
            return None
        first_disp = sent_meta[0][0]
        last_disp = sent_meta[-1][0]
        spoken_emotion = blk_emotion
        if blk_emotion == "neutral":
            spoken_emotion = {
                "comeback": "amused", "punchline": "amused",
                "reaction": _resolve_emotion_prosody("neutral", last_disp)[0],
            }.get(blk_d.get("visual_highlight"), blk_emotion)
        block_emotion = _resolve_emotion_prosody(spoken_emotion, disp_txt)[0]
        if spoken_emotion in ("whisper", "throat_clear"):
            block_emotion = spoken_emotion
        # v117.4: Promote inline vocal cues ([cười], [thở dài], [hắng giọng], [thì thầm], [ngạc nhiên]) for Gemini 3.8 speechMetadata.style
        _inline_cue_map = (
            (r"\[(?:cười|cuoi|chuckle|laugh|cười khẽ|cười nhẹ)\]", "amused", True),
            (r"\[(?:thở dài|tho dai|sigh)\]", "sigh", False),
            (r"\[(?:hắng giọng|hang giong|tằng hắng|tang hang|clears? throat)\]", "throat_clear", True),
            (r"\[(?:thì thầm|thi tham|whisper)\]", "whisper", False),
            (r"\[(?:ngạc nhiên|ngac nhien|gasp|há hốc)\]", "surprised", False),
        )
        for _pat, _cue_emo, _skip_serious in _inline_cue_map:
            if _skip_serious and _is_serious_voice_ctx:
                continue
            if re.search(_pat, disp_txt, flags=re.IGNORECASE):
                block_emotion = _cue_emo
                break
        block_delivery = delivery
        if ch_idx_i == 0 or (ch_idx_i == 1 and bi_i == 1):
            if block_delivery == "normal":
                block_delivery = "strong"
            if block_emotion == "neutral":
                block_emotion = "excited"
        if delivery == "normal" and block_emotion in ("chill", "sigh"):
            block_delivery = "soft"
        elif delivery == "normal" and block_emotion == "surprised" and len(first_disp.split()) <= 8:
            block_delivery = "strong"
        elif delivery == "normal" and _energetic_voice_vibe and (
            blk_d.get("visual_highlight") in ("comeback", "punchline") or len(disp_txt.split()) <= 7
        ):
            block_delivery = "fast"
        return {
            "disp_txt": disp_txt,
            "blk_emotion": blk_emotion,
            "spoken_emotion": spoken_emotion,
            "delivery": delivery,
            "block_emotion": block_emotion,
            "block_delivery": block_delivery,
            "sent_meta": sent_meta,
            "blk_speak": " ".join(m[1] for m in sent_meta),
            "blk_speak_emo": " ".join(m[2] for m in sent_meta),
        }

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_p = Path(tmpdir)

        # v118.1 Smart Emotion-Bucketed Gemini TTS Batching:
        # Group by (speaker_slot, emotion_bucket), sanitize internal ellipses, cap 6 turns / 125 words, and bail out early on RPD exhaustion.
        gemini_batch_pcm: dict[tuple[int, int], np.ndarray] = {}
        _has_gemini_slot = any(sc.get("engine") == "gemini_tts" for sc in slot_cfgs)
        if _has_gemini_slot and _ve.get_gemini_tts_config().get("ready"):
            _rpd_warn_sent = False

            def _notify_rpd_exhausted() -> None:
                nonlocal _rpd_warn_sent
                if _rpd_warn_sent:
                    return
                _rpd_warn_sent = True
                print("[LongForm Gemini Batch] Gemini 3.8 hết RPD -> bỏ qua gom lô và chuyển sang Fallback Edge.", flush=True)
                if callable(progress_cb):
                    try:
                        progress_cb(0, max(1, total_blocks), "⚠️ Gemini hết RPD -> chuyển sang Fallback Edge")
                    except Exception as cb_exc:
                        if type(cb_exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(cb_exc):
                            raise

            if _ve.is_gemini_tts_all_rpd_exhausted():
                _notify_rpd_exhausted()
            else:
                _g_cfg = _ve.get_gemini_tts_config()
                _g_model = str(_g_cfg.get("model") or _ve.GEMINI_TTS_DEFAULT_MODEL)
                _by_slot_bucket: dict[tuple[int, str], list[dict[str, Any]]] = {}
                _scan_idx = 0
                for ch_pos, ch in enumerate(chapters_all, start=1):
                    ch_idx = int(ch.get("index") or ch_pos)
                    for bi, blk in enumerate(ch.get("narration_blocks") or [], start=1):
                        use_slot = _resolve_block_slot(ch_pos, _scan_idx, blk)
                        if str(blk.get("text") or "").strip():
                            _scan_idx += 1
                        s_cfg = slot_cfgs[use_slot if 0 <= use_slot < len(slot_cfgs) else 0]
                        if s_cfg.get("engine") != "gemini_tts":
                            continue
                        meta = _extract_block_meta(ch_idx, bi, blk)
                        if meta is None:
                            continue
                        s_preset = s_cfg["preset"]
                        g_voice = str(s_preset.get("gemini_voice") or "Kore")
                        g_style = str(s_preset.get("gemini_style") or "")
                        g_accent = str(s_cfg.get("accent") or voice_accent)
                        g_gender = str(s_preset.get("gender") or "")
                        eff_st = _ve._build_gemini_tts_style(
                            style_hint=g_style,
                            emotion=meta["block_emotion"],
                            delivery=meta["block_delivery"],
                            accent=g_accent,
                            gender=g_gender,
                        )
                        cp = _ve._gemini_tts_cache_path(meta["blk_speak"], g_voice, _g_model, eff_st)
                        if cp.exists() and cp.stat().st_size > 1000:
                            continue
                        bucket = _gemini_batch_emotion_bucket(meta["block_emotion"])
                        if _is_serious_voice_ctx and bucket == "amused":
                            bucket = "chill"
                        _by_slot_bucket.setdefault((use_slot, bucket), []).append({
                            "key": (ch_idx, bi),
                            "text": meta["blk_speak"],
                            "emotion": meta["block_emotion"],
                            "delivery": meta["block_delivery"],
                            "words": len(meta["blk_speak"].split()),
                        })

                _batch_seq = 0
                _rpd_stopped = False
                for (slot_i, bucket), items in _by_slot_bucket.items():
                    if _rpd_stopped or _ve.is_gemini_tts_all_rpd_exhausted():
                        if not _rpd_stopped:
                            _notify_rpd_exhausted()
                            _rpd_stopped = True
                        break
                    chunks: list[list[dict[str, Any]]] = []
                    cur_chunk: list[dict[str, Any]] = []
                    cur_words = 0
                    for it in items:
                        if cur_chunk and (len(cur_chunk) >= 6 or (cur_words + it["words"]) > 125):
                            chunks.append(cur_chunk)
                            cur_chunk = []
                            cur_words = 0
                        cur_chunk.append(it)
                        cur_words += it["words"]
                    if cur_chunk:
                        chunks.append(cur_chunk)

                    s_cfg = slot_cfgs[slot_i]
                    s_preset = s_cfg["preset"]
                    g_voice = str(s_preset.get("gemini_voice") or "Kore")
                    g_style = str(s_preset.get("gemini_style") or "")
                    g_accent = str(s_cfg.get("accent") or voice_accent)
                    g_gender = str(s_preset.get("gender") or "")

                    for ch_items in chunks:
                        if len(ch_items) < 2:
                            continue
                        if _ve.is_gemini_tts_all_rpd_exhausted():
                            _notify_rpd_exhausted()
                            _rpd_stopped = True
                            break
                        _check_voice_cancel()
                        _batch_seq += 1
                        b_wav = tmp_p / f"gbatch_s{slot_i}_{bucket}_{_batch_seq}.wav"
                        clean_texts = [_sanitize_batch_turn_text(x["text"]) for x in ch_items]
                        joined_txt = "\n\n".join(clean_texts)
                        bucket_emo = "" if (bucket == "chill" and all(not x["emotion"] for x in ch_items)) else bucket
                        if _is_serious_voice_ctx and bucket_emo == "amused":
                            bucket_emo = ""
                        b_style = f"{g_style}. Pause 1.0s silently between paragraphs.".strip(". ")
                        if callable(progress_cb):
                            try:
                                progress_cb(
                                    0, max(1, total_blocks),
                                    f"Gemini Batch · {g_voice} [{bucket}] ({len(ch_items)} lượt / 1 API call)",
                                )
                            except Exception as cb_exc:
                                if type(cb_exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(cb_exc):
                                    raise
                        ok_b = _ve.synth_gemini_tts_wav(
                            joined_txt,
                            b_wav,
                            voice_name=g_voice,
                            style_hint=b_style,
                            emotion=bucket_emo,
                            accent=g_accent,
                            gender=g_gender,
                            retries=2,
                            timeout=90.0,
                            extra_pause_sec=float(len(ch_items) - 1) * 1.4,
                        )
                        if not ok_b or not b_wav.exists():
                            continue
                        try:
                            b_pcm, b_sr = sf.read(str(b_wav), dtype="float32")
                            b_pcm_1d = np.asarray(b_pcm, dtype=np.float32).reshape(-1)
                        except Exception:
                            continue
                        slices = _split_batch_pcm_by_silence(b_pcm_1d, int(b_sr), clean_texts)
                        if slices is None or len(slices) != len(ch_items):
                            print(
                                f"[LongForm Gemini Batch WARN] Lô {len(ch_items)} lượt ({g_voice}/{bucket}) không khớp ranh giới sạch -> tự tách đọc từng lượt (Option A).",
                                flush=True,
                            )
                            continue
                        for x, sl in zip(ch_items, slices):
                            gemini_batch_pcm[x["key"]] = sl
                            _ve.write_gemini_tts_cache_pcm(
                                x["text"],
                                g_voice,
                                sl,
                                int(b_sr),
                                style_hint=g_style,
                                emotion=x["emotion"],
                                delivery=x["delivery"],
                                accent=g_accent,
                                gender=g_gender,
                                model=_g_model,
                            )
                        _voice_engine_counts["gemini"] = _voice_engine_counts.get("gemini", 0) + len(ch_items)
                        _ve._record_gemini_tts_event(_g_model, batch_saved=max(0, len(ch_items) - 1))
                        print(
                            f"[LongForm Gemini Batch] Slot {slot_i} ({g_voice}/{bucket}): {len(ch_items)} lượt trong 1 API call (tiết kiệm {len(ch_items) - 1} lượt).",
                            flush=True,
                        )

        for ch_pos, ch in enumerate(chapters_all, start=1):
            _check_voice_cancel()
            ch_idx = int(ch.get("index") or ch_pos)
            for bi, blk in enumerate(ch.get("narration_blocks") or [], start=1):
                _check_voice_cancel()
                done_blocks += 1
                use_slot = _resolve_block_slot(ch_pos, global_blk_idx, blk)
                if callable(progress_cb):
                    try:
                        raw_eng = slot_cfgs[use_slot]["engine"]
                        if raw_eng == "f5_tts":
                            engine = "F5-TTS" if vieneu_unavailable else "VieNeu GPU"
                            if f5_model is not None and vieneu_unavailable:
                                engine = "F5 " + str(getattr(f5_model, "device", "?")).upper()
                        elif raw_eng == "gemini_tts":
                            engine = "Gemini 3.8"
                        elif raw_eng == "edge_tts":
                            engine = "Edge"
                        else:
                            engine = raw_eng
                        fb_tag = f" · ⚠️ Fallback Edge ({_fallback_counts['gemini_to_edge']})" if _fallback_counts["gemini_to_edge"] > 0 else ""
                        eta = ""
                        if done_blocks >= 3:
                            remaining = (time.monotonic() - voice_started) * (total_blocks - done_blocks + 1) / (done_blocks - 1)
                            eta = f" · còn ~{int(remaining)//60}p {int(remaining)%60}s tạo giọng"
                        progress_cb(done_blocks, max(1, total_blocks), f"Chương {ch_idx} · Đoạn {done_blocks}/{max(1, total_blocks)} {engine}{fb_tag}{eta}")
                    except Exception as cb_exc:
                        if type(cb_exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(cb_exc):
                            raise
                        if cancel_event is not None and cancel_event.is_set():
                            raise RuntimeError("PIPELINE_CANCELLED: Người dùng đã bấm Dừng ngay.") from cb_exc
                disp_txt = str(blk.get("text") or "").strip()
                if not disp_txt:
                    continue
                blk_emotion = str(blk.get("emotion") or "neutral").strip().lower()
                delivery = str(blk.get("delivery") or "normal")
                global_blk_idx += 1
                raw_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", disp_txt) if s.strip()] or [disp_txt]
                sent_pcms: list[np.ndarray] = []
                sent_disp: list[str] = []
                sent_tags_list: list[list[str]] = []
                sent_metas: list[dict[str, Any]] = []
                spoken_emotion = blk_emotion

                # v117.1 Option A + B fast path for Gemini TTS: whole-block synthesis (or pre-sliced batch hit)
                if slot_cfgs[use_slot].get("engine") == "gemini_tts":
                    g_meta = _extract_block_meta(ch_idx, bi, blk)
                    if g_meta is not None:
                        spoken_emotion = g_meta["spoken_emotion"]
                        g_emo = g_meta["block_emotion"]
                        g_del = g_meta["block_delivery"]
                        g_speak = g_meta["blk_speak"]
                        g_speak_emo = g_meta["blk_speak_emo"]
                        g_wav = tmp_p / f"ch{ch_idx}_b{bi}_blk.wav"
                        seed_v = 42 + ((ch_idx * 31 + bi * 13) % 900)
                        b_pcm_raw = gemini_batch_pcm.pop((ch_idx, bi), None)
                        p_sr = sr
                        g_ckey = (use_slot, g_emo, g_del, _eff_expr_mode, g_speak)
                        _g_blk_meta: dict[str, Any] = _default_slot_synth_meta(use_slot)
                        if b_pcm_raw is None:
                            b_pcm_raw = sentence_cache.get(g_ckey) if sentence_cache is not None else None
                            if b_pcm_raw is not None:
                                _g_blk_meta = dict(_sentence_meta_cache.get(g_ckey) or _g_blk_meta)
                            else:
                                _last_synth_meta.clear()
                                ok_blk = _synth_one_sentence(
                                    g_speak, g_wav, slot_idx=use_slot, seed_val=seed_v,
                                    emotion=g_emo, delivery=g_del, spoken_emo_txt=g_speak_emo,
                                )
                                _check_voice_cancel()
                                if ok_blk and g_wav.exists():
                                    pcm_r, p_sr_r = sf.read(str(g_wav), dtype="float32")
                                    p_sr = int(p_sr_r)
                                    b_pcm_raw = _trim_pcm_silence(np.asarray(pcm_r, dtype=np.float32).reshape(-1), p_sr)
                                    if _last_synth_meta:
                                        _g_blk_meta = dict(_last_synth_meta)
                        if b_pcm_raw is not None and len(b_pcm_raw) >= 300:
                            pcm_1d = np.asarray(b_pcm_raw, dtype=np.float32).reshape(-1)
                            _spk_pers_cur = str(slot_cfgs[use_slot].get("personality") or blk.get("personality") or "").lower()
                            _is_deadpan_spk = any(kw in _spk_pers_cur for kw in ("mặt lạnh", "deadpan", "điềm tĩnh"))
                            _has_breath_tag = bool(re.search(r"\[(?:cười|cuoi|thở\s+dài|tho\s+dai|thì\s+thầm|thi\s+tham|chuckle|sigh|whisper)\]", str(blk.get("text") or ""), re.IGNORECASE))
                            _is_expressive_breath = (g_emo in ("sigh", "whisper", "dramatic", "chill")) or _has_breath_tag
                            if _is_expressive_breath and g_del != "fast":
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=3.85, max_wps=5.05, target_wps=4.45, max_factor=1.12,
                                )
                            elif _is_deadpan_spk and g_del != "fast":
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=4.35, max_wps=5.15, target_wps=4.75, max_factor=1.18,
                                )
                            elif g_del == "fast":
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=5.45, max_wps=6.40, target_wps=5.85, max_factor=1.34,
                                )
                            elif g_del == "strong":
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=5.15, max_wps=6.10, target_wps=5.50, max_factor=1.28,
                                )
                            elif g_del == "soft":
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=3.95, max_wps=4.85, target_wps=4.40, max_factor=1.15,
                                )
                            elif _fast_vibe or _energetic_voice_vibe:
                                pcm_1d = _normalize_sentence_tempo_pcm(
                                    pcm_1d, p_sr, g_speak,
                                    min_wps=5.10, max_wps=6.05, target_wps=5.45, max_factor=1.28,
                                )
                            else:
                                pcm_1d = _normalize_sentence_tempo_pcm(pcm_1d, p_sr, g_speak, target_wps=4.60)
                            if _should_apply_emotion_prosody(slot_cfgs[use_slot]["engine"], _eff_expr_mode):
                                pcm_1d = _apply_emotion_prosody_pcm(pcm_1d, p_sr, g_emo, is_deadpan=_is_deadpan_spk)
                            _cfx_blk = str(blk.get("camera_fx") or "").strip().lower()
                            if delivery == "strong" or _cfx_blk == "punch_zoom":
                                pcm_1d = (np.tanh(pcm_1d.astype(np.float32) * 1.16) * 0.95).astype(np.float32)
                            elif delivery == "soft":
                                pcm_1d = (pcm_1d.astype(np.float32) * 0.86).astype(np.float32)
                            if preset_2 is not None:
                                pcm_1d = _match_voice_rms(pcm_1d)
                            if sentence_cache is not None:
                                sentence_cache[g_ckey] = pcm_1d
                                _sentence_meta_cache[g_ckey] = dict(_g_blk_meta)
                            blk_dur = len(pcm_1d) / float(sr)
                            s_meta = g_meta["sent_meta"]
                            ch_lens = [max(1, len(re.sub(r"\s+", "", m[1]))) for m in s_meta]
                            ch_tot = float(sum(ch_lens))
                            g_sent_offsets: list[tuple[float, float, str]] = []
                            g_sent_sfx: list[list[str]] = []
                            cur_o = 0.0
                            for idx_m, (m_item, m_len) in enumerate(zip(s_meta, ch_lens)):
                                m_dur = (blk_dur - cur_o) if idx_m == len(s_meta) - 1 else (blk_dur * m_len / ch_tot)
                                g_sent_offsets.append((cur_o, cur_o + m_dur, m_item[0]))
                                g_sent_sfx.append(list(m_item[3]))
                                cur_o += m_dur
                            synthesized_blocks.append(
                                {
                                    "chapter_index": ch_idx,
                                    "line": bi,
                                    "voice_slot": use_slot,
                                    "emotion": str(g_emo or "neutral"),
                                    "delivery": str(g_del or delivery or "normal"),
                                    "raw_text": disp_txt,
                                    "inline_tags": re.findall(r"\[[^\]]+\]", disp_txt),
                                    "offset_ratio": float(blk.get("offset_ratio") if blk.get("offset_ratio") is not None else 0.14),
                                    "anchor_sec": blk.get("anchor_sec"),
                                    "visual_highlight": blk.get("visual_highlight"),
                                    "sticker_id": blk.get("sticker_id") or "",
                                    "sticker_motion": blk.get("sticker_motion") or "",
                                    "comic_burst": blk.get("comic_burst") or "",
                                    "pop_text": blk.get("pop_text") or "",
                                    "sfx_mood": str(blk.get("sfx_mood") or "").strip().lower(),
                                    "mood_meter": blk.get("mood_meter") if isinstance(blk.get("mood_meter"), dict) else None,
                                    "camera_fx": str(blk.get("camera_fx") or "").strip().lower(),
                                    "overlay_card": blk.get("overlay_card") if isinstance(blk.get("overlay_card"), dict) else None,
                                    "word_count": len(_strip_inline_sfx_tags(disp_txt)[0].split()),
                                    "coverage_fill": bool(blk.get("coverage_fill")),
                                    "coverage_window": blk.get("coverage_window"),
                                    "pcm": pcm_1d,
                                    "duration": blk_dur,
                                    "sent_offsets": g_sent_offsets,
                                    "sent_sfx": g_sent_sfx,
                                    "synth_meta": dict(_g_blk_meta),
                                }
                            )
                            continue
                    continue

                for si, s_raw in enumerate(raw_sents, start=1):
                    _check_voice_cancel()
                    s_disp_raw, s_tags = _strip_inline_sfx_tags(s_raw)
                    s_disp = _ve.strip_vieneu_emotion_tags(s_disp_raw)
                    s_speak = _clean_tts_text(_apply_phonetic_overrides(s_disp, phonetic_pairs))
                    _slot_eng = slot_cfgs[use_slot if 0 <= use_slot < len(slot_cfgs) else 0]["engine"]
                    _slot_uses_emo_tags = (_slot_eng in ("vieneu_preset", "gemini_tts")) or (_eff_expr_mode == "vieneu" and _slot_eng == "f5_tts")
                    s_speak_emo = _apply_phonetic_overrides(s_disp_raw, phonetic_pairs).strip() if _slot_uses_emo_tags else s_speak
                    if not s_speak:
                        if s_tags and sent_tags_list:
                            sent_tags_list[-1].extend(s_tags)
                        continue
                    s_wav = tmp_p / f"ch{ch_idx}_b{bi}_s{si}.wav"
                    seed_v = 42 + ((ch_idx * 31 + bi * 13 + si * 7) % 900)
                    spoken_emotion = blk_emotion
                    if blk_emotion == "neutral" and si == len(raw_sents):
                        spoken_emotion = {
                            "comeback": "amused", "punchline": "amused",
                            "reaction": _resolve_emotion_prosody("neutral", s_disp)[0],
                        }.get(blk.get("visual_highlight"), blk_emotion)
                    sentence_emotion = _resolve_emotion_prosody(spoken_emotion, s_disp)[0]
                    if spoken_emotion in ("whisper", "throat_clear"):
                        sentence_emotion = spoken_emotion
                    # Promote inline vocal cue tags into sentence_emotion BEFORE stripping for Gemini/TTS
                    for _s_pat, _s_emo, _s_skip in (
                        (r"\[(?:cười|cuoi|chuckle|laugh|cười\s+khẽ|cười\s+nhẹ)\]", "amused", True),
                        (r"\[(?:thở\s+dài|tho\s+dai|sigh)\]", "sigh", False),
                        (r"\[(?:hắng\s+giọng|hang\s+giong|tằng\s+hắng|tang\s+hang|clears?\s+throat)\]", "throat_clear", True),
                        (r"\[(?:thì\s+thầm|thi\s+tham|whisper(?:ing)?)\]", "whisper", False),
                        (r"\[(?:ngạc\s+nhiên|ngac\s+nhien|gasp|há\s+hốc|surprised)\]", "surprised", False),
                    ):
                        if _s_skip and _is_serious_voice_ctx:
                            continue
                        if re.search(_s_pat, s_disp_raw, flags=re.IGNORECASE):
                            sentence_emotion = _s_emo
                            break
                    _energetic_voice_vibe = str(content_vibe or "").strip().lower() in (
                        "pov_comedy", "vlog_genz", "couple_debate", "detective_mystery",
                        "movie_recap", "food_cafe", "travel_vlog", "creative_internet", "rpg_quest",
                    )
                    sentence_delivery = delivery
                    _calm_hook_vibe = _is_serious_voice_ctx or str(content_vibe or "").strip().lower() in (
                        "cinematic_deep", "retro_nostalgia", "docu_natgeo",
                        "couple_podcast", "daily_story", "outdoor_picnic",
                    )
                    # v95: Hook-First vocal energy on opening hook (Ch0) & first story line (Ch1 Line 1) for energetic vibes
                    if (not _calm_hook_vibe) and (ch_idx == 0 or (ch_idx == 1 and bi == 1)):
                        if sentence_delivery == "normal":
                            sentence_delivery = "strong"
                        if sentence_emotion == "neutral":
                            sentence_emotion = "excited"
                    if delivery == "normal" and sentence_emotion in ("chill", "sigh"):
                        sentence_delivery = "soft"
                    elif delivery == "normal" and sentence_emotion == "surprised" and len(s_disp.split()) <= 8:
                        sentence_delivery = "strong"
                    elif delivery == "normal" and _energetic_voice_vibe and (
                        blk.get("visual_highlight") in ("comeback", "punchline") or len(s_disp.split()) <= 7
                    ):
                        sentence_delivery = "fast"
                    if _slot_uses_emo_tags and _slot_eng in ("vieneu_preset", "f5_tts"):
                        s_speak_emo = re.sub(r"\[(?:hắng\s+giọng|hang\s+giong|tằng\s+hắng|tang\s+hang|thì\s+thầm|thi\s+tham|ngạc\s+nhiên|ngac\s+nhien|whisper(?:ing)?|surprised|gasp)\]", "", s_speak_emo, flags=re.IGNORECASE).strip()
                        if _is_serious_voice_ctx:
                            s_speak_emo = re.sub(r"\[(?:cười|cuoi|chuckle)\]", "", s_speak_emo, flags=re.IGNORECASE).strip()
                        if _ve.VIENEU_EMOTION_TAG_RE.search(s_speak_emo):
                            _vieneu_auto_tag_countdown = 3
                        elif _vieneu_auto_tag_countdown > 0:
                            _vieneu_auto_tag_countdown -= 1
                    cache_key = (use_slot, sentence_emotion, sentence_delivery, _eff_expr_mode, _slot_eng, s_speak_emo if _slot_uses_emo_tags else s_speak)
                    pcm_1d = sentence_cache.get(cache_key) if sentence_cache is not None else None
                    cur_sent_meta: dict[str, Any]
                    if pcm_1d is not None:
                        cur_sent_meta = dict(_sentence_meta_cache.get(cache_key) or _default_slot_synth_meta(use_slot))
                    else:
                        _last_synth_meta.clear()
                        ok_s = _synth_one_sentence(
                            s_speak, s_wav, slot_idx=use_slot, seed_val=seed_v,
                            emotion=sentence_emotion, delivery=sentence_delivery,
                            spoken_emo_txt=s_speak_emo,
                        )
                        _check_voice_cancel()
                        if not ok_s:
                            continue
                        cur_sent_meta = dict(_last_synth_meta) if _last_synth_meta else _default_slot_synth_meta(use_slot)
                        pcm, p_sr = sf.read(str(s_wav), dtype="float32")
                        pcm_1d = _trim_pcm_silence(np.asarray(pcm, dtype=np.float32).reshape(-1), int(p_sr))
                        if len(pcm_1d) >= 300:
                            _spk_pers_cur = str(slot_cfgs[use_slot].get("personality") or blk.get("personality") or "").lower()
                            _is_deadpan_spk = any(kw in _spk_pers_cur for kw in ("mặt lạnh", "deadpan", "điềm tĩnh"))
                            _has_breath_tag_s = bool(re.search(r"\[(?:cười|cuoi|thở\s+dài|tho\s+dai|thì\s+thầm|thi\s+tham|chuckle|sigh|whisper)\]", str(s_raw or ""), re.IGNORECASE))
                            _is_expressive_breath_s = (sentence_emotion in ("sigh", "whisper", "dramatic", "chill")) or _has_breath_tag_s
                            if len(slot_cfgs) > 1 or slot_cfgs[use_slot]["engine"] == "f5_tts" or sentence_delivery in ("fast", "strong", "soft") or _is_expressive_breath_s:
                                if _is_expressive_breath_s and sentence_delivery != "fast":
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=3.85, max_wps=5.05, target_wps=4.45, max_factor=1.12,
                                    )
                                elif _is_deadpan_spk and sentence_delivery != "fast":
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=4.35, max_wps=5.15, target_wps=4.75, max_factor=1.18,
                                    )
                                elif sentence_delivery == "fast":
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=5.45, max_wps=6.40, target_wps=5.85, max_factor=1.34,
                                    )
                                elif sentence_delivery == "strong":
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=5.15, max_wps=6.10, target_wps=5.50, max_factor=1.28,
                                    )
                                elif sentence_delivery == "soft":
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=3.95, max_wps=4.85, target_wps=4.40, max_factor=1.15,
                                    )
                                elif _fast_vibe or _energetic_voice_vibe:
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        min_wps=5.10, max_wps=6.05, target_wps=5.45, max_factor=1.28,
                                    )
                                else:
                                    pcm_1d = _normalize_sentence_tempo_pcm(
                                        pcm_1d, int(p_sr), s_speak,
                                        target_wps=4.60,
                                    )
                            if _should_apply_emotion_prosody(slot_cfgs[use_slot]["engine"], _eff_expr_mode):
                                pcm_1d = _apply_emotion_prosody_pcm(
                                    pcm_1d, int(p_sr), sentence_emotion, is_deadpan=_is_deadpan_spk,
                                )
                            _cfx_blk = str(blk.get("camera_fx") or "").strip().lower()
                            if delivery == "strong" or _cfx_blk == "punch_zoom":
                                pcm_1d = (np.tanh(pcm_1d.astype(np.float32) * 1.16) * 0.95).astype(np.float32)
                            elif delivery == "soft":
                                pcm_1d = (pcm_1d.astype(np.float32) * 0.86).astype(np.float32)
                            if preset_2 is not None or slot_cfgs[use_slot]["engine"] == "f5_tts":
                                pcm_1d = _match_voice_rms(pcm_1d)
                            if sentence_cache is not None:
                                sentence_cache[cache_key] = pcm_1d
                                _sentence_meta_cache[cache_key] = dict(cur_sent_meta)
                    if len(pcm_1d) >= 300:
                        sent_pcms.append(pcm_1d)
                        sent_disp.append(s_disp)
                        sent_tags_list.append(s_tags)
                        sent_metas.append(cur_sent_meta)
                if not sent_pcms:
                    continue

                joined_parts: list[np.ndarray] = []
                sent_offsets: list[tuple[float, float, str]] = []
                sent_sfx: list[list[str]] = []
                cur_offset = 0.0
                for idx_s, (spcm, sdisp, stags) in enumerate(zip(sent_pcms, sent_disp, sent_tags_list)):
                    if idx_s > 0:
                        previous_sentence = sent_disp[idx_s - 1].rstrip()
                        pause_sec = sentence_pause_sec
                        if previous_sentence.endswith(("…", "...")):
                            pause_sec += .12
                        elif previous_sentence.endswith("?") and len(previous_sentence.split()) <= 8:
                            pause_sec = max(.15, pause_sec * .85)
                        if delivery == "fast":
                            pause_sec = min(pause_sec, 0.12)
                        elif delivery == "soft":
                            pause_sec = pause_sec + 0.08
                        pause_samples = int(round(pause_sec * sr))
                        joined_parts.append(np.zeros(pause_samples, dtype=np.float32))
                        cur_offset += pause_samples / float(sr)
                    sdur = len(spcm) / float(sr)
                    joined_parts.append(spcm)
                    sent_offsets.append((cur_offset, cur_offset + sdur, sdisp))
                    sent_sfx.append(list(stags))
                    cur_offset += sdur

                blk_pcm = np.concatenate(joined_parts)
                _blk_s_meta = _merge_block_synth_meta(sent_metas, use_slot)
                _ps_meta = _extract_block_meta(ch_idx, bi, blk)
                _ps_emo = str(_ps_meta["block_emotion"]) if _ps_meta else _resolve_emotion_prosody(spoken_emotion, disp_txt)[0]
                _ps_del = str(_ps_meta["block_delivery"]) if _ps_meta else str(delivery or "normal")
                synthesized_blocks.append(
                    {
                        "chapter_index": ch_idx,
                        "line": bi,
                        "voice_slot": use_slot,
                        "emotion": _ps_emo,
                        "delivery": _ps_del,
                        "raw_text": disp_txt,
                        "inline_tags": re.findall(r"\[[^\]]+\]", disp_txt),
                        "offset_ratio": float(blk.get("offset_ratio") if blk.get("offset_ratio") is not None else 0.14),
                        "anchor_sec": blk.get("anchor_sec"),
                        "visual_highlight": blk.get("visual_highlight"),
                        "sticker_id": blk.get("sticker_id") or "",
                        "sticker_motion": blk.get("sticker_motion") or "",
                        "comic_burst": blk.get("comic_burst") or "",
                        "pop_text": blk.get("pop_text") or "",
                        "sfx_mood": str(blk.get("sfx_mood") or "").strip().lower(),
                        "mood_meter": blk.get("mood_meter") if isinstance(blk.get("mood_meter"), dict) else None,
                        "camera_fx": str(blk.get("camera_fx") or "").strip().lower(),
                        "overlay_card": blk.get("overlay_card") if isinstance(blk.get("overlay_card"), dict) else None,
                        "word_count": len(_strip_inline_sfx_tags(disp_txt)[0].split()),
                        "coverage_fill": bool(blk.get("coverage_fill")),
                        "coverage_window": blk.get("coverage_window"),
                        "pcm": blk_pcm,
                        "duration": len(blk_pcm) / float(sr),
                        "sent_offsets": sent_offsets,
                        "sent_sfx": sent_sfx,
                        "synth_meta": _blk_s_meta,
                    }
                )

        for t_ch_idx, t_txt in extra_teaser_blocks:
            done_blocks += 1
            if callable(progress_cb):
                try:
                    lbl = "Overview mở đầu" if t_ch_idx == 0 else "Trailer cuối clip"
                    progress_cb(done_blocks, max(1, total_blocks), f"{lbl} · {done_blocks}/{max(1, total_blocks)}")
                except Exception:
                    pass
            t_disp_raw, t_tags = _strip_inline_sfx_tags(t_txt)
            t_disp = _ve.strip_vieneu_emotion_tags(t_disp_raw)
            t_speak = _clean_tts_text(_apply_phonetic_overrides(t_disp, phonetic_pairs))
            _t0_eng = slot_cfgs[0]["engine"]
            _t0_uses_emo_tags = (_t0_eng in ("vieneu_preset", "gemini_tts")) or (_eff_expr_mode == "vieneu" and _t0_eng == "f5_tts")
            t_speak_emo = _apply_phonetic_overrides(t_disp_raw, phonetic_pairs).strip() if _t0_uses_emo_tags else t_speak
            if not t_speak:
                continue
            t_wav = tmp_p / f"teaser_{t_ch_idx}.wav"
            _last_synth_meta.clear()
            if not _synth_one_sentence(t_speak, t_wav, slot_idx=0, seed_val=42 + t_ch_idx, spoken_emo_txt=t_speak_emo):
                continue
            _teaser_s_meta = dict(_last_synth_meta) if _last_synth_meta else _default_slot_synth_meta(0)
            pcm, p_sr = sf.read(str(t_wav), dtype="float32")
            pcm_1d = _trim_pcm_silence(np.asarray(pcm, dtype=np.float32).reshape(-1), int(p_sr))
            if len(pcm_1d) >= 300:
                if t_ch_idx == 0:
                    pcm_1d = _normalize_sentence_tempo_pcm(
                        pcm_1d, int(p_sr), t_disp,
                        target_wps=(5.25 if _fast_vibe else 4.55),
                        min_wps=(4.85 if _fast_vibe else 4.0),
                        max_wps=(5.80 if _fast_vibe else 5.20),
                        max_factor=(1.28 if _fast_vibe else 1.18),
                    )
                    # Bulletproof fit inside overview_window so 00:00 hook is never dropped
                    _ov_win_dur = float(ov_win[1]) - float(ov_win[0]) if isinstance(ov_win, (list, tuple)) and len(ov_win) == 2 else 3.6
                    _ov_budget = max(1.5, _ov_win_dur - 0.20)
                    _cur_ov_dur = len(pcm_1d) / float(p_sr)
                    if _cur_ov_dur > _ov_budget:
                        _fit_f = min(1.35, _cur_ov_dur / _ov_budget)
                        _fit_wps = len(str(t_disp).split()) / max(0.5, _ov_budget)
                        pcm_1d = _normalize_sentence_tempo_pcm(
                            pcm_1d, int(p_sr), t_disp,
                            min_wps=99.0, max_wps=0.0,
                            target_wps=max(5.5, _fit_wps),
                            max_factor=_fit_f,
                        )
                if preset_2 is not None or slot_cfgs[0]["engine"] == "f5_tts":
                    pcm_1d = _match_voice_rms(pcm_1d)
                tdur = len(pcm_1d) / float(sr)
                synthesized_blocks.append(
                    {
                        "chapter_index": t_ch_idx,
                        "line": 1,
                        "voice_slot": 0,
                        "emotion": "neutral",
                        "delivery": "normal",
                        "raw_text": str(t_txt or "").strip(),
                        "inline_tags": re.findall(r"\[[^\]]+\]", str(t_txt or "")),
                        "offset_ratio": 0.05,
                        "pcm": pcm_1d,
                        "duration": tdur,
                        "sent_offsets": [(0.0, tdur, t_disp)],
                        "sent_sfx": [list(t_tags)],
                        "synth_meta": _teaser_s_meta,
                    }
                )

    if vietvoice_used:
        try:
            _ve.release_cached_vietvoice_model()
            vietvoice_used = False
        except Exception:
            pass
    if vieneu_model is not None:
        try:
            _ve.release_cached_vieneu_model()
            vieneu_model = None
        except Exception:
            pass
    if f5_model is not None:
        try:
            _ve.release_f5_if_needed(f5_model)
            f5_model = None
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
    if f5_tmp_dir_obj is not None:
        try:
            f5_tmp_dir_obj.cleanup()
        except Exception:
            pass

    # Pass 2: Chapter-Locked Placement — keep each chapter's narration inside [start_sec .. end_sec]
    vp_prof = get_vibe_editing_profile(content_vibe, pacing_preset=pacing_preset)
    tight_mode = bool(vp_prof.get("tight_pacing"))
    main_win = plan.get("main_window") or [0.0, total_dur]
    main_st = float(main_win[0])
    main_en = float(main_win[1])
    main_dur = max(1.0, main_en - main_st)
    safe_start = main_st + ((2.3 if tight_mode else 4.8) if main_dur >= 20.0 else 0.3)
    safe_end = max(safe_start + 3.0, main_en - ((3.5 if tight_mode else 6.5) if main_dur >= 20.0 else 0.4))

    chapters_plan = plan.get("chapters") or []
    chap_windows: dict[int, tuple[float, float]] = {}
    if isinstance(ov_win, (list, tuple)) and len(ov_win) == 2 and float(ov_win[1]) > float(ov_win[0]):
        chap_windows[0] = (float(ov_win[0]) + 0.18, max(float(ov_win[0]) + 0.8, float(ov_win[1]) - 0.15))
    if isinstance(tr_win, (list, tuple)) and len(tr_win) == 2 and float(tr_win[1]) > float(tr_win[0]):
        chap_windows[999] = (float(tr_win[0]) + 0.25, max(float(tr_win[0]) + 0.9, float(tr_win[1]) - 0.15))
    chap_windows.update(narration_windows(chapters_plan, main_win, tight_mode))

    blocks_by_chap: dict[int, list[dict[str, Any]]] = {}
    for b_info in synthesized_blocks:
        blocks_by_chap.setdefault(int(b_info["chapter_index"]), []).append(b_info)

    placed_blocks = 0
    placed_sentences: list[tuple[float, float, str]] = []
    speaker_windows: list[list[Any]] = []
    director_cues: list[dict[str, Any]] = []
    sfx_events = _overview_sfx(ov_win, plan.get("segments") or [], is_flash_ov, content_vibe)
    chaps_with_inline_sfx: set[int] = set()
    punchlines = {}
    dialogue_reactions = {}
    chap_sent_windows: dict[int, list[tuple[float, float]]] = {}
    measured_original_speech = list(original_speech_windows(plan, keep_original_speech_for_coverage))
    for _gm_v in (plan.get("golden_moments") or []):
        if isinstance(_gm_v, dict):
            _ga = max(0.0, float(_gm_v.get("tl_start") or 0.0) - 0.15)
            _gb = float(_gm_v.get("tl_end") or _ga) + 0.15
            if _gb > _ga + 0.2:
                measured_original_speech.append((_ga, _gb))
    speech_tl_windows = sorted(measured_original_speech)
    missing_turns = []
    missing_turn_reasons: list[dict[str, Any]] = []
    if v3:
        synthesized = {(b["chapter_index"], b["line"]) for b in synthesized_blocks}
        for key in sorted(expected_turns - synthesized):
            missing_turns.append(list(key))
            missing_turn_reasons.append({
                "chapter": int(key[0]),
                "line": int(key[1]),
                "speaker": expected_turn_speakers.get(key, "A"),
                "reason": "tts_failed",
            })

    visual_report = chapter_script.get("narration_alignment") or {}
    visual_matches: dict[int, dict[int, dict[str, Any]]] = {}
    for match in visual_report.get("matches", []):
        visual_matches.setdefault(match["chapter"], {})[match["line"]] = match
    visual_holds = []
    timing_notes = list(visual_report.get("review", []))
    moved_turns = 0
    _story_ch_keys = [k for k in blocks_by_chap.keys() if k not in (0, 999)]
    _max_story_ch = max(_story_ch_keys) if _story_ch_keys else -1
    for ch_idx in sorted(blocks_by_chap.keys()):
        all_blocks = blocks_by_chap[ch_idx]
        ch_blocks = [block for block in all_blocks if not block.get("coverage_window")]
        win_st, win_en = chap_windows.get(ch_idx, (safe_start, safe_end))
        ch_span = max(1.0, win_en - win_st)
        ch_speech = sum(float(b["duration"]) for b in ch_blocks)
        n_c = len(ch_blocks)
        # Keep a complete teaser inside one unprotected window, even for short trailers.
        if v3 and ch_idx in (0, 999):
            ch_span = max((right-left for left, right in free_windows(
                measured_original_speech, win_st, win_en)), default=0)
        if ch_speech > ch_span > 0:
            max_fit_cap = 1.22 if ch_idx == 999 else 1.15
            fit_ratio = min(max_fit_cap, (ch_speech + 0.18 * max(0, n_c - 1) + (0.15 if ch_idx == 999 else 0.0)) / ch_span)
            if fit_ratio > 1.02:
                for b_info in ch_blocks:
                    new_pcm, scale_t = _atempo_pcm_24k(b_info["pcm"], sr, fit_ratio, ffmpeg_bin)
                    if scale_t < 0.995:
                        b_info["pcm"] = new_pcm
                        b_info["duration"] = len(new_pcm) / float(sr)
                        b_info["sent_offsets"] = [
                            (st_o * scale_t, en_o * scale_t, disp_o)
                            for st_o, en_o, disp_o in (b_info.get("sent_offsets") or [])
                        ]
        lead_gap, gap_after_each = _compute_chapter_pacing(win_st, win_en, ch_blocks, vp_prof)
        min_gap = 0.13 if tight_mode else max(0.35, min(0.85, gap_after_each * 0.45))
        block_durs = [float(x["duration"]) for x in ch_blocks]

        def _build_ch_baseline(_gap_scale: float = 1.0) -> list[tuple[int, float, float]]:
            _out_base: list[tuple[int, float, float]] = []
            _cur_t = win_st + (lead_gap * _gap_scale)
            _eff_min_gap = max(0.08, min_gap * _gap_scale) if _gap_scale < 1.0 else min_gap
            _prev_slot: int | None = None
            for b_idx_c, b_info in enumerate(ch_blocks):
                b_pcm = b_info["pcm"]
                cur_slot_c = int(b_info.get("voice_slot") or 0)
                prev_slot_before = _prev_slot
                _prev_slot = cur_slot_c
                if n_c >= 2:
                    is_clustered_reply = (
                        dmode in ("dialogue", "ai_auto")
                        and (b_idx_c % 2 == 1)
                        and not b_info.get("coverage_fill")
                        and (prev_slot_before is not None)
                        and (cur_slot_c != prev_slot_before)
                        and not (n_c == 2 and ch_span >= 35.0)
                    )
                    rem_speech = sum(block_durs[b_idx_c:])
                    rem_gaps = max(0.08, 0.14 * _gap_scale) * max(0, n_c - 1 - b_idx_c)
                    latest_start = max(win_st, win_en - rem_speech - rem_gaps)
                    if is_clustered_reply:
                        beat = (0.14 if b_info.get("visual_highlight") == "punchline" else 0.0) * _gap_scale
                        desired_t = min(latest_start, _cur_t + beat)
                    else:
                        raw_anchor = b_info.get("anchor_sec")
                        has_visual_anchor = (
                            raw_anchor is not None
                            and (win_st - 1.0) <= float(raw_anchor) <= (win_en - 0.8)
                        )
                        if has_visual_anchor and _gap_scale >= 1.0:
                            anchor_t = max(win_st, float(raw_anchor) + 0.20)
                        else:
                            if dmode in ("dialogue", "ai_auto"):
                                n_pairs = max(1, (n_c + 1) // 2)
                                even_ratio = 0.05 + (float(b_idx_c // 2) / float(n_pairs)) * 0.80
                            else:
                                even_ratio = float(b_idx_c) / float(n_c)
                            raw_off = b_info.get("offset_ratio")
                            if raw_off is not None and 0.0 <= float(raw_off) <= 0.92 and _gap_scale >= 1.0:
                                target_ratio = max(
                                    max(0.0, even_ratio - 0.22),
                                    min(min(0.88, even_ratio + 0.22), 0.20 * even_ratio + 0.80 * float(raw_off)),
                                )
                            else:
                                target_ratio = even_ratio
                            anchor_t = win_st + target_ratio * ch_span
                            if b_idx_c == 0 and ch_idx not in (0, 999):
                                _first_cap = 0.15 if _gap_scale < 1.0 else (0.45 if pacing_preset == "nonstop" else min(1.8, 0.08 * ch_span))
                                anchor_t = min(anchor_t, win_st + _first_cap)
                        desired_t = min(latest_start, max(win_st, anchor_t))
                    _cur_t = max(_cur_t, desired_t)
                    if speech_tl_windows and ch_idx not in (0, 999):
                        max_nudge_span = 1.8 if is_clustered_reply else (2.6 if tight_mode else 4.5)
                        base_cursor = _cur_t
                        for sp_st, sp_en in speech_tl_windows:
                            if sp_st - 0.18 <= _cur_t < sp_en - 0.25:
                                nudge_t = sp_en + 0.15
                                if nudge_t <= latest_start and (nudge_t - base_cursor) <= max_nudge_span:
                                    _cur_t = nudge_t
                                else:
                                    break
                if _cur_t + 0.8 >= win_en:
                    break
                max_samples_in_win = max(0, int(round((win_en - _cur_t) * sr)))
                st_idx = int(round(_cur_t * sr))
                en_idx = min(len(master_samples), st_idx + len(b_pcm), st_idx + max_samples_in_win)
                copy_len = en_idx - st_idx
                if copy_len <= 0:
                    break
                _out_base.append((int(b_info.get("line") or 0), _cur_t, copy_len / float(sr)))
                _, _, _, _, _emo_turn_gap = _resolve_emotion_prosody(str(b_info.get("emotion") or "neutral"))
                _turn_gap_tail = _emo_turn_gap if dmode in ("dialogue", "ai_auto") else max(0.40, _emo_turn_gap)
                if pacing_preset == "nonstop":
                    _turn_gap_tail = min(_turn_gap_tail, 0.25)
                if _gap_scale < 1.0:
                    _turn_gap_tail = max(0.06, _turn_gap_tail * _gap_scale)
                _next_blk = ch_blocks[b_idx_c + 1] if (b_idx_c + 1 < len(ch_blocks)) else None
                _diff_spk = _next_blk is not None and int(_next_blk.get("voice_slot") or 0) != cur_slot_c
                _next_words = len(str((_next_blk or {}).get("text") or "").split())
                _cur_dur_s = copy_len / float(sr)
                if allow_ai_overlap and dmode in ("dialogue", "ai_auto") and _diff_spk and 1 <= _next_words <= 3 and _cur_dur_s >= 1.2:
                    _cur_t += max(0.25, _cur_dur_s - 0.20)
                else:
                    _cur_t += _cur_dur_s + max(_eff_min_gap, _turn_gap_tail if _diff_spk else _eff_min_gap)
            return _out_base

        baseline = _build_ch_baseline(1.0)
        fill_lines = {int(block.get("line") or 0) for block in all_blocks if block.get("coverage_window")}
        chapter_matches = visual_matches.get(ch_idx, {})
        if plan.get("flexible_audio_version") == 3 or (
                (pacing_preset in ("turbo", "nonstop") or plan.get("flexible_audio_version") == 2) and ch_idx not in (0, 999)):
            placements, moved, rejected = schedule_dense(
                ch_blocks, baseline, chapter_matches, win_st, win_en, measured_original_speech, prefer_visual=v3)
        else:
            placements, moved, rejected = place_visually_anchored_turns(
                baseline, {line: match for line, match in chapter_matches.items() if line not in fill_lines},
                win_st, win_en, measured_original_speech,
            )
        # v119.3: Compact inter-turn gaps across ALL story chapters when turns overflow timing_conflict
        _use_dense_sched = plan.get("flexible_audio_version") == 3 or (
            (pacing_preset in ("turbo", "nonstop") or plan.get("flexible_audio_version") == 2) and ch_idx not in (0, 999)
        )
        if ch_idx not in (0, 999) and (rejected or len(baseline) < len(ch_blocks)) and ch_blocks:
            _scales = (0.62, 0.35) if _use_dense_sched else (0.62,)
            for _gs in _scales:
                _base_cmp = _build_ch_baseline(_gs)
                if _use_dense_sched:
                    _pl_try, _mv_try, _rj_try = schedule_dense(
                        ch_blocks, _base_cmp, chapter_matches, win_st, win_en, measured_original_speech, prefer_visual=v3)
                else:
                    _pl_try, _mv_try, _rj_try = place_visually_anchored_turns(
                        _base_cmp, {line: match for line, match in chapter_matches.items() if line not in fill_lines},
                        win_st, win_en, measured_original_speech,
                    )
                if len(_pl_try) > len(placements):
                    placements, moved, rejected = _pl_try, _mv_try, _rj_try
                if not rejected and len(placements) >= len(ch_blocks):
                    break
        by_line = {int(block.get("line") or 0): block for block in all_blocks}
        occupied = [*speech_tl_windows, *((at, at + length) for _, at, length in placements)]
        for block in all_blocks:
            window = block.get("coverage_window")
            if not isinstance(window, (list, tuple)) or len(window) != 2:
                continue
            left, right = max(win_st, float(window[0])), min(win_en, float(window[1]))
            line = int(block.get("line") or 0)
            match = chapter_matches.get(line)
            if match:
                left = max(left, float(match.get("start_sec", match["shown_sec"])))
                right = min(right, float(match["end_sec"]))
            length = float(block["duration"])
            for begin, end in free_windows(occupied, left, right):
                at = begin + 0.15
                if at + length + 0.15 <= end:
                    placements.append((line, at, length))
                    occupied.append((at, at + length))
                    break
            else:
                rejected.append(line)
        scheduled = {line for line, _, _ in placements}
        for line in by_line:
            if line not in scheduled:
                missing_turns.append([ch_idx, line])
                _blk_slot = by_line[line].get("voice_slot")
                _spk_lbl = (
                    "ABCD"[int(_blk_slot)]
                    if isinstance(_blk_slot, int) and 0 <= int(_blk_slot) < 4
                    else expected_turn_speakers.get((ch_idx, line), "A")
                )
                missing_turn_reasons.append({
                    "chapter": int(ch_idx),
                    "line": int(line),
                    "speaker": _spk_lbl,
                    "reason": "timing_conflict",
                })
        for line, at, length in placements:
            match = chapter_matches.get(line)
            if not match or at < match["shown_sec"] - .8 or at > match["end_sec"]:
                continue
            extra = round(at + length - match["end_sec"], 3)
            if extra > .05:
                visual_holds.append([ch_idx, line, match["end_sec"], extra])
        moved_turns += moved
        chapter_lines = next((ch.get("narration_blocks", []) for ch in chapters_all if ch.get("index") == ch_idx), [])
        for line in rejected:
            if v3 and ch_idx in (0, 999):
                chapter_lines = [{"text": chapter_script.get("overview_hook" if ch_idx == 0 else "trailer_hook")}]
            timing_notes.append({"chapter": ch_idx, "line": line, "reason": "timing_conflict",
                                 "text": str(chapter_lines[line - 1].get("text") or "") if 1 <= line <= len(chapter_lines) else ""})
        _prev_slot_placed = -1
        _prev_end_placed = -99.0
        for line, cursor_t, duration in sorted(placements, key=lambda item: item[1]):
            b_info = by_line[line]
            b_pcm = b_info["pcm"]
            cur_slot_c = int(b_info.get("voice_slot") or 0)
            # Micro-overlap (0.15s) only for crisp 1–3 word reactions by a DIFFERENT speaker in non-serious contexts
            if (
                not _is_serious_voice_ctx
                and dmode in ("dialogue", "ai_auto")
                and _prev_slot_placed != -1
                and cur_slot_c != _prev_slot_placed
                and int(b_info.get("word_count") or 99) <= 3
                and 0.0 <= (cursor_t - _prev_end_placed) <= 0.45
                and cursor_t >= 0.25
            ):
                cursor_t = max(0.0, cursor_t - 0.15)
            # Zero-Conflict Fit: apply gentle atempo squeeze when schedule_dense trimmed a tight turn
            _orig_pcm_dur = len(b_pcm) / float(sr) if sr > 0 else duration
            _squeeze_scale = 1.0
            if duration > 0.3 and _orig_pcm_dur > duration + 0.04:
                _sq_ratio = min(1.24, _orig_pcm_dur / duration)
                if _sq_ratio > 1.02:
                    b_pcm, _ = _atempo_pcm_24k(b_pcm, sr, _sq_ratio, ffmpeg_bin)
                    _squeeze_scale = (len(b_pcm) / float(sr)) / max(0.05, _orig_pcm_dur)
            st_idx = int(round(cursor_t * sr))
            copy_len = min(int(round(duration * sr)), len(b_pcm), len(master_samples) - st_idx)
            en_idx = st_idx + copy_len
            master_samples[st_idx:en_idx] += b_pcm[:copy_len]
            placed_blocks += 1
            try:
                from video_qa import estimate_pcm_f0_hz as _qa_est_f0
            except ImportError:
                try:
                    from scripts.video_qa import estimate_pcm_f0_hz as _qa_est_f0
                except Exception:
                    _qa_est_f0 = None
            _sm_rec = b_info.get("synth_meta") if isinstance(b_info.get("synth_meta"), dict) else {}
            _spk_char = "ABCD"[cur_slot_c] if 0 <= cur_slot_c < 4 else "A"
            _voice_line_records.append(
                {
                    "chapter": int(ch_idx),
                    "line": int(line),
                    "speaker": _spk_char,
                    "emotion": str(b_info.get("emotion") or "neutral"),
                    "effective_emotion": str(b_info.get("emotion") or "neutral"),
                    "delivery": str(b_info.get("delivery") or "normal"),
                    "raw_text": str(b_info.get("raw_text") or "")[:500],
                    "inline_tags": list(b_info.get("inline_tags") or []),
                    "start_sec": round(float(cursor_t), 2),
                    "duration_sec": round(float(copy_len / float(sr)), 2),
                    "requested_engine": str(_sm_rec.get("requested_engine") or ""),
                    "actual_engine": str(_sm_rec.get("actual_engine") or ""),
                    "actual_voice_id": str(_sm_rec.get("actual_voice_id") or ""),
                    "rpd_exhausted": bool(_sm_rec.get("rpd_exhausted")),
                    "f0_hz": _qa_est_f0(b_pcm[:copy_len], int(sr)) if _qa_est_f0 is not None else None,
                }
            )
            _prev_slot_placed = cur_slot_c
            _prev_end_placed = cursor_t + (copy_len / float(sr))

            b_sfx_list = b_info.get("sent_sfx") or []
            for s_i, (s_off_st, s_off_en, s_disp) in enumerate(b_info["sent_offsets"]):
                abs_st = cursor_t + s_off_st * _squeeze_scale
                abs_en = min(cursor_t + s_off_en * _squeeze_scale, cursor_t + copy_len / float(sr))
                if abs_en <= abs_st + 0.15:
                    continue
                placed_sentences.append((abs_st, abs_en, s_disp))
                window = [round(abs_st, 2), round(abs_en, 2), int(cur_slot_c)]
                highlight = b_info.get("visual_highlight")
                if s_i == 0 and dmode in ("dialogue", "ai_auto") and highlight in ("reaction", "comeback", "punchline"):
                    window.append(highlight)
                speaker_windows.append(window)
                chap_sent_windows.setdefault(ch_idx, []).append((abs_st, abs_en))
                if highlight == "punchline" and s_i == len(b_info["sent_offsets"]) - 1:
                    punchlines[ch_idx] = abs_en
                if (dmode in ("dialogue", "ai_auto") and s_i == len(b_info["sent_offsets"]) - 1
                        and highlight in ("reaction", "comeback")):
                    dialogue_reactions.setdefault(ch_idx, (abs_en, highlight))
                if s_i == 0 and (
                    b_info.get("sticker_id") or b_info.get("pop_text") or b_info.get("mood_meter")
                    or b_info.get("comic_burst") or b_info.get("camera_fx") or b_info.get("overlay_card")
                ):
                    _dc_sid = str(b_info.get("sticker_id") or "").strip().lower()
                    _dc_stem = CURATED_LOTTIE_STICKERS.get(_dc_sid, "")
                    _dc_pop = str(b_info.get("pop_text") or "").strip()[:42]
                    _dc_smot = str(b_info.get("sticker_motion") or "").strip().lower()
                    _dc_burst = str(b_info.get("comic_burst") or "").strip()[:24]
                    _dc_mm = b_info.get("mood_meter") if isinstance(b_info.get("mood_meter"), dict) else None
                    _dc_sfx_mood = str(b_info.get("sfx_mood") or "").strip().lower()
                    _dc_cam_fx = str(b_info.get("camera_fx") or "").strip().lower()
                    _dc_ocard = b_info.get("overlay_card") if isinstance(b_info.get("overlay_card"), dict) else None
                    if _dc_stem or _dc_pop or _dc_mm or _dc_sfx_mood or _dc_burst or _dc_cam_fx or _dc_ocard:
                        _beat_t = compute_director_beat_time(abs_st, abs_en, str(b_info.get("emotion") or "neutral"), _dc_pop or _dc_burst)
                        director_cues.append({
                            "at_sec": _beat_t,
                            "end_sec": round(abs_en, 2),
                            "chapter_index": int(ch_idx),
                            "sticker_id": _dc_sid if _dc_stem else "",
                            "stem": _dc_stem,
                            **({"sticker_motion": _dc_smot} if _dc_smot in _VALID_STICKER_MOTIONS else {}),
                            **({"comic_burst": _dc_burst} if _dc_burst else {}),
                            "pop_text": _dc_pop,
                            "emotion": str(b_info.get("emotion") or "neutral"),
                            **({"sfx_mood": _dc_sfx_mood} if _dc_sfx_mood else {}),
                            **({"mood_meter": _dc_mm} if _dc_mm else {}),
                            **({"camera_fx": _dc_cam_fx} if _dc_cam_fx in ("punch_zoom", "dramatic_bw", "flash_impact", "rgb_glitch", "slow_push_in", "soft_bw_memory") else {}),
                            **({"overlay_card": _dc_ocard} if _dc_ocard else {}),
                        })
                s_tags = b_sfx_list[s_i] if s_i < len(b_sfx_list) else []
                for tg in s_tags:
                    sfx_events.append(
                        {
                            "chapter_index": ch_idx,
                            "time_sec": round(min(total_dur - 0.5, abs_en + 0.04), 2),
                            "sfx": tg,
                        }
                    )
                    chaps_with_inline_sfx.add(ch_idx)


    out_wav_path.parent.mkdir(parents=True, exist_ok=True)
    raw_master = out_wav_path.with_name(f"{out_wav_path.stem}_raw.wav")
    sf.write(str(raw_master), np.clip(master_samples, -0.98, 0.98), sr)

    eq_prefix = _ve.VOCAL_EQ_FILTERS.get(str(preset.get("vocal_eq") or "neutral"), "")
    try:
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(raw_master),
                "-af",
                STUDIO_VOICE_MASTER_AF.format(eq_prefix=eq_prefix),
                "-ar",
                str(sr),
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(out_wav_path),
            ],
            check=True,
            timeout=90,
        )
        raw_master.unlink(missing_ok=True)
    except Exception:
        os.replace(str(raw_master), str(out_wav_path))

    # Align SRT subtitles directly to the real mastered WAV via Faster-Whisper word timestamps
    _check_voice_cancel()
    whisper_words: list[dict[str, Any]] = []
    if placed_sentences and out_wav_path.exists():
        w_model = None
        try:
            w_model = _ve.load_whisper("small")
            _check_voice_cancel()
            segs_gen, _ = _ve.transcribe_checked(w_model,
                str(out_wav_path), check_cancel=_check_voice_cancel,
                language="vi",
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 350},
                word_timestamps=True,
                beam_size=3,
            )
            segs_collected = []
            for w_seg in segs_gen:
                _check_voice_cancel()
                segs_collected.append(w_seg)
            whisper_words = _ve.extract_word_timestamps(segs_collected)
        except Exception as exc:
            if type(exc).__name__ == "PipelineCancelledError" or "PIPELINE_CANCELLED" in str(exc):
                raise
            print(f"[LongForm Whisper Align WARN] {exc}")
        finally:
            if w_model is not None:
                del w_model
            try:
                import gc, torch

                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

    voiced_windows: list[tuple[float, float]] = []
    caption_sentences: list[list[Any]] = []
    for abs_st, abs_en, s_disp in placed_sentences:
        s_start, s_end = _sd._trim_wav_beat_silence(out_wav_path, abs_st, abs_en)
        if s_end > s_start:
            voiced_windows.append((s_start, s_end))
            caption_sentences.append([round(s_start, 3), round(s_end, 3), s_disp])
        sent_ww = [
            w
            for w in whisper_words
            if isinstance(w, dict)
            and (abs_st - 0.15) <= ((float(w.get("start") or 0.0) + float(w.get("end") or 0.0)) * 0.5) <= (abs_en + 0.15)
        ]
        tokens = s_disp.split()
        if sent_ww and tokens:
            aligned_w = _sd._align_tokens_to_beat_window(tokens, s_start, s_end, sent_ww)
            grp = _sd._group_words_to_srt_entries(aligned_w, max_words=12)
            for gs, ge, gt in grp:
                if ge > gs + 0.12 and gt:
                    srt_entries.append((gs, ge, gt))
            continue

        lines = _split_display_caption_lines(s_disp, max_words=12)
        total_chars = max(1, sum(len(ln) for ln in lines))
        cur_l = s_start
        span_s = max(0.2, s_end - s_start)
        for ln in lines:
            ln_dur = (len(ln) / float(total_chars)) * span_s
            ln_end = min(s_end, cur_l + ln_dur)
            if ln_end > cur_l + 0.15:
                srt_entries.append((cur_l, ln_end, ln))
            cur_l = ln_end

    srt_blocks: list[str] = []
    for idx, (st_s, en_s, txt) in enumerate(srt_entries, start=1):
        srt_blocks.append(f"{idx}\n{_ve.format_srt_timestamp(st_s)} --> {_ve.format_srt_timestamp(en_s)}\n{txt}\n")
    out_srt_path.parent.mkdir(parents=True, exist_ok=True)
    out_srt_path.write_text("\n".join(srt_blocks), encoding="utf-8")

    # Add chapter-start SFX and per-chapter fallback beat SFX after Whisper alignment
    sfx_theme = str(vp_prof.get("sfx_theme") or "").strip().lower()
    chap_sfx_key = {
        "detective": "riser_short",
        "field_report": "camera_shutter",
        "comedy": "pop",
        "cinematic": "swoosh_soft",
    }.get(sfx_theme, "swoosh_soft")
    ch_script_map = {
        int(ch.get("index") or (i + 1)): ch
        for i, ch in enumerate(chapters_all)
        if isinstance(ch, dict)
    }
    for ci, ch in enumerate(chapters_plan):
        if ci == 0:
            continue
        ch_id = int(ch.get("index") or (ci + 1))
        ch_st = float(ch.get("start_sec") or 0.0)
        ai_sfx = str((ch_script_map.get(ch_id) or {}).get("sfx_transition") or "").strip().lower()
        if ai_sfx == "none":
            continue
        eff_chap_sfx = ai_sfx if ai_sfx else (chap_sfx_key if bool(vp_prof.get("chapter_sfx")) else "")
        if eff_chap_sfx and 1.0 < ch_st < total_dur - 1.0:
            sfx_events.append(
                {
                    "chapter_index": ch_id,
                    "time_sec": round(ch_st + 0.08, 2),
                    "sfx": eff_chap_sfx,
                    "gain": 0.45,
                }
            )

    if sfx_theme == "comedy":
        for ch_idx_fb, s_en_t in sorted(punchlines.items()):
            if ch_idx_fb in chaps_with_inline_sfx:
                continue
            if 1.0 < s_en_t < total_dur - 0.6:
                sfx_events.append(
                    {
                        "chapter_index": ch_idx_fb,
                        "time_sec": round(min(total_dur - 0.5, s_en_t + 0.04), 2),
                        "sfx": ("ding" if ch_script_map.get(ch_idx_fb, {}).get("sfx_transition") == "ding"
                                else "pop" if ch_script_map.get(ch_idx_fb, {}).get("sfx_transition") == "pop"
                                else "boing"),
                        "gain": 0.58,
                    }
                )

    if sfx_theme == "comedy":
        for chapter, (end, highlight) in dialogue_reactions.items():
            if chapter in punchlines or chapter in chaps_with_inline_sfx or not 1.0 < end < total_dur - .6:
                continue
            sfx_events.append({"chapter_index": chapter, "time_sec": round(end + .04, 2),
                               "sfx": "ding" if highlight == "comeback" else "pop", "gain": .40, "balanced_only": True})

    extra_punch_times: list[float] = []
    for ch in chapters_all:
        if isinstance(ch, dict):
            for pt in (ch.get("punch_zoom_at") or []):
                try:
                    extra_punch_times.append(float(pt))
                except Exception:
                    continue

    protected = [(a, b) for windows in chap_sent_windows.values() for a, b in windows]
    protected.extend(measured_original_speech)
    sfx_recipe = {"events": sfx_events, "protected": protected, "duration": total_dur,
                  "extra_punch_times": extra_punch_times, "vibe": content_vibe}
    if save_clean_voice:
        shutil.copyfile(out_wav_path, out_wav_path.with_suffix(".clean.wav"))
    if director_cues and sfx_level != "off":
        _v_sfx_prof = VIBE_SFX_PROFILES.get(str(content_vibe or "").strip(), VIBE_SFX_PROFILES["outdoor_picnic"])
        _dc_sfx_cycle = _v_sfx_prof["cycle"]
        _dc_max_gain = float(_v_sfx_prof["max_gain"])
        _dc_calm = bool(_v_sfx_prof["calm"])
        _allowed_explicit_sfx = {
            "boing", "cricket", "record_scratch", "vine_boom", "suspense_sting",
            "dramatic_boom", "clock_tick", "camera_shutter", "sparkle_chime",
            "heartbeat_low", "riser_short", "snap_finger", "bubble_pop", "pop", "ding",
            "notification", "swoosh_soft", "whoosh", "coin_clink", "bass_drop_soft", "typewriter_tick",
            "sad_trombone", "rimshot", "bruh_drop", "gasp_pop",
            "cash_register", "tape_rewind", "whoosh_impact",
        }
        _sfx_min_gap = 1.2 if (total_dur <= 68.0 and not _dc_calm) else 1.8
        _dc_sfx_i = 0
        for _dc_s in director_cues:
            _t_sfx = round(max(0.5, min(total_dur - 0.6, float(_dc_s.get("at_sec") or 0.0) + 0.03)), 2)
            _exp_sfx = str(_dc_s.get("sfx_mood") or "").strip().lower()
            if _dc_s.get("mood_meter") and not _dc_calm:
                if not any(abs(float(ev.get("time_sec") or -99.0) - _t_sfx) < _sfx_min_gap for ev in sfx_events):
                    sfx_events.append({
                        "chapter_index": int(_dc_s.get("chapter_index") or 1),
                        "time_sec": _t_sfx,
                        "sfx": "sparkle_chime",
                        "gain": min(0.26, _dc_max_gain),
                        "ui_fx": True,
                    })
            elif _exp_sfx in _allowed_explicit_sfx and not (_dc_calm and _exp_sfx not in ("swoosh_soft", "camera_shutter", "typewriter_tick")):
                if not any(abs(float(ev.get("time_sec") or -99.0) - _t_sfx) < _sfx_min_gap for ev in sfx_events):
                    sfx_events.append({
                        "chapter_index": int(_dc_s.get("chapter_index") or 1),
                        "time_sec": _t_sfx,
                        "sfx": _exp_sfx,
                        "gain": min(0.28, _dc_max_gain),
                        "ui_fx": True,
                    })
            elif _dc_s.get("pop_text"):
                if not any(abs(float(ev.get("time_sec") or -99.0) - _t_sfx) < _sfx_min_gap for ev in sfx_events):
                    sfx_events.append({
                        "chapter_index": int(_dc_s.get("chapter_index") or 1),
                        "time_sec": _t_sfx,
                        "sfx": _dc_sfx_cycle[_dc_sfx_i % len(_dc_sfx_cycle)],
                        "gain": min(0.26, _dc_max_gain),
                        "ui_fx": True,
                    })
                    _dc_sfx_i += 1
    if speaker_windows and caption_sentences and sfx_level != "off" and dmode == "dialogue" and not _is_serious_voice_ctx:
        _sfx_chat_cands = _build_chat_duo_events(
            speaker_windows=speaker_windows,
            caption_sentences=caption_sentences,
            dialogue_cast=chapter_script.get("dialogue_cast"),
            blocked=[],
            lo_t=float((plan.get("main_window") or [0.0, total_dur])[0]) + 3.5,
            hi_t=min(float((plan.get("main_window") or [0.0, total_dur])[1]) - 4.0, total_dur - 5.5),
            max_count=3,
        )
        for _ci_s, _ce_s in enumerate(_sfx_chat_cands):
            _t_chat = round(max(0.5, min(total_dur - 0.6, float(_ce_s["at_sec"]) + 0.04)), 2)
            if not any(abs(float(ev.get("time_sec") or -99.0) - _t_chat) < 1.2 for ev in sfx_events):
                sfx_events.append({
                    "chapter_index": 1,
                    "time_sec": _t_chat,
                    "sfx": "notification" if _ci_s % 2 == 0 else "bubble_pop",
                    "gain": 0.25,
                    "ui_fx": True,
                })
    # Schedule SFX for enabled manual photo_cards (camera_shutter / notification / snap_finger / sparkle_chime)
    _pc_for_sfx = [
        pc for pc in ((chapter_script.get("photo_cards") if isinstance(chapter_script, dict) else None) or [])
        if isinstance(pc, dict) and pc.get("enabled", True) and not pc.get("use_as_ending")
    ]
    if _pc_for_sfx and sfx_level != "off":
        _pc_mw = plan.get("main_window") or [0.0, total_dur]
        _pc_lo = float(_pc_mw[0]) + 3.5
        _pc_hi = min(float(_pc_mw[1]) - 4.0, total_dur - 5.5)
        _pc_used_sfx: list[tuple[float, float]] = []
        _pc_prev_frame = ""
        _pc_seed = str(chapter_script.get("video_title") or "")
        for _pci, _pcc in enumerate(_pc_for_sfx[:8]):
            _pt = resolve_photo_card_time(
                _pcc, _pci, len(_pc_for_sfx[:8]), list(chapters_all), float(_pc_mw[0]), float(_pc_mw[1]),
                _pc_lo, _pc_hi, _pc_used_sfx, plan=plan,
            )
            _pdur = max(1.8, min(5.0, float(_pcc.get("duration_sec") or 2.9)))
            _pc_used_sfx.append((_pt, _pt + _pdur))
            _pfk = resolve_photo_card_frame(
                _pcc, _pci, content_vibe=str(content_vibe or ""),
                prev_frame=_pc_prev_frame, aspect=float(_pcc.get("aspect") or 0.0), seed=_pc_seed,
            )
            _pc_prev_frame = _pfk
            _psfx = PHOTO_CARD_SFX.get(_pfk, "camera_shutter")
            _t_psfx = round(max(0.5, min(total_dur - 0.6, _pt + 0.05)), 2)
            if not any(abs(float(ev.get("time_sec") or -99.0) - _t_psfx) < 1.2 for ev in sfx_events):
                sfx_events.append({
                    "chapter_index": 1,
                    "time_sec": _t_psfx,
                    "sfx": _psfx,
                    "gain": 0.24,
                    "ui_fx": True,
                })
    sfx_level = resolve_vlog_sfx_level(sfx_level, content_vibe)
    sfx_events = _filter_longform_sfx(sfx_events, protected, total_dur, sfx_level)
    sfx_mixed = _mix_sfx_into_master_wav(out_wav_path, sfx_events,
                                         volume_scale=0.62 if sfx_level == "balanced" else 0.40)
    # Promote AI Showrunner camera_fx windows into punch_zooms, dramatic_bw_wins, flash_impact_wins
    _calm_cam_vibe = str(content_vibe or "").strip().lower() in (
        "cinematic_deep", "retro_nostalgia", "couple_podcast", "docu_natgeo",
    )
    _dramatic_bw_wins: list[list[float]] = []
    _flash_impact_wins: list[list[float]] = []
    _rgb_glitch_wins: list[list[float]] = []
    _slow_push_wins: list[list[float]] = []
    _soft_bw_wins: list[list[float]] = []
    for _dc_cfx in sorted(director_cues, key=lambda x: float(x.get("at_sec") or 0.0)):
        _cfx = str(_dc_cfx.get("camera_fx") or "").strip().lower()
        _cfx_t = float(_dc_cfx.get("at_sec") or 0.0)
        if not _cfx or _cfx_t < 1.5 or _cfx_t > max(2.0, total_dur - 1.5):
            continue
        if _cfx == "punch_zoom":
            if not any(abs(_cfx_t - float(pt)) < 0.8 for pt in extra_punch_times):
                extra_punch_times.append(round(_cfx_t, 2))
        elif _cfx == "slow_push_in" and len(_slow_push_wins) < 4:
            _sps, _spe = round(_cfx_t, 2), round(min(total_dur - 0.5, _cfx_t + 2.40), 2)
            if _spe > _sps + 0.5 and not any(_sps < w[1] + 6.0 and _spe > w[0] - 6.0 for w in _slow_push_wins):
                _slow_push_wins.append([_sps, _spe])
        elif _cfx == "soft_bw_memory" and len(_soft_bw_wins) < 3:
            _sbs, _sbe = round(_cfx_t, 2), round(min(total_dur - 0.5, _cfx_t + 2.00), 2)
            if _sbe > _sbs + 0.4 and not any(_sbs < w[1] + 8.0 and _sbe > w[0] - 8.0 for w in _soft_bw_wins):
                _soft_bw_wins.append([_sbs, _sbe])
        elif _cfx == "dramatic_bw" and not _calm_cam_vibe and len(_dramatic_bw_wins) < 3:
            _bs, _be = round(_cfx_t, 2), round(min(total_dur - 0.5, _cfx_t + 0.85), 2)
            if _be > _bs + 0.2 and not any(_bs < w[1] + 2.0 and _be > w[0] - 2.0 for w in _dramatic_bw_wins):
                _dramatic_bw_wins.append([_bs, _be])
        elif _cfx == "flash_impact" and not _calm_cam_vibe and len(_flash_impact_wins) < 4:
            _fs, _fe = round(_cfx_t, 2), round(min(total_dur - 0.2, _cfx_t + 0.16), 2)
            if _fe > _fs + 0.05 and not any(_fs < w[1] + 1.5 and _fe > w[0] - 1.5 for w in _flash_impact_wins):
                _flash_impact_wins.append([_fs, _fe])
        elif _cfx == "rgb_glitch" and not _calm_cam_vibe and len(_rgb_glitch_wins) < 3:
            _rs, _re = round(_cfx_t, 2), round(min(total_dur - 0.2, _cfx_t + 0.24), 2)
            if _re > _rs + 0.08 and not any(_rs < w[1] + 6.0 and _re > w[0] - 6.0 for w in _rgb_glitch_wins):
                _rgb_glitch_wins.append([_rs, _re])
    # Auto-promote up to 3 top twist/punchline SFX beats to RGB glitch-stutter on energetic/mystery vibes
    if not _calm_cam_vibe and len(_rgb_glitch_wins) < 3:
        for _ev_g in sorted(sfx_events, key=lambda x: float(x.get("time_sec") or 0.0)):
            if len(_rgb_glitch_wins) >= 3:
                break
            _sk = str(_ev_g.get("sfx") or "").strip().lower()
            if _sk not in ("vine_boom", "record_scratch", "suspense_sting", "dramatic_boom"):
                continue
            _gt = float(_ev_g.get("time_sec") or 0.0)
            if _gt < 4.5 or _gt > max(5.0, total_dur - 5.5):
                continue
            if any(_gt < w[1] + 8.0 and _gt + 0.24 > w[0] - 8.0 for w in _rgb_glitch_wins):
                continue
            _rgb_glitch_wins.append([round(_gt, 2), round(min(total_dur - 0.2, _gt + 0.24), 2)])
        _rgb_glitch_wins.sort(key=lambda w: w[0])
    audio_cues = _build_audio_cues(sfx_events, vp_prof, total_dur=total_dur, extra_punch_times=extra_punch_times)
    audio_cues["caption_sentences"] = caption_sentences
    if _dramatic_bw_wins:
        audio_cues["dramatic_bw_wins"] = _dramatic_bw_wins
    if _flash_impact_wins:
        audio_cues["flash_impact_wins"] = _flash_impact_wins
    if _rgb_glitch_wins:
        audio_cues["rgb_glitch_wins"] = _rgb_glitch_wins
    if _slow_push_wins:
        audio_cues["slow_push_wins"] = _slow_push_wins
    if _soft_bw_wins:
        audio_cues["soft_bw_wins"] = _soft_bw_wins
    if isinstance(chapter_script.get("channel_direction"), dict) and chapter_script["channel_direction"]:
        audio_cues["channel_direction"] = dict(chapter_script["channel_direction"])
    if director_cues:
        audio_cues["director_cues"] = sorted(director_cues, key=lambda x: float(x.get("at_sec") or 0.0))
    if speaker_windows:
        audio_cues["speaker_windows"] = speaker_windows
    if isinstance(chapter_script.get("dialogue_cast"), dict) and chapter_script["dialogue_cast"]:
        audio_cues["dialogue_cast"] = chapter_script["dialogue_cast"]
    try:
        from resource_governor import release_gpu_vram as _rg_release_vram
    except ImportError:
        from scripts.resource_governor import release_gpu_vram as _rg_release_vram
    speaker_stats = {}
    if preset_2 and dmode == "dialogue":
        for slot, name in enumerate("ABCD"[:len(slot_cfgs)]):
            intervals = [(row[0], row[1]) for row in speaker_windows if row[2] == slot]
            speaker_stats[name] = {
                "sentences": len(intervals),
                "seconds": round(sum(end - start for start, end in intervals), 2),
            }

    _rg_release_vram()

    _any_rpd_exhausted = bool(
        any(bool(r.get("rpd_exhausted")) for r in _voice_line_records)
        or (int(_fallback_counts.get("gemini_to_edge") or 0) > 0 and _ve.is_gemini_tts_all_rpd_exhausted())
    )

    _measured_cov = measure_narration(
        chapters_plan, voiced_windows, measured_original_speech, chap_windows,
        total_dur, total_blocks, placed_blocks, pacing_preset in ("turbo", "nonstop"),
    )
    return {
        "ok": True,
        "placed_blocks": placed_blocks,
        "narration_alignment": {
            "status": visual_report.get("status", "unavailable"),
            "checked_lines": visual_report.get("checked_lines", 0),
            "moved_lines": moved_turns,
            "visual_holds": visual_holds,
            "review": timing_notes,
        } if visual_report or (v3 and timing_notes) else None,
        "narration_coverage": {
            "voice_rates": voice_rates(synthesized_blocks),
            "voice_engine_counts": dict(_voice_engine_counts),
            "fallback_counts": dict(_fallback_counts),
            "line_records": _voice_line_records,
            "rpd_exhausted": _any_rpd_exhausted,
            "missing_turns": missing_turns, "missing_turn_reasons": missing_turn_reasons,
            "speakers": speaker_stats,
            "sfx_events_mixed": sfx_mixed,
            "sfx_candidate_count": len(sfx_recipe["events"]),
            **_measured_cov,
            **(measure_flexible_overlay(plan, voiced_windows, measured_original_speech, total_dur)
              if plan.get("flexible_audio_version") in (2, 3) else {}),
            **(flexible_status(
                voiced_windows,
                total_dur,
                vp_prof.get("pacing_preset") or pacing_preset,
                eligible_sec=_measured_cov.get("eligible_sec"),
            ) if plan.get("flexible_audio_version") == 3 else {})},
        "srt_lines": len(srt_entries),
        "voice_engine_counts": dict(_voice_engine_counts),
        "fallback_counts": dict(_fallback_counts),
        "line_records": _voice_line_records,
        "rpd_exhausted": _any_rpd_exhausted,
        "preset_id": preset.get("id"),
        "preset_label": preset.get("label"),
        "secondary_preset_label": str(preset_2.get("label") or "") if preset_2 else "",
        "dual_voice_mode": dmode if preset_2 else "",
        "sfx_count": sfx_mixed,
        "sfx_recipe": sfx_recipe if save_clean_voice else None,
        "audio_cues": audio_cues,
    }


def _find_remotion_tools() -> tuple[str | None, str | None]:
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    browser = None
    for cand in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if cand.exists():
            browser = str(cand)
            break
    return npx, browser


def _kill_proc_tree(proc: subprocess.Popen[Any]) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _run_cancellable_subprocess(
    cmd: list[str],
    *,
    cancel_event: Any = None,
    cwd: str | None = None,
    timeout: int = 240,
    stall_watch_path: Path | None = None,
    stall_timeout_sec: int = 0,
) -> subprocess.CompletedProcess[str]:
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("PIPELINE_CANCELLED")
    cflags = 0
    try:
        from resource_governor import get_effective_limits as _rg_limits
        cflags = int(_rg_limits(is_nvenc=False).get("creationflags") or 0)
    except Exception:
        try:
            from scripts.resource_governor import get_effective_limits as _rg_limits
            cflags = int(_rg_limits(is_nvenc=False).get("creationflags") or 0)
        except Exception:
            cflags = 0
    popen_kw: dict[str, Any] = {}
    if cflags:
        popen_kw["creationflags"] = cflags
    stdout_f = tempfile.TemporaryFile(mode="w+b")
    stderr_f = tempfile.TemporaryFile(mode="w+b")
    proc: subprocess.Popen[bytes] | None = None
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=stdout_f,
            stderr=stderr_f,
            **popen_kw,
        )
        start_ts = time.time()
        deadline = start_ts + max(5, int(timeout))
        stall_limit = max(0, int(stall_timeout_sec or 0))
        last_size = -1
        last_growth_ts = start_ts
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_proc_tree(proc)
                raise RuntimeError("PIPELINE_CANCELLED")
            ret = proc.poll()
            if ret is not None:
                stdout_f.seek(0)
                stderr_f.seek(0)
                out = stdout_f.read().decode("utf-8", errors="replace")
                err = stderr_f.read().decode("utf-8", errors="replace")
                return subprocess.CompletedProcess(cmd, ret, out, err)
            now = time.time()
            if now >= deadline:
                _kill_proc_tree(proc)
                raise subprocess.TimeoutExpired(cmd, timeout)
            if stall_watch_path is not None and stall_limit > 0:
                try:
                    cur_size = stall_watch_path.stat().st_size if stall_watch_path.is_file() else -1
                except Exception:
                    cur_size = -1
                if cur_size != last_size:
                    last_size = cur_size
                    last_growth_ts = now
                elif (now - last_growth_ts) >= stall_limit:
                    _kill_proc_tree(proc)
                    raise subprocess.TimeoutExpired(cmd, stall_limit)
            time.sleep(0.25)
    finally:
        if proc is not None and proc.poll() is None:
            _kill_proc_tree(proc)
        try:
            stdout_f.close()
        except Exception:
            pass
        try:
            stderr_f.close()
        except Exception:
            pass


_SPEAKER_CHARACTER_LOTTIE_STEMS: tuple[str, ...] = (
    "1f60e", "1f920", "1f973", "1f916", "1f431", "1f929", "1f9d0", "1f913",
    "1f60f", "1f604", "1f60a", "1f61c", "1f978", "1f47d", "1f47b", "1f47e",
    "1f31e", "1f31b", "1f638", "1f63a", "1f63c", "1f92a", "1f607", "1f970",
)


def _pick_context_emoji(txt: str, fallback: str = "🔥") -> str:
    """Pick a vivid emoji matching Vietnamese vlog context instead of generic sparkles."""
    low = str(txt or "").lower()
    rules = (
        (r"thùng|xốp|hành lý|vali|va li|đóng gói|gửi hàng", "🎁"),
        (r"cân|ký|kg|nặng", "💪"),
        (r"delay|trễ|chờ|đợi|sảnh chờ", "😮"),
        (r"máy bay|sân bay|bay|hạ cánh|cất cánh", "🚀"),
        (r"trạm sạc|sạc pin|vf3|điện", "⚡"),
        (r"cầu|lái xe|xe|ô tô|đường|trả xe|cao tốc", "🚗"),
        (r"phở|bún|cơm|món|ăn|quán|nhà hàng", "🍜"),
        (r"cà phê|cafe|trà sữa", "☕"),
        (r"mưa|ướt|dầm", "💧"),
        (r"biển|sóng", "🌊"),
        (r"nắng|sáng|bình minh", "☀️"),
        (r"đêm|tối|khuya", "🌙"),
        (r"bảng|thông báo|nội quy", "🔔"),
        (r"bill|tiền|thanh toán|giá", "💸"),
    )
    for pat, em in rules:
        if re.search(r"(?<!\w)(?:"+pat+r")(?!\w)", low):
            return em
    return fallback if (fallback and fallback != "✨") else "🔥"


def _resolve_vibe_overlay_asset(content_vibe: str) -> tuple[Path | None, float]:
    """Return an explicitly selected static texture or HUD for the vibe."""
    ov_dir = PROJECT_ROOT / "assets" / "overlays"
    vibe = str(content_vibe or "").strip().lower()
    if vibe in ("retro_nostalgia", "daily_story"):
        path, opacity = ov_dir / "paper_texture_warm.png", 0.12
    elif vibe in ("detective_mystery", "field_report", "rpg_quest"):
        path, opacity = ov_dir / "grid_hud_overlay.png", 0.15
    else:
        return None, 0.0
    return (path, opacity) if path.is_file() else (None, 0.0)


def _sync_lottie_stickers_to_remotion_public() -> int:
    """Copy Lottie JSON & custom stickers into remotion_studio/public/assets and prune deleted ones."""
    copied = 0
    for sub, exts in (("lottie_stickers", (".json",)), ("stickers", (".png", ".webp", ".gif", ".json", ".webm"))):
        src_dir = PROJECT_ROOT / "assets" / sub
        dst_dir = DIR_REMOTION / "public" / "assets" / sub
        if not src_dir.exists():
            continue
        dst_dir.mkdir(parents=True, exist_ok=True)
        src_names = {
            sf.name for sf in src_dir.iterdir()
            if sf.is_file() and sf.name != "sticker_effects.json" and sf.suffix.lower() in exts
        }
        for old_dst in dst_dir.iterdir():
            if old_dst.is_file() and old_dst.suffix.lower() in exts and old_dst.name not in src_names:
                try:
                    old_dst.unlink(missing_ok=True)
                except Exception:
                    pass
        for sf in src_dir.iterdir():
            if not sf.is_file() or sf.name == "sticker_effects.json" or sf.suffix.lower() not in exts:
                continue
            target = dst_dir / sf.name
            if not target.exists() or target.stat().st_mtime_ns < sf.stat().st_mtime_ns:
                try:
                    shutil.copy2(sf, target)
                    copied += 1
                except Exception:
                    pass
    return copied


def _pick_speaker_lottie_pair(seed_key: str) -> tuple[str, str]:
    """Deterministically pick 2 distinct character Lottie stems per video so A and B never collide."""
    pool = _SPEAKER_CHARACTER_LOTTIE_STEMS
    if len(pool) < 2:
        return ("1f60e", "1f973")
    seed_str = str(seed_key or "vlog").strip() or "vlog"
    h = sum((idx + 1) * ord(ch) for idx, ch in enumerate(seed_str))
    idx_a = h % len(pool)
    step = 1 + ((h // len(pool)) % (len(pool) - 1))
    idx_b = (idx_a + step) % len(pool)
    return (pool[idx_a], pool[idx_b])


SPARSE_SPEAKER_BADGE_STYLE = "speaker_pop_moments"
TURN_BASED_SPEAKER_BADGE_STYLES = (
    SPARSE_SPEAKER_BADGE_STYLE,
    "voice_island",
    "avatar_dock",
    "discord_ring",
    "cutout_pop_card",
    "auto_mix",
)
SPEAKER_BADGE_STYLES = (
    "arrow_handdrawn",
    "comic_dots",
    "peek_edge",
    *TURN_BASED_SPEAKER_BADGE_STYLES,
)
_SPEAKER_REACTION = re.compile(r"^(?:ủa|ai dè|thiệt luôn|thật á|hả|hên là|trời ơi)\b", re.I)
_SPEAKER_COMEBACK = re.compile(r"^(?:khoan(?: đã)?|chứ sao|chuẩn luôn|công nhận|đâu có|thì ra|vậy hả)\b", re.I)


def _select_speaker_pop_moments(
    plan: dict[str, Any], speaker_windows: list[Any], caption_sentences: list[Any],
) -> list[dict[str, Any]]:
    total = float(plan.get("target_duration_sec") or 0)
    main_start, main_end = plan.get("main_window") or (0.0, total)
    low, high = float(main_start), min(total, float(main_end))
    if high - low >= 20:
        low, high = low + 4.8, high - 6.0

    turns = []
    for row in speaker_windows:
        if not isinstance(row, (list, tuple)):
            continue
        try:
            start, end, slot = float(row[0]), float(row[1]), int(row[2])
        except (TypeError, ValueError, IndexError):
            continue
        if slot in range(4) and 0 <= start < end <= total + 0.1:
            turns.append((start, end, slot, row[3] if len(row) > 3 else ""))
    turns.sort(key=lambda turn: turn[0])
    if len({turn[2] for turn in turns}) < 2:
        return []

    captions = []
    for row in caption_sentences:
        if not isinstance(row, (list, tuple)):
            continue
        try:
            cap_start, cap_end = float(row[0]), float(row[1])
            if 0 <= cap_start < cap_end <= total + 0.1:
                captions.append((cap_start, cap_end, str(row[2]).strip()))
        except (TypeError, ValueError, IndexError):
            continue
    captions.sort(key=lambda item: item[0])
    caption_starts = [item[0] for item in captions]
    chapter_starts = [
        float(ch["start_sec"]) for ch in plan.get("chapters") or []
        if isinstance(ch, dict) and ch.get("start_sec") is not None
    ]

    candidates = []
    natural_replies = []
    for previous, turn in zip(turns, turns[1:]):
        start, end, slot, marker = turn
        if previous[2] == slot or not -0.02 <= start - previous[1] <= 1.8 or not low <= start < high:
            continue
        if any(start - 2.8 <= boundary <= end + 0.12 for boundary in chapter_starts):
            continue
        caption_index = bisect_left(caption_starts, start - 0.09)
        if caption_index < len(captions) and captions[caption_index][0] < end - 0.15:
            cap_start, cap_end, text = captions[caption_index]
            start, end = max(start, cap_start), min(end + 0.14, cap_end)
        else:
            text = ""
        marked = marker in ("reaction", "comeback", "punchline")
        emphasis = 2 if marked else 1
        if not marked:
            if _SPEAKER_REACTION.match(text):
                marker = "reaction"
            elif _SPEAKER_COMEBACK.match(text):
                marker = "comeback"
            else:
                marker = "reaction"
                emphasis = 0
        if end - start < 0.5:
            continue
        # Let the small turn sticker establish the speaker before the larger accent.
        begins = start + 0.35
        ends = min(high, end + 0.45, begins + 3.0)
        if ends - begins < 1.15:
            continue
        event = {
            "start_sec": round(begins, 3), "duration_sec": round(ends - begins, 3),
            "lead_sec": 0.18, "slot": slot, "motion": marker,
        }
        if emphasis:
            candidates.append((emphasis, start, event))
        else:
            natural_replies.append(event)

    if not candidates and not natural_replies:
        for start, end, slot, marker in turns:
            if marker not in ("reaction", "comeback", "punchline") or not low <= start < high:
                continue
            if any(start - 2.8 <= boundary <= end + .12 for boundary in chapter_starts):
                continue
            begins = start + .35
            duration = min(high - begins, end + .45 - begins, 3.)
            if duration >= 1.15:
                candidates.append((2, start, {"start_sec": round(begins, 3), "duration_sec": round(duration, 3),
                                              "lead_sec": .18, "slot": slot, "motion": marker}))
    limit = max(5, min(9, math.ceil((high - low) / 10)))
    ranked = [event for _, _, event in sorted(candidates, key=lambda item: (-item[0], item[1]))]
    if not ranked and natural_replies:
        ranked = natural_replies
    chosen = []
    if limit >= 2:
        for event in ranked:
            partner = next((other for other in (*ranked, *natural_replies) if other["slot"] != event["slot"]
                            and abs(event["start_sec"] - other["start_sec"]) >= 7.5), None)
            if partner is not None:
                chosen.extend((event, partner))
                break
    for event in (*ranked, *natural_replies):
        if len(chosen) >= limit:
            break
        if all(abs(event["start_sec"] - other["start_sec"]) >= 7.5 for other in chosen):
            chosen.append(event)
    return sorted(chosen, key=lambda event: event["start_sec"])


def _subtract_intervals(
    base: list[tuple[float, float]],
    cut_st: float,
    cut_en: float,
) -> list[tuple[float, float]]:
    if cut_en <= cut_st:
        return base
    out: list[tuple[float, float]] = []
    for s, e in base:
        if cut_en <= s or cut_st >= e:
            out.append((s, e))
        else:
            if cut_st > s:
                out.append((s, cut_st))
            if cut_en < e:
                out.append((cut_en, e))
    return out


def _speaker_turn_sticker_windows(
    plan: dict[str, Any], speaker_windows: list[Any], pops: list[dict[str, Any]],
    blocked: list[tuple[float, float]] | None = None,
    side_blocked: list[tuple[float, float, str]] | None = None,
) -> dict[int, list[list[float]]]:
    total = float(plan.get("target_duration_sec") or 0)
    raw_turns: list[tuple[float, float, int]] = []
    for row in speaker_windows:
        try:
            start, end, slot = float(row[0]), float(row[1]), int(row[2])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if slot in range(4) and 0.0 <= start < end <= total + 0.1:
            raw_turns.append((max(0.0, start), min(total, end) if total > 0 else end, slot))
    raw_turns.sort()
    # Merge consecutive sentences spoken by the same character into one full speaking turn
    merged: list[list[Any]] = []
    for start, end, slot in raw_turns:
        if merged and merged[-1][2] == slot and start - merged[-1][1] <= 1.25:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, slot])

    windows: dict[int, list[list[float]]] = {0: [], 1: []}
    for index, (start, end, slot) in enumerate(merged):
        # Stay visible until the speaker finishes their full turn (trimmed only when next speaker starts)
        stop = end
        if index + 1 < len(merged):
            stop = min(stop, merged[index + 1][0] - 0.05)
        if stop - start < 0.35:
            continue
        slices: list[tuple[float, float]] = [(start, stop)]
        for pop in pops:
            pop_start = float(pop["start_sec"])
            pop_end = pop_start + float(pop["duration_sec"])
            slices = _subtract_intervals(slices, pop_start - 0.35, pop_end + 0.20)
        for b_st, b_en in (blocked or []):
            slices = _subtract_intervals(slices, float(b_st) - 0.10, float(b_en) + 0.10)
        my_side = "left" if (slot % 2 == 0) else "right"
        for b_st, b_en, b_side in (side_blocked or []):
            if b_side not in ("both", my_side):
                continue
            slices = _subtract_intervals(slices, float(b_st) - 0.08, float(b_en) + 0.08)
        for s_out, e_out in slices:
            if e_out - s_out >= 0.35:
                windows.setdefault(slot, []).append([round(s_out, 3), round(e_out, 3)])
    return windows


_BUILTIN_REACTION_SEEDS: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    ("1f923.webp", ("cười", "xỉu", "hài", "chết cười", "tếu", "lầy"), "stamp_slam", "meme"),
    ("1f602.webp", ("cười", "vui", "trời ơi", "mắc cười", "troll"), "bounce_pop", "reaction"),
    ("1f631.webp", ("sốc", "bất ngờ", "đứng hình", "toang", "hú hồn", "chấn động"), "stamp_slam", "meme"),
    ("1f92f.webp", ("nổ não", "không tin", "khó tin", "đỉnh", "bẻ lái"), "flip_reveal", "meme"),
    ("1f525.webp", ("cháy", "đỉnh", "hết nước chấm", "quẩy", "căng", "chất"), "bounce_pop", "reaction"),
    ("1f44f.webp", ("chốt", "chuẩn", "tuyệt", "quá đã", "tài", "giỏi"), "bounce_pop", "reaction"),
    ("1f62d.webp", ("khóc", "tủi", "mệt", "tàn tạ", "xui", "chịu"), "float_drift", "reaction"),
    ("1f60e.webp", ("ngầu", "tỉnh bơ", "sang", "thảm đỏ", "hoa khôi", "xịn"), "flip_reveal", "reaction"),
    ("1f928.webp", ("ủa", "khoan", "nghi", "lạ", "kỳ", "thật không"), "flip_reveal", "reaction"),
    ("2764_fe0f.webp", ("thương", "yêu", "ấm áp", "gắn kết", "thân", "quý"), "float_drift", "reaction"),
    ("1f973.webp", ("quẩy", "đêm nay", "xuyên đêm", "sung", "hết mình", "bung"), "bounce_pop", "meme"),
    ("1f485.webp", ("lên đồ", "làm đẹp", "make up", "makeup", "làm tóc", "son", "đầm"), "flip_reveal", "reaction"),
    ("1f483.webp", ("đầm đỏ", "xoay", "tạo dáng", "sảnh", "nhảy", "slay"), "float_drift", "reaction"),
    ("1f634.webp", ("ngủ", "buồn ngủ", "sáng ra", "mệt", "ngủ sớm", "xỉu"), "float_drift", "reaction"),
    ("1f635.webp", ("choáng", "say", "gãy", "chóng mặt", "toang", "bất ổn"), "stamp_slam", "meme"),
    ("1f974.webp", ("say", "xỉn", "lâng lâng", "uống", "chai", "nhậu"), "stamp_slam", "meme"),
    ("1f92d.webp", ("bí mật", "drama", "bóc", "lộ", "suỵt", "ngại"), "flip_reveal", "meme"),
    ("1f644.webp", ("thôi đi", "bày đặt", "lố", "giả trân", "hết nói"), "flip_reveal", "meme"),
    ("1f60f.webp", ("cà khịa", "tự tin", "tưởng", "biết ngay", "rén", "chịu chưa"), "flip_reveal", "meme"),
    ("1f61c.webp", ("trêu", "nhây", "tinh nghịch", "đùa", "lém", "chơi lớn"), "bounce_pop", "meme"),
    ("1f97a.webp", ("thương", "tội", "ăn năn", "xin tha", "mềm lòng"), "float_drift", "reaction"),
    ("1f440.webp", ("nhìn", "soi", "để ý", "khoan", "phía sau", "lạ"), "flip_reveal", "meme"),
    ("1f4af.webp", ("chuẩn", "trăm điểm", "xuất sắc", "hết ý", "đúng bài"), "stamp_slam", "reaction"),
    ("2728.webp", ("lung linh", "lộng lẫy", "đẹp", "tươi", "sáng", "chill"), "float_drift", "reaction"),
    ("1f4a5.webp", ("bùng nổ", "đỉnh điểm", "biến cố", "đột ngột", "căng"), "stamp_slam", "meme"),
    ("1f4b8.webp", ("mướn", "thuê phòng", "tốn", "cháy ví", "tiền", "xịn"), "float_drift", "meme"),
    ("1f92a.webp", ("lầy", "bất ổn", "quái", "tự nhiên", "điên", "hài"), "stamp_slam", "meme"),
    ("1f605.webp", ("ngượng", "hên", "xui", "lỡ", "cười trừ", "thôi xong"), "bounce_pop", "reaction"),
    ("1f929.webp", ("mê", "đã", "xịn", "tuyệt vời", "hoa mắt", "wao"), "bounce_pop", "reaction"),
)


_SELECTED_REACTION_FALLBACK_TRIGGERS = (
    "trời ơi", "ủa", "xỉu", "đỉnh", "sốc", "hết hồn", "ngon", "vui", "cười",
    "bất ngờ", "thật", "không thể", "tới luôn", "chốt", "quá trời", "ơi", "luôn",
    "nha", "nè", "đây", "quá", "đi",
)


def reaction_library(mode, sticker_inventory=None, selected_files=None):
    if mode not in ("auto","reaction"):
        return []
    import sticker_studio as ss
    inventory = ss.list_custom_stickers() if sticker_inventory is None else sticker_inventory
    sel_clean = [str(f).strip() for f in (selected_files or []) if str(f).strip() and re.fullmatch(r"[\w.-]+", str(f).strip())]
    if sel_clean:
        sel_set = set(sel_clean)
        items = []
        for item in inventory:
            if item.get("filename") not in sel_set:
                continue
            if item.get("kind") not in ("diecut", "animated"):
                continue
            if item.get("kind") != "diecut" and not item.get("render_video_url"):
                continue
            if not re.fullmatch(r"[\w.-]+", str(item.get("filename") or "")):
                continue
            rx = dict(item.get("reaction") or {})
            rx["enabled"] = True
            rx.setdefault("avoid", "")
            rx.setdefault("motion", "")
            if not str(rx.get("triggers") or "").strip():
                rx["triggers"] = ", ".join(_SELECTED_REACTION_FALLBACK_TRIGGERS)
            if not rx.get("role"):
                rx["role"] = "reaction"
            out_item = {**item, "reaction": rx}
            out_item.setdefault("effect", "bounce_squash")
            items.append(out_item)
        if items:
            return items
    items = [item for item in inventory
             if item.get("reaction",{}).get("enabled") and item["kind"] in ("diecut","animated")
             and (item["kind"]=="diecut" or item.get("render_video_url"))
             and (mode=="auto" or item["reaction"].get("role")!="meme")
             and re.fullmatch(r"[\w.-]+",item["filename"])]
    if len(items) < 6:
        anim_dir = PROJECT_ROOT / "assets" / "animated_stickers"
        for fname, triggers, motion, role in _BUILTIN_REACTION_SEEDS:
            if mode != "auto" and role == "meme":
                continue
            fp = anim_dir / fname
            if fp.is_file():
                items.append({
                    "id": f"builtin_{fp.stem}",
                    "filename": fname,
                    "kind": "animated",
                    "effect": "bounce_squash",
                    "url": f"/assets/animated_stickers/{fname}",
                    "reaction": {
                        "enabled": True,
                        "triggers": ", ".join(triggers),
                        "avoid": "",
                        "motion": motion,
                        "role": role,
                    },
                })
    return items


def _context_cues(cues, ch, start, end, density, captions, library, blocked, history, vibe):
    """Preserve authored shots. Fill free windows only when the local context supports it."""
    length = end-start
    spacing = {"subtle":23,"normal":12,"rich":7,"meme":5}.get(density,12)
    budget = max(1,round(length/spacing))
    def when(c):
        for k in ("at_sec","start_sec"):
            if c.get(k) is not None and start<=float(c[k])<end:
                return float(c[k])
        return start+length*float(c.get("offset_ratio") or .45)
    rows = []
    for r in captions or []:
        if isinstance(r,(list,tuple)) and len(r)>=3 and start<=float(r[0])<end:
            rows.append((float(r[0]),str(r[2])))
    if not rows and not captions:
        for b in ch.get("narration_blocks") or []:
            if isinstance(b,dict) and b.get("anchor_sec") is not None and start<=float(b["anchor_sec"])<end:
                rows.append((float(b["anchor_sec"]),str(b.get("text") or "")))
    rows.sort()
    context = " ".join([str(ch.get("chapter_title","")),str(ch.get("chapter_subtitle","")),vibe,*[t for _,t in rows]]).lower()
    serious = re.search(r"đám giỗ|đám tang|tưởng niệm|tang lễ|qua đời|mất mát|chia buồn|trang nghiêm|funeral|condolence",context)
    if serious:
        library = []
        budget = min(budget,max(1,round(length/23)))
    scheduled = []
    def free(t,d):
        return start+4<=t and t+d<=end-.4 and all(
            t+d+.8<=a or t>=a+dur+.8 for a,dur,_ in scheduled)
    def match(words,text):
        keys = words if isinstance(words, (list, tuple)) else str(words or "").split(",")
        return any(len(str(key).strip())>=2 and re.search(r"(?<!\w)"+re.escape(str(key).strip().lower())+r"(?!\w)",text)
                   for key in keys)
    def add(t,d,c):
        scheduled.append((t,d,dict(c,at_sec=t,duration_sec=d,offset_ratio=(t-start)/length)))
    # Keep explicit visual evidence, never slide an arrow to a later shot.
    for c in sorted(cues,key=when):
        if len(scheduled)>=budget:
            break
        t = when(c)
        d = max(2,min(4.5,float(c.get("duration_sec") or 3.2)))
        if free(t,d) and not any(t<b and t+d>a for a,b in blocked):
            add(t,d,{k:v for k,v in c.items() if k not in ("reactionSrc","micro","motion")})
    choices = []
    evidence = sorted([*rows, *((when(c), str(c.get("label") or ""))
                                 for c in cues if c.get("at_sec") is not None)])
    for t,text in evidence:
        low = text.lower()
        for it in library:
            meta = it["reaction"]
            if (match(meta["triggers"],low) and not match(meta["avoid"],context)
                    and not any(t<b and t+1.65>a for a,b in blocked)):
                choices.append((t,it))
    used = 0
    _react_ratio = 0.65 if density == "meme" else (0.45 if density == "rich" else 0.24)
    _react_gap = 4.5 if density == "meme" else (6.5 if density == "rich" else 10.0)
    reaction_budget = max(1, round(budget * _react_ratio))
    if density in ("rich", "meme") and budget >= 4:
        reaction_budget = max(3 if density == "meme" else 2, reaction_budget)
    # No blind round-robin fallback here: mismatched stickers (e.g. sleeping face on a party shot) hurt quality.
    # Curated, scene-accurate Lottie stickers come from AI-directed `director_cues` in Step 2 -> Step 3 -> Step 4.
    for t,it in choices:
        if used >= reaction_budget:
            break
        if not free(t,1.65):
            continue
        key = it["id"]
        if t-history.get(key,-100)<20 or t-history.get("_last",-100)<_react_gap:
            continue
        if len(scheduled)>=budget:
            break
        meta = it["reaction"]
        src = it.get("render_video_url") or it["url"]
        motion = meta.get("motion") or {"pop_shake":"stamp_slam","float_sway":"float_drift","talk_bob":"flip_reveal",
                    "tape_scrapbook":"snapshot","bounce_squash":"bounce_pop"}.get(it["effect"],"bounce_pop")
        _free_zones = ("top-left", "mid-right", "top-center", "mid-left", "top-right", "lower-mid-right")
        _pidx = int(history.get("_pos_idx", 0))
        add(t,1.65,dict(variant="free_pop",reactionSrc=src.lstrip("/"),motion=motion,
                        position=_free_zones[_pidx % len(_free_zones)]))
        history["_pos_idx"] = _pidx + 1
        history["_side"]=scheduled[-1][2]["position"]
        history[key]=history["_last"]=t
        used+=1
    # Prefer evidenced sound bites. Use the largest open gap first.
    pool = [(t,_pick_context_emoji(text,fallback=" ")) for t,text in rows]
    if not rows:
        pool = [(when(c),str(c.get("emoji") or "")) for c in (ch.get("visual_cues") or []) if isinstance(c,dict)]
    pool = [(t,em) for t,em in pool if em.strip() and free(t,1.45)]
    while len(scheduled)<budget and pool and not serious:
        t,em = max(pool,key=lambda pair:min([pair[0]-start,end-pair[0]]+[abs(pair[0]-a) for a,_,_ in scheduled]))
        pool.remove((t,em))
        if not em.strip() or any(t<b and t+1.45>a for a,b in blocked) or not free(t,1.45) or any(abs(t-a)<spacing*.52 for a,_,_ in scheduled):
            continue
        if any(c.get("emoji")==em and abs(t-a)<16 for a,_,c in scheduled):
            continue
        add(t,1.45,dict(variant="floating_lottie",emoji=em,label="",show_arrow=False,
                         position="top-left" if len(scheduled)%2 else "top-right",micro=True))
    return [cue for _,_,cue in sorted(scheduled,key=lambda x:x[0])]


_RAW_POP_SAFE_ZONES = (
    "top-left",
    "top-right",
    "mid-left",
    "mid-right",
    "top-center",
    "lower-mid-right",
)
_RAW_POP_MOTIONS = ("bounce_pop", "float_drift", "stamp_slam")
_RAW_POP_ALLOW_ASCII = {
    "ok", "okay", "wow", "oh", "omg", "wtf", "yes", "no", "nice", "good",
    "cool", "bro", "hey", "hi", "bye", "stop", "run", "go", "chill", "vibe",
    "boss", "team", "dead", "rip", "fail", "win", "pro", "top", "hot", "fun",
    "lol", "haha", "hehe", "hihi", "ah", "ha", "uh", "um", "yeah", "yep",
    "nope", "wait", "let", "lets", "shot", "cheers", "happy", "party", "drink",
    "game", "play", "truth", "dare", "sorry", "thank", "thanks", "please",
    "one", "two", "three", "ready", "selfie", "photo", "video", "smile", "cute",
    "love", "like", "check", "test", "done", "next", "back", "move", "open",
    "eat", "food", "beer", "wine", "cafe", "tea", "view", "real", "fake", "full",
    "fast", "slow", "big", "lit", "fire", "peak", "slay", "flex", "pov", "vip",
    "boss", "kpi", "hr", "ceo", "yep", "checkin", "review", "bonus", "bonus",
}
_RAW_POP_EXPRESSIVE_RE = re.compile(
    r"(trời ơi|u là trời|ối giời|đỉnh quá|mãi đỉnh|xỉu|cứu với|hết cứu|chết rồi|khoan đã|khoan\b|"
    r"đẹp quá|ngon quá|căng quá|căng thế|nét quá|quá đã|quá đỉnh|tuyệt vời|xịn quá|hú hồn|"
    r"thôi xong|tiêu rồi|toang|lụm|chạy lẹ|đi thôi|dzô|dô nào|ui da|ôi trời|ái chà|"
    r"trời đất|cười xỉu|mắc cười|tức ghê|sợ quá|ghê quá|đã quá|chill quá|vui quá|mlem|"
    r"chuẩn luôn|đúng rồi|lẹ lên|nhanh lên|ngon lành|hết nước chấm)",
    re.IGNORECASE,
)
FULLSCREEN_AE_MUTE_PREFIXES: tuple[str, ...] = (
    "ae_typo_v2_",
    "ae_popout_", "ae_mag_cover_", "ae_polaroid_", "ae_ripped_paper_",
    "ae_neon_hud_", "ae_vhs_rewind_", "ae_film_freeze_", "ae_split_cutout_",
    "ae_comic_halftone_", "ae_glass_receipt_", "ae_dossier_", "ae_viewfinder_",
    "ae_breaking_news_", "ae_scrapbook_", "ae_cinema_letterbox_",
    "ae_flash_compare_", "ae_triptych_", "ae_kinetic_quote_", "ae_glitch_whip_",
)


def _trim_subtitle_interval_against_mute_windows(
    st: float,
    en: float,
    mute_windows: list[tuple[float, float]] | None,
    pad: float = 0.06,
    min_keep: float = 0.32,
) -> list[tuple[float, float]]:
    """Subtract full-screen AE mute windows from a subtitle interval [st, en].

    Prevents spoken captions from rendering on top of full-screen AE headlines even when
    the subtitle midpoint falls slightly outside the AE overlay window.
    """
    if en <= st:
        return []
    if not mute_windows:
        return [(st, en)]
    spans: list[tuple[float, float]] = [(float(st), float(en))]
    for mw in mute_windows:
        if not isinstance(mw, (list, tuple)) or len(mw) < 2:
            continue
        ms = float(mw[0]) - pad
        me = float(mw[1]) + pad
        if me <= ms:
            continue
        next_spans: list[tuple[float, float]] = []
        for a, b in spans:
            if b <= ms or a >= me:
                next_spans.append((a, b))
            else:
                if ms - a > 0.001:
                    next_spans.append((a, ms))
                if b - me > 0.001:
                    next_spans.append((me, b))
        spans = next_spans
        if not spans:
            return []
    orig_dur = max(0.01, float(en) - float(st))
    kept_dur = sum(b - a for a, b in spans)
    if kept_dur < orig_dur * 0.35:
        return []
    return [(round(a, 3), round(b, 3)) for a, b in spans if (b - a) >= min_keep]


def filter_reusable_ae_overlays(
    cached_overlays: list[dict[str, Any]] | None,
    invalidated_windows: list[tuple[float, float]] | None = None,
    margin_sec: float = 0.5,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split cached AE overlay entries into (kept_ae, dropped_ae) relative to invalidated_windows."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    wins: list[tuple[float, float]] = []
    for w in invalidated_windows or []:
        if isinstance(w, (list, tuple)) and len(w) >= 2:
            try:
                ws, we = float(w[0]), float(w[1])
                if we > ws:
                    wins.append((ws - margin_sec, we + margin_sec))
            except (TypeError, ValueError):
                continue
    for ov in cached_overlays or []:
        if not isinstance(ov, dict):
            continue
        p_raw = ov.get("path")
        if not p_raw:
            continue
        p_obj = Path(p_raw)
        fname = p_obj.name
        if not (fname.startswith("ae_") or any(fname.startswith(pfx) for pfx in FULLSCREEN_AE_MUTE_PREFIXES)):
            continue
        try:
            if not p_obj.is_file() or p_obj.stat().st_size <= 600:
                continue
        except OSError:
            continue
        try:
            st_s = float(ov.get("start_sec") or 0.0)
            dur_s = float(ov.get("duration_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        if dur_s <= 0.1:
            continue
        en_s = st_s + dur_s
        if any(st_s < we and en_s > ws for ws, we in wins):
            dropped.append(ov)
        else:
            kept.append(ov)
    return kept, dropped
_RAW_POP_SERIOUS_RE = re.compile(
    r"đám giỗ|đám tang|tưởng niệm|tang lễ|qua đời|mất mát|chia buồn|trang nghiêm|funeral|condolence",
    re.IGNORECASE,
)
_RAW_POP_BAD_ASCII_RE = re.compile(r"\b[b-df-hj-np-tv-z]{3,}\b", re.IGNORECASE)
_RAW_POP_VIET_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]",
    re.IGNORECASE,
)


def _normalize_raw_speech_pops_mode(val: Any) -> str:
    m = str(val or "auto").strip().lower()
    return m if m in ("off", "auto", "rich") else "auto"


def _load_global_banned_words_list() -> list[str]:
    candidates = [
        PROJECT_ROOT / "global_banned_words.json",
        Path(__file__).resolve().parent.parent / "global_banned_words.json",
    ]
    for p in candidates:
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return [str(x).strip().lower() for x in data if str(x).strip()]
                if isinstance(data, dict):
                    words = data.get("words") or data.get("banned_words") or []
                    if isinstance(words, list):
                        return [str(x).strip().lower() for x in words if str(x).strip()]
            except Exception:
                return []
    return []


def _is_clean_raw_quote(text: str, banned_words: list[str] | None = None) -> tuple[bool, float, str]:
    """Strict hygiene filter for raw Whisper Vietnamese speech quotes (no avg_logprob available)."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    cleaned = cleaned.strip("\"'“”‘’()[]{}—–- ")
    if not cleaned or len(cleaned) < 6 or len(cleaned) > 42:
        return False, 0.0, ""
    if re.search(r"[^\w\sÀ-ỹ.,!?…'’-]", cleaned):
        return False, 0.0, ""
    if re.search(r"(.)\1{3,}", cleaned.lower()):
        return False, 0.0, ""
    if re.search(r"\s+[?!,]|,\s*[?!]", cleaned):
        return False, 0.0, ""
    words = [w.strip(".,!?…'’-") for w in cleaned.split() if w.strip(".,!?…'’-")]
    if len(words) < 2 or len(words) > 7:
        return False, 0.0, ""
    if len(words) <= 3 and "," in cleaned:
        return False, 0.0, ""
    low = cleaned.lower()
    low_words = [w.lower() for w in words]
    # Reject banned words
    if banned_words:
        for bw in banned_words:
            bwl = str(bw or "").strip().lower()
            if len(bwl) >= 2 and re.search(r"(?<!\w)" + re.escape(bwl) + r"(?!\w)", low):
                return False, 0.0, ""
    # Reject adjacent duplicate words (e.g. "cho cho") or repeated long words ("giảm ... giảm ...")
    for i in range(len(low_words) - 1):
        if low_words[i] == low_words[i + 1]:
            return False, 0.0, ""
    counts: dict[str, int] = {}
    for w in low_words:
        counts[w] = counts.get(w, 0) + 1
        if len(w) >= 3 and counts[w] >= 2 and w not in ("quá", "thật", "rất", "hơi", "lên", "đi"):
            return False, 0.0, ""
    # Reject digits-only or garbled ASCII tokens (e.g. Whisper hallucinating "ils")
    ascii_bad_count = 0
    for w in words:
        if any(ch.isdigit() for ch in w):
            return False, 0.0, ""
        if w.isascii():
            wl = w.lower()
            if _RAW_POP_BAD_ASCII_RE.search(wl) and wl not in _RAW_POP_ALLOW_ASCII:
                return False, 0.0, ""
            if len(wl) >= 3 and wl not in _RAW_POP_ALLOW_ASCII and not re.fullmatch(
                r"(b|c|ch|d|g|gh|gi|h|k|kh|l|m|n|ng|ngh|nh|p|ph|qu|r|s|t|th|tr|v|x)?[aeiouy]{1,3}(c|ch|i|m|n|ng|nh|o|p|t|u|y)?",
                wl,
            ):
                ascii_bad_count += 1
        elif not _RAW_POP_VIET_DIACRITIC_RE.search(w):
            # Non-ASCII word without standard Vietnamese diacritics
            return False, 0.0, ""
    if ascii_bad_count >= 1:
        return False, 0.0, ""
    # Score expressiveness
    score = 0.0
    if "!" in cleaned:
        score += 1.8
    if "?" in cleaned:
        score += 1.3
    if _RAW_POP_EXPRESSIVE_RE.search(cleaned):
        score += 2.0
    if 3 <= len(words) <= 5:
        score += 0.8
    elif len(words) == 2:
        score += 0.3
    if _RAW_POP_VIET_DIACRITIC_RE.search(cleaned):
        score += 0.4
    # Penalize trailing filler / incomplete fragments
    if low_words[-1] in ("và", "của", "cho", "với", "mà", "thì", "là", "bị", "được", "đang", "sẽ"):
        score -= 1.0
    # Slight penalty if mostly unaccented Vietnamese
    accent_ratio = sum(1 for w in words if _RAW_POP_VIET_DIACRITIC_RE.search(w)) / max(1, len(words))
    if accent_ratio < 0.25 and not _RAW_POP_EXPRESSIVE_RE.search(cleaned):
        score -= 0.8
    # Require genuine expressive cue (punctuation or expressive phrase), not just plain short fragments
    has_cue = bool("!" in cleaned or "?" in cleaned or _RAW_POP_EXPRESSIVE_RE.search(cleaned))
    disp = cleaned[0].upper() + cleaned[1:] if cleaned else cleaned
    return (has_cue and score >= 1.5), round(score, 2), disp


def _extract_raw_speech_pop_candidates(
    plan: dict[str, Any],
    clip_audio_mode: str = "auto_duck",
    captions: list[Any] | None = None,
    banned_words: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract clean, non-muted, full-sentence raw speech quote candidates mapped to current timeline."""
    cam = str(clip_audio_mode or "auto_duck").strip().lower()
    if cam in ("off", "mute", "muted", "none"):
        return []
    bw = _load_global_banned_words_list() if banned_words is None else banned_words
    cap_rows: list[tuple[float, set[str]]] = []
    for r in captions or []:
        if isinstance(r, (list, tuple)) and len(r) >= 3:
            c_t = float(r[0] or 0.0)
            c_words = {w.strip(".,!?…'’-").lower() for w in str(r[2] or "").split() if len(w.strip(".,!?…'’-")) >= 2}
            if c_words:
                cap_rows.append((c_t, c_words))

    seen_texts: set[str] = set()
    cands: list[dict[str, Any]] = []
    for seg in (plan or {}).get("segments") or []:
        if not isinstance(seg, dict):
            continue
        if seg.get("is_overview") or seg.get("is_trailer"):
            continue
        if seg.get("muted") or seg.get("audio_disabled"):
            continue
        items = seg.get("speech_items")
        if not isinstance(items, list) or not items:
            continue
        seg_tl = float(seg.get("timeline_start") or 0.0)
        for it in items:
            if not isinstance(it, dict) or not it.get("full"):
                continue
            rel_s = float(it.get("rel_start") or 0.0)
            rel_e = float(it.get("rel_end") or rel_s)
            dur = rel_e - rel_s
            if dur < 0.4 or dur > 3.6:
                continue
            ok, score, disp = _is_clean_raw_quote(str(it.get("text") or ""), bw)
            if not ok:
                continue
            low_key = disp.lower().strip(".,!?… ")
            if low_key in seen_texts:
                continue
            tl_s = round(seg_tl + rel_s, 2)
            tl_e = round(seg_tl + rel_e, 2)
            # Skip if overlapping AI caption says almost the same words
            q_words = {w.strip(".,!?…'’-").lower() for w in disp.split() if len(w.strip(".,!?…'’-")) >= 2}
            if q_words and any(
                abs(ct - tl_s) <= 2.0 and len(q_words & cw) / max(1, len(q_words)) >= 0.6
                for ct, cw in cap_rows
            ):
                continue
            seen_texts.add(low_key)
            cands.append({
                "id": f"RQ{len(cands) + 1}",
                "at_sec": tl_s,
                "end_sec": tl_e,
                "raw_dur": round(dur, 2),
                "text": disp,
                "score": score,
            })
    cands.sort(key=lambda x: (-x["score"], x["at_sec"]))
    return cands


def _select_raw_speech_pop_events(
    plan: dict[str, Any],
    mode: str = "auto",
    clip_audio_mode: str = "auto_duck",
    captions: list[Any] | None = None,
    blocked: list[tuple[float, float]] | None = None,
    total_dur: float = 0.0,
    main_st: float = 0.0,
    main_en: float = 0.0,
    ai_picks: list[str] | None = None,
    vibe: str = "",
    banned_words: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Select well-spaced raw speech pop-up quote events avoiding blocked windows and serious contexts."""
    eff_mode = _normalize_raw_speech_pops_mode(mode)
    if eff_mode == "off":
        return [], 0
    if _RAW_POP_SERIOUS_RE.search(str(vibe or "")):
        return [], 0
    cands = _extract_raw_speech_pop_candidates(
        plan, clip_audio_mode=clip_audio_mode, captions=captions, banned_words=banned_words
    )
    cand_count = len(cands)
    if not cands:
        return [], 0
    eff_main_en = float(main_en or total_dur or 120.0)
    eff_total_dur = float(total_dur or eff_main_en)
    span = max(30.0, eff_main_en - float(main_st or 0.0))
    if eff_mode == "rich":
        max_count = max(4, min(7, int(round(span / 20.0))))
        min_gap = 8.0
        min_score = 2.0
    else:
        max_count = max(2, min(4, int(round(span / 35.0))))
        min_gap = 12.0
        min_score = 3.8

    pick_norm = {str(p or "").strip().lower().strip(".,!?… ") for p in (ai_picks or []) if str(p or "").strip()}
    pick_ids = {str(p or "").strip().upper() for p in (ai_picks or []) if str(p or "").strip().upper().startswith("RQ")}

    ranked: list[dict[str, Any]] = []
    for c in cands:
        is_picked = bool(
            c["id"].upper() in pick_ids
            or c["text"].lower().strip(".,!?… ") in pick_norm
        )
        if not is_picked:
            if c["score"] < min_score:
                continue
            # Without AI confirmation in `auto`, require a genuine expressive phrase or `!`
            if eff_mode == "auto" and not ("!" in c["text"] or _RAW_POP_EXPRESSIVE_RE.search(c["text"])):
                continue
        ranked.append({**c, "picked": is_picked})
    ranked.sort(key=lambda x: (0 if x["picked"] else 1, -x["score"], x["at_sec"]))

    block_list = list(blocked or [])
    hi_bound = min(eff_main_en - 4.0, eff_total_dur - 5.5)
    lo_bound = float(main_st or 0.0) + 4.0
    chosen: list[dict[str, Any]] = []
    for item in ranked:
        if len(chosen) >= max_count:
            break
        at_s = float(item["at_sec"])
        dur_s = round(min(2.1, max(1.5, float(item["raw_dur"]) + 0.55)), 2)
        if at_s < lo_bound or at_s + dur_s > hi_bound:
            continue
        if any(at_s < b + 0.35 and at_s + dur_s > a - 0.35 for a, b in block_list):
            continue
        if any(abs(at_s - float(prev["at_sec"])) < min_gap for prev in chosen):
            continue
        idx = len(chosen)
        chosen.append({
            "id": item["id"],
            "at_sec": round(at_s, 2),
            "duration_sec": dur_s,
            "text": item["text"],
            "score": item["score"],
            "picked": bool(item["picked"]),
            "position": _RAW_POP_SAFE_ZONES[idx % len(_RAW_POP_SAFE_ZONES)],
            "motion": _RAW_POP_MOTIONS[idx % len(_RAW_POP_MOTIONS)],
        })
    chosen.sort(key=lambda x: x["at_sec"])
    for idx, ev in enumerate(chosen):
        ev["position"] = _RAW_POP_SAFE_ZONES[idx % len(_RAW_POP_SAFE_ZONES)]
        ev["motion"] = _RAW_POP_MOTIONS[idx % len(_RAW_POP_MOTIONS)]
    return chosen, cand_count


def _extract_clip_hhmm(source_name: str) -> str:
    """Extract real HH:MM clock time from filenames like DJI_20261218_152705_907_video.MOV."""
    s = str(source_name or "")
    m = re.search(r"20\d{6}[_-](\d{2})(\d{2})\d{2}", s)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"
    return ""


def _display_speaker_name(raw_name: str, fallback: str = "") -> str:
    """Strip parenthetical persona notes like '(em trai hàng xóm)' for clean on-video display only."""
    raw = str(raw_name or "").strip()
    cleaned = re.sub(r"\s*\([^)]*\)", "", raw).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -·,;")
    chosen = cleaned or raw or str(fallback or "").strip()
    return chosen[:14].strip()


def _build_chat_duo_events(
    speaker_windows: list[Any] | None,
    caption_sentences: list[Any] | None,
    dialogue_cast: dict[str, Any] | None,
    blocked: list[tuple[float, float]],
    lo_t: float,
    hi_t: float,
    max_count: int = 3,
) -> list[dict[str, Any]]:
    """Pair back-to-back short lines from 2 distinct speakers into iMessage-style chat pop events."""
    if not speaker_windows or not caption_sentences or max_count <= 0:
        return []
    cast = dialogue_cast if isinstance(dialogue_cast, dict) else {}
    slot_names = [
        _display_speaker_name((cast.get(k) or {}).get("name"), fallback=f"Bạn {k}")
        for k in "ABCD"
    ]
    rows: list[tuple[float, float, int, str]] = []
    for sw in speaker_windows:
        if not isinstance(sw, (list, tuple)) or len(sw) < 3:
            continue
        st, en, sl = float(sw[0] or 0.0), float(sw[1] or 0.0), int(sw[2] or 0)
        if sl < 0 or sl >= 4:
            continue
        cap_txt = ""
        for cs in caption_sentences:
            if isinstance(cs, (list, tuple)) and len(cs) >= 3 and abs(float(cs[0] or 0.0) - st) <= 0.35:
                cap_txt = re.sub(r"\s+", " ", str(cs[2] or "")).strip()
                break
        if cap_txt and 2 <= len(cap_txt.split()) <= 10:
            rows.append((st, en, sl, cap_txt[:48]))
    rows.sort(key=lambda x: x[0])
    events: list[dict[str, Any]] = []
    last_t = -99.0
    for i in range(len(rows) - 1):
        if len(events) >= max_count:
            break
        st1, en1, sl1, t1 = rows[i]
        st2, _, sl2, t2 = rows[i + 1]
        if sl1 == sl2 or (st2 - en1) > 1.8:
            continue
        if st1 < lo_t or st1 + 2.6 > hi_t or (st1 - last_t) < 28.0:
            continue
        if any(st1 < b + 0.3 and st1 + 2.6 > a - 0.3 for a, b in blocked):
            continue
        events.append({
            "at_sec": round(st1, 2),
            "duration_sec": 2.6,
            "position": "top-left" if len(events) % 2 == 0 else "top-right",
            "msg1": f"{slot_names[sl1]}::{t1}",
            "msg2": f"{slot_names[sl2]}::{t2}",
        })
        last_t = st1
    return events


def _select_condensed_photo_cards(
    cards: list[dict[str, Any]] | None,
    total_dur: float,
) -> list[dict[str, Any]]:
    """Keep photo overlays editorial on <=68s videos by sampling up to 4 evenly spaced cards."""
    items = list(cards or [])
    if not items:
        return []
    if float(total_dur or 0.0) <= 68.0 and len(items) > 4:
        n = len(items)
        indices = [round(i * (n - 1) / 3) for i in range(4)]
        return [items[idx] for idx in indices]
    return items[:8]


def render_vlog_remotion_overlays(
    plan: dict[str, Any],
    chapter_script: dict[str, Any],
    out_dir: Path,
    aspect_ratio: str = "16:9",
    channel_name: str = "VLOG JOURNAL",
    sticker_density: str = "normal",
    sticker_style: str = "pill_minimal",
    sticker_reactions: str = "off",
    disclaimer_text: str = "",
    skip_intro_overlay: bool = False,
    series_badge: str = "",
    speaker_windows: list[Any] | None = None,
    speaker_badge_style: str = "arrow_handdrawn",
    speaker_a_sticker: str = "",
    speaker_b_sticker: str = "",
    cancel_event: Any = None,
    resource_cb: Any = None,
    progress_cb: Any = None,
    caption_sentences: list[Any] | None = None,
    sticker_inventory: list[dict[str, Any]] | None = None,
    raw_speech_pops: str = "auto",
    clip_audio_mode: str = "auto_duck",
    raw_speech_pops_stats: dict[str, Any] | None = None,
    director_cues: list[dict[str, Any]] | None = None,
    director_stats: dict[str, Any] | None = None,
    photo_cards: list[dict[str, Any]] | None = None,
    photo_cards_dir: Path | None = None,
    project_root: Path | None = None,
    face_privacy_cfg: dict[str, Any] | None = None,
    reaction_sticker_files: list[str] | None = None,
    reuse_ae_overlays: list[dict[str, Any]] | None = None,
    invalidated_windows: list[tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """Render transparent Remotion WebM overlays for VlogIntro, VlogChapterCards, VlogStickers, and VlogOutro."""
    npx, browser_exe = _find_remotion_tools()
    if not npx or not (DIR_REMOTION / "src" / "Root.tsx").exists():
        return []
    _sync_lottie_stickers_to_remotion_public()

    vd = chapter_script.get("visual_direction") if isinstance(chapter_script.get("visual_direction"), dict) else {}
    title_style = str(vd.get("title_style") or "cinematic_glass")
    accent_color = str(vd.get("accent_color") or "#F59E0B")

    out_dir.mkdir(parents=True, exist_ok=True)
    is_portrait = aspect_ratio != "16:9"
    # Render Remotion overlays at crisp 1080p/1920x1080 for 1080p/2K/4K, or scaled 360p/480p for fast draft review
    ov_w, ov_h = (1080, 1920) if is_portrait else (1920, 1080)
    target_res = plan.get("target_resolution") or [ov_w, ov_h]
    _min_res_dim = min(int(target_res[0] or ov_w), int(target_res[1] or ov_h))
    remotion_scale = "0.5" if _min_res_dim <= 480 else ""
    total_dur = float(plan.get("target_duration_sec") or 300.0)
    overlays: list[dict[str, Any]] = []

    entry_arg = None

    def bundle_entry():
        bundle_dir = out_dir / "_bundle"
        entry_arg = "src/index.ts"
        try:
            b_proc = subprocess.run(
                [npx, "remotion", "bundle", "src/index.ts", "--out-dir", str(bundle_dir), "--log=error"],
                cwd=str(DIR_REMOTION),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            if b_proc.returncode == 0 and (bundle_dir / "index.html").exists():
                entry_arg = str(bundle_dir)
        except Exception:
            pass
        return entry_arg

    _batch_queue: list[dict[str, Any]] = []
    _batch_script = DIR_REMOTION / "scripts" / "batch_render.mjs"
    _use_batch_renderer = bool(_batch_script.is_file() and shutil.which("node"))

    def _render_remotion_batch(jobs: list[dict[str, Any]]) -> dict[str, bool]:
        """Render queued Remotion overlays using ONE persistent Chromium browser instance."""
        nonlocal entry_arg
        if not jobs or not _use_batch_renderer:
            return {}
        if entry_arg is None:
            entry_arg = bundle_entry()
        node_bin = shutil.which("node") or "node"
        rem_limits = {}
        try:
            from resource_governor import get_effective_limits as _rg_limits
            rem_limits = _rg_limits(is_nvenc=False)
        except Exception:
            try:
                from scripts.resource_governor import get_effective_limits as _rg_limits
                rem_limits = _rg_limits(is_nvenc=False)
            except Exception:
                pass
        rem_conc = int(rem_limits.get("remotion_concurrency") or 2)
        if resource_cb:
            resource_cb(stage="Remotion · batch GPU/CPU", mode=rem_limits.get("effective_mode"), workers=rem_conc, encoder="VP9")
        manifest_path = out_dir / "_remotion_batch_manifest.json"
        manifest = {
            "serveUrl": str(entry_arg),
            "browserExecutable": browser_exe or None,
            "concurrency": rem_conc,
            "jobs": [
                {
                    "id": j["comp_id"],
                    "output": str(j["out_webm"]),
                    "props": j["props_dict"],
                    "scale": remotion_scale or None,
                    "gl": "angle" if j["comp_id"] == "VlogAe3DPropBadge" else None,
                }
                for j in jobs
            ],
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        ok_map: dict[str, bool] = {}
        _stop_watch = None
        _watch_thread = None
        _total_jobs = len(jobs)
        _out_paths = [Path(j["out_webm"]) for j in jobs]
        def _count_done() -> int:
            c = 0
            for _op in _out_paths:
                try:
                    if _op.exists() and _op.stat().st_size > 600:
                        c += 1
                except OSError:
                    pass
            return c
        if callable(progress_cb) and _total_jobs > 0:
            import threading as _ov_th
            _stop_watch = _ov_th.Event()
            _last_done = [-1]
            def _emit(cnt: int) -> None:
                if cnt != _last_done[0]:
                    _last_done[0] = cnt
                    try:
                        progress_cb(cnt, _total_jobs)
                    except Exception:
                        pass
            _emit(0)
            def _watch_loop() -> None:
                while not _stop_watch.wait(0.8):
                    _emit(_count_done())
            _watch_thread = _ov_th.Thread(target=_watch_loop, daemon=True)
            _watch_thread.start()
        try:
            proc = _run_cancellable_subprocess(
                [node_bin, str(_batch_script), str(manifest_path)],
                cancel_event=cancel_event,
                cwd=str(DIR_REMOTION),
                timeout=max(300, len(jobs) * 45),
            )
            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
                if line.startswith("BATCH_RESULT:"):
                    try:
                        parsed = json.loads(line[len("BATCH_RESULT:"):])
                        for item in parsed.get("results") or []:
                            if item.get("output"):
                                ok_map[str(item["output"])] = bool(item.get("ok"))
                    except Exception:
                        pass
            print(f"[Remotion Batch v96] {sum(1 for v in ok_map.values() if v)}/{len(jobs)} overlays rendered in 1 browser session.", flush=True)
        except Exception as exc:
            if "PIPELINE_CANCELLED" in str(exc):
                raise
            print(f"[Remotion Batch v96 WARN] fallback to per-overlay render ({exc})", flush=True)
        finally:
            if _stop_watch is not None:
                _stop_watch.set()
            if _watch_thread is not None:
                _watch_thread.join(timeout=1.5)
            if callable(progress_cb) and _total_jobs > 0:
                try:
                    progress_cb(_count_done(), _total_jobs)
                except Exception:
                    pass
            manifest_path.unlink(missing_ok=True)
        return ok_map

    def _flush_batch_queue() -> None:
        if not _batch_queue:
            return
        pending = list(_batch_queue)
        _batch_queue.clear()
        total_p = len(pending)
        if callable(progress_cb) and total_p > 0:
            try:
                progress_cb(0, total_p)
            except Exception:
                pass
        if total_p >= 2 and _use_batch_renderer:
            _render_remotion_batch(pending)
        # Reconcile results & fallback to single npx render for any missed overlay
        for j in pending:
            out_webm = j["out_webm"]
            if out_webm.exists() and out_webm.stat().st_size > 600:
                continue
            _render_one_immediate(
                j["comp_id"], j["props_dict"], j["filename"],
                j["start_sec"], j["dur_sec"], j["loop_windows"], append_entry=False,
            )
            if callable(progress_cb) and total_p > 0:
                try:
                    done_now = sum(1 for _jj in pending if _jj["out_webm"].exists() and _jj["out_webm"].stat().st_size > 600)
                    progress_cb(done_now, total_p)
                except Exception:
                    pass
        overlays[:] = [ov for ov in overlays if Path(ov["path"]).exists() and Path(ov["path"]).stat().st_size > 600]

    def _cleanup_stale_remotion_tmp() -> None:
        """Prune stale temporary overlay/cache folders (>12h/_ae_popouts_tmp, >24h/_render_resume_cache)."""
        try:
            now_ts = time.time()
            tmp_root = DIR_REMOTION / "public" / "_ae_popouts_tmp"
            if tmp_root.is_dir():
                for child in tmp_root.iterdir():
                    if child.is_dir() and (now_ts - child.stat().st_mtime) > 12 * 3600:
                        shutil.rmtree(child, ignore_errors=True)
            proj_parent = out_dir.parent.parent.parent if out_dir.parent.parent.parent.is_dir() else None
            if proj_parent and proj_parent.name == "projects":
                for rc in proj_parent.glob("*/04_workspace/_render_resume_cache"):
                    if rc.is_dir() and (now_ts - rc.stat().st_mtime) > 24 * 3600:
                        shutil.rmtree(rc, ignore_errors=True)
        except Exception:
            pass

    def _render_one_immediate(
        comp_id: str,
        props_dict: dict[str, Any],
        filename: str,
        start_sec: float,
        dur_sec: float = 4.0,
        loop_windows: list[list[float]] | None = None,
        *,
        append_entry: bool = True,
    ) -> None:
        nonlocal entry_arg
        props_file = out_dir / f"{Path(filename).stem}_props.json"
        out_webm = out_dir / filename
        if dur_sec <= 0 or start_sec + dur_sec <= 0:
            return
        props_json = json.dumps(props_dict, ensure_ascii=False)
        if (out_webm.exists() and out_webm.stat().st_size > 600 and props_file.is_file()
                and props_file.read_bytes() == props_json.encode("utf-8")):
            if append_entry:
                ov_entry: dict[str, Any] = {
                    "path": out_webm,
                    "start_sec": round(max(0.0, start_sec), 2),
                    "duration_sec": round(max(0.5, dur_sec), 2),
                }
                if loop_windows:
                    ov_entry["loop_windows"] = loop_windows
                overlays.append(ov_entry)
            return
        if entry_arg is None:
            entry_arg = bundle_entry()
        out_webm.unlink(missing_ok=True)
        props_file.write_text(props_json, encoding="utf-8")
        part_webm = out_webm.with_suffix(".part.webm")
        part_webm.unlink(missing_ok=True)
        rem_limits = {}
        try:
            from resource_governor import get_effective_limits as _rg_limits
            rem_limits = _rg_limits(is_nvenc=False)
        except Exception:
            try:
                from scripts.resource_governor import get_effective_limits as _rg_limits
                rem_limits = _rg_limits(is_nvenc=False)
            except Exception:
                pass
        rem_conc = int(rem_limits.get("remotion_concurrency") or 2)
        if resource_cb:
            resource_cb(stage="Remotion · đồ họa", mode=rem_limits.get("effective_mode"), workers=rem_conc, encoder="VP9")
        cmd = [
            npx,
            "remotion",
            "render",
            entry_arg,
            comp_id,
            str(part_webm),
            f"--props={props_file}",
            "--image-format=png",
            "--codec=vp9",
            "--pixel-format=yuva420p",
            f"--concurrency={rem_conc}",
        ]
        if remotion_scale:
            cmd.append(f"--scale={remotion_scale}")
        if comp_id == "VlogAe3DPropBadge":
            cmd.append("--gl=angle")
        if browser_exe:
            cmd.append(f"--browser-executable={browser_exe}")
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("PIPELINE_CANCELLED")
        try:
            proc = _run_cancellable_subprocess(
                cmd,
                cancel_event=cancel_event,
                cwd=str(DIR_REMOTION),
                timeout=180,
            )
            if proc.returncode == 0 and part_webm.exists() and part_webm.stat().st_size > 600:
                _safe_replace(str(part_webm), str(out_webm))
                if append_entry:
                    ov_entry_new: dict[str, Any] = {
                        "path": out_webm,
                        "start_sec": round(max(0.0, start_sec), 2),
                        "duration_sec": round(max(0.5, dur_sec), 2),
                    }
                    if loop_windows:
                        ov_entry_new["loop_windows"] = loop_windows
                    overlays.append(ov_entry_new)
            else:
                part_webm.unlink(missing_ok=True)
                err_tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-300:]
                print(f"[LongForm Remotion WARN] {comp_id} failed ({proc.returncode}): {err_tail}")
        except Exception as exc:
            part_webm.unlink(missing_ok=True)
            if "PIPELINE_CANCELLED" in str(exc):
                raise
            print(f"[LongForm Remotion] Skip {comp_id} ({exc})")

    def _render_one(
        comp_id: str,
        props_dict: dict[str, Any],
        filename: str,
        start_sec: float,
        dur_sec: float = 4.0,
        loop_windows: list[list[float]] | None = None,
    ) -> None:
        if dur_sec <= 0 or start_sec + dur_sec <= 0:
            return
        if not _use_batch_renderer:
            _render_one_immediate(comp_id, props_dict, filename, start_sec, dur_sec, loop_windows)
            return
        props_file = out_dir / f"{Path(filename).stem}_props.json"
        out_webm = out_dir / filename
        props_json = json.dumps(props_dict, ensure_ascii=False)
        ov_entry: dict[str, Any] = {
            "path": out_webm,
            "start_sec": round(max(0.0, start_sec), 2),
            "duration_sec": round(max(0.5, dur_sec), 2),
        }
        if loop_windows:
            ov_entry["loop_windows"] = loop_windows
        if (out_webm.exists() and out_webm.stat().st_size > 600 and props_file.is_file()
                and props_file.read_bytes() == props_json.encode("utf-8")):
            overlays.append(ov_entry)
            return
        out_webm.unlink(missing_ok=True)
        props_file.write_text(props_json, encoding="utf-8")
        overlays.append(ov_entry)
        _batch_queue.append({
            "comp_id": comp_id,
            "props_dict": props_dict,
            "filename": filename,
            "out_webm": out_webm,
            "start_sec": start_sec,
            "dur_sec": dur_sec,
            "loop_windows": loop_windows,
        })

    # 1. Intro Card & Boxless Aesthetic Overview Hook Title
    ov_win_plan = plan.get("overview_window")
    _has_ov_hook = bool(
        isinstance(ov_win_plan, (list, tuple))
        and len(ov_win_plan) == 2
        and float(ov_win_plan[1]) > float(ov_win_plan[0]) + 0.8
    )
    _has_cover_photo = bool(
        photo_cards and photo_cards_dir and Path(photo_cards_dir).is_dir()
        and any(isinstance(_cpc, dict) and _cpc.get("enabled", True) and bool(_cpc.get("use_as_cover")) for _cpc in photo_cards)
    )
    _ov_mode_top = str(plan.get("overview_mode") or "").strip().lower()
    if _has_ov_hook and not _has_cover_photo and _ov_mode_top not in ("ae_hook_intro", "mihu_brand_intro"):
        _ov_s, _ov_e = float(ov_win_plan[0]), float(ov_win_plan[1])
        _ov_mode = str(plan.get("overview_mode") or "flash_cut").strip().lower()
        _ov_lbl = _clip_words(str(chapter_script.get("hook_headline") or chapter_script.get("video_title") or "HIGHLIGHT").strip(), 46)
        _ov_sub = _clip_words(str(chapter_script.get("video_subtitle") or "").strip(), 60)
        _ov_dur = round(max(1.5, min(4.2, _ov_e - _ov_s - 0.08)), 2)
        _sr_bible_ov = _sd.get_vibe_showrunner_bible(str(vd.get("content_vibe") or ""))
        _ch_dir_ov = chapter_script.get("channel_direction") if isinstance(chapter_script.get("channel_direction"), dict) else {}
        _ov_vibe_style = str(_ch_dir_ov.get("hook_style") or _sr_bible_ov.get("hook_style") or "meme_pop")
        _ov_ch_badge = str(_ch_dir_ov.get("hud_tag") or _sr_bible_ov.get("default_hud_tag") or "")
        _render_one(
            "VlogHookTitle",
            {
                "title": _ov_lbl,
                "subtitle": _ov_sub,
                "mode": _ov_mode,
                "accentColor": accent_color,
                "vibeStyle": _ov_vibe_style,
                "channelBadge": _ov_ch_badge,
                "durationSec": _ov_dur,
                "width": ov_w,
                "height": ov_h,
                "aspectRatio": aspect_ratio,
                "ui_v": 6,
            },
            "ov_hook_overlay.webm",
            round(_ov_s + 0.08, 2),
            _ov_dur,
        )

    main_win = plan.get("main_window") or [0.0, total_dur]
    main_st = float(main_win[0])
    main_en = float(main_win[1])
    intro_start = round(main_st + 0.2, 2)
    _fast_intro = str(vd.get("content_vibe") or "").strip() in (
        "pov_comedy", "vlog_genz", "creative_internet", "couple_debate", "rpg_quest",
    ) or str(vd.get("pacing_preset") or "").strip().lower() in ("nonstop", "turbo")
    # Collect up to 2 real photos from photo_cards for dynamic magazine/tabloid intro layouts
    _intro_photos_rel: list[str] = []
    if photo_cards_dir and Path(photo_cards_dir).is_dir() and photo_cards:
        _pc_dir_in = Path(photo_cards_dir)
        _safe_in_bucket = re.sub(r"[^a-zA-Z0-9_-]", "_", _pc_dir_in.parent.parent.name or "proj")[:48]
        _pub_in_dir = DIR_REMOTION / "public" / "_photo_cards_tmp" / _safe_in_bucket
        _pub_in_dir.mkdir(parents=True, exist_ok=True)
        for _ipc in photo_cards:
            if not isinstance(_ipc, dict) or not _ipc.get("enabled", True):
                continue
            _ifn = Path(str(_ipc.get("filename") or "")).name
            _isrc = _pc_dir_in / _ifn
            if not _ifn or not _isrc.is_file():
                continue
            try:
                _idst = _pub_in_dir / _ifn
                if not _idst.exists() or _idst.stat().st_size != _isrc.stat().st_size:
                    shutil.copy2(_isrc, _idst)
                _intro_photos_rel.append(f"_photo_cards_tmp/{_safe_in_bucket}/{_ifn}")
                if len(_intro_photos_rel) >= 2:
                    break
            except Exception:
                pass
    _vibe_in_sig = VIBE_VISUAL_SIGNATURES.get(str(vd.get("content_vibe") or "").strip().lower()) or {}
    _raw_in_pool = tuple(_vibe_in_sig.get("intro_pool") or ())
    if _raw_in_pool:
        _intro_pool = tuple(
            p for p in _raw_in_pool if p != "magazine_photo" or _intro_photos_rel
        ) or ("kinetic_slam",)
    else:
        _intro_pool = (
            ("magazine_photo", "kinetic_slam", "tabloid_stamp")
            if _intro_photos_rel
            else ("kinetic_slam", "tabloid_stamp")
        )
    if _fast_intro or _raw_in_pool:
        # Hash by script identity (NOT time.time_ns()) so 16:9 and 9:16 of the same render ALWAYS share the same intro layout
        import hashlib as _ih
        _il_key = f"{chapter_script.get('video_title') or ''}|{chapter_script.get('video_subtitle') or ''}|{vd.get('content_vibe') or ''}"
        _il_idx = int(_ih.md5(_il_key.encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
        _intro_layout = _intro_pool[_il_idx % len(_intro_pool)]
    else:
        _intro_layout = "classic"
    if (
        not _has_ov_hook
        and str(vd.get("content_vibe") or "").strip().lower() in ("pov_comedy", "vlog_genz", "couple_debate")
        and _intro_layout == "classic"
    ):
        _intro_layout = "kinetic_slam"
    intro_dur = (
        2.3 if _intro_layout == "magazine_photo"
        else 2.2 if _intro_layout == "kinetic_grid_meme"
        else 2.1 if _intro_layout == "tabloid_stamp"
        else (2.4 if not _has_ov_hook else 2.0) if _intro_layout == "kinetic_slam"
        else 4.5
    )
    _eff_skip_intro = bool(skip_intro_overlay) or _has_ov_hook
    intro_end = (intro_start + intro_dur) if not _eff_skip_intro else main_st
    if not _eff_skip_intro:
        _render_one(
            "VlogIntro",
            {
                "title": chapter_script.get("video_title") or "CHUYẾN ĐI ĐÁNG NHỚ",
                "subtitle": chapter_script.get("video_subtitle") or "",
                "badgeText": (series_badge.strip().upper() if series_badge.strip() else f"{channel_name.upper()} · {plan.get('quality_label', '4K')}"),
                "disclaimerText": str(disclaimer_text or "").strip(),
                "accentColor": accent_color,
                "titleStyle": title_style,
                "introLayout": _intro_layout,
                "introPhotos": _intro_photos_rel,
                "durationSec": intro_dur,
                "width": ov_w,
                "height": ov_h,
                "aspectRatio": aspect_ratio,
                "ui_v": 6,
            },
            f"intro_{_intro_layout}.webm",
            intro_start,
            intro_dur,
        )

    # 2. Chapter Cards & Contextual Animated Stickers
    chapters_list = chapter_script.get("chapters") or []
    stk_mode = str(sticker_density or "normal").strip().lower()
    reaction_history = {}
    speaker_busy = []
    raw_pop_blocked: list[tuple[float, float]] = [(0.0, intro_end + 0.5)]
    card_blocked: list[tuple[float, float]] = [(0.0, intro_end + 0.5)]
    # Dedicated speaker-turn blockers: VlogHookTitle sits in upper half, so bottom speaker cutout stays visible from 00:00
    speaker_card_blocked: list[tuple[float, float, str]] = (
        []
        if (skip_intro_overlay or bool(plan.get("overview_window")))
        else [(0.0, min(1.2, intro_end), "both")]
    )
    library = reaction_library(sticker_reactions, sticker_inventory, selected_files=reaction_sticker_files) if stk_mode!="off" else []
    frozen_stickers = None if sticker_inventory is None else {item["filename"]:item for item in sticker_inventory}
    if speaker_windows and speaker_badge_style != "off" and len({r[2] for r in speaker_windows if len(r)>=3})>1:
        library = [it for it in library if it["id"] not in (speaker_a_sticker,speaker_b_sticker)]
        if speaker_badge_style in TURN_BASED_SPEAKER_BADGE_STYLES:
            pops = _select_speaker_pop_moments(plan,speaker_windows,caption_sentences or []) if speaker_badge_style in (SPARSE_SPEAKER_BADGE_STYLE, "cutout_pop_card", "auto_mix") else []
            speaker_busy = [(p["start_sec"]-.4,p["start_sec"]+p["duration_sec"]+.4) for p in pops]
            raw_pop_blocked.extend(speaker_busy)
    for ci, ch in enumerate(chapters_list):
        c_idx = int(ch.get("index") or 1)
        ch_start = float(ch.get("start_sec") or 0.0)
        ch_end = float(ch.get("end_sec") or total_dur)
        place_t = (
            round(max(intro_end + 0.5, ch_start + 0.4), 2)
            if c_idx == 1
            else round(ch_start + 0.3, 2)
        )
        if place_t >= total_dur - 8.5:
            continue
        _render_one(
            "VlogChapterCard",
            {
                "chapterNumber": f"{c_idx:02d}",
                "title": ch.get("chapter_title") or f"CHẶNG {c_idx}",
                "subtitle": ch.get("chapter_subtitle") or "",
                "accentColor": accent_color,
                "titleStyle": title_style,
                "durationSec": 3.5,
                "width": ov_w,
                "height": ov_h,
                "aspectRatio": aspect_ratio,
                "ui_v": 4,
            },
            f"chapter_{c_idx:02d}.webm",
            place_t,
            3.5,
        )
        raw_pop_blocked.append((place_t, place_t + 3.5))
        card_blocked.append((place_t, place_t + 3.5))
        speaker_card_blocked.append((max(0.0, place_t - 0.15), place_t + 3.65, "left"))

        # Render contextual animated sticker(s) inside EVERY chapter (4.5s each; speaker-safe corners)
        has_dual_speakers = bool(speaker_windows)
        stk = ch.get("sticker") if isinstance(ch.get("sticker"), dict) else None
        stk_style = str(sticker_style or "pill_minimal").strip().lower()
        if stk_style not in {"pill_minimal", "ai_director_rich", "hybrid", "ai_vision_pointer", "ai_pop_sticker"}:
            stk_style = "pill_minimal"
        if stk_mode != "off" and (min(ch_end,main_en-4) - ch_start) >= (10.0 if stk_mode == "subtle" else 8.0):
            if stk_style == "pill_minimal" and not library and stk_mode=="subtle":
                stk_eff = stk
                if not stk_eff:
                    _vc0 = next((c for c in (ch.get("visual_cues") or []) if isinstance(c, dict)), None)
                    stk_eff = {
                        "emoji": str((_vc0 or {}).get("emoji") or "✨"),
                        "label": str((_vc0 or {}).get("label") or ch.get("chapter_title") or f"PHẦN {c_idx}")[:28],
                        "sublabel": str((_vc0 or {}).get("sublabel") or ch.get("chapter_subtitle") or "")[:36],
                        "position": str((_vc0 or {}).get("position") or ""),
                    }
                stk_ratios = [0.32, 0.70] if stk_mode == "rich" else [0.45]
                for s_i, s_rat in enumerate(stk_ratios):
                    stk_t = max(place_t + 3.8 + s_i * 5.2, ch_start + (ch_end - ch_start) * s_rat)
                    if stk_t < min(ch_end - 1.5, total_dur - 5.5) and stk_eff:
                        _sec_pool = ["context_note", "reaction_bubble", "free_pop"]
                        _pm_variant = _sec_pool[(c_idx + s_i) % len(_sec_pool)] if s_i > 0 else "pill"
                        _render_one(
                            "VlogStickerOverlay",
                            {
                                "emoji": str(stk_eff.get("emoji") or "✨"),
                                "label": str(stk_eff.get("label") or ch.get("chapter_title") or "KHOẢNH KHẮC"),
                                "sublabel": str(stk_eff.get("sublabel") or ""),
                                "position": str(stk_eff.get("position") or ("top-right" if (c_idx + s_i) % 2 == 1 else "top-left")),
                                "variant": _pm_variant,
                                "accentColor": accent_color,
                                "durationSec": 4.5,
                                "width": ov_w,
                                "height": ov_h,
                                "aspectRatio": aspect_ratio,
                                "ui_v": 11,
                            },
                            f"sticker_{c_idx:02d}_{s_i + 1}.webm",
                            stk_t,
                            4.5,
                        )
                        raw_pop_blocked.append((stk_t, stk_t + 4.5))
            else:
                raw_cues = [c for c in (ch.get("visual_cues") or []) if isinstance(c, dict)]
                if stk_style=="pill_minimal":
                    raw_cues=[dict(stk or {},variant="pill",offset_ratio=.32)]
                if not raw_cues:
                    fb_variants = ["context_note", "reaction_bubble", "free_pop"]
                    fb_positions = ["center-left", "bottom-left", "center-right", "top-right"]
                    n_blocks = ch.get("narration_blocks") or []
                    b_snip = ""
                    if n_blocks and isinstance(n_blocks[0], dict):
                        b_words = str(n_blocks[0].get("text") or "").split()
                        b_snip = " ".join(b_words[:8]) + ("..." if len(b_words) > 8 else "")
                    raw_cues = [
                        {
                            "variant": fb_variants[ci % len(fb_variants)],
                            "emoji": str((stk or {}).get("emoji") or "✨"),
                            "label": str((stk or {}).get("label") or ch.get("chapter_title") or "KHOẢNH KHẮC"),
                            "sublabel": b_snip or str((stk or {}).get("sublabel") or ch.get("chapter_subtitle") or ""),
                            "position": fb_positions[ci % len(fb_positions)],
                            "offset_ratio": 0.44,
                        },
                        {
                            "variant": fb_variants[(ci + 1) % len(fb_variants)],
                            "emoji": str((stk or {}).get("emoji") or "🌿"),
                            "label": str(ch.get("chapter_subtitle") or (stk or {}).get("sublabel") or "Điểm nhấn"),
                            "sublabel": str((stk or {}).get("label") or ""),
                            "position": fb_positions[(ci + 2) % len(fb_positions)],
                            "offset_ratio": 0.74,
                        },
                    ]
                cue_items: list[dict[str, Any]] = []
                if stk_style == "hybrid" and stk:
                    cue_items.append(
                        {
                            "variant": "pill",
                            "emoji": str(stk.get("emoji") or "✨"),
                            "label": str(stk.get("label") or ch.get("chapter_title") or "KHOẢNH KHẮC"),
                            "sublabel": str(stk.get("sublabel") or ""),
                            "position": str(stk.get("position") or ("top-right" if c_idx % 2 == 1 else "top-left")),
                            "offset_ratio": 0.34,
                        }
                    )
                    if raw_cues:
                        c0 = dict(raw_cues[0])
                        c0["offset_ratio"] = max(0.62, float(c0.get("offset_ratio") or 0.68))
                        cue_items.append(c0)
                else:
                    max_cues = 12 if stk_mode == "meme" else (10 if stk_mode == "rich" else (4 if stk_mode == "normal" else 1))
                    cue_items = raw_cues[:max_cues]
                    if stk_style == "ai_vision_pointer" and cue_items:
                        ptr_presets = [(58.0, 62.0), (42.0, 56.0), (64.0, 52.0), (46.0, 64.0)]
                        norm_items: list[dict[str, Any]] = []
                        for qi, q in enumerate(cue_items):
                            qd = dict(q)
                            if qi == 0 or qd.get("variant") == "pointer":
                                qd["variant"] = "pointer"
                            px_d, py_d = ptr_presets[(ci + qi) % len(ptr_presets)]
                            qd["target_x"] = float(qd.get("target_x") or px_d)
                            qd["target_y"] = float(qd.get("target_y") or py_d)
                            norm_items.append(qd)
                        cue_items = norm_items
                    elif stk_style == "ai_pop_sticker" and cue_items:
                        kw_emojis = [
                            (r"mèo", "🐱"), (r"cua|ghẹ|hải sản", "🦀"), (r"cá |ao cá", "🐟"),
                            (r"bánh kem|sinh nhật", "🎂"), (r"quà", "🎁"), (r"tiệc", "🥳"),
                            (r"cà phê|cafe", "☕"), (r"trà sữa", "🧋"), (r"bia|nhậu", "🍻"),
                            (r"phở|bún|mì|lẩu|món|ăn", "🍜"), (r"biển|sóng", "🌊"), (r"xe|lái", "🚗"),
                            (r"hoa|vườn|cây", "🌸"), (r"nắng|sáng", "☀️"), (r"vui|cười", "😂"),
                        ]
                        ch_text_all = " ".join(str(b.get("text") or "") for b in (ch.get("narration_blocks") or [])).lower()
                        pop_items: list[dict[str, Any]] = []
                        for qi, q in enumerate(cue_items):
                            qd = dict(q)
                            qd["variant"] = "free_pop"
                            if "show_arrow" not in qd:
                                qd["show_arrow"] = False
                            if str(qd.get("emoji") or "") in ("", "✨") and ch_text_all:
                                for pat, em_k in kw_emojis:
                                    if re.search(pat, f"{qd.get('label', '')} {ch_text_all}".lower()):
                                        qd["emoji"] = em_k
                                        break
                            pop_items.append(qd)
                        cue_items = pop_items

                # Auto-fill uncovered chapter intervals (especially long chapters or rich mode)
                blocked = [*speaker_busy, (place_t, place_t + 3.5)]
                cue_items = _context_cues(cue_items,ch,ch_start,min(ch_end,main_en-4,total_dur-5.5),stk_mode,
                    caption_sentences,library,blocked,reaction_history,str(vd.get("content_vibe","")))

                prev_stk_end = 0.0
                for s_i, cue in enumerate(cue_items):
                    cue_dur = round(float(cue["duration_sec"]),2)
                    stk_t = round(float(cue["at_sec"]),2)
                    if stk_t < place_t+3.5:
                        continue
                    if stk_t+cue_dur > min(ch_end,total_dur-5.5) or (prev_stk_end and stk_t < prev_stk_end+.75):
                        continue
                    if stk_t < min(ch_end - 1.5, total_dur - 5.5):
                        prev_stk_end = stk_t + cue_dur
                        cue_pos = str(cue.get("position") or "top-left").strip()
                        if cue_pos in ("center-left", "mid-left"):
                            cue_pos = "top-left"
                        elif cue_pos in ("center-right", "mid-right"):
                            cue_pos = "top-right"
                        elif cue_pos == "top-center":
                            cue_pos = "top-left" if (s_i % 2 == 0) else "top-right"
                        if has_dual_speakers and cue_pos in ("bottom-left", "bottom-right"):
                            cue_pos = "top-left" if cue_pos == "bottom-left" else "top-right"
                        cue_lbl = str(cue.get("label") or ch.get("chapter_title") or "KHOẢNH KHẮC")
                        cue_em = str(cue.get("emoji") or "").strip()
                        if not cue_em or cue_em == "✨":
                            cue_em = _pick_context_emoji(f"{cue_lbl} {cue.get('sublabel') or ''}", fallback="🔥")
                        _cue_var = str(cue.get("variant") or "callout")
                        _cue_tx = float(cue.get("target_x") or 56.0)
                        _cue_ty = float(cue.get("target_y") or 58.0)
                        _in_face_zone = (30.0 <= _cue_tx <= 70.0 and 18.0 <= _cue_ty <= 65.0)
                        _safe_show_arrow = (
                            _cue_var == "pointer"
                            and bool(cue.get("show_arrow", False))
                            and not _in_face_zone
                        )
                        _sec_ac_ov = str(vd.get("secondary_accent_color") or "").strip()
                        _cue_ac = _sec_ac_ov if (_cue_var in ("reaction_bubble", "rating_card") and re.fullmatch(r"#[0-9a-fA-F]{6}", _sec_ac_ov)) else accent_color
                        _render_one(
                            "VlogStickerOverlay",
                            {
                                "reactionSrc":cue.get("reactionSrc",""),
                                "motion":cue.get("motion",""),
                                "micro":bool(cue.get("micro")),
                                "emoji": cue_em,
                                "label": cue_lbl,
                                "sublabel": str(cue.get("sublabel") or ""),
                                "position": cue_pos,
                                "variant": _cue_var,
                                "targetX": _cue_tx,
                                "targetY": _cue_ty,
                                "showArrow": _safe_show_arrow,
                                "accentColor": _cue_ac,
                                "durationSec": cue_dur,
                                "width": ov_w,
                                "height": ov_h,
                                "aspectRatio": aspect_ratio,
                                "ui_v": 12,
                            },
                            (f"sticker_reaction_{c_idx:02d}_{s_i + 1}.webm" if cue.get("reactionSrc")
                             else f"sticker_{c_idx:02d}_{s_i + 1}.webm"),
                            stk_t,
                            cue_dur,
                        )
                        raw_pop_blocked.append((stk_t, stk_t + cue_dur))

    # 3. Outro Card (6.0s at end of main body, before Trailer if enabled)
    main_dur = max(10.0, main_en - main_st)
    outro_dur = min(6.0, max(3.5, main_dur * 0.1))
    _ending_photo_rel = ""
    _credit_line = ""
    _enabled_ending = [
        pc for pc in (photo_cards or [])
        if isinstance(pc, dict) and pc.get("enabled", True) and pc.get("use_as_ending") and str(pc.get("filename") or "").strip()
    ]
    if _enabled_ending and photo_cards_dir and Path(photo_cards_dir).is_dir():
        _pc_dir_end = Path(photo_cards_dir)
        _end_fn = Path(str(_enabled_ending[0].get("filename") or "")).name
        _end_src = _pc_dir_end / _end_fn
        if _end_src.is_file():
            _safe_end_bucket = re.sub(r"[^a-zA-Z0-9_-]", "_", _pc_dir_end.parent.parent.name or "proj")[:48]
            _pub_end_dir = DIR_REMOTION / "public" / "_photo_cards_tmp" / _safe_end_bucket
            _pub_end_dir.mkdir(parents=True, exist_ok=True)
            try:
                _dst_end = _pub_end_dir / _end_fn
                if not _dst_end.exists() or _dst_end.stat().st_size != _end_src.stat().st_size:
                    shutil.copy2(_end_src, _dst_end)
                _ending_photo_rel = f"_photo_cards_tmp/{_safe_end_bucket}/{_end_fn}"
            except Exception:
                _ending_photo_rel = ""
    if _ending_photo_rel:
        _dc_out = chapter_script.get("dialogue_cast") if isinstance(chapter_script.get("dialogue_cast"), dict) else {}
        _cast_names = [
            _display_speaker_name((_dc_out.get(k) or {}).get("name"))
            for k in ("A", "B", "C", "D")
            if isinstance(_dc_out.get(k), dict) and _display_speaker_name((_dc_out.get(k) or {}).get("name"))
        ]
        if _cast_names:
            _credit_line = "Diễn viên chính: " + " · ".join(_cast_names[:4])
    _vibe_out_k = str(vd.get("content_vibe") or "").strip().lower()
    _skip_generic_outro = (
        _vibe_out_k in ("pov_comedy", "vlog_genz", "couple_debate")
        and not _ending_photo_rel
    )
    if not _skip_generic_outro:
        _render_one(
            "VlogOutro",
            {
                "title": chapter_script.get("outro_title") or "CẢM ƠN BẠN ĐÃ ĐỒNG HÀNH!",
                "subtitle": str(
                    chapter_script.get("outro_subtitle")
                    or chapter_script.get("outro_cta")
                    or "Hẹn gặp lại trong những hành trình tiếp theo"
                ).strip()[:72],
                "ctaText": chapter_script.get("outro_cta") or "",
                "channelName": channel_name,
                "endingPhotoSrc": _ending_photo_rel,
                "creditLine": _credit_line,
                "accentColor": accent_color,
                "titleStyle": title_style,
                "durationSec": outro_dur,
                "width": ov_w,
                "height": ov_h,
                "aspectRatio": aspect_ratio,
                "ui_v": 2,
            },
            "outro_overlay.webm",
            max(main_st, round(main_en - outro_dur, 2)),
            outro_dur,
        )
        raw_pop_blocked.append((max(main_st, round(main_en - outro_dur, 2)), main_en))
        card_blocked.append((max(main_st, round(main_en - outro_dur, 2)), main_en))
        speaker_card_blocked.append((max(main_st, round(main_en - outro_dur, 2)), main_en, "both"))

    # 3b. Raw speech pop-up quotes (real Whisper speech from non-muted raw clips, fail-soft)
    _rp_mode = _normalize_raw_speech_pops_mode(raw_speech_pops)
    _rp_cand_count = 0
    _rp_rendered = 0
    _rp_errors: list[str] = []
    if _rp_mode != "off":
        try:
            _rp_ai_picks = chapter_script.get("raw_quote_pick_texts") or chapter_script.get("raw_quote_picks") or []
            _rp_events, _rp_cand_count = _select_raw_speech_pop_events(
                plan=plan,
                mode=_rp_mode,
                clip_audio_mode=clip_audio_mode,
                captions=caption_sentences,
                blocked=raw_pop_blocked,
                total_dur=total_dur,
                main_st=main_st,
                main_en=main_en,
                ai_picks=_rp_ai_picks if isinstance(_rp_ai_picks, list) else [],
                vibe=str(vd.get("content_vibe") or ""),
            )
            for _rp_i, _rp_ev in enumerate(_rp_events):
                try:
                    _before_len = len(overlays)
                    _render_one(
                        "VlogStickerOverlay",
                        {
                            "reactionSrc": "",
                            "motion": str(_rp_ev["motion"]),
                            "micro": False,
                            "emoji": "🎤",
                            "label": str(_rp_ev["text"]),
                            "sublabel": "",
                            "position": str(_rp_ev["position"]),
                            "variant": "raw_quote_pop",
                            "targetX": 50.0,
                            "targetY": 30.0,
                            "showArrow": False,
                            "accentColor": accent_color,
                            "durationSec": float(_rp_ev["duration_sec"]),
                            "width": ov_w,
                            "height": ov_h,
                            "aspectRatio": aspect_ratio,
                            "ui_v": 11,
                        },
                        f"raw_quote_{_rp_i + 1:02d}.webm",
                        float(_rp_ev["at_sec"]),
                        float(_rp_ev["duration_sec"]),
                    )
                    if len(overlays) > _before_len:
                        _rp_rendered += 1
                except Exception as _rp_exc:
                    _rp_errors.append(str(_rp_exc)[:120])
        except Exception as _rp_outer_exc:
            _rp_errors.append(str(_rp_outer_exc)[:120])
    if isinstance(raw_speech_pops_stats, dict):
        raw_speech_pops_stats.update({
            "mode": _rp_mode,
            "candidates": _rp_cand_count,
            "rendered": _rp_rendered,
            "errors": _rp_errors,
        })

    # 3c. AI-directed scene-accurate Lottie stickers & kinetic pop-up text (auto-enriched + opposite-corner coexistence)
    _dir_stickers_rendered = 0
    _dir_pops_rendered = 0
    _dir_busy: list[tuple[float, float]] = []
    if stk_mode != "off":
        _vibe_dir_k = str(vd.get("content_vibe") or "").strip().lower()
        director_cues = _enrich_vlog_director_cues(director_cues, caption_sentences, _vibe_dir_k, min_gap_sec=2.0 if stk_mode == "meme" else 2.8)
    if isinstance(director_cues, list) and director_cues and stk_mode != "off":
        _vibe_dir_k = str(vd.get("content_vibe") or "").strip().lower()
        _vibe_sig = VIBE_VISUAL_SIGNATURES.get(_vibe_dir_k) or {}
        _serious_dir = bool(_RAW_POP_SERIOUS_RE.search(_vibe_dir_k)) or bool(_vibe_sig.get("suppress_pop_text"))
        _dir_stk_cap = {"subtle": 5, "normal": 14, "rich": 22, "meme": 28}.get(stk_mode, 14)
        if "max_dir_stickers" in _vibe_sig:
            _dir_stk_cap = min(_dir_stk_cap, int(_vibe_sig["max_dir_stickers"]))
        _dir_pop_cap = 0 if _vibe_sig.get("suppress_pop_text") else {"off": 0, "auto": 8, "rich": 14}.get(_rp_mode, 8)
        if total_dur <= 68.0:
            _dir_stk_cap = min(_dir_stk_cap, 10)
            _dir_pop_cap = min(_dir_pop_cap, 4)
        _dir_stk_gap = 2.0 if stk_mode == "meme" else (2.8 if stk_mode == "rich" else 4.2)
        _dir_pop_gap = 2.6 if _rp_mode == "rich" else 4.4
        _last_dir_stk_t = -99.0
        _last_dir_pop_t = -99.0
        _last_dir_stem = ""
        _dir_left_zones = ("top-left", "mid-left")
        _dir_right_zones = ("top-right", "mid-right", "lower-mid-right")
        _kinetic_motions = ("kinetic_slam", "kinetic_tilt", "kinetic_float")
        _stk_motions = _VALID_STICKER_MOTIONS
        _hi_t = min(main_en - 3.0, total_dur - 4.5)
        _lo_t = main_st + 2.5
        # Pre-compute manual photo_cards slots so director pop_text & special FX never collide with them
        _pc_enabled_pre = _select_condensed_photo_cards([
            pc for pc in (photo_cards or [])
            if isinstance(pc, dict)
            and pc.get("enabled", True)
            and str(pc.get("filename") or "").strip()
            and not (
                bool(pc.get("use_as_ending"))
                and not (str(pc.get("timing_mode") or "").strip().lower() == "at_sec" and pc.get("at_sec") not in (None, ""))
            )
        ], total_dur)
        _pc_reserved: list[tuple[float, float]] = []
        _pc_precomputed_times: dict[int, float] = {}
        _pc_tmp_blocked = list(card_blocked)
        for _pci, _pc_item in enumerate(_pc_enabled_pre):
            _pc_d = max(1.8, min(5.0, float(_pc_item.get("duration_sec") or 2.9)))
            _pc_start = resolve_photo_card_time(
                _pc_item, _pci, len(_pc_enabled_pre), chapters_list, main_st, main_en,
                main_st + 3.5, min(main_en - 4.0, total_dur - 5.5), _pc_tmp_blocked, plan=plan,
            )
            _pc_precomputed_times[_pci] = _pc_start
            _pc_reserved.append((_pc_start, _pc_start + _pc_d))
            _pc_tmp_blocked.append((_pc_start, _pc_start + _pc_d))
        for _di, _dc in enumerate(sorted(director_cues, key=lambda x: float(x.get("at_sec") or 0.0))):
            if not isinstance(_dc, dict):
                continue
            _at = float(_dc.get("at_sec") or 0.0)
            if _at < _lo_t or _at > _hi_t:
                continue
            # Strictly avoid Intro/Chapter Cards/Outro, photo_cards, and existing director overlays;
            # instead of dropping during speaker turns, flip to the opposite corner!
            _in_card = any(_at < b + 0.25 and _at + 1.85 > a - 0.25 for a, b in (*card_blocked, *_dir_busy, *_pc_reserved))
            if _in_card:
                continue
            _active_spk_side = ""
            for _sw_row in (speaker_windows or []):
                if isinstance(_sw_row, (list, tuple)) and len(_sw_row) >= 3:
                    if float(_sw_row[0]) <= _at + 0.9 <= float(_sw_row[1]):
                        _active_spk_side = "left" if int(_sw_row[2]) % 2 == 0 else "right"
                        break
            _stem = str(_dc.get("stem") or "").strip().lower()
            _pop_txt = re.sub(r"\s+", " ", str(_dc.get("pop_text") or "")).strip()[:42]
            if _active_spk_side == "left":
                _use_left_stk = False
            elif _active_spk_side == "right":
                _use_left_stk = True
            else:
                _use_left_stk = (_di % 2 == 0)
            _stk_pos = "top-left" if _use_left_stk else "top-right"
            _pop_pos = _dir_right_zones[_di % len(_dir_right_zones)] if _use_left_stk else _dir_left_zones[_di % len(_dir_left_zones)]
            _ai_mot = str(_dc.get("sticker_motion") or "").strip().lower()
            _chosen_mot = _ai_mot if _ai_mot in _VALID_STICKER_MOTIONS else _stk_motions[_dir_stickers_rendered % len(_stk_motions)]
            _placed_this_cue = False
            if (
                not _serious_dir
                and _stem
                and _stem != _last_dir_stem
                and _dir_stickers_rendered < _dir_stk_cap
                and (_at - _last_dir_stk_t) >= _dir_stk_gap
                and (Path(PROJECT_ROOT) / "assets" / "lottie_stickers" / f"{_stem}.json").is_file()
            ):
                try:
                    _b_len = len(overlays)
                    _render_one(
                        "VlogStickerOverlay",
                        {
                            "reactionSrc": f"assets/lottie_stickers/{_stem}.json",
                            "motion": _chosen_mot,
                            "micro": False,
                            "emoji": "",
                            "label": "",
                            "sublabel": "",
                            "position": _stk_pos,
                            "variant": "free_pop",
                            "targetX": 50.0,
                            "targetY": 30.0,
                            "showArrow": False,
                            "accentColor": accent_color,
                            "durationSec": 1.85,
                            "width": ov_w,
                            "height": ov_h,
                            "aspectRatio": aspect_ratio,
                            "ui_v": 14,
                        },
                        f"dir_lottie_{_dir_stickers_rendered + 1:02d}.webm",
                        round(_at, 2),
                        1.85,
                    )
                    if len(overlays) > _b_len:
                        _dir_stickers_rendered += 1
                        _last_dir_stk_t = _at
                        _last_dir_stem = _stem
                        _dir_busy.append((_at, _at + 1.85))
                        _placed_this_cue = True
                except Exception:
                    pass
            # Allow kinetic pop text to coexist at the OPPOSITE corner on the same cue,
            # while avoiding active speaker badge collision.
            _pop_side = "right" if _use_left_stk else "left"
            _pop_hits_spk = bool(_active_spk_side and _pop_side == _active_spk_side)
            if _pop_hits_spk and not _placed_this_cue:
                _pop_pos = (
                    _dir_right_zones[_di % len(_dir_right_zones)]
                    if _active_spk_side == "left"
                    else _dir_left_zones[_di % len(_dir_left_zones)]
                )
                _pop_hits_spk = False
            if (
                _pop_txt
                and not _pop_hits_spk
                and _dir_pops_rendered < _dir_pop_cap
                and (_at - _last_dir_pop_t) >= _dir_pop_gap
                and (_at + 1.85) <= _hi_t
            ):
                try:
                    _b_len = len(overlays)
                    _render_one(
                        "VlogStickerOverlay",
                        {
                            "reactionSrc": "",
                            "motion": _kinetic_motions[_dir_pops_rendered % len(_kinetic_motions)],
                            "micro": False,
                            "emoji": "⚡",
                            "label": _pop_txt,
                            "sublabel": "",
                            "position": _pop_pos,
                            "variant": "raw_quote_pop",
                            "targetX": 50.0,
                            "targetY": 30.0,
                            "showArrow": False,
                            "accentColor": accent_color,
                            "durationSec": 1.85,
                            "width": ov_w,
                            "height": ov_h,
                            "aspectRatio": aspect_ratio,
                            "ui_v": 14,
                        },
                        f"dir_pop_{_dir_pops_rendered + 1:02d}.webm",
                        round(_at, 2),
                        1.85,
                    )
                    if len(overlays) > _b_len:
                        _dir_pops_rendered += 1
                        _last_dir_pop_t = _at
                        if not _placed_this_cue:
                            _dir_busy.append((_at, _at + 1.85))
                except Exception:
                    pass
    # 3d. Creative special effects (time_stamp, mood_meter, chat_bubble_duo, comic_burst, vs_scoreboard, sticker_badge_pop)
    # Duration-scaled cap so longer/energetic vlogs stay dynamic without cluttering calm vibes.
    _pc_reserved_special = locals().get("_pc_reserved") or []
    _special_blocked: list[tuple[float, float]] = [*card_blocked, *speaker_busy, *_dir_busy, *_pc_reserved_special]
    _special_fx_times: list[tuple[float, float]] = []
    _creative_fx_rendered = 0
    _serious_fx = bool(_RAW_POP_SERIOUS_RE.search(str(vd.get("content_vibe") or "")))
    _special_fx_cap = (max(8, min(14, int(round(total_dur / 12.0)))) if stk_mode in ("rich", "meme") else 7) if not _serious_fx else 4
    if total_dur <= 68.0:
        _special_fx_cap = min(_special_fx_cap, 4)
    _special_fx_min_gap = 7.5 if (not _serious_fx and stk_mode in ("rich", "meme")) else 10.0
    _fx_hi = min(main_en - 4.0, total_dur - 5.5)
    _fx_lo = main_st + 3.5

    def _can_place_special(_st: float, _dur: float) -> bool:
        if _creative_fx_rendered >= _special_fx_cap:
            return False
        if any(_st < b + 0.35 and _st + _dur > a - 0.35 for a, b in _special_blocked):
            return False
        if any(abs(_st - sa) < _special_fx_min_gap for sa, _ in _special_fx_times):
            return False
        return True

    def _mark_special(_st: float, _dur: float) -> None:
        nonlocal _creative_fx_rendered
        _creative_fx_rendered += 1
        _special_blocked.append((_st, _st + _dur))
        _special_fx_times.append((_st, _st + _dur))

    # (a) Time stamp pills at start of chapters (real HH:MM from raw clip filename when available)
    if stk_mode != "off" and chapters_list:
        _segs_all = plan.get("segments") or []
        _ts_count = 0
        for _ch_ts in chapters_list[:3]:
            if _ts_count >= 2:
                break
            _c_st = float(_ch_ts.get("start_sec") or 0.0)
            _ts_t = round(_c_st + 4.1, 2)
            if _ts_t < _fx_lo or _ts_t + 2.3 > _fx_hi:
                continue
            if not _can_place_special(_ts_t, 2.3):
                continue
            _ch_seg = next(
                (sg for sg in _segs_all if isinstance(sg, dict) and float(sg.get("timeline_start") or 0.0) >= _c_st - 0.5),
                None,
            )
            _hhmm = _extract_clip_hhmm(str((_ch_seg or {}).get("source") or (_ch_seg or {}).get("abs_path") or ""))
            _ch_lbl = str(_ch_ts.get("chapter_title") or "").strip()[:28]
            if not (_hhmm or _ch_lbl):
                continue
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": "🕒", "label": _ch_lbl, "sublabel": _hhmm,
                        "position": "top-left", "variant": "time_stamp",
                        "targetX": 50.0, "targetY": 20.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": 2.3,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                    },
                    f"fx_timestamp_{_ts_count + 1:02d}.webm", _ts_t, 2.3,
                )
                if len(overlays) > _b_len:
                    _ts_count += 1
                    _mark_special(_ts_t, 2.3)
            except Exception:
                pass

    # (b) Mood / Chaos meter (1–2 peak moments on playful vibes)
    if not _serious_fx and stk_mode in ("normal", "rich", "meme"):
        _meter_cands: list[tuple[float, str, int, str]] = []
        # Prefer explicit AI-directed mood_meter cues first
        for _dc_m in (director_cues or []):
            _mm_obj = _dc_m.get("mood_meter") if isinstance(_dc_m, dict) else None
            if isinstance(_mm_obj, dict) and str(_mm_obj.get("label") or "").strip():
                _mt = float(_dc_m.get("at_sec") or 0.0)
                if _fx_lo <= _mt and _mt + 2.4 <= _fx_hi:
                    _mm_sid = str(_mm_obj.get("sticker_id") or "").strip().lower()
                    _em = {"fire": "🔥", "mind_blown": "🤯", "laugh_cry": "😂", "rofl": "🤣", "shocked": "😱", "skull_dead": "💀", "party": "✨", "crown": "👑"}.get(_mm_sid, "🔥")
                    _meter_cands.append((_mt, str(_mm_obj["label"]).strip()[:24], max(5, min(100, int(_mm_obj.get("percent") or 92))), _em))
        for _dc_m in (director_cues or []):
            if isinstance(_dc_m, dict) and str(_dc_m.get("emotion") or "") in ("excited", "surprised", "amused"):
                _mt = float(_dc_m.get("at_sec") or 0.0)
                if _fx_lo <= _mt and _mt + 2.4 <= _fx_hi:
                    _pct = 96 if _dc_m.get("emotion") == "surprised" else (92 if _dc_m.get("emotion") == "excited" else 88)
                    _lbl = "ĐỘ BẤT ỔN" if _dc_m.get("emotion") == "surprised" else ("ĐỘ HYPE" if _dc_m.get("emotion") == "excited" else "ĐỘ MẤT HÌNH TƯỢNG")
                    _em = "🤯" if _dc_m.get("emotion") == "surprised" else ("🔥" if _dc_m.get("emotion") == "excited" else "😂")
                    _meter_cands.append((_mt, _lbl, _pct, _em))
        _m_placed = 0
        _m_last_t = -99.0
        for _mt, _lbl, _pct, _em in _meter_cands:
            if _m_placed >= 1:
                break
            if (_mt - _m_last_t) < 35.0:
                continue
            if not _can_place_special(_mt, 2.4):
                continue
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": _em, "label": _lbl, "sublabel": "",
                        "position": "top-right" if _m_placed % 2 == 0 else "top-left",
                        "variant": "mood_meter",
                        "targetX": float(_pct), "targetY": 20.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": 2.4,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                    },
                    f"fx_meter_{_m_placed + 1:02d}.webm", round(_mt, 2), 2.4,
                )
                if len(overlays) > _b_len:
                    _m_placed += 1
                    _m_last_t = _mt
                    _mark_special(_mt, 2.4)
            except Exception:
                pass

    # (c) Group Chat Duo pop-up bubbles from real paired speaker turns
    if not _serious_fx and stk_mode in ("normal", "rich", "meme"):
        _chat_events = _build_chat_duo_events(
            speaker_windows=speaker_windows,
            caption_sentences=caption_sentences,
            dialogue_cast=chapter_script.get("dialogue_cast"),
            blocked=_special_blocked,
            lo_t=_fx_lo,
            hi_t=_fx_hi,
            max_count=2,
        )
        for _ci, _cev in enumerate(_chat_events):
            if not _can_place_special(_cev["at_sec"], _cev["duration_sec"]):
                continue
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": "💬", "label": _cev["msg1"], "sublabel": _cev["msg2"],
                        "position": _cev["position"], "variant": "chat_bubble_duo",
                        "targetX": 50.0, "targetY": 20.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": _cev["duration_sec"],
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                    },
                    f"fx_chat_{_ci + 1:02d}.webm", _cev["at_sec"], _cev["duration_sec"],
                )
                if len(overlays) > _b_len:
                    _mark_special(_cev["at_sec"], _cev["duration_sec"])
            except Exception:
                pass

    # (d) Comic Burst star on AI-directed comic_burst or high-energy punchline/surprise cues (1.1s pop)
    if not _serious_fx and stk_mode in ("normal", "rich", "meme") and _creative_fx_rendered < _special_fx_cap:
        _burst_words = ("BÙM!", "GẮT!", "TOANG!", "XỈU!", "Ủa??")
        _burst_placed = 0
        _burst_cands = sorted(
            [d for d in (director_cues or []) if isinstance(d, dict)],
            key=lambda d: (0 if d.get("comic_burst") else 1, float(d.get("at_sec") or 0.0)),
        )
        for _bi, _dc_b in enumerate(_burst_cands):
            if _burst_placed >= 3:
                break
            _exp_bw = str(_dc_b.get("comic_burst") or "").strip()[:24]
            _em_b = str(_dc_b.get("emotion") or "")
            if not _exp_bw and _em_b not in ("surprised", "excited", "amused"):
                continue
            _bt = round(float(_dc_b.get("at_sec") or 0.0) + 0.25, 2)
            if _bt < _fx_lo or _bt + 1.1 > _fx_hi:
                continue
            if not _can_place_special(_bt, 1.1):
                continue
            _bw = _exp_bw or ("TOANG!" if _em_b == "surprised" else (_burst_words[_bi % len(_burst_words)]))
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": "", "label": _bw, "sublabel": "",
                        "position": "top-right" if _burst_placed % 2 == 0 else "top-left",
                        "variant": "comic_burst",
                        "targetX": 50.0, "targetY": 20.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": 1.1,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                    },
                    f"fx_burst_{_burst_placed + 1:02d}.webm", _bt, 1.1,
                )
                if len(overlays) > _b_len:
                    _burst_placed += 1
                    _mark_special(_bt, 1.1)
            except Exception:
                pass

    # (d2) AI Showrunner explicit overlay_card (rating_card / vs_scoreboard / context_note, max 3)
    if stk_mode != "off" and isinstance(director_cues, list) and _creative_fx_rendered < _special_fx_cap:
        _oc_placed = 0
        for _dc_oc in sorted(director_cues, key=lambda x: float(x.get("at_sec") or 0.0)):
            if _oc_placed >= 3 or _creative_fx_rendered >= _special_fx_cap:
                break
            _oc = _dc_oc.get("overlay_card") if isinstance(_dc_oc, dict) else None
            if not isinstance(_oc, dict):
                continue
            _oc_type = str(_oc.get("type") or "").strip().lower()
            _oc_lbl = str(_oc.get("label") or "").strip()[:28]
            _oc_val = str(_oc.get("value") or "").strip()[:22]
            if _oc_type not in ("rating_card", "vs_scoreboard", "context_note") or not _oc_lbl:
                continue
            _oc_t = round(float(_dc_oc.get("at_sec") or 0.0) + 0.15, 2)
            _oc_dur = 2.6
            if _oc_t < _fx_lo or _oc_t + _oc_dur > _fx_hi:
                continue
            if not _can_place_special(_oc_t, _oc_dur):
                continue
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": "⭐" if _oc_type == "rating_card" else ("⚔️" if _oc_type == "vs_scoreboard" else "📌"),
                        "label": _oc_lbl,
                        "sublabel": _oc_val,
                        "position": "top-center" if _oc_type == "vs_scoreboard" else ("top-right" if _oc_placed % 2 == 0 else "top-left"),
                        "variant": _oc_type,
                        "targetX": 50.0, "targetY": 16.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": _oc_dur,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 14,
                    },
                    f"fx_ai_card_{_oc_placed + 1:02d}.webm", _oc_t, _oc_dur,
                )
                if len(overlays) > _b_len:
                    _oc_placed += 1
                    _mark_special(_oc_t, _oc_dur)
            except Exception:
                pass

    # (d3) Must-Keep Golden Moment callout badge (top-right, 2.6s)
    for _gmi, _gm_ov in enumerate((plan.get("golden_moments") or [])[:2]):
        if not isinstance(_gm_ov, dict):
            continue
        _gm_t = round(max(0.5, float(_gm_ov.get("tl_start") or 0.0) + 0.12), 2)
        _gm_dur = round(min(2.8, max(1.8, float(_gm_ov.get("duration_sec") or 2.6))), 2)
        if _gm_t + _gm_dur > total_dur - 1.0:
            continue
        _gm_sub = str(_gm_ov.get("reason") or "Đoạn gốc theo mô tả").strip()[:36]
        try:
            _render_one(
                "VlogStickerOverlay",
                {
                    "reactionSrc": "", "motion": "", "micro": False,
                    "emoji": "🎙️",
                    "label": "ÂM GỐC ĐẮT GIÁ",
                    "sublabel": _gm_sub,
                    "position": "top-right",
                    "variant": "context_note",
                    "targetX": 50.0, "targetY": 16.0, "showArrow": False,
                    "accentColor": accent_color, "durationSec": _gm_dur,
                    "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 14,
                },
                f"fx_golden_{_gmi + 1:02d}.webm", _gm_t, _gm_dur,
            )
        except Exception:
            pass

    # (e) VS Scoreboard banter badge when at least 2 distinct speakers appear
    # (d4) Live Stakes / Running-Gag Progress Tracker (opt-in; unlocked on 60s meme viral clips too)
    _stk_vibe_k = str(vd.get("content_vibe") or "").strip().lower()
    _stk_cfg = VIBE_STAKES_TRACKERS.get(_stk_vibe_k)
    _unlock_viral_extra = (
        stk_mode == "meme"
        and _stk_vibe_k in ("pov_comedy", "vlog_genz", "couple_debate", "creative_internet")
        and bool(vd.get("enable_extra_overlays"))
    )
    if _stk_cfg and bool(vd.get("enable_extra_overlays")) and (stk_mode != "off" or _unlock_viral_extra) and total_dur >= 36.0:
        _tr_lbl, _tr_em, _tr_steps = _stk_cfg
        _tr_fracs = (0.16, 0.50, 0.80)
        _prev_p = 0
        for _ti, (_t_val, _t_pct) in enumerate(_tr_steps[:3]):
            _t_at = round(main_st + (main_en - main_st) * _tr_fracs[_ti], 2)
            if _t_at < _fx_lo or _t_at + 2.8 > _fx_hi:
                _prev_p = int(_t_pct)
                continue
            try:
                _render_one(
                    "VlogStakesTracker",
                    {
                        "label": _tr_lbl,
                        "emoji": _tr_em,
                        "valueText": _t_val,
                        "prevPct": _prev_p,
                        "targetPct": int(_t_pct),
                        "accentColor": accent_color,
                        "durationSec": 2.8,
                        "width": ov_w,
                        "height": ov_h,
                        "aspectRatio": aspect_ratio,
                        "ui_v": 1,
                    },
                    f"fx_stakes_{_ti + 1:02d}.webm", _t_at, 2.8,
                )
            except Exception:
                pass
            _prev_p = int(_t_pct)

    # (d5) iOS / TikTok Frosted Social Toast popups (opt-in; unlocked on 60s meme viral clips)
    if bool(vd.get("enable_extra_overlays")) and ((not _serious_fx) or _unlock_viral_extra) and stk_mode in ("normal", "rich", "meme") and isinstance(director_cues, list):
        _toast_placed = 0
        _last_toast_t = -99.0
        _toast_sender = "🕵️ HỒ SƠ MẬT · vừa cập nhật" if _stk_vibe_k == "detective_mystery" else "💬 HỘI BẠN THÂN · vừa xong"
        _toast_em = "🕵️" if _stk_vibe_k == "detective_mystery" else "🔥"
        _toast_cands = [
            d for d in sorted(director_cues, key=lambda x: float(x.get("at_sec") or 0.0))
            if isinstance(d, dict) and str(d.get("pop_text") or "").strip()
        ]
        for _tc_i, _tc in enumerate(_toast_cands):
            if _toast_placed >= 2:
                break
            _tt = round(float(_tc.get("at_sec") or 0.0) + 0.1, 2)
            if _tt < max(_fx_lo + 8.0, 12.0) or _tt + 2.4 > _fx_hi - 3.0:
                continue
            if _toast_placed == 1 and abs(_tt - _last_toast_t) < 22.0:
                continue
            if not _can_place_special(_tt, 2.4):
                continue
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": _toast_em,
                        "label": _toast_sender,
                        "sublabel": str(_tc.get("pop_text") or "").strip()[:40],
                        "position": "top-center",
                        "variant": "social_toast",
                        "targetX": 50.0, "targetY": 10.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": 2.4,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 16,
                    },
                    f"fx_toast_{_toast_placed + 1:02d}.webm", _tt, 2.4,
                )
                if len(overlays) > _b_len:
                    _toast_placed += 1
                    _last_toast_t = _tt
                    _mark_special(_tt, 2.4)
            except Exception:
                pass

    if not _serious_fx and stk_mode in ("normal", "rich", "meme") and _creative_fx_rendered < _special_fx_cap:
        _d_cast_vs = chapter_script.get("dialogue_cast") if isinstance(chapter_script.get("dialogue_cast"), dict) else {}
        _vs_a = _display_speaker_name((_d_cast_vs.get("A") or {}).get("name"))
        _vs_b = _display_speaker_name((_d_cast_vs.get("B") or {}).get("name"))
        if _vs_a and _vs_b and isinstance(speaker_windows, list) and len(speaker_windows) >= 2:
            _vs_target = round((_fx_lo + _fx_hi) * 0.52, 2)
            _vs_slots = [_vs_target, round(_vs_target + 12.0, 2), round(_vs_target - 12.0, 2)]
            for _vst in _vs_slots:
                if _fx_lo <= _vst and _vst + 2.4 <= _fx_hi and _can_place_special(_vst, 2.4):
                    try:
                        _b_len = len(overlays)
                        _render_one(
                            "VlogStickerOverlay",
                            {
                                "reactionSrc": "", "motion": "", "micro": False,
                                "emoji": "", "label": f"{_vs_a}::{_vs_b}", "sublabel": "1 - 0",
                                "position": "top-center", "variant": "vs_scoreboard",
                                "targetX": 50.0, "targetY": 12.0, "showArrow": False,
                                "accentColor": accent_color, "durationSec": 2.4,
                                "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                            },
                            "fx_vs_01.webm", _vst, 2.4,
                        )
                        if len(overlays) > _b_len:
                            _mark_special(_vst, 2.4)
                    except Exception:
                        pass
                    break

    # (f) Tilted Colorful Tape/Stamp Badge pop (max 1-2 per video)
    if not _serious_fx and stk_mode in ("normal", "rich", "meme") and _creative_fx_rendered < _special_fx_cap:
        _stamp_pool = [
            ("🔥", "10/10"),
            ("✨", "CHUẨN BÀI"),
            ("💀", "HẾT CỨU"),
            ("⭐", "9.5/10"),
        ]
        _stamp_placed = 0
        _stamp_cands = [round(main_st + (main_en - main_st) * frac, 2) for frac in (0.34, 0.72, 0.84)]
        for _si, _st_t in enumerate(_stamp_cands):
            if _stamp_placed >= (2 if stk_mode in ("rich", "meme") else 1):
                break
            if _st_t < _fx_lo or _st_t + 1.8 > _fx_hi:
                continue
            if not _can_place_special(_st_t, 1.8):
                continue
            _st_em, _st_lbl = _stamp_pool[_si % len(_stamp_pool)]
            try:
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "emoji": _st_em, "label": _st_lbl, "sublabel": "",
                        "position": "top-left" if _stamp_placed % 2 == 0 else "top-right",
                        "variant": "sticker_badge_pop",
                        "targetX": 50.0, "targetY": 24.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": 1.8,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 11,
                    },
                    f"fx_badge_{_stamp_placed + 1:02d}.webm", _st_t, 1.8,
                )
                if len(overlays) > _b_len:
                    _stamp_placed += 1
                    _mark_special(_st_t, 1.8)
            except Exception:
                pass

    # 3e-AE. After-Effects + Three.js 3D Motion Suite FIRST (cue_version: 87): 17 AE effects + 3D models + MiHu intro + strict AE face masking
    _popouts_rendered = 0
    _mag_covers_rendered = 0
    _polaroid_scatters_rendered = 0
    _ripped_papers_rendered = 0
    _neon_huds_rendered = 0
    _vhs_freezes_rendered = 0
    _triptychs_rendered = 0
    _film_freezes_rendered = 0
    _split_cutouts_rendered = 0
    _comic_halftones_rendered = 0
    _glass_receipts_rendered = 0
    _dossiers_rendered = 0
    _viewfinders_rendered = 0
    _breaking_news_rendered = 0
    _scrapbooks_rendered = 0
    _cinema_letterboxes_rendered = 0
    _glitch_whips_rendered = 0
    _hook_intros_rendered = 0
    _mihu_intros_rendered = 0
    _props_3d_rendered = 0
    _typo_subs_rendered = 0
    _flash_compares_rendered = 0
    _stat_counters_rendered = 0
    _spotlights_rendered = 0
    _face_callouts_rendered = 0
    _lower_thirds_rendered = 0
    _kinetic_quotes_rendered = 0
    _ae_blocked: list[tuple[float, float]] = [(a - 0.30, b + 0.30) for a, b in (locals().get("_pc_reserved") or [])]
    _ae_overlay_events: list[dict[str, Any]] = []

    def _record_ae_event(
        kind: str,
        st_s: float,
        dur_s: float,
        hl: str,
        *,
        source_portrait: bool = False,
        track_x_range: list[float] | None = None,
    ) -> None:
        ev: dict[str, Any] = {
            "kind": str(kind),
            "start_sec": round(float(st_s), 2),
            "end_sec": round(float(st_s) + float(dur_s), 2),
            "mid_sec": round(float(st_s) + float(dur_s) * 0.5, 2),
            "headline": str(hl or "").strip()[:60],
            "source_portrait": bool(source_portrait),
        }
        if track_x_range is not None:
            ev["track_x_range"] = track_x_range
        _ae_overlay_events.append(ev)
        # Mute speaker badges during full-screen AE cutout cards so avatars don't clutter corners
        if str(kind) not in ("spotlight", "face_callout", "stat_counter", "lower_third", "typo", "dual_collage"):
            speaker_card_blocked.append((max(0.0, float(st_s) - 0.12), float(st_s) + float(dur_s) + 0.12, "both"))

    _used_ae_sources: set[str] = set()
    _ov_mode_ae = str((plan or {}).get("overview_mode") or "").strip().lower()
    _want_ae_intro = (_ov_mode_ae == "ae_hook_intro")
    _want_mihu_intro = (_ov_mode_ae == "mihu_brand_intro") or _has_cover_photo
    _show_mihu_brand = bool(vd.get("show_mihu_brand", False))
    _want_mid_ae = (not _serious_fx and stk_mode in ("minimal", "normal", "rich", "meme"))
    _cutout_cap = (
        2 if stk_mode == "minimal"
        else (4 if (stk_mode == "normal" and total_dur >= 90.0)
              else (3 if stk_mode == "normal"
                    else (7 if total_dur >= 110.0 else (6 if total_dur >= 75.0 else 4))))
    ) if _want_mid_ae else 0
    _reused_ae_kept: list[dict[str, Any]] = []
    _reused_ae_dropped: list[dict[str, Any]] = []
    if reuse_ae_overlays:
        _reused_ae_kept, _reused_ae_dropped = filter_reusable_ae_overlays(
            reuse_ae_overlays, invalidated_windows=invalidated_windows,
        )
        for _rov in _reused_ae_kept:
            _r_src = Path(_rov["path"])
            _r_dst = out_dir / _r_src.name
            try:
                if _r_src.resolve() != _r_dst.resolve() and not _r_dst.exists():
                    try:
                        os.link(_r_src, _r_dst)
                    except OSError:
                        shutil.copy2(_r_src, _r_dst)
                _r_entry: dict[str, Any] = {
                    "path": _r_dst if _r_dst.exists() else _r_src,
                    "start_sec": round(max(0.0, float(_rov.get("start_sec") or 0.0)), 2),
                    "duration_sec": round(max(0.5, float(_rov.get("duration_sec") or 0.5)), 2),
                }
                if _rov.get("loop_windows"):
                    _r_entry["loop_windows"] = _rov["loop_windows"]
                overlays.append(_r_entry)
                _rs = _r_entry["start_sec"]
                _re = _rs + _r_entry["duration_sec"]
                _ae_blocked.append((max(0.0, _rs - 2.0), _re + 2.0))
                if any(pfx in _r_src.name for pfx in FULLSCREEN_AE_MUTE_PREFIXES):
                    speaker_card_blocked.append((max(0.0, _rs - 0.12), _re + 0.12, "both"))
                if director_stats is not None and isinstance(_rov.get("ae_event"), dict):
                    director_stats.setdefault("ae_overlay_events", []).append(_rov["ae_event"])
            except Exception as _r_exc:
                print(f"[AE Reuse WARN] Skip {_r_src.name}: {_r_exc}")
        if _reused_ae_dropped:
            _cutout_cap = max(1, len(_reused_ae_dropped))
        elif _reused_ae_kept:
            # All previously rendered AE overlays are untouched outside invalidated_windows -> skip re-extraction.
            _cutout_cap = 0
            _want_mid_ae = False
    _req_popouts = (
        max(2, len(_reused_ae_dropped) + 1)
        if _reused_ae_dropped
        else ((max(8, _cutout_cap + 2) if total_dur >= 75.0 else max(6, _cutout_cap + 1)) if _want_mid_ae else 3)
    )
    if _want_mid_ae or _want_ae_intro or _want_mihu_intro:
        _ae_bucket = re.sub(r"[^a-zA-Z0-9_-]", "_", out_dir.parent.name or "proj")[:48]
        _ae_pub_dir = DIR_REMOTION / "public" / "_ae_popouts_tmp" / _ae_bucket
        _sec_ac_ae = str(vd.get("secondary_accent_color") or "").strip() or "#38BDF8"
        _ae_popouts: list[dict[str, Any]] = []
        _ae_fx = None
        _ae_fp_on = False
        try:
            import ae_motion_fx as _ae_fx_mod
            _ae_fx = _ae_fx_mod
            _ae_face_mask_fn = None
            _ae_fp_file_exists = bool(project_root is not None and (Path(project_root) / "04_workspace" / "face_privacy" / "faces.json").is_file())
            _ae_fp_on = bool(
                project_root is not None
                and (
                    (isinstance(face_privacy_cfg, dict) and bool(face_privacy_cfg.get("enabled")))
                    or (face_privacy_cfg is None and _ae_fp_file_exists)
                )
            )
            if _ae_fp_on:
                def _ae_face_mask_fn(rgb_arr: Any) -> Any:
                    try:
                        import face_privacy as _fp_ae
                        return _fp_ae.mask_single_rgb_frame_for_project(
                            rgb_arr, project_root, override_cfg=face_privacy_cfg, strict_privacy=True,
                        )
                    except Exception:
                        return rgb_arr
            _ae_popouts = _ae_fx.extract_subject_popout_assets(
                plan, chapter_script, out_dir / "_ae_popouts",
                max_popouts=_req_popouts, content_vibe=str(vd.get("content_vibe") or "pov_comedy"),
                min_gap_sec=7.0,
                blocked_windows=_ae_blocked,
                caption_sentences=caption_sentences,
                face_mask_fn=_ae_face_mask_fn,
                allow_any_vibe=(_want_ae_intro or _want_mihu_intro),
            )
            if _ae_popouts:
                _ae_pub_dir.mkdir(parents=True, exist_ok=True)
            # Signature MiHu 3D Brand Intro (Three.js WebGL + AE flash montage, overview_mode == "mihu_brand_intro")
            if _want_mihu_intro:
                try:
                    _flash_list_m: list[str] = []
                    for _fp_it in _ae_popouts[:3]:
                        _fbg = Path(_fp_it["bg_path"])
                        if _fbg.is_file():
                            _ae_pub_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(_fbg, _ae_pub_dir / _fbg.name)
                            _flash_list_m.append(f"_ae_popouts_tmp/{_ae_bucket}/{_fbg.name}")
                    _ov_win_m = (plan or {}).get("overview_window")
                    _ov_dur_m = (
                        float(_ov_win_m[1]) - float(_ov_win_m[0])
                        if isinstance(_ov_win_m, (list, tuple)) and len(_ov_win_m) == 2
                        else (2.6 if _has_cover_photo else 3.5)
                    )
                    _ov_dur_m = round(min(3.8, max(2.2, _ov_dur_m)), 2)
                    _mihu_hl = _clip_words(
                        str(chapter_script.get("video_title") or vd.get("vlog_title") or "PLOT TWIST!").strip(),
                        42,
                    ).upper()
                    _mihu_teaser = str(chapter_script.get("overview_hook") or "").strip()[:72]
                    _cover_photo_rel = ""
                    if photo_cards and photo_cards_dir and Path(photo_cards_dir).is_dir():
                        for _cpc in photo_cards:
                            if isinstance(_cpc, dict) and _cpc.get("enabled", True) and bool(_cpc.get("use_as_cover")):
                                _cfn = Path(str(_cpc.get("filename") or "")).name
                                _csrc = Path(photo_cards_dir) / _cfn
                                if _csrc.is_file():
                                    _ae_pub_dir.mkdir(parents=True, exist_ok=True)
                                    shutil.copy2(_csrc, _ae_pub_dir / f"cover_{_cfn}")
                                    _cover_photo_rel = f"_ae_popouts_tmp/{_ae_bucket}/cover_{_cfn}"
                                    break
                    _b_len_m = len(overlays)
                    _render_one(
                        "VlogAeMiHuBrandIntro",
                        {
                            "brandName": "MiHu",
                            "headline": _mihu_hl,
                            "teaserText": _mihu_teaser,
                            "tagline": "ORIGINAL FILM",
                            "coverPhotoSrc": _cover_photo_rel,
                            "showBrandMark": _show_mihu_brand,
                            "flashFrames": _flash_list_m,
                            "accentColor": accent_color or "#F5F5F4",
                            "secondaryColor": _sec_ac_ae or "#A1A1AA",
                            "durationSec": _ov_dur_m,
                            "width": ov_w, "height": ov_h,
                            "aspectRatio": aspect_ratio, "ui_v": 6,
                        },
                        "ae_mihu_intro_01.webm", 0.0, _ov_dur_m,
                    )
                    if len(overlays) > _b_len_m:
                        _mihu_intros_rendered += 1
                        _ae_blocked.append((0.0, max(2.6, _ov_dur_m)))
                        _special_blocked.append((0.0, max(2.6, _ov_dur_m)))
                        # Keep speaker badges out of the opening cover window
                        card_blocked.append((0.0, max(2.6, _ov_dur_m)))
                except Exception as _mihu_exc:
                    print(f"[AE Motion v87 WARN:mihu_intro] {_mihu_exc}", flush=True)
            # AI-Directed AE Super-Hook Intro (overview_mode == "ae_hook_intro")
            if str((plan or {}).get("overview_mode") or "").strip().lower() == "ae_hook_intro" and _ae_popouts:
                try:
                    _hero = _ae_popouts[0]
                    _h_bg_src, _h_fg_src = Path(_hero["bg_path"]), Path(_hero["fg_path"])
                    if _h_bg_src.is_file():
                        shutil.copy2(_h_bg_src, _ae_pub_dir / _h_bg_src.name)
                        if _h_fg_src.is_file():
                            shutil.copy2(_h_fg_src, _ae_pub_dir / _h_fg_src.name)
                        _flash_list: list[str] = []
                        for _fp_it in _ae_popouts[:3]:
                            _fbg = Path(_fp_it["bg_path"])
                            if _fbg.is_file():
                                shutil.copy2(_fbg, _ae_pub_dir / _fbg.name)
                                _flash_list.append(f"_ae_popouts_tmp/{_ae_bucket}/{_fbg.name}")
                        _ov_win = (plan or {}).get("overview_window")
                        _ov_dur = (
                            float(_ov_win[1]) - float(_ov_win[0])
                            if isinstance(_ov_win, (list, tuple)) and len(_ov_win) == 2
                            else 3.5
                        )
                        _ov_dur = round(min(3.8, max(2.8, _ov_dur)), 2)
                        _intro_hl = _ae_fx._clean_popout_headline(
                            str(chapter_script.get("video_title") or vd.get("vlog_title") or _hero.get("headline") or "XEM NGAY!")
                        )
                        _intro_teaser = str(chapter_script.get("overview_hook") or "").strip()[:72]
                        _b_len_i = len(overlays)
                        _render_one(
                            "VlogAeHookIntro",
                            {
                                "heroBgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_h_bg_src.name}",
                                "heroFgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_h_fg_src.name}" if _h_fg_src.is_file() else "",
                                "flashFrames": _flash_list,
                                "headline": _intro_hl,
                                "teaserText": _intro_teaser,
                                "vibeTag": "✨ AI DIRECTOR INTRO",
                                "accentColor": accent_color,
                                "secondaryColor": _sec_ac_ae,
                                "sourceAspect": float(_hero.get("aspect") or 0.0),
                                "faceCy": float(_hero.get("face_cy") or 40.0),
                                "durationSec": _ov_dur,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 1,
                            },
                            "ae_hook_intro_01.webm", 0.0, _ov_dur,
                        )
                        if len(overlays) > _b_len_i:
                            _hook_intros_rendered += 1
                            _ae_blocked.append((0.0, _ov_dur))
                            _special_blocked.append((0.0, _ov_dur))
                except Exception as _ae_intro_exc:
                    print(f"[AE Motion v82 WARN:hook_intro] {_ae_intro_exc}", flush=True)

            def _find_free_ae_slot(pref_t: float, dur: float, lo: float, hi: float, blocked: list[tuple[float, float]], buf: float = 0.35) -> float | None:
                lo_c = max(_fx_lo, lo)
                hi_c = min(_fx_hi, hi) - dur
                if hi_c <= lo_c:
                    return None
                cands = [pref_t]
                for delta in (1.5, -1.5, 3.0, -3.0, 4.5, -4.5, 6.0, -6.0, 8.0, -8.0, 10.0, -10.0):
                    cands.append(pref_t + delta)
                t_scan = lo_c
                while t_scan <= hi_c:
                    cands.append(t_scan)
                    t_scan += 2.0
                for t_c in cands:
                    if t_c < lo_c or t_c > hi_c:
                        continue
                    if not any(t_c < b_en + buf and t_c + dur > b_st - buf for b_st, b_en in blocked):
                        return round(t_c, 2)
                return None

            # v94 PRIORITY: Render AutoSub Typo v2 & Three.js 3D Animated Props IMMEDIATELY after intro
            # so legacy AE cutout loops NEVER starve them of timeline slots!
            try:
                if _want_mid_ae and caption_sentences and total_dur >= 24.0:
                    import random as _rand_typo
                    _typo_variants = ("stacked_script", "script_editorial", "minimal_pop")
                    _typo_max = 4 if total_dur >= 75.0 else (3 if total_dur >= 60.0 else 2)
                    if _typo_max == 4:
                        _typo_windows = [(0.08, 0.26, 0.16), (0.28, 0.48, 0.37), (0.50, 0.70, 0.59), (0.72, 0.91, 0.80)]
                    elif _typo_max == 3:
                        _typo_windows = [(0.10, 0.34, 0.20), (0.36, 0.62, 0.49), (0.64, 0.90, 0.76)]
                    else:
                        _typo_windows = [(0.14, 0.44, 0.24), (0.48, 0.84, 0.62)]
                    # Prefer clean centered/top safe presets on 16:9 so typo never drifts into dark sidebars
                    if str(aspect_ratio or "").strip() == "16:9":
                        _non_center_pos = ["top_center", "upper_right", "upper_left"]
                    else:
                        _non_center_pos = ["upper_right", "mid_left", "upper_left", "mid_right", "top_center"]
                        _rand_typo.shuffle(_non_center_pos)
                    _typo_positions = _non_center_pos + ["center"]
                    _scored_caps: list[tuple[float, float, float, str]] = []
                    for _cs in caption_sentences:
                        if not isinstance(_cs, (list, tuple)) or len(_cs) < 3:
                            continue
                        try:
                            _s0, _s1, _stx = float(_cs[0]), float(_cs[1]), str(_cs[2]).strip()
                        except (TypeError, ValueError):
                            continue
                        _wc = len(_stx.split())
                        if _wc < 3 or _s1 <= _s0 + 0.35:
                            continue
                        _sc = 0.0
                        if "!" in _stx:
                            _sc += 3.0
                        if "?" in _stx:
                            _sc += 2.2
                        if 3 <= _wc <= 9:
                            _sc += 2.5
                        elif _wc <= 12:
                            _sc += 1.0
                        _low_t = _stx.lower()
                        if any(_kw in _low_t for _kw in ("ủa", "trời", "xỉu", "toang", "lật kèo", "gãy", "chết", "plot twist", "sập", "phá sản", "đỉnh", "căng", "sốc", "bí mật", "nghi", "thật hay thách")):
                            _sc += 2.5
                        _scored_caps.append((_sc, _s0, _s1, _stx))
                    _used_typo_texts: set[str] = set()
                    for _ti, (_wlo, _whi, _wpref) in enumerate(_typo_windows):
                        if _typo_subs_rendered >= _typo_max:
                            break
                        _t_dur = 2.0
                        _cand_list = [
                            c for c in _scored_caps
                            if total_dur * _wlo <= (c[1] + c[2]) * 0.5 <= total_dur * _whi
                            and c[3] not in _used_typo_texts
                        ]
                        _cand_list.sort(key=lambda x: (-x[0], abs((x[1] + x[2]) * 0.5 - total_dur * _wpref)))
                        _picked_t = None
                        _best_sent = ""
                        for _sc_v, _s0, _s1, _stx in _cand_list[:6]:
                            _mid = (_s0 + _s1) * 0.5
                            _t_try = _find_free_ae_slot(
                                max(total_dur * _wlo, _mid - 0.5), _t_dur,
                                total_dur * _wlo, total_dur * _whi,
                                _ae_blocked + _special_blocked, buf=0.30,
                            )
                            if _t_try is not None:
                                _picked_t = _t_try
                                _best_sent = _stx
                                break
                        if _picked_t is None:
                            _picked_t = _find_free_ae_slot(
                                total_dur * _wpref, _t_dur,
                                total_dur * _wlo, total_dur * _whi,
                                _ae_blocked + _special_blocked, buf=0.30,
                            )
                            if _picked_t is None:
                                continue
                            _best_sd = 99.0
                            for _sc_v, _s0, _s1, _stx in _scored_caps:
                                if _stx in _used_typo_texts:
                                    continue
                                _t_dist = abs((_s0 + _s1) * 0.5 - (_picked_t + _t_dur * 0.5))
                                if _t_dist <= 1.4 and _t_dist < _best_sd:
                                    _best_sd = _t_dist
                                    _best_sent = _stx
                        if not _best_sent:
                            continue
                        _used_typo_texts.add(_best_sent)
                        _tw = _best_sent.split()
                        _var_t = _typo_variants[_ti % len(_typo_variants)]
                        if _var_t == "stacked_script":
                            _cut = min(4, max(2, len(_tw) - 2))
                            _top_t = _ae_fx.smart_vi_headline(" ".join(_tw[:_cut]), max_words=4, max_chars=28, fallback=" ".join(_tw[:_cut]).upper()) if _ae_fx else " ".join(_tw[:_cut])
                            _scr_w = " ".join(_tw[_cut:min(_cut + 2, len(_tw))]) or _tw[-1]
                            _bot_l = ""
                        elif _var_t == "script_editorial":
                            _scr_w = " ".join(_tw[:2])
                            _top_t = _scr_w
                            _bot_l = " ".join(_tw[2:9])
                        else:
                            _top_t = _ae_fx.smart_vi_headline(_best_sent, max_words=5, max_chars=30, fallback=_best_sent) if _ae_fx else " ".join(_tw[:4])
                            _scr_w = _top_t
                            _bot_l = ""
                        _b_len = len(overlays)
                        _pos_preset = _typo_positions[_typo_subs_rendered % len(_typo_positions)]
                        _render_one(
                            "VlogAeTypoKineticSub",
                            {
                                "topText": _top_t[:32],
                                "scriptWord": _scr_w[:32],
                                "bottomLine": _bot_l[:48],
                                "variant": _var_t,
                                "positionPreset": _pos_preset,
                                "accentColor": accent_color or "#FACC15",
                                "durationSec": _t_dur,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 4,
                            },
                            f"ae_typo_v2_{_typo_subs_rendered + 1:02d}.webm", _picked_t, _t_dur,
                        )
                        if len(overlays) > _b_len:
                            _typo_subs_rendered += 1
                            _ae_blocked.append((_picked_t, _picked_t + _t_dur))
                            _special_blocked.append((_picked_t, _picked_t + _t_dur))
                            _ae_overlay_events.append({
                                "kind": "typo",
                                "start_sec": round(_picked_t, 2),
                                "end_sec": round(_picked_t + _t_dur, 2),
                                "mid_sec": round(_picked_t + _t_dur * 0.5, 2),
                                "headline": str(_scr_w or _top_t)[:40],
                                "source_portrait": False,
                            })
            except Exception as _ae_typo_exc:
                print(f"[AE Motion v94 WARN:typo_v2] {_ae_typo_exc}", flush=True)

            try:
                _enable_3d_props = bool((vd or {}).get("enable_3d_props", False))
                if _enable_3d_props and _want_mid_ae and total_dur >= 24.0:
                    _vibe_3d_map: dict[str, list[tuple[str, str, str]]] = {
                        "detective_mystery": [("mystery_loupe", "PHÁT HIỆN LẠ!", "3D CLUE"), ("plot_twist_bolt", "PLOT TWIST!", "3D TWIST")],
                        "pov_comedy": [("plot_twist_bolt", "LẬT KÈO!", "3D TWIST"), ("cyber_mascot", "CỨU CÁI NẾT", "3D MASCOT")],
                        "vlog_genz": [("cyber_mascot", "SLAY QUÁ!", "3D MASCOT"), ("heart_fire_burst", "QUÁ CHÁY!", "3D VIBE")],
                        "food_cafe": [("gold_trophy", "ĐỈNH CHÓP!", "3D RATE"), ("heart_fire_burst", "NGON XỈU!", "3D FOOD")],
                        "movie_recap": [("cinema_clapper", "TAKE 01!", "3D CINEMA"), ("plot_twist_bolt", "BẺ LÁI GẮT!", "3D TWIST")],
                        "rpg_quest": [("gold_trophy", "LOOT XỊN!", "3D QUEST"), ("plot_twist_bolt", "BOSS ẨN!", "3D ALERT")],
                        "couple_debate": [("plot_twist_bolt", "PHẢN DAM!", "3D DEBATE"), ("heart_fire_burst", "CUTE QUÁ!", "3D VIBE")],
                    }
                    _vibe_key_3d = str(vd.get("content_vibe") or "pov_comedy").strip().lower()
                    _3d_pool = _vibe_3d_map.get(_vibe_key_3d) or [
                        ("plot_twist_bolt", "PLOT TWIST!", "3D FX"),
                        ("gold_trophy", "HIGHLIGHT!", "3D AWARD"),
                    ]
                    _3d_max = 2 if total_dur >= 58.0 else 1
                    _3d_anchors = [total_dur * 0.32, total_dur * 0.70]
                    def _extract_3d_prop_punchline(caps: Any, target_t: float, fallback_lbl: str) -> str:
                        best_txt = ""
                        best_d = 99.0
                        for cs in (caps or []):
                            if not isinstance(cs, (list, tuple)) or len(cs) < 3:
                                continue
                            try:
                                st_c, en_c, tx_c = float(cs[0]), float(cs[1]), str(cs[2]).strip()
                            except (TypeError, ValueError):
                                continue
                            mid_c = (st_c + en_c) * 0.5
                            d_c = abs(mid_c - target_t)
                            if d_c <= 2.5 and d_c < best_d and len(tx_c.split()) >= 2:
                                best_d = d_c
                                best_txt = tx_c
                        if not best_txt:
                            return fallback_lbl
                        if _ae_fx is not None:
                            return _ae_fx.smart_vi_headline(best_txt, max_words=4, max_chars=24, fallback=fallback_lbl)
                        return fallback_lbl

                    for _i3d in range(_3d_max):
                        _m3d_id, _m3d_lbl, _m3d_sub = _3d_pool[_i3d % len(_3d_pool)]
                        _m3d_dur = 2.4
                        _m3d_t = _find_free_ae_slot(
                            _3d_anchors[_i3d], _m3d_dur,
                            total_dur * (0.16 if _i3d == 0 else 0.54),
                            total_dur * (0.48 if _i3d == 0 else 0.90),
                            _ae_blocked + _special_blocked, buf=0.30,
                        )
                        if _m3d_t is None:
                            continue
                        _m3d_live_lbl = _extract_3d_prop_punchline(caption_sentences, _m3d_t + _m3d_dur * 0.5, _m3d_lbl)
                        _b_len = len(overlays)
                        _render_one(
                            "VlogAe3DPropBadge",
                            {
                                "modelId": _m3d_id,
                                "label": _m3d_live_lbl,
                                "sublabel": _m3d_sub,
                                "position": "top-right" if _i3d % 2 == 0 else "top-left",
                                "accentColor": accent_color or "#FACC15",
                                "secondaryColor": _sec_ac_ae or "#38BDF8",
                                "durationSec": _m3d_dur,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 2,
                            },
                            f"ae_3d_prop_{_props_3d_rendered + 1:02d}.webm", _m3d_t, _m3d_dur,
                        )
                        if len(overlays) > _b_len:
                            _props_3d_rendered += 1
                            _ae_blocked.append((_m3d_t, _m3d_t + _m3d_dur))
                            _special_blocked.append((_m3d_t, _m3d_t + _m3d_dur))
            except Exception as _ae_3d_exc:
                print(f"[AE Motion v94 WARN:3d_props] {_ae_3d_exc}", flush=True)
            # Vibe-seeded rotation across 15 distinct AE cutout styles (v120.0) so every video feels fresh
            _cutout_order = (
                _ae_fx.select_cutout_styles_for_vibe(
                    str(vd.get("content_vibe") or ""),
                    f"{chapter_script.get('video_title')}:{len(chapters_list)}",
                )
                if _ae_fx is not None and hasattr(_ae_fx, "select_cutout_styles_for_vibe")
                else [
                    "popout", "mag_cover", "polaroid_scatter", "ripped_paper",
                    "neon_hud", "vhs_rewind", "film_freeze", "split_cutout",
                    "comic_halftone", "glass_receipt", "spotlight_dossier",
                    "camera_viewfinder", "breaking_news", "scrapbook_tape", "cinema_letterbox",
                ]
            )
            for _ppi, _pp in enumerate(_ae_popouts):
                _cut_total = (
                    _popouts_rendered + _mag_covers_rendered + _polaroid_scatters_rendered
                    + _ripped_papers_rendered + _neon_huds_rendered + _vhs_freezes_rendered
                    + _film_freezes_rendered + _split_cutouts_rendered
                    + _comic_halftones_rendered + _glass_receipts_rendered + _dossiers_rendered
                    + _viewfinders_rendered + _breaking_news_rendered + _scrapbooks_rendered
                    + _cinema_letterboxes_rendered
                )
                if _cut_total >= _cutout_cap:
                    break
                _pt_t = float(_pp["at_sec"])
                _pt_dur = float(_pp["duration_sec"])
                if any(_pt_t < b_en and _pt_t + _pt_dur > b_st for b_st, b_en in _ae_blocked):
                    continue
                _bg_src = Path(_pp["bg_path"])
                _fg_src = Path(_pp["fg_path"])
                if not (_bg_src.is_file() and _fg_src.is_file()):
                    continue
                _bg_dst = _ae_pub_dir / _bg_src.name
                _fg_dst = _ae_pub_dir / _fg_src.name
                shutil.copy2(_bg_src, _bg_dst)
                shutil.copy2(_fg_src, _fg_dst)
                _src_aspect_ae = float(_pp.get("aspect") or 0.0)
                _is_port_ae = bool(_src_aspect_ae and _src_aspect_ae < 0.95)
                _face_cy_ae = float(_pp.get("face_cy") or 40.0)
                _face_cx_ae = float(_pp.get("face_cx") or 50.0)
                _b_len = len(overlays)
                _slot_kind = _cutout_order[_cut_total % len(_cutout_order)]
                _hl_ae = str(_pp.get("headline") or "").strip()
                if _slot_kind == "popout":
                    _hl_u = _hl_ae or "PLOT TWIST!"
                    _render_one(
                        "VlogSubjectPopout",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "sublabel": "FRAME FREEZE",
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 11,
                        },
                        f"ae_popout_{_popouts_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _popouts_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("popout", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "mag_cover":
                    _hl_u = _hl_ae or "ICONIC"
                    _render_one(
                        "VlogAeMagazineCover",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "issueText": "ISSUE 2026 · VIP",
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 5,
                        },
                        f"ae_mag_cover_{_mag_covers_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _mag_covers_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("mag_cover", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "polaroid_scatter":
                    _hl_u = _hl_ae or "KỶ NIỆM ĐẮT!"
                    _pl_date = time.strftime("%b %Y").upper()
                    _render_one(
                        "VlogAePolaroidScatter",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "dateStamp": _pl_date,
                            "locationTag": "SNAPSHOT",
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 2,
                        },
                        f"ae_polaroid_{_polaroid_scatters_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _polaroid_scatters_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("polaroid_scatter", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "ripped_paper":
                    _hl_u = _hl_ae or "QUÁ ĐỈNH!"
                    _render_one(
                        "VlogAeRippedPaperCutout",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "stickerTag": "ZINE CUT",
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 3,
                        },
                        f"ae_ripped_paper_{_ripped_papers_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _ripped_papers_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("ripped_paper", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "neon_hud":
                    _hl_u = _hl_ae or "MAIN CHARACTER"
                    _nh_vibe = str(vd.get("content_vibe") or "").strip().lower()
                    _nh_stats = (
                        ("ĐỘ LẦY", 98, "ĐỘ CHỊU CHƠI", 96, "DRAMA", 92)
                        if _nh_vibe in ("pov_comedy", "vlog_genz", "couple_debate")
                        else (("NGON", 97, "VIBE QUÁN", 95, "NO NÊ", 94) if _nh_vibe == "food_cafe"
                              else ("CHARM", 98, "VIBE", 96, "HIGHLIGHT", 99))
                    )
                    _render_one(
                        "VlogAeNeonCyberHud",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "stat1Label": _nh_stats[0], "stat1Pct": _nh_stats[1],
                            "stat2Label": _nh_stats[2], "stat2Pct": _nh_stats[3],
                            "stat3Label": _nh_stats[4], "stat3Pct": _nh_stats[5],
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 3,
                        },
                        f"ae_neon_hud_{_neon_huds_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _neon_huds_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("neon_hud", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "vhs_rewind":
                    _hl_u = _hl_ae or "PAUSE LẠI!"
                    _mm_tc = int(_pt_t // 60)
                    _ss_tc = int(_pt_t % 60)
                    _ff_tc = int((_pt_t - int(_pt_t)) * 30)
                    _render_one(
                        "VlogAeVHSRewindFreeze",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "timecode": f"{_mm_tc:02d}:{_ss_tc:02d}:{_ff_tc:02d}",
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 2,
                        },
                        f"ae_vhs_rewind_{_vhs_freezes_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _vhs_freezes_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("vhs_rewind", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "film_freeze":
                    _hl_u = _hl_ae or "HIGHLIGHT!"
                    _ff_scene = f"SCENE {_cut_total + 1:02d}"
                    _ff_date = time.strftime("%b %Y").upper()
                    _render_one(
                        "VlogAeFilmFreeze",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "sceneTag": _ff_scene,
                            "dateStamp": _ff_date,
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 4,
                        },
                        f"ae_film_freeze_{_film_freezes_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _film_freezes_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("film_freeze", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "comic_halftone":
                    _hl_u = _hl_ae or "ỦA ALO?!"
                    _render_one(
                        "VlogAeComicHalftone",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "comicTag": "PLOT TWIST!",
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_comic_halftone_{_comic_halftones_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _comic_halftones_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("comic_halftone", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "glass_receipt":
                    _hl_u = _hl_ae or "HÓA ĐƠN KỶ NIỆM"
                    _gr_vibe = str(vd.get("content_vibe") or "").strip().lower()
                    _gr_items = (
                        ("ĐỘ NGON THẬT", "9.5/10", "ĐỘ NO NÊ", "100%", "CHỐT QUÁN!")
                        if _gr_vibe == "food_cafe"
                        else ("ĐỘ VUI HỘI NÀY", "99%", "ĐỘ BẤT ỔN", "100%", "ĐÃ CHỐT!")
                    )
                    _render_one(
                        "VlogAeGlassReceipt",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "item1Label": _gr_items[0], "item1Val": _gr_items[1],
                            "item2Label": _gr_items[2], "item2Val": _gr_items[3],
                            "totalLabel": "TỔNG KẾT", "totalVal": "VÔ GIÁ",
                            "stampText": _gr_items[4],
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_glass_receipt_{_glass_receipts_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _glass_receipts_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("glass_receipt", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "spotlight_dossier":
                    _hl_u = _hl_ae or "NHÂN VẬT CHÍNH"
                    _render_one(
                        "VlogAeSpotlightDossier",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "roleTag": "HỒ SƠ NHÂN VẬT",
                            "trait1": "Năng lượng 100%",
                            "trait2": "Tâm điểm buổi tiệc",
                            "ratingText": "10/10",
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_dossier_{_dossiers_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _dossiers_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("spotlight_dossier", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "camera_viewfinder":
                    _hl_u = _hl_ae or "BẮT TRỌN KHOẢNH KHẮC"
                    _render_one(
                        "VlogAeCameraViewfinder",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "recLabel": "REC · 4K 60P",
                            "lensInfo": "F1.8 · ISO 200 · AF-C",
                            "accentColor": "#22C55E",
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_viewfinder_{_viewfinders_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _viewfinders_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("camera_viewfinder", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "breaking_news":
                    _hl_u = _hl_ae or "DIỄN BIẾN BẤT NGỜ"
                    _render_one(
                        "VlogAeBreakingNews",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "badgeText": "TIN KHẨN · LIVE",
                            "tickerText": f"{_hl_u} · KHOẢNH KHẮC KHÔNG THỂ BỎ LỠ · ",
                            "accentColor": "#DC2626",
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_breaking_news_{_breaking_news_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _breaking_news_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("breaking_news", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "scrapbook_tape":
                    _hl_u = _hl_ae or "KỶ NIỆM KHÓ QUÊN"
                    _render_one(
                        "VlogAeScrapbookTape",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "memoryTag": "SCRAPBOOK",
                            "dateStamp": time.strftime("%Y"),
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 2,
                        },
                        f"ae_scrapbook_{_scrapbooks_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _scrapbooks_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("scrapbook_tape", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                elif _slot_kind == "cinema_letterbox":
                    _hl_u = _hl_ae or "CAO TRÀO ĐIỆN ẢNH"
                    _render_one(
                        "VlogAeCinemaLetterbox",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "sceneTag": f"ACT {(_cut_total % 3) + 1:02d} · 2.39:1",
                            "accentColor": accent_color,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _pt_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 1,
                        },
                        f"ae_cinema_letterbox_{_cinema_letterboxes_rendered + 1:02d}.webm", _pt_t, _pt_dur,
                    )
                    if len(overlays) > _b_len:
                        _cinema_letterboxes_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _special_blocked.append((_pt_t, _pt_t + _pt_dur))
                        _record_ae_event("cinema_letterbox", _pt_t, _pt_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
                else:
                    _hl_u = _hl_ae or "LÊN ĐỒ CHÁY!"
                    _sp_dur = min(1.55, _pt_dur)
                    _render_one(
                        "VlogAeSplitCutout",
                        {
                            "bgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bg_src.name}",
                            "fgSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_fg_src.name}",
                            "headline": _hl_u,
                            "sublabel": "SPLIT CUT",
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "sourceAspect": _src_aspect_ae,
                            "faceCy": _face_cy_ae, "faceCx": _face_cx_ae,
                            "durationSec": _sp_dur,
                            "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 6,
                        },
                        f"ae_split_cutout_{_split_cutouts_rendered + 1:02d}.webm", _pt_t, _sp_dur,
                    )
                    if len(overlays) > _b_len:
                        _split_cutouts_rendered += 1
                        _ae_blocked.append((_pt_t, _pt_t + _sp_dur))
                        _special_blocked.append((_pt_t, _pt_t + _sp_dur))
                        _record_ae_event("split_cutout", _pt_t, _sp_dur, _hl_u, source_portrait=_is_port_ae)
                        if _pp.get("source_clip"):
                            _used_ae_sources.add(str(_pp["source_clip"]))
        except Exception as _ae_cut_exc:
            print(f"[AE Motion v77 WARN:cutouts] {_ae_cut_exc}", flush=True)

        # Face-tracked Effects: up to 2× VlogAeSpotlight + 2× face_callout on distinct unblocked clips
        try:
            if _ae_fx is not None and _want_mid_ae:
                _spot_labels = [("GỒNG NÉT", "10/10"), ("TÂM ĐIỂM", "VIP"), ("SLAY QUÁ!", "100%"), ("REAL VIBE", "9.5/10")]
                _fc_labels = [("Ủa gì vậy?", "BIỂU CẢM ĐẮT"), ("Tâm điểm!", "CAMERA LOCK"), ("Căng rồi!", "REAL REACTION"), ("Đẹp xỉu!", "MAIN CHARACTER")]
                _fc_clips = [
                    cl for cl in ((plan or {}).get("segments") or (plan or {}).get("clips") or [])
                    if isinstance(cl, dict) and not cl.get("is_overview") and cl.get("abs_path")
                    and (float(cl.get("timeline_end") or 0.0) - float(cl.get("timeline_start") or 0.0)) >= 1.8
                ]
                _fc_clips.sort(key=lambda cl: (1 if Path(str(cl.get("abs_path") or "")).name in _used_ae_sources else 0, float(cl.get("timeline_start") or 0.0)))
                _spot_max_ae = 1 if stk_mode == "minimal" else 2
                _fc_max_ae = 0 if stk_mode == "minimal" else 2
                for _fci, _fcl in enumerate(_fc_clips):
                    if _spotlights_rendered >= _spot_max_ae and _face_callouts_rendered >= _fc_max_ae:
                        break
                    _ft_st = round(float(_fcl.get("timeline_start") or 0.0) + 0.15, 2)
                    _ft_dur = round(min(1.95, max(1.45, float(_fcl.get("timeline_end") or 0.0) - _ft_st - 0.15)), 2)
                    if _ft_st < _fx_lo or _ft_st + _ft_dur > _fx_hi:
                        continue
                    if any(_ft_st < b_en + 0.3 and _ft_st + _ft_dur > b_st - 0.3 for b_st, b_en in _ae_blocked):
                        continue
                    _pl_cfg_ae = (plan or {}).get("portrait_landscape_layout") if isinstance((plan or {}).get("portrait_landscape_layout"), dict) else {}
                    _pl_mode_eff = str((_pl_cfg_ae.get("overrides") or {}).get(str(_fcl.get("source") or "")) or _pl_cfg_ae.get("mode") or "fit")
                    _fcl_is_portrait = False
                    try:
                        _fp_b = find_binary("ffprobe")
                        _fcl_p = Path(str(_fcl["abs_path"]))
                        if _fp_b and _fcl_p.is_file():
                            _st_f = _fcl_p.stat()
                            _fcl_is_portrait = bool(_portrait_display_source(_fp_b, _fcl_p, _st_f.st_mtime_ns, _st_f.st_size))
                    except Exception:
                        _fcl_is_portrait = False
                    _track_pts = _ae_fx.track_face_callout_keyframes(
                        str(_fcl["abs_path"]), float(_fcl.get("start") or 0.0) + 0.15, _ft_dur,
                        target_w=ov_w, target_h=ov_h, layout_mode=_pl_mode_eff,
                    )
                    if not _track_pts:
                        continue
                    _xs = [float(p.get("x") or 50.0) for p in _track_pts]
                    _b_len = len(overlays)
                    _ft_total = _spotlights_rendered + _face_callouts_rendered
                    _want_spot = (_ft_total % 2 == 0 and _spotlights_rendered < _spot_max_ae) or _face_callouts_rendered >= _fc_max_ae
                    if _want_spot:
                        _sl_lbl, _sl_sc = _spot_labels[_spotlights_rendered % len(_spot_labels)]
                        _sp_d = min(1.85, _ft_dur)
                        _render_one(
                            "VlogAeSpotlight",
                            {
                                "trackPoints": _track_pts,
                                "label": _sl_lbl,
                                "scoreText": _sl_sc,
                                "accentColor": accent_color,
                                "durationSec": _sp_d,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 2,
                            },
                            f"ae_spotlight_{_spotlights_rendered + 1:02d}.webm", _ft_st, _sp_d,
                        )
                        if len(overlays) > _b_len:
                            _spotlights_rendered += 1
                            _ae_blocked.append((_ft_st, _ft_st + _sp_d))
                            _special_blocked.append((_ft_st, _ft_st + _sp_d))
                            _ae_overlay_events.append({
                                "kind": "spotlight", "start_sec": round(_ft_st, 2), "end_sec": round(_ft_st + _sp_d, 2),
                                "mid_sec": round(_ft_st + _sp_d * 0.5, 2), "headline": _sl_lbl,
                                "track_x_range": [round(min(_xs), 2), round(max(_xs), 2)],
                                "source_portrait": _fcl_is_portrait,
                            })
                    else:
                        _fc_lbl, _fc_sub = _fc_labels[_face_callouts_rendered % len(_fc_labels)]
                        _render_one(
                            "VlogStickerOverlay",
                            {
                                "reactionSrc": "", "motion": "", "micro": False,
                                "emoji": "💭", "label": _fc_lbl, "sublabel": _fc_sub,
                                "position": "top-left", "variant": "face_callout",
                                "trackPoints": _track_pts,
                                "targetX": _track_pts[0]["x"], "targetY": _track_pts[0]["y"],
                                "showArrow": True, "accentColor": accent_color,
                                "durationSec": _ft_dur, "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 22,
                            },
                            f"ae_face_callout_{_face_callouts_rendered + 1:02d}.webm", _ft_st, _ft_dur,
                        )
                        if len(overlays) > _b_len:
                            _face_callouts_rendered += 1
                            _ae_blocked.append((_ft_st, _ft_st + _ft_dur))
                            _special_blocked.append((_ft_st, _ft_st + _ft_dur))
                            _ae_overlay_events.append({
                                "kind": "face_callout", "start_sec": round(_ft_st, 2), "end_sec": round(_ft_st + _ft_dur, 2),
                                "mid_sec": round(_ft_st + _ft_dur * 0.5, 2), "headline": _fc_lbl,
                                "track_x_range": [round(min(_xs), 2), round(max(_xs), 2)],
                                "source_portrait": _fcl_is_portrait,
                            })
        except Exception as _ae_ft_exc:
            print(f"[AE Motion v77 WARN:face_track] {_ae_ft_exc}", flush=True)

        # Before/After Flash Compare Wipe (1× on 45s+ clips, ~48%–80%)
        try:
            if _want_mid_ae and total_dur >= 45.0 and len(_ae_popouts) >= 2:
                _sorted_pp = sorted(_ae_popouts, key=lambda x: float(x.get("at_sec") or 0.0))
                _pp_bef, _pp_aft = _sorted_pp[0], _sorted_pp[-1]
                _b_src_p, _a_src_p = Path(_pp_bef["bg_path"]), Path(_pp_aft["bg_path"])
                if _b_src_p.is_file() and _a_src_p.is_file() and _b_src_p != _a_src_p:
                    _fcmp_dur = 1.8
                    _fcmp_t = _find_free_ae_slot(
                        total_dur * 0.62, _fcmp_dur, total_dur * 0.48, total_dur * 0.80,
                        _ae_blocked + _special_blocked, buf=0.35,
                    )
                    if _fcmp_t is not None:
                        _ae_pub_dir.mkdir(parents=True, exist_ok=True)
                        _bef_name, _aft_name = "compare_before.jpg", "compare_after.jpg"
                        shutil.copy2(_b_src_p, _ae_pub_dir / _bef_name)
                        shutil.copy2(_a_src_p, _ae_pub_dir / _aft_name)
                        _b_len = len(overlays)
                        _render_one(
                            "VlogAeFlashCompare",
                            {
                                "beforeSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_bef_name}",
                                "afterSrc": f"_ae_popouts_tmp/{_ae_bucket}/{_aft_name}",
                                "beforeLabel": "LÚC ĐẦU",
                                "afterLabel": "SAU ĐÓ",
                                "beforeAspect": float(_pp_bef.get("aspect") or 0.0),
                                "afterAspect": float(_pp_aft.get("aspect") or 0.0),
                                "accentColor": accent_color,
                                "durationSec": _fcmp_dur,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 2,
                            },
                            "ae_flash_compare_01.webm", _fcmp_t, _fcmp_dur,
                        )
                        if len(overlays) > _b_len:
                            _flash_compares_rendered += 1
                            _ae_blocked.append((_fcmp_t, _fcmp_t + _fcmp_dur))
                            _special_blocked.append((_fcmp_t, _fcmp_t + _fcmp_dur))
                            _record_ae_event("flash_compare", _fcmp_t, _fcmp_dur, "LÚC ĐẦU / SAU ĐÓ")
        except Exception as _ae_cmp_exc:
            print(f"[AE Motion v77 WARN:flash_compare] {_ae_cmp_exc}", flush=True)

        # Animated Viral HUD Stat Ring (1–2× transparent upper-right cards on 45s+ clips)
        try:
            if _want_mid_ae and stk_mode != "minimal" and total_dur >= 45.0:
                _vibe_stat_key = str(vd.get("content_vibe") or "").strip().lower()
                if _vibe_stat_key in ("vlog_genz", "travel_vlog", "outdoor_picnic"):
                    _stat_specs = [
                        (total_dur * 0.28, total_dur * 0.16, total_dur * 0.48, "ĐỘ CHỊU CHƠI", 99, "%", "Lên kèo là đi liền!"),
                        (total_dur * 0.70, total_dur * 0.52, total_dur * 0.86, "ĐỘ VUI CHUYẾN ĐI", 100, "%", "Không điểm chê!"),
                    ]
                elif _vibe_stat_key == "food_cafe":
                    _stat_specs = [
                        (total_dur * 0.28, total_dur * 0.16, total_dur * 0.48, "ĐỘ NGON THẬT", 95, "%", "Chốt đơn quay lại!"),
                        (total_dur * 0.70, total_dur * 0.52, total_dur * 0.86, "ĐỘ NO NÊ", 100, "%", "Cái bụng gật đầu!"),
                    ]
                elif _vibe_stat_key in ("couple_debate", "couple_podcast"):
                    _stat_specs = [
                        (total_dur * 0.28, total_dur * 0.16, total_dur * 0.48, "ĐỘ ĂN Ý", 92, "%", "Khịa nhau vẫn dính!"),
                        (total_dur * 0.70, total_dur * 0.52, total_dur * 0.86, "ĐỘ ĐÁNG YÊU", 100, "%", "Hết nước chấm!"),
                    ]
                elif _vibe_stat_key == "pov_comedy":
                    _stat_specs = [
                        (total_dur * 0.28, total_dur * 0.16, total_dur * 0.48, "ĐỘ LẦY HỘI NÀY", 99, "%", "Tỷ lệ giữ nết: 0%"),
                        (total_dur * 0.70, total_dur * 0.52, total_dur * 0.86, "ĐỘ BẺ LÁI", 100, "%", "Cười xỉu không phanh!"),
                    ]
                else:
                    _stat_specs = [
                        (total_dur * 0.28, total_dur * 0.16, total_dur * 0.48, "ĐỘ CUỐN VIDEO", 98, "%", "Xem một mạch luôn!"),
                        (total_dur * 0.70, total_dur * 0.52, total_dur * 0.86, "KHOẢNH KHẮC THẬT", 100, "%", "Không diễn lại được!"),
                    ]
                _sc_dur = 2.1
                for _sc_pref, _sc_lo, _sc_hi, _sc_lbl, _sc_val, _sc_suf, _sc_sub in _stat_specs:
                    if _stat_counters_rendered >= 2:
                        break
                    _sc_t = _find_free_ae_slot(
                        _sc_pref, _sc_dur, _sc_lo, _sc_hi,
                        _ae_blocked + _special_blocked, buf=0.30,
                    )
                    if _sc_t is None:
                        continue
                    _b_len = len(overlays)
                    _render_one(
                        "VlogAeStatCounter",
                        {
                            "label": _sc_lbl,
                            "valueNum": _sc_val,
                            "suffix": _sc_suf,
                            "subtext": _sc_sub,
                            "accentColor": accent_color,
                            "durationSec": _sc_dur,
                            "width": ov_w, "height": ov_h,
                            "aspectRatio": aspect_ratio, "ui_v": 1,
                        },
                        f"ae_stat_counter_{_stat_counters_rendered + 1:02d}.webm", _sc_t, _sc_dur,
                    )
                    if len(overlays) > _b_len:
                        _stat_counters_rendered += 1
                        _ae_blocked.append((_sc_t, _sc_t + _sc_dur))
                        _special_blocked.append((_sc_t, _sc_t + _sc_dur))
                        _record_ae_event("stat_counter", _sc_t, _sc_dur, _sc_lbl)
        except Exception as _ae_stat_exc:
            print(f"[AE Motion v77 WARN:stat_counter] {_ae_stat_exc}", flush=True)

        # Pro Cinematic Lower-Third (1–2 transparent editorial cards on 45s+ clips, 24%–82%)
        try:
            if _want_mid_ae and total_dur >= 45.0:
                _lt_cands: list[tuple[float, str, str, str]] = []
                _lt_chs = (chapter_script.get("chapters") if isinstance(chapter_script, dict) else None) or []
                for _ci, _ch in enumerate(_lt_chs):
                    if not isinstance(_ch, dict) or _ci == 0:
                        continue
                    _ch_st = float(_ch.get("start_sec") or 0.0)
                    _ch_en = float(_ch.get("end_sec") or _ch_st)
                    _ch_mid = _ch_st + max(3.5, (_ch_en - _ch_st) * 0.35)
                    _ch_t = str(_ch.get("chapter_title") or _ch.get("title") or "").strip()
                    _ch_sub = str(_ch.get("chapter_subtitle") or "").strip()[:56]
                    if _ch_t and total_dur * 0.24 <= _ch_mid <= total_dur * 0.82:
                        _ch_t_smart = _ae_fx.smart_vi_headline(_ch_t, max_words=6, max_chars=42, fallback=_ch_t[:42]) if _ae_fx is not None else _ch_t[:42]
                        _lt_cands.append((round(_ch_mid, 2), f"PHẦN {_ci + 1:02d} · HIGHLIGHT", _ch_t_smart, _ch_sub))
                if not _lt_cands and total_dur >= 50.0:
                    _lt_cands.append((round(total_dur * 0.50, 2), "BEHIND THE SCENES", "CẢNH ĐẮT GIÁ", "Khoảnh khắc thật không diễn lại được"))
                _lt_dur = 2.4
                for _lt_pref, _lt_kick, _lt_title, _lt_sub in _lt_cands:
                    if _lower_thirds_rendered >= 2:
                        break
                    _lt_st = _find_free_ae_slot(
                        _lt_pref, _lt_dur, total_dur * 0.24, total_dur * 0.82,
                        _ae_blocked + _special_blocked, buf=0.30,
                    )
                    if _lt_st is None:
                        continue
                    _b_len = len(overlays)
                    _render_one(
                        "VlogAeCinematicLowerThird",
                        {
                            "kicker": _lt_kick,
                            "title": _lt_title,
                            "subtitle": _lt_sub,
                            "accentColor": accent_color,
                            "durationSec": _lt_dur,
                            "width": ov_w, "height": ov_h,
                            "aspectRatio": aspect_ratio, "ui_v": 1,
                        },
                        f"ae_lower_third_{_lower_thirds_rendered + 1:02d}.webm", _lt_st, _lt_dur,
                    )
                    if len(overlays) > _b_len:
                        _lower_thirds_rendered += 1
                        _ae_blocked.append((_lt_st, _lt_st + _lt_dur))
                        _special_blocked.append((_lt_st, _lt_st + _lt_dur))
                        _record_ae_event("lower_third", _lt_st, _lt_dur, _lt_title)
        except Exception as _ae_lt_exc:
            print(f"[AE Motion v77 WARN:lower_third] {_ae_lt_exc}", flush=True)

        # Closing Meaning Highlight: Kinetic Quote Slam (68%–94%)
        try:
            if _want_mid_ae and caption_sentences and total_dur >= 20.0:
                _kw_heart = ("nhớ", "đáng", "thật", "khó bỏ", "thương", "đời", "cùng nhau", "cả năm", "hội này", "ấm", "cười", "xả vai", "sập kèo", "phá sản")
                _q_cands = []
                for _cs in caption_sentences:
                    if not isinstance(_cs, (list, tuple)) or len(_cs) < 3:
                        continue
                    try:
                        _qst, _qen, _qtx = float(_cs[0]), float(_cs[1]), str(_cs[2]).strip()
                    except (TypeError, ValueError):
                        continue
                    _qw = len(_qtx.split())
                    if _qst < total_dur * 0.68 or _qst > total_dur * 0.94 or _qw < 5 or _qw > 14:
                        continue
                    _q_sc = sum(3 for kw in _kw_heart if kw in _qtx.lower()) + (2 if _qst >= total_dur * 0.80 else 0)
                    _q_cands.append((_q_sc, _qst, min(2.6, max(2.0, _qen - _qst + 0.3)), _qtx))
                _q_cands.sort(key=lambda it: (it[0], it[1]), reverse=True)
                for _qsc, _qt_st, _qt_dur, _qt_txt in _q_cands:
                    if any(_qt_st < b_en and _qt_st + _qt_dur > b_st for b_st, b_en in _ae_blocked):
                        continue
                    _b_len = len(overlays)
                    _render_one(
                        "VlogAeKineticQuote",
                        {
                            "quoteText": _qt_txt,
                            "tagText": "KHOẢNH KHẮC ĐÁNG NHỚ" if _qsc >= 3 else "CHỐT HẠ",
                            "accentColor": accent_color,
                            "durationSec": _qt_dur,
                            "width": ov_w, "height": ov_h,
                            "aspectRatio": aspect_ratio, "ui_v": 3,
                        },
                        "ae_kinetic_quote_01.webm", _qt_st, _qt_dur,
                    )
                    if len(overlays) > _b_len:
                        _kinetic_quotes_rendered += 1
                        _ae_blocked.append((_qt_st, _qt_st + _qt_dur))
                        _special_blocked.append((_qt_st, _qt_st + _qt_dur))
                        _record_ae_event("kinetic_quote", _qt_st, _qt_dur, _qt_txt)
                    break
        except Exception as _ae_q_exc:
            print(f"[AE Motion v77 WARN:kinetic_quote] {_ae_q_exc}", flush=True)

        # High-energy Glitch Whip-Pan Kinetic Title Card (1× on 40s+ clips, no face required)
        try:
            if _want_mid_ae and stk_mode != "minimal" and total_dur >= 40.0:
                _gw_chs = (chapter_script.get("chapters") if isinstance(chapter_script, dict) else None) or []
                _gw_title = ""
                _gw_sub = ""
                for _gch in _gw_chs[1:] or _gw_chs:
                    if isinstance(_gch, dict) and str(_gch.get("chapter_title") or _gch.get("title") or "").strip():
                        _raw_gw = str(_gch.get("chapter_title") or _gch.get("title")).strip()
                        _gw_title = _ae_fx.smart_vi_headline(_raw_gw, max_words=5, max_chars=28, fallback="CÚ BẺ LÁI!") if _ae_fx is not None else _raw_gw
                        _gw_sub = str(_gch.get("chapter_subtitle") or "").strip()[:42]
                        break
                if not _gw_title:
                    _gw_title = "CÚ BẺ LÁI!"
                _gw_dur = 1.8
                _gw_t = _find_free_ae_slot(
                    total_dur * 0.42, _gw_dur, total_dur * 0.22, total_dur * 0.72,
                    _ae_blocked + _special_blocked, buf=0.35,
                )
                if _gw_t is not None:
                    _b_len = len(overlays)
                    _render_one(
                        "VlogAeGlitchWhipTitle",
                        {
                            "headline": _gw_title,
                            "subheadline": _gw_sub,
                            "tagText": "CHƯƠNG MỚI",
                            "accentColor": accent_color,
                            "secondaryColor": _sec_ac_ae,
                            "durationSec": _gw_dur,
                            "width": ov_w, "height": ov_h,
                            "aspectRatio": aspect_ratio, "ui_v": 2,
                        },
                        "ae_glitch_whip_01.webm", _gw_t, _gw_dur,
                    )
                    if len(overlays) > _b_len:
                        _glitch_whips_rendered += 1
                        _ae_blocked.append((_gw_t, _gw_t + _gw_dur))
                        _special_blocked.append((_gw_t, _gw_t + _gw_dur))
                        _record_ae_event("glitch_whip", _gw_t, _gw_dur, _gw_title)
        except Exception as _ae_gw_exc:
            print(f"[AE Motion v82 WARN:glitch_whip] {_ae_gw_exc}", flush=True)

        # 3-Panel Kinetic Split-Screen Slam (1× on 45s+ clips with 3 masked highlight frames)
        try:
            if _want_mid_ae and total_dur >= 45.0 and len(_ae_popouts) >= 3:
                _tri_frames: list[str] = []
                for _tpp in _ae_popouts[:3]:
                    _tp_p = Path(_tpp["bg_path"])
                    if _tp_p.is_file():
                        _ae_pub_dir.mkdir(parents=True, exist_ok=True)
                        _tp_name = f"triptych_{len(_tri_frames) + 1:02d}.jpg"
                        shutil.copy2(_tp_p, _ae_pub_dir / _tp_name)
                        _tri_frames.append(f"_ae_popouts_tmp/{_ae_bucket}/{_tp_name}")
                if len(_tri_frames) == 3:
                    _tri_dur = 2.1
                    _tri_t = _find_free_ae_slot(
                        total_dur * 0.56, _tri_dur, total_dur * 0.30, total_dur * 0.78,
                        _ae_blocked + _special_blocked, buf=0.35,
                    )
                    if _tri_t is not None:
                        _b_len = len(overlays)
                        _render_one(
                            "VlogAeTriptychSlam",
                            {
                                "frames": _tri_frames,
                                "headline": "TOP 3 KHOẢNH KHẮC",
                                "tagText": "HIGHLIGHT REEL",
                                "accentColor": accent_color,
                                "secondaryColor": _sec_ac_ae,
                                "durationSec": _tri_dur,
                                "width": ov_w, "height": ov_h,
                                "aspectRatio": aspect_ratio, "ui_v": 2,
                            },
                            "ae_triptych_01.webm", _tri_t, _tri_dur,
                        )
                        if len(overlays) > _b_len:
                            _triptychs_rendered += 1
                            _ae_blocked.append((_tri_t, _tri_t + _tri_dur))
                            _special_blocked.append((_tri_t, _tri_t + _tri_dur))
                            _record_ae_event("triptych", _tri_t, _tri_dur, "TOP 3 KHOẢNH KHẮC")
        except Exception as _ae_tri_exc:
            print(f"[AE Motion v86 WARN:triptych] {_ae_tri_exc}", flush=True)

        print(
            f"[AE Motion v120] mihu_intros={_mihu_intros_rendered} props_3d={_props_3d_rendered} typo_v2={_typo_subs_rendered} hook_intros={_hook_intros_rendered} popouts={_popouts_rendered} mag_covers={_mag_covers_rendered} "
            f"polaroids={_polaroid_scatters_rendered} ripped={_ripped_papers_rendered} neon_hud={_neon_huds_rendered} "
            f"vhs={_vhs_freezes_rendered} triptych={_triptychs_rendered} film_freezes={_film_freezes_rendered} "
            f"split_cutouts={_split_cutouts_rendered} comic={_comic_halftones_rendered} receipt={_glass_receipts_rendered} "
            f"dossier={_dossiers_rendered} viewfinder={_viewfinders_rendered} news={_breaking_news_rendered} "
            f"scrapbook={_scrapbooks_rendered} letterbox={_cinema_letterboxes_rendered} glitch_whips={_glitch_whips_rendered} flash_compares={_flash_compares_rendered} "
            f"stat_counters={_stat_counters_rendered} spotlights={_spotlights_rendered} face_callouts={_face_callouts_rendered} "
            f"lower_thirds={_lower_thirds_rendered} kinetic_quotes={_kinetic_quotes_rendered} ae_face_privacy={'ON' if _ae_fp_on else 'OFF'}",
            flush=True,
        )

    # 3e. Manual per-project photo cards (Polaroid / PiP / Film / Tabloid / SSR / Wanted) — fail-soft, no full-frame overlay
    _photo_cards_rendered = 0
    _photo_card_windows: list[tuple[float, float]] = []
    _enabled_photos = _select_condensed_photo_cards([
        pc for pc in (photo_cards or [])
        if isinstance(pc, dict)
        and pc.get("enabled", True)
        and str(pc.get("filename") or "").strip()
        and not (
            bool(pc.get("use_as_ending"))
            and not (str(pc.get("timing_mode") or "").strip().lower() == "at_sec" and pc.get("at_sec") not in (None, ""))
        )
    ], total_dur)
    if _enabled_photos and photo_cards_dir and Path(photo_cards_dir).is_dir():
        _pc_dir = Path(photo_cards_dir)
        _safe_bucket = re.sub(r"[^a-zA-Z0-9_-]", "_", _pc_dir.parent.parent.name or "proj")[:48]
        _pub_pc_dir = DIR_REMOTION / "public" / "_photo_cards_tmp" / _safe_bucket
        _pub_pc_dir.mkdir(parents=True, exist_ok=True)
        _pc_count = len(_enabled_photos)
        _span_pc = max(1.0, _fx_hi - _fx_lo)
        _pc_prev_frame = ""
        _pc_seed = str(chapter_script.get("video_title") or "")
        for _pi, _pc in enumerate(_enabled_photos):
            _fn = Path(str(_pc.get("filename") or "")).name
            _src_img = _pc_dir / _fn
            if not _src_img.is_file():
                continue
            try:
                _dst_img = _pub_pc_dir / _fn
                if not _dst_img.exists() or _dst_img.stat().st_size != _src_img.stat().st_size:
                    shutil.copy2(_src_img, _dst_img)
            except Exception:
                continue
            _pc_dur = max(1.8, min(5.0, float(_pc.get("duration_sec") or 2.9)))
            _pc_pre_map = locals().get("_pc_precomputed_times") or {}
            if _pi in _pc_pre_map:
                _pc_t = float(_pc_pre_map[_pi])
                if any(_pc_t < b_en + 0.35 and _pc_t + _pc_dur > b_st - 0.35 for b_st, b_en in _ae_blocked):
                    _pc_t = resolve_photo_card_time(
                        _pc, _pi, _pc_count, chapters_list, main_st, main_en, _fx_lo, _fx_hi, _special_blocked, plan=plan,
                    )
            else:
                _pc_t = resolve_photo_card_time(
                    _pc, _pi, _pc_count, chapters_list, main_st, main_en, _fx_lo, _fx_hi, _special_blocked, plan=plan,
                )
            _pc_aspect = float(_pc.get("aspect") or 0.0)
            if _pc_aspect <= 0.0:
                _pc_aspect = get_photo_aspect(_src_img)
            _frame_k = resolve_photo_card_frame(
                _pc, _pi, content_vibe=str(vd.get("content_vibe") or ""),
                prev_frame=_pc_prev_frame, aspect=_pc_aspect, seed=_pc_seed,
            )
            _pc_prev_frame = _frame_k
            _pc_pos = str(_pc.get("position") or ("top-right" if _pi % 2 == 0 else "top-left")).strip()
            if _pc_pos not in ("top-left", "top-right"):
                _pc_pos = "top-right" if _pi % 2 == 0 else "top-left"
            # Auto-flip photo card to the opposite corner when a speaker is active on that side
            if speaker_windows:
                _left_active = any(
                    len(r) >= 3 and (int(r[2]) % 2 == 0)
                    and float(r[0]) < _pc_t + _pc_dur and float(r[1]) > _pc_t
                    for r in speaker_windows
                )
                _right_active = any(
                    len(r) >= 3 and (int(r[2]) % 2 == 1)
                    and float(r[0]) < _pc_t + _pc_dur and float(r[1]) > _pc_t
                    for r in speaker_windows
                )
                if _pc_pos == "top-left" and _left_active and not _right_active:
                    _pc_pos = "top-right"
                elif _pc_pos == "top-right" and _right_active and not _left_active:
                    _pc_pos = "top-left"
            _pc_cap = str(_pc.get("caption") or "").strip()[:48]
            _cap_src = str(_pc.get("caption_source") or "").strip().lower()
            if not _pc_cap and _cap_src != "manual":
                _ch_hit = next(
                    (c for c in chapters_list if float(c.get("start_sec") or 0) <= _pc_t <= float(c.get("end_sec") or total_dur)),
                    chapters_list[0] if chapters_list else None,
                )
                _ch_t_clean = re.sub(r"^\s*\d+[hH]?\s*[:\-·]?\s*", "", str((_ch_hit or {}).get("chapter_title") or "")).strip()[:28]
                _fallback_caps = {
                    "tabloid_cover": "CHẤN ĐỘNG ĐÊM TIỆC!",
                    "character_card": "NHÂN VẬT CHÍNH",
                    "wanted_card": "CHỦ MƯU CUỘC VUI",
                }
                _pc_cap = _ch_t_clean.upper() if _ch_t_clean else _fallback_caps.get(_frame_k, "KHOẢNH KHẮC ĐÁNG NHỚ")
                if isinstance(director_stats, dict):
                    director_stats.setdefault("auto_photo_captions", {})[str(_pc.get("id") or _fn)] = _pc_cap
            try:
                _pc_src2_rel = ""
                if _frame_k == "dual_collage" and len(_enabled_photos) > 1:
                    _other_pc = _enabled_photos[(_pi + 1) % len(_enabled_photos)]
                    _fn2 = Path(str(_other_pc.get("filename") or "")).name
                    _src2 = _pc_dir / _fn2
                    if _fn2 and _fn2 != _fn and _src2.is_file():
                        _dst2 = _pub_pc_dir / _fn2
                        if not _dst2.exists() or _dst2.stat().st_size != _src2.stat().st_size:
                            shutil.copy2(_src2, _dst2)
                        _pc_src2_rel = f"_photo_cards_tmp/{_safe_bucket}/{_fn2}"
                _b_len = len(overlays)
                _render_one(
                    "VlogStickerOverlay",
                    {
                        "reactionSrc": "", "motion": "", "micro": False,
                        "photoSrc": f"_photo_cards_tmp/{_safe_bucket}/{_fn}",
                        "photoSrc2": _pc_src2_rel,
                        "photoFrame": _frame_k,
                        "photoAspect": round(_pc_aspect, 4) if _pc_aspect > 0 else 0.0,
                        "emoji": "", "label": _pc_cap, "sublabel": "",
                        "position": _pc_pos, "variant": "photo_polaroid",
                        "targetX": 50.0, "targetY": 24.0, "showArrow": False,
                        "accentColor": accent_color, "durationSec": _pc_dur,
                        "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio, "ui_v": 15,
                    },
                    f"photo_card_{_pi + 1:02d}.webm", _pc_t, _pc_dur,
                )
                if len(overlays) > _b_len:
                    _photo_cards_rendered += 1
                    _photo_card_windows.append((_pc_t, _pc_t + _pc_dur))
                    _special_blocked.append((_pc_t, _pc_t + _pc_dur))
                    if _frame_k == "dual_collage":
                        _ae_overlay_events.append({
                            "kind": "dual_collage", "start_sec": round(_pc_t, 2), "end_sec": round(_pc_t + _pc_dur, 2),
                            "mid_sec": round(_pc_t + _pc_dur * 0.5, 2), "headline": _pc_cap,
                            "source_portrait": bool(_pc_aspect and _pc_aspect < 0.95),
                        })
            except Exception:
                pass

    if isinstance(director_stats, dict):
        director_stats.update({
            "stickers_rendered": _dir_stickers_rendered,
            "pops_rendered": _dir_pops_rendered,
            "creative_fx_count": _creative_fx_rendered,
            "photo_cards_rendered": _photo_cards_rendered,
            "popouts_rendered": _popouts_rendered,
            "mag_covers_rendered": _mag_covers_rendered,
            "split_cutouts_rendered": _split_cutouts_rendered,
            "spotlights_rendered": _spotlights_rendered,
            "face_callouts_rendered": _face_callouts_rendered,
            "kinetic_quotes_rendered": _kinetic_quotes_rendered,
            "ae_overlay_events": _ae_overlay_events,
        })

    # 4. Speaker stickers independent of scene sticker density (only gated by speaker_badge_style != "off").
    raw_spk_style = str(speaker_badge_style or "arrow_handdrawn").strip().lower()
    if raw_spk_style != "off" and isinstance(speaker_windows, list) and speaker_windows:
        eff_badge_style = raw_spk_style
        if eff_badge_style not in SPEAKER_BADGE_STYLES:
            eff_badge_style = "arrow_handdrawn"

        def _resolve_spk_visual(spec_str: str, fallback_stem: str) -> dict[str, str]:
            val = str(spec_str or "").strip()
            if val.startswith("custom:"):
                fname = Path(val.split(":", 1)[1].strip()).name
                stk_file = PROJECT_ROOT / "assets" / "stickers" / fname
                frozen = frozen_stickers.get(fname) if frozen_stickers is not None else None
                if fname and stk_file.is_file() and (frozen_stickers is None or frozen is not None):
                    res: dict[str, str] = {"customStickerSrc": f"assets/stickers/{fname}", "lottieStem": fallback_stem}
                    if stk_file.suffix.lower() in {".gif", ".webp"}:
                        comp_webm = stk_file.with_suffix(".webm")
                        if comp_webm.is_file() and (frozen is None or frozen.get("render_video_url")):
                            res["customStickerVideoSrc"] = f"assets/stickers/{comp_webm.name}"
                    elif stk_file.suffix.lower() == ".png":
                        try:
                            import sticker_studio as _ss
                            res["customStickerEffect"] = frozen.get("effect","wiggle") if frozen is not None else _ss.get_sticker_effect(fname)
                        except Exception:
                            res["customStickerEffect"] = "wiggle"
                    return res
            elif val.startswith("lottie:"):
                stem = val.split(":", 1)[1].strip()
                if stem:
                    return {"lottieStem": stem}
            return {"lottieStem": fallback_stem}

        if eff_badge_style in TURN_BASED_SPEAKER_BADGE_STYLES:
            import hashlib as _hl_b
            # auto_mix uses frameless big cutout (voice_island) paired WITH lively Edge Peek punch moments (cue_version: 68)
            _resolved_badge = eff_badge_style
            _is_hybrid_mix = (_resolved_badge == "auto_mix")
            if _is_hybrid_mix:
                _resolved_badge = "voice_island"
            elif _resolved_badge == "discord_ring":
                _resolved_badge = "avatar_dock"
            elif _resolved_badge == "cutout_pop_card":
                _resolved_badge = SPARSE_SPEAKER_BADGE_STYLE
            use_punch_moments = _is_hybrid_mix or (_resolved_badge == SPARSE_SPEAKER_BADGE_STYLE)
            moments = _select_speaker_pop_moments(plan, speaker_windows, caption_sentences or []) if use_punch_moments else []
            turn_style_name = _resolved_badge
            moment_style_name = SPARSE_SPEAKER_BADGE_STYLE if _is_hybrid_mix else _resolved_badge
            cast = chapter_script.get("dialogue_cast")
            cast = cast if isinstance(cast, dict) else {}
            names = [
                _display_speaker_name(cast[key].get("name") if isinstance(cast.get(key), dict) else "", fallback=f"Dẫn {key}")
                for key in "ABCD"
            ]
            stems = _pick_speaker_lottie_pair(f"{chapter_script.get('video_title') or ''}|{'|'.join(names)}|{channel_name}")
            vis_pair = (
                _resolve_spk_visual(speaker_a_sticker, stems[0]),
                _resolve_spk_visual(speaker_b_sticker, stems[1]),
                *(_resolve_spk_visual((cast.get(k) or {}).get("sticker", ""), stems[i % 2])
                  for i, k in enumerate("CD")),
            )
            _, _, color_a, color_b = _resolve_speaker_b_palette(
                "", accent_color, str(vd.get("secondary_accent_color") or ""),
            )
            _cast_colors = (color_a, color_b, "#34D399", "#FB7185")
            turn_windows = _speaker_turn_sticker_windows(plan, speaker_windows, moments, side_blocked=speaker_card_blocked)
            # Also suppress edge-peek speaker pop moments inside full-screen AE blocked windows
            _both_blocked_ae = [
                (float(b[0]), float(b[1]))
                for b in speaker_card_blocked
                if isinstance(b, (list, tuple)) and len(b) >= 3 and str(b[2]) == "both"
            ]
            if _both_blocked_ae and moments:
                moments = [
                    ev for ev in moments
                    if not any(
                        float(ev["start_sec"]) < be and (float(ev["start_sec"]) + float(ev["duration_sec"])) > bs
                        for bs, be in _both_blocked_ae
                    )
                ]
            for slot, windows in turn_windows.items():
                if windows:
                    slot_turn_style = turn_style_name
                    _render_one(
                        "VlogSpeakerBadge",
                        {
                            "name": names[slot], **vis_pair[slot], "badgeStyle": slot_turn_style,
                            "side": ("left", "right")[slot % 2], "accentColor": _cast_colors[slot % 4],
                            "durationSec": 2.8, "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                            "ui_v": 12,
                        },
                        f"speaker_turn_{slot}_{slot_turn_style}.webm", windows[0][0], 2.8, loop_windows=windows,
                    )
            reactions = {"reaction": "cat", "comeback": "shiba", "punchline": "capybara"}
            playful = vd.get("content_vibe") in ("pov_comedy", "vlog_genz") and sticker_density != "off"
            for index, event in enumerate(moments):
                slot = event["slot"]
                duration = event["duration_sec"]
                lead = event["lead_sec"]
                motion = event["motion"]
                reaction = ("duck" if motion == "reaction" and index % 2 else reactions.get(motion)) if playful else None
                evt_moment_style = moment_style_name
                file_key = f"{slot}_{motion}_{reaction or 'plain'}_{duration:.3f}_{lead:.3f}".replace(".", "_")
                _render_one(
                    "VlogSpeakerBadge",
                    {
                        "name": names[slot], "emoji": "🎙️",
                        **vis_pair[slot], "badgeStyle": evt_moment_style, "side": ("left", "right")[slot % 2],
                        "accentColor": _cast_colors[slot % 4], "durationSec": duration,
                        "leadSec": lead, "motion": motion, "width": ov_w, "height": ov_h, "aspectRatio": aspect_ratio,
                        "ui_v": 12,
                        **({"reactionSticker": reaction} if reaction else {}),
                    },
                    f"speaker_pop_{evt_moment_style}_{file_key}.webm", event["start_sec"], duration,
                )
            _flush_batch_queue()
            _cleanup_stale_remotion_tmp()
            return overlays

        wins_a = _merge_speaker_slot_windows(speaker_windows, 0, total_dur)
        wins_b = _merge_speaker_slot_windows(speaker_windows, 1, total_dur)
        if wins_a and wins_b:
            _sec_ac_spk = str(vd.get("secondary_accent_color") or "").strip()
            _, _, spk_a_col, spk_b_col = _resolve_speaker_b_palette("", accent_color, _sec_ac_spk)
            d_cast = chapter_script.get("dialogue_cast") if isinstance(chapter_script.get("dialogue_cast"), dict) else {}
            cast_a = d_cast.get("A") if isinstance(d_cast.get("A"), dict) else {}
            cast_b = d_cast.get("B") if isinstance(d_cast.get("B"), dict) else {}
            name_a = _display_speaker_name(
                cast_a.get("name") or vd.get("speaker_a_name") or chapter_script.get("speaker_a_name"),
                fallback="Dẫn A",
            )
            emoji_a = str(cast_a.get("emoji") or "🎙️").strip()[:4] or "🎙️"
            name_b = _display_speaker_name(
                cast_b.get("name") or vd.get("speaker_b_name") or chapter_script.get("speaker_b_name"),
                fallback="Dẫn B",
            )
            emoji_b = str(cast_b.get("emoji") or "✨").strip()[:4] or "✨"
            stem_a, stem_b = _pick_speaker_lottie_pair(
                f"{chapter_script.get('video_title') or ''}|{name_a}|{name_b}|{channel_name}"
            )
            vis_a = _resolve_spk_visual(speaker_a_sticker, stem_a)
            vis_b = _resolve_spk_visual(speaker_b_sticker, stem_b)
            _render_one(
                "VlogSpeakerBadge",
                {
                    "name": name_a,
                    "emoji": emoji_a,
                    **vis_a,
                    "badgeStyle": eff_badge_style,
                    "side": "left",
                    "accentColor": spk_a_col,
                    "durationSec": 2.4,
                    "width": ov_w,
                    "height": ov_h,
                    "aspectRatio": aspect_ratio,
                    "ui_v": 7,
                },
                "speaker_badge_a.webm",
                wins_a[0][0],
                2.4,
                loop_windows=wins_a,
            )
            _render_one(
                "VlogSpeakerBadge",
                {
                    "name": name_b,
                    "emoji": emoji_b,
                    **vis_b,
                    "badgeStyle": eff_badge_style,
                    "side": "right",
                    "accentColor": spk_b_col,
                    "durationSec": 2.4,
                    "width": ov_w,
                    "height": ov_h,
                    "aspectRatio": aspect_ratio,
                    "ui_v": 7,
                },
                "speaker_badge_b.webm",
                wins_b[0][0],
                2.4,
                loop_windows=wins_b,
            )

    _flush_batch_queue()
    _cleanup_stale_remotion_tmp()
    return overlays


def render_opening_title_overlay(
    *,
    title: str,
    subtitle: str = "",
    channel_name: str = "VLOG JOURNAL",
    quality_label: str = "4K",
    disclaimer_text: str = "",
    accent_color: str = "#F59E0B",
    title_style: str = "cinematic_glass",
    aspect_ratio: str = "16:9",
    duration_sec: float = 4.5,
    series_badge: str = "",
    out_webm: Path,
    cancel_event: Any = None,
) -> Path | None:
    """Render a standalone transparent VlogIntro WebM overlay for an Opening clip."""
    npx, browser_exe = _find_remotion_tools()
    if not npx or not (DIR_REMOTION / "src" / "Root.tsx").exists():
        return None
    out_webm.parent.mkdir(parents=True, exist_ok=True)
    is_portrait = aspect_ratio != "16:9"
    ov_w, ov_h = (1080, 1920) if is_portrait else (1920, 1080)
    eff_dur = round(max(2.0, min(6.5, float(duration_sec or 4.5))), 2)
    props_file = out_webm.parent / f"{out_webm.stem}_props.json"
    props_file.write_text(
        json.dumps(
            {
                "title": str(title or "CHUYẾN ĐI ĐÁNG NHỚ"),
                "subtitle": str(subtitle or ""),
                "badgeText": (series_badge.strip().upper() if series_badge.strip() else f"{str(channel_name or 'VLOG').upper()} · {quality_label}"),
                "disclaimerText": str(disclaimer_text or "").strip(),
                "accentColor": accent_color or "#F59E0B",
                "titleStyle": title_style or "cinematic_glass",
                "durationSec": eff_dur,
                "width": ov_w,
                "height": ov_h,
                "aspectRatio": aspect_ratio or "16:9",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    cmd = [
        npx,
        "remotion",
        "render",
        "src/index.ts",
        "VlogIntro",
        str(out_webm),
        f"--props={props_file}",
        "--image-format=png",
        "--codec=vp9",
        "--pixel-format=yuva420p",
        "--concurrency=2",
    ]
    if browser_exe:
        cmd.append(f"--browser-executable={browser_exe}")
    try:
        proc = _run_cancellable_subprocess(cmd, cancel_event=cancel_event, cwd=str(DIR_REMOTION), timeout=180)
        if proc.returncode == 0 and out_webm.exists() and out_webm.stat().st_size > 2000:
            return out_webm
    except Exception:
        pass
    return None


def _sec_to_ass_time(sec: float) -> str:
    s = max(0.0, float(sec))
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    rem = s % 60.0
    return f"{h}:{m:02d}:{rem:05.2f}"


def _hex_to_ass_bgr(hex_col: str, alpha_hex: str = "00") -> str:
    h = (hex_col or "").strip().lstrip("#")
    if len(h) == 6:
        rr, gg, bb = h[0:2], h[2:4], h[4:6]
        return f"&H{alpha_hex}{bb.upper()}{gg.upper()}{rr.upper()}"
    return f"&H{alpha_hex}0BF59E"


def _resolve_speaker_b_palette(
    subtitle_style: str,
    accent_color: str,
    secondary_accent_color: str = "",
) -> tuple[str, str, str, str]:
    """Return high-contrast hex colors (spk_b_primary, spk_b_accent, badge_a, badge_b) honoring Duo-Tone secondary."""
    ac_clean = str(accent_color or "").strip() or "#F59E0B"
    sec_clean = str(secondary_accent_color or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", sec_clean):
        r_s, g_s, b_s = _hex_to_rgb(sec_clean, (56, 189, 248))
        soft_prim = f"#{int((r_s + 510) / 3):02X}{int((g_s + 510) / 3):02X}{int((b_s + 510) / 3):02X}"
        return (soft_prim, sec_clean, ac_clean, sec_clean)
    r, _, b = _hex_to_rgb(ac_clean, (245, 158, 11))
    is_warm_accent = r > b + 40
    st = str(subtitle_style or "").strip()
    if st == "warm_vlog_gold":
        return ("#BAE6FD", "#38BDF8", ac_clean, "#38BDF8")
    if st == "mint_nature":
        return ("#FDE68A", "#FB923C", ac_clean, "#FB923C")
    if is_warm_accent:
        return ("#BAE6FD", "#22D3EE", ac_clean, "#22D3EE")
    return ("#FEF08A", "#FF6B9D", ac_clean, "#FF6B9D")


def _merge_speaker_slot_windows(
    speaker_windows: list[Any] | None,
    target_slot: int,
    max_dur: float = 3600.0,
) -> list[list[float]]:
    """Merge nearby speaking timestamps for a given speaker slot into clean display windows."""
    raw_ws: list[list[float]] = []
    for sw in (speaker_windows or []):
        if isinstance(sw, (list, tuple)) and len(sw) >= 3:
            try:
                if int(sw[2]) != target_slot:
                    continue
                w_s = max(0.0, float(sw[0]) - 0.08)
                w_e = min(float(max_dur), float(sw[1]) + 0.14)
                if w_e <= w_s + 0.15:
                    continue
                if raw_ws and w_s <= raw_ws[-1][1] + 0.65:
                    raw_ws[-1][1] = round(max(raw_ws[-1][1], w_e), 2)
                else:
                    raw_ws.append([round(w_s, 2), round(w_e, 2)])
            except Exception:
                continue
    return raw_ws[:40]


def _fit_english_caption_beats(
    cues: list[tuple[float, float, str]], translation: str, page_limit: int,
) -> list[str]:
    """Split a contextual English sentence proportionally across Vietnamese chunks so each beat matches 1:1."""
    clean = str(translation or "").strip()
    if len(cues) < 2 or not clean:
        return [clean] * len(cues)
    words = clean.split()
    if len(words) < 2:
        return [clean] * len(cues)
    if len(words) < len(cues):
        # Distribute available words sequentially across the cues without repeating the entire phrase on every beat
        out: list[str] = []
        n_c = len(cues)
        n_w = len(words)
        for idx in range(n_c):
            lo = (idx * n_w) // n_c
            hi = ((idx + 1) * n_w) // n_c
            if hi <= lo:
                out.append(words[min(n_w - 1, lo)])
            else:
                out.append(" ".join(words[lo:hi]))
        return out

    # Always split proportionally by Vietnamese cue word count (never leave a full 15-word sentence under a 3-word chunk)
    vi_weights = [max(1, len(str(c[2] or "").split())) for c in cues]
    total_vi_w = float(sum(vi_weights))
    n_c = len(cues)
    n_w = len(words)
    breaks = [0]
    cum_vi = 0.0
    for i in range(n_c - 1):
        cum_vi += vi_weights[i]
        rem_cues = n_c - 1 - i
        lo_k = breaks[-1] + 1
        hi_k = n_w - rem_cues
        if lo_k >= hi_k:
            breaks.append(lo_k)
            continue
        ideal_k = (cum_vi / total_vi_w) * n_w
        best_k = min(
            range(lo_k, hi_k + 1),
            key=lambda k: (
                abs(k - ideal_k)
                - (
                    0.55
                    if (
                        words[k - 1].endswith((",", ";", ":", ".", "!", "?", "—"))
                        or words[k].lower() in ("but", "yet", "so", "because", "then", "while", "and", "who", "that", "to", "for")
                    )
                    else 0.0
                )
            ),
        )
        breaks.append(best_k)
    breaks.append(n_w)

    segments: list[str] = []
    for i in range(n_c):
        seg = " ".join(words[breaks[i]:breaks[i + 1]]).strip()
        if page_limit > 12 and len(seg) > page_limit:
            seg = seg[:page_limit].rsplit(" ", 1)[0].strip() or seg[:page_limit]
        segments.append(seg)
    return segments


def srt_to_ass_file(
    srt_path: Path,
    ass_path: Path,
    width: int = 1920,
    height: int = 1080,
    font_name: str = "Baloo 2",
    subtitle_style: str = "editorial_clean",
    accent_color: str = "#F59E0B",
    secondary_accent_color: str = "",
    subtitle_lang: str = "vi",
    speaker_windows: list[list[Any]] | None = None,
    dialogue_cast: dict[str, Any] | None = None,
    show_inline_speaker_tag: bool = False,
    cache_dir: Path | None = None,
    caption_sentences: list[list[Any]] | None = None,
    compact_speaker_tags: bool = False,
    mute_windows: list[tuple[float, float]] | None = None,
) -> Path:
    """Convert SRT subtitles into AI-directed Vlog ASS subtitles across 5 distinct visual presets."""
    is_landscape = width > height
    font_size = int(round(height * (0.047 if is_landscape else 0.038)))
    if str(subtitle_style or "").strip() == "aesthetic_clean":
        font_size = max(15, int(round(font_size * 0.90)))
    margin_v = int(round(height * (0.056 if is_landscape else 0.165)))
    margin_lr = int(round(width * (0.15 if is_landscape else 0.08)))
    outline_px = max(2, int(round(font_size * 0.085)))
    shadow_px = max(2, int(round(font_size * 0.065)))
    sub_lang = str(subtitle_lang or "vi").strip().lower()
    if sub_lang not in ("vi", "bilingual", "en"):
        sub_lang = "vi"
    en_font_size = max(12, int(round(font_size * (0.72 if is_landscape else 0.66))))

    thick_bump = 1 if font_size >= 24 else 0
    presets = {
        "aesthetic_clean": {
            "primary": "&H00FFFFFF",
            "outline_col": "&H00080C14",
            "back_col": "&H88000000",
            "border_style": 1,
            "outline": max(2, int(round(font_size * 0.075))),
            "shadow": max(2, int(round(font_size * 0.055))),
            "fad": r"\fad(80,80)\blur0.3",
        },
        "editorial_clean": {
            "primary": "&H00F8FAFC",
            "outline_col": "&H000A101D",
            "back_col": "&H90000000",
            "border_style": 1,
            "outline": outline_px,
            "shadow": shadow_px,
            "fad": r"\fad(80,80)\blur0.35",
        },
        "warm_vlog_gold": {
            "primary": "&H007CE0FF",
            "outline_col": "&H00080D16",
            "back_col": "&HA0060B14",
            "border_style": 1,
            "outline": outline_px + thick_bump,
            "shadow": shadow_px + thick_bump,
            "fad": r"\fad(80,80)\blur0.3",
        },
        "mint_nature": {
            "primary": "&H00D4FFE8",
            "outline_col": "&H00061C14",
            "back_col": "&H96041812",
            "border_style": 1,
            "outline": outline_px,
            "shadow": shadow_px + thick_bump,
            "fad": r"\fad(80,80)\blur0.35",
        },
        "cinema_box": {
            "primary": "&H00FFFFFF",
            "outline_col": "&H30070B14",
            "back_col": "&H30070B14",
            "border_style": 3,
            "outline": max(4, int(round(font_size * 0.25))),
            "shadow": 0,
            "fad": r"\fad(55,55)",
        },
        "highlight_bold": {
            "primary": "&H00FFFFFF",
            "outline_col": "&H00000000",
            "back_col": "&HA0000000",
            "border_style": 1,
            "outline": outline_px + thick_bump,
            "shadow": shadow_px + thick_bump,
            "fad": r"\fad(80,80)\blur0.3",
        },
    }
    st_cfg = presets.get(subtitle_style, presets["editorial_clean"])
    accent_ass = _hex_to_ass_bgr(accent_color, "00")
    b_prim_hex, b_acc_hex, badge_a_hex, badge_b_hex = _resolve_speaker_b_palette(
        subtitle_style, accent_color, secondary_accent_color
    )
    spk_b_primary = _hex_to_ass_bgr(b_prim_hex, "00")
    spk_b_accent_ass = _hex_to_ass_bgr(b_acc_hex, "00")

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font_name},{font_size},{st_cfg['primary']},&H0067E8F9,{st_cfg['outline_col']},{st_cfg['back_col']},"
        f"-1,0,0,0,100,100,0.4,0,{st_cfg['border_style']},{st_cfg['outline']},{st_cfg['shadow']},2,{margin_lr},{margin_lr},{margin_v},1\n"
        f"Style: SpeakerB,{font_name},{font_size},{spk_b_primary},&H0067E8F9,{st_cfg['outline_col']},{st_cfg['back_col']},"
        f"-1,0,0,0,100,100,0.4,0,{st_cfg['border_style']},{st_cfg['outline']},{st_cfg['shadow']},2,{margin_lr},{margin_lr},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    parsed_events: list[tuple[float, float, str]] = []
    if srt_path.exists():
        raw = srt_path.read_text(encoding="utf-8-sig")
        blocks = re.split(r"\r?\n\r?\n+", raw.strip())
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if len(lines) < 2:
                continue
            ts_line = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
            if "-->" not in ts_line:
                continue
            parts = [p.strip() for p in ts_line.split("-->")]
            st = _sd._srt_ts_to_sec(parts[0])
            en = _sd._srt_ts_to_sec(parts[1])
            text_lines = lines[2:] if "-->" in lines[1] else lines[1:]
            txt = " ".join(text_lines).replace("\n", " ").strip()
            txt = re.sub(r"\s+", " ", txt)
            if not txt or en <= st:
                continue
            kept_spans = _trim_subtitle_interval_against_mute_windows(st, en, mute_windows)
            for ks, ke in kept_spans:
                parsed_events.append((ks, ke, txt))

    en_texts: list[str] = []
    if sub_lang in ("bilingual", "en") and parsed_events:
        # Translate with sentence context, including older renders without saved caption sentences.
        events_inputs = []
        sentence_start = 0
        for idx, (start, stop, text) in enumerate(parsed_events):
            following = parsed_events[idx + 1] if idx + 1 < len(parsed_events) else None
            if (
                following is None or text.endswith((".", "?", "!", "…"))
                or following[0] - stop > 0.30 or stop - parsed_events[sentence_start][0] >= 5.0
            ):
                sentence = " ".join(row[2] for row in parsed_events[sentence_start:idx + 1])
                events_inputs.extend([sentence] * (idx + 1 - sentence_start))
                sentence_start = idx + 1
        translated_spans = [
            (float(row[0]), float(row[1]), str(row[2]))
            for row in (caption_sentences or [])
            if isinstance(row, (list, tuple)) and len(row) == 3
            and isinstance(row[0], (int, float)) and isinstance(row[1], (int, float))
        ]
        if translated_spans:
            spans = sorted(translated_spans)
            span_idx = 0
            for idx, (start, stop, _) in enumerate(parsed_events):
                mid = (start + stop) / 2
                while span_idx + 1 < len(spans) and mid > spans[span_idx][1] + 0.15:
                    span_idx += 1
                left, right, text = spans[span_idx]
                if left - 0.15 <= mid <= right + 0.15:
                    events_inputs[idx] = text
        en_texts = _sd.translate_srt_lines_to_english(events_inputs, cache_dir=cache_dir or srt_path.parent.parent)
        if sub_lang == "bilingual" and len(en_texts) == len(parsed_events):
            page_limit = 34 if is_landscape else 30
            group_start = 0
            for idx in range(1, len(parsed_events) + 1):
                same_sentence = (
                    idx < len(parsed_events) and events_inputs[idx] == events_inputs[group_start]
                    and parsed_events[idx][0] - parsed_events[idx - 1][1] <= 0.30
                )
                if not same_sentence:
                    en_texts[group_start:idx] = _fit_english_caption_beats(
                        parsed_events[group_start:idx], en_texts[group_start], page_limit,
                    )
                    group_start = idx

    spk_wins_clean: list[tuple[float, float, int, str]] = []
    for sw in (speaker_windows or []):
        if isinstance(sw, (list, tuple)) and len(sw) >= 3:
            try:
                _mk = str(sw[3] or "").strip().lower() if len(sw) >= 4 else ""
                spk_wins_clean.append((float(sw[0]), float(sw[1]), int(sw[2]), _mk))
            except Exception:
                pass
    has_dual_spk = len({w[2] for w in spk_wins_clean}) >= 2
    cast_a_name = str(((dialogue_cast or {}).get("A") or {}).get("name") or "A").strip()[:14] or "A"
    cast_b_name = str(((dialogue_cast or {}).get("B") or {}).get("name") or "B").strip()[:14] or "B"
    tag_col_a = _hex_to_ass_bgr(badge_a_hex, "00")
    tag_col_b = _hex_to_ass_bgr(badge_b_hex, "00")

    fad_tag = str(st_cfg.get("fad") or "").strip() or r"\fad(80,80)"
    events: list[str] = []
    prev_slot, prev_end = None, 0.0
    for blk_idx, (st, en, vi_txt) in enumerate(parsed_events):
        en_raw = en_texts[blk_idx] if blk_idx < len(en_texts) else ""
        en_clean = re.sub(r"[{}]", "", en_raw).strip()
        vi_clean = re.sub(r"[{}]", "", vi_txt).strip()
        primary_txt = en_clean if (sub_lang == "en" and en_clean) else vi_clean

        ev_slot = 0
        ev_marker = ""
        has_matching_turn = False
        if spk_wins_clean:
            mid_t = (st + en) * 0.5
            for sw_st, sw_en, sw_slot, sw_mk in spk_wins_clean:
                if (sw_st - 0.15) <= mid_t <= (sw_en + 0.15):
                    ev_slot = sw_slot
                    ev_marker = sw_mk
                    has_matching_turn = True
                    break
        speaker_key = "ABCD"[ev_slot] if ev_slot in range(4) else "A"
        guest_name = str(((dialogue_cast or {}).get(speaker_key) or {}).get("name") or speaker_key).strip()[:14]
        ev_style = "SpeakerB" if ev_slot == 1 else "Default"
        ev_base_col = spk_b_primary if ev_slot == 1 else st_cfg["primary"]
        ev_accent_ass = spk_b_accent_ass if (has_dual_spk and ev_slot == 1) else accent_ass
        # Selective Trend accent: warm gold for opening Hook (0-4.5s), vivid red for punchline/comeback beats
        if st < 4.5 and blk_idx == 0:
            ev_accent_ass = "&H0026D8FF"
        elif ev_marker in ("punchline", "comeback"):
            ev_accent_ass = "&H004D4DFF"

        if len(primary_txt.split()) > 1 and (subtitle_style == "highlight_bold" or (blk_idx % 3 == 1 and len(primary_txt.split()) >= 5)):
            words = primary_txt.split()
            split_at = max(1, len(words) - 2)
            head_txt = " ".join(words[:split_at])
            tail_txt = " ".join(words[split_at:])
            styled_txt = f"{head_txt} {{\\c{ev_accent_ass}&}}{tail_txt}{{\\c{ev_base_col}&}}"
        else:
            styled_txt = _highlight_ass_keywords(primary_txt, ev_accent_ass, ev_base_col)

        if has_dual_spk and compact_speaker_tags and has_matching_turn:
            # Animated speaker badge (speaker_turn / speaker_pop_moments) already shows the name on screen;
            # skip redundant inline ASS name prefix and keep per-speaker subtitle colors for clean reading.
            pass
        elif has_dual_spk and show_inline_speaker_tag and not compact_speaker_tags:
            spk_tag_name = cast_b_name if ev_slot == 1 else cast_a_name if ev_slot == 0 else guest_name
            spk_tag_col = tag_col_b if ev_slot == 1 else tag_col_a
            styled_txt = f"{{\\c{spk_tag_col}&\\b1}}[{spk_tag_name}] {{\\c{ev_base_col}&}}{styled_txt}"
        prev_slot, prev_end = (ev_slot if has_matching_turn else None), en

        if sub_lang == "bilingual" and en_clean:
            en_bord = max(1, outline_px - 1) if font_size >= 20 else 1
            en_shad = max(1, shadow_px - 1) if font_size >= 20 else 0
            styled_txt = f"{styled_txt}\\N{{\\fs{en_font_size}\\c&H00F2F0EA&\\b0\\bord{en_bord}\\shad{en_shad}}}{en_clean}"

        events.append(
            f"Dialogue: 0,{_sec_to_ass_time(st)},{_sec_to_ass_time(en)},{ev_style},,0,0,0,,{{{fad_tag}}}{styled_txt}"
        )

    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


def _highlight_ass_keywords(text: str, accent_ass: str, base_col: str) -> str:
    """Accent up to 2 high-signal tokens (numbers, capitalized names, emphasis words) cleanly in ASS."""
    words = str(text or "").split()
    if len(words) < 3:
        return str(text or "")
    emph_words = {
        "cực", "siêu", "đỉnh", "ngon", "sốc", "cháy", "khủng",
        "delay", "mưa", "ngỡ", "wow", "bất", "tuyệt", "quá",
    }
    num_re = re.compile(r"^\d+[\d.,]*(?:k|tr|triệu|đ|%|phút|giờ|km|s|cảnh|tập|lít|m|x)?$", re.I)
    out: list[str] = []
    hits = 0
    for idx, tok in enumerate(words):
        if hits >= 2:
            out.append(tok)
            continue
        core = re.sub(r"^[^\wÀ-ỹ]+|[^\wÀ-ỹ%]+$", "", tok)
        is_hit = False
        if core:
            if num_re.fullmatch(core):
                is_hit = True
            elif idx > 0 and len(core) >= 2 and core[0].isupper() and (any(c.islower() or c.isdigit() for c in core) or len(core) <= 4):
                is_hit = True
            elif core.lower() in emph_words:
                is_hit = True
        if is_hit:
            hits += 1
            out.append(f"{{\\c{accent_ass}&}}{tok}{{\\c{base_col}&}}")
        else:
            out.append(tok)
    return " ".join(out)


def _detect_h264_encoder(ffmpeg_bin: str, width: int = 1920, is_master: bool = True) -> tuple[str, list[str]]:
    if width >= 3000:
        b_target, b_max, b_buf = ("28M", "45M", "60M") if is_master else ("42M", "65M", "80M")
    elif width >= 2200:
        b_target, b_max, b_buf = ("16M", "24M", "32M") if is_master else ("26M", "38M", "48M")
    else:
        b_target, b_max, b_buf = ("10M", "16M", "22M") if is_master else ("16M", "24M", "30M")

    try:
        probe = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=10,
        )
        if probe.returncode == 0:
            cq = "16" if is_master else "13"
            return "h264_nvenc", ["-preset", "p6" if is_master else "p5", "-rc", "vbr", "-cq", cq, "-b:v", b_target, "-maxrate", b_max, "-bufsize", b_buf]
    except Exception:
        pass
    crf = "16" if is_master else "13"
    return "libx264", ["-preset", "medium" if is_master else "fast", "-crf", crf, "-maxrate", b_max, "-bufsize", b_buf]


def _has_audio_stream(ffprobe_bin: str, media_path: Path) -> bool:
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return bool((res.stdout or "").strip())
    except Exception:
        return False


COLOR_PRESET_FILTERS: dict[str, str] = {
    "natural": "eq=contrast=1.02:saturation=1.05",
    "warm_sunset": "colorbalance=rs=0.06:gs=0.02:bs=-0.05:rm=0.04:bm=-0.04,eq=contrast=1.05:saturation=1.12",
    "vintage_film": "colorbalance=rs=0.11:gs=0.04:bs=-0.10:rm=0.07:gm=0.02:bm=-0.07,curves=m='0/0.05 0.5/0.52 1/0.94',eq=contrast=0.96:saturation=0.84:brightness=0.02",
    "fresh_cool": "colorbalance=rs=-0.04:gs=0.02:bs=0.06:rm=-0.03:bm=0.05,eq=contrast=1.03:saturation=1.08",
    "cinema_contrast": "colorbalance=rs=0.03:bs=-0.03:gs=-0.01,eq=contrast=1.09:brightness=-0.02:saturation=0.96",
    "soft_film": "colorbalance=rs=0.03:gs=0.02:bs=0.01,eq=contrast=0.98:brightness=0.02:saturation=1.06",
}


def _hex_to_rgb(hex_color: str, default: tuple[int, int, int] = (245, 158, 11)) -> tuple[int, int, int]:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except Exception:
            pass
    return default


def _fit_badge_text(draw: Any, text: str, font: Any, max_w: int) -> str:
    txt = str(text or "").strip()
    if not txt or max_w <= 40:
        return txt
    try:
        bb = draw.textbbox((0, 0), txt, font=font)
        if (bb[2] - bb[0]) <= max_w:
            return txt
        while len(txt) > 4:
            txt = txt[:-1].rstrip()
            cand = txt + "…"
            bb = draw.textbbox((0, 0), cand, font=font)
            if (bb[2] - bb[0]) <= max_w:
                return cand
    except Exception:
        pass
    return txt


def promote_hook_clip_to_overview(plan: dict[str, Any], chapter_script: dict[str, Any]) -> bool:
    """Place the AI-picked peak moment (hook_clip_path) at shot #0 of Overview for a stronger Cold Open."""
    segs = plan.get("segments")
    if not isinstance(segs, list) or not segs:
        return False
    first = segs[0]
    if not isinstance(first, dict) or not first.get("is_overview"):
        return False
    hp = str(chapter_script.get("hook_clip_path") or "").strip()
    if not hp or not Path(hp).exists():
        return False
    seg_dur = max(0.12, float(first.get("duration") or 2.5))
    clip_dur = 0.0
    try:
        ffprobe_bin = find_binary("ffprobe")
        clip_dur = float(probe_duration(ffprobe_bin, Path(hp)) or 0.0)
    except Exception:
        clip_dur = 0.0
    first["abs_path"] = hp
    first["source"] = Path(hp).name
    try:
        seek_s = max(0.0, float(chapter_script.get("hook_seek_sec") or 0.0))
    except Exception:
        seek_s = 0.0
    start_s = round(max(0.0, seek_s - 0.35), 2)
    if clip_dur > 0.1:
        max_st = max(0.0, clip_dur - seg_dur - 0.10)
        start_s = round(min(start_s, max_st), 2)
        first["clip_duration_sec"] = round(clip_dur, 2)
        first["end"] = round(min(clip_dur, start_s + seg_dur), 2)
    first["start"] = start_s
    return True


def choose_story_shots(plan, brief, vibe, vision, check_cancelled):
    """Compare alternate takes in unused source time before writing the script."""
    eligible = [s for s in plan["segments"]
                if not (s.get("is_overview") or s.get("is_trailer") or s.get("has_speech")
                        or s.get("speech_windows_tl") or s.get("keep_original_speech"))
                and s.get("hold_room", 0) >= s["duration"] + .5]
    if not eligible:
        return 0
    cap = min(12, 8 + max(0, len(plan.get("chapters") or []) - 2))
    chosen = [eligible[i] for i in np.linspace(0, len(eligible)-1, min(cap, len(eligible)), dtype=int)]
    specs = []
    for number, shot in enumerate(chosen, 1):
        offsets = [("A", 0), ("B", shot["duration"])]
        if shot["hold_room"] >= 2 * shot["duration"] + .5:
            offsets.append(("C", 2 * shot["duration"]))
        for side, offset in offsets:
            specs.append(dict(frame_id=f"P{number}{side}", chapter_index=shot["chapter_index"],
                              tl_start=shot["timeline_start"], tl_end=shot["timeline_end"],
                              abs_path=shot["abs_path"], duration_sec=shot["clip_duration_sec"],
                              seek_sec=shot["start"] + offset + .5*shot["duration"]))
    with tempfile.TemporaryDirectory() as folder:
        check_cancelled()
        sheets = _build_batch_contact_sheets(specs, Path(folder))
        ids = {fid.strip() for sheet in sheets for fid in sheet["frame_ids"].split(",")}
        pairs = [i for i in range(1, len(chosen)+1) if {f"P{i}A", f"P{i}B"} <= ids]
        if not pairs:
            return 0
        images = tuple(sheet["path"] for sheet in sheets)
        preference = {
            "pov_comedy": "Ưu tiên phản ứng, tương phản giữa kỳ vọng và kết quả, hoặc chi tiết có thể dùng để chốt miếng hài.",
            "vlog_genz": "Ưu tiên hành động dễ đọc ngay, tương tác nhóm và phản ứng nối tiếp.",
            "creative_internet": "Ưu tiên chi tiết thị giác bất ngờ, chuyển động rõ và hình có thể nối thành màn tiết lộ.",
            "movie_recap": "Ưu tiên hình làm rõ thay đổi tình huống hoặc kết quả của hành động.",
        }.get(vibe, "Ưu tiên khoảnh khắc có bố cục rõ và hợp mạch kể.")
        prompt = (
            "Đạo diễn vlog. Mỗi cặp P1A/P1B, P2A/P2B... là hai lựa chọn cho cùng một vị trí. "
            "Chọn B khi có giá trị kể chuyện theo tiêu chí của vibe và không làm mất diễn biến. Giữ A nếu hai cảnh ngang nhau. "
            f"{preference} "
            'Khi có ảnh C, so cả ba và dùng C nếu tốt nhất. Trả duy nhất JSON {"use_b":[1,3],"use_c":[4]}. '
            f"Vibe {vibe}. Brief {brief}. Bảng ảnh: " + ", ".join(map(str, images))
        )
        check_cancelled()
        result = vision(prompt, images)
        check_cancelled()
        decisions = _extract_json_block(str(result.get("response") or "")) or {}
        selected = {}
        for side, steps in (("B", 1), ("C", 2)):
            offered = decisions.get(f"use_{side.lower()}")
            if isinstance(offered, list):
                selected.update({n: steps for n in offered if type(n) is int and n in pairs and f"P{n}{side}" in ids})
        for n, steps in selected.items():
            shot = chosen[n-1]
            shift = steps * shot["duration"]
            shot["start"] = round(shot["start"] + shift, 2)
            shot["end"] = round(shot["start"] + shot["duration"], 2)
            shot["hold_room"] = round(shot["hold_room"] - shift, 2)
        return len(selected)


def apply_ai_director_cut(plan: dict[str, Any], chapter_script: dict[str, Any]) -> dict[str, int]:
    """Apply AI director creative decisions (chapter boundary shifts + B-roll speed ramps) safely with A/V sync preserved."""
    if plan.get("_director_cut_applied"):
        return {"shifted_chapters": 0, "speed_ramps": 0}
    segs = plan.get("segments")
    chaps_plan = plan.get("chapters")
    ai_chaps = chapter_script.get("chapters") or []
    if not isinstance(segs, list) or not segs or not isinstance(chaps_plan, list) or not ai_chaps:
        return {"shifted_chapters": 0, "speed_ramps": 0}

    main_indices = [i for i, s in enumerate(segs) if isinstance(s, dict) and not s.get("is_overview") and not s.get("is_trailer")]
    if not main_indices:
        return {"shifted_chapters": 0, "speed_ramps": 0}

    ai_by_idx = {
        int(ch.get("index") or (ci + 1)): ch
        for ci, ch in enumerate(ai_chaps)
        if isinstance(ch, dict)
    }

    # 1. Chapter boundary shifts (always preserve >= 2 shots per chapter)
    shifted_cnt = 0
    if len(chaps_plan) >= 2 and len(main_indices) >= len(chaps_plan) * 2:
        chap_order = [int(ch.get("index") or (ci + 1)) for ci, ch in enumerate(chaps_plan)]
        starts_in_main: list[int] = []
        for c_id in chap_order:
            pos = next(
                (mi for mi, s_i in enumerate(main_indices) if int(segs[s_i].get("chapter_index") or 1) == c_id),
                None,
            )
            if pos is None:
                starts_in_main = []
                break
            starts_in_main.append(pos)

        if len(starts_in_main) == len(chap_order):
            new_starts = list(starts_in_main)
            for ci in range(1, len(chap_order)):
                c_id = chap_order[ci]
                try:
                    shift = int((ai_by_idx.get(c_id) or {}).get("chapter_shift_shots") or 0)
                except Exception:
                    shift = 0
                if shift == 0:
                    continue
                shift = max(-2, min(2, shift))
                rem_chaps = len(chap_order) - ci
                min_pos = new_starts[ci - 1] + 2
                max_pos = len(main_indices) - rem_chaps * 2
                cand = max(min_pos, min(max_pos, starts_in_main[ci] + shift))
                if cand != new_starts[ci]:
                    new_starts[ci] = cand
                    shifted_cnt += 1

            if shifted_cnt > 0:
                for ci, st_m in enumerate(new_starts):
                    en_m = new_starts[ci + 1] if ci + 1 < len(new_starts) else len(main_indices)
                    c_id = chap_order[ci]
                    for mi in range(st_m, en_m):
                        s_obj = segs[main_indices[mi]]
                        s_obj["chapter_index"] = c_id
                        s_obj["is_chapter_start"] = (mi == st_m)

    # 2. B-roll Speed-Ramps (strictly skipped on shots containing character speech)
    speed_cnt = 0
    fspecs_by_id = {
        str(sp.get("frame_id") or "").upper(): sp
        for sp in (chapter_script.get("frame_specs") or [])
        if isinstance(sp, dict) and sp.get("frame_id")
    }
    seg_by_num = {int(s.get("index") or 0): i for i, s in enumerate(segs) if isinstance(s, dict) and s.get("index")}
    touched_seg_pos: set[int] = set()

    for ch in ai_chaps:
        if not isinstance(ch, dict):
            continue
        focus = fspecs_by_id.get(str(ch.get("hold_frame_id") or "").upper())
        if focus and focus.get("chapter_index") == ch.get("index"):
            pos = seg_by_num.get(focus.get("segment_index"))
            if pos is not None and pos not in touched_seg_pos and vlog_cuts.hold_shot(segs, pos, min(1.5, segs[pos].get("hold_room", 0))):
                touched_seg_pos.update((pos, pos+1))
                plan["director_holds"] = plan.get("director_holds", 0) + 1
        for sc in (ch.get("speed_cues") or []):
            if not isinstance(sc, dict):
                continue
            try:
                spd = float(sc.get("speed") or 1.0)
            except Exception:
                spd = 1.0
            if not math.isfinite(spd) or spd < 1.25:
                continue
            spd = round(min(3.0, spd), 2)

            target_pos: int | None = None
            sc_seg_num = int(sc.get("segment_index") or 0)
            if sc_seg_num and sc_seg_num in seg_by_num:
                target_pos = seg_by_num[sc_seg_num]
            else:
                fid = str(sc.get("frame_id") or "").upper()
                sp = fspecs_by_id.get(fid)
                if sp and int(sp.get("segment_index") or 0) in seg_by_num:
                    target_pos = seg_by_num[int(sp["segment_index"])]

            if target_pos is None or target_pos in touched_seg_pos:
                continue
            seg = segs[target_pos]
            if seg.get("is_overview") or seg.get("is_trailer"):
                continue
            if float(seg.get("speed") or 1.0) > 1.05:
                continue
            if seg.get("has_speech") or seg.get("keep_original_speech") or seg.get("overlay_source_windows"):
                continue

            st = float(seg.get("start") or 0.0)
            orig_dur = float(seg.get("duration") or 0.0)
            clip_dur = float(seg.get("clip_duration_sec") or 0.0)
            ap = str(seg.get("abs_path") or "").strip()
            if clip_dur <= 0.1 and ap and Path(ap).exists():
                try:
                    clip_dur = float(probe_duration(find_binary("ffprobe"), Path(ap)) or 0.0)
                    if clip_dur > 0.1:
                        seg["clip_duration_sec"] = round(clip_dur, 2)
                except Exception:
                    pass
            max_end = clip_dur if clip_dur > st else (st + orig_dur * spd)
            if plan.get("flexible_audio_version") in (2, 3):
                max_end = min(max_end, float(seg["end"]) + float(seg.get("hold_room") or 0))
            for nxt_i in range(target_pos + 1, len(segs)):
                nxt_s = segs[nxt_i]
                if not nxt_s.get("is_overview") and not nxt_s.get("is_trailer") and str(nxt_s.get("abs_path") or "").strip() == ap:
                    nxt_st = float(nxt_s.get("start") or 0.0)
                    if nxt_st > st:
                        max_end = min(max_end, nxt_st)
                        break

            avail = max(0.0, max_end - st)
            if avail < orig_dur * 1.25:
                continue
            src_span = min(avail, orig_dur * spd)
            new_out_dur = round(max(1.5, src_span / spd), 2)
            new_end = round(st + new_out_dur * spd, 2)
            if new_end > max_end:
                new_end = round(max_end, 2)
                new_out_dur = round(max(1.5, (new_end - st) / spd), 2)
            if new_out_dur < 1.5 or (new_end - st) <= orig_dur * 1.1:
                continue

            seg["speed"] = spd
            seg["end"] = new_end
            seg["duration"] = new_out_dur
            touched_seg_pos.add(target_pos)
            speed_cnt += 1

    # 3. Recompute timeline bounds cleanly whenever chapters or speeds changed
    if shifted_cnt > 0 or speed_cnt > 0:
        cursor = 0.0
        for s in segs:
            if not isinstance(s, dict):
                continue
            old_tl = float(s.get("timeline_start") or 0.0)
            new_tl = round(cursor, 2)
            dur_s = float(s.get("duration") or 0.0)
            new_en = round(cursor + dur_s, 2)
            delta = new_tl - old_tl
            if abs(delta) > 1e-4 and isinstance(s.get("speech_windows_tl"), list):
                s["speech_windows_tl"] = [
                    [round(float(w[0]) + delta, 2), round(float(w[1]) + delta, 2)]
                    for w in s["speech_windows_tl"]
                    if isinstance(w, (list, tuple)) and len(w) == 2
                ]
            s["timeline_start"] = new_tl
            s["timeline_end"] = new_en
            cursor = new_en

        plan["target_duration_sec"] = round(cursor, 2)
        ov_segs = [s for s in segs if s.get("is_overview")]
        main_body = [s for s in segs if not s.get("is_overview") and not s.get("is_trailer")]
        tr_segs = [s for s in segs if s.get("is_trailer")]
        if ov_segs:
            plan["overview_window"] = [float(ov_segs[0]["timeline_start"]), float(ov_segs[-1]["timeline_end"])]
        if main_body:
            plan["main_window"] = [float(main_body[0]["timeline_start"]), float(main_body[-1]["timeline_end"])]
        if tr_segs:
            plan["trailer_window"] = [float(tr_segs[0]["timeline_start"]), float(tr_segs[-1]["timeline_end"])]

        for ci, ch in enumerate(chaps_plan):
            c_id = int(ch.get("index") or (ci + 1))
            c_segs = [s for s in main_body if int(s.get("chapter_index") or 0) == c_id]
            if c_segs:
                ch["start_sec"] = float(c_segs[0]["timeline_start"])
                ch["end_sec"] = float(c_segs[-1]["timeline_end"])
                ch["shot_count"] = len(c_segs)
                ch["lead_clip"] = c_segs[0]["abs_path"]
                ch["lead_duration"] = float(c_segs[0]["duration"])
                ai_match = ai_by_idx.get(c_id)
                if ai_match is not None:
                    ai_match["start_sec"] = ch["start_sec"]
                    ai_match["end_sec"] = ch["end_sec"]
                    for vc in (ai_match.get("visual_cues") or []):
                        if isinstance(vc, dict) and vc.get("at_sec") is not None:
                            try:
                                clamped_at = max(ch["start_sec"], min(ch["end_sec"] - 0.5, float(vc["at_sec"])))
                                vc["at_sec"] = round(clamped_at, 2)
                            except Exception:
                                pass

    plan["_director_cut_applied"] = True
    return {"shifted_chapters": shifted_cnt, "speed_ramps": speed_cnt}


def build_smoke_test_plan(plan: dict[str, Any], max_sec: float = 45.0) -> dict[str, Any]:
    """Slice a full longform timeline into a ~45s representative multi-chapter smoke-test plan."""
    import copy as _copy

    smoke_plan = _copy.deepcopy(plan)
    segs = [s for s in (smoke_plan.get("segments") or []) if isinstance(s, dict)]
    if not segs:
        return smoke_plan

    cap_total = max(25.0, min(90.0, float(max_sec or 45.0)))
    chosen: list[dict[str, Any]] = []
    chosen_ids: set[int] = set()
    acc_dur = 0.0

    # 1. Include Cold-Open Overview (full Flash-Cut montage or up to 3 Trailer Montage shots)
    ov_segs = [s for s in segs if s.get("is_overview")]
    if ov_segs:
        is_flash_ov = len(ov_segs) > 1 and str(smoke_plan.get("overview_mode") or "").lower() == "flash_cut"
        if is_flash_ov:
            for raw_ov in ov_segs:
                s0 = dict(raw_ov)
                chosen.append(s0)
                chosen_ids.add(id(raw_ov))
                acc_dur += float(s0.get("duration") or 0.2)
        else:
            for raw_ov in ov_segs[:3]:
                s0 = dict(raw_ov)
                s0["duration"] = round(min(4.5, max(1.1, float(s0.get("duration") or 1.8))), 2)
                s0["end"] = round(float(s0.get("start") or 0.0) + s0["duration"] * max(1.0, float(s0.get("speed") or 1.0)), 2)
                chosen.append(s0)
                chosen_ids.add(id(raw_ov))
                acc_dur += float(s0["duration"])

    # 2. Pick representative shot(s) from each chapter (start shot, speech shot, sped B-roll)
    main_segs = [s for s in segs if not s.get("is_overview") and not s.get("is_trailer")]
    by_chap: dict[int, list[dict[str, Any]]] = {}
    for s in main_segs:
        by_chap.setdefault(int(s.get("chapter_index") or 1), []).append(s)

    chap_keys = sorted(by_chap.keys())
    max_per_shot = 5.0 if len(chap_keys) >= 4 else 5.5

    def _add_candidate(raw_s: dict[str, Any]) -> bool:
        nonlocal acc_dur
        if id(raw_s) in chosen_ids:
            return False
        if acc_dur >= cap_total - 1.5 and len(chosen) >= 4:
            return False
        s_cp = dict(raw_s)
        spd = max(1.0, float(s_cp.get("speed") or 1.0))
        d = min(max_per_shot, max(2.0, float(s_cp.get("duration") or 4.0)))
        if acc_dur + d > cap_total + 4.0 and len(chosen) >= 3:
            d = max(2.0, round(cap_total - acc_dur, 2))
        s_cp["duration"] = round(d, 2)
        s_cp["end"] = round(float(s_cp.get("start") or 0.0) + d * spd, 2)
        chosen.append(s_cp)
        chosen_ids.add(id(raw_s))
        acc_dur += d
        return True

    # Pass 1: 1 lead shot per chapter (prefer chapter start)
    for c_id in chap_keys:
        c_list = by_chap[c_id]
        if c_list:
            _add_candidate(c_list[0])
        if acc_dur >= cap_total:
            break

    # Pass 2: add speech & speed-ramp samples from chapters if room remains
    if acc_dur < cap_total - 2.5:
        for c_id in chap_keys:
            c_list = by_chap[c_id]
            sp_cand = next((x for x in c_list if x.get("has_speech") or x.get("keep_original_speech")), None)
            if sp_cand is not None:
                _add_candidate(sp_cand)
            spd_cand = next((x for x in c_list if float(x.get("speed") or 1.0) > 1.05), None)
            if spd_cand is not None and acc_dur < cap_total - 2.5:
                _add_candidate(spd_cand)
            if acc_dur >= cap_total:
                break

    # Pass 3: fill up to at least 25s if short project
    if acc_dur < 25.0:
        for s in main_segs:
            _add_candidate(s)
            if acc_dur >= cap_total:
                break

    # 3. Recompute timeline bounds cleanly
    cursor = 0.0
    seen_chaps: set[int] = set()
    for idx_n, s in enumerate(chosen, start=1):
        old_tl = float(s.get("timeline_start") or 0.0)
        new_tl = round(cursor, 2)
        d_s = float(s.get("duration") or 3.0)
        new_en = round(cursor + d_s, 2)
        delta = new_tl - old_tl
        if isinstance(s.get("speech_windows_tl"), list):
            s["speech_windows_tl"] = [
                [round(max(new_tl, float(w[0]) + delta), 2), round(min(new_en, float(w[1]) + delta), 2)]
                for w in s["speech_windows_tl"]
                if isinstance(w, (list, tuple)) and len(w) == 2 and min(new_en, float(w[1]) + delta) > max(new_tl, float(w[0]) + delta) + 0.2
            ]
        c_i = int(s.get("chapter_index") or 0)
        if not s.get("is_overview") and not s.get("is_trailer"):
            s["is_chapter_start"] = c_i not in seen_chaps
            seen_chaps.add(c_i)
        s["index"] = idx_n
        s["timeline_start"] = new_tl
        s["timeline_end"] = new_en
        cursor = new_en

    smoke_plan["segments"] = chosen
    smoke_plan["target_duration_sec"] = round(cursor, 2)
    smoke_plan["is_smoke_test"] = True
    smoke_plan["smoke_test_sec"] = round(cursor, 2)

    ov_sel = [s for s in chosen if s.get("is_overview")]
    main_sel = [s for s in chosen if not s.get("is_overview") and not s.get("is_trailer")]
    if ov_sel:
        smoke_plan["overview_window"] = [float(ov_sel[0]["timeline_start"]), float(ov_sel[-1]["timeline_end"])]
    else:
        smoke_plan.pop("overview_window", None)
    if main_sel:
        smoke_plan["main_window"] = [float(main_sel[0]["timeline_start"]), float(main_sel[-1]["timeline_end"])]
    smoke_plan.pop("trailer_window", None)

    orig_chaps = {int(ch.get("index") or (i + 1)): ch for i, ch in enumerate(smoke_plan.get("chapters") or []) if isinstance(ch, dict)}
    new_chaps: list[dict[str, Any]] = []
    for c_id in sorted(seen_chaps):
        c_segs = [s for s in main_sel if int(s.get("chapter_index") or 0) == c_id]
        if not c_segs:
            continue
        base_ch = dict(orig_chaps.get(c_id) or {"index": c_id})
        base_ch["index"] = c_id
        base_ch["start_sec"] = float(c_segs[0]["timeline_start"])
        base_ch["end_sec"] = float(c_segs[-1]["timeline_end"])
        base_ch["shot_count"] = len(c_segs)
        base_ch["lead_clip"] = str(c_segs[0].get("abs_path") or "")
        base_ch["lead_duration"] = float(c_segs[0].get("duration") or 0.0)
        new_chaps.append(base_ch)
    smoke_plan["chapters"] = new_chaps
    return smoke_plan


def build_selective_draft_plan(
    plan: dict[str, Any],
    chapter_script: dict[str, Any],
    draft_sections: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Slice a full Vlog plan & script to user-selected review sections (Overview, selected chapter(s), Trailer)."""
    import copy as _copy

    sub_plan = _copy.deepcopy(plan)
    sub_script = _copy.deepcopy(chapter_script)
    segs = [s for s in (sub_plan.get("segments") or []) if isinstance(s, dict)]
    if not segs:
        return sub_plan, sub_script, "Full"

    ds = draft_sections if isinstance(draft_sections, dict) else {}
    inc_ov = bool(ds.get("include_overview", True))
    inc_tr = bool(ds.get("include_trailer", True))
    tail_review = bool(ds.get("tail_review"))
    if tail_review:
        cutoff = max(0.0, float(sub_plan["target_duration_sec"]) - 10.0)
        tail = []
        for segment in segs:
            end = float(segment["timeline_end"])
            if end - cutoff < 0.05:
                continue
            start = float(segment["timeline_start"])
            trim = max(0.0, cutoff - start)
            tail.append({
                **segment,
                "start": round(float(segment["start"]) + trim * float(segment.get("speed") or 1.0), 2),
                "timeline_start": round(start + trim, 2),
                "duration": round(end - start - trim, 2),
            })
        segs = tail

    all_main_chaps = sorted(
        {int(s.get("chapter_index") or 1) for s in segs if not s.get("is_overview") and not s.get("is_trailer")}
    )
    max_chap = max(all_main_chaps) if all_main_chaps else 1
    raw_chaps = ds.get("chapters")
    sel_chap_set: set[int] = set()
    if raw_chaps == "all" or (isinstance(raw_chaps, str) and raw_chaps.strip().lower() == "all"):
        sel_chap_set = set(all_main_chaps)
    elif isinstance(raw_chaps, (list, tuple)):
        for c_val in raw_chaps:
            try:
                ci = int(c_val)
            except Exception:
                continue
            if ci == -1:
                sel_chap_set.add(max_chap)
            elif ci > 0:
                sel_chap_set.add(ci)
    elif raw_chaps is not None:
        try:
            ci = int(raw_chaps)
            sel_chap_set.add(max_chap if ci == -1 else max(1, ci))
        except Exception:
            pass
    if not sel_chap_set and all_main_chaps:
        sel_chap_set = {all_main_chaps[0]}
    # Clamp to existing chapters if caller picked a chapter higher than actual count
    valid_chaps = sel_chap_set & set(all_main_chaps)
    if not valid_chaps and all_main_chaps:
        valid_chaps = {max_chap if any(int(x) == -1 for x in (raw_chaps if isinstance(raw_chaps, (list, tuple)) else [raw_chaps]) if str(x).lstrip("-").isdigit()) else all_main_chaps[0]}
    sel_chap_set = valid_chaps

    chosen: list[dict[str, Any]] = []
    for s in segs:
        if s.get("is_overview"):
            if inc_ov:
                chosen.append(dict(s))
        elif s.get("is_trailer"):
            if inc_tr:
                chosen.append(dict(s))
        else:
            if int(s.get("chapter_index") or 1) in sel_chap_set:
                chosen.append(dict(s))

    if not chosen:
        return sub_plan, sub_script, "Full"

    cursor = 0.0
    seen_chaps: set[int] = set()
    chap_old_start: dict[int, float] = {}
    chap_new_start: dict[int, float] = {}
    for idx_n, s in enumerate(chosen, start=1):
        old_tl = float(s.get("timeline_start") or 0.0)
        new_tl = round(cursor, 2)
        d_s = float(s.get("duration") or 3.0)
        new_en = round(cursor + d_s, 2)
        delta = new_tl - old_tl
        if isinstance(s.get("speech_windows_tl"), list):
            s["speech_windows_tl"] = [
                [round(max(new_tl, float(w[0]) + delta), 2), round(min(new_en, float(w[1]) + delta), 2)]
                for w in s["speech_windows_tl"]
                if isinstance(w, (list, tuple)) and len(w) == 2 and min(new_en, float(w[1]) + delta) > max(new_tl, float(w[0]) + delta) + 0.15
            ]
        c_i = int(s.get("chapter_index") or 0)
        if not s.get("is_overview") and not s.get("is_trailer"):
            if c_i not in seen_chaps:
                s["is_chapter_start"] = True
                chap_old_start[c_i] = old_tl
                chap_new_start[c_i] = new_tl
                seen_chaps.add(c_i)
            else:
                s["is_chapter_start"] = False
        s["index"] = idx_n
        s["timeline_start"] = new_tl
        s["timeline_end"] = new_en
        cursor = new_en

    sub_plan["segments"] = chosen
    sub_plan["target_duration_sec"] = round(cursor, 2)
    sub_plan["is_selective_draft"] = True

    ov_sel = [s for s in chosen if s.get("is_overview")]
    main_sel = [s for s in chosen if not s.get("is_overview") and not s.get("is_trailer")]
    tr_sel = [s for s in chosen if s.get("is_trailer")]
    if ov_sel:
        sub_plan["overview_window"] = [float(ov_sel[0]["timeline_start"]), float(ov_sel[-1]["timeline_end"])]
    else:
        sub_plan.pop("overview_window", None)
        sub_script["overview_hook"] = ""
        sub_script["hook_headline"] = ""
    if main_sel:
        sub_plan["main_window"] = [float(main_sel[0]["timeline_start"]), float(main_sel[-1]["timeline_end"])]
    if tr_sel:
        sub_plan["trailer_window"] = [float(tr_sel[0]["timeline_start"]), float(tr_sel[-1]["timeline_end"])]
    else:
        sub_plan.pop("trailer_window", None)
        sub_script["trailer_hook"] = ""

    orig_chaps = {int(ch.get("index") or (i + 1)): ch for i, ch in enumerate(sub_plan.get("chapters") or []) if isinstance(ch, dict)}
    new_chaps: list[dict[str, Any]] = []
    for c_id in sorted(seen_chaps):
        c_segs = [s for s in main_sel if int(s.get("chapter_index") or 0) == c_id]
        if not c_segs:
            continue
        base_ch = dict(orig_chaps.get(c_id) or {"index": c_id})
        base_ch["index"] = c_id
        base_ch["start_sec"] = float(c_segs[0]["timeline_start"])
        base_ch["end_sec"] = float(c_segs[-1]["timeline_end"])
        base_ch["shot_count"] = len(c_segs)
        base_ch["lead_clip"] = str(c_segs[0].get("abs_path") or "")
        base_ch["lead_duration"] = float(c_segs[0].get("duration") or 0.0)
        new_chaps.append(base_ch)
    sub_plan["chapters"] = new_chaps

    old_ch_list = [ch for ch in (sub_script.get("chapters") or []) if isinstance(ch, dict)]
    kept_ai_chaps: list[dict[str, Any]] = []
    for ci, ch in enumerate(old_ch_list):
        c_id = int(ch.get("index") or (ci + 1))
        if c_id not in seen_chaps:
            continue
        c_plan_m = next((pc for pc in new_chaps if int(pc.get("index") or 0) == c_id), None)
        if c_plan_m is not None:
            old_c_st = float(ch.get("start_sec") if ch.get("start_sec") is not None else chap_old_start.get(c_id, 0.0))
            new_c_st = float(c_plan_m["start_sec"])
            new_c_en = float(c_plan_m["end_sec"])
            ch_delta = new_c_st - old_c_st
            ch["start_sec"] = new_c_st
            ch["end_sec"] = new_c_en
            for vc in (ch.get("visual_cues") or []):
                if isinstance(vc, dict) and vc.get("at_sec") is not None:
                    try:
                        vc["at_sec"] = round(max(new_c_st, min(new_c_en - 0.4, float(vc["at_sec"]) + ch_delta)), 2)
                    except Exception:
                        pass
            if isinstance(ch.get("punch_zoom_at"), list):
                new_pzs: list[float] = []
                for pz in ch["punch_zoom_at"]:
                    try:
                        npz = float(pz) + ch_delta
                        if new_c_st <= npz <= new_c_en:
                            new_pzs.append(round(npz, 2))
                    except Exception:
                        pass
                ch["punch_zoom_at"] = new_pzs
        kept_ai_chaps.append(ch)
    sub_script["chapters"] = kept_ai_chaps
    alignment = sub_script.get("narration_alignment")
    if isinstance(alignment, dict):
        shifts = {c: chap_new_start[c] - chap_old_start[c] for c in seen_chaps}
        alignment["matches"] = [
            {**match, "shown_sec": match["shown_sec"] + shifts[match["chapter"]],
             "end_sec": match["end_sec"] + shifts[match["chapter"]]}
            for match in alignment.get("matches", []) if match["chapter"] in shifts
        ]
        alignment["review"] = [row for row in alignment.get("review", []) if row["chapter"] in shifts]
        if "checked_by_chapter" in alignment:
            alignment["checked_lines"] = sum(alignment["checked_by_chapter"].get(str(chapter), 0) for chapter in shifts)

    lbl_parts: list[str] = []
    if ov_sel:
        lbl_parts.append("Tóm tắt")
    if ds.get("include_opening", True):
        lbl_parts.append("Opening")
    if sorted(seen_chaps) == all_main_chaps and len(all_main_chaps) > 1:
        lbl_parts.append(f"Full {len(all_main_chaps)}C")
    elif seen_chaps:
        lbl_parts.append("+".join(f"C{c}" for c in sorted(seen_chaps)))
    if tr_sel or ds.get("include_ending", True):
        lbl_parts.append("Trailer/Kết" if tr_sel else "Ending")
    return sub_plan, sub_script, "Duyệt 10 giây cuối" if tail_review else (" · ".join(lbl_parts) or "Chọn lọc")


def _chapter_music_level(path):
    """Sample a bounded amount. Keep silence or unreadable tracks out of the gain calculation."""
    try:
        with sf.SoundFile(str(path)) as track:
            if not len(track):
                return None
            windows = []
            peaks = []
            for fraction in (.12, .42, .72):
                track.seek(min(len(track) - 1, int(len(track) * fraction)))
                samples = track.read(min(track.samplerate * 3, len(track)), dtype="float32")
                if samples.size:
                    windows.append(float(np.sqrt(np.mean(samples ** 2))))
                    peaks.append(float(np.max(np.abs(samples))))
        level = float(np.median(windows)) if windows else 0.
        if level >= .004 and peaks:
            return level, max(peaks)
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def build_multi_chapter_bgm_wav(
    plan: dict[str, Any],
    chapter_script: dict[str, Any],
    bgm_dir: Path,
    default_bgm_path: Path | None,
    out_wav_path: Path,
    ffmpeg_bin: str = "",
) -> Path | None:
    """Synthesize a smooth crossfaded stereo WAV across chapters when AI selects multiple mood BGM tracks."""
    ai_chaps = chapter_script.get("chapters") or []
    chaps_plan = plan.get("chapters") or []
    total_dur = float(plan.get("target_duration_sec") or 0.0)
    if not ai_chaps or not chaps_plan or total_dur <= 5.0 or not bgm_dir.exists():
        return default_bgm_path

    def _resolve_track(name_or_keep: str, current_p: Path | None) -> Path | None:
        raw = str(name_or_keep or "").strip()
        if not raw or raw.lower() == "keep":
            return current_p
        cand = bgm_dir / Path(raw).name
        if cand.exists() and cand.is_file():
            return cand
        stem_low = Path(raw).stem.lower()
        for f in bgm_dir.iterdir():
            if f.is_file() and f.stem.lower() == stem_low:
                return f
        return current_p

    # Assign a resolved track path across contiguous timeline spans from 0.0 -> total_dur
    vd_bgm = chapter_script.get("visual_direction") if isinstance(chapter_script.get("visual_direction"), dict) else {}
    vibe_pool_paths = [
        bgm_dir / fn for fn in get_vibe_bgm_pool(str(vd_bgm.get("content_vibe") or ""))
        if (bgm_dir / fn).is_file()
    ]
    spans: list[list[Any]] = []  # [start_sec, end_sec, Path]
    cur_track: Path | None = default_bgm_path
    last_end = 0.0
    used_pool_tracks: set[str] = set()
    for ci, ch in enumerate(chaps_plan):
        c_st = float(ch.get("start_sec") or 0.0)
        c_en = float(ch.get("end_sec") or total_dur)
        ai_ch = ai_chaps[ci] if ci < len(ai_chaps) and isinstance(ai_chaps[ci], dict) else {}
        raw_req_bgm = str(ai_ch.get("bgm_track") or "keep").strip()
        if (not raw_req_bgm or raw_req_bgm.lower() == "keep") and vibe_pool_paths and (default_bgm_path is None or cur_track in vibe_pool_paths):
            avail_pool = [p for p in vibe_pool_paths if str(p) not in used_pool_tracks] or vibe_pool_paths
            chosen = avail_pool[ci % len(avail_pool)]
        else:
            chosen = _resolve_track(raw_req_bgm, cur_track)
        span_st = 0.0 if ci == 0 else last_end
        span_en = total_dur if ci == len(chaps_plan) - 1 else max(span_st + 2.0, c_en)
        last_end = span_en
        if chosen is None or not chosen.exists():
            continue
        cur_track = chosen
        used_pool_tracks.add(str(chosen))
        if spans and spans[-1][2] == chosen:
            spans[-1][1] = span_en
        else:
            spans.append([span_st, span_en, chosen])

    distinct_tracks = {str(sp[2]) for sp in spans}
    if len(distinct_tracks) <= 1:
        return spans[0][2] if spans else default_bgm_path

    ff_bin = ffmpeg_bin or find_binary("ffmpeg")
    if not ff_bin:
        return default_bgm_path

    track_levels = {path: _chapter_music_level(path) for path in {row[2] for row in spans}}
    measured = [level[0] for level in track_levels.values() if level is not None]
    target_level = float(np.median(measured)) if len(measured) >= 2 else None
    n_sp = len(spans)
    min_sp = min(float(sp[1]) - float(sp[0]) for sp in spans)
    d_fade = round(max(0.8, min(2.0, min_sp * 0.35)), 2)

    cmd = [ff_bin, "-y", "-hide_banner", "-loglevel", "error"]
    flt_parts: list[str] = []
    for k, (s_st, s_en, tr_p) in enumerate(spans):
        dur_k = max(1.5, float(s_en) - float(s_st))
        if k == 0 or k == n_sp - 1:
            trim_k = round(dur_k + 0.5 * d_fade, 3)
        else:
            trim_k = round(dur_k + d_fade, 3)
        gain = 1.
        level = track_levels[tr_p]
        if target_level is not None and level is not None:
            rms, peak = level
            gain = min(max(.71, min(1.41, target_level / rms)), .98 / peak)
        cmd.extend(["-stream_loop", "-1", "-i", str(tr_p)])
        flt_parts.append(
            f"[{k}:a]aresample=44100,aformat=channel_layouts=stereo,volume={gain:.4f},atrim=0:{trim_k:.3f},asetpts=PTS-STARTPTS[b{k}]"
        )

    prev_lbl = "b0"
    for k in range(1, n_sp):
        out_lbl = f"m{k}" if k < n_sp - 1 else "bout_raw"
        flt_parts.append(f"[{prev_lbl}][b{k}]acrossfade=d={d_fade:.2f}:c1=tri:c2=tri[{out_lbl}]")
        prev_lbl = out_lbl
    flt_parts.append(f"[{prev_lbl}]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS[bout]")

    cmd.extend(["-filter_complex", ";".join(flt_parts), "-map", "[bout]", "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav_path)])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=120)
        if proc.returncode == 0 and out_wav_path.exists() and out_wav_path.stat().st_size > 8192:
            return out_wav_path
    except Exception:
        pass
    return default_bgm_path


def _render_vibe_badge_png(
    out_png: Path,
    *,
    title: str,
    subtitle: str = "",
    accent_color: str = "#F59E0B",
    content_vibe: str = "outdoor_picnic",
    scale: float = 1.0,
    max_width: int = 1200,
    font_path: Path | None = None,
) -> Path | None:
    """Render a crisp, Vibe-matched rounded glassmorphism badge PNG with exact text sizing."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    vibe_accents = {
        "vlog_genz": "#FACC15",
        "cinematic_deep": "#A78BFA",
        "travel_vlog": "#F59E0B",
        "creative_internet": "#E879F9",
        "detective_mystery": "#EF4444",
        "pov_comedy": "#FACC15",
        "field_report": "#22D3EE",
        "food_cafe": "#FB7185",
        "outdoor_picnic": "#10B981",
        "couple_podcast": "#F59E0B",
        "couple_debate": "#F97316",
        "rpg_quest": "#A855F7",
        "movie_recap": "#EF4444",
        "docu_natgeo": "#EAB308",
        "retro_nostalgia": "#F59E0B",
    }
    eff_hex = vibe_accents.get(str(content_vibe or "").strip(), accent_color or "#F59E0B")
    ar, ag, ab = _hex_to_rgb(eff_hex, (245, 158, 11))

    sc = max(0.28, min(2.2, float(scale)))
    fs_title = max(10, int(round(24 * sc)))
    fs_sub = max(9, int(round(19 * sc)))
    pad_x = max(8, int(round(20 * sc)))
    pad_y = max(5, int(round(11 * sc)))
    bar_w = max(3, int(round(5 * sc)))
    gap_bar = max(6, int(round(12 * sc)))
    line_gap = max(3, int(round(6 * sc)))

    f_path = font_path
    if f_path is None or not f_path.exists():
        f_path = next(
            (
                fp
                for fp in (
                    PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Bold.ttf",
                    PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
                    PROJECT_ROOT / "assets" / "fonts" / "Oswald-Bold.ttf",
                )
                if fp.exists()
            ),
            None,
        )
    try:
        font_t = ImageFont.truetype(str(f_path), fs_title) if f_path else ImageFont.load_default()
        font_s = ImageFont.truetype(str(f_path), fs_sub) if f_path else ImageFont.load_default()
    except Exception:
        font_t = ImageFont.load_default()
        font_s = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d_draw = ImageDraw.Draw(dummy)
    avail_text_w = max(180, int(max_width) - pad_x * 2 - bar_w - gap_bar)
    if f_path is not None and title:
        min_fs_t = max(9, int(round(fs_title * 0.65)))
        cur_fs_t = fs_title
        while cur_fs_t > min_fs_t:
            t_bb_chk = d_draw.textbbox((0, 0), str(title).strip(), font=font_t)
            if (t_bb_chk[2] - t_bb_chk[0]) <= avail_text_w:
                break
            cur_fs_t -= 1
            try:
                font_t = ImageFont.truetype(str(f_path), cur_fs_t)
            except Exception:
                break
    t_txt = _fit_badge_text(d_draw, title, font_t, avail_text_w)
    s_txt = _fit_badge_text(d_draw, subtitle, font_s, avail_text_w) if subtitle else ""

    t_bb = d_draw.textbbox((0, 0), t_txt, font=font_t)
    t_w, t_h = t_bb[2] - t_bb[0], t_bb[3] - t_bb[1]
    s_w, s_h = (0, 0)
    if s_txt:
        s_bb = d_draw.textbbox((0, 0), s_txt, font=font_s)
        s_w, s_h = s_bb[2] - s_bb[0], s_bb[3] - s_bb[1]

    box_w = min(int(max_width), pad_x * 2 + bar_w + gap_bar + max(t_w, s_w) + int(round(6 * sc)))
    content_h = t_h + (line_gap + s_h if s_txt else 0)
    box_h = pad_y * 2 + content_h + int(round(4 * sc))
    radius = int(round(16 * sc))

    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Dark glassmorphic rounded card + subtle Vibe-tinted border
    draw.rounded_rectangle(
        (0, 0, box_w - 1, box_h - 1),
        radius=radius,
        fill=(14, 16, 22, 205),
        outline=(ar, ag, ab, 175),
        width=max(1, int(round(2 * sc))),
    )
    # Left Vibe accent pill bar
    bar_x = int(round(14 * sc))
    bar_y0 = int(round(11 * sc))
    bar_y1 = box_h - int(round(11 * sc))
    draw.rounded_rectangle(
        (bar_x, bar_y0, bar_x + bar_w, bar_y1),
        radius=max(2, bar_w // 2),
        fill=(ar, ag, ab, 245),
    )

    tx = bar_x + bar_w + gap_bar
    ty = pad_y - t_bb[1]
    draw.text((tx, ty), t_txt, font=font_t, fill=(ar, ag, ab, 255))
    if s_txt:
        s_bb = draw.textbbox((0, 0), s_txt, font=font_s)
        sy = pad_y + t_h + line_gap - s_bb[1]
        draw.text((tx, sy), s_txt, font=font_s, fill=(248, 250, 252, 245))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), "PNG")
    return out_png


def _render_boxless_hook_png(
    out_png: Path,
    *,
    title: str,
    subtitle: str = "",
    accent_color: str = "#F59E0B",
    content_vibe: str = "outdoor_picnic",
    scale: float = 1.0,
    max_width: int = 1200,
) -> Path | None:
    """Render a crisp transparent Boxless Aesthetic Hook title PNG (no dark card, no vertical bar)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    t_clean = str(title or "").strip()
    if not t_clean:
        return None
    s_clean = str(subtitle or "").strip()

    vibe_accents = {
        "vlog_genz": "#FACC15",
        "cinematic_deep": "#A78BFA",
        "travel_vlog": "#F59E0B",
        "creative_internet": "#E879F9",
        "detective_mystery": "#EF4444",
        "pov_comedy": "#FACC15",
        "field_report": "#22D3EE",
        "food_cafe": "#FB7185",
        "outdoor_picnic": "#4ADE80",
        "couple_podcast": "#F59E0B",
        "couple_debate": "#F97316",
        "rpg_quest": "#A855F7",
        "movie_recap": "#EF4444",
        "docu_natgeo": "#EAB308",
        "retro_nostalgia": "#F59E0B",
    }
    eff_hex = vibe_accents.get(str(content_vibe or "").strip(), accent_color or "#F59E0B")
    ar, ag, ab = _hex_to_rgb(eff_hex, (74, 222, 128))

    sc = max(0.28, min(2.2, float(scale)))
    fs_title = max(16, int(round(46 * sc)))
    fs_sub = max(11, int(round(26 * sc)))
    stroke_t = max(2, int(round(4 * sc)))
    stroke_s = max(1, int(round(3 * sc)))
    pad = max(8, int(round(16 * sc)))
    line_gap = max(4, int(round(10 * sc)))

    f_title_p = next(
        (
            fp
            for fp in (
                PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "Baloo2-ExtraBold.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "Montserrat-Black.ttf",
            )
            if fp.exists()
        ),
        None,
    )
    f_sub_p = next(
        (
            fp
            for fp in (
                PROJECT_ROOT / "assets" / "fonts" / "Baloo2-ExtraBold.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "Quicksand-Bold.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
            )
            if fp.exists()
        ),
        f_title_p,
    )
    try:
        font_t = ImageFont.truetype(str(f_title_p), fs_title) if f_title_p else ImageFont.load_default()
        font_s = ImageFont.truetype(str(f_sub_p), fs_sub) if f_sub_p else ImageFont.load_default()
    except Exception:
        font_t = ImageFont.load_default()
        font_s = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d_draw = ImageDraw.Draw(dummy)
    avail_w = max(180, int(max_width) - pad * 2)
    t_txt = _fit_badge_text(d_draw, t_clean, font_t, avail_w)
    s_txt = _fit_badge_text(d_draw, s_clean, font_s, avail_w) if s_clean else ""

    t_bb = d_draw.textbbox((0, 0), t_txt, font=font_t, stroke_width=stroke_t)
    t_w, t_h = t_bb[2] - t_bb[0], t_bb[3] - t_bb[1]
    s_w, s_h = (0, 0)
    if s_txt:
        s_bb = d_draw.textbbox((0, 0), s_txt, font=font_s, stroke_width=stroke_s)
        s_w, s_h = s_bb[2] - s_bb[0], s_bb[3] - s_bb[1]

    box_w = min(int(max_width), max(t_w, s_w) + pad * 2)
    box_h = pad * 2 + t_h + (line_gap + s_h if s_txt else 0)
    img = Image.new("RGBA", (max(4, box_w), max(4, box_h)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    tx = max(pad, (box_w - t_w) // 2) - t_bb[0]
    ty = pad - t_bb[1]
    sh_off = max(2, int(round(3 * sc)))
    draw.text((tx + sh_off, ty + sh_off), t_txt, font=font_t, fill=(6, 10, 18, 155))
    draw.text(
        (tx, ty),
        t_txt,
        font=font_t,
        fill=(255, 255, 255, 255),
        stroke_width=stroke_t,
        stroke_fill=(12, 18, 30, 230),
    )

    if s_txt:
        s_bb = draw.textbbox((0, 0), s_txt, font=font_s, stroke_width=stroke_s)
        sx = max(pad, (box_w - (s_bb[2] - s_bb[0])) // 2) - s_bb[0]
        sy = pad + t_h + line_gap - s_bb[1]
        draw.text((sx + sh_off, sy + sh_off), s_txt, font=font_s, fill=(6, 10, 18, 150))
        draw.text(
            (sx, sy),
            s_txt,
            font=font_s,
            fill=(ar, ag, ab, 255),
            stroke_width=stroke_s,
            stroke_fill=(12, 18, 30, 225),
        )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), "PNG")
    return out_png


def _render_minimal_series_pill_png(
    out_png: Path,
    *,
    label: str,
    accent_color: str = "#F59E0B",
    scale: float = 1.0,
    max_width: int = 720,
) -> Path | None:
    """Render a subtle lightweight translucent glass pill for top-right series episode badge."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    txt_clean = str(label or "").strip()
    if not txt_clean:
        return None
    ar, ag, ab = _hex_to_rgb(accent_color or "#F59E0B", (245, 158, 11))
    sc = max(0.28, min(2.0, float(scale)))
    fs = max(10, int(round(20 * sc)))
    pad_x = max(8, int(round(16 * sc)))
    pad_y = max(4, int(round(8 * sc)))
    dot_r = max(3, int(round(4 * sc)))
    gap = max(5, int(round(8 * sc)))

    f_path = next(
        (
            fp
            for fp in (
                PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "Oswald-Bold.ttf",
            )
            if fp.exists()
        ),
        None,
    )
    try:
        font = ImageFont.truetype(str(f_path), fs) if f_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d_draw = ImageDraw.Draw(dummy)
    avail_w = max(120, int(max_width) - pad_x * 2 - dot_r * 2 - gap)
    txt_fit = _fit_badge_text(d_draw, txt_clean, font, avail_w)
    bb = d_draw.textbbox((0, 0), txt_fit, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    box_w = min(int(max_width), pad_x * 2 + dot_r * 2 + gap + tw + 4)
    box_h = pad_y * 2 + th + 2
    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        (0, 0, box_w - 1, box_h - 1),
        radius=box_h // 2,
        fill=(10, 14, 22, 120),
        outline=(255, 255, 255, 65),
        width=max(1, int(round(1.2 * sc))),
    )
    dy_c = box_h // 2
    draw.ellipse((pad_x, dy_c - dot_r, pad_x + dot_r * 2, dy_c + dot_r), fill=(ar, ag, ab, 255))
    tx = pad_x + dot_r * 2 + gap - bb[0]
    ty = pad_y - bb[1]
    draw.text((tx, ty), txt_fit, font=font, fill=(248, 250, 252, 240))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), "PNG")
    return out_png


def _render_speaker_badge_png(
    out_png: Path,
    *,
    name: str,
    badge_color: str = "#F59E0B",
    scale: float = 1.0,
    max_width: int = 360,
    align_right: bool = False,
) -> Path | None:
    """Render a crisp translucent animated-ready speaker pill PNG for dual-voice FFmpeg bounce compositing."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    txt_clean = str(name or "").strip()[:14]
    if not txt_clean:
        return None
    ar, ag, ab = _hex_to_rgb(badge_color or "#F59E0B", (245, 158, 11))
    sc = max(0.32, min(2.0, float(scale)))
    fs = max(12, int(round(24 * sc)))
    pad_x = max(10, int(round(16 * sc)))
    pad_y = max(6, int(round(9 * sc)))
    dot_r = max(4, int(round(5 * sc)))
    bars_w = max(14, int(round(20 * sc)))
    gap = max(6, int(round(9 * sc)))

    f_path = next(
        (
            fp
            for fp in (
                PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "Oswald-Bold.ttf",
                PROJECT_ROOT / "assets" / "fonts" / "arialbd.ttf",
            )
            if fp.exists()
        ),
        None,
    )
    try:
        font = ImageFont.truetype(str(f_path), fs) if f_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d_draw = ImageDraw.Draw(dummy)
    avail_w = max(72, int(max_width) - pad_x * 2 - dot_r * 2 - bars_w - gap * 2)
    txt_fit = _fit_badge_text(d_draw, txt_clean, font, avail_w)
    bb = d_draw.textbbox((0, 0), txt_fit, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    box_w = min(int(max_width), pad_x * 2 + dot_r * 2 + bars_w + gap * 2 + tw + 6)
    box_h = max(pad_y * 2 + th + 4, int(round(40 * sc)))
    img = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    border_w = max(1, int(round(2.0 * sc)))
    draw.rounded_rectangle(
        (border_w, border_w, box_w - 1 - border_w, box_h - 1 - border_w),
        radius=box_h // 2,
        fill=(15, 23, 42, 212),
        outline=(ar, ag, ab, 240),
        width=border_w,
    )
    mid_y = box_h // 2
    bar_w = max(2, int(round(3.5 * sc)))
    bar_gap = max(2, int(round(3 * sc)))
    bar_hs = [max(4, int(round(h_base * sc))) for h_base in (9, 16, 11)]

    if align_right:
        dot_cx = box_w - pad_x - dot_r
        draw.ellipse((dot_cx - dot_r, mid_y - dot_r, dot_cx + dot_r, mid_y + dot_r), fill=(ar, ag, ab, 255))
        tx = dot_cx - dot_r - gap - tw - bb[0]
        ty = mid_y - th // 2 - bb[1]
        draw.text((tx, ty), txt_fit, font=font, fill=(248, 250, 252, 255))
        bx_start = pad_x
    else:
        dot_cx = pad_x + dot_r
        draw.ellipse((dot_cx - dot_r, mid_y - dot_r, dot_cx + dot_r, mid_y + dot_r), fill=(ar, ag, ab, 255))
        tx = pad_x + dot_r * 2 + gap - bb[0]
        ty = mid_y - th // 2 - bb[1]
        draw.text((tx, ty), txt_fit, font=font, fill=(248, 250, 252, 255))
        bx_start = box_w - pad_x - bars_w

    for bi, bh in enumerate(bar_hs):
        bx0 = bx_start + bi * (bar_w + bar_gap)
        by0 = mid_y - bh // 2
        draw.rounded_rectangle((bx0, by0, bx0 + bar_w, by0 + bh), radius=max(1, bar_w // 2), fill=(ar, ag, ab, 235))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_png), "PNG")
    return out_png


def _ffmpeg_drawtext_escape(text: str) -> str:
    """Escape text safely for FFmpeg drawtext filtergraph single-quoted string."""
    s = str(text or "").replace("\r", " ").replace("\n", " ").strip()
    return (
        s.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def _parse_ffprobe_dur_value(val: Any) -> float:
    """Parse numeric seconds or HH:MM:SS.nnnnnnnnn duration string from ffprobe."""
    if val is None:
        return 0.0
    s = str(val).strip()
    if not s:
        return 0.0
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 3:
                return float(parts[0]) * 3600.0 + float(parts[1]) * 60.0 + float(parts[2])
            if len(parts) == 2:
                return float(parts[0]) * 60.0 + float(parts[1])
        except Exception:
            return 0.0
    try:
        return float(s)
    except Exception:
        return 0.0


def _audit_av_sync(
    ffprobe_bin: str,
    media_path: Path,
    expected_dur: float,
    expect_audio: bool,
    voice_dur: float = 0.0,
    trailer_start: float | None = None,
) -> dict[str, Any]:
    """Verify video, audio, voiceover, and expected timeline durations align within tight tolerances."""
    res_base: dict[str, Any] = {
        "ok": True,
        "video_dur": 0.0,
        "audio_dur": 0.0,
        "expected_dur": round(float(expected_dur or 0.0), 3),
        "voice_dur": round(float(voice_dur or 0.0), 3),
        "av_drift_sec": 0.0,
        "tl_drift_sec": 0.0,
        "voice_drift_sec": 0.0,
    }
    if not media_path.exists():
        res_base["ok"] = False
        return res_base
    try:
        out = subprocess.check_output(
            [ffprobe_bin, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(media_path)],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        info = json.loads(out)
    except Exception:
        return res_base

    fmt_dur = _parse_ffprobe_dur_value((info.get("format") or {}).get("duration"))
    v_dur = 0.0
    a_dur = 0.0
    for st in info.get("streams") or []:
        ctype = str(st.get("codec_type") or "")
        st_dur = _parse_ffprobe_dur_value(st.get("duration"))
        if st_dur <= 0.0:
            tags = st.get("tags") or {}
            st_dur = _parse_ffprobe_dur_value(tags.get("DURATION") or tags.get("duration"))
        if ctype == "video" and v_dur <= 0.0:
            v_dur = st_dur
        elif ctype == "audio" and a_dur <= 0.0:
            a_dur = st_dur
    if v_dur <= 0.0:
        v_dur = fmt_dur
    if a_dur <= 0.0 and expect_audio:
        a_dur = fmt_dur

    av_drift = round(abs(v_dur - a_dur), 3) if (expect_audio and a_dur > 0.0 and v_dur > 0.0) else 0.0
    tl_drift = round(abs(v_dur - float(expected_dur or 0.0)), 3) if (expected_dur > 0.0 and v_dur > 0.0) else 0.0
    v_voice_drift = round(abs(v_dur - float(voice_dur or 0.0)), 3) if (voice_dur > 0.0 and v_dur > 0.0) else 0.0
    voice_matches_end = v_voice_drift <= 0.50 or (
        trailer_start is not None and trailer_start - 0.50 <= voice_dur <= v_dur + 0.50
    )
    ok = (av_drift <= 0.25) and (tl_drift <= 0.50) and voice_matches_end
    return {
        "ok": ok,
        "video_dur": round(v_dur, 3),
        "audio_dur": round(a_dur, 3),
        "expected_dur": round(float(expected_dur or 0.0), 3),
        "voice_dur": round(float(voice_dur or 0.0), 3),
        "av_drift_sec": av_drift,
        "tl_drift_sec": tl_drift,
        "voice_drift_sec": v_voice_drift,
    }


def _measure_vlog_mix(ffmpeg_bin: str, output_path: Path) -> dict[str, float] | None:
    """Measure the final mix without re-encoding or changing any gain settings."""
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-nostats", "-i", str(output_path), "-vn",
             "-af", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
        )
        summary = (proc.stderr or "").rsplit("Summary:", 1)[-1]
        loudness = re.search(r"\bI:\s*(-?\d+\.\d+)\s+LUFS", summary)
        peak = re.search(r"\bPeak:\s*(-?\d+\.\d+)\s+dBFS", summary)
        if proc.returncode == 0 and loudness and peak:
            return {"integrated_lufs": float(loudness[1]), "true_peak_dbtp": float(peak[1])}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def replace_overview_shots(plan: dict[str, Any], shot_numbers: list[int]) -> list[dict[str, Any]]:
    """Use existing timeline shots in the opening without moving chapter or audio timings."""
    segments = list(plan["segments"])
    slots = [index for index, segment in enumerate(segments) if segment.get("is_overview")]
    if len(shot_numbers) != len(slots) or any(not 1 <= number <= len(segments) for number in shot_numbers):
        raise ValueError("Chọn đúng số cảnh mở đầu bằng số thứ tự cảnh có trong timeline.")
    source_segments = list(segments)
    for index, number in zip(slots, shot_numbers):
        slot, source = segments[index], source_segments[number - 1]
        duration = float(slot["duration"])
        if float(source["duration"]) < duration:
            raise ValueError(f"Cảnh {number} ngắn hơn vị trí cần thay trong đoạn mở đầu.")
        start = float(source["start"])
        speed = float(source.get("speed") or 1.0)
        segments[index] = {
            **slot, "source": source["source"], "abs_path": source["abs_path"],
            "start": start, "end": start + duration * speed, "speed": speed,
            "clip_duration_sec": source.get("clip_duration_sec"),
        }
    return segments


PORTRAIT_LANDSCAPE_MODES = {"auto", "fit", "center", "upper"}


def portrait_landscape_layout(mode: Any, overrides: Any) -> dict[str, Any]:
    return {
        "mode": mode if isinstance(mode, str) and mode in PORTRAIT_LANDSCAPE_MODES else "auto",
        "overrides": {
            path.replace("\\", "/"): value for path, value in overrides.items()
            if isinstance(path, str) and isinstance(value, str) and value in PORTRAIT_LANDSCAPE_MODES
        } if isinstance(overrides, dict) else {},
    }


@lru_cache(maxsize=1024)
def _portrait_display_source(ffprobe_bin: str, path: Path, mtime_ns: int, size_bytes: int) -> bool:
    try:
        result = subprocess.run(
            [ffprobe_bin, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,sample_aspect_ratio:stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=10, check=True,
        )
        stream = json.loads(result.stdout)["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        sar = str(stream.get("sample_aspect_ratio") or "1:1").split(":")
        if len(sar) == 2 and int(sar[0]) > 0 and int(sar[1]) > 0:
            width = width * int(sar[0]) / int(sar[1])
        angle = next((item["rotation"] for item in stream.get("side_data_list", []) if "rotation" in item),
                     stream.get("tags", {}).get("rotate", 0))
        if round(float(angle) / 90) % 2:
            width, height = height, width
        return height > width
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError):
        return False


def apply_plan_segment_edits(
    plan: dict[str, Any],
    edits: list[dict[str, Any]],
    raw_clips_meta: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], set[int], list[dict[str, Any]]]:
    """Apply time-locked swap / delete_fill edits to plan['segments'].

    Preserves exact duration, timeline_start, timeline_end, chapter_index, and
    hook/overview flags so existing tts_voice.wav, tts_voice.srt, and untouched
    overlays stay 100% synchronized with 0.00s drift.
    """
    patched = copy.deepcopy(plan)
    segments = patched.get("segments")
    if not isinstance(segments, list) or not segments:
        return patched, set(), []

    edited_indices: set[int] = set()
    for ed in edits or []:
        if not isinstance(ed, dict):
            continue
        try:
            si = int(ed.get("segment_index") or 0)
        except (TypeError, ValueError):
            continue
        if 1 <= si <= len(segments):
            edited_indices.add(si)

    if not edited_indices:
        return patched, set(), []

    # Local copy of raw_clips_meta with live usage counter for diverse auto-fill
    clip_pool: list[dict[str, Any]] = []
    seen_usage: dict[str, int] = {}
    for seg in segments:
        nm = str(seg.get("source") or "").strip()
        if nm:
            seen_usage[nm] = seen_usage.get(nm, 0) + 1
    for rc in raw_clips_meta or []:
        if not isinstance(rc, dict):
            continue
        nm = str(rc.get("name") or Path(str(rc.get("abs_path") or "")).name).strip()
        ap = str(rc.get("abs_path") or "").strip()
        dur_c = float(rc.get("duration_sec") or 0.0)
        if not nm or not ap or dur_c <= 0.1:
            continue
        u_cnt = int(rc.get("used_count") if rc.get("used_count") is not None else seen_usage.get(nm, 0))
        clip_pool.append({"name": nm, "abs_path": ap, "duration_sec": dur_c, "used_count": u_cnt})

    orig_segments = copy.deepcopy(segments)
    patch_indices: set[int] = set()
    applied_log: list[dict[str, Any]] = []

    for ed in edits or []:
        if not isinstance(ed, dict):
            continue
        try:
            idx = int(ed.get("segment_index") or 0)
        except (TypeError, ValueError):
            continue
        if not (1 <= idx <= len(segments)):
            continue
        action = str(ed.get("action") or "").strip().lower()
        seg = segments[idx - 1]
        orig_src = str(seg.get("source") or "")
        seg_dur = max(0.15, float(seg.get("duration") or (float(seg.get("timeline_end") or 0.0) - float(seg.get("timeline_start") or 0.0)) or 1.0))
        cur_ch = seg.get("chapter_index")

        if action == "swap":
            new_ap = str(ed.get("abs_path") or "").strip()
            new_src = str(ed.get("source") or Path(new_ap).name).strip()
            if not new_ap:
                continue
            clip_dur = float(ed.get("clip_duration_sec") or 0.0)
            req_st = float(ed.get("start_sec") or 0.0)
            if clip_dur > 0:
                clamped_st = max(0.0, min(req_st, max(0.0, clip_dur - seg_dur)))
            else:
                clamped_st = max(0.0, req_st)
            seg["abs_path"] = new_ap
            seg["source"] = new_src
            seg["start"] = round(clamped_st, 3)
            seg["end"] = round(clamped_st + seg_dur, 3)
            if clip_dur > 0:
                seg["clip_duration_sec"] = round(clip_dur, 3)
            seg["speed"] = 1.0
            seg["has_speech"] = False
            seg["mute_audio"] = True
            seg["user_swapped"] = True
            patch_indices.add(idx)
            applied_log.append({
                "segment_index": idx,
                "action": "swap",
                "from_source": orig_src,
                "to_source": new_src,
                "start_sec": seg["start"],
                "duration_sec": round(seg_dur, 3),
                "strategy": "user_swap",
            })

        elif action == "delete_fill":
            filled = False
            strategy = ""
            chosen_ap = ""
            chosen_src = ""
            chosen_st = 0.0
            chosen_clip_dur = 0.0

            # Priority 1: Ripple Extend previous / next unedited segment in same chapter
            for n_dir in (-1, 1):
                n_idx = idx + n_dir
                if not (1 <= n_idx <= len(orig_segments)) or n_idx in edited_indices:
                    continue
                nb = orig_segments[n_idx - 1]
                if nb.get("chapter_index") != cur_ch:
                    continue
                nb_src = str(nb.get("source") or "")
                nb_ap = str(nb.get("abs_path") or "")
                if not nb_ap or nb_src == orig_src:
                    continue
                nb_dur = float(nb.get("duration") or 0.0)
                nb_st = float(nb.get("start") or 0.0)
                nb_en = float(nb.get("end") or (nb_st + nb_dur))
                nb_cdur = float(nb.get("clip_duration_sec") or 0.0)
                nb_hold = float(nb.get("hold_room") or 0.0)
                if n_dir == -1:
                    tail_room = max(nb_hold, (nb_cdur - nb_en) if nb_cdur > 0 else 0.0)
                    if tail_room >= seg_dur + 0.1:
                        chosen_ap, chosen_src = nb_ap, nb_src
                        chosen_st = round(max(0.0, nb_en), 3)
                        chosen_clip_dur = nb_cdur
                        strategy = "ripple_extend_prev"
                        filled = True
                        break
                else:
                    if nb_st >= seg_dur + 0.1:
                        chosen_ap, chosen_src = nb_ap, nb_src
                        chosen_st = round(max(0.0, nb_st - seg_dur), 3)
                        chosen_clip_dur = nb_cdur
                        strategy = "ripple_extend_next"
                        filled = True
                        break

            # Priority 2: Diverse auto B-roll from raw_clips_meta
            if not filled and clip_pool:
                cands = [c for c in clip_pool if c["duration_sec"] >= seg_dur + 0.2]
                diff_cands = [c for c in cands if c["name"] != orig_src]
                use_pool = diff_cands if diff_cands else cands
                if use_pool:
                    use_pool.sort(key=lambda c: (c["used_count"], c["name"]))
                    pick = use_pool[0]
                    prev_used = int(pick["used_count"])
                    pick["used_count"] = prev_used + 1
                    chosen_ap = pick["abs_path"]
                    chosen_src = pick["name"]
                    chosen_clip_dur = pick["duration_sec"]
                    max_st = max(0.0, chosen_clip_dur - seg_dur)
                    frac = (0.35 + 0.19 * prev_used) % 0.85
                    chosen_st = round(max(0.0, min(max_st, max_st * frac)), 3)
                    strategy = "auto_broll"
                    filled = True

            # Fallback: shift window inside same clip
            if not filled:
                same_cdur = float(seg.get("clip_duration_sec") or 0.0)
                same_st = float(seg.get("start") or 0.0)
                chosen_ap = str(seg.get("abs_path") or "")
                chosen_src = orig_src
                chosen_clip_dur = same_cdur
                if same_cdur >= seg_dur * 2.0 + 0.2:
                    alt_st = (same_st + seg_dur + 1.0) % max(0.1, same_cdur - seg_dur)
                    chosen_st = round(max(0.0, min(same_cdur - seg_dur, alt_st)), 3)
                else:
                    chosen_st = 0.0
                strategy = "same_clip_shift"
                filled = True

            seg["abs_path"] = chosen_ap
            seg["source"] = chosen_src
            seg["start"] = chosen_st
            seg["end"] = round(chosen_st + seg_dur, 3)
            if chosen_clip_dur > 0:
                seg["clip_duration_sec"] = round(chosen_clip_dur, 3)
            seg["speed"] = 1.0
            seg["has_speech"] = False
            seg["mute_audio"] = True
            seg["user_swapped"] = True
            patch_indices.add(idx)
            applied_log.append({
                "segment_index": idx,
                "action": "delete_fill",
                "from_source": orig_src,
                "to_source": chosen_src,
                "start_sec": seg["start"],
                "duration_sec": round(seg_dur, 3),
                "strategy": strategy,
            })

    return patched, patch_indices, applied_log


def render_longform_ffmpeg_vlog(
    plan: dict[str, Any],
    voice_wav: Path | None,
    srt_path: Path | None,
    bgm_path: Path | None,
    output_mp4: Path,
    overlays: list[dict[str, Any]] | None = None,
    bgm_volume: float = 0.20,
    keep_clip_audio: bool = False,
    clip_audio_mode: str = "auto_duck",
    font_name: str = "Baloo 2",
    subtitle_style: str = "editorial_clean",
    accent_color: str = "#F59E0B",
    secondary_accent_color: str = "",
    color_preset: str = "natural",
    content_vibe: str = "outdoor_picnic",
    enable_motion_zoom: bool = False,
    disable_vibe_filter: bool = True,
    disable_flash_shake: bool = False,
    face_privacy_cfg: dict[str, Any] | None = None,
    project_root: Path | None = None,
    subtitle_lang: str = "vi",
    audio_cues: dict[str, Any] | None = None,
    pacing_preset: str = "auto",
    series_badge: str = "",
    hook_headline: str = "",
    save_base_video_path: Path | None = None,
    reuse_base_video_path: Path | None = None,
    patch_segment_indices: set[int] | None = None,
    resume_cache_dir: Path | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
    resource_cb: Any = None,
    speaker_badge_style: str = "arrow_handdrawn",
) -> dict[str, Any]:
    """Render 4K/2K/1080p Vlog master with Remotion transparent overlays, sidechain ducking, & crisp ASS subs."""
    eff_clip_mode = str(clip_audio_mode or ("auto_duck" if keep_clip_audio else "off")).strip().lower()
    if eff_clip_mode not in ("off", "auto_duck", "raw_full", "flexible"):
        eff_clip_mode = "auto_duck" if keep_clip_audio else "off"
    if not keep_clip_audio and eff_clip_mode == "auto_duck":
        eff_clip_mode = "off"
    keep_clip_audio = eff_clip_mode != "off"
    clip_rules = plan.get("clip_rules") or {}
    source_audio_treatments = plan.get("source_audio_treatments") or {}

    vp_prof = get_vibe_editing_profile(content_vibe, pacing_preset=pacing_preset)
    use_zoom = (
        bool(enable_motion_zoom)
        and bool(vp_prof.get("motion_zoom"))
        and str(content_vibe or "").strip().lower() not in ("pov_comedy", "vlog_genz", "couple_debate")
    )
    use_vignette = (not bool(disable_vibe_filter)) and bool(vp_prof.get("vignette"))
    use_grain = (not bool(disable_vibe_filter)) and bool(vp_prof.get("film_grain"))
    ambient_swell = bool(vp_prof.get("ambient_swell"))
    bgm_rms_db = None
    bgm_chapter_levels = []
    cues_dict = audio_cues if isinstance(audio_cues, dict) else {}
    _sr_bible_master = _sd.get_vibe_showrunner_bible(content_vibe)
    _ch_dir_master = cues_dict.get("channel_direction") if isinstance(cues_dict.get("channel_direction"), dict) else {}
    dramatic_bw_wins = (
        []
        if bool(disable_vibe_filter)
        else [
            (float(w[0]), float(w[1]))
            for w in (cues_dict.get("dramatic_bw_wins") or [])
            if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
        ]
    )
    flash_impact_wins = (
        []
        if bool(disable_flash_shake)
        else [
            (float(w[0]), float(w[1]))
            for w in (cues_dict.get("flash_impact_wins") or [])
            if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
        ]
    )
    rgb_glitch_wins = (
        []
        if (bool(disable_vibe_filter) or bool(disable_flash_shake))
        else [
            (float(w[0]), float(w[1]))
            for w in (cues_dict.get("rgb_glitch_wins") or [])
            if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
        ]
    )
    soft_bw_wins = (
        []
        if bool(disable_vibe_filter)
        else [
            (float(w[0]), float(w[1]))
            for w in (cues_dict.get("soft_bw_wins") or [])
            if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
        ]
    )
    slow_push_wins = [
        (float(w[0]), float(w[1]))
        for w in (cues_dict.get("slow_push_wins") or [])
        if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
    ] if enable_motion_zoom else []
    punch_zoom_wins = [
        (float(w[0]), float(w[1]))
        for w in (cues_dict.get("punch_zooms") or [])
        if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
    ] if enable_motion_zoom else []
    bgm_drop_wins = [
        (float(w[0]), float(w[1]))
        for w in (cues_dict.get("bgm_drops") or [])
        if isinstance(w, (list, tuple)) and len(w) >= 2 and float(w[1]) > float(w[0])
    ]
    for _gm_b in (plan.get("golden_moments") or []):
        if isinstance(_gm_b, dict):
            _gs, _ge = float(_gm_b.get("tl_start") or 0.0), float(_gm_b.get("tl_end") or 0.0)
            if _ge > _gs + 0.5:
                bgm_drop_wins.append((max(0.0, _gs - 0.15), _ge + 0.15))
    # Hook-to-Chapter1 Transition Dip: crisp drop right where trailer opening hands off to Ch1
    _ov_dip_w = plan.get("overview_window")
    if isinstance(_ov_dip_w, (list, tuple)) and len(_ov_dip_w) == 2 and float(_ov_dip_w[1]) > 0.8:
        _ov_end_dip = float(_ov_dip_w[1])
        bgm_drop_wins.append((round(max(0.0, _ov_end_dip - 0.12), 2), round(_ov_end_dip + 0.22, 2)))
    # Auto punchline micro-drops on key twist SFX
    _vibe_drop_k = str((plan.get("vibe_dna") or {}).get("content_vibe") or "").strip().lower()
    _is_comedy_drop = _vibe_drop_k in ("pov_comedy", "couple_debate")
    _dur_ref_drops = float(plan.get("target_duration_sec") or 120.0)
    _max_sfx_drops = (
        max(4, min(8, int(round(_dur_ref_drops / 40.0))))
        if _is_comedy_drop
        else max(2, min(6, int(round(_dur_ref_drops / 55.0))))
    )
    _min_drop_gap = 9.5 if _is_comedy_drop else 14.0
    _peak_sfx_names = (
        ("vine_boom", "record_scratch", "dramatic_boom", "suspense_sting", "cricket", "boing", "sad_trombone", "rimshot", "bruh_drop", "gasp_pop")
        if _is_comedy_drop
        else ("vine_boom", "record_scratch", "suspense_sting", "dramatic_boom", "cricket", "bruh_drop")
    )
    _sfx_drops_added = 0
    for _se in (cues_dict.get("sfx_events") or []):
        if _sfx_drops_added >= _max_sfx_drops or not isinstance(_se, dict):
            break
        _sn = str(_se.get("name") or _se.get("sfx") or _se.get("kind") or "").strip().lower()
        if not any(_pn in _sn for _pn in _peak_sfx_names):
            continue
        _st_fx = float(_se.get("at_sec") or _se.get("t") or 0.0)
        if _st_fx < 5.0:
            continue
        if any(abs(_st_fx - a) < _min_drop_gap for a, _ in bgm_drop_wins):
            continue
        bgm_drop_wins.append((round(max(0.0, _st_fx - 0.10), 2), round(_st_fx + 0.75, 2)))
        _sfx_drops_added += 1
    if len(bgm_drop_wins) < 2:
        _auto_drops = _compute_punchline_bgm_drops(
            cues_dict.get("director_cues") if isinstance(cues_dict, dict) else None,
            cues_dict.get("sfx_events") if isinstance(cues_dict, dict) else None,
            float(plan.get("target_duration_sec") or 0.0),
            content_vibe=str((plan.get("vibe_dna") or {}).get("content_vibe") or ""),
        )
        for _ds, _de in _auto_drops:
            if not any(abs(_ds - a) < 12.0 for a, _ in bgm_drop_wins):
                bgm_drop_wins.append((_ds, _de))
    bgm_drop_wins.sort()
    if disable_vibe_filter:
        color_preset = "natural"
    ffmpeg_bin = find_binary("ffmpeg")
    ffprobe_bin = find_binary("ffprobe")
    res_wh = plan.get("target_resolution") or [1920, 1080]
    target_w, target_h = int(res_wh[0]), int(res_wh[1])
    is_super_draft = min(target_w, target_h) <= 360
    if is_super_draft:
        use_vignette = False
        use_grain = False
    try:
        import gc as _gc
        _gc.collect()
        from resource_governor import release_gpu_vram as _free_vram
        _free_vram()
    except Exception:
        try:
            from scripts.resource_governor import release_gpu_vram as _free_vram
            _free_vram()
        except Exception:
            pass
    vcodec_seg, vargs_seg = _detect_h264_encoder(ffmpeg_bin, width=max(target_w, target_h), is_master=False)
    vcodec_master, vargs_master = _detect_h264_encoder(ffmpeg_bin, width=max(target_w, target_h), is_master=True)
    if is_super_draft:
        vargs_seg = ["-preset", "p1", "-cq", "28"] if vcodec_seg == "h264_nvenc" else ["-preset", "ultrafast", "-crf", "28"]
        vargs_master = ["-preset", "p1", "-cq", "28"] if vcodec_master == "h264_nvenc" else ["-preset", "ultrafast", "-crf", "28"]
    rg_limits: dict[str, Any] = {"ffmpeg_workers": 2, "ffmpeg_threads": 0, "force_cpu_fallback": False}
    try:
        from resource_governor import get_effective_limits as _rg_limits
        rg_limits = _rg_limits(target_max_dim=max(target_w, target_h), is_nvenc=(vcodec_seg == "h264_nvenc"))
    except Exception:
        try:
            from scripts.resource_governor import get_effective_limits as _rg_limits
            rg_limits = _rg_limits(target_max_dim=max(target_w, target_h), is_nvenc=(vcodec_seg == "h264_nvenc"))
        except Exception:
            pass
    import threading as _gpu_threads
    gpu_cut_failed = _gpu_threads.Event()

    def report_resources(stage: str, encoder: str = "", workers: int = 1, **extra: Any) -> None:
        if resource_cb:
            resource_cb(stage=stage, mode=rg_limits.get("effective_mode"), encoder=encoder,
                        workers=workers, threads=ff_threads or None, **extra)

    ff_threads = int(rg_limits.get("ffmpeg_threads") or 0)
    thread_args = ["-threads", str(ff_threads)] if ff_threads > 0 else []
    cpu_crf_seg = "28" if is_super_draft else ("16" if max(target_w, target_h) >= 3000 else "18")
    cpu_crf_master = "28" if is_super_draft else ("15" if max(target_w, target_h) >= 3000 else "17")
    cpu_preset_seg = "ultrafast" if is_super_draft else "fast"
    cpu_preset_master = "ultrafast" if is_super_draft else "medium"
    _scale_flags = "fast_bilinear" if is_super_draft else "lanczos"
    _sharpen_part = "" if is_super_draft else ",unsharp=3:3:0.35:3:3:0.0"
    # Always try GPU h264_nvenc first when detected; only fall back to libx264 if NVENC actually fails.

    segments = plan.get("segments") or []
    if not segments:
        raise RuntimeError("Không có segment nào trong timeline vlog.")
    portrait_layout = plan.get("portrait_landscape_layout") if (
        plan.get("aspect_ratio") == "16:9" and target_w > target_h
    ) else None

    trailer_project_root: Path | None = None
    trailer_privacy: dict[str, Any] | None = None
    next_pid = str((plan.get("series_ending") or {}).get("next_project_id") or "")
    if project_root and next_pid and Path(next_pid).name == next_pid and any(s.get("is_trailer") for s in segments):
        import face_privacy as _fp

        trailer_project_root = project_root.parent / next_pid
        trailer_privacy = _fp.load_face_privacy_state(trailer_project_root)["config"]
        main_privacy = face_privacy_cfg or {}
        if main_privacy.get("enabled") and not trailer_privacy.get("enabled"):
            trailer_privacy = {**trailer_privacy, "enabled": True, "force_blur_all": True,
                               "style": main_privacy.get("style"), "icon": main_privacy.get("icon")}
        if main_privacy.get("plate_blur_enabled") and not trailer_privacy.get("plate_blur_enabled"):
            trailer_privacy = {**trailer_privacy, "plate_blur_enabled": True, "plate_blur_mode": "blur_all"}

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    seg_cache_dir: Path | None = None
    if resume_cache_dir is not None:
        import hashlib

        sources = {}
        for source in {str(seg["abs_path"]) for seg in segments}:
            stat = Path(source).stat()
            sources[source] = (stat.st_size, stat.st_mtime_ns)
        sig_payload = {
            "cut_version": 3,
            "sources": sources,
            "segs": [
                [
                    str(s.get("abs_path") or ""),
                    round(float(s.get("start") or 0.0), 3),
                    round(float(s.get("end") or 0.0), 3),
                    round(float(s.get("duration") or 0.0), 3),
                    round(float(s.get("speed") or 1.0), 3),
                    bool(s.get("is_chapter_start")),
                ]
                for s in segments
            ],
            "res": [target_w, target_h],
            "color": str(color_preset or "natural"),
            "vibe": str(content_vibe or ""),
            "zoom": bool(use_zoom),
            "dvf": "original_v2" if disable_vibe_filter else False,
            "kaud": bool(keep_clip_audio),
            "amode": str(eff_clip_mode),
            "source_audio_treatments": source_audio_treatments,
            **({"clip_rules": clip_rules} if clip_rules else {}),
            "fp": face_privacy_cfg if isinstance(face_privacy_cfg, dict) else {},
            "pz": punch_zoom_wins,
            "spz": slow_push_wins,
            "dbw": dramatic_bw_wins,
            "sbw": soft_bw_wins,
            "flh": flash_impact_wins,
            "rgbg": rgb_glitch_wins,
            "ch_hud": str(_ch_dir_master.get("hud_tag") or _sr_bible_master.get("default_hud_tag") or ""),
            "cin_bars": bool(_sr_bible_master.get("cinema_bars")) and (target_w > target_h),
            "sd": bool(is_super_draft),
            "sync_v": 2,
        }
        if sig_payload["fp"].get("enabled") and sig_payload["fp"].get("style") == "emoji":
            sig_payload["emoji_mask_version"] = 2
        if trailer_privacy is not None:
            sig_payload["trailer_privacy"] = trailer_privacy
        if portrait_layout is not None:
            sig_payload["portrait_landscape_layout"] = portrait_layout
            sig_payload["portrait_pad_color"] = "black"
        cfg_hash = hashlib.sha1(json.dumps(sig_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        seg_cache_dir = Path(resume_cache_dir) / f"segs_{cfg_hash}"
        seg_cache_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        seg_dir = seg_cache_dir if seg_cache_dir is not None else tmp_path
        seg_files: list[Path] = []
        total_segs = len(segments)

        import concurrent.futures as _cf
        import threading as _th

        seg_results: dict[int, Path] = {}
        done_count = 0
        cached_segments = 0
        privacy_segments_telemetry: list[dict[str, Any]] = []
        prog_lock = _th.Lock()

        def _cut_one_seg(idx: int, seg: dict[str, Any]) -> tuple[int, Path]:
            nonlocal done_count, cached_segments
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("PIPELINE_CANCELLED")
            seg_final = seg_dir / f"seg_{idx:04d}.mkv"
            seg_priv_meta_p = seg_dir / f"seg_{idx:04d}.priv.json"
            if seg_cache_dir is not None and seg_final.exists() and seg_final.stat().st_size > 4096:
                cached_priv = None
                if seg_priv_meta_p.is_file():
                    try:
                        loaded_pm = json.loads(seg_priv_meta_p.read_text(encoding="utf-8"))
                        if isinstance(loaded_pm, dict):
                            cached_priv = loaded_pm
                    except Exception:
                        cached_priv = None
                with prog_lock:
                    if cached_priv is not None:
                        privacy_segments_telemetry.append(cached_priv)
                    cached_segments += 1
                    if progress_cb:
                        done_count += 1
                        progress_cb(done_count, total_segs)
                return idx, seg_final

            src_p = Path(seg["abs_path"])
            st = float(seg.get("start") or 0.0)
            min_seg_dur = 0.15 if seg.get("is_flash_cut") else 0.5
            dur = max(min_seg_dur, round(float(seg.get("duration") or 3.0) * 30.0) / 30.0)
            seg_tl_st = float(seg.get("timeline_start") or 0.0)
            seg_tl_en = float(seg.get("timeline_end") or (seg_tl_st + dur))
            seg_speed = max(1.0, min(3.0, float(seg.get("speed") or 1.0)))
            is_sped = seg_speed > 1.05
            has_punch = any(
                not (pz_en < seg_tl_st or pz_st > seg_tl_en) for pz_st, pz_en in punch_zoom_wins
            )
            has_slow_push = any(
                not (sp_en < seg_tl_st or sp_st > seg_tl_en) for sp_st, sp_en in slow_push_wins
            )
            seg_out = (seg_dir / f"seg_{idx:04d}.part.mkv") if seg_cache_dir is not None else seg_final
            color_filter = "null" if disable_vibe_filter else COLOR_PRESET_FILTERS.get(str(color_preset or "natural"), COLOR_PRESET_FILTERS["natural"])
            _auto_broll_zoom = False  # Respect user's Zoom động toggle: OFF = keep raw frame 100% untouched.
            _eff_zoom = use_zoom
            if has_punch:
                if str(content_vibe or "").strip().lower() in ("pov_comedy", "couple_debate", "vlog_genz"):
                    zoom_expr = f",zoompan=z='min(1.10,1+0.10*min(1,it/0.32))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
                else:
                    zoom_expr = f",zoompan=z='min(1.13,1+0.12*it/{dur:.3f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
            elif has_slow_push:
                zoom_expr = f",zoompan=z='min(1.06,1+0.06*it/{dur:.3f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
            elif _eff_zoom and idx % 2 == 1:
                zoom_expr = f",zoompan=z='min(1.07,1+0.065*it/{dur:.3f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
            elif _eff_zoom and idx % 4 == 2:
                zoom_expr = f",zoompan=z='max(1.0,1.07-0.065*it/{dur:.3f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
            elif _auto_broll_zoom:
                zoom_expr = f",zoompan=z='min(1.06,1+0.055*it/{dur:.3f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps=30"
            else:
                zoom_expr = ""
            vig_expr = (",vignette=PI/3.8" if str(content_vibe or "").strip() == "retro_nostalgia" else ",vignette=PI/4.8") if use_vignette else ""
            _grain_s = int(vp_prof.get("grain_strength") or 4)
            grain_expr = f",noise=alls={_grain_s}:allf=t+u" if use_grain else ""
            try:
                from hdr_utils import build_hdr_to_sdr_vf as _build_hdr_vf
            except ImportError:
                from scripts.hdr_utils import build_hdr_to_sdr_vf as _build_hdr_vf
            color_tags = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
            seg_active_roi: tuple[float, float, float, float] | None = None
            def _try_cut_source(cand_p: Path, cand_st: float, cand_dur: float) -> tuple[bool, str]:
                nonlocal seg_active_roi
                try:
                    c_hdr_vf = _build_hdr_vf(cand_p, ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin)
                except Exception:
                    c_hdr_vf = ""
                c_hdr_prefix = f"{c_hdr_vf}," if c_hdr_vf else ""
                crop_y = "if(gt(ih-oh,2),(ih-oh)*0.22,0)"
                layout_mode = "upper"
                if portrait_layout is not None:
                    try:
                        stat = cand_p.stat()
                    except OSError as exc:
                        return False, str(exc)
                    if _portrait_display_source(ffprobe_bin, cand_p, stat.st_mtime_ns, stat.st_size):
                        source = str(seg.get("source") or "") if cand_p == src_p and not seg.get("is_trailer") else ""
                        layout_mode = portrait_layout["overrides"].get(source, portrait_layout["mode"])
                seg_active_roi = None
                if layout_mode in ("auto", "fit"):
                    if target_w > target_h:
                        # v95: Exclude blurred 16:9 pillarbox sidebars from face/plate masking
                        _fg_ratio = max(0.25, min(0.96, (float(target_h) * (9.0 / 16.0)) / float(max(1, target_w))))
                        _mx = max(0.0, (1.0 - _fg_ratio) * 0.5)
                        seg_active_roi = (round(_mx, 4), 0.0, round(1.0 - _mx, 4), 1.0)
                        c_vf = (
                            f"{c_hdr_prefix}fps=30,split=2[bg][fg];"
                            f"[bg]scale=320:-2,gblur=sigma=18,"
                            f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=bilinear,"
                            f"crop={target_w}:{target_h},eq=brightness=-0.16:saturation=0.80[bg2];"
                            f"[fg]scale=w='max(2,trunc(min({target_w},{target_h}*dar)/2)*2)':"
                            f"h='max(2,trunc(min({target_h},{target_w}/dar)/2)*2)':flags={_scale_flags}"
                            f"{_sharpen_part},{color_filter}{vig_expr}{grain_expr}[fg2];"
                            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1,fps=30{zoom_expr if has_punch else ''},format=yuv420p"
                        )
                    else:
                        c_vf = (
                            f"{c_hdr_prefix}scale=w='max(2,trunc(min({target_w},{target_h}*dar)/2)*2)':"
                            f"h='max(2,trunc(min({target_h},{target_w}/dar)/2)*2)':flags={_scale_flags},"
                            f"fps=30{_sharpen_part},{color_filter}{vig_expr}{grain_expr},"
                            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps=30{zoom_expr if has_punch else ''},format=yuv420p"
                        )
                else:
                    if layout_mode == "center":
                        crop_y = "(ih-oh)/2"
                    c_vf = (
                        f"crop='trunc(min(iw,ih*{target_w}/{target_h})/2)*2':'trunc(min(ih,iw*{target_h}/{target_w})/2)*2':'(iw-ow)/2':'{crop_y}',"
                        f"{c_hdr_prefix}"
                        f"scale={target_w}:{target_h}:flags={_scale_flags},fps=30{zoom_expr}{_sharpen_part},"
                        f"{color_filter}{vig_expr}{grain_expr},setsar=1,fps=30,format=yuv420p"
                    )
                rule = clip_rules.get(str(cand_p), {})
                if rule.get("exclude"):
                    raise RuntimeError("Timeline chứa video đã loại. Hãy tạo lại tác vụ.")
                mode = rule.get("mode", "inherit")
                if mode == "inherit":
                    mode = eff_clip_mode
                c_silent = bool(keep_clip_audio and (bool(seg.get("mute_audio")) or mode == "off" or is_sped or bool(seg.get("is_flash_cut")) or not _has_audio_stream(ffprobe_bin, cand_p)))

                cleanup = treatment_filters(source_audio_treatments.get(str(cand_p), []), cand_st, cand_dur) if mode in ("auto_duck", "flexible") else ""
                mandatory = required_filters(rule, cand_st, cand_dur)

                def _build_seg_cmd(use_codec: str, use_args: list[str], force_silent_audio: bool, audio_filter: str) -> list[str]:
                    _pre_ss = max(0.0, cand_st - 2.0)
                    _post_ss = max(0.0, cand_st - _pre_ss)
                    src_read_dur = round(cand_dur * seg_speed, 3) if is_sped else cand_dur
                    speed_f = f",setpts=(PTS-STARTPTS)/{seg_speed:.4f}" if is_sped else ""
                    v_trim = f"trim=start={_post_ss:.3f}:duration={src_read_dur:.3f},setpts=PTS-STARTPTS{speed_f}"
                    full_vf = f"{v_trim},{c_vf},tpad=stop_mode=clone:stop=-1"
                    if force_silent_audio:
                        return [
                            ffmpeg_bin, "-y", "-ss", f"{_pre_ss:.3f}", "-i", str(cand_p),
                            "-f", "lavfi", "-t", f"{cand_dur:.3f}", "-i", "anullsrc=r=44100:cl=stereo",
                            "-map", "0:v:0", "-map", "1:a:0", "-vf", full_vf, "-fps_mode", "cfr",
                            *thread_args, "-c:v", use_codec, *use_args, "-pix_fmt", "yuv420p", *color_tags,
                            "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", "-t", f"{cand_dur:.3f}", str(seg_out),
                        ]
                    c = [
                        ffmpeg_bin, "-y", "-ss", f"{_pre_ss:.3f}", "-i", str(cand_p),
                        "-vf", full_vf, "-fps_mode", "cfr", *thread_args, "-c:v", use_codec, *use_args, "-pix_fmt", "yuv420p", *color_tags,
                    ]
                    if keep_clip_audio:
                        _af_d = 0.03 if cand_dur < 0.35 else 0.06
                        _af_o = 0.04 if cand_dur < 0.35 else 0.08
                        _fo_st = max(0.02, cand_dur - _af_o)
                        _af_seg = (
                            f"atrim=start={_post_ss:.3f}:duration={cand_dur:.3f},asetpts=PTS-STARTPTS,"
                            + (audio_filter + "," if audio_filter else "") +
                            (mandatory + "," if mandatory else "") +
                            f"aresample=44100:async=1:first_pts=0,apad,atrim=0:{cand_dur:.3f},asetpts=PTS-STARTPTS,"
                            f"afade=t=in:st=0:d={_af_d:.2f},afade=t=out:st={_fo_st:.3f}:d={_af_o:.2f}"
                        )
                        c.extend(["-af", _af_seg, "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", "-t", f"{cand_dur:.3f}"])
                    else:
                        c.extend(["-an", "-t", f"{cand_dur:.3f}"])
                    c.append(str(seg_out))
                    return c

                c_attempts = [(vcodec_seg, list(vargs_seg), c_silent, cleanup)]
                cpu_args = ["-preset", cpu_preset_seg, "-crf", cpu_crf_seg]
                if vcodec_seg == "h264_nvenc":
                    c_attempts.append(("libx264", cpu_args, c_silent, cleanup))
                if keep_clip_audio and not c_silent:
                    if cleanup:
                        c_attempts.append(("libx264", cpu_args, False, ""))
                    c_attempts.append(("libx264", cpu_args, True, ""))

                err_msg = ""
                for a_codec, a_args, a_silent, audio_filter in c_attempts:
                    if a_codec != vcodec_seg:
                        report_resources("FFmpeg · xử lý đoạn video", f"{vcodec_seg} / {a_codec}",
                                         max_workers, fallback=True)
                    cmd = _build_seg_cmd(a_codec, a_args, a_silent, audio_filter)
                    if a_codec == "h264_nvenc" and not c_hdr_prefix and not zoom_expr and not gpu_cut_failed.is_set():
                        from gpu_video import cut_command
                        accelerated = cut_command(cmd, ffprobe_bin, cand_p, target_w, target_h)
                        if accelerated:
                            seg_out.unlink(missing_ok=True)
                            try:
                                trial = _run_cancellable_subprocess(accelerated, cancel_event=cancel_event, timeout=120)
                            except subprocess.TimeoutExpired:
                                trial = None
                                seg_out.unlink(missing_ok=True)
                            if trial and trial.returncode == 0 and seg_out.exists() and seg_out.stat().st_size > 1024:
                                gpu_runtime.report("Cắt cảnh", "NVDEC + CUDA + NVENC")
                                return True, ""
                            gpu_cut_failed.set()
                            gpu_runtime.report("Cắt cảnh", "CPU + NVENC")
                    seg_out.unlink(missing_ok=True)
                    try:
                        proc = _run_cancellable_subprocess(cmd, cancel_event=cancel_event, timeout=120)
                    except subprocess.TimeoutExpired:
                        seg_out.unlink(missing_ok=True)
                        err_msg = f"FFmpeg timeout 120s ({a_codec})"
                        continue
                    if proc.returncode == 0 and seg_out.exists() and seg_out.stat().st_size > 1024:
                        return True, ""
                    err_msg = (proc.stderr or proc.stdout or "").strip()[-400:]
                return False, err_msg

            seg_ok, last_err = _try_cut_source(src_p, st, dur)
            if not seg_ok and not seg.get("is_trailer") and not clip_rules:
                # Corrupt/incomplete raw file fallback: swap with another valid segment so 1 broken file never kills a 60+ shot render
                seen_fb = {str(src_p)}
                fb_cands = []
                for alt in segments:
                    if alt.get("is_trailer"):
                        continue
                    alt_p = Path(str(alt.get("abs_path") or ""))
                    if str(alt_p) not in seen_fb and alt_p.exists():
                        seen_fb.add(str(alt_p))
                        fb_cands.append((alt_p, float(alt.get("start") or 0.0)))
                    if len(fb_cands) >= 4:
                        break
                for fb_p, fb_st in fb_cands:
                    ok_fb, _ = _try_cut_source(fb_p, fb_st, dur)
                    if ok_fb:
                        print(f"[LongForm WARN] Shot seg_{idx:04d} ({src_p.name}) lỗi file gốc -> tự thay bằng {fb_p.name}")
                        seg_ok = True
                        break
            if not seg_ok:
                raise RuntimeError(f"Cắt shot seg_{idx:04d} ({src_p.name}) thất bại: {last_err}")
            clip_privacy = trailer_privacy if seg.get("is_trailer") and trailer_privacy is not None else face_privacy_cfg
            privacy_root = trailer_project_root if seg.get("is_trailer") and trailer_project_root else project_root
            _fbc_set = (
                {
                    str(x).strip().lower()
                    for x in (clip_privacy.get("force_blur_clips") or [])
                    if str(x).strip()
                }
                if isinstance(clip_privacy, dict)
                else set()
            )
            _fb_ranges = (
                (clip_privacy.get("force_blur_ranges") or [])
                if isinstance(clip_privacy, dict)
                else []
            )
            _seg_force_blur = bool(src_p.name.strip().lower() in _fbc_set)
            if not _seg_force_blur and _fb_ranges:
                for rng in _fb_ranges:
                    if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                        try:
                            rs, re_ = float(rng[0]), float(rng[1])
                            ov_len = min(seg_tl_en, re_) - max(seg_tl_st, rs)
                            if ov_len > 0 and ov_len >= min(0.5, dur * 0.3):
                                _seg_force_blur = True
                                break
                        except Exception:
                            pass
            if isinstance(clip_privacy, dict) and (
                clip_privacy.get("enabled")
                or clip_privacy.get("plate_blur_enabled")
                or _seg_force_blur
            ):
                skip_seg_privacy = False
                if not _seg_force_blur:
                    ex_ranges = clip_privacy.get("exclude_timeline_ranges") or []
                    for rng in ex_ranges:
                        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                            try:
                                rs, re_ = float(rng[0]), float(rng[1])
                                ov_len = min(seg_tl_en, re_) - max(seg_tl_st, rs)
                                if ov_len > 0 and ov_len >= (dur * 0.45):
                                    skip_seg_privacy = True
                                    break
                            except Exception:
                                pass
                if not skip_seg_privacy:
                    import face_privacy as _fp

                    seg_fp_cfg = (
                        {**clip_privacy, "force_blur_all": True}
                        if _seg_force_blur
                        else dict(clip_privacy)
                    )
                    if seg_active_roi is not None:
                        seg_fp_cfg["active_roi_norm"] = seg_active_roi
                    seg_priv_stats: dict[str, Any] = {}
                    _fp.apply_face_privacy_to_clip(
                        seg_out,
                        privacy_root or PROJECT_ROOT,
                        override_cfg=seg_fp_cfg,
                        ffmpeg_bin=ffmpeg_bin,
                        stats_out=seg_priv_stats,
                    )
                    if seg_priv_stats:
                        seg_priv_stats["clip_id"] = f"seg_{idx:04d}:{src_p.name}"
                        seg_priv_stats["timeline_start"] = round(float(seg_tl_st), 2)
                        if seg_cache_dir is not None:
                            try:
                                seg_priv_meta_p.write_text(json.dumps(seg_priv_stats, ensure_ascii=False), encoding="utf-8")
                            except Exception:
                                pass
                        with prog_lock:
                            privacy_segments_telemetry.append(seg_priv_stats)
                    if idx % 10 == 0:
                        import gc as _gc
                        _gc.collect()
            if seg_out != seg_final:
                if cancel_event is not None and cancel_event.is_set():
                    seg_out.unlink(missing_ok=True)
                    raise RuntimeError("PIPELINE_CANCELLED")
                _safe_replace(str(seg_out), str(seg_final))
            if progress_cb:
                with prog_lock:
                    done_count += 1
                    progress_cb(done_count, total_segs)
            return idx, seg_final

        _patch_set = (
            {int(i) for i in patch_segment_indices if 1 <= int(i) <= total_segs}
            if patch_segment_indices
            else set()
        )
        if reuse_base_video_path is not None and Path(reuse_base_video_path).exists() and Path(reuse_base_video_path).stat().st_size > 8192 and _patch_set:
            import gc as _gc_pre
            _gc_pre.collect()
            merged_video = tmp_path / "merged_raw.mkv"
            rb_path = Path(reuse_base_video_path)
            max_workers = 1
            report_resources("FFmpeg · vá cảnh chọn lọc", vcodec_seg, max_workers)
            # 1) Cut & privacy-process ONLY the patched segments
            for idx in sorted(_patch_set):
                s_idx, s_path = _cut_one_seg(idx, segments[idx - 1])
                seg_results[s_idx] = s_path
            # 2) Build alternating ordered runs: untouched slices from reuse_base_video_path + patched segs
            ordered_files: list[Path] = []
            color_tags_sl = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
            rb_has_audio = bool(keep_clip_audio and _has_audio_stream(ffprobe_bin, rb_path))
            cursor_i = 1
            while cursor_i <= total_segs:
                if cursor_i in _patch_set:
                    ordered_files.append(seg_results[cursor_i])
                    cursor_i += 1
                    continue
                run_start = cursor_i
                while cursor_i <= total_segs and cursor_i not in _patch_set:
                    cursor_i += 1
                run_end = cursor_i - 1
                s_tl_start = max(0.0, float(segments[run_start - 1].get("timeline_start") or 0.0))
                s_tl_end = float(segments[run_end - 1].get("timeline_end") or s_tl_start)
                s_dur = max(0.05, round((s_tl_end - s_tl_start) * 30.0) / 30.0)
                slice_p = tmp_path / f"slice_{run_start:04d}_{run_end:04d}.mkv"
                sl_attempts = [(vcodec_seg, list(vargs_seg))]
                if vcodec_seg == "h264_nvenc":
                    sl_attempts.append(("libx264", ["-preset", cpu_preset_seg, "-crf", cpu_crf_seg]))
                sl_ok = False
                sl_err = ""
                for sl_vc, sl_va in sl_attempts:
                    slice_p.unlink(missing_ok=True)
                    sl_cmd = [
                        ffmpeg_bin, "-y", "-ss", f"{s_tl_start:.4f}", "-i", str(rb_path),
                    ]
                    if keep_clip_audio and not rb_has_audio:
                        sl_cmd.extend(["-f", "lavfi", "-t", f"{s_dur:.4f}", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v:0", "-map", "1:a:0"])
                    sl_cmd.extend([
                        "-vf", "fps=30,setsar=1,format=yuv420p", "-fps_mode", "cfr",
                        *thread_args, "-c:v", sl_vc, *sl_va, "-pix_fmt", "yuv420p", *color_tags_sl,
                    ])
                    if keep_clip_audio:
                        sl_cmd.extend(["-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", "-t", f"{s_dur:.4f}"])
                    else:
                        sl_cmd.extend(["-an", "-t", f"{s_dur:.4f}"])
                    sl_cmd.append(str(slice_p))
                    sl_proc = _run_cancellable_subprocess(sl_cmd, cancel_event=cancel_event, timeout=240)
                    if sl_proc.returncode == 0 and slice_p.exists() and slice_p.stat().st_size > 1024:
                        sl_ok = True
                        break
                    sl_err = (sl_proc.stderr or sl_proc.stdout or "")[-300:]
                if not sl_ok:
                    raise RuntimeError(f"Cắt lát giữ nguyên base_video ({run_start}..{run_end}) thất bại: {sl_err}")
                ordered_files.append(slice_p)

            concat_list = tmp_path / "concat.txt"
            concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in ordered_files), encoding="utf-8")
            c_proc = _run_cancellable_subprocess(
                [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_video)],
                cancel_event=cancel_event,
                timeout=240,
            )
            if c_proc.returncode != 0:
                raise RuntimeError(f"Ghép concat surgical splice lỗi: {(c_proc.stderr or '')[-300:]}")
            _voice_probe_d = (
                float(probe_duration(ffprobe_bin, voice_wav) or 0.0)
                if (voice_wav and voice_wav.exists())
                else 0.0
            )
            concat_audit = _audit_av_sync(
                ffprobe_bin,
                merged_video,
                expected_dur=float(plan.get("target_duration_sec") or 0.0),
                expect_audio=bool(keep_clip_audio),
                voice_dur=_voice_probe_d,
            )
            print(
                f"[Auto-Audit Surgical Splice] patched={len(_patch_set)} ok={concat_audit['ok']} "
                f"v={concat_audit['video_dur']}s a={concat_audit['audio_dur']}s exp={concat_audit['expected_dur']}s "
                f"av_drift={concat_audit['av_drift_sec']}s"
            )
            if concat_audit["av_drift_sec"] > 2.0:
                raise RuntimeError(
                    f"Auto-Audit phát hiện lệch A/V sau surgical splice: "
                    f"video={concat_audit['video_dur']}s, audio={concat_audit['audio_dur']}s"
                )
            if save_base_video_path is not None:
                try:
                    _sb_p = Path(save_base_video_path)
                    _sb_p.parent.mkdir(parents=True, exist_ok=True)
                    if _sb_p.suffix.lower() == ".mp4" and keep_clip_audio:
                        _run_cancellable_subprocess(
                            [ffmpeg_bin, "-y", "-i", str(merged_video), "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-b:a", "192k", str(_sb_p)],
                            cancel_event=cancel_event,
                            timeout=240,
                        )
                    if not _sb_p.exists() or _sb_p.stat().st_size <= 8192:
                        shutil.copy2(merged_video, _sb_p)
                except Exception:
                    pass
        elif reuse_base_video_path is not None and Path(reuse_base_video_path).exists() and Path(reuse_base_video_path).stat().st_size > 8192:
            _rb_ext = Path(reuse_base_video_path).suffix or ".mp4"
            merged_video = tmp_path / f"merged_raw{_rb_ext}"
            shutil.copy2(Path(reuse_base_video_path), merged_video)
        else:
            import gc as _gc_pre
            _gc_pre.collect()
            merged_video = tmp_path / "merged_raw.mkv"
            # Run segment workers sequentially (1 worker) whenever face/plate privacy or 4K is active
            # to prevent shared ONNX/CV2 engine races, 4 GB VRAM deadlocks, and WinError 32 file locks.
            _seg_privacy_active = (
                (isinstance(face_privacy_cfg, dict) and bool(
                    face_privacy_cfg.get("enabled")
                    or face_privacy_cfg.get("plate_blur_enabled")
                    or (face_privacy_cfg.get("force_blur_clips") or [])
                    or (face_privacy_cfg.get("force_blur_ranges") or [])
                ))
                or (isinstance(trailer_privacy, dict) and bool(
                    trailer_privacy.get("enabled")
                    or trailer_privacy.get("plate_blur_enabled")
                    or trailer_privacy.get("force_blur_all")
                ))
            )
            worker_cap = (
                1
                if (_seg_privacy_active or max(target_w, target_h) >= 3000)
                else int(rg_limits.get("ffmpeg_workers") or 2)
            )
            max_workers = min(worker_cap, max(1, total_segs))
            report_resources("FFmpeg · xử lý đoạn video", vcodec_seg, max_workers)
            try:
                with _cf.ThreadPoolExecutor(max_workers=max_workers) as pool:
                    futs = [pool.submit(_cut_one_seg, idx, seg) for idx, seg in enumerate(segments, start=1)]
                    try:
                        for fut in _cf.as_completed(futs):
                            s_idx, s_path = fut.result()
                            seg_results[s_idx] = s_path
                    except Exception:
                        for f in futs:
                            f.cancel()
                        raise
            except Exception:
                # Cleanup ONLY after ThreadPoolExecutor.__exit__ finishes waiting for all workers
                # so open Windows handles on *.part.mkv never raise WinError 32 and mask the real error.
                if seg_cache_dir is not None:
                    for pf in seg_cache_dir.glob("*.part.mkv"):
                        try:
                            pf.unlink(missing_ok=True)
                        except OSError:
                            pass
                raise
            seg_files = [seg_results[i] for i in range(1, total_segs + 1)]

            concat_list = tmp_path / "concat.txt"
            concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_files), encoding="utf-8")
            c_proc = _run_cancellable_subprocess(
                [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_video)],
                cancel_event=cancel_event,
                timeout=240,
            )
            if c_proc.returncode != 0:
                raise RuntimeError(f"Ghép concat video lỗi: {(c_proc.stderr or '')[-300:]}")
            _voice_probe_d = (
                float(probe_duration(ffprobe_bin, voice_wav) or 0.0)
                if (voice_wav and voice_wav.exists())
                else 0.0
            )
            concat_audit = _audit_av_sync(
                ffprobe_bin,
                merged_video,
                expected_dur=float(plan.get("target_duration_sec") or 0.0),
                expect_audio=bool(keep_clip_audio),
                voice_dur=_voice_probe_d,
            )
            print(
                f"[Auto-Audit Concat] ok={concat_audit['ok']} v={concat_audit['video_dur']}s "
                f"a={concat_audit['audio_dur']}s exp={concat_audit['expected_dur']}s "
                f"av_drift={concat_audit['av_drift_sec']}s tl_drift={concat_audit['tl_drift_sec']}s"
            )
            if concat_audit["av_drift_sec"] > 2.0:
                raise RuntimeError(
                    f"Auto-Audit phát hiện lệch A/V nghiêm trọng sau concat: "
                    f"video={concat_audit['video_dur']}s, audio={concat_audit['audio_dur']}s"
                )
            if save_base_video_path is not None:
                try:
                    _sb_p = Path(save_base_video_path)
                    _sb_p.parent.mkdir(parents=True, exist_ok=True)
                    if _sb_p.suffix.lower() == ".mp4" and keep_clip_audio:
                        _run_cancellable_subprocess(
                            [ffmpeg_bin, "-y", "-i", str(merged_video), "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-b:a", "192k", str(_sb_p)],
                            cancel_event=cancel_event,
                            timeout=240,
                        )
                    if not _sb_p.exists() or _sb_p.stat().st_size <= 8192:
                        shutil.copy2(merged_video, _sb_p)
                except Exception:
                    pass

        valid_overlays = [
            ov for ov in (overlays or [])
            if isinstance(ov, dict) and ov.get("path") and Path(ov["path"]).exists()
        ]
        has_remotion_spk_badges = (
            any("speaker_badge_a" in str(ov.get("path") or "") for ov in valid_overlays)
            and any("speaker_badge_b" in str(ov.get("path") or "") for ov in valid_overlays)
        )
        fb_spk_badges: list[tuple[Path, list[list[float]], bool]] = []
        if (str(speaker_badge_style or "").strip().lower() not in (*TURN_BASED_SPEAKER_BADGE_STYLES, "off")
                and not has_remotion_spk_badges and isinstance(cues_dict.get("speaker_windows"), list)):
            _total_dur_spk = float(plan.get("target_duration_sec") or 300.0)
            _wins_a_fb = _merge_speaker_slot_windows(cues_dict.get("speaker_windows"), 0, _total_dur_spk)
            _wins_b_fb = _merge_speaker_slot_windows(cues_dict.get("speaker_windows"), 1, _total_dur_spk)
            if _wins_a_fb and _wins_b_fb:
                _, _, _col_a_fb, _col_b_fb = _resolve_speaker_b_palette(
                    subtitle_style, accent_color, secondary_accent_color
                )
                _cast_d = cues_dict.get("dialogue_cast") if isinstance(cues_dict.get("dialogue_cast"), dict) else {}
                _na_fb = str((_cast_d.get("A") or {}).get("name") or "Dẫn A").strip()[:14] or "Dẫn A"
                _nb_fb = str((_cast_d.get("B") or {}).get("name") or "Dẫn B").strip()[:14] or "Dẫn B"
                _sc_spk = max(0.32, min(2.0, float(max(target_w, target_h)) / 1920.0))
                _max_spk_w = max(110, int(target_w * 0.28))
                _pa = _render_speaker_badge_png(
                    tmp_path / "spk_badge_a.png",
                    name=_na_fb,
                    badge_color=_col_a_fb,
                    scale=_sc_spk,
                    max_width=_max_spk_w,
                    align_right=False,
                )
                _pb = _render_speaker_badge_png(
                    tmp_path / "spk_badge_b.png",
                    name=_nb_fb,
                    badge_color=_col_b_fb,
                    scale=_sc_spk,
                    max_width=_max_spk_w,
                    align_right=True,
                )
                if _pa is not None and _pa.exists() and _pb is not None and _pb.exists():
                    fb_spk_badges = [(_pa, _wins_a_fb, False), (_pb, _wins_b_fb, True)]

        has_any_speaker_badge = bool(has_remotion_spk_badges or fb_spk_badges)
        compact_speaker_tags = speaker_badge_style in TURN_BASED_SPEAKER_BADGE_STYLES
        has_guest_turn = any(row[2] in (2, 3) for row in cues_dict.get("speaker_windows") or [])
        has_turn_stickers = all(
            any(Path(ov["path"]).stem.startswith(f"speaker_turn_{slot}_") for ov in valid_overlays)
            for slot in (0, 1)
        )
        has_remotion_ch_cards = any("chapter_" in str(ov.get("path") or "") for ov in valid_overlays)

        # Single final master pass: Remotion transparent overlays + ASS subs + sidechain ducked audio
        ass_file = tmp_path / "subs.ass"
        has_ass = False
        if srt_path and srt_path.exists():
            _typo_mute_wins = [
                (float(ov.get("start_sec") or 0.0), float(ov.get("start_sec") or 0.0) + float(ov.get("duration_sec") or 0.0))
                for ov in valid_overlays
                if any(k in str(ov.get("path") or "") for k in FULLSCREEN_AE_MUTE_PREFIXES)
                and float(ov.get("duration_sec") or 0.0) > 0.1
            ]
            srt_to_ass_file(
                srt_path,
                ass_file,
                width=target_w,
                height=target_h,
                font_name=font_name,
                subtitle_style=subtitle_style,
                accent_color=accent_color,
                secondary_accent_color=secondary_accent_color,
                subtitle_lang=subtitle_lang,
                speaker_windows=cues_dict.get("speaker_windows"),
                dialogue_cast=cues_dict.get("dialogue_cast"),
                caption_sentences=cues_dict.get("caption_sentences"),
                show_inline_speaker_tag=has_guest_turn or not (
                    has_turn_stickers if compact_speaker_tags else has_any_speaker_badge
                ),
                compact_speaker_tags=compact_speaker_tags,
                cache_dir=(Path(project_root) / "04_workspace" if project_root else None),
                mute_windows=_typo_mute_wins or None,
            )
            has_ass = True

        # Pack up to 36 overlays into a single master pass to avoid multi-pass 4K re-encoding & temp disk bloat
        OV_BATCH = 36
        ov_chunks = [valid_overlays[i : i + OV_BATCH] for i in range(0, len(valid_overlays), OV_BATCH)] or [[]]
        cur_video_in = merged_video

        for c_i, chunk_ovs in enumerate(ov_chunks):
            is_last_pass = (c_i == len(ov_chunks) - 1)
            pass_out = output_mp4 if is_last_pass else (tmp_path / f"ov_pass_{c_i:02d}.mkv")

            comp_cmd = [ffmpeg_bin, "-y", "-nostats", "-i", str(cur_video_in)]
            next_idx = 1
            total_dur_ov = float(plan.get("target_duration_sec") or 300.0)
            ov_inputs: list[tuple[int, float, float, list[Any] | None]] = []
            for ov in chunk_ovs:
                st_sec = max(0.0, float(ov.get("start_sec") or 0.0))
                dur_ov = float(ov.get("duration_sec") or 0.0)
                loop_ws = ov.get("loop_windows") if isinstance(ov.get("loop_windows"), list) and ov.get("loop_windows") else None
                if loop_ws is not None:
                    comp_cmd.extend(["-stream_loop", "-1", "-t", f"{total_dur_ov + 0.5:.2f}", "-c:v", "libvpx-vp9", "-i", str(ov["path"])])
                else:
                    comp_cmd.extend(["-c:v", "libvpx-vp9", "-i", str(ov["path"])])
                ov_inputs.append((next_idx, st_sec, dur_ov, loop_ws))
                next_idx += 1

            filter_parts: list[str] = []
            cur_v = "0:v"
            if is_last_pass:
                for mask_index, region in enumerate(plan.get("privacy_regions") or []):
                    if region.get("aspect_ratio") != plan.get("aspect_ratio"):
                        continue
                    x = math.floor(float(region["left"]) * target_w)
                    y = math.floor(float(region["top"]) * target_h)
                    w = math.ceil(float(region["right"]) * target_w) - x
                    h = math.ceil(float(region["bottom"]) * target_h) - y
                    start, end = float(region["start_sec"]), float(region["end_sec"])
                    out_label = f"vprivacy{mask_index}"
                    filter_parts.append(
                        f"[{cur_v}]drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill:"
                        f"enable='gte(t,{start:.6f})*lt(t,{end:.6f})'[{out_label}]"
                    )
                    cur_v = out_label
            if is_last_pass and (not bool(disable_vibe_filter)):
                overlay_path, overlay_opacity = _resolve_vibe_overlay_asset(content_vibe)
                if overlay_path is not None:
                    comp_cmd.extend(["-loop", "1", "-t", f"{total_dur_ov + 0.5:.2f}", "-i", str(overlay_path)])
                    texture_index = next_idx
                    next_idx += 1
                    filter_parts.append(
                        f"[{texture_index}:v]scale={target_w}:{target_h}:flags=bilinear,setsar=1,"
                        f"format=yuva420p,colorchannelmixer=aa={overlay_opacity:.2f}[vtexov]"
                    )
                    filter_parts.append(f"[{cur_v}][vtexov]overlay=0:0:shortest=1[vbaseov]")
                    cur_v = "vbaseov"
            if is_last_pass and (not is_super_draft) and dramatic_bw_wins:
                _bw_expr = "+".join(f"between(t,{max(0.0, s):.2f},{max(0.05, e):.2f})" for s, e in dramatic_bw_wins[:4])
                filter_parts.append(f"[{cur_v}]hue=s=0:enable='{_bw_expr}'[vdbw]")
                cur_v = "vdbw"

            if is_last_pass and (not is_super_draft) and soft_bw_wins:
                _sbw_expr = "+".join(f"between(t,{max(0.0, s):.2f},{max(0.05, e):.2f})" for s, e in soft_bw_wins[:4])
                filter_parts.append(f"[{cur_v}]hue=s=0.22:enable='{_sbw_expr}'[vsbw]")
                cur_v = "vsbw"

            if is_last_pass and (not is_super_draft) and flash_impact_wins:
                _fl_expr = "+".join(f"between(t,{max(0.0, s):.2f},{max(0.05, e):.2f})" for s, e in flash_impact_wins[:5])
                filter_parts.append(f"[{cur_v}]eq=brightness=0.28:enable='{_fl_expr}'[vflh]")
                cur_v = "vflh"

            if is_last_pass and (not is_super_draft) and rgb_glitch_wins:
                _rg_expr = "+".join(f"between(t,{max(0.0, s):.2f},{max(0.05, e):.2f})" for s, e in rgb_glitch_wins[:4])
                filter_parts.append(f"[{cur_v}]rgbashift=rh=-8:bh=8:gv=2:enable='{_rg_expr}'[vrgbg]")
                cur_v = "vrgbg"

            if is_last_pass and target_w > target_h and bool(_sr_bible_master.get("cinema_bars")):
                _bar_h = max(24, int(round(target_h * 0.06)))
                filter_parts.append(
                    f"[{cur_v}]drawbox=x=0:y=0:w=iw:h={_bar_h}:color=black:t=fill,"
                    f"drawbox=x=0:y=ih-{_bar_h}:w=iw:h={_bar_h}:color=black:t=fill[vcbar]"
                )
                cur_v = "vcbar"

            if is_last_pass and has_ass:
                ass_esc = ass_file.as_posix().replace(":", "\\:")
                filter_parts.append(f"[{cur_v}]ass='{ass_esc}'[vsub]")
                cur_v = "vsub"

            if is_last_pass and (not is_super_draft) and bool(cues_dict.get("enable_channel_hud")):
                hud_font = next(
                    (
                        fp
                        for fp in (
                            PROJECT_ROOT / "assets" / "fonts" / "BeVietnamPro-Black.ttf",
                            PROJECT_ROOT / "assets" / "fonts" / "Oswald-Bold.ttf",
                        )
                        if fp.exists()
                    ),
                    None,
                )
                if hud_font is not None:
                    sc = max(1.0, min(2.2, float(max(target_w, target_h)) / 1920.0))
                    _raw_hud_lbl = str(_ch_dir_master.get("hud_tag") or _sr_bible_master.get("default_hud_tag") or "").strip()
                    hud_lbl = re.sub(r"[\'\"`:\\%,\[\];]+", " ", _raw_hud_lbl)
                    hud_lbl = re.sub(r"\s+", " ", hud_lbl).strip().upper()[:24]
                    if hud_lbl:
                        _is_rec_hud = bool(vp_prof.get("rec_hud")) or str(content_vibe) in ("detective_mystery", "field_report", "movie_recap")
                        hx = int(round(30 * sc))
                        _cin_off = int(round(target_h * 0.06)) if (target_w > target_h and bool(_sr_bible_master.get("cinema_bars"))) else 0
                        hy = int(round((84 if target_h > target_w else 26) * sc)) + _cin_off
                        hw = int(round(max(148, min(320, 48 + len(hud_lbl) * 11.5)) * sc))
                        hh = int(round(36 * sc))
                        dot_sz = int(round(10 * sc))
                        fs_hud = int(round(17 * sc))
                        _ov_hud = plan.get("overview_window")
                        _hud_gate = ""
                        if isinstance(_ov_hud, (list, tuple)) and len(_ov_hud) == 2 and float(_ov_hud[1]) > 0.2:
                            _hud_gate = f":enable='gte(t,{float(_ov_hud[1]):.2f})'"
                        font_esc = hud_font.resolve().as_posix().replace(":", "\\:")
                        _accent_hex = str(accent_color or "#F59E0B").strip()
                        if not re.fullmatch(r"#[0-9a-fA-F]{6}", _accent_hex):
                            _accent_hex = "#F59E0B"
                        _dot_enable = (
                            f"lt(mod(t,1.2),0.75)*gte(t,{float(_ov_hud[1]):.2f})"
                            if _hud_gate
                            else "lt(mod(t,1.2),0.75)"
                        )
                        _dot_filter = (
                            f"drawbox=x={hx + int(round(12 * sc))}:y={hy + (hh - dot_sz) // 2}:w={dot_sz}:h={dot_sz}:color=#EF4444@0.95:t=fill:enable='{_dot_enable}'"
                            if _is_rec_hud
                            else f"drawbox=x={hx}:y={hy}:w={max(4, int(round(5 * sc)))}:h={hh}:color={_accent_hex}@0.95:t=fill{_hud_gate}"
                        )
                        _tx_off = int(round(30 * sc)) if _is_rec_hud else int(round(16 * sc))
                        filter_parts.append(
                            f"[{cur_v}]drawbox=x={hx}:y={hy}:w={hw}:h={hh}:color=black@0.48:t=fill{_hud_gate},"
                            f"{_dot_filter},"
                            f"drawtext=fontfile='{font_esc}':text='{hud_lbl}':fontcolor=white@0.95:fontsize={fs_hud}:x={hx + _tx_off}:y={hy + (hh - fs_hud) // 2}{_hud_gate}[vhud]"
                        )
                        cur_v = "vhud"

            ov_win = plan.get("overview_window")
            tr_win = plan.get("trailer_window")
            ending = plan.get("series_ending") or {}
            ending_label = str(ending.get("closing_label") or "")
            if not tr_win and ending_label:
                ending_end = float((plan.get("main_window") or [0, 0])[1])
                tr_win = [max(0.0, ending_end - 2.0), ending_end]
            if is_last_pass and (ov_win or tr_win):
                sc_b = max(0.28, min(2.2, float(max(target_w, target_h)) / 1920.0))
                bx = max(12, int(round(32 * sc_b)))
                by = max(14, int(round((130 if target_h > target_w else 32) * sc_b)))
                max_bw = max(200, target_w - bx * 2)
                if isinstance(ov_win, (list, tuple)) and len(ov_win) == 2 and float(ov_win[1]) > float(ov_win[0]):
                    ov_st, ov_en = float(ov_win[0]), float(ov_win[1])
                    has_remotion_ov_hook = any("ov_hook_overlay" in str(ov.get("path") or "") for ov in valid_overlays)
                    hh_txt = str(hook_headline or "").strip()
                    if hh_txt and not has_remotion_ov_hook:
                        hh_end = max(ov_st + 0.8, ov_en - 0.05)
                        hh_y = int(round(target_h * (0.13 if target_h > target_w else 0.11)))
                        hh_png = _render_boxless_hook_png(
                            tmp_path / "hook_boxless_title.png",
                            title=hh_txt,
                            accent_color=accent_color,
                            content_vibe=content_vibe,
                            scale=sc_b,
                            max_width=max(240, int(target_w * 0.86)),
                        )
                        if hh_png is not None and hh_png.exists():
                            comp_cmd.extend(["-i", str(hh_png)])
                            hh_idx = next_idx
                            next_idx += 1
                            filter_parts.append(f"[{hh_idx}:v]format=yuva420p[b_hh]")
                            hh_st = ov_st + 0.08
                            hh_slide_y = (
                                f"if(lt(t-{hh_st:.2f},0.28),"
                                f"{hh_y}+28*(1-(t-{hh_st:.2f})/0.28)*(1-(t-{hh_st:.2f})/0.28),"
                                f"{hh_y})"
                            )
                            filter_parts.append(
                                f"[{cur_v}][b_hh]overlay=x=(W-w)/2:y='{hh_slide_y}':enable='between(t,{hh_st:.2f},{hh_end:.2f})'[vhookbanner]"
                            )
                            cur_v = "vhookbanner"
                if isinstance(tr_win, (list, tuple)) and len(tr_win) == 2 and float(tr_win[1]) > float(tr_win[0]):
                    tr_st, tr_en = float(tr_win[0]), float(tr_win[1])
                    tr_lbl = str(ending_label or plan.get("trailer_label") or "TẬP TIẾP THEO").strip().upper()
                    if tr_lbl == "TAP TIEP THEO":
                        tr_lbl = "TẬP TIẾP THEO"
                    tr_tit = str(plan.get("trailer_title") or "").strip() if not ending_label else ""
                    if tr_tit and (tr_tit.lower() in tr_lbl.lower() or tr_lbl.lower() in tr_tit.lower()):
                        tr_tit = ""
                    tr_png = _render_vibe_badge_png(
                        tmp_path / "tr_badge.png",
                        title=f"🎬 {tr_lbl}",
                        subtitle=tr_tit,
                        accent_color=accent_color,
                        content_vibe=content_vibe,
                        scale=sc_b,
                        max_width=max_bw,
                    )
                    if tr_png is not None and tr_png.exists():
                        comp_cmd.extend(["-i", str(tr_png)])
                        tr_b_idx = next_idx
                        next_idx += 1
                        filter_parts.append(f"[{tr_b_idx}:v]format=yuva420p[b_tr]")
                        badge_st = max(tr_st, tr_en - 2.0)
                        badge_y = f"{by}+24*max(0,1-(t-{badge_st:.2f})/0.25)"
                        filter_parts.append(
                            f"[{cur_v}][b_tr]overlay=x={bx}:y='{badge_y}':enable='between(t,{badge_st:.2f},{tr_en:.2f})'[vtrbadge]"
                        )
                        cur_v = "vtrbadge"

            if is_last_pass and str(series_badge or "").strip():
                sc_sb = max(0.28, min(2.0, float(max(target_w, target_h)) / 1920.0))
                sb_x = max(12, int(round(28 * sc_sb)))
                sb_y = max(14, int(round((72 if target_h > target_w else 24) * sc_sb)))
                sb_png = _render_minimal_series_pill_png(
                    tmp_path / "series_badge.png",
                    label=str(series_badge).strip().upper(),
                    accent_color=accent_color,
                    scale=sc_sb,
                    max_width=max(180, int(target_w * 0.52)),
                )
                if sb_png is not None and sb_png.exists():
                    comp_cmd.extend(["-i", str(sb_png)])
                    sb_idx = next_idx
                    next_idx += 1
                    ov_end_t = (
                        float(ov_win[1])
                        if (isinstance(ov_win, (list, tuple)) and len(ov_win) == 2 and float(ov_win[1]) > float(ov_win[0]))
                        else 0.0
                    )
                    sb_start = round(max(0.4, ov_end_t + 0.35), 2)
                    sb_end = min(float(plan.get("target_duration_sec") or 300.0), sb_start + 10.0)
                    if sb_end > sb_start + 0.5:
                        filter_parts.append(f"[{sb_idx}:v]format=yuva420p[b_ser]")
                        filter_parts.append(
                            f"[{cur_v}][b_ser]overlay=x=W-w-{sb_x}:y={sb_y}:enable='between(t,{sb_start:.2f},{sb_end:.2f})'[vserbadge]"
                        )
                        cur_v = "vserbadge"

            if is_last_pass and fb_spk_badges:
                _sc_fb = max(0.32, min(2.0, float(max(target_w, target_h)) / 1920.0))
                _amp_fb = max(2, int(round(5 * _sc_fb)))
                _is_port = target_h > target_w
                _spk_x_l = max(14, int(round(target_w * (0.055 if _is_port else 0.035))))
                _spk_x_r_pad = max(14, int(round(target_w * (0.18 if _is_port else 0.035))))
                _spk_base_y = int(round(target_h * (0.715 if _is_port else 0.77)))
                for _sbi, (_sbp, _sb_wins, _sb_right) in enumerate(fb_spk_badges):
                    comp_cmd.extend(["-i", str(_sbp)])
                    _sb_in = next_idx
                    next_idx += 1
                    _sb_lbl = f"spkb{_sbi}"
                    _sb_out = f"vspkb{_sbi}"
                    filter_parts.append(f"[{_sb_in}:v]format=yuva420p[{_sb_lbl}]")
                    _bet_fb = "+".join(f"between(t,{float(w[0]):.2f},{float(w[1]):.2f})" for w in _sb_wins)
                    _x_fb = f"W-w-{_spk_x_r_pad}" if _sb_right else str(_spk_x_l)
                    filter_parts.append(
                        f"[{cur_v}][{_sb_lbl}]overlay=x={_x_fb}:y='{_spk_base_y}+round({_amp_fb}*sin(2*PI*t/1.15))':enable='{_bet_fb}'[{_sb_out}]"
                    )
                    cur_v = _sb_out

            if is_last_pass and (not has_remotion_ch_cards) and isinstance(plan.get("chapters"), list):
                _sc_ch = max(0.32, min(2.0, float(max(target_w, target_h)) / 1920.0))
                _ch_x = max(14, int(round(32 * _sc_ch)))
                _ch_y = max(16, int(round((125 if target_h > target_w else 32) * _sc_ch)))
                _total_d_ch = float(plan.get("target_duration_sec") or 300.0)
                _main_st_fb = float((plan.get("main_window") or [0.0])[0] or 0.0)
                _has_intro_fb = any(isinstance(ov, dict) and ov.get("kind") == "intro" for ov in (overlays or []))
                _intro_end_fb = (round(_main_st_fb + 0.2, 2) + 4.5) if _has_intro_fb else _main_st_fb
                for _chi, _ch_item in enumerate(plan["chapters"][:12]):
                    if not isinstance(_ch_item, dict):
                        continue
                    _c_num = int(_ch_item.get("index") or _ch_item.get("chapter_index") or (_chi + 1))
                    _ch_st_t = float(_ch_item.get("start_sec") or 0.0)
                    _place_ch_t = (
                        round(max(_intro_end_fb + 0.5, _ch_st_t + 0.4), 2)
                        if _c_num == 1
                        else round(_ch_st_t + 0.3, 2)
                    )
                    if _place_ch_t >= _total_d_ch - 8.5:
                        continue
                    _ch_sub_txt = str(_ch_item.get("chapter_title") or _ch_item.get("title") or "").strip()
                    _ch_png = _render_vibe_badge_png(
                        tmp_path / f"ch_fb_{_c_num:02d}.png",
                        title=f"CHƯƠNG {_c_num:02d}",
                        subtitle=_ch_sub_txt,
                        accent_color=accent_color,
                        content_vibe=content_vibe,
                        scale=_sc_ch,
                        max_width=max(200, int(target_w * 0.62)),
                    )
                    if _ch_png is not None and _ch_png.exists():
                        comp_cmd.extend(["-i", str(_ch_png)])
                        _ch_in = next_idx
                        next_idx += 1
                        _ch_lbl = f"chfb{_chi}"
                        _ch_out = f"vchfb{_chi}"
                        filter_parts.append(f"[{_ch_in}:v]format=yuva420p[{_ch_lbl}]")
                        filter_parts.append(
                            f"[{cur_v}][{_ch_lbl}]overlay=x={_ch_x}:y={_ch_y}:enable='between(t,{_place_ch_t:.2f},{_place_ch_t + 3.5:.2f})'[{_ch_out}]"
                        )
                        cur_v = _ch_out

            for oi, (in_idx, st_sec, dur_ov, loop_ws) in enumerate(ov_inputs):
                ov_lbl = f"ov{oi}"
                out_lbl = f"vov{oi}"
                if loop_ws:
                    filter_parts.append(
                        f"[{in_idx}:v]scale={target_w}:{target_h}:flags=bilinear,format=yuva420p,setpts=PTS-STARTPTS[{ov_lbl}]"
                    )
                    bet_parts = [f"between(t,{float(w[0]):.2f},{float(w[1]):.2f})" for w in loop_ws if isinstance(w, (list, tuple)) and len(w) >= 2]
                    en_expr = f":enable='{'+'.join(bet_parts)}'" if bet_parts else ""
                else:
                    filter_parts.append(
                        f"[{in_idx}:v]scale={target_w}:{target_h}:flags=bilinear,format=yuva420p,setpts=PTS-STARTPTS+{st_sec:.3f}/TB[{ov_lbl}]"
                    )
                    en_expr = f":enable='between(t,{st_sec:.3f},{st_sec + dur_ov + 0.1:.3f})'" if dur_ov > 0.0 else ""
                filter_parts.append(f"[{cur_v}][{ov_lbl}]overlay=0:0:eof_action=pass:shortest=0{en_expr}[{out_lbl}]")
                cur_v = out_lbl

            v_map = f"[{cur_v}]" if cur_v != "0:v" else "0:v"

            if not is_last_pass:
                if filter_parts:
                    comp_cmd.extend(["-filter_complex", ";".join(filter_parts)])
                comp_cmd.extend(["-map", v_map])
                if keep_clip_audio:
                    comp_cmd.extend(["-map", "0:a?", "-c:a", "copy"])
                else:
                    comp_cmd.extend(["-an"])
                ov_tail_idx = len(comp_cmd)
                comp_cmd.extend(
                    [
                        *thread_args,
                        "-c:v", vcodec_seg, *vargs_seg,
                        "-pix_fmt", "yuv420p",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                        str(pass_out),
                    ]
                )
                report_resources("FFmpeg · ghép đồ họa", vcodec_seg)
                p_ov = _run_cancellable_subprocess(comp_cmd, cancel_event=cancel_event, timeout=1800)
                if p_ov.returncode != 0 and vcodec_seg == "h264_nvenc":
                    nv_err = "\n".join(
                        ln for ln in (p_ov.stderr or "").splitlines()
                        if any(k in ln.lower() for k in ("error", "failed", "cannot", "invalid", "no space", "nvenc", "cuda"))
                    )[-260:]
                    print(f"[LongForm WARN] Overlay pass NVENC lỗi, fallback libx264: {nv_err}")
                    comp_cmd_cpu = comp_cmd[:ov_tail_idx] + [
                        *thread_args,
                        "-c:v", "libx264", "-preset", "fast", "-crf", cpu_crf_seg,
                        "-pix_fmt", "yuv420p",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                        str(pass_out),
                    ]
                    report_resources("FFmpeg · ghép đồ họa", "libx264", fallback=True)
                    p_ov = _run_cancellable_subprocess(comp_cmd_cpu, cancel_event=cancel_event, timeout=1800)
                if p_ov.returncode != 0:
                    err_lines = [
                        ln.strip() for ln in (p_ov.stderr or "").splitlines()
                        if ln.strip() and not ln.strip().startswith("[libx264 @")
                    ]
                    err_summary = (" | ".join(err_lines[-8:]) if err_lines else (p_ov.stderr or ""))[-600:]
                    raise RuntimeError(f"FFmpeg overlay pass lỗi: {err_summary}")
                if cur_video_in != merged_video and cur_video_in.exists():
                    cur_video_in.unlink(missing_ok=True)
                elif cur_video_in == merged_video and merged_video.exists():
                    merged_video.unlink(missing_ok=True)
                cur_video_in = pass_out
                continue

            has_voice = bool(voice_wav and voice_wav.exists())
            has_bgm = bool(bgm_path and bgm_path.exists() and float(bgm_volume) > 0.001)
            voice_idx = None
            bgm_idx = None
            if has_voice:
                comp_cmd.extend(["-i", str(voice_wav)])
                voice_idx = next_idx
                next_idx += 1
            if has_bgm:
                comp_cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
                bgm_idx = next_idx
                next_idx += 1

            # Audio pipeline: raw_full (100% untouched original audio) or auto_duck + loudnorm voice + deep ducking for BGM
            has_clip_bed = False
            has_bgm_bed = False
            raw_full_clip = eff_clip_mode == "raw_full"
            # Keep uncompressed and ducked clips separate through the final sidechain.
            direct, duck = [], []
            _has_golden_raw = any(bool(s.get("force_raw_audio") or s.get("must_keep_golden")) for s in segments)
            if (clip_rules or _has_golden_raw) and keep_clip_audio:
                for shot in segments:
                    if shot.get("force_raw_audio") or shot.get("must_keep_golden"):
                        direct.append(f"between(t,{float(shot['timeline_start']):.6f},{float(shot['timeline_end']):.6f})")
                        continue
                    mode = clip_rules.get(str(shot["abs_path"]), {}).get("mode", "inherit")
                    mode = eff_clip_mode if mode == "inherit" else mode
                    if mode == "off":
                        continue
                    (duck if mode in ("auto_duck", "flexible") else direct).append(
                        f"between(t,{float(shot['timeline_start']):.6f},{float(shot['timeline_end']):.6f})")
                raw_full_clip = not duck
            mixed_bed = bool(direct and duck)
            vlog_music_mix = float(bgm_volume) == 0.32 and has_bgm
            voice_chain = "aresample=44100,aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=8,apad"
            if keep_clip_audio:
                if raw_full_clip:
                    filter_parts.append("[0:a]aresample=44100:async=1:first_pts=0,aformat=channel_layouts=stereo[clipa]")
                elif has_voice:
                    clip_bed_vol = "1.12" if ambient_swell else "1.02"
                    filter_parts.append(
                        f"[0:a]aresample=44100:async=1:first_pts=0,aformat=channel_layouts=stereo,"
                        f"acompressor=threshold=-24dB:ratio=3:attack=5:release=80:makeup=2,volume={clip_bed_vol}[clipa]"
                    )
                else:
                    clip_bed_vol = "1.00" if ambient_swell else "0.95"
                    filter_parts.append(
                        f"[0:a]aresample=44100:async=1:first_pts=0,aformat=channel_layouts=stereo,"
                        f"loudnorm=I=-16:TP=-1.5:LRA=11,volume={clip_bed_vol}[clipa]"
                    )
                if mixed_bed:
                    # Select direct samples only once, after processing the Auto-Duck branch.
                    selected = "+".join(direct)
                    processed = filter_parts.pop().replace("[0:a]", "[to_process]")
                    filter_parts.extend([
                        "[0:a]aresample=44100:async=1:first_pts=0,aformat=channel_layouts=stereo,asplit=2[to_process][dry]",
                        processed,
                        f"[dry]volume=0:enable='not({selected})'[plain]",
                    ])
                    if not has_voice:
                        filter_parts[-2] = processed.replace("[clipa]", "[processed]")
                        filter_parts.append(f"[processed]volume=0:enable='{selected}'[wet];[wet][plain]amix=inputs=2:normalize=0[clipa]")
                has_clip_bed = True
            if bgm_idx is not None:
                base_bgm_vol = min(float(bgm_volume), 0.24) if has_voice and not vlog_music_mix else float(bgm_volume)
                ov_bgm_win = plan.get("overview_window")
                is_flash_bgm = (
                    isinstance(ov_bgm_win, (list, tuple))
                    and len(ov_bgm_win) == 2
                    and float(ov_bgm_win[1]) > float(ov_bgm_win[0]) + 0.8
                    and str(plan.get("overview_mode") or "").strip().lower() == "flash_cut"
                )
                bgm_fade_in_d = 0.15 if is_flash_bgm else 1.5
                if is_flash_bgm:
                    ov_e_b = float(ov_bgm_win[1])
                    # Keep intro BGM tucked cleanly under voice when opening hook narration is present
                    intro_bgm_v = min(0.30, max(base_bgm_vol, 0.22)) if has_voice else min(0.62, max(0.46, base_bgm_vol * 2.8))
                    if bgm_drop_wins:
                        drop_cond = "+".join(f"between(t,{ds:.2f},{de:.2f})" for ds, de in bgm_drop_wins)
                        normal_expr = f"if({drop_cond},0.02,{base_bgm_vol:.3f})"
                    else:
                        normal_expr = f"{base_bgm_vol:.3f}"
                    ramp_expr = f"({intro_bgm_v:.3f}-({intro_bgm_v:.3f}-{base_bgm_vol:.3f})*((t-{ov_e_b:.2f})/0.45))"
                    bgm_vol_expr = (
                        f"volume='if(lt(t,{ov_e_b:.2f}),{intro_bgm_v:.3f},"
                        f"if(lt(t,{ov_e_b + 0.45:.2f}),{ramp_expr},{normal_expr}))':eval=frame"
                    )
                elif bgm_drop_wins:
                    drop_cond = "+".join(f"between(t,{ds:.2f},{de:.2f})" for ds, de in bgm_drop_wins)
                    bgm_vol_expr = f"volume='if({drop_cond},0.02,{base_bgm_vol:.3f})':eval=frame"
                else:
                    bgm_vol_expr = f"volume={base_bgm_vol:.3f}"
                bgm_fade_out_st = max(2.0, float(plan.get("target_duration_sec") or 300.0) - 2.5)
                filter_parts.append(
                    f"[{bgm_idx}:a]aresample=44100,aformat=channel_layouts=stereo,{bgm_vol_expr},"
                    f"afade=t=in:st=0:d={bgm_fade_in_d:.2f},afade=t=out:st={bgm_fade_out_st:.2f}:d=2.5[bgma]"
                )
                has_bgm_bed = True

            a_map = ""
            _is_fast_pace = bool(vp_prof.get("tight_pacing"))
            _clip_duck_flt = (
                "[clipa][v_sc_clip]sidechaincompress=threshold=0.042:ratio=1.7:attack=35:release=160:makeup=1[clip_ducked]"
                if _is_fast_pace
                else "[clipa][v_sc_clip]sidechaincompress=threshold=0.038:ratio=1.9:attack=45:release=220:makeup=1[clip_ducked]"
            )
            if eff_clip_mode == "flexible":
                _clip_duck_flt = (
                    "[clipa][v_sc_clip]sidechaincompress=threshold=0.030:ratio=3:attack=25:release=260:makeup=1[clip_ducked]"
                )
            if mixed_bed and has_voice:
                _clip_duck_flt = _clip_duck_flt.replace("[clip_ducked]", "[processed]") + (
                    f";[processed]volume=0:enable='{selected}'[wet];[wet][plain]amix=inputs=2:normalize=0[clip_ducked]")
            _is_cinematic_bgm_vibe = str((plan.get("vibe_dna") or {}).get("content_vibe") or "").strip().lower() in (
                "cinematic_deep", "retro_nostalgia", "travel_vlog",
                "docu_natgeo", "outdoor_picnic", "daily_story", "couple_podcast",
            )
            bgm_duck = (
                "threshold=0.030:ratio=3.0:attack=35:release=250"
                if vlog_music_mix
                else (
                    "threshold=0.024:ratio=3.2:attack=45:release=520"
                    if _is_cinematic_bgm_vibe
                    else "threshold=0.020:ratio=4.0:attack=35:release=380"
                )
            )
            _bgm_duck_flt = f"[bgma][v_sc_bgm]sidechaincompress={bgm_duck}:makeup=1[bgm_ducked]"
            if voice_idx is not None and has_clip_bed and has_bgm_bed:
                if raw_full_clip:
                    filter_parts.append(f"[{voice_idx}:a]{voice_chain},asplit=2[v_sc_bgm][v_mix]")
                    filter_parts.append(_bgm_duck_flt)
                    filter_parts.append("[v_mix][clipa][bgm_ducked]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                else:
                    filter_parts.append(f"[{voice_idx}:a]{voice_chain},asplit=3[v_sc_clip][v_sc_bgm][v_mix]")
                    filter_parts.append(_clip_duck_flt)
                    filter_parts.append(_bgm_duck_flt)
                    filter_parts.append("[v_mix][clip_ducked][bgm_ducked]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                a_map = "[aout]"
            elif voice_idx is not None and has_clip_bed:
                if raw_full_clip:
                    filter_parts.append(f"[{voice_idx}:a]{voice_chain}[v_mix]")
                    filter_parts.append("[v_mix][clipa]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                else:
                    filter_parts.append(f"[{voice_idx}:a]{voice_chain},asplit=2[v_sc_clip][v_mix]")
                    filter_parts.append(_clip_duck_flt)
                    filter_parts.append("[v_mix][clip_ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                a_map = "[aout]"
            elif voice_idx is not None and has_bgm_bed:
                filter_parts.append(f"[{voice_idx}:a]{voice_chain},asplit=2[v_sc_bgm][v_mix]")
                filter_parts.append(_bgm_duck_flt)
                filter_parts.append("[v_mix][bgm_ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                a_map = "[aout]"
            elif voice_idx is not None:
                filter_parts.append(f"[{voice_idx}:a]{voice_chain},alimiter=limit=0.95[aout]")
                a_map = "[aout]"
            elif has_clip_bed and has_bgm_bed:
                filter_parts.append("[clipa][bgma]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]")
                a_map = "[aout]"
            elif has_clip_bed:
                a_map = "[clipa]"
            elif has_bgm_bed:
                a_map = "[bgma]"

            if has_bgm_bed:
                # Measure the music entering the mix after fades, volume and ducking.
                stem_label = "[bgm_ducked]" if voice_idx is not None else "[bgma]"
                chapter_ranges = [(ch.get("index") or i, float(ch["start_sec"]), float(ch["end_sec"]))
                                  for i, ch in enumerate((plan.get("chapters") or [])[:16], 1)
                                  if ch.get("start_sec") is not None and ch.get("end_sec") is not None
                                  and float(ch["end_sec"]) - float(ch["start_sec"]) >= 3]
                for idx, chain in enumerate(filter_parts):
                    if chain.endswith(stem_label):
                        meter = chain[:-len(stem_label)] + (
                            ",astats@openreel_bgm=measure_perchannel=none:measure_overall=RMS_level")
                        if chapter_ranges:
                            meters = "".join(f"[bgm_meter_{i}]" for i in range(len(chapter_ranges)))
                            meter += f",asplit={1 + len(chapter_ranges)}{stem_label}{meters}"
                            filter_parts.extend(
                                f"[bgm_meter_{i}]atrim=start={start:.3f}:end={end:.3f},"
                                f"astats@openreel_bgm_ch{i}=measure_perchannel=none:measure_overall=RMS_level,anullsink"
                                for i, (_, start, end) in enumerate(chapter_ranges)
                            )
                        else:
                            meter += stem_label
                        filter_parts[idx] = meter
                        break
            if a_map:
                headroom = ",aresample=44100,alimiter=limit=0.84:level=0:latency=1" if vlog_music_mix else ""
                master_dur_cap = max(
                    1.0,
                    float(probe_duration(ffprobe_bin, cur_video_in) or plan.get("target_duration_sec") or 0.0) + 0.5,
                )
                filter_parts.append(
                    f"{a_map}apad=whole_dur={master_dur_cap:.3f},atrim=0:{master_dur_cap:.3f},asetpts=PTS-STARTPTS{headroom}[a_master]"
                )
                a_map = "[a_master]"
            if filter_parts:
                comp_cmd.extend(["-filter_complex", ";".join(filter_parts)])
            comp_cmd.extend(["-map", v_map])
            if a_map:
                comp_cmd.extend(["-map", a_map, "-c:a", "aac", "-ar", "44100", "-b:a", "256k"])
            else:
                comp_cmd.extend(["-an"])

            fin_tail_idx = len(comp_cmd)
            if v_map == "0:v":
                comp_cmd.extend(["-c:v", "copy"])
            else:
                comp_cmd.extend(
                    [
                        *thread_args,
                        "-c:v", vcodec_master, *vargs_master,
                        "-pix_fmt", "yuv420p",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    ]
                )

            part_output_mp4 = output_mp4.with_name(f"{output_mp4.stem}.part.mp4")
            part_output_mp4.unlink(missing_ok=True)
            comp_cmd.extend(["-shortest", "-movflags", "+faststart", str(part_output_mp4)])
            report_resources("FFmpeg · hoàn thiện", "copy" if v_map == "0:v" else vcodec_master)
            from gpu_video import overlay_command
            cuda_master = overlay_command(comp_cmd, len(ov_inputs), rg_limits)
            p_fin = None
            if cuda_master:
                try:
                    p_fin = _run_cancellable_subprocess(
                        cuda_master,
                        cancel_event=cancel_event,
                        timeout=1800,
                        stall_watch_path=part_output_mp4,
                        stall_timeout_sec=420,
                    )
                except subprocess.TimeoutExpired:
                    part_output_mp4.unlink(missing_ok=True)
                    p_fin = None
            if p_fin is None or p_fin.returncode != 0:
                part_output_mp4.unlink(missing_ok=True)
                try:
                    p_fin = _run_cancellable_subprocess(
                        comp_cmd,
                        cancel_event=cancel_event,
                        timeout=1800,
                        stall_watch_path=part_output_mp4,
                        stall_timeout_sec=420,
                    )
                except subprocess.TimeoutExpired as exc:
                    part_output_mp4.unlink(missing_ok=True)
                    raise RuntimeError("FFmpeg master render bị treo quá thời gian chờ (stall timeout).") from exc
                gpu_runtime.report("Ghép lớp", "CPU")
            else:
                gpu_runtime.report("Ghép lớp", "CUDA")
            if p_fin.returncode != 0 and v_map != "0:v" and vcodec_master == "h264_nvenc":
                part_output_mp4.unlink(missing_ok=True)
                comp_cmd_cpu = comp_cmd[:fin_tail_idx] + [
                    *thread_args,
                    "-c:v", "libx264", "-preset", cpu_preset_master, "-crf", cpu_crf_master,
                    "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    "-shortest", "-movflags", "+faststart", str(part_output_mp4),
                ]
                report_resources("FFmpeg · hoàn thiện", "libx264", fallback=True)
                try:
                    p_fin = _run_cancellable_subprocess(
                        comp_cmd_cpu,
                        cancel_event=cancel_event,
                        timeout=1800,
                        stall_watch_path=part_output_mp4,
                        stall_timeout_sec=420,
                    )
                except subprocess.TimeoutExpired as exc:
                    part_output_mp4.unlink(missing_ok=True)
                    raise RuntimeError("FFmpeg master render (CPU) bị treo quá thời gian chờ.") from exc
            if p_fin.returncode != 0:
                part_output_mp4.unlink(missing_ok=True)
                raise RuntimeError(f"FFmpeg master render lỗi: {(p_fin.stderr or '')[-300:]}")
            bgm_sample = re.search(
                r"\[astats@openreel_bgm [^\r\n]*\] RMS level dB: (-inf|-?\d+(?:\.\d+)?)",
                p_fin.stderr or "",
            )
            if bgm_sample:
                value = bgm_sample.group(1)
                bgm_rms_db = -120.0 if value == "-inf" else round(float(value), 1)
            if has_bgm_bed:
                for index, value in re.findall(
                        r"\[astats@openreel_bgm_ch(\d+) [^\r\n]*\] RMS level dB: (-inf|-?\d+(?:\.\d+)?)",
                        p_fin.stderr or ""):
                    chapter = chapter_ranges[int(index)][0]
                    level = -120.0 if value == "-inf" else round(float(value), 1)
                    bgm_chapter_levels.append({"chapter": chapter, "rms_dbfs": level})
            part_dur = float(probe_duration(ffprobe_bin, part_output_mp4) or 0.0) if part_output_mp4.is_file() else 0.0
            if part_dur <= 0.2:
                part_output_mp4.unlink(missing_ok=True)
                raise RuntimeError("FFmpeg tạo tệp đầu ra không hợp lệ (duration = 0s).")
            output_mp4.unlink(missing_ok=True)
            part_output_mp4.replace(output_mp4)
            if cur_video_in.exists() and cur_video_in != output_mp4:
                cur_video_in.unlink(missing_ok=True)

    final_dur = round(float(probe_duration(ffprobe_bin, output_mp4)), 2)
    _voice_fin_d = (
        float(probe_duration(ffprobe_bin, voice_wav) or 0.0)
        if (voice_wav and voice_wav.exists())
        else 0.0
    )
    trailer_window = plan.get("trailer_window")
    final_audit = _audit_av_sync(
        ffprobe_bin,
        output_mp4,
        expected_dur=float(plan.get("target_duration_sec") or 0.0),
        expect_audio=bool(keep_clip_audio or _voice_fin_d > 0.0 or (bgm_path and bgm_path.exists() and float(bgm_volume) > 0.001)),
        voice_dur=_voice_fin_d,
        trailer_start=float(trailer_window[0]) if trailer_window else None,
    )
    if seg_cache_dir is not None and output_mp4.exists() and output_mp4.stat().st_size > 10_000:
        shutil.rmtree(seg_cache_dir, ignore_errors=True)
    audio_mix = _measure_vlog_mix(ffmpeg_bin, output_mp4) if keep_clip_audio or _voice_fin_d or bgm_path else None
    if bgm_rms_db is not None:
        audio_mix = {**(audio_mix or {}), "bgm_rms_dbfs_after_duck": bgm_rms_db}
    if bgm_chapter_levels:
        audio_mix = {**(audio_mix or {}), "bgm_chapters_after_duck": sorted(
            bgm_chapter_levels, key=lambda item: item["chapter"])}
    return {
        "cached_segments": cached_segments,
        "ok": True,
        "output_path": str(output_mp4),
        "duration_sec": final_dur,
        "width": target_w,
        "height": target_h,
        "quality_label": plan.get("quality_label") or f"{target_w}x{target_h}",
        "segments_count": len(segments),
        "chapters_count": len(plan.get("chapters") or []),
        "overlays_count": len(ov_inputs),
        "av_audit": final_audit,
        "audio_mix": audio_mix,
        "privacy_telemetry": sorted(
            privacy_segments_telemetry,
            key=lambda x: float(x.get("timeline_start") or 0.0),
        ),
    }
