"""Resource Governor: CPU/GPU/VRAM throttling, safe VRAM reserve, and day/night scheduling."""

from __future__ import annotations

import datetime as _dt
import gc
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FILE_RESOURCE_PROFILE = PROJECT_ROOT / "resource_profile.json"
_LOCK = threading.Lock()

DEFAULT_PROFILE: dict[str, Any] = {
    "mode": "balanced",  # "eco" | "balanced" | "turbo" | "schedule"
    "eco_start_hour": 8,
    "turbo_start_hour": 22,
    "vram_reserve_mb": 1800,
}


def load_resource_profile() -> dict[str, Any]:
    with _LOCK:
        prof = dict(DEFAULT_PROFILE)
        if FILE_RESOURCE_PROFILE.exists():
            try:
                raw = json.loads(FILE_RESOURCE_PROFILE.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    mode = str(raw.get("mode") or "balanced").strip().lower()
                    if mode in ("eco", "balanced", "turbo", "schedule"):
                        prof["mode"] = mode
                    prof["eco_start_hour"] = max(0, min(23, int(raw.get("eco_start_hour", 8))))
                    prof["turbo_start_hour"] = max(0, min(23, int(raw.get("turbo_start_hour", 22))))
                    prof["vram_reserve_mb"] = max(1024, min(4096, int(raw.get("vram_reserve_mb", 1800))))
            except Exception:
                pass
        return prof


def save_resource_profile(updates: dict[str, Any]) -> dict[str, Any]:
    cur = load_resource_profile()
    if "mode" in updates:
        m = str(updates.get("mode") or "").strip().lower()
        if m in ("eco", "balanced", "turbo", "schedule"):
            cur["mode"] = m
    if "eco_start_hour" in updates and updates["eco_start_hour"] is not None:
        cur["eco_start_hour"] = max(0, min(23, int(updates["eco_start_hour"])))
    if "turbo_start_hour" in updates and updates["turbo_start_hour"] is not None:
        cur["turbo_start_hour"] = max(0, min(23, int(updates["turbo_start_hour"])))
    if "vram_reserve_mb" in updates and updates["vram_reserve_mb"] is not None:
        cur["vram_reserve_mb"] = max(1024, min(4096, int(updates["vram_reserve_mb"])))
    with _LOCK:
        FILE_RESOURCE_PROFILE.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur


def resolve_effective_mode(prof: dict[str, Any] | None = None, now_hour: int | None = None) -> str:
    p = prof or load_resource_profile()
    mode = str(p.get("mode") or "balanced").strip().lower()
    if mode != "schedule":
        return mode if mode in ("eco", "balanced", "turbo") else "balanced"

    hr = _dt.datetime.now().hour if now_hour is None else int(now_hour) % 24
    eco_h = int(p.get("eco_start_hour", 8))
    turbo_h = int(p.get("turbo_start_hour", 22))
    if eco_h == turbo_h:
        return "balanced"
    if eco_h < turbo_h:
        # e.g. 08:00..21:59 -> eco, 22:00..07:59 -> turbo
        return "eco" if (eco_h <= hr < turbo_h) else "turbo"
    # Overnight eco window (e.g. 22:00..06:00)
    return "eco" if (hr >= eco_h or hr < turbo_h) else "turbo"


def get_gpu_vram_info() -> dict[str, int | bool]:
    """Query live free/total GPU VRAM (MB) via nvidia-smi."""
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if res.returncode == 0 and res.stdout:
            first = res.stdout.strip().splitlines()[0]
            parts = [int(x.strip()) for x in first.split(",")[:2]]
            if len(parts) == 2 and parts[1] > 0:
                return {"available": True, "free_mb": parts[0], "total_mb": parts[1]}
    except Exception:
        pass
    return {"available": False, "free_mb": 0, "total_mb": 0}


def release_gpu_vram() -> None:
    """Free unused Python / PyTorch CUDA cached VRAM between heavy steps."""
    try:
        gc.collect()
    except Exception:
        pass
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def get_effective_limits(
    *,
    target_max_dim: int = 1920,
    is_nvenc: bool = True,
    now_hour: int | None = None,
) -> dict[str, Any]:
    """Compute safe CPU/GPU/VRAM concurrency & priority limits for the current mode."""
    prof = load_resource_profile()
    eff_mode = resolve_effective_mode(prof, now_hour=now_hour)
    vram = get_gpu_vram_info() if is_nvenc else {"available": False, "free_mb": 0, "total_mb": 0}
    reserve_mb = int(prof.get("vram_reserve_mb", 1800))
    cpu_cnt = max(2, int(os.cpu_count() or 4))
    is_4k = int(target_max_dim or 1920) >= 3000

    below_normal = 0x00004000 if sys.platform == "win32" else 0

    if eff_mode == "eco":
        return {
            "configured_mode": prof["mode"],
            "effective_mode": "eco",
            "ffmpeg_workers": 1,
            "ffmpeg_threads": max(2, cpu_cnt // 2),
            "remotion_concurrency": 1,
            "creationflags": below_normal,
            "allow_parallel_480p": False,
            "force_cpu_fallback": bool(vram["available"] and vram["free_mb"] < 1400),
            "vram": vram,
            "vram_reserve_mb": reserve_mb,
        }

    if eff_mode == "turbo":
        ff_workers = 3 if not is_4k else 3
        rem_conc = max(2, min(4, cpu_cnt // 2))
        force_cpu = False
        if is_nvenc and vram["available"]:
            usable = int(vram["free_mb"]) - reserve_mb
            per_worker_mb = 950 if is_4k else 550
            if usable < 600:
                ff_workers = 1
                force_cpu = int(vram["free_mb"]) < 1400
            else:
                ff_workers = max(1, min(3 if is_4k else 4, usable // per_worker_mb))
        return {
            "configured_mode": prof["mode"],
            "effective_mode": "turbo",
            "ffmpeg_workers": ff_workers,
            "ffmpeg_threads": 0,
            "remotion_concurrency": rem_conc,
            "creationflags": 0,
            "allow_parallel_480p": (not vram["available"]) or (int(vram["free_mb"]) >= reserve_mb + 1000),
            "force_cpu_fallback": force_cpu,
            "vram": vram,
            "vram_reserve_mb": reserve_mb,
        }

    # balanced (default)
    ff_workers = 2 if (is_4k and is_nvenc) else 3
    force_cpu = False
    if is_nvenc and vram["available"]:
        if int(vram["free_mb"]) < reserve_mb:
            ff_workers = 1
            force_cpu = int(vram["free_mb"]) < 1400
        elif int(vram["free_mb"]) < reserve_mb + 1200:
            ff_workers = min(ff_workers, 2)
    return {
        "configured_mode": prof["mode"],
        "effective_mode": "balanced",
        "ffmpeg_workers": ff_workers,
        "ffmpeg_threads": 0,
        "remotion_concurrency": 2,
        "creationflags": 0,
        "allow_parallel_480p": (not vram["available"]) or (int(vram["free_mb"]) >= reserve_mb),
        "force_cpu_fallback": force_cpu,
        "vram": vram,
        "vram_reserve_mb": reserve_mb,
    }
