"""Reusable Insert Clips Library (Opening / Transition / Ending) + Opt-in FFmpeg xfade/acrossfade Post-Stage.

Stored strictly in PROJECT_ROOT/assets/insert_clips/ so raw project media (02_video_tho/)
and AI script analysis never mix insert clips into main story content.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INSERT_CLIPS_DIR = PROJECT_ROOT / "assets" / "insert_clips"
META_PATH = INSERT_CLIPS_DIR / "meta.json"

ALLOWED_ROLES = ("opening", "transition", "ending")
ALLOWED_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
ALLOWED_XFADE_STYLES = (
    "fade",
    "dissolve",
    "smoothleft",
    "slideleft",
    "wipeleft",
    "circleopen",
    "zoomin",
    "fadeblack",
)


def _ensure_dir() -> Path:
    INSERT_CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    return INSERT_CLIPS_DIR


def _load_meta() -> dict[str, dict[str, Any]]:
    _ensure_dir()
    if not META_PATH.exists():
        return {}
    try:
        raw = json.loads(META_PATH.read_text(encoding="utf-8-sig"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_meta(meta: dict[str, dict[str, Any]]) -> None:
    _ensure_dir()
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_binary(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        for cand in (
            PROJECT_ROOT / "03_voice_clone" / "venv" / "Scripts" / f"{name}.exe",
            Path(f"C:/ffmpeg/bin/{name}.exe"),
        ):
            if cand.exists():
                return str(cand)
    return name


def _parse_fps(rate_str: str) -> float:
    s = str(rate_str or "").strip()
    if not s or s == "0/0":
        return 0.0
    try:
        if "/" in s:
            num, den = s.split("/", 1)
            d = float(den)
            return round(float(num) / d, 2) if d > 0 else 0.0
        return round(float(s), 2)
    except Exception:
        return 0.0


def probe_video_info(ffprobe_bin: str, video_path: Path) -> dict[str, Any]:
    """Probe duration, dimensions, fps, codecs, bitrate, and audio presence via ffprobe."""
    out: dict[str, Any] = {
        "duration_sec": 0.0,
        "width": 0,
        "height": 0,
        "has_audio": False,
        "fps": 0.0,
        "video_codec": "",
        "audio_codec": "",
        "bitrate_mbps": 0.0,
    }
    try:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration,bit_rate:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate",
                "-of",
                "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if proc.returncode != 0:
            return out
        data = json.loads(proc.stdout or "{}")
        fmt = data.get("format") or {}
        dur = float(fmt.get("duration") or 0.0)
        out["duration_sec"] = round(max(0.0, dur), 2)
        br = float(fmt.get("bit_rate") or 0.0)
        if br > 0:
            out["bitrate_mbps"] = round(br / 1_000_000.0, 2)
        for st in data.get("streams") or []:
            if not isinstance(st, dict):
                continue
            ctype = st.get("codec_type")
            if ctype == "video" and not out["width"]:
                out["width"] = int(st.get("width") or 0)
                out["height"] = int(st.get("height") or 0)
                out["video_codec"] = str(st.get("codec_name") or "").lower()
                out["fps"] = _parse_fps(st.get("avg_frame_rate") or st.get("r_frame_rate") or "")
            elif ctype == "audio":
                out["has_audio"] = True
                if not out["audio_codec"]:
                    out["audio_codec"] = str(st.get("codec_name") or "").lower()
    except Exception:
        pass
    return out


def _aspect_label(w: int, h: int) -> str:
    if w <= 0 or h <= 0:
        return "16:9"
    return "9:16" if h > w else "16:9"


_ASPECT_TOKEN_RE = re.compile(
    r"(?i)(?:\b(?:16\s*[:x_\-]\s*9|9\s*[:x_\-]\s*16|4k|uhd|1080p|fullhd|vertical|horizontal|portrait|landscape|ngang|doc)\b)"
)


def normalize_pair_key(label: str) -> str:
    """Normalize clip label into an aspect-agnostic key for auto-pairing 16:9 <-> 9:16."""
    raw = str(label or "").strip().lower()
    if not raw:
        return ""
    raw = raw.replace("đ", "d").replace("Đ", "d")
    nfkd = unicodedata.normalize("NFKD", raw)
    no_acc = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = _ASPECT_TOKEN_RE.sub(" ", no_acc)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned).strip()
    return cleaned


def list_insert_clips(role: str | None = None) -> list[dict[str, Any]]:
    """Return sorted list of uploaded Opening / Transition / Ending clips."""
    d = _ensure_dir()
    meta = _load_meta()
    role_filter = str(role or "").strip().lower()
    if role_filter and role_filter not in ALLOWED_ROLES:
        role_filter = ""

    items: list[dict[str, Any]] = []
    dirty = False
    for fp in sorted(d.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True):
        if not fp.is_file() or fp.suffix.lower() not in ALLOWED_EXTS:
            continue
        rec = dict(meta.get(fp.name) or {})
        r_val = str(rec.get("role") or "opening").strip().lower()
        if r_val not in ALLOWED_ROLES:
            r_val = "opening"
        if role_filter and r_val != role_filter:
            continue
        w = int(rec.get("width") or 0)
        h = int(rec.get("height") or 0)
        dur = float(rec.get("duration_sec") or 0.0)
        if dur <= 0.0 or w <= 0 or "fps" not in rec or "video_codec" not in rec:
            info = probe_video_info(_find_binary("ffprobe"), fp)
            dur = float(info.get("duration_sec") or dur or 3.0)
            w = int(info.get("width") or w or 1920)
            h = int(info.get("height") or h or 1080)
            rec.update(
                {
                    "duration_sec": dur,
                    "width": w,
                    "height": h,
                    "fps": float(info.get("fps") or 0.0),
                    "video_codec": str(info.get("video_codec") or ""),
                    "audio_codec": str(info.get("audio_codec") or ""),
                    "has_audio": bool(info.get("has_audio", False)),
                    "bitrate_mbps": float(info.get("bitrate_mbps") or 0.0),
                }
            )
            meta[fp.name] = rec
            dirty = True
        lbl = str(rec.get("label") or fp.stem)
        ar_val = str(rec.get("aspect_ratio") or _aspect_label(w, h))
        items.append(
            {
                "filename": fp.name,
                "role": r_val,
                "label": lbl,
                "pair_key": normalize_pair_key(lbl),
                "paired_filename": str(rec.get("paired_filename") or "").strip(),
                "duration_sec": round(dur, 2),
                "width": w,
                "height": h,
                "aspect_ratio": ar_val,
                "fps": float(rec.get("fps") or 0.0),
                "video_codec": str(rec.get("video_codec") or ""),
                "audio_codec": str(rec.get("audio_codec") or ""),
                "has_audio": bool(rec.get("has_audio", False)),
                "bitrate_mbps": float(rec.get("bitrate_mbps") or 0.0),
                "size_bytes": fp.stat().st_size,
                "url": f"/api/inserts/file/{fp.name}",
                "uploaded_at": int(rec.get("uploaded_at") or fp.stat().st_mtime),
            }
        )
    if dirty:
        _save_meta(meta)
    return items


def resolve_insert_clip(filename: str) -> Path | None:
    """Safely resolve a clip filename inside INSERT_CLIPS_DIR."""
    safe = Path(str(filename or "").strip()).name
    if not safe or ".." in str(filename or ""):
        return None
    d = _ensure_dir().resolve()
    fp = (d / safe).resolve()
    if not fp.is_relative_to(d) or not fp.exists() or not fp.is_file():
        return None
    if fp.suffix.lower() not in ALLOWED_EXTS:
        return None
    return fp


def find_paired_insert_clip(
    filename: str,
    target_aspect_ratio: str,
    *,
    role: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Find the best matching insert clip for target_aspect_ratio ('16:9' or '9:16').

    Priority:
      1. Exact match (selected clip already has target_aspect_ratio)
      2. Explicit bidirectional paired_filename link in meta.json
      3. Same role + identical normalize_pair_key(label) with target_aspect_ratio
      4. Single-clip role fallback (if exactly 1 clip of that role has target_aspect_ratio)
    """
    safe = Path(str(filename or "").strip()).name
    if not safe:
        return None, "none"
    target_ar = "9:16" if str(target_aspect_ratio or "").strip() == "9:16" else "16:9"
    all_items = list_insert_clips()
    by_name = {it["filename"]: it for it in all_items}
    src = by_name.get(safe)
    if not src:
        return None, "missing"
    if src.get("aspect_ratio") == target_ar:
        return src, "exact"

    eff_role = str(role or src.get("role") or "").strip().lower()
    linked_fn = str(src.get("paired_filename") or "").strip()
    if linked_fn and linked_fn in by_name and by_name[linked_fn].get("aspect_ratio") == target_ar:
        return by_name[linked_fn], "linked"
    for it in all_items:
        if it.get("paired_filename") == safe and it.get("aspect_ratio") == target_ar:
            return it, "linked"

    src_key = str(src.get("pair_key") or "")
    if src_key:
        for it in all_items:
            if it["filename"] == safe or it.get("aspect_ratio") != target_ar:
                continue
            if eff_role and it.get("role") != eff_role:
                continue
            if it.get("pair_key") == src_key:
                return it, "auto_name"

    cands = [
        it for it in all_items
        if it["filename"] != safe
        and it.get("aspect_ratio") == target_ar
        and (not eff_role or it.get("role") == eff_role)
    ]
    if len(cands) == 1:
        return cands[0], "single_role_fallback"
    return None, "crop_fallback"


