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
    "day_start_time": "08:00",
    "night_start_time": "22:00",
    "day_mode": "eco",
    "night_mode": "turbo",
    "eco_start_hour": 8,
    "turbo_start_hour": 22,
    "vram_reserve_mb": 1800,
}


def _normalize_hhmm(val: Any, fallback_hour: int = 8) -> str:
    s = str(val or "").strip()
    if ":" in s:
        parts = s.split(":", 1)
        try:
            hh = max(0, min(23, int(parts[0].strip())))
            mm = max(0, min(59, int(parts[1].strip())))
            return f"{hh:02d}:{mm:02d}"
        except Exception:
            pass
    try:
        hh = max(0, min(23, int(s)))
        return f"{hh:02d}:00"
    except Exception:
        return f"{max(0, min(23, int(fallback_hour))):02d}:00"


def _hhmm_to_minutes(hhmm: str) -> int:
    try:
        h_s, m_s = hhmm.split(":", 1)
        return max(0, min(23, int(h_s))) * 60 + max(0, min(59, int(m_s)))
    except Exception:
        return 0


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
                    eco_h = max(0, min(23, int(raw.get("eco_start_hour", 8))))
                    turbo_h = max(0, min(23, int(raw.get("turbo_start_hour", 22))))
                    prof["eco_start_hour"] = eco_h
                    prof["turbo_start_hour"] = turbo_h
                    prof["day_start_time"] = _normalize_hhmm(raw.get("day_start_time"), eco_h)
                    prof["night_start_time"] = _normalize_hhmm(raw.get("night_start_time"), turbo_h)
                    dm = str(raw.get("day_mode") or "eco").strip().lower()
                    nm = str(raw.get("night_mode") or "turbo").strip().lower()
                    prof["day_mode"] = dm if dm in ("eco", "balanced", "turbo") else "eco"
                    prof["night_mode"] = nm if nm in ("eco", "balanced", "turbo") else "turbo"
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
    if "day_start_time" in updates and updates["day_start_time"] is not None:
        cur["day_start_time"] = _normalize_hhmm(updates["day_start_time"], cur.get("eco_start_hour", 8))
        cur["eco_start_hour"] = int(cur["day_start_time"].split(":")[0])
    elif "eco_start_hour" in updates and updates["eco_start_hour"] is not None:
        eh = max(0, min(23, int(updates["eco_start_hour"])))
        cur["eco_start_hour"] = eh
        cur["day_start_time"] = f"{eh:02d}:00"
    if "night_start_time" in updates and updates["night_start_time"] is not None:
        cur["night_start_time"] = _normalize_hhmm(updates["night_start_time"], cur.get("turbo_start_hour", 22))
        cur["turbo_start_hour"] = int(cur["night_start_time"].split(":")[0])
    elif "turbo_start_hour" in updates and updates["turbo_start_hour"] is not None:
        th = max(0, min(23, int(updates["turbo_start_hour"])))
        cur["turbo_start_hour"] = th
        cur["night_start_time"] = f"{th:02d}:00"
    if "day_mode" in updates and updates["day_mode"] is not None:
        dm = str(updates.get("day_mode") or "").strip().lower()
        if dm in ("eco", "balanced", "turbo"):
            cur["day_mode"] = dm
    if "night_mode" in updates and updates["night_mode"] is not None:
        nm = str(updates.get("night_mode") or "").strip().lower()
        if nm in ("eco", "balanced", "turbo"):
            cur["night_mode"] = nm
    if "vram_reserve_mb" in updates and updates["vram_reserve_mb"] is not None:
        cur["vram_reserve_mb"] = max(1024, min(4096, int(updates["vram_reserve_mb"])))
    with _LOCK:
        FILE_RESOURCE_PROFILE.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur


