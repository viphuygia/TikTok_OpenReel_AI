"""HDR-to-SDR detection and tone-mapping helpers for FFmpeg pipelines."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

_PROBE_CACHE_LOCK = threading.Lock()
_PROBE_CACHE: dict[tuple[str, int], dict[str, Any]] = {}

_HDR_TRANSFERS = {"arib-std-b67", "smpte2084", "smpte428"}
_SDR_TRANSFERS = {"bt709", "bt470bg", "smpte170m", "iec61966-2-1", "iec61966-2-4"}


def resolve_ffprobe_bin(ffprobe_bin: str = "ffprobe", ffmpeg_bin: str | None = None) -> str:
    """Resolve ffprobe executable path, preferring sibling of ffmpeg_bin if provided."""
    if ffprobe_bin and ffprobe_bin != "ffprobe":
        return ffprobe_bin
    if ffmpeg_bin:
        ff_p = Path(ffmpeg_bin)
        if ff_p.parent.exists():
            cand = ff_p.parent / ("ffprobe.exe" if ff_p.suffix.lower() == ".exe" else "ffprobe")
            if cand.exists():
                return str(cand)
    found = shutil.which("ffprobe")
    return found or "ffprobe"


def probe_video_color_info(
    media_path: Path | str,
    *,
    ffprobe_bin: str = "ffprobe",
    ffmpeg_bin: str | None = None,
) -> dict[str, Any]:
    """Probe primary video stream color metadata and detect HDR (HLG/PQ/BT.2020)."""
    p = Path(media_path)
    try:
        mtime_ns = p.stat().st_mtime_ns
        cache_key = (str(p.resolve()), mtime_ns)
    except Exception:
        cache_key = (str(p), 0)

    with _PROBE_CACHE_LOCK:
        cached = _PROBE_CACHE.get(cache_key)
        if cached is not None:
            return dict(cached)

    probe_bin = resolve_ffprobe_bin(ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin)
    info: dict[str, Any] = {
        "is_hdr": False,
        "color_transfer": "",
        "color_primaries": "",
        "color_space": "",
        "color_range": "",
        "pix_fmt": "",
    }
    try:
        res = subprocess.run(
            [
                probe_bin,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=color_transfer,color_primaries,color_space,color_range,pix_fmt",
                "-of",
                "json",
                str(p),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            streams = data.get("streams") or []
            if streams and isinstance(streams[0], dict):
                st = streams[0]
                trc = str(st.get("color_transfer") or "").strip().lower()
                pri = str(st.get("color_primaries") or "").strip().lower()
                spc = str(st.get("color_space") or "").strip().lower()
                rng = str(st.get("color_range") or "").strip().lower()
                pix = str(st.get("pix_fmt") or "").strip().lower()
                is_10bit = ("10le" in pix) or ("10be" in pix) or ("p010" in pix)
                is_hdr = (
                    (trc in _HDR_TRANSFERS)
                    or (pri == "bt2020" and trc not in _SDR_TRANSFERS)
                    or (is_10bit and trc not in _SDR_TRANSFERS)
                )
                info = {
                    "is_hdr": bool(is_hdr),
                    "color_transfer": trc,
                    "color_primaries": pri,
                    "color_space": spc,
                    "color_range": rng,
                    "pix_fmt": pix,
                }
    except Exception:
        pass

    with _PROBE_CACHE_LOCK:
        if len(_PROBE_CACHE) > 512:
            _PROBE_CACHE.clear()
        _PROBE_CACHE[cache_key] = dict(info)
    return info


def build_hdr_to_sdr_vf(
    media_path: Path | str,
    *,
    ffprobe_bin: str = "ffprobe",
    ffmpeg_bin: str | None = None,
) -> str:
    """Return FFmpeg zscale+tonemap filter chain for HDR inputs, or '' for SDR inputs."""
    info = probe_video_color_info(media_path, ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin)
    if not info.get("is_hdr"):
        return ""

    trc = info.get("color_transfer") or ""
    pri = info.get("color_primaries") or ""
    spc = info.get("color_space") or ""

    tin = trc if trc in _HDR_TRANSFERS else "arib-std-b67"
    pin = "bt2020" if pri == "bt2020" or not pri else pri
    if spc in {"bt2020nc", "bt2020_ncl"}:
        min_cs = "bt2020nc"
    elif spc == "bt2020c":
        min_cs = "bt2020c"
    else:
        min_cs = "bt2020nc"

    return (
        f"zscale=tin={tin}:pin={pin}:min={min_cs}:t=linear:npl=100,"
        "format=gbrpf32le,"
        "zscale=p=bt709,"
        "tonemap=tonemap=mobius:desat=0,"
        "zscale=t=bt709:m=bt709:r=tv"
    )