def resolve_insert_clip_for_aspect(
    filename: str,
    target_aspect_ratio: str,
    *,
    override_916: str = "",
    role: str | None = None,
) -> tuple[Path | None, str]:
    """Resolve an insert clip Path for target_aspect_ratio, using 9:16 override or auto-pairing."""
    target_ar = "9:16" if str(target_aspect_ratio or "").strip() == "9:16" else "16:9"
    ov_safe = Path(str(override_916 or "").strip()).name
    if target_ar == "9:16" and ov_safe:
        ov_fp = resolve_insert_clip(ov_safe)
        if ov_fp is not None:
            return ov_fp, "override_916"
    safe = Path(str(filename or "").strip()).name
    if not safe:
        return None, "none"
    matched, reason = find_paired_insert_clip(safe, target_ar, role=role)
    if matched is not None:
        fp = resolve_insert_clip(matched["filename"])
        if fp is not None:
            return fp, reason
    return resolve_insert_clip(safe), "crop_fallback"


def save_insert_clip(
    file_bytes: bytes,
    orig_filename: str,
    role: str = "opening",
    label: str = "",
) -> dict[str, Any]:
    """Save an uploaded video clip into INSERT_CLIPS_DIR and index its metadata."""
    if not file_bytes or len(file_bytes) < 1024:
        raise ValueError("File video quá nhỏ hoặc rỗng.")
    orig_p = Path(str(orig_filename or "clip.mp4"))
    ext = orig_p.suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise ValueError(f"Định dạng không hỗ trợ ({ext}). Chỉ nhận MP4, MOV, WEBM, MKV.")

    eff_role = str(role or "opening").strip().lower()
    if eff_role not in ALLOWED_ROLES:
        eff_role = "opening"

    d = _ensure_dir()
    ts = int(time.time())
    h6 = hashlib.sha1(f"{orig_p.name}:{ts}:{len(file_bytes)}".encode("utf-8")).hexdigest()[:6]
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", orig_p.stem).strip("_")[:28] or "clip"
    out_name = f"{eff_role}_{ts}_{h6}_{slug}{ext}"
    dst = d / out_name
    dst.write_bytes(file_bytes)

    ffprobe_bin = _find_binary("ffprobe")
    info = probe_video_info(ffprobe_bin, dst)
    dur = float(info.get("duration_sec") or 0.0)
    if dur <= 0.1 or int(info.get("width") or 0) <= 0:
        dst.unlink(missing_ok=True)
        raise ValueError("Không đọc được luồng video hợp lệ từ file vừa tải lên.")

    w = int(info["width"])
    h = int(info["height"])
    clean_label = str(label or orig_p.stem).strip()[:80] or out_name
    rec = {
        "role": eff_role,
        "label": clean_label,
        "duration_sec": round(dur, 2),
        "width": w,
        "height": h,
        "aspect_ratio": _aspect_label(w, h),
        "fps": float(info.get("fps") or 0.0),
        "video_codec": str(info.get("video_codec") or ""),
        "audio_codec": str(info.get("audio_codec") or ""),
        "has_audio": bool(info.get("has_audio", False)),
        "bitrate_mbps": float(info.get("bitrate_mbps") or 0.0),
        "uploaded_at": ts,
    }
    meta = _load_meta()
    meta[out_name] = rec
    _save_meta(meta)

    return {
        "filename": out_name,
        "role": eff_role,
        "label": clean_label,
        "duration_sec": rec["duration_sec"],
        "width": w,
        "height": h,
        "aspect_ratio": rec["aspect_ratio"],
        "fps": rec["fps"],
        "video_codec": rec["video_codec"],
        "audio_codec": rec["audio_codec"],
        "has_audio": rec["has_audio"],
        "bitrate_mbps": rec["bitrate_mbps"],
        "size_bytes": dst.stat().st_size,
        "url": f"/api/inserts/file/{out_name}",
        "uploaded_at": ts,
    }


