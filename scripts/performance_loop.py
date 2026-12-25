"""Closed-loop performance tracker feeding real TikTok/Shopee metrics back into hook & vibe selection."""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PERF_LOG_PATH = PROJECT_ROOT / "channel_performance_log.json"
_LOCK = threading.Lock()
_MAX_RECORDS = 500
VALID_PLATFORMS = ("tiktok_shop", "shopee", "tiktok_vlog", "reels")


def _read_records() -> list[dict[str, Any]]:
    try:
        if not PERF_LOG_PATH.is_file():
            return []
        data = json.loads(PERF_LOG_PATH.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return [r for r in data["records"] if isinstance(r, dict)]
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    except Exception:
        pass
    return []


def _write_records(records: list[dict[str, Any]]) -> None:
    PERF_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    trimmed = records[-_MAX_RECORDS:]
    tmp = PERF_LOG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"records": trimmed}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PERF_LOG_PATH)


def compute_performance_score(
    *,
    views: int,
    avg_watch_sec: float,
    duration_sec: float,
    ctr_pct: float,
    orders: int,
) -> float:
    """Compute a 0..100 composite viral + conversion score."""
    dur = max(1.0, float(duration_sec or 1.0))
    watch_ratio = max(0.0, min(1.2, float(avg_watch_sec or 0.0) / dur))
    watch_pts = min(45.0, watch_ratio * 45.0)
    ctr_pts = max(0.0, min(30.0, float(ctr_pct or 0.0) * 3.0))
    view_pts = max(0.0, min(15.0, math.log10(max(0, int(views or 0)) + 1) * 3.0))
    order_pts = max(0.0, min(10.0, float(orders or 0) * 1.25))
    return round(min(100.0, watch_pts + ctr_pts + view_pts + order_pts), 1)


def record_performance(entry: dict[str, Any]) -> dict[str, Any]:
    """Validate, score, and persist a video performance record."""
    if not isinstance(entry, dict):
        raise ValueError("Dữ liệu hiệu suất không hợp lệ.")
    platform = str(entry.get("platform") or "tiktok_shop").strip().lower()
    if platform not in VALID_PLATFORMS:
        raise ValueError(f"Platform phải thuộc {VALID_PLATFORMS}.")
    output_name = str(entry.get("output_name") or "").strip()[:180]
    project_id = str(entry.get("project_id") or "").strip()[:120]
    vibe = str(entry.get("vibe") or "").strip().lower()[:60]
    hook_formula = str(entry.get("hook_formula") or "").strip().lower()[:60]
    views = max(0, int(entry.get("views") or 0))
    avg_watch_sec = max(0.0, float(entry.get("avg_watch_sec") or 0.0))
    duration_sec = max(1.0, float(entry.get("duration_sec") or 30.0))
    ctr_pct = max(0.0, min(100.0, float(entry.get("ctr_pct") or 0.0)))
    orders = max(0, int(entry.get("orders") or 0))
    notes = str(entry.get("notes") or "").strip()[:300]
    if not vibe and not hook_formula and not output_name:
        raise ValueError("Cần ít nhất output_name, vibe hoặc hook_formula.")

    score = compute_performance_score(
        views=views,
        avg_watch_sec=avg_watch_sec,
        duration_sec=duration_sec,
        ctr_pct=ctr_pct,
        orders=orders,
    )
    record = {
        "output_name": output_name,
        "project_id": project_id,
        "platform": platform,
        "vibe": vibe,
        "hook_formula": hook_formula,
        "views": views,
        "avg_watch_sec": round(avg_watch_sec, 2),
        "duration_sec": round(duration_sec, 2),
        "watch_ratio_pct": round(min(150.0, (avg_watch_sec / duration_sec) * 100.0), 1),
        "ctr_pct": round(ctr_pct, 2),
        "orders": orders,
        "score": score,
        "notes": notes,
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with _LOCK:
        records = _read_records()
        records.append(record)
        _write_records(records)
    return record


def get_performance_insights(vibe: str = "", platform: str = "", limit: int = 5) -> dict[str, Any]:
    """Summarize top-performing vibes and hook formulas from recorded real metrics."""
    lim = max(1, min(20, int(limit or 5)))
    v_filter = str(vibe or "").strip().lower()
    p_filter = str(platform or "").strip().lower()
    with _LOCK:
        all_rows = _read_records()
    rows = [
        r for r in all_rows
        if (not v_filter or str(r.get("vibe") or "").lower() == v_filter)
        and (not p_filter or str(r.get("platform") or "").lower() == p_filter)
    ]
    if not rows:
        return {
            "total_records": 0,
            "top_vibes": [],
            "top_hooks": [],
            "recent": [],
            "recommendation": "Chưa có dữ liệu hiệu suất thật. Sau khi đăng video, gửi view/watch time/CTR để AI tự ưu tiên hook thắng cuộc.",
        }

    def _rank_group(field: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[float]] = {}
        orders_map: dict[str, int] = {}
        for r in rows:
            key = str(r.get(field) or "").strip()
            if not key:
                continue
            buckets.setdefault(key, []).append(float(r.get("score") or 0.0))
            orders_map[key] = orders_map.get(key, 0) + int(r.get("orders") or 0)
        ranked = [
            {
                field: k,
                "avg_score": round(sum(vals) / len(vals), 1),
                "samples": len(vals),
                "orders": orders_map.get(k, 0),
            }
            for k, vals in buckets.items()
        ]
        ranked.sort(key=lambda x: (x["avg_score"], x["orders"], x["samples"]), reverse=True)
        return ranked[:lim]

    top_vibes = _rank_group("vibe")
    top_hooks = _rank_group("hook_formula")
    parts = []
    if top_vibes:
        parts.append(f"Vibe mạnh nhất: {top_vibes[0]['vibe']} ({top_vibes[0]['avg_score']}đ)")
    if top_hooks:
        parts.append(f"Hook thắng cuộc: {top_hooks[0]['hook_formula']} ({top_hooks[0]['avg_score']}đ)")
    rec = " · ".join(parts) if parts else "Tiếp tục ghi nhận thêm video để AI tinh chỉnh."
    return {
        "total_records": len(rows),
        "top_vibes": top_vibes,
        "top_hooks": top_hooks,
        "recent": list(reversed(rows[-lim:])),
        "recommendation": rec,
    }


def get_top_hooks_for_vibe(vibe: str, limit: int = 2, min_score: float = 55.0) -> list[str]:
    """Return winning hook_formula IDs for a vibe (or globally if vibe has none)."""
    v_k = str(vibe or "").strip().lower()
    info = get_performance_insights(vibe=v_k, limit=max(4, limit * 2)) if v_k else {"top_hooks": []}
    winners = [r["hook_formula"] for r in info.get("top_hooks") or [] if float(r.get("avg_score") or 0) >= min_score]
    if not winners and v_k:
        global_info = get_performance_insights(limit=max(4, limit * 2))
        winners = [r["hook_formula"] for r in global_info.get("top_hooks") or [] if float(r.get("avg_score") or 0) >= min_score]
    return winners[:limit]
