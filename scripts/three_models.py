"""Reusable 3D Model Library Manager (.glb / .gltf) for Studio 3D."""

from __future__ import annotations

import base64
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIR_THREE_MODELS = PROJECT_ROOT / "assets" / "3d_models"
CATEGORIES = ("vehicles", "characters", "landmarks", "props")

# Curated open-source CC0 / Khronos sample models that can be downloaded in 1 click on any machine
PRESET_MODELS: list[dict[str, Any]] = [
    {
        "id": "khronos_cesium_milk_truck",
        "category": "vehicles",
        "name": "Xe tải du lịch / Van (Khronos)",
        "filename": "tour_van.glb",
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/CesiumMilkTruck/glTF-Binary/CesiumMilkTruck.glb",
        "source": "Khronos glTF Samples (Apache-2.0)",
    },
    {
        "id": "khronos_cesium_man",
        "category": "characters",
        "name": "Nhân vật du lịch (CesiumMan)",
        "filename": "traveler_man.glb",
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/CesiumMan/glTF-Binary/CesiumMan.glb",
        "source": "Khronos glTF Samples (Apache-2.0)",
    },
    {
        "id": "khronos_fox",
        "category": "characters",
        "name": "Linh vật Cáo 3D (Fox)",
        "filename": "fox_mascot.glb",
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/Fox/glTF-Binary/Fox.glb",
        "source": "Khronos glTF Samples (CC0)",
    },
    {
        "id": "khronos_avocado",
        "category": "props",
        "name": "Đặc sản Trái Bơ (Đà Lạt / Đắk Lắk)",
        "filename": "avocado_prop.glb",
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/Avocado/glTF-Binary/Avocado.glb",
        "source": "Khronos glTF Samples (CC0)",
    },
]


def ensure_model_dirs() -> None:
    DIR_THREE_MODELS.mkdir(parents=True, exist_ok=True)
    for cat in CATEGORIES:
        (DIR_THREE_MODELS / cat).mkdir(parents=True, exist_ok=True)


def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(str(name or "")).name).strip("._")
    if not stem:
        stem = "model.glb"
    if not stem.lower().endswith((".glb", ".gltf")):
        stem += ".glb"
    return stem