def update_insert_clip_meta(
    filename: str,
    *,
    role: str | None = None,
    label: str | None = None,
) -> dict[str, Any] | None:
    """Update role and/or display label for an existing clip in INSERT_CLIPS_DIR."""
    fp = resolve_insert_clip(filename)
    if fp is None:
        return None
    safe = fp.name
    meta = _load_meta()
    rec = dict(meta.get(safe) or {})
    if role is not None:
        r_clean = str(role).strip().lower()
        if r_clean in ALLOWED_ROLES:
            rec["role"] = r_clean
    if label is not None:
        lbl_clean = str(label).strip()[:80]
        if lbl_clean:
            rec["label"] = lbl_clean
    meta[safe] = rec
    _save_meta(meta)
    for it in list_insert_clips():
        if it["filename"] == safe:
            return it
    return None


def delete_insert_clip(filename: str) -> bool:
    """Delete a clip from INSERT_CLIPS_DIR and remove its metadata."""
    fp = resolve_insert_clip(filename)
    if fp is None:
        return False
    safe = fp.name
    fp.unlink(missing_ok=True)
    meta = _load_meta()
    if safe in meta:
        meta.pop(safe, None)
        _save_meta(meta)
    return True


def extract_chapter_breaks(plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract chapter boundary timestamps from a longform render plan."""
    if not isinstance(plan, dict):
        return []
    segments = plan.get("segments")
    if not isinstance(segments, list):
        return []

    chap_titles: dict[int, str] = {}
    for ch in plan.get("chapters") or []:
        if isinstance(ch, dict):
            try:
                ci = int(ch.get("index") or 0)
            except Exception:
                ci = 0
            if ci > 0:
                chap_titles[ci] = str(ch.get("title") or f"Chương {ci}")

    breaks: list[dict[str, Any]] = []
    next_ch_idx = 2
    for s_i, seg in enumerate(segments, start=1):
        if s_i <= 1 or not isinstance(seg, dict):
            continue
        if not seg.get("is_chapter_start"):
            continue
        t = float(seg.get("timeline_start") or 0.0)
        if t <= 1.5:
            continue
        raw_idx = seg.get("chapter_index")
        try:
            ch_idx = int(raw_idx) if raw_idx is not None else next_ch_idx
        except Exception:
            ch_idx = next_ch_idx
        if ch_idx < 2:
            ch_idx = next_ch_idx
        next_ch_idx = ch_idx + 1
        title = str(seg.get("chapter_title") or chap_titles.get(ch_idx) or f"Chương {ch_idx}")
        breaks.append(
            {
                "chapter_index": ch_idx,
                "time": round(t, 3),
                "title": title,
            }
        )
    return breaks


_NVENC_CACHE: dict[str, bool] = {}


def _has_nvenc(ffmpeg_bin: str) -> bool:
    """Detect whether h264_nvenc is available on this machine (cached per ffmpeg binary)."""
    if ffmpeg_bin in _NVENC_CACHE:
        return _NVENC_CACHE[ffmpeg_bin]
    ok = False
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        ok = proc.returncode == 0 and "h264_nvenc" in (proc.stdout or "")
    except Exception:
        ok = False
    _NVENC_CACHE[ffmpeg_bin] = ok
    return ok


def _run_ffmpeg_encode(
    cmd_prefix: list[str],
    out_path: Path,
    *,
    ffmpeg_bin: str,
    is_final: bool,
    timeout: int = 1800,
) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg encode preferring GPU h264_nvenc with automatic CPU libx264 fallback."""
    audio_tail = [
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-b:a", "256k",
        "-movflags", "+faststart",
    ]
    attempts: list[list[str]] = []
    if _has_nvenc(ffmpeg_bin):
        nv_cq = "19" if is_final else "17"
        attempts.append(["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", nv_cq, "-b:v", "0", *audio_tail, str(out_path)])
    cpu_preset = "fast" if is_final else "veryfast"
    cpu_crf = "19" if is_final else "17"
    attempts.append(["-c:v", "libx264", "-preset", cpu_preset, "-crf", cpu_crf, *audio_tail, str(out_path)])

    last_proc: subprocess.CompletedProcess[str] | None = None
    for v_tail in attempts:
        proc = subprocess.run(
            [*cmd_prefix, *v_tail],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        last_proc = proc
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size >= 4096:
            return proc
        out_path.unlink(missing_ok=True)
    assert last_proc is not None
    return last_proc


def _normalize_segment(
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    has_audio: bool,
    ffmpeg_bin: str,
    start_sec: float | None = None,
    duration_sec: float | None = None,
    fps: int = 30,
    overlay_webm: Path | None = None,
    bgm_path: Path | None = None,
    bgm_vol: float = 0.28,
) -> None:
    """Re-encode a slice or insert clip to uniform WxH, fps=30, yuv420p, and 44.1kHz stereo audio."""
    cmd: list[str] = [ffmpeg_bin, "-y"]
    if start_sec is not None and start_sec > 0.001:
        cmd.extend(["-ss", f"{start_sec:.3f}"])
    cmd.extend(["-i", str(src_mp4)])
    if duration_sec is not None and duration_sec > 0.05:
        cmd.extend(["-t", f"{duration_sec:.3f}"])

    next_in = 1
    ov_idx = None
    if overlay_webm is not None and Path(overlay_webm).exists():
        if str(overlay_webm).lower().endswith(".webm"):
            cmd.extend(["-c:v", "libvpx-vp9"])
        cmd.extend(["-i", str(overlay_webm)])
        ov_idx = next_in
        next_in += 1

    v_base = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p,setsar=1"
    )
    if ov_idx is not None:
        v_filter = (
            f"{v_base}[vbase];"
            f"[{ov_idx}:v]scale={width}:{height}:flags=lanczos,fps={fps},format=yuva420p[vov];"
            f"[vbase][vov]overlay=0:0:eof_action=pass:shortest=0[vout]"
        )
    else:
        v_filter = f"{v_base}[vout]"

    if has_audio:
        cmd.extend(
            [
                "-filter_complex",
                f"{v_filter};[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
            ]
        )
    elif bgm_path is not None and Path(bgm_path).exists():
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        bgm_idx = next_in
        cmd.extend(
            [
                "-filter_complex",
                f"{v_filter};[{bgm_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={bgm_vol:.3f},afade=t=in:st=0:d=0.35[aout]",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-shortest",
            ]
        )
    else:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-filter_complex",
                f"{v_filter};[{next_in}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-shortest",
            ]
        )

    proc = _run_ffmpeg_encode(cmd, dst_mp4, ffmpeg_bin=ff_bin if "ff_bin" in locals() else ffmpeg_bin, is_final=False, timeout=1800)
    if proc.returncode != 0 or not dst_mp4.exists():
        raise RuntimeError(f"Chuẩn hóa clip thất bại ({src_mp4.name}): {(proc.stderr or '')[-350:]}")


