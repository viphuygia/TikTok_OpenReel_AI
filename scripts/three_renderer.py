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
    "3d_photo_carousel": "ThreePhotoCarousel",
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
                "show_trees": bool(meta.get("show_trees", True)),
                "camera_mode": str(meta.get("camera_mode") or "chase"),
                "map_theme": str(meta.get("map_theme") or "emerald_relief"),
                "vehicle_model": str(meta.get("vehicle_model") or ""),
                "character_model": str(meta.get("character_model") or ""),
                "landmark_model": str(meta.get("landmark_model") or ""),
                "accent_color": str(meta.get("accent_color") or "#38BDF8"),
                "role": str(meta.get("role") or "opening"),
                "aspect_ratio": str(meta.get("aspect_ratio") or "16:9"),
                "duration_sec": float(meta.get("duration_sec") or 4.0),
                "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
                "created_at": int(meta.get("created_at") or mp4.stat().st_mtime),
            }
        )
    return items


def save_uploaded_clip(
    filename: str,
    raw_bytes: bytes,
    *,
    title: str = "",
    role: str = "opening",
    aspect_ratio: str = "16:9",
) -> dict[str, Any]:
    import re

    DIR_THREE_CACHE.mkdir(parents=True, exist_ok=True)
    if len(raw_bytes) < 4096 or len(raw_bytes) > 250 * 1024 * 1024:
        raise ValueError("File video không hợp lệ hoặc vượt quá 250MB.")
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(str(filename or "clip.mp4")).stem).strip("_") or "uploaded"
    role_clean = "transition" if str(role or "").strip().lower() == "transition" else "opening"
    ar = "9:16" if str(aspect_ratio or "").strip() == "9:16" else "16:9"
    out_name = f"up_{role_clean}_{stem}_{int(time.time())}.mp4"
    out_mp4 = DIR_THREE_CACHE / out_name
    out_mp4.write_bytes(raw_bytes)

    dur = 5.0
    try:
        import longform_vlog as _lf
        ffprobe_bin = _lf.find_binary("ffprobe")
        d_val = float(_lf.probe_duration(ffprobe_bin, out_mp4) or 0.0)
        if d_val > 0.5:
            dur = round(d_val, 1)
    except Exception:
        pass

    meta = {
        "template": "uploaded_clip",
        "title": str(title or "").strip() or stem.replace("_", " "),
        "subtitle": "Upload / Gemini Video",
        "role": role_clean,
        "aspect_ratio": ar,
        "duration_sec": dur,
        "created_at": int(time.time()),
    }
    out_mp4.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "filename": out_name,
        "url": f"/api/three/file/{out_name}",
        **meta,
    }