def list_three_models() -> dict[str, Any]:
    ensure_model_dirs()
    installed: list[dict[str, Any]] = []
    for cat in CATEGORIES:
        cat_dir = DIR_THREE_MODELS / cat
        for fp in sorted(cat_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if fp.is_file() and fp.suffix.lower() in (".glb", ".gltf"):
                installed.append(
                    {
                        "id": f"{cat}/{fp.name}",
                        "category": cat,
                        "filename": fp.name,
                        "name": fp.stem.replace("_", " ").title(),
                        "size_kb": round(fp.stat().st_size / 1024.0, 1),
                    }
                )
    installed_ids = {f"{x['category']}/{x['filename']}" for x in installed}
    presets = [
        {**p, "installed": f"{p['category']}/{p['filename']}" in installed_ids}
        for p in PRESET_MODELS
    ]
    return {"installed": installed, "presets": presets}


def save_uploaded_model(category: str, filename: str, raw_bytes: bytes) -> dict[str, Any]:
    ensure_model_dirs()
    cat = category if category in CATEGORIES else "props"
    safe = _safe_filename(filename)
    if len(raw_bytes) < 64 or len(raw_bytes) > 40 * 1024 * 1024:
        raise ValueError("File model 3D không hợp lệ hoặc vượt quá 40MB.")
    dst = (DIR_THREE_MODELS / cat / safe).resolve()
    dst.write_bytes(raw_bytes)
    return {
        "ok": True,
        "id": f"{cat}/{safe}",
        "category": cat,
        "filename": safe,
        "size_kb": round(len(raw_bytes) / 1024.0, 1),
    }


def download_preset_model(preset_id: str) -> dict[str, Any]:
    ensure_model_dirs()
    preset = next((p for p in PRESET_MODELS if p["id"] == preset_id), None)
    if not preset:
        raise ValueError(f"Không tìm thấy preset model: {preset_id}")
    req = urllib.request.Request(preset["url"], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = resp.read()
    return save_uploaded_model(preset["category"], preset["filename"], raw)


def delete_three_model(category: str, filename: str) -> bool:
    if category not in CATEGORIES:
        return False
    safe = Path(filename).name
    fp = (DIR_THREE_MODELS / category / safe).resolve()
    cat_root = (DIR_THREE_MODELS / category).resolve()
    if not fp.is_relative_to(cat_root) or not fp.exists() or not fp.is_file():
        return False
    fp.unlink(missing_ok=True)
    return True


def resolve_model_data_url(model_id: str) -> str | None:
    s = str(model_id or "").strip()
    if not s or "/" not in s:
        return None
    cat, fn = s.split("/", 1)
    if cat not in CATEGORIES:
        return None
    fp = (DIR_THREE_MODELS / cat / Path(fn).name).resolve()
    if not fp.exists() or not fp.is_file():
        return None
    try:
        mime = "model/gltf-binary" if fp.suffix.lower() == ".glb" else "model/gltf+json"
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except Exception:
        return None


def _guess_category_from_pack(pack: str, filename: str) -> str:
    txt = f"{pack} {filename}".lower()
    if any(k in txt for k in ("car", "truck", "van", "bus", "plane", "ship", "boat", "train", "bike", "watercraft", "vehicle")):
        return "vehicles"
    if any(k in txt for k in ("character", "person", "human", "man", "woman", "mini-character")):
        return "characters"
    if any(k in txt for k in ("city", "building", "castle", "tower", "bridge", "house", "temple", "suburban", "commercial")):
        return "landmarks"
    return "props"


def _load_kenney_index() -> list[dict[str, str]]:
    import time

    ensure_model_dirs()
    idx_p = DIR_THREE_MODELS / ".kenney_index.json"
    if idx_p.exists() and (time.time() - idx_p.stat().st_mtime) < 86400:
        try:
            raw = json.loads(idx_p.read_text(encoding="utf-8"))
            if isinstance(raw, list) and len(raw) > 50:
                return raw
        except Exception:
            pass

    url = "https://api.github.com/repos/shorepine/kenney/git/trees/main?recursive=1"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items: list[dict[str, str]] = []
    for node in data.get("tree") or []:
        p = str(node.get("path") or "")
        if not p.lower().endswith(".glb"):
            continue
        parts = p.split("/")
        pack = parts[1] if len(parts) >= 3 and parts[0] == "3d" else parts[0]
        fn = parts[-1]
        items.append(
            {
                "path": p,
                "pack": pack,
                "filename": fn,
                "category": _guess_category_from_pack(pack, fn),
            }
        )
    idx_p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return items


def browse_remote_catalog(
    *,
    query: str = "",
    pack: str = "",
    page: int = 1,
    page_size: int = 24,
) -> dict[str, Any]:
    items = _load_kenney_index()
    packs = sorted({x["pack"] for x in items})
    q = str(query or "").strip().lower()
    pk = str(pack or "").strip().lower()
    filtered = [
        x
        for x in items
        if (not pk or x["pack"].lower() == pk)
        and (not q or q in x["filename"].lower() or q in x["pack"].lower())
    ]
    total = len(filtered)
    p_sz = max(6, min(60, int(page_size or 24)))
    pg = max(1, int(page or 1))
    start = (pg - 1) * p_sz
    slice_items = filtered[start : start + p_sz]

    installed_set = {
        f"{m['category']}/{m['filename']}" for m in list_three_models().get("installed", [])
    }
    out_items = [
        {**x, "installed": f"{x['category']}/{x['filename']}" in installed_set}
        for x in slice_items
    ]
    return {
        "ok": True,
        "total_catalog": len(items),
        "total_matched": total,
        "page": pg,
        "page_size": p_sz,
        "packs": packs,
        "items": out_items,
    }


def download_remote_catalog_model(remote_path: str, category: str = "") -> dict[str, Any]:
    clean_p = str(remote_path or "").strip().lstrip("/")
    if not clean_p or ".." in clean_p or not clean_p.lower().endswith(".glb"):
        raise ValueError("Đường dẫn model không hợp lệ.")
    fn = Path(clean_p).name
    cat = category if category in CATEGORIES else _guess_category_from_pack(clean_p, fn)
    url = f"https://raw.githubusercontent.com/shorepine/kenney/main/{urllib.request.quote(clean_p, safe='/')}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return save_uploaded_model(cat, fn, raw)


def get_catalog_packs_summary() -> list[str]:
    try:
        items = _load_kenney_index()
        return sorted({x["pack"] for x in items})
    except Exception:
        return []


def fetch_model_by_keyword(keyword: str, category: str = "") -> str:
    """Search the 4800+ CC0 index for a keyword and download 1 matching GLB on-demand."""
    kw = str(keyword or "").strip().lower()
    if not kw:
        return ""
    try:
        items = _load_kenney_index()
    except Exception:
        return ""
    tokens = [t for t in re.split(r"[^a-z0-9]+", kw) if t]
    if not tokens:
        return ""
    best = None
    best_score = 0
    for it in items:
        hay = f"{it['pack']} {it['filename']}".lower()
        sc = sum(1 for t in tokens if t in hay)
        if sc > best_score:
            best_score = sc
            best = it
    if not best or best_score == 0:
        return ""
    try:
        cat = category if category in CATEGORIES else best["category"]
        res = download_remote_catalog_model(best["path"], category=cat)
        return str(res.get("id") or "")
    except Exception:
        return ""


def auto_pick_and_fetch_models(brief_text: str) -> dict[str, str]:
    """On-demand fetch 1-2 relevant GLB models based on brief keywords (no bulk download)."""
    txt = str(brief_text or "").lower()
    out: dict[str, str] = {"vehicle_model": "", "landmark_model": ""}
    if not txt:
        return out
    try:
        items = _load_kenney_index()
    except Exception:
        return out

    def _pick_and_dl(keywords: tuple[str, ...], cat: str) -> str:
        for kw in keywords:
            for it in items:
                fn_low = it["filename"].lower()
                pk_low = it["pack"].lower()
                if kw in fn_low or kw in pk_low:
                    try:
                        res = download_remote_catalog_model(it["path"], category=cat)
                        return str(res.get("id") or "")
                    except Exception:
                        return ""
        return ""

    if any(k in txt for k in ("cano", "tàu", "du thuyền", "thuyền", "phú quốc", "đảo")):
        out["vehicle_model"] = _pick_and_dl(("boat", "ship", "watercraft"), "vehicles")
    elif any(k in txt for k in ("xe máy", "motor", "phượt")):
        out["vehicle_model"] = _pick_and_dl(("motorcycle", "scooter", "bike"), "vehicles")
    elif any(k in txt for k in ("suv", "bán tải", "camping", "cắm trại")):
        out["vehicle_model"] = _pick_and_dl(("suv", "truck", "van"), "vehicles")

    if any(k in txt for k in ("cà phê", "coffee", "trà")):
        out["landmark_model"] = _pick_and_dl(("coffee", "cup", "mug"), "props")
    elif any(k in txt for k in ("cắm trại", "lều", "rừng", "đà lạt")):
        out["landmark_model"] = _pick_and_dl(("tent", "campfire", "pine"), "props")
    return out
