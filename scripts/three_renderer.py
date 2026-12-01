"""Isolated Three.js 3D Scene Pre-Renderer + Reusable Cache (VRAM-safe via Remotion --concurrency=1)."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIR_REMOTION = PROJECT_ROOT / "remotion_studio"
DIR_THREE_CACHE = PROJECT_ROOT / "assets" / "3d_cache"

TEMPLATE_TO_COMP = {
    "3d_title_glass": "ThreeTitleGlass",
    "3d_travel_map": "ThreeTravelMap",
    "3d_polaroid_wall": "ThreePolaroidWall",
}


def _find_npx() -> str | None:
    return shutil.which("npx.cmd") or shutil.which("npx")


def _find_browser_executable() -> str | None:
    for cand in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if cand.exists():
            return str(cand)
    return None


def list_cached_three_scenes() -> list[dict[str, Any]]:
    DIR_THREE_CACHE.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for mp4 in sorted(DIR_THREE_CACHE.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        meta_p = mp4.with_suffix(".json")
        meta: dict[str, Any] = {}
        if meta_p.exists():
            try:
                raw = json.loads(meta_p.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    meta = raw
            except Exception:
                meta = {}
        items.append(
            {
                "filename": mp4.name,
                "url": f"/api/three/file/{mp4.name}",
                "template": str(meta.get("template") or "3d_title_glass"),
                "title": str(meta.get("title") or mp4.stem),
                "subtitle": str(meta.get("subtitle") or ""),
                "route_points": meta.get("route_points") or [],
                "stops": meta.get("stops") or [],
                "car_color": str(meta.get("car_color") or "#facc15"),
                "show_characters": bool(meta.get("show_characters", True)),
                "aspect_ratio": str(meta.get("aspect_ratio") or "16:9"),
                "duration_sec": float(meta.get("duration_sec") or 4.0),
                "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
                "created_at": int(meta.get("created_at") or mp4.stat().st_mtime),
            }
        )
    return items


def _normalize_stops(stops: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in (stops or [])[:8]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        try:
            lat = float(item.get("lat"))
            lon = float(item.get("lon"))
        except (TypeError, ValueError):
            continue
        veh = "plane" if str(item.get("vehicle") or "car").strip().lower() == "plane" else "car"
        out.append({"name": name, "lat": round(lat, 4), "lon": round(lon, 4), "vehicle": veh})
    return out


def _photo_to_data_url(src: str) -> str | None:
    s = str(src or "").strip()
    if not s:
        return None
    if s.startswith(("data:image/", "http://", "https://")):
        return s
    p = Path(s)
    if not p.is_absolute():
        p = (PROJECT_ROOT / s).resolve()
    if not p.exists() or not p.is_file():
        return None
    try:
        mime, _ = mimetypes.guess_type(str(p))
        if not mime or not mime.startswith("image/"):
            mime = "image/jpeg"
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except Exception:
        return None


def render_three_scene(
    *,
    template: str = "3d_title_glass",
    title: str = "HÀNH TRÌNH TRẢI NGHIỆM",
    subtitle: str = "",
    route_points: list[str] | None = None,
    stops: list[dict[str, Any]] | None = None,
    car_color: str = "#facc15",
    show_characters: bool = True,
    photos: list[str] | None = None,
    accent_color: str = "#38BDF8",
    aspect_ratio: str = "16:9",
    duration_sec: float = 4.0,
    force_rerender: bool = False,
) -> dict[str, Any]:
    """Pre-render a short 3D Three.js scene to MP4 with --concurrency=1 and disk caching."""
    tpl = str(template or "3d_title_glass").strip().lower()
    if tpl not in TEMPLATE_TO_COMP:
        tpl = "3d_title_glass"
    comp_id = TEMPLATE_TO_COMP[tpl]
    ar = "9:16" if str(aspect_ratio or "").strip() == "9:16" else "16:9"
    dur = max(2.0, min(10.0, float(duration_sec or 4.0)))
    pts = [str(x).strip() for x in (route_points or []) if str(x).strip()][:8]
    norm_stops = _normalize_stops(stops)
    norm_car_color = str(car_color or "#facc15").strip() or "#facc15"
    norm_show_chars = bool(show_characters)
    raw_photos = [str(x).strip() for x in (photos or []) if str(x).strip()][:6]
    photo_sigs: list[str] = []
    for rp in raw_photos:
        if rp.startswith(("data:image/", "http://", "https://")):
            photo_sigs.append(hashlib.sha1(rp.encode("utf-8")).hexdigest()[:10])
        else:
            pp = Path(rp) if Path(rp).is_absolute() else (PROJECT_ROOT / rp).resolve()
            if pp.exists() and pp.is_file():
                st = pp.stat()
                photo_sigs.append(f"{pp.name}:{int(st.st_mtime)}:{st.st_size}")

    spec = {
        "template": tpl,
        "title": str(title or "").strip() or "HÀNH TRÌNH TRẢI NGHIỆM",
        "subtitle": str(subtitle or "").strip(),
        "route_points": pts,
        "stops": norm_stops,
        "car_color": norm_car_color,
        "show_characters": norm_show_chars,
        "photo_sigs": photo_sigs,
        "accent_color": str(accent_color or "#38BDF8").strip(),
        "aspect_ratio": ar,
        "duration_sec": dur,
    }
    key_hash = hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    DIR_THREE_CACHE.mkdir(parents=True, exist_ok=True)
    out_mp4 = DIR_THREE_CACHE / f"{tpl}_{ar.replace(':', 'x')}_{key_hash}.mp4"
    meta_p = out_mp4.with_suffix(".json")

    if not force_rerender and out_mp4.exists() and out_mp4.stat().st_size > 8192:
        return {
            "ok": True,
            "cached": True,
            "filename": out_mp4.name,
            "path": str(out_mp4),
            "url": f"/api/three/file/{out_mp4.name}",
            **spec,
        }

    npx = _find_npx()
    if not npx:
        raise RuntimeError("Không tìm thấy npx/Node.js để render Three.js 3D.")

    props_p = DIR_THREE_CACHE / f".props_{key_hash}.json"
    props_payload = {
        "title": spec["title"],
        "subtitle": spec["subtitle"],
        "accentColor": spec["accent_color"],
        "aspectRatio": ar,
        "durationSec": dur,
    }
    if tpl == "3d_travel_map":
        props_payload["routePoints"] = pts or [s["name"] for s in norm_stops] or ["Hà Nội", "Đà Nẵng", "TP.HCM"]
        if norm_stops:
            props_payload["stops"] = norm_stops
        props_payload["carColor"] = norm_car_color
        props_payload["showCharacters"] = norm_show_chars
    elif tpl == "3d_polaroid_wall":
        encoded_photos = [u for u in (_photo_to_data_url(x) for x in raw_photos) if u]
        props_payload["photos"] = encoded_photos
    props_p.write_text(json.dumps(props_payload, ensure_ascii=False), encoding="utf-8")

    # Pre-render isolated at 1080p with --concurrency=1 to keep RAM/VRAM minimal
    browser_exe = _find_browser_executable()
    base_cmd = [
        npx,
        "remotion",
        "render",
        "src/index.ts",
        comp_id,
        str(out_mp4),
        f"--props={props_p}",
        "--codec=h264",
        "--pixel-format=yuv420p",
        "--concurrency=1",
    ]
    if browser_exe:
        base_cmd.append(f"--browser-executable={browser_exe}")
    run_kw: dict[str, Any] = {}
    try:
        from resource_governor import get_effective_limits as _rg_limits
        cflags = int(_rg_limits(is_nvenc=False).get("creationflags") or 0)
        if cflags:
            run_kw["creationflags"] = cflags
    except Exception:
        pass

    last_err = ""
    ok = False
    for gl_flag in ("--gl=angle", "--gl=swiftshader"):
        cmd = base_cmd + [gl_flag]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(DIR_REMOTION),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                **run_kw,
            )
            if proc.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 8192:
                ok = True
                break
            last_err = (proc.stderr or proc.stdout or "")[-400:]
        except Exception as exc:
            last_err = str(exc)

    props_p.unlink(missing_ok=True)
    if not ok:
        out_mp4.unlink(missing_ok=True)
        raise RuntimeError(f"Render Three.js 3D ({comp_id}) thất bại: {last_err}")

    meta_p.write_text(
        json.dumps({**spec, "created_at": int(time.time())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "cached": False,
        "filename": out_mp4.name,
        "path": str(out_mp4),
        "url": f"/api/three/file/{out_mp4.name}",
        **spec,
    }
