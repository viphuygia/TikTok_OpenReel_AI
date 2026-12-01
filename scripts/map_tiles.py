"""Real Satellite & Cartographic Map Tile Stitcher for Three.js Vietnam 3D Map."""

from __future__ import annotations

import base64
import io
import math
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIR_THREE_CACHE = PROJECT_ROOT / "assets" / "3d_cache"

# Bounding box covering mainland Vietnam + Phu Quoc + Hoang Sa + Truong Sa
VN_TILE_ZOOM = 6
VN_MIN_LON, VN_MAX_LON = 101.25, 118.125
VN_MIN_LAT, VN_MAX_LAT = 5.615, 24.527

TILE_URLS = {
    "emerald_relief": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "satellite_dark": "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png",
    "warm_editorial": "https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png",
}


def _deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def _num2deg(xtile: float, ytile: float, zoom: int) -> tuple[float, float]:
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * ytile / n)))
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg


def get_vietnam_map_texture(theme: str = "emerald_relief") -> dict[str, Any]:
    """Download once & cache a stitched real-world map texture covering Vietnam + Hoang Sa + Truong Sa."""
    t_key = theme if theme in TILE_URLS else "emerald_relief"
    DIR_THREE_CACHE.mkdir(parents=True, exist_ok=True)
    cache_jpg = DIR_THREE_CACHE / f"vn_tiles_{t_key}_z{VN_TILE_ZOOM}.jpg"

    x_min, y_min = _deg2num(24.0, 101.8, VN_TILE_ZOOM)
    x_max, y_max = _deg2num(7.0, 116.8, VN_TILE_ZOOM)
    cols = max(1, x_max - x_min + 1)
    rows = max(1, y_max - y_min + 1)

    top_lat, left_lon = _num2deg(x_min, y_min, VN_TILE_ZOOM)
    bot_lat, right_lon = _num2deg(x_max + 1, y_max + 1, VN_TILE_ZOOM)

    if not cache_jpg.exists() or cache_jpg.stat().st_size < 16384:
        canvas = Image.new("RGB", (cols * 256, rows * 256), (8, 28, 48))
        tpl = TILE_URLS[t_key]
        for ix, tx in enumerate(range(x_min, x_max + 1)):
            for iy, ty in enumerate(range(y_min, y_max + 1)):
                url = tpl.format(z=VN_TILE_ZOOM, x=tx, y=ty)
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        tile_img = Image.open(io.BytesIO(resp.read())).convert("RGB")
                        canvas.paste(tile_img, (ix * 256, iy * 256))
                except Exception:
                    pass
        canvas.save(cache_jpg, format="JPEG", quality=90)

    b64 = base64.b64encode(cache_jpg.read_bytes()).decode("ascii")
    return {
        "data_url": f"data:image/jpeg;base64,{b64}",
        "bounds": {
            "minLon": round(left_lon, 5),
            "maxLon": round(right_lon, 5),
            "minLat": round(bot_lat, 5),
            "maxLat": round(top_lat, 5),
        },
    }
