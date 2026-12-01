"""Vietnam Geographic Coordinates, Landmarks, and 3-Tier Place Resolver (Static + Cache + AI)."""

from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FILE_GEO_CACHE = PROJECT_ROOT / "assets" / "vn_geo_cache.json"
_LOCK = threading.Lock()

# Recognizable Vietnam S-shape mainland coastline (lon, lat)
VN_MAINLAND_COORDS: list[list[float]] = [
    [105.32, 23.36], [106.25, 22.95], [107.12, 22.45], [107.96, 21.52],
    [107.30, 21.12], [106.72, 20.85], [106.45, 20.25], [105.92, 19.80],
    [105.77, 18.67], [106.45, 18.02], [106.62, 17.47], [107.18, 16.95],
    [107.60, 16.65], [108.25, 16.07], [108.55, 15.65], [108.90, 15.12],
    [109.22, 14.20], [109.23, 13.78], [109.32, 12.90], [109.20, 12.24],
    [109.18, 11.58], [108.65, 11.15], [108.10, 10.93], [107.55, 10.60],
    [107.08, 10.35], [106.78, 10.42], [106.42, 9.75], [105.85, 9.18],
    [105.15, 8.62], [104.73, 8.60], [104.88, 9.18], [105.08, 10.01],
    [104.48, 10.38], [105.12, 10.82], [105.88, 11.12], [105.90, 11.58],
    [106.62, 11.98], [107.55, 12.65], [107.60, 13.55], [107.58, 14.65],
    [107.32, 15.60], [106.58, 16.62], [105.78, 17.55], [105.15, 18.55],
    [104.10, 19.40], [104.45, 20.42], [103.55, 20.95], [102.65, 21.42],
    [102.18, 22.38], [103.05, 22.65], [103.97, 22.49], [104.95, 22.98],
]

VN_ISLAND_CLUSTERS: dict[str, Any] = {
    "phu_quoc": {"name": "Phú Quốc", "lat": 10.22, "lon": 103.96, "radius": 0.22},
    "con_dao": {"name": "Côn Đảo", "lat": 8.68, "lon": 106.60, "radius": 0.12},
    "ly_son": {"name": "Lý Sơn", "lat": 15.38, "lon": 109.12, "radius": 0.08},
    "hoang_sa": {
        "name": "Quần đảo Hoàng Sa",
        "lat": 16.53,
        "lon": 111.62,
        "islands": [
            [111.62, 16.53], [112.33, 16.84], [112.73, 16.67], [111.20, 16.45], [112.26, 16.05]
        ],
    },
    "truong_sa": {
        "name": "Quần đảo Trường Sa",
        "lat": 10.15,
        "lon": 114.20,
        "islands": [
            [111.92, 8.64], [114.36, 10.72], [114.28, 9.72], [113.84, 10.18],
            [115.82, 10.74], [114.68, 8.85], [112.88, 9.52],
        ],
    },
}

# Built-in dictionary of major Vietnamese provinces, cities & popular travel spots
VN_PLACES_DB: dict[str, tuple[float, float, str]] = {
    "ha noi": (21.0285, 105.8542, "Hà Nội"),
    "sai gon": (10.7769, 106.7009, "TP.HCM"),
    "tp hcm": (10.7769, 106.7009, "TP.HCM"),
    "tphcm": (10.7769, 106.7009, "TP.HCM"),
    "ho chi minh": (10.7769, 106.7009, "TP.HCM"),
    "da nang": (16.0544, 108.2022, "Đà Nẵng"),
    "hue": (16.4637, 107.5909, "Huế"),
    "hoi an": (15.8801, 108.3380, "Hội An"),
    "ngu hanh son": (16.0025, 108.2636, "Ngũ Hành Sơn"),
    "deo hai van": (16.1886, 108.1306, "Đèo Hải Vân"),
    "ba na hills": (15.9977, 107.9881, "Bà Nà Hills"),
    "quang nam": (15.5394, 108.0191, "Quảng Nam"),
    "quang tri": (16.7403, 107.1855, "Quảng Trị"),
    "quang binh": (17.4689, 106.6223, "Quảng Bình"),
    "phong nha": (17.5912, 106.2833, "Phong Nha"),
    "vinh": (18.6796, 105.6813, "Vinh"),
    "thanh hoa": (19.8067, 105.7852, "Thanh Hóa"),
    "ninh binh": (20.2506, 105.9745, "Ninh Bình"),
    "hai phong": (20.8449, 106.6881, "Hải Phòng"),
    "ha long": (20.9599, 107.0425, "Hạ Long"),
    "sa pa": (22.3364, 103.8438, "Sa Pa"),
    "sapa": (22.3364, 103.8438, "Sa Pa"),
    "ha giang": (22.8233, 104.9836, "Hà Giang"),
    "cao bang": (22.6657, 106.2579, "Cao Bằng"),
    "moc chau": (20.8453, 104.6422, "Mộc Châu"),
    "da lat": (11.9404, 108.4583, "Đà Lạt"),
    "nha trang": (12.2388, 109.1967, "Nha Trang"),
    "cam ranh": (11.9214, 109.1591, "Cam Ranh"),
    "quy nhon": (13.7830, 109.2197, "Quy Nhơn"),
    "phu yen": (13.0882, 109.0929, "Phú Yên"),
    "phan thiet": (10.9289, 108.1021, "Phan Thiết"),
    "mui ne": (10.9333, 108.2833, "Mũi Né"),
    "vung tau": (10.3460, 107.0843, "Vũng Tàu"),
    "phuoc hai": (10.4211, 107.3025, "Phước Hải"),
    "ho tram": (10.4714, 107.4419, "Hồ Tràm"),
    "long hai": (10.3867, 107.2347, "Long Hải"),
    "can gio": (10.4114, 106.9547, "Cần Giờ"),
    "can tho": (10.0452, 105.7469, "Cần Thơ"),
    "long an": (10.5359, 106.4050, "Long An"),
    "can giuoc": (10.6086, 106.6708, "Cần Giuộc"),
    "my tho": (10.3600, 106.3600, "Mỹ Tho"),
    "ben tre": (10.2434, 106.3756, "Bến Tre"),
    "ca mau": (9.1768, 105.1524, "Cà Mau"),
    "phu quoc": (10.2899, 103.9840, "Phú Quốc"),
    "con dao": (8.6833, 106.6000, "Côn Đảo"),
    "buon ma thuot": (12.6667, 108.0500, "Buôn Ma Thuột"),
    "pleiku": (13.9833, 108.0000, "Pleiku"),
    "hoang sa": (16.5300, 111.6200, "Hoàng Sa"),
    "truong sa": (10.1500, 114.2000, "Trường Sa"),
}