def resolve_effective_mode(
    prof: dict[str, Any] | None = None,
    now_hour: int | None = None,
    now_minute: int | None = None,
) -> str:
    p = prof or load_resource_profile()
    mode = str(p.get("mode") or "balanced").strip().lower()
    if mode != "schedule":
        return mode if mode in ("eco", "balanced", "turbo") else "balanced"

    now_dt = _dt.datetime.now()
    hr = now_dt.hour if now_hour is None else int(now_hour) % 24
    mn = now_dt.minute if now_minute is None else int(now_minute) % 60
    cur_min = hr * 60 + mn

    day_min = _hhmm_to_minutes(_normalize_hhmm(p.get("day_start_time"), int(p.get("eco_start_hour", 8))))
    night_min = _hhmm_to_minutes(_normalize_hhmm(p.get("night_start_time"), int(p.get("turbo_start_hour", 22))))
    day_m = str(p.get("day_mode") or "eco").strip().lower()
    night_m = str(p.get("night_mode") or "turbo").strip().lower()
    if day_m not in ("eco", "balanced", "turbo"):
        day_m = "eco"
    if night_m not in ("eco", "balanced", "turbo"):
        night_m = "turbo"

    if day_min == night_min:
        return day_m
    if day_min < night_min:
        return day_m if (day_min <= cur_min < night_min) else night_m
    return day_m if (cur_min >= day_min or cur_min < night_min) else night_m


def get_console_idle_seconds() -> int | None:
    """Time since the most recent input in the interactive Windows console."""
    if sys.platform != "win32":
        return None

    import ctypes
    from ctypes import wintypes

    class LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    try:
        kernel = ctypes.WinDLL("kernel32")
        user = ctypes.WinDLL("user32")
        kernel.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD
        kernel.GetTickCount.restype = wintypes.DWORD
        console_session = kernel.WTSGetActiveConsoleSessionId()
        process_session = wintypes.DWORD()
        if console_session == 0xFFFFFFFF or not kernel.ProcessIdToSessionId(
            wintypes.DWORD(os.getpid()), ctypes.byref(process_session)
        ) or process_session.value != console_session:
            return None
        info = LastInputInfo(ctypes.sizeof(LastInputInfo), 0)
        if not user.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((kernel.GetTickCount() - info.dwTime) & 0xFFFFFFFF) // 1000
    except (AttributeError, OSError):
        return None


def get_gpu_vram_info(*, include_metrics: bool = False) -> dict[str, int | bool]:
    """Query live free/total GPU VRAM (MB) via nvidia-smi."""
    fields = "memory.free,memory.total,utilization.gpu"
    if include_metrics:
        fields += ",temperature.gpu,utilization.encoder"
    try:
        res = subprocess.run(
            ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if res.returncode == 0 and res.stdout:
            first = res.stdout.strip().splitlines()[0]
            values = [field.strip() for field in first.split(",")]
            parts = [int(value) for value in values[:2]]
            if len(parts) == 2 and parts[1] > 0:
                info = {"available": True, "free_mb": parts[0], "total_mb": parts[1]}
                for key, value in zip(("gpu_percent", "temperature_c", "encoder_percent"), values[2:]):
                    if value.isdigit():
                        info[key] = int(value)
                return info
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
        torch = sys.modules.get("torch")
        if torch and torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def get_effective_limits(
    *,
    target_max_dim: int = 1920,
    is_nvenc: bool = True,
    now_hour: int | None = None,
    vram_sample: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute safe CPU/GPU/VRAM concurrency & priority limits for the current mode."""
    prof = load_resource_profile()
    eff_mode = resolve_effective_mode(prof, now_hour=now_hour)
    vram = vram_sample
    if vram is None:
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
            "ffmpeg_threads": max(2, min(4, cpu_cnt // 2)),
            "remotion_concurrency": 1,
            "creationflags": below_normal,
            "allow_parallel_480p": False,
            "force_cpu_fallback": bool(vram["available"] and vram["free_mb"] < 800),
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
                force_cpu = int(vram["free_mb"]) < 800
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
            force_cpu = int(vram["free_mb"]) < 800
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