def apply_insert_clips_xfade(
    main_mp4: Path,
    output_mp4: Path,
    chapter_breaks: list[dict[str, Any]] | None = None,
    opening_mp4: Path | None = None,
    transition_default_mp4: Path | None = None,
    transition_overrides: dict[str, str | Path | None] | None = None,
    ending_mp4: Path | None = None,
    xfade_style: str = "fade",
    xfade_dur: float = 0.5,
    title_overlay_webm: Path | None = None,
    bgm_path: Path | None = None,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """Composite Opening, per-chapter/shared Transitions, and Ending via FFmpeg xfade + acrossfade.

    Opt-in post-stage: if no clips resolve, copies main_mp4 to output_mp4 (if different) and exits cleanly.
    """
    main_mp4 = Path(main_mp4).resolve()
    output_mp4 = Path(output_mp4).resolve()
    if not main_mp4.exists():
        raise FileNotFoundError(f"Không tìm thấy video chính: {main_mp4}")

    ff_bin = _find_binary("ffmpeg") if (not ffmpeg_bin or ffmpeg_bin == "ffmpeg") else ffmpeg_bin
    fp_bin = _find_binary("ffprobe") if (not ffprobe_bin or ffprobe_bin == "ffprobe") else ffprobe_bin
    main_info = probe_video_info(fp_bin, main_mp4)
    main_w = int(main_info.get("width") or 1920)
    main_h = int(main_info.get("height") or 1080)
    main_dur = float(main_info.get("duration_sec") or 0.0)
    main_has_audio = bool(main_info.get("has_audio"))

    eff_opening = Path(opening_mp4).resolve() if (opening_mp4 and Path(opening_mp4).exists()) else None
    eff_ending = Path(ending_mp4).resolve() if (ending_mp4 and Path(ending_mp4).exists()) else None
    eff_tr_def = (
        Path(transition_default_mp4).resolve()
        if (transition_default_mp4 and Path(transition_default_mp4).exists())
        else None
    )
    ov_map = transition_overrides if isinstance(transition_overrides, dict) else {}

    active_breaks: list[tuple[int, float, Path]] = []
    seen_times: set[float] = set()
    for br in sorted(chapter_breaks or [], key=lambda b: float(b.get("time") or 0.0)):
        if not isinstance(br, dict):
            continue
        t_val = round(float(br.get("time") or 0.0), 3)
        if t_val <= 1.5 or (main_dur > 0 and t_val >= main_dur - 1.5):
            continue
        if any(abs(t_val - st) < 1.2 for st in seen_times):
            continue
        ch_key = str(br.get("chapter_index") or "")
        ov_val = ov_map.get(ch_key)
        tr_path: Path | None = None
        if isinstance(ov_val, str):
            s_ov = ov_val.strip()
            if s_ov == "__none__":
                continue
            elif s_ov:
                tr_path = resolve_insert_clip(s_ov)
                if tr_path is None and Path(s_ov).exists():
                    tr_path = Path(s_ov).resolve()
        elif isinstance(ov_val, Path) and ov_val.exists():
            tr_path = ov_val.resolve()

        if tr_path is None and ov_val != "__none__":
            tr_path = eff_tr_def

        if tr_path is not None and tr_path.exists():
            seen_times.add(t_val)
            active_breaks.append((int(br.get("chapter_index") or 2), t_val, tr_path))

    if eff_opening is None and not active_breaks and eff_ending is None:
        if main_mp4 != output_mp4:
            output_mp4.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(main_mp4, output_mp4)
        return {"applied": False, "segments_count": 1, "duration_sec": main_dur}

    style = str(xfade_style or "fade").strip().lower()
    if style not in ALLOWED_XFADE_STYLES:
        style = "fade"
    req_xf_dur = max(0.2, min(0.8, float(xfade_dur or 0.5)))

    with tempfile.TemporaryDirectory(prefix="insert_xfade_") as tmp_s:
        tmp_dir = Path(tmp_s)
        seg_files: list[Path] = []
        seg_counter = 0

        def _next_seg(label: str) -> Path:
            nonlocal seg_counter
            seg_counter += 1
            return tmp_dir / f"seg_{seg_counter:02d}_{label}.mp4"

        if eff_opening is not None:
            op_info = probe_video_info(fp_bin, eff_opening)
            op_out = _next_seg("opening")
            _normalize_segment(
                eff_opening,
                op_out,
                width=main_w,
                height=main_h,
                has_audio=bool(op_info.get("has_audio")),
                ffmpeg_bin=ff_bin,
                overlay_webm=title_overlay_webm,
                bgm_path=bgm_path,
                bgm_vol=0.28,
            )
            seg_files.append(op_out)

        if not active_breaks and main_has_audio:
            seg_files.append(main_mp4)
        else:
            split_points = [t for _, t, _ in active_breaks]
            bounds = [0.0] + split_points + [main_dur]
            for idx in range(len(bounds) - 1):
                st = bounds[idx]
                en = bounds[idx + 1]
                sl_dur = max(0.2, en - st)
                main_part = _next_seg(f"main_{idx + 1}")
                _normalize_segment(
                    main_mp4,
                    main_part,
                    width=main_w,
                    height=main_h,
                    has_audio=main_has_audio,
                    ffmpeg_bin=ff_bin,
                    start_sec=st,
                    duration_sec=sl_dur,
                )
                seg_files.append(main_part)

                if idx < len(active_breaks):
                    ch_idx, _, tr_fp = active_breaks[idx]
                    tr_info = probe_video_info(fp_bin, tr_fp)
                    tr_out = _next_seg(f"trans_{ch_idx}")
                    _normalize_segment(
                        tr_fp,
                        tr_out,
                        width=main_w,
                        height=main_h,
                        has_audio=bool(tr_info.get("has_audio")),
                        ffmpeg_bin=ff_bin,
                    )
                    seg_files.append(tr_out)

        if eff_ending is not None:
            en_info = probe_video_info(fp_bin, eff_ending)
            en_out = _next_seg("ending")
            _normalize_segment(
                eff_ending,
                en_out,
                width=main_w,
                height=main_h,
                has_audio=bool(en_info.get("has_audio")),
                ffmpeg_bin=ff_bin,
            )
            seg_files.append(en_out)

        seg_durs = [max(0.5, float(probe_video_info(fp_bin, sf).get("duration_sec") or 1.0)) for sf in seg_files]
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = tmp_dir / "xfade_merged.mp4"

        if len(seg_files) == 1:
            shutil.copy2(seg_files[0], output_mp4)
            return {"applied": True, "segments_count": 1, "duration_sec": seg_durs[0]}

        def _xfade_batch(
            batch_files: list[Path],
            batch_durs: list[float],
            out_path: Path,
            *,
            is_final: bool,
        ) -> float:
            cmd = [ff_bin, "-y"]
            for sf in batch_files:
                cmd.extend(["-i", str(sf)])

            filter_parts: list[str] = []
            for idx in range(len(batch_files)):
                filter_parts.append(f"[{idx}:v]setpts=PTS-STARTPTS[v_{idx}]")
                filter_parts.append(f"[{idx}:a]asetpts=PTS-STARTPTS[a_{idx}]")

            cur_v = "[v_0]"
            cur_a = "[a_0]"
            cur_total = batch_durs[0]
            prev_dur = batch_durs[0]

            for idx in range(1, len(batch_files)):
                nxt_dur = batch_durs[idx]
                d = round(max(0.15, min(req_xf_dur, 0.8, prev_dur * 0.35, nxt_dur * 0.35)), 3)
                offset = round(max(0.0, cur_total - d), 3)
                out_v = f"[vx_{idx}]"
                out_a = f"[ax_{idx}]"
                filter_parts.append(
                    f"{cur_v}[v_{idx}]xfade=transition={style}:duration={d:.3f}:offset={offset:.3f}{out_v}"
                )
                filter_parts.append(f"{cur_a}[a_{idx}]acrossfade=d={d:.3f}:c1=tri:c2=tri{out_a}")
                cur_v = out_v
                cur_a = out_a
                cur_total = cur_total + nxt_dur - d
                prev_dur = nxt_dur

            cmd.extend(
                [
                    "-filter_complex",
                    ";".join(filter_parts),
                    "-map",
                    cur_v,
                    "-map",
                    cur_a,
                ]
            )
            proc = _run_ffmpeg_encode(cmd, out_path, ffmpeg_bin=ff_bin, is_final=is_final, timeout=1800)
            if proc.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 4096:
                raise RuntimeError(f"FFmpeg xfade thất bại: {(proc.stderr or '')[-500:]}")
            return cur_total

        if len(seg_files) <= 4:
            cur_total = _xfade_batch(seg_files, seg_durs, tmp_out, is_final=True)
        else:
            # Fold in batches of <= 4 segments to keep 4K RAM/VRAM bounded and avoid timeouts.
            cur_file = seg_files[0]
            cur_dur = seg_durs[0]
            pos = 1
            batch_idx = 0
            while pos < len(seg_files):
                take = seg_files[pos : pos + 3]
                take_durs = seg_durs[pos : pos + 3]
                pos += len(take)
                is_last = pos >= len(seg_files)
                batch_idx += 1
                dst_b = tmp_out if is_last else (tmp_dir / f"xfade_part_{batch_idx}.mp4")
                cur_total = _xfade_batch([cur_file, *take], [cur_dur, *take_durs], dst_b, is_final=is_last)
                cur_file = dst_b
                if not is_last:
                    cur_dur = max(0.5, float(probe_video_info(fp_bin, cur_file).get("duration_sec") or cur_total))

        shutil.copy2(tmp_out, output_mp4)
        final_info = probe_video_info(fp_bin, output_mp4)
        return {
            "applied": True,
            "segments_count": len(seg_files),
            "xfade_style": style,
            "xfade_dur": req_xf_dur,
            "transitions_applied": len(active_breaks),
            "duration_sec": float(final_info.get("duration_sec") or round(cur_total, 2)),
        }