def _strip_accents(text: str) -> str:
    s = str(text or "").strip().lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _load_geo_cache() -> dict[str, dict[str, Any]]:
    with _LOCK:
        if FILE_GEO_CACHE.exists():
            try:
                raw = json.loads(FILE_GEO_CACHE.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    return raw
            except Exception:
                pass
        return {}


def _save_geo_cache(cache: dict[str, dict[str, Any]]) -> None:
    with _LOCK:
        FILE_GEO_CACHE.parent.mkdir(parents=True, exist_ok=True)
        FILE_GEO_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_place_coords(
    name: str,
    *,
    agy_caller: Any = None,
) -> dict[str, Any]:
    """Resolve a Vietnamese place name to (lat, lon) via Static DB -> Cache -> AI fallback."""
    clean_name = str(name or "").strip()
    norm = _strip_accents(clean_name)
    if not norm:
        return {"name": "Việt Nam", "lat": 16.0544, "lon": 108.2022, "source": "default"}

    # 1. Static DB exact or substring match
    if norm in VN_PLACES_DB:
        lat, lon, disp = VN_PLACES_DB[norm]
        return {"name": clean_name or disp, "lat": lat, "lon": lon, "source": "db"}
    for k, (lat, lon, disp) in VN_PLACES_DB.items():
        if k in norm or norm in k:
            return {"name": clean_name or disp, "lat": lat, "lon": lon, "source": "db_match"}

    # 2. Local cache
    cache = _load_geo_cache()
    if norm in cache:
        c = cache[norm]
        return {
            "name": clean_name or str(c.get("name") or clean_name),
            "lat": float(c["lat"]),
            "lon": float(c["lon"]),
            "source": "cache",
        }

    # 3. AI lookup for any unknown Vietnamese town/bridge/landmark
    if callable(agy_caller):
        try:
            prompt = (
                f"Cho biết tọa độ GPS (vĩ độ lat, kinh độ lon) chính xác tại Việt Nam của địa danh: \"{clean_name}\".\n"
                "Trả về DUY NHẤT JSON: {\"lat\": <số thực 8.4..23.4>, \"lon\": <số thực 102.1..116.5>}"
            )
            raw = str(agy_caller(prompt) or "").strip()
            m = re.search(r"\{[\s\S]*?\}", raw)
            if m:
                obj = json.loads(m.group(0))
                lat = float(obj.get("lat"))
                lon = float(obj.get("lon"))
                if 8.2 <= lat <= 23.6 and 102.0 <= lon <= 117.0:
                    cache[norm] = {"name": clean_name, "lat": round(lat, 4), "lon": round(lon, 4)}
                    _save_geo_cache(cache)
                    return {"name": clean_name, "lat": round(lat, 4), "lon": round(lon, 4), "source": "ai_geo"}
        except Exception:
            pass

    # Deterministic fallback inside central Vietnam if offline
    h = sum(ord(c) for c in norm)
    lat = 10.5 + ((h % 110) / 10.0)
    lon = 106.0 + (((h // 7) % 30) / 10.0)
    return {"name": clean_name, "lat": round(lat, 4), "lon": round(lon, 4), "source": "fallback"}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))))


def fetch_osrm_road_route(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    max_points: int = 55,
) -> list[list[float]]:
    """Fetch real driving road polyline (lat, lon) via OSRM OpenStreetMap with local cache."""
    import urllib.request

    cache_key = f"osrm:{round(lat1,3)},{round(lon1,3)}->{round(lat2,3)},{round(lon2,3)}"
    cache = _load_geo_cache()
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and isinstance(cached.get("pts"), list) and len(cached["pts"]) >= 2:
        return cached["pts"]

    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{lon1:.5f},{lat1:.5f};{lon2:.5f},{lat2:.5f}?overview=full&geometries=geojson"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        routes = data.get("routes") or []
        if routes:
            coords = (routes[0].get("geometry") or {}).get("coordinates") or []
            if len(coords) >= 2:
                pts = [[round(float(c[1]), 4), round(float(c[0]), 4)] for c in coords]
                if len(pts) > max_points:
                    step = (len(pts) - 1) / float(max_points - 1)
                    pts = [pts[int(round(i * step))] for i in range(max_points)]
                cache[cache_key] = {"pts": pts}
                _save_geo_cache(cache)
                return pts
    except Exception:
        pass
    return [[round(lat1, 4), round(lon1, 4)], [round(lat2, 4), round(lon2, 4)]]