def delete_cached_three_scene(filename: str) -> bool:
    safe = Path(str(filename or "")).name
    if not safe or not safe.lower().endswith(".mp4"):
        return False
    cache_dir = DIR_THREE_CACHE.resolve()
    mp4 = (cache_dir / safe).resolve()
    if not mp4.is_relative_to(cache_dir) or not mp4.exists() or not mp4.is_file():
        return False
    mp4.unlink(missing_ok=True)
    mp4.with_suffix(".json").unlink(missing_ok=True)
    return True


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
        row: dict[str, Any] = {"name": name, "lat": round(lat, 4), "lon": round(lon, 4), "vehicle": veh}
        if item.get("prop_model"):
            row["prop_model"] = str(item["prop_model"]).strip()
        if isinstance(item.get("prop_recipe"), dict) and isinstance(item["prop_recipe"].get("parts"), list):
            row["prop_recipe"] = item["prop_recipe"]
        out.append(row)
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
        import io
        from PIL import Image
        with Image.open(p) as im:
            im = im.convert("RGB")
            if max(im.size) > 640:
                im.thumbnail((640, 640), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
    except Exception:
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
    show_trees: bool = True,
    camera_mode: str = "chase",
    map_theme: str = "emerald_relief",
    vehicle_model: str = "",
    character_model: str = "",
    landmark_model: str = "",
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
    norm_show_trees = bool(show_trees)
    norm_cam_mode = "overview" if str(camera_mode or "").strip() == "overview" else "chase"
    norm_map_theme = str(map_theme or "emerald_relief").strip()
    if norm_map_theme not in ("emerald_relief", "satellite_dark", "warm_editorial"):
        norm_map_theme = "emerald_relief"
    norm_veh_model = str(vehicle_model or "").strip()
    norm_char_model = str(character_model or "").strip()
    norm_lm_model = str(landmark_model or "").strip()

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
        "show_trees": norm_show_trees,
        "camera_mode": norm_cam_mode,
        "map_theme": norm_map_theme,
        "vehicle_model": norm_veh_model,
        "character_model": norm_char_model,
        "landmark_model": norm_lm_model,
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
            # Resolve per-stop prop_model data URLs if any
            try:
                import three_models as _tm
                for st_row in norm_stops:
                    pm = st_row.get("prop_model")
                    if pm:
                        u = _tm.resolve_model_data_url(pm)
                        if u:
                            st_row["propModelUrl"] = u
            except Exception:
                pass
            props_payload["stops"] = norm_stops
        if raw_photos:
            encoded_travel_photos = [u for u in (_photo_to_data_url(x) for x in raw_photos[:4]) if u]
            if encoded_travel_photos:
                props_payload["photos"] = encoded_travel_photos
        props_payload["carColor"] = norm_car_color
        props_payload["showCharacters"] = norm_show_chars
        props_payload["showTrees"] = norm_show_trees
        props_payload["cameraMode"] = norm_cam_mode
        props_payload["mapTheme"] = norm_map_theme
        # Fetch real OSRM driving polyline for car legs + real satellite/map tile texture
        try:
            import vn_geo as _vg
            if len(norm_stops) >= 2:
                road_segments: list[dict[str, Any]] = []
                for idx_s in range(len(norm_stops) - 1):
                    a, b = norm_stops[idx_s], norm_stops[idx_s + 1]
                    veh = a.get("vehicle") or "car"
                    if veh == "car":
                        poly = _vg.fetch_osrm_road_route(a["lat"], a["lon"], b["lat"], b["lon"], max_points=55)
                    else:
                        poly = [[a["lat"], a["lon"]], [b["lat"], b["lon"]]]
                    road_segments.append({"vehicle": veh, "points": poly})
                props_payload["roadSegments"] = road_segments
        except Exception:
            pass
        try:
            import three_models as _tm
            if norm_veh_model:
                u = _tm.resolve_model_data_url(norm_veh_model)
                if u:
                    props_payload["vehicleModelUrl"] = u
            if norm_char_model:
                u = _tm.resolve_model_data_url(norm_char_model)
                if u:
                    props_payload["characterModelUrl"] = u
            if norm_lm_model:
                u = _tm.resolve_model_data_url(norm_lm_model)
                if u:
                    props_payload["landmarkModelUrl"] = u
        except Exception:
            pass
    elif tpl in ("3d_polaroid_wall", "3d_photo_carousel"):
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
        print(f"[3D Render] Đang render {comp_id} ({ar}, {dur}s) với {gl_flag}...", flush=True)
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
                print(f"[3D Render] Thành công: {out_mp4.name} ({out_mp4.stat().st_size} bytes)", flush=True)
                ok = True
                break
            last_err = (proc.stderr or proc.stdout or "")[-600:]
            print(f"[3D Render WARN] {gl_flag} thất bại (code={proc.returncode}): {last_err}", flush=True)
        except Exception as exc:
            last_err = str(exc)
            print(f"[3D Render WARN] {gl_flag} exception: {last_err}", flush=True)

    props_p.unlink(missing_ok=True)
    if not ok:
        out_mp4.unlink(missing_ok=True)
        print(f"[3D Render ERROR] Render Three.js 3D ({comp_id}) thất bại: {last_err}", flush=True)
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
