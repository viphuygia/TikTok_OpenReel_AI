from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np

QA_SCHEMA_VERSION = "1.0"
QA_RUBRIC_VERSION = "qa_rubric_v3"

VALID_RETRY_ACTIONS: tuple[str, ...] = (
    "resynth_line",
    "rerender_segment",
    "rewrite_script",
    "manual_review",
)

GATE_IDS: tuple[str, ...] = (
    "GATE_1_SCRIPT",
    "GATE_2_VOICE",
    "GATE_3_PRIVACY",
    "GATE_4_MEDIA",
    "GATE_5_CRITIC",
)

GATE_BLOCKED_STATUS: dict[str, str] = {
    "GATE_1_SCRIPT": "BLOCKED_AT_GATE_1",
    "GATE_2_VOICE": "BLOCKED_AT_GATE_2",
    "GATE_3_PRIVACY": "BLOCKED_AT_GATE_3",
    "GATE_4_MEDIA": "BLOCKED_AT_GATE_4",
    "GATE_5_CRITIC": "BLOCKED_AT_GATE_5",
}

HIGH_EMOTION_TAGS: frozenset[str] = frozenset(
    {"excited", "surprised", "dramatic", "amused", "laugh", "chuckle", "gasp"}
)

_F0_NORMAL_TOL_PCT = 0.28
_F0_HIGH_EMO_TOL_PCT = 0.45

_EMOTION_TAG_RE = re.compile(
    r"\[(?:cười|cuoi|cười\s+nhẹ|cuoi\s+nhe|cười\s+khẽ|cuoi\s+khe|cười\s+khúc\s+khích|cuoi\s+khuc\s+khich|"
    r"thở\s+dài|tho\s+dai|thở\s+dài\s+nhẹ|tho\s+dai\s+nhe|thở\s+hổn\s+hển|tho\s+hon\s+hen|"
    r"hắng\s+giọng|hang\s+giong|tằng\s+hắng|tang\s+hang|"
    r"thì\s+thầm|thi\s+tham|ngạc\s+nhiên|ngac\s+nhien|bất\s+ngờ|bat\s+ngo|há\s+hốc|ha\s+hoc|"
    r"chuckle|chuckles|laughing|laugh|sigh|sighs|whisper|whispering|surprised|gasp|gasps)\]",
    re.IGNORECASE,
)
_SRT_RESIDUAL_STAGE_TAG_RE = re.compile(r"\[(?!(?:SFX|sfx):)[^\]\d]{2,28}\]")
_PROMPT_LEAK_RE = re.compile(
    r"(?:Authentic Southern Vietnamese|Saigon accent|Pause 1\.0s silently|speechMetadata|AS AN AI LANGUAGE MODEL|System Prompt)",
    re.IGNORECASE,
)
_RPD_ERROR_RE = re.compile(
    r"(?:429|RESOURCE_EXHAUSTED|quota exceeded|per_?day|rpd|hết rpd|rate limit)",
    re.IGNORECASE,
)


def make_target_ref(
    *,
    chapter: int | None = None,
    line: int | None = None,
    clip_id: str | None = None,
    speaker: str | None = None,
) -> dict[str, Any]:
    return {
        "chapter": int(chapter) if chapter is not None else None,
        "line": int(line) if line is not None else None,
        "clip_id": str(clip_id).strip() if clip_id is not None and str(clip_id).strip() else None,
        "speaker": str(speaker).strip().upper() if speaker is not None and str(speaker).strip() else None,
    }


def normalize_retry_action(action: str | None) -> str:
    clean = str(action or "").strip().lower()
    if clean in VALID_RETRY_ACTIONS:
        return clean
    return "manual_review"


def make_issue(
    issue_id: str,
    gate: str,
    severity: str,
    code: str,
    message: str,
    *,
    timestamp_sec: float | None = None,
    target_ref: dict[str, Any] | None = None,
    retry_action: str = "manual_review",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sev = str(severity or "WARN").strip().upper()
    if sev not in ("BLOCK", "WARN", "INFO"):
        sev = "WARN"
    tref = target_ref if isinstance(target_ref, dict) else {}
    norm_ref = make_target_ref(
        chapter=tref.get("chapter"),
        line=tref.get("line"),
        clip_id=tref.get("clip_id"),
        speaker=tref.get("speaker"),
    )
    ts_val: float | None = None
    if timestamp_sec is not None:
        try:
            f_ts = float(timestamp_sec)
            if math.isfinite(f_ts) and f_ts >= 0.0:
                ts_val = round(f_ts, 2)
        except (TypeError, ValueError):
            ts_val = None
    return {
        "id": str(issue_id or f"{gate}_{code}"),
        "gate": str(gate),
        "severity": sev,
        "code": str(code),
        "message": str(message),
        "timestamp_sec": ts_val,
        "target_ref": norm_ref,
        "retry_action": normalize_retry_action(retry_action),
        "details": dict(details) if isinstance(details, dict) else {},
    }


def format_timestamp_mmss(sec: float) -> str:
    s = max(0.0, float(sec or 0.0))
    mins = int(s // 60)
    rem = s - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


def is_rpd_exhausted_error(text: str | None) -> bool:
    return bool(text and _RPD_ERROR_RE.search(str(text)))


def find_media_binary(name: str) -> str | None:
    found = shutil.which(name) or shutil.which(f"{name}.exe")
    if found:
        return found
    for cand in (
        Path(r"C:\ffmpeg\bin") / f"{name}.exe",
        Path(r"C:\Program Files\ffmpeg\bin") / f"{name}.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def qa_reports_dir(project_root: Path, *, create: bool = False) -> Path:
    d = Path(project_root) / "04_workspace" / "_qa_reports"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_stem(name_or_stem: str) -> str:
    stem = Path(str(name_or_stem or "video")).stem
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return clean or "video"


def qa_report_path_for(project_root: Path, video_name_or_stem: str) -> Path:
    return qa_reports_dir(project_root, create=False) / f"{_safe_stem(video_name_or_stem)}.qa_report.json"


def contact_sheet_path_for(project_root: Path, video_name_or_stem: str) -> Path:
    return qa_reports_dir(project_root, create=False) / f"{_safe_stem(video_name_or_stem)}_contact_sheet.jpg"


def compute_qa_input_hash(
    video_path: Path | None = None,
    *,
    rubric_version: str = QA_RUBRIC_VERSION,
    local_only: bool = False,
    run_critic: bool = True,
    grid: str = "4x3",
    metadata: dict[str, Any] | None = None,
    script_data: dict[str, Any] | None = None,
    voice_telemetry: dict[str, Any] | None = None,
    privacy_telemetry: Any = None,
) -> str:
    h = hashlib.sha256()
    payload: dict[str, Any] = {
        "schema_version": QA_SCHEMA_VERSION,
        "rubric_version": str(rubric_version or QA_RUBRIC_VERSION),
        "local_only": bool(local_only),
        "run_critic": bool(run_critic),
        "grid": str(grid or "4x3"),
    }
    if video_path is not None:
        vp = Path(video_path)
        if vp.is_file():
            st = vp.stat()
            payload["video_stat"] = {
                "name": vp.name,
                "size": int(st.st_size),
                "mtime_ns": int(st.st_mtime_ns),
            }
        else:
            payload["video_stat"] = {"name": vp.name, "missing": True}
    if isinstance(metadata, dict):
        # Keep stable subset of metadata that impacts QA (avoid volatile fields like qa_summary itself)
        meta_subset = {
            k: v
            for k, v in metadata.items()
            if k
            not in (
                "qa_summary",
                "qa_report",
                "social_title",
                "social_description",
                "updated_at",
            )
        }
        payload["metadata"] = meta_subset
    if isinstance(script_data, dict):
        payload["script_data"] = script_data
    if isinstance(voice_telemetry, dict):
        payload["voice_telemetry"] = voice_telemetry
    if privacy_telemetry is not None:
        payload["privacy_telemetry"] = privacy_telemetry
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    h.update(encoded)
    return h.hexdigest()


def load_cached_qa_report(
    report_path: Path,
    expected_input_hash: str,
    expected_rubric_version: str = QA_RUBRIC_VERSION,
) -> dict[str, Any] | None:
    rp = Path(report_path)
    if not rp.is_file():
        return None
    try:
        data = json.loads(rp.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("input_hash") or "") != str(expected_input_hash):
        return None
    if str(data.get("rubric_version") or "") != str(expected_rubric_version):
        return None
    return data


def save_qa_report(report_path: Path, report: dict[str, Any]) -> Path:
    rp = Path(report_path)
    rp.parent.mkdir(parents=True, exist_ok=True)
    tmp = rp.with_suffix(rp.suffix + ".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, rp)
    return rp


# ==============================================================================
# ACOUSTIC F0 ESTIMATOR (SECONDARY WARN-ONLY SIGNAL FOR GATE 2)
# ==============================================================================

def estimate_pcm_f0_hz(
    pcm: np.ndarray,
    sr: int,
    *,
    fmin_hz: float = 75.0,
    fmax_hz: float = 420.0,
) -> float | None:
    """Fast numpy autocorrelation median F0 estimator (Hz) for voiced speech."""
    try:
        arr = np.asarray(pcm, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        n = int(arr.size)
        sr_i = int(sr or 0)
        if sr_i < 8000 or n < int(sr_i * 0.12):
            return None
        rms_all = float(np.sqrt(np.mean(arr * arr)))
        if rms_all < 1e-4:
            return None
        # Downsample lightly to <=16kHz for speed while retaining pitch accuracy
        step = max(1, sr_i // 16000)
        if step > 1:
            arr = arr[::step]
            sr_eff = sr_i / float(step)
        else:
            sr_eff = float(sr_i)
        arr = arr - float(np.mean(arr))
        frame_len = max(256, int(round(sr_eff * 0.040)))
        hop_len = max(128, int(round(sr_eff * 0.020)))
        min_lag = max(2, int(math.floor(sr_eff / fmax_hz)))
        max_lag = min(frame_len - 2, int(math.ceil(sr_eff / fmin_hz)))
        if max_lag <= min_lag or arr.size < frame_len:
            return None
        win = np.hanning(frame_len).astype(np.float32)
        n_fft = 1 << int(math.ceil(math.log2(frame_len * 2)))
        f0s: list[float] = []
        energy_floor = max(1e-4, rms_all * 0.25)
        for start in range(0, arr.size - frame_len + 1, hop_len):
            seg = arr[start : start + frame_len]
            seg_rms = float(np.sqrt(np.mean(seg * seg)))
            if seg_rms < energy_floor:
                continue
            seg_w = (seg - float(np.mean(seg))) * win
            spec = np.fft.rfft(seg_w, n=n_fft)
            ac = np.fft.irfft(spec * np.conj(spec), n=n_fft)[:frame_len]
            ac0 = float(ac[0])
            if ac0 <= 1e-9:
                continue
            sub = ac[min_lag : max_lag + 1]
            peak_rel = int(np.argmax(sub))
            peak_val = float(sub[peak_rel]) / ac0
            if peak_val < 0.35:
                continue
            lag = float(min_lag + peak_rel)
            # Parabolic interpolation around peak for sub-sample precision
            idx = min_lag + peak_rel
            if 1 <= idx < frame_len - 1:
                y0, y1, y2 = float(ac[idx - 1]), float(ac[idx]), float(ac[idx + 1])
                denom = (y0 - 2.0 * y1 + y2)
                if abs(denom) > 1e-9:
                    delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
                    lag += delta
            if lag > 0:
                f0 = sr_eff / lag
                if fmin_hz <= f0 <= fmax_hz:
                    f0s.append(f0)
        if len(f0s) < 2:
            return None
        return round(float(np.median(f0s)), 1)
    except Exception:
        return None


def estimate_wav_f0_hz(wav_path: Path) -> float | None:
    p = Path(wav_path)
    if not p.is_file():
        return None
    try:
        import soundfile as sf

        pcm, sr = sf.read(str(p), dtype="float32")
        return estimate_pcm_f0_hz(pcm, int(sr))
    except Exception:
        return None


# ==============================================================================
# PLAN PACING, CLIP DOMINANCE & OPENING DRAG ANALYZER
# ==============================================================================

def _merge_time_spans(spans: list[tuple[float, float]], lo: float, hi: float) -> list[tuple[float, float]]:
    clipped: list[tuple[float, float]] = []
    for a, b in spans:
        ca, cb = max(lo, float(a)), min(hi, float(b))
        if cb > ca:
            clipped.append((ca, cb))
    if not clipped:
        return []
    clipped.sort()
    merged = [clipped[0]]
    for a, b in clipped[1:]:
        if a <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def analyze_plan_pacing_metrics(
    plan: dict[str, Any] | None,
    narration_coverage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute clip dominance, consecutive shot repeats, Golden Moments, and opening 35s drag stats."""
    plan_d = plan if isinstance(plan, dict) else {}
    cov_d = narration_coverage if isinstance(narration_coverage, dict) else {}
    raw_segs = plan_d.get("segments") if isinstance(plan_d.get("segments"), list) else []
    main_segs = [
        s for s in raw_segs
        if isinstance(s, dict) and not s.get("is_overview") and not s.get("is_trailer")
    ]

    per_src: dict[str, dict[str, Any]] = {}
    total_main_sec = 0.0
    prev_src = ""
    run_shots = 0
    run_sec = 0.0

    for seg in main_segs:
        src = str(seg.get("source") or "").strip()
        if not src and seg.get("abs_path"):
            src = Path(str(seg["abs_path"])).name
        if not src:
            src = "unknown"
        dur = max(0.0, float(seg.get("duration") or 0.0))
        if dur <= 0.0:
            tl_a = float(seg.get("timeline_start") or 0.0)
            tl_b = float(seg.get("timeline_end") or 0.0)
            dur = max(0.0, tl_b - tl_a)
        total_main_sec += dur
        rec = per_src.setdefault(
            src,
            {"source": src, "total_sec": 0.0, "shot_count": 0, "max_consecutive_shots": 0, "max_consecutive_sec": 0.0},
        )
        rec["total_sec"] += dur
        rec["shot_count"] += 1
        if src == prev_src:
            run_shots += 1
            run_sec += dur
        else:
            prev_src = src
            run_shots = 1
            run_sec = dur
        if run_shots > rec["max_consecutive_shots"]:
            rec["max_consecutive_shots"] = run_shots
        if run_sec > rec["max_consecutive_sec"]:
            rec["max_consecutive_sec"] = run_sec

    clip_dominance: list[dict[str, Any]] = []
    denom = max(0.01, total_main_sec)
    for rec in sorted(per_src.values(), key=lambda r: (-r["total_sec"], -r["max_consecutive_shots"], r["source"]))[:5]:
        clip_dominance.append(
            {
                "source": rec["source"],
                "total_sec": round(rec["total_sec"], 2),
                "share_pct": round((rec["total_sec"] / denom) * 100.0, 1) if total_main_sec > 0 else 0.0,
                "shot_count": int(rec["shot_count"]),
                "max_consecutive_shots": int(rec["max_consecutive_shots"]),
                "max_consecutive_sec": round(rec["max_consecutive_sec"], 2),
            }
        )

    gm_summary: list[dict[str, Any]] = []
    opening_gm_spans: list[tuple[float, float]] = []
    for gm in (plan_d.get("golden_moments") or []):
        if not isinstance(gm, dict):
            continue
        tl_st = float(gm.get("tl_start") if gm.get("tl_start") is not None else 0.0)
        tl_en = float(gm.get("tl_end") if gm.get("tl_end") is not None else tl_st + float(gm.get("duration_sec") or 0.0))
        has_mel = bool(gm.get("has_melody"))
        gm_summary.append(
            {
                "source": str(gm.get("source") or ""),
                "tl_start": round(tl_st, 2),
                "tl_end": round(tl_en, 2),
                "duration_sec": round(max(0.0, tl_en - tl_st), 2),
                "has_melody": has_mel,
                "transcript": str(gm.get("transcript") or "").strip()[:120],
            }
        )
        if not has_mel and tl_en > tl_st:
            opening_gm_spans.append((tl_st, tl_en))

    opening_window = min(35.0, total_main_sec) if total_main_sec > 0 else 35.0
    opening_gm_merged = _merge_time_spans(opening_gm_spans, 0.0, opening_window)
    opening_35s_golden_sec = round(sum(b - a for a, b in opening_gm_merged), 2)

    ch_summary: list[dict[str, Any]] = []
    for ch in (cov_d.get("chapters") or []):
        if not isinstance(ch, dict):
            continue
        ch_summary.append(
            {
                "index": int(ch.get("index") or 0),
                "eligible_sec": round(float(ch.get("eligible_sec") or 0.0), 2),
                "ai_sec": round(float(ch.get("ai_sec") or 0.0), 2),
                "raw_speech_excluded_sec": round(float(ch.get("raw_speech_excluded_sec") or 0.0), 2),
                "coverage_pct": ch.get("coverage_pct"),
            }
        )

    missing_turns = cov_d.get("missing_turns") if isinstance(cov_d.get("missing_turns"), list) else []
    missing_reasons_raw = cov_d.get("missing_turn_reasons")
    ch1_timing_conflicts = 0
    if isinstance(missing_reasons_raw, list):
        for row in missing_reasons_raw:
            if not isinstance(row, dict):
                continue
            try:
                ch_num = int(row.get("chapter") or 0)
            except (TypeError, ValueError):
                ch_num = 0
            reason = str(row.get("reason") or "").lower()
            if ch_num == 1 and ("timing" in reason or "conflict" in reason):
                ch1_timing_conflicts += 1
    else:
        missing_reasons = missing_reasons_raw if isinstance(missing_reasons_raw, dict) else {}
        for idx_m, mt in enumerate(missing_turns):
            ch_num = mt[0] if isinstance(mt, (list, tuple)) and mt else None
            if ch_num == 1:
                r_key = f"{mt[0]}:{mt[1]}" if isinstance(mt, (list, tuple)) and len(mt) >= 2 else str(idx_m)
                reason = str(missing_reasons.get(r_key) or missing_reasons.get(str(mt)) or "")
                if not reason or "timing" in reason.lower() or "conflict" in reason.lower():
                    ch1_timing_conflicts += 1

    line_recs = cov_d.get("line_records") if isinstance(cov_d.get("line_records"), list) else []
    has_line_records = False
    opening_ai_spans: list[tuple[float, float]] = []
    for lr in line_recs:
        if not isinstance(lr, dict):
            continue
        if lr.get("start_sec") is not None and lr.get("duration_sec") is not None:
            st_lr = float(lr.get("start_sec") or 0.0)
            dur_lr = max(0.0, float(lr.get("duration_sec") or 0.0))
            if dur_lr > 0.0:
                has_line_records = True
                opening_ai_spans.append((st_lr, st_lr + dur_lr))
    opening_ai_merged = _merge_time_spans(opening_ai_spans, 0.0, opening_window)
    opening_35s_ai_sec = round(sum(b - a for a, b in opening_ai_merged), 2) if has_line_records else None
    opening_35s_silent_sec = (
        round(max(0.0, opening_window - opening_35s_ai_sec), 2) if opening_35s_ai_sec is not None else None
    )

    return {
        "total_main_sec": round(total_main_sec, 2),
        "main_shot_count": len(main_segs),
        "unique_sources": len(per_src),
        "clip_dominance": clip_dominance,
        "golden_moments": gm_summary,
        "opening_35s_golden_sec": opening_35s_golden_sec,
        "opening_35s_ai_sec": opening_35s_ai_sec,
        "opening_35s_silent_sec": opening_35s_silent_sec,
        "has_line_records": has_line_records,
        "chapter_coverage": ch_summary,
        "missing_turns_count": len(missing_turns),
        "ch1_timing_conflicts": ch1_timing_conflicts,
    }


def _evaluate_plan_pacing_issues(
    plan_pacing: dict[str, Any] | None,
    *,
    gate_id: str,
    mute_voice: bool = False,
) -> list[dict[str, Any]]:
    """Deterministic checks for single-clip dominance and opening 35s drag."""
    if not isinstance(plan_pacing, dict) or not plan_pacing:
        return []
    issues: list[dict[str, Any]] = []
    unique_sources = int(plan_pacing.get("unique_sources") or 0)
    clip_dom = plan_pacing.get("clip_dominance") if isinstance(plan_pacing.get("clip_dominance"), list) else []
    if unique_sources >= 8 and clip_dom:
        top = clip_dom[0] if isinstance(clip_dom[0], dict) else {}
        top_src = str(top.get("source") or "unknown")
        top_share = float(top.get("share_pct") or 0.0)
        top_consec = int(top.get("max_consecutive_shots") or 0)
        top_sec = float(top.get("total_sec") or 0.0)
        if top_share >= 26.0 or top_consec >= 8:
            issues.append(
                make_issue(
                    "G1_SINGLE_CLIP_DOMINANCE_BLOCK",
                    gate_id,
                    "BLOCK",
                    "SINGLE_CLIP_DOMINANCE",
                    f"Clip '{top_src}' chiếm quá lớn ({top_sec:.1f}s = {top_share:.1f}% timeline, {top_consec} cảnh liên tiếp) dù dự án có {unique_sources} clip nguồn.",
                    target_ref=make_target_ref(clip_id=top_src),
                    retry_action="rerender_segment",
                    details={
                        "source": top_src,
                        "total_sec": top_sec,
                        "share_pct": top_share,
                        "max_consecutive_shots": top_consec,
                        "unique_sources": unique_sources,
                    },
                )
            )
        elif top_share >= 18.0 or top_consec >= 6:
            issues.append(
                make_issue(
                    "G1_SINGLE_CLIP_DOMINANCE_WARN",
                    gate_id,
                    "WARN",
                    "SINGLE_CLIP_DOMINANCE",
                    f"Clip '{top_src}' lặp khá nhiều ({top_sec:.1f}s = {top_share:.1f}% timeline, {top_consec} cảnh liên tiếp).",
                    target_ref=make_target_ref(clip_id=top_src),
                    retry_action="rerender_segment",
                    details={
                        "source": top_src,
                        "total_sec": top_sec,
                        "share_pct": top_share,
                        "max_consecutive_shots": top_consec,
                        "unique_sources": unique_sources,
                    },
                )
            )

    total_main_sec = float(plan_pacing.get("total_main_sec") or 0.0)
    opening_gm_sec = float(plan_pacing.get("opening_35s_golden_sec") or 0.0)
    has_lr = bool(plan_pacing.get("has_line_records"))
    opening_silent_sec = float(plan_pacing.get("opening_35s_silent_sec") or 0.0)
    opening_ai_sec = float(plan_pacing.get("opening_35s_ai_sec") or 0.0)
    if total_main_sec >= 55.0 and not mute_voice:
        if opening_gm_sec >= 10.0:
            issues.append(
                make_issue(
                    "G1_OPENING_DRAG_GOLDEN",
                    gate_id,
                    "WARN",
                    "OPENING_DRAG_SILENCE",
                    f"35s đầu bị giữ âm gốc không có nhạc tới {opening_gm_sec:.1f}s — dễ gây cảm giác lê thê và rớt thoại Chương 1.",
                    timestamp_sec=0.0,
                    target_ref=make_target_ref(chapter=1),
                    retry_action="rewrite_script",
                    details={"opening_35s_golden_sec": opening_gm_sec, "cause": "golden_moments"},
                )
            )
        elif has_lr and opening_silent_sec >= 18.0 and opening_ai_sec < 14.0:
            issues.append(
                make_issue(
                    "G1_OPENING_DRAG_SILENCE",
                    gate_id,
                    "WARN",
                    "OPENING_DRAG_SILENCE",
                    f"35s đầu thiếu lời dẫn AI (chỉ {opening_ai_sec:.1f}s có thoại, im lặng {opening_silent_sec:.1f}s) — có nguy cơ mất giữ chân người xem.",
                    timestamp_sec=0.0,
                    target_ref=make_target_ref(chapter=1),
                    retry_action="rewrite_script",
                    details={"opening_35s_ai_sec": opening_ai_sec, "opening_35s_silent_sec": opening_silent_sec, "cause": "silence"},
                )
            )
    return issues


# ==============================================================================
# GATE 1: SCRIPT & CREATIVE DIRECTION
# ==============================================================================

def evaluate_gate1_script(
    chapter_script: dict[str, Any] | None = None,
    *,
    script_text: str = "",
    banned_words: list[str] | None = None,
    dual_voice_mode: str = "",
    secondary_voice_preset: str = "",
    tts_engines: dict[str, str] | None = None,
    target_duration_sec: float = 0.0,
    mute_voice: bool = False,
    plan_pacing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    if mute_voice:
        return {
            "gate": "GATE_1_SCRIPT",
            "status": "SKIP",
            "score": 100,
            "summary": "Bỏ qua kiểm tra kịch bản vì bật chế độ tắt giọng đọc.",
            "metrics": {"mute_voice": True},
            "issues": [],
        }

    chapters = (
        chapter_script.get("chapters")
        if isinstance(chapter_script, dict) and isinstance(chapter_script.get("chapters"), list)
        else []
    )
    lines: list[dict[str, Any]] = []
    if chapters:
        for ch_pos, ch in enumerate(chapters, start=1):
            if not isinstance(ch, dict):
                continue
            ch_idx = int(ch.get("index") or ch_pos)
            blocks = ch.get("narration_blocks") or []
            for ln_pos, blk in enumerate(blocks, start=1):
                if not isinstance(blk, dict):
                    continue
                txt = str(blk.get("text") or "").strip()
                spk = str(blk.get("speaker") or "A").strip().upper() or "A"
                lines.append(
                    {
                        "chapter": ch_idx,
                        "line": ln_pos,
                        "speaker": spk,
                        "text": txt,
                    }
                )
    elif str(script_text or "").strip():
        raw_lines = [ln.strip() for ln in re.split(r"[\r\n]+", str(script_text)) if ln.strip()]
        for ln_pos, txt in enumerate(raw_lines, start=1):
            lines.append({"chapter": 1, "line": ln_pos, "speaker": "A", "text": txt})

    non_empty_lines = [row for row in lines if row["text"]]
    total_words = sum(len(re.findall(r"[^\W_]+", row["text"], flags=re.UNICODE)) for row in non_empty_lines)

    if not non_empty_lines or total_words < 5:
        issues.append(
            make_issue(
                "G1_SCRIPT_EMPTY",
                "GATE_1_SCRIPT",
                "BLOCK",
                "SCRIPT_EMPTY",
                "Kịch bản rỗng hoặc quá ngắn (< 5 từ) — chặn trước khi tạo giọng.",
                target_ref=make_target_ref(chapter=1, line=1),
                retry_action="rewrite_script",
                details={"total_words": total_words, "line_count": len(non_empty_lines)},
            )
        )

    # Check prompt leak
    for row in non_empty_lines:
        m_leak = _PROMPT_LEAK_RE.search(row["text"])
        if m_leak:
            issues.append(
                make_issue(
                    f"G1_PROMPT_LEAK_C{row['chapter']}_L{row['line']}",
                    "GATE_1_SCRIPT",
                    "BLOCK",
                    "SCRIPT_PROMPT_LEAK",
                    f"Lọt chỉ thị hệ thống vào lời thoại Chương {row['chapter']} câu {row['line']}: '{m_leak.group(0)}'.",
                    target_ref=make_target_ref(chapter=row["chapter"], line=row["line"], speaker=row["speaker"]),
                    retry_action="rewrite_script",
                    details={"matched": m_leak.group(0)},
                )
            )

    # Check banned words
    cleaned_banned = [str(w).strip().lower() for w in (banned_words or []) if str(w).strip()]
    if cleaned_banned:
        for row in non_empty_lines:
            low_txt = row["text"].lower()
            for bw in cleaned_banned:
                if re.search(rf"(?<!\w){re.escape(bw)}(?!\w)", low_txt, flags=re.UNICODE):
                    issues.append(
                        make_issue(
                            f"G1_BANNED_C{row['chapter']}_L{row['line']}",
                            "GATE_1_SCRIPT",
                            "BLOCK",
                            "SCRIPT_BANNED_WORD",
                            f"Chứa từ cấm '{bw}' tại Chương {row['chapter']} câu {row['line']}.",
                            target_ref=make_target_ref(chapter=row["chapter"], line=row["line"], speaker=row["speaker"]),
                            retry_action="rewrite_script",
                            details={"banned_word": bw},
                        )
                    )
                    break

    # Dialogue cast check
    speakers_present = {row["speaker"] for row in non_empty_lines}
    if str(dual_voice_mode or "").strip().lower() == "dialogue" and str(secondary_voice_preset or "").strip():
        has_second = any(s in speakers_present for s in ("B", "C", "D", "2", "SECONDARY", "COHOST"))
        if non_empty_lines and not has_second:
            issues.append(
                make_issue(
                    "G1_DIALOGUE_MISSING_SECOND_SPEAKER",
                    "GATE_1_SCRIPT",
                    "BLOCK",
                    "SCRIPT_MISSING_SECOND_SPEAKER",
                    "Chế độ đối thoại 2+ giọng nhưng kịch bản chỉ có duy nhất nhân vật A.",
                    target_ref=make_target_ref(chapter=1, line=1, speaker="B"),
                    retry_action="rewrite_script",
                    details={"speakers_present": sorted(speakers_present)},
                )
            )

    # Forbidden inline emotion tag check for VietVoice / F5 engines
    eng_map = tts_engines if isinstance(tts_engines, dict) else {}
    for row in non_empty_lines:
        spk_eng = str(eng_map.get(row["speaker"]) or eng_map.get("A") or "").strip().lower()
        if spk_eng in ("vietvoice_tts", "f5_tts") and _EMOTION_TAG_RE.search(row["text"]):
            issues.append(
                make_issue(
                    f"G1_UNSUPPORTED_EMO_TAG_C{row['chapter']}_L{row['line']}",
                    "GATE_1_SCRIPT",
                    "WARN",
                    "SCRIPT_UNSUPPORTED_EMOTION_TAG",
                    f"Thẻ cảm xúc [...] không hỗ trợ trên engine {spk_eng} ở Chương {row['chapter']} câu {row['line']}.",
                    target_ref=make_target_ref(chapter=row["chapter"], line=row["line"], speaker=row["speaker"]),
                    retry_action="rewrite_script",
                    details={"engine": spk_eng},
                )
            )

    # Exact duplicate sentence check
    seen_norm: dict[str, dict[str, Any]] = {}
    dup_count = 0
    for row in non_empty_lines:
        norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", row["text"].lower())).strip()
        if len(norm.split()) < 6:
            continue
        if norm in seen_norm:
            dup_count += 1
            if dup_count <= 3:
                issues.append(
                    make_issue(
                        f"G1_DUPLICATE_C{row['chapter']}_L{row['line']}",
                        "GATE_1_SCRIPT",
                        "WARN",
                        "SCRIPT_DUPLICATE_LINE",
                        f"Lặp nguyên câu thoại ở Chương {row['chapter']} câu {row['line']} (trùng Chương {seen_norm[norm]['chapter']} câu {seen_norm[norm]['line']}).",
                        target_ref=make_target_ref(chapter=row["chapter"], line=row["line"], speaker=row["speaker"]),
                        retry_action="rewrite_script",
                    )
                )
        else:
            seen_norm[norm] = row

    # Word budget sanity (warn only)
    if target_duration_sec >= 25.0 and total_words > 0:
        min_expected = max(12, int(target_duration_sec * 0.9))
        if total_words < min_expected:
            issues.append(
                make_issue(
                    "G1_LOW_WORD_BUDGET",
                    "GATE_1_SCRIPT",
                    "WARN",
                    "SCRIPT_LOW_WORD_COUNT",
                    f"Kịch bản hơi mỏng ({total_words} từ cho mục tiêu ~{target_duration_sec:.0f}s).",
                    target_ref=make_target_ref(chapter=1, line=1),
                    retry_action="rewrite_script",
                    details={"total_words": total_words, "target_duration_sec": round(float(target_duration_sec), 1)},
                )
            )

    # Deterministic pacing & single-clip dominance checks
    if isinstance(plan_pacing, dict) and plan_pacing:
        issues.extend(_evaluate_plan_pacing_issues(plan_pacing, gate_id="GATE_1_SCRIPT", mute_voice=mute_voice))

    return _finalize_gate_result(
        "GATE_1_SCRIPT",
        issues,
        metrics={
            "chapters": len(chapters),
            "lines": len(non_empty_lines),
            "total_words": total_words,
            "speakers": sorted(speakers_present),
            "duplicate_lines": dup_count,
            **({"plan_pacing": plan_pacing} if isinstance(plan_pacing, dict) and plan_pacing else {}),
        },
        ok_summary=f"Kịch bản đạt chuẩn ({len(non_empty_lines)} lượt, {total_words} từ).",
    )


# ==============================================================================
# GATE 2: VOICE, EXACT ENGINE FALLBACK METADATA & RELATIVE F0 (WARN ONLY)
# ==============================================================================

def evaluate_gate2_voice(
    voice_telemetry: dict[str, Any] | None,
    *,
    mute_voice: bool = False,
    speaker_voices: dict[str, str] | None = None,
    requested_engines: dict[str, str] | None = None,
    rpd_exhausted: bool = False,
) -> dict[str, Any]:
    """
    Gate 2:
    - Primary blocker uses REAL TTS engine metadata/logs (fallback_counts, line_records, missing_turn_reasons).
    - F0 (Hz) is strictly a secondary WARN signal compared against each speaker's own median F0,
      with widened tolerance for high-emotion lines (excited, surprised, dramatic, amused).
    """
    if mute_voice:
        return {
            "gate": "GATE_2_VOICE",
            "status": "SKIP",
            "score": 100,
            "summary": "Bỏ qua kiểm tra giọng vì bật chế độ tắt giọng đọc.",
            "metrics": {"mute_voice": True, "rpd_exhausted": False},
            "issues": [],
        }

    vt = voice_telemetry if isinstance(voice_telemetry, dict) else {}
    cov = vt.get("narration_coverage") if isinstance(vt.get("narration_coverage"), dict) else vt
    fb_counts = (
        vt.get("fallback_counts")
        if isinstance(vt.get("fallback_counts"), dict)
        else (cov.get("fallback_counts") if isinstance(cov.get("fallback_counts"), dict) else {})
    )
    ve_counts = (
        vt.get("voice_engine_counts")
        if isinstance(vt.get("voice_engine_counts"), dict)
        else (cov.get("voice_engine_counts") if isinstance(cov.get("voice_engine_counts"), dict) else {})
    )
    line_records = (
        vt.get("line_records")
        if isinstance(vt.get("line_records"), list)
        else (cov.get("line_records") if isinstance(cov.get("line_records"), list) else [])
    )
    reasons = cov.get("missing_turn_reasons") if isinstance(cov.get("missing_turn_reasons"), list) else []
    speakers_cov = cov.get("speakers") if isinstance(cov.get("speakers"), dict) else {}
    voices = speaker_voices if isinstance(speaker_voices, dict) else {}
    req_engs = requested_engines if isinstance(requested_engines, dict) else {}

    issues: list[dict[str, Any]] = []
    detected_rpd = bool(rpd_exhausted or vt.get("rpd_exhausted") or cov.get("rpd_exhausted"))

    # 1) Exact metadata/log check: unintended fallback to Edge or wrong engine
    fb_g2e = int(fb_counts.get("gemini_to_edge") or 0)
    fb_vv2e = int(fb_counts.get("vietvoice_to_edge") or 0)
    fb_vn2e = int(fb_counts.get("vieneu_to_edge") or 0)
    fb_vn2f5 = int(fb_counts.get("vieneu_to_f5") or 0)
    total_edge_fallback = fb_g2e + fb_vv2e + fb_vn2e

    if fb_g2e > 0:
        first_fb = next(
            (
                r for r in line_records
                if isinstance(r, dict)
                and str(r.get("requested_engine") or "") == "gemini_tts"
                and str(r.get("actual_engine") or "") == "edge_tts"
            ),
            None,
        )
        if isinstance(first_fb, dict) and first_fb.get("rpd_exhausted"):
            detected_rpd = True
        tref = make_target_ref(
            chapter=first_fb.get("chapter") if isinstance(first_fb, dict) else None,
            line=first_fb.get("line") if isinstance(first_fb, dict) else None,
            speaker=first_fb.get("speaker") if isinstance(first_fb, dict) else "A",
        )
        issues.append(
            make_issue(
                "G2_FALLBACK_GEMINI_TO_EDGE",
                "GATE_2_VOICE",
                "BLOCK",
                "TTS_FALLBACK_EDGE",
                f"Phát hiện {fb_g2e} lượt Gemini TTS bị fallback sang Edge-TTS ({'hết RPD 429' if detected_rpd else 'lỗi engine'}) — chặn để không xuất sai nhân vật.",
                timestamp_sec=(first_fb.get("start_sec") if isinstance(first_fb, dict) else None),
                target_ref=tref,
                retry_action="manual_review" if detected_rpd else "resynth_line",
                details={
                    "fallback_type": "gemini_to_edge",
                    "count": fb_g2e,
                    "rpd_exhausted": detected_rpd,
                    "voice_engine_counts": dict(ve_counts),
                },
            )
        )

    if fb_vv2e > 0 or fb_vn2e > 0:
        src_name = "VietVoice-TTS" if fb_vv2e >= fb_vn2e else "VieNeu-TTS"
        cnt = fb_vv2e + fb_vn2e
        first_fb = next(
            (
                r for r in line_records
                if isinstance(r, dict)
                and str(r.get("requested_engine") or "") in ("vietvoice_tts", "vieneu_preset")
                and str(r.get("actual_engine") or "") == "edge_tts"
            ),
            None,
        )
        tref = make_target_ref(
            chapter=first_fb.get("chapter") if isinstance(first_fb, dict) else None,
            line=first_fb.get("line") if isinstance(first_fb, dict) else None,
            speaker=first_fb.get("speaker") if isinstance(first_fb, dict) else "A",
        )
        issues.append(
            make_issue(
                "G2_FALLBACK_OFFLINE_TO_EDGE",
                "GATE_2_VOICE",
                "BLOCK",
                "TTS_FALLBACK_EDGE",
                f"Phát hiện {cnt} lượt {src_name} bị fallback sang Edge-TTS — chặn để giữ khóa nhân vật.",
                timestamp_sec=(first_fb.get("start_sec") if isinstance(first_fb, dict) else None),
                target_ref=tref,
                retry_action="resynth_line",
                details={"vietvoice_to_edge": fb_vv2e, "vieneu_to_edge": fb_vn2e},
            )
        )

    if fb_vn2f5 > 0:
        issues.append(
            make_issue(
                "G2_FALLBACK_VIENEU_TO_F5",
                "GATE_2_VOICE",
                "WARN",
                "TTS_FALLBACK_ENGINE",
                f"Có {fb_vn2f5} lượt VieNeu chuyển sang F5-TTS dự phòng.",
                target_ref=make_target_ref(speaker="A"),
                retry_action="resynth_line",
                details={"vieneu_to_f5": fb_vn2f5},
            )
        )

    # Also detect engine mismatch from voice_engine_counts when fallback_counts wasn't populated (e.g., legacy meta)
    if total_edge_fallback == 0 and ve_counts:
        edge_used = int(ve_counts.get("edge") or 0)
        any_non_edge_req = any(
            str(v or "").startswith(("gemini_", "vietvoice_", "vieneu_"))
            for v in voices.values()
        ) or any(
            str(e or "") in ("gemini_tts", "vietvoice_tts", "vieneu_preset")
            for e in req_engs.values()
        )
        all_non_edge_req = bool(voices) and all(
            not str(v or "").startswith("edge_")
            for v in voices.values()
            if str(v or "").strip()
        )
        if edge_used > 0 and any_non_edge_req and all_non_edge_req:
            is_gem = any(str(v or "").startswith("gemini_") for v in voices.values())
            if is_gem:
                detected_rpd = True
            issues.append(
                make_issue(
                    "G2_UNEXPECTED_EDGE_USED",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "TTS_FALLBACK_EDGE",
                    f"Cấu hình giọng không dùng Edge-TTS nhưng log thực tế có {edge_used} lượt chạy bằng Edge-TTS.",
                    target_ref=make_target_ref(speaker="A"),
                    retry_action="manual_review" if detected_rpd else "resynth_line",
                    details={"voice_engine_counts": dict(ve_counts), "rpd_exhausted": detected_rpd},
                )
            )

    # 2) Per-line metadata checks: fallback / voice identity lock drift
    per_spk_engines: dict[str, set[str]] = {}
    per_spk_voices: dict[str, set[str]] = {}
    for idx_r, rec in enumerate(line_records):
        if not isinstance(rec, dict):
            continue
        spk = str(rec.get("speaker") or "A").strip().upper() or "A"
        req_e = str(rec.get("requested_engine") or "").strip().lower()
        act_e = str(rec.get("actual_engine") or "").strip().lower()
        act_v = str(rec.get("actual_voice_id") or rec.get("voice_id") or "").strip()
        ch_i = rec.get("chapter")
        ln_i = rec.get("line")
        ts_i = rec.get("start_sec")
        # Intentional VieNeu expressive clone of the exact same F5 reference WAV shares the speaker's clone family
        is_intentional_clone_expr = (req_e == "f5_tts" and act_e == "vieneu_clone")
        if act_e:
            id_eng = "f5_tts" if (act_e == "vieneu_clone" and req_e == "f5_tts") else act_e
            per_spk_engines.setdefault(spk, set()).add(id_eng)
        if act_v:
            per_spk_voices.setdefault(spk, set()).add(act_v)
        if rec.get("rpd_exhausted"):
            detected_rpd = True
        if req_e and act_e and req_e != act_e and not is_intentional_clone_expr:
            # Avoid duplicate blocker if aggregate fallback already flagged the exact same transition
            already_agg = (
                (req_e == "gemini_tts" and act_e == "edge_tts" and fb_g2e > 0)
                or (req_e in ("vietvoice_tts", "vieneu_preset") and act_e == "edge_tts" and (fb_vv2e + fb_vn2e) > 0)
            )
            if not already_agg:
                issues.append(
                    make_issue(
                        f"G2_LINE_ENGINE_MISMATCH_{idx_r}",
                        "GATE_2_VOICE",
                        "BLOCK",
                        "TTS_ENGINE_MISMATCH",
                        f"Nhân vật {spk} (Ch{ch_i or '?'} câu {ln_i or '?'}) yêu cầu {req_e} nhưng thực tế tạo bằng {act_e}.",
                        timestamp_sec=ts_i,
                        target_ref=make_target_ref(chapter=ch_i, line=ln_i, speaker=spk),
                        retry_action="manual_review" if rec.get("rpd_exhausted") else "resynth_line",
                        details={"requested_engine": req_e, "actual_engine": act_e, "rpd_exhausted": bool(rec.get("rpd_exhausted"))},
                    )
                )

    for spk, eng_set in sorted(per_spk_engines.items()):
        if len(eng_set) > 1:
            issues.append(
                make_issue(
                    f"G2_VOICE_IDENTITY_ENGINE_DRIFT_{spk}",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "VOICE_IDENTITY_DRIFT",
                    f"Vi phạm khóa nhân vật: Nhân vật {spk} bị đổi engine giữa chừng ({', '.join(sorted(eng_set))}).",
                    target_ref=make_target_ref(speaker=spk),
                    retry_action="resynth_line",
                    details={"engines": sorted(eng_set)},
                )
            )
    for spk, voice_set in sorted(per_spk_voices.items()):
        if len(voice_set) > 1:
            issues.append(
                make_issue(
                    f"G2_VOICE_IDENTITY_SPEAKER_DRIFT_{spk}",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "VOICE_IDENTITY_DRIFT",
                    f"Vi phạm khóa nhân vật: Nhân vật {spk} có {len(voice_set)} giọng khác nhau trong cùng video ({', '.join(sorted(voice_set)[:3])}).",
                    target_ref=make_target_ref(speaker=spk),
                    retry_action="resynth_line",
                    details={"voices": sorted(voice_set)},
                )
            )

    # 3) Missing turns / tts_failed / long silence gaps (subsumes prerender voice gate)
    tts_failed = [r for r in reasons if isinstance(r, dict) and str(r.get("reason") or "") == "tts_failed"]
    if tts_failed:
        hook_or_open = [
            r
            for r in tts_failed
            if int(r.get("chapter") or 0) == 0
            or (int(r.get("chapter") or 0) == 1 and int(r.get("line") or 0) == 1)
        ]
        failed_by_spk: dict[str, int] = {}
        for r in tts_failed:
            sk = str(r.get("speaker") or "A").strip().upper() or "A"
            failed_by_spk[sk] = failed_by_spk.get(sk, 0) + 1
        if hook_or_open:
            first_h = hook_or_open[0]
            sk = str(first_h.get("speaker") or "A").strip().upper() or "A"
            vp = f" ({voices[sk]})" if voices.get(sk) else ""
            issues.append(
                make_issue(
                    "G2_HOOK_TTS_FAILED",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "TTS_HOOK_FAILED",
                    f"Mất tiếng câu mở đầu/Hook do giọng {sk}{vp} lỗi tạo giọng ({len(tts_failed)} lượt tts_failed).",
                    timestamp_sec=0.0,
                    target_ref=make_target_ref(
                        chapter=int(first_h.get("chapter") or 0),
                        line=int(first_h.get("line") or 1),
                        speaker=sk,
                    ),
                    retry_action="manual_review" if detected_rpd else "resynth_line",
                    details={"tts_failed_count": len(tts_failed), "rpd_exhausted": detected_rpd},
                )
            )
        for sk, fail_cnt in sorted(failed_by_spk.items()):
            placed = int((speakers_cov.get(sk) or {}).get("sentences") or 0) if isinstance(speakers_cov.get(sk), dict) else 0
            total = placed + fail_cnt
            if total > 0 and (placed == 0 or (fail_cnt / total) >= 0.4):
                vp = f" ({voices[sk]})" if voices.get(sk) else ""
                issues.append(
                    make_issue(
                        f"G2_SPEAKER_TTS_FAILED_{sk}",
                        "GATE_2_VOICE",
                        "BLOCK",
                        "TTS_SPEAKER_HIGH_FAILURE",
                        f"Nhân vật {sk}{vp} lỗi tạo giọng {fail_cnt}/{total} lượt (chỉ còn {placed} câu).",
                        target_ref=make_target_ref(speaker=sk),
                        retry_action="manual_review" if detected_rpd else "resynth_line",
                        details={"failed": fail_cnt, "total": total, "placed": placed, "rpd_exhausted": detected_rpd},
                    )
                )

    for idx_g, gap in enumerate(cov.get("long_gaps") or []):
        if not isinstance(gap, dict):
            continue
        try:
            gs = float(gap.get("start_sec") or 0.0)
            ge = float(gap.get("end_sec") or 0.0)
            gp = float(gap.get("protected_sec") or 0.0)
        except (TypeError, ValueError):
            continue
        unprot = (ge - gs) - gp
        if gs <= 1.0 and unprot >= 8.0:
            issues.append(
                make_issue(
                    f"G2_OPENING_SILENCE_GAP_{idx_g}",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "VOICE_OPENING_GAP",
                    f"Khúc đầu mất tiếng AI {gs:.1f}s → {ge:.1f}s ({unprot:.1f}s không phải tiếng gốc bảo vệ).",
                    timestamp_sec=gs,
                    target_ref=make_target_ref(chapter=1, line=1),
                    retry_action="resynth_line",
                    details={"start_sec": gs, "end_sec": ge, "unprotected_sec": round(unprot, 2)},
                )
            )
        elif unprot >= 12.0:
            issues.append(
                make_issue(
                    f"G2_LONG_SILENCE_GAP_{idx_g}",
                    "GATE_2_VOICE",
                    "BLOCK",
                    "VOICE_LONG_GAP",
                    f"Khoảng ngắt mất tiếng AI quá dài: {gs:.1f}s → {ge:.1f}s ({unprot:.1f}s).",
                    timestamp_sec=gs,
                    target_ref=make_target_ref(),
                    retry_action="resynth_line",
                    details={"start_sec": gs, "end_sec": ge, "unprotected_sec": round(unprot, 2)},
                )
            )

    # 3b) Warn when timing_conflict drops >= 15% (>= 5 turns) of narration
    tc_turns = [r for r in reasons if isinstance(r, dict) and str(r.get("reason") or "") == "timing_conflict"]
    placed_total = sum(int(v.get("sentences") or 0) for v in speakers_cov.values() if isinstance(v, dict))
    tc_denom = max(1, placed_total + len(tc_turns))
    if len(tc_turns) >= 5 and (len(tc_turns) / float(tc_denom)) >= 0.15:
        ch_counts: dict[int, int] = {}
        for r in tc_turns:
            ci = int(r.get("chapter") or 0)
            ch_counts[ci] = ch_counts.get(ci, 0) + 1
        ch_desc = ", ".join(f"Ch{k}:{v}" for k, v in sorted(ch_counts.items()))
        issues.append(
            make_issue(
                "G2_TIMING_CONFLICT_HIGH",
                "GATE_2_VOICE",
                "WARN",
                "VOICE_TIMING_CONFLICT_HIGH",
                f"Có {len(tc_turns)}/{tc_denom} lượt thoại ({len(tc_turns) * 100.0 / tc_denom:.1f}%) bị rớt do timing_conflict ({ch_desc}).",
                target_ref=make_target_ref(chapter=min(ch_counts.keys()) if ch_counts else None),
                retry_action="rewrite_script",
                details={"dropped": len(tc_turns), "total": tc_denom, "by_chapter": ch_counts},
            )
        )

    # 4) Secondary Acoustic Check: Relative F0 (Hz) per Speaker — STRICTLY WARN ONLY!
    spk_f0_rows: dict[str, list[dict[str, Any]]] = {}
    for rec in line_records:
        if not isinstance(rec, dict):
            continue
        raw_f0 = rec.get("f0_hz")
        if raw_f0 is None:
            continue
        try:
            f0_val = float(raw_f0)
        except (TypeError, ValueError):
            continue
        if not (65.0 <= f0_val <= 450.0):
            continue
        spk = str(rec.get("speaker") or "A").strip().upper() or "A"
        spk_f0_rows.setdefault(spk, []).append(
            {
                "f0_hz": f0_val,
                "emotion": str(rec.get("emotion") or "neutral").strip().lower(),
                "chapter": rec.get("chapter"),
                "line": rec.get("line"),
                "start_sec": rec.get("start_sec"),
            }
        )

    speaker_median_f0: dict[str, float] = {}
    f0_warn_count = 0
    for spk, rows in sorted(spk_f0_rows.items()):
        if len(rows) < 3:
            continue
        # Prefer normal-emotion lines for the speaker's baseline median so excited/dramatic lines don't skew baseline
        normal_f0s = [r["f0_hz"] for r in rows if r["emotion"] not in HIGH_EMOTION_TAGS]
        baseline_pool = normal_f0s if len(normal_f0s) >= 3 else [r["f0_hz"] for r in rows]
        med = float(np.median(baseline_pool))
        if med <= 0.0:
            continue
        speaker_median_f0[spk] = round(med, 1)
        for r in rows:
            emo = r["emotion"]
            tol = _F0_HIGH_EMO_TOL_PCT if emo in HIGH_EMOTION_TAGS else _F0_NORMAL_TOL_PCT
            rel_diff = abs(r["f0_hz"] - med) / med
            if rel_diff > tol:
                f0_warn_count += 1
                issues.append(
                    make_issue(
                        f"G2_F0_DRIFT_{spk}_C{r.get('chapter') or 0}_L{r.get('line') or f0_warn_count}",
                        "GATE_2_VOICE",
                        "WARN",  # Strictly WARN, never BLOCK
                        "VOICE_F0_DRIFT_WARN",
                        (
                            f"Cảnh báo phụ F0: Nhân vật {spk} (Ch{r.get('chapter') or '?'} câu {r.get('line') or '?'}) "
                            f"có cao độ {r['f0_hz']:.0f}Hz lệch {rel_diff * 100:.0f}% so với median {med:.0f}Hz "
                            f"(cảm xúc={emo}, ngưỡng ±{tol * 100:.0f}%)."
                        ),
                        timestamp_sec=r.get("start_sec"),
                        target_ref=make_target_ref(
                            chapter=r.get("chapter"),
                            line=r.get("line"),
                            speaker=spk,
                        ),
                        retry_action="resynth_line",
                        details={
                            "line_f0_hz": round(r["f0_hz"], 1),
                            "speaker_median_f0_hz": round(med, 1),
                            "rel_diff_pct": round(rel_diff * 100.0, 1),
                            "emotion": emo,
                            "tolerance_pct": round(tol * 100.0, 1),
                        },
                    )
                )

    return _finalize_gate_result(
        "GATE_2_VOICE",
        issues,
        metrics={
            "voice_engine_counts": dict(ve_counts),
            "fallback_counts": dict(fb_counts),
            "rpd_exhausted": detected_rpd,
            "line_records_count": len(line_records),
            "speaker_median_f0_hz": speaker_median_f0,
            "f0_warn_count": f0_warn_count,
            "tts_failed_count": len(tts_failed),
        },
        ok_summary="Giọng đọc đúng khóa nhân vật, không fallback sai engine.",
    )


# ==============================================================================
# GATE 3: FACE PRIVACY MASKING TELEMETRY (ON FACE-DETECTED FRAMES ONLY)
# ==============================================================================

def evaluate_gate3_privacy(
    privacy_telemetry: dict[str, Any] | list[dict[str, Any]] | None,
    *,
    face_blur_enabled: bool = False,
    face_blur_style: str = "",
    draft_skip_privacy: bool = False,
    is_draft: bool = False,
) -> dict[str, Any]:
    """
    Gate 3:
    - Gaussian blur fallback ratio is strictly divided by `face_detected_frames` (NEVER total video frames).
    - Checks rapid flicker (ai_face_3d <-> blur transitions) and long contiguous blur streaks.
    """
    if not face_blur_enabled and not privacy_telemetry:
        return {
            "gate": "GATE_3_PRIVACY",
            "status": "SKIP",
            "score": 100,
            "summary": "Che mặt đang tắt — bỏ qua Gate 3.",
            "metrics": {"face_blur_enabled": False},
            "issues": [],
        }

    issues: list[dict[str, Any]] = []
    if face_blur_enabled and draft_skip_privacy and not is_draft:
        issues.append(
            make_issue(
                "G3_PRIVACY_SKIPPED_ON_FINAL",
                "GATE_3_PRIVACY",
                "BLOCK",
                "PRIVACY_SKIPPED_ON_FINAL",
                "Bản xuất chính thức có bật che mặt nhưng cờ draft_skip_privacy vẫn đang bật.",
                target_ref=make_target_ref(),
                retry_action="rerender_segment",
            )
        )

    segments: list[dict[str, Any]] = []
    if isinstance(privacy_telemetry, list):
        segments = [s for s in privacy_telemetry if isinstance(s, dict)]
    elif isinstance(privacy_telemetry, dict):
        if isinstance(privacy_telemetry.get("segments"), list):
            segments = [s for s in privacy_telemetry["segments"] if isinstance(s, dict)]
        elif privacy_telemetry:
            segments = [privacy_telemetry]

    total_video_frames = 0
    total_face_frames = 0
    total_3d_req_frames = 0
    total_3d_ok_frames = 0
    total_gauss_fb_frames = 0
    total_flickers = 0
    max_streak_sec = 0.0
    max_streak_frames = 0

    for seg_i, seg in enumerate(segments):
        clip_id = str(seg.get("clip_id") or seg.get("source") or f"seg_{seg_i + 1:04d}")
        fps = float(seg.get("fps") or 30.0)
        if fps <= 0:
            fps = 30.0
        t_frames = int(seg.get("total_frames") or 0)
        face_frames = int(seg.get("face_detected_frames") or 0)
        req_3d = int(seg.get("ai_face_3d_requested_frames") or 0)
        ok_3d = int(seg.get("ai_face_3d_success_frames") or 0)
        gauss_fb = int(seg.get("gaussian_fallback_frames") or 0)
        flickers = int(seg.get("flicker_transitions") or 0)
        streak_f = int(seg.get("max_blur_streak_frames") or 0)
        streak_s = float(
            seg.get("max_blur_streak_sec")
            if seg.get("max_blur_streak_sec") is not None
            else (streak_f / fps)
        )
        ts_start = seg.get("timeline_start")

        total_video_frames += t_frames
        total_face_frames += face_frames
        total_3d_req_frames += req_3d
        total_3d_ok_frames += ok_3d
        total_gauss_fb_frames += gauss_fb
        total_flickers += flickers
        if streak_s > max_streak_sec:
            max_streak_sec = streak_s
        if streak_f > max_streak_frames:
            max_streak_frames = streak_f

        # Evaluate segment only when ai_face_3d was requested on face-detected frames
        if req_3d > 0 and face_frames > 0:
            # Denominator is strictly face_detected_frames (never total_frames!)
            seg_blur_ratio = gauss_fb / float(face_frames)
            if face_frames >= 10 and seg_blur_ratio > 0.35:
                issues.append(
                    make_issue(
                        f"G3_SEG_BLUR_RATIO_HIGH_{seg_i}",
                        "GATE_3_PRIVACY",
                        "BLOCK",
                        "PRIVACY_BLUR_RATIO_HIGH",
                        (
                            f"Đoạn `{clip_id}` bị rơi về làm mờ Gaussian {seg_blur_ratio * 100:.1f}% "
                            f"trên tổng {face_frames} frame có mặt ({gauss_fb}/{face_frames}) khi dùng ai_face_3d."
                        ),
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "gaussian_fallback_frames": gauss_fb,
                            "face_detected_frames": face_frames,
                            "total_frames": t_frames,
                            "blur_ratio_on_face_frames": round(seg_blur_ratio, 4),
                        },
                    )
                )
            elif face_frames >= 6 and seg_blur_ratio > 0.15:
                issues.append(
                    make_issue(
                        f"G3_SEG_BLUR_RATIO_WARN_{seg_i}",
                        "GATE_3_PRIVACY",
                        "WARN",
                        "PRIVACY_BLUR_RATIO_WARN",
                        (
                            f"Đoạn `{clip_id}` có {seg_blur_ratio * 100:.1f}% frame có mặt bị mờ Gaussian "
                            f"({gauss_fb}/{face_frames})."
                        ),
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "gaussian_fallback_frames": gauss_fb,
                            "face_detected_frames": face_frames,
                            "blur_ratio_on_face_frames": round(seg_blur_ratio, 4),
                        },
                    )
                )

            flicker_rate = flickers / float(max(1, req_3d))
            if flickers >= 8 and flicker_rate >= 0.12:
                issues.append(
                    make_issue(
                        f"G3_SEG_FLICKER_HIGH_{seg_i}",
                        "GATE_3_PRIVACY",
                        "BLOCK",
                        "PRIVACY_FLICKER_HIGH",
                        (
                            f"Đoạn `{clip_id}` bị nhấp nháy che mặt (ai_face_3d ↔ blur) "
                            f"{flickers} lần trên {req_3d} frame có mặt."
                        ),
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "flicker_transitions": flickers,
                            "flicker_rate": round(flicker_rate, 4),
                        },
                    )
                )
            elif flickers >= 4:
                issues.append(
                    make_issue(
                        f"G3_SEG_FLICKER_WARN_{seg_i}",
                        "GATE_3_PRIVACY",
                        "WARN",
                        "PRIVACY_FLICKER_WARN",
                        f"Đoạn `{clip_id}` có hiện tượng nháy ai_face_3d ↔ blur ({flickers} lần chuyển).",
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "flicker_transitions": flickers,
                            "flicker_rate": round(flicker_rate, 4),
                        },
                    )
                )

            if streak_s >= 2.5:
                issues.append(
                    make_issue(
                        f"G3_SEG_BLUR_STREAK_HIGH_{seg_i}",
                        "GATE_3_PRIVACY",
                        "BLOCK",
                        "PRIVACY_LONG_BLUR_STREAK",
                        (
                            f"Đoạn `{clip_id}` có chuỗi frame bị mờ Gaussian kéo dài {streak_s:.2f}s "
                            f"({streak_f} frame liên tiếp) khi đang bật ai_face_3d."
                        ),
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "max_blur_streak_sec": round(streak_s, 2),
                            "max_blur_streak_frames": streak_f,
                        },
                    )
                )
            elif streak_s >= 1.2:
                issues.append(
                    make_issue(
                        f"G3_SEG_BLUR_STREAK_WARN_{seg_i}",
                        "GATE_3_PRIVACY",
                        "WARN",
                        "PRIVACY_BLUR_STREAK_WARN",
                        f"Đoạn `{clip_id}` có chuỗi mờ kéo dài {streak_s:.2f}s ({streak_f} frame).",
                        timestamp_sec=ts_start,
                        target_ref=make_target_ref(clip_id=clip_id),
                        retry_action="rerender_segment",
                        details={
                            "clip_id": clip_id,
                            "max_blur_streak_sec": round(streak_s, 2),
                            "max_blur_streak_frames": streak_f,
                        },
                    )
                )

    agg_blur_ratio = (
        round(total_gauss_fb_frames / float(total_face_frames), 4)
        if total_face_frames > 0
        else 0.0
    )

    # Aggregate checks catch systemic fallback/flicker spread across many short clips (<10 face frames each)
    if total_3d_req_frames > 0 and total_face_frames >= 10:
        has_seg_blur_block = any(i.get("code") == "PRIVACY_BLUR_RATIO_HIGH" for i in issues)
        if not has_seg_blur_block and agg_blur_ratio > 0.35:
            first_fb_seg = next(
                (s for s in segments if int(s.get("gaussian_fallback_frames") or 0) > 0),
                segments[0] if segments else {},
            )
            issues.append(
                make_issue(
                    "G3_AGG_BLUR_RATIO_HIGH",
                    "GATE_3_PRIVACY",
                    "BLOCK",
                    "PRIVACY_BLUR_RATIO_HIGH",
                    (
                        f"Tổng thể video bị rơi về làm mờ Gaussian {agg_blur_ratio * 100:.1f}% "
                        f"trên tổng {total_face_frames} frame có mặt ({total_gauss_fb_frames}/{total_face_frames}) khi dùng ai_face_3d."
                    ),
                    timestamp_sec=first_fb_seg.get("timeline_start") if isinstance(first_fb_seg, dict) else None,
                    target_ref=make_target_ref(
                        clip_id=str(first_fb_seg.get("clip_id") or first_fb_seg.get("source") or "")
                        if isinstance(first_fb_seg, dict)
                        else None
                    ),
                    retry_action="rerender_segment",
                    details={
                        "gaussian_fallback_frames": total_gauss_fb_frames,
                        "face_detected_frames": total_face_frames,
                        "total_video_frames": total_video_frames,
                        "blur_ratio_on_face_frames": agg_blur_ratio,
                        "aggregate": True,
                    },
                )
            )
        has_seg_flicker_block = any(i.get("code") == "PRIVACY_FLICKER_HIGH" for i in issues)
        agg_flicker_rate = total_flickers / float(max(1, total_3d_req_frames))
        if not has_seg_flicker_block and total_flickers >= 8 and agg_flicker_rate >= 0.12:
            issues.append(
                make_issue(
                    "G3_AGG_FLICKER_HIGH",
                    "GATE_3_PRIVACY",
                    "BLOCK",
                    "PRIVACY_FLICKER_HIGH",
                    (
                        f"Tổng thể video bị nhấp nháy che mặt (ai_face_3d ↔ blur) "
                        f"{total_flickers} lần trên {total_3d_req_frames} frame có mặt."
                    ),
                    target_ref=make_target_ref(),
                    retry_action="rerender_segment",
                    details={
                        "flicker_transitions": total_flickers,
                        "ai_face_3d_requested_frames": total_3d_req_frames,
                        "flicker_rate": round(agg_flicker_rate, 4),
                        "aggregate": True,
                    },
                )
            )

    return _finalize_gate_result(
        "GATE_3_PRIVACY",
        issues,
        metrics={
            "face_blur_enabled": bool(face_blur_enabled),
            "face_blur_style": str(face_blur_style or ""),
            "segments_checked": len(segments),
            "total_video_frames": total_video_frames,
            "face_detected_frames": total_face_frames,
            "ai_face_3d_requested_frames": total_3d_req_frames,
            "ai_face_3d_success_frames": total_3d_ok_frames,
            "gaussian_fallback_frames": total_gauss_fb_frames,
            "blur_ratio_on_face_frames": agg_blur_ratio,
            "flicker_transitions": total_flickers,
            "max_blur_streak_frames": max_streak_frames,
            "max_blur_streak_sec": round(max_streak_sec, 2),
        },
        ok_summary=(
            f"Che mặt ổn định ({total_face_frames} frame có mặt, tỷ lệ fallback blur {agg_blur_ratio * 100:.1f}%, nháy={total_flickers})."
            if total_face_frames > 0
            else "Che mặt bật (chưa có thống kê frame hoặc không phát hiện mặt cần che)."
        ),
    )


# ==============================================================================
# GATE 4: FINAL MEDIA & A/V TECHNICAL AUDIT
# ==============================================================================

def probe_video_streams(video_path: Path, ffprobe_bin: str | None = None) -> dict[str, Any]:
    vp = Path(video_path)
    out: dict[str, Any] = {
        "exists": vp.is_file(),
        "size_bytes": int(vp.stat().st_size) if vp.is_file() else 0,
        "has_video": False,
        "has_audio": False,
        "width": 0,
        "height": 0,
        "fps": 30.0,
        "duration_sec": 0.0,
        "video_dur": 0.0,
        "audio_dur": 0.0,
        "av_drift_sec": 0.0,
    }
    if not vp.is_file():
        return out
    ffprobe = ffprobe_bin or find_media_binary("ffprobe")
    if not ffprobe:
        return out
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,r_frame_rate,duration",
                "-of",
                "json",
                str(vp),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        if proc.returncode != 0:
            return out
        data = json.loads(proc.stdout or "{}")
        fmt_dur = float((data.get("format") or {}).get("duration") or 0.0)
        out["duration_sec"] = round(fmt_dur, 3)
        for st in data.get("streams") or []:
            ctype = st.get("codec_type")
            sdur = float(st.get("duration") or fmt_dur or 0.0)
            if ctype == "video" and not out["has_video"]:
                out["has_video"] = True
                out["width"] = int(st.get("width") or 0)
                out["height"] = int(st.get("height") or 0)
                out["video_dur"] = round(sdur, 3)
                rfr = str(st.get("r_frame_rate") or "30/1")
                if "/" in rfr:
                    num, den = rfr.split("/", 1)
                    if float(den) > 0:
                        out["fps"] = round(float(num) / float(den), 3)
            elif ctype == "audio" and not out["has_audio"]:
                out["has_audio"] = True
                out["audio_dur"] = round(sdur, 3)
        if out["has_video"] and out["has_audio"]:
            out["av_drift_sec"] = round(abs(out["video_dur"] - out["audio_dur"]), 3)
    except Exception:
        pass
    return out


def measure_audio_loudness(video_path: Path, ffmpeg_bin: str | None = None) -> dict[str, float] | None:
    ffmpeg = ffmpeg_bin or find_media_binary("ffmpeg")
    if not ffmpeg or not Path(video_path).is_file():
        return None
    try:
        proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                str(video_path),
                "-vn",
                "-af",
                "volumedetect",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
        )
        stderr = proc.stderr or ""
        m_mean = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        m_max = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        res: dict[str, float] = {}
        if m_mean:
            res["mean_volume_db"] = float(m_mean.group(1))
        if m_max:
            res["max_volume_db"] = float(m_max.group(1))
        return res or None
    except Exception:
        return None


def evaluate_gate4_media(
    video_path: Path | None,
    *,
    av_audit: dict[str, Any] | None = None,
    audio_mix: dict[str, Any] | None = None,
    cut_review: dict[str, Any] | None = None,
    mute_voice: bool = False,
    expected_duration_sec: float = 0.0,
    srt_path: Path | None = None,
    ae_overlay_events: list[dict[str, Any]] | None = None,
    aspect_ratio: str = "",
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    probe: dict[str, Any] = {}
    if video_path is not None:
        probe = probe_video_streams(Path(video_path), ffprobe_bin=ffprobe_bin)
        if not probe["exists"] or probe["size_bytes"] <= 1024:
            issues.append(
                make_issue(
                    "G4_FILE_MISSING_OR_EMPTY",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "MEDIA_FILE_INVALID",
                    "File MP4 đầu ra không tồn tại hoặc dung lượng rỗng.",
                    target_ref=make_target_ref(clip_id=Path(video_path).name),
                    retry_action="rerender_segment",
                    details={"size_bytes": probe["size_bytes"]},
                )
            )
            return _finalize_gate_result("GATE_4_MEDIA", issues, metrics=probe, ok_summary="")

        if not probe["has_video"] or probe["duration_sec"] <= 0.5:
            issues.append(
                make_issue(
                    "G4_VIDEO_STREAM_INVALID",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "MEDIA_VIDEO_INVALID",
                    f"Luồng hình MP4 lỗi hoặc thời lượng quá ngắn ({probe['duration_sec']}s).",
                    target_ref=make_target_ref(clip_id=Path(video_path).name),
                    retry_action="rerender_segment",
                    details=probe,
                )
            )

        if not mute_voice and not probe["has_audio"]:
            issues.append(
                make_issue(
                    "G4_AUDIO_STREAM_MISSING",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "MEDIA_AUDIO_MISSING",
                    "Video đầu ra bị mất hoàn toàn luồng âm thanh.",
                    target_ref=make_target_ref(clip_id=Path(video_path).name),
                    retry_action="rerender_segment",
                )
            )

    # A/V drift
    drift = None
    if isinstance(av_audit, dict) and av_audit.get("av_drift_sec") is not None:
        try:
            drift = abs(float(av_audit["av_drift_sec"]))
        except (TypeError, ValueError):
            drift = None
    elif probe.get("has_video") and probe.get("has_audio"):
        drift = float(probe.get("av_drift_sec") or 0.0)

    if drift is not None:
        if drift > 0.35:
            issues.append(
                make_issue(
                    "G4_AV_DRIFT_HIGH",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "AV_DRIFT_HIGH",
                    f"Lệch đồng bộ hình–tiếng quá lớn: ±{drift:.2f}s (ngưỡng chặn 0.35s).",
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="rerender_segment",
                    details={"av_drift_sec": round(drift, 3)},
                )
            )
        elif drift > 0.15:
            issues.append(
                make_issue(
                    "G4_AV_DRIFT_WARN",
                    "GATE_4_MEDIA",
                    "WARN",
                    "AV_DRIFT_WARN",
                    f"Độ lệch hình–tiếng nhẹ: ±{drift:.2f}s.",
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="rerender_segment",
                    details={"av_drift_sec": round(drift, 3)},
                )
            )

    # Loudness / silence check
    loudness: dict[str, Any] = {}
    if isinstance(audio_mix, dict):
        if audio_mix.get("mean_volume_db") is not None:
            loudness["mean_volume_db"] = float(audio_mix["mean_volume_db"])
        if audio_mix.get("max_volume_db") is not None:
            loudness["max_volume_db"] = float(audio_mix["max_volume_db"])
    if not loudness and video_path is not None and probe.get("has_audio"):
        measured = measure_audio_loudness(Path(video_path), ffmpeg_bin=ffmpeg_bin)
        if measured:
            loudness.update(measured)

    if not mute_voice and "mean_volume_db" in loudness:
        mv = float(loudness["mean_volume_db"])
        if mv < -42.0:
            issues.append(
                make_issue(
                    "G4_AUDIO_NEAR_SILENT",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "AUDIO_NEAR_SILENT",
                    f"Âm lượng trung bình quá nhỏ / gần như câm ({mv:.1f} dBFS).",
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="resynth_line",
                    details=loudness,
                )
            )
    if "max_volume_db" in loudness and float(loudness["max_volume_db"]) >= -0.05:
        issues.append(
            make_issue(
                "G4_AUDIO_CLIPPING_WARN",
                "GATE_4_MEDIA",
                "WARN",
                "AUDIO_CLIPPING",
                f"Đỉnh âm lượng sát ngưỡng vỡ tiếng ({loudness['max_volume_db']:.1f} dBFS).",
                target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                retry_action="rerender_segment",
                details=loudness,
            )
        )

    # Cut review (black/white frames, short cuts)
    if isinstance(cut_review, dict):
        dark_list = cut_review.get("dark") if isinstance(cut_review.get("dark"), list) else []
        white_list = cut_review.get("white") if isinstance(cut_review.get("white"), list) else []
        if len(dark_list) >= 3:
            first_t = dark_list[0].get("t") if isinstance(dark_list[0], dict) else (dark_list[0] if isinstance(dark_list[0], (int, float)) else None)
            issues.append(
                make_issue(
                    "G4_BLACK_FRAMES_HIGH",
                    "GATE_4_MEDIA",
                    "BLOCK",
                    "BLACK_FRAMES",
                    f"Phát hiện {len(dark_list)} đoạn màn hình đen bất thường trong video xuất.",
                    timestamp_sec=first_t,
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="rerender_segment",
                    details={"dark_count": len(dark_list), "dark": dark_list[:6]},
                )
            )
        elif len(dark_list) >= 1:
            first_t = dark_list[0].get("t") if isinstance(dark_list[0], dict) else (dark_list[0] if isinstance(dark_list[0], (int, float)) else None)
            issues.append(
                make_issue(
                    "G4_BLACK_FRAMES_WARN",
                    "GATE_4_MEDIA",
                    "WARN",
                    "BLACK_FRAMES",
                    f"Phát hiện {len(dark_list)} khung hình tối/đen khi chuyển cảnh.",
                    timestamp_sec=first_t,
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="rerender_segment",
                    details={"dark_count": len(dark_list), "dark": dark_list[:6]},
                )
            )
        if len(white_list) >= 2:
            issues.append(
                make_issue(
                    "G4_WHITE_FLASH_WARN",
                    "GATE_4_MEDIA",
                    "WARN",
                    "WHITE_FLASH_FRAMES",
                    f"Phát hiện {len(white_list)} khung hình chớp trắng.",
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="rerender_segment",
                    details={"white_count": len(white_list)},
                )
            )

    # Duration delta check
    actual_dur = float(probe.get("duration_sec") or 0.0)
    if expected_duration_sec >= 10.0 and actual_dur > 0.5:
        delta = actual_dur - expected_duration_sec
        if abs(delta) > max(10.0, expected_duration_sec * 0.25):
            issues.append(
                make_issue(
                    "G4_DURATION_DELTA_WARN",
                    "GATE_4_MEDIA",
                    "WARN",
                    "DURATION_MISMATCH",
                    f"Thời lượng thực tế ({actual_dur:.1f}s) lệch {delta:+.1f}s so với mục tiêu ({expected_duration_sec:.0f}s).",
                    target_ref=make_target_ref(clip_id=Path(video_path).name if video_path else None),
                    retry_action="manual_review",
                    details={"actual_sec": actual_dur, "expected_sec": expected_duration_sec, "delta_sec": round(delta, 2)},
                )
            )

    # SRT emotion/stage-direction bracket leak check (BLOCKER!)
    srt_leaks = 0
    if not mute_voice and srt_path is not None and Path(srt_path).is_file():
        try:
            srt_raw = Path(srt_path).read_text(encoding="utf-8-sig", errors="replace")
            cur_ts = 0.0
            first_leak_ts: float | None = None
            first_leak_txt = ""
            for raw_ln in srt_raw.splitlines():
                ln = raw_ln.strip()
                m_ts = re.match(r"^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->", ln)
                if m_ts:
                    cur_ts = (
                        int(m_ts.group(1)) * 3600.0
                        + int(m_ts.group(2)) * 60.0
                        + int(m_ts.group(3))
                        + int(m_ts.group(4)) / 1000.0
                    )
                    continue
                if not ln or ln.isdigit():
                    continue
                m_tag = _EMOTION_TAG_RE.search(ln) or _SRT_RESIDUAL_STAGE_TAG_RE.search(ln)
                if m_tag:
                    srt_leaks += 1
                    if first_leak_ts is None:
                        first_leak_ts = cur_ts
                        first_leak_txt = m_tag.group(0)
            if srt_leaks > 0:
                issues.append(
                    make_issue(
                        "G4_SRT_EMOTION_TAG_LEAK",
                        "GATE_4_MEDIA",
                        "BLOCK",
                        "SRT_EMOTION_TAG_LEAK",
                        f"Phụ đề SRT bị lọt {srt_leaks} thẻ cảm xúc dạng ngoặc vuông (đầu tiên: '{first_leak_txt}').",
                        timestamp_sec=first_leak_ts,
                        target_ref=make_target_ref(clip_id=Path(srt_path).name),
                        retry_action="resynth_line",
                        details={"leak_count": srt_leaks, "first_tag": first_leak_txt},
                    )
                )
        except Exception:
            pass

    # Deterministic AE overlay checks: truncated Vietnamese headlines & off-subject portrait-in-16:9 tracking
    ae_issues_cnt = 0
    if isinstance(ae_overlay_events, list) and ae_overlay_events:
        try:
            try:
                import ae_motion_fx as _ae_qa
            except ImportError:
                from scripts import ae_motion_fx as _ae_qa
        except Exception:
            _ae_qa = None
        ar_is_169 = str(aspect_ratio or "").strip() == "16:9" or (
            int(probe.get("width") or 0) > int(probe.get("height") or 0)
        )
        for ev_i, ev in enumerate(ae_overlay_events[:24]):
            if not isinstance(ev, dict):
                continue
            ev_hl = str(ev.get("headline") or "").strip()
            ev_ts = ev.get("mid_sec") if ev.get("mid_sec") is not None else ev.get("start_sec")
            ev_kind = str(ev.get("kind") or "ae")
            if _ae_qa is not None and ev_hl and _ae_qa.is_truncated_vi_headline(ev_hl):
                ae_issues_cnt += 1
                issues.append(
                    make_issue(
                        f"G4_AE_HEADLINE_TRUNC_{ev_i}",
                        "GATE_4_MEDIA",
                        "WARN",
                        "AE_HEADLINE_TRUNCATED",
                        f"Tiêu đề hiệu ứng {ev_kind} có dấu hiệu cụt chữ tiếng Việt: '{ev_hl}'.",
                        timestamp_sec=float(ev_ts) if ev_ts is not None else None,
                        target_ref=make_target_ref(clip_id=ev_kind),
                        retry_action="rerender_segment",
                        details={"headline": ev_hl, "kind": ev_kind},
                    )
                )
            txr = ev.get("track_x_range")
            if (
                ar_is_169
                and bool(ev.get("source_portrait"))
                and ev_kind in ("spotlight", "face_callout")
                and isinstance(txr, (list, tuple))
                and len(txr) == 2
            ):
                x_lo, x_hi = float(txr[0]), float(txr[1])
                if x_lo < 30.0 or x_hi > 70.0:
                    ae_issues_cnt += 1
                    issues.append(
                        make_issue(
                            f"G4_AE_TRACK_OFF_{ev_i}",
                            "GATE_4_MEDIA",
                            "WARN",
                            "AE_SPOTLIGHT_OFF_SUBJECT",
                            f"Vòng theo dõi {ev_kind} bị lệch ra vùng nền mờ 16:9 (x={x_lo:.1f}–{x_hi:.1f}%, ngoài vùng ảnh dọc 34–66%).",
                            timestamp_sec=float(ev_ts) if ev_ts is not None else None,
                            target_ref=make_target_ref(clip_id=ev_kind),
                            retry_action="rerender_segment",
                            details={"track_x_range": [x_lo, x_hi], "kind": ev_kind},
                        )
                    )

    metrics = {
        **probe,
        "av_drift_sec": round(drift, 3) if drift is not None else None,
        **loudness,
        "dark_frames": len((cut_review or {}).get("dark") or []) if isinstance(cut_review, dict) else 0,
        "white_frames": len((cut_review or {}).get("white") or []) if isinstance(cut_review, dict) else 0,
        "srt_tag_leaks": srt_leaks,
        "ae_overlay_issues": ae_issues_cnt,
    }
    return _finalize_gate_result(
        "GATE_4_MEDIA",
        issues,
        metrics=metrics,
        ok_summary=(
            f"MP4 kỹ thuật tốt ({probe.get('width', 0)}×{probe.get('height', 0)}, {actual_dur:.1f}s, A/V ±{(drift or 0.0):.2f}s)."
        ),
    )


# ==============================================================================
# MASKED CONTACT SHEET GENERATOR WITH TIMESTAMPS ON EVERY TILE
# ==============================================================================

def _pick_contact_sheet_timestamps(
    duration_sec: float,
    count: int,
    focus_timestamps_sec: list[float] | None = None,
) -> list[float]:
    dur = max(0.5, float(duration_sec or 0.5))
    n = max(1, int(count))
    start_pad = min(0.8, dur * 0.04)
    end_pad = max(start_pad + 0.1, dur - min(0.8, dur * 0.04))
    if n == 1:
        base = [round(dur * 0.5, 2)]
    else:
        step = (end_pad - start_pad) / float(n - 1)
        base = [round(start_pad + i * step, 2) for i in range(n)]

    focus_clean: list[float] = []
    for raw_t in (focus_timestamps_sec or []):
        try:
            ft = float(raw_t)
            if math.isfinite(ft) and 0.0 <= ft <= dur:
                focus_clean.append(round(min(max(0.1, ft), max(0.1, dur - 0.1)), 2))
        except (TypeError, ValueError):
            continue

    if not focus_clean:
        return base

    # Replace nearest uniform slot with each unique focus timestamp so issues are visibly sampled
    result = list(base)
    used_indices: set[int] = set()
    for ft in focus_clean[: max(1, n // 2)]:
        best_i = min(
            (i for i in range(n) if i not in used_indices),
            key=lambda i: abs(result[i] - ft),
            default=None,
        )
        if best_i is not None:
            result[best_i] = ft
            used_indices.add(best_i)
    return sorted(result)


def build_contact_sheet(
    video_path: Path,
    out_image_path: Path,
    *,
    grid: str = "4x3",
    timestamps_sec: list[float] | None = None,
    focus_timestamps_sec: list[float] | None = None,
    tile_width: int = 360,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> dict[str, Any] | None:
    """
    Generate a 3x3 or 4x3 contact sheet strictly from the rendered/already-masked MP4,
    stamping crisp `MM:SS.s` timestamps onto the top-left corner of every tile.
    """
    vp = Path(video_path)
    if not vp.is_file():
        return None
    grid_clean = "3x3" if str(grid or "").strip().lower() == "3x3" else "4x3"
    cols, rows = (3, 3) if grid_clean == "3x3" else (4, 3)
    total_tiles = cols * rows

    probe = probe_video_streams(vp, ffprobe_bin=ffprobe_bin)
    dur = float(probe.get("duration_sec") or 0.0)

    import cv2
    from PIL import Image, ImageDraw, ImageFont

    cap = cv2.VideoCapture(str(vp))
    if not cap.isOpened():
        return None
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or probe.get("fps") or 30.0)
        if fps <= 0.1 or fps > 240.0:
            fps = 30.0
        frame_cnt = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if dur <= 0.1 and frame_cnt > 0:
            dur = frame_cnt / fps
        if dur <= 0.1:
            return None

        if timestamps_sec:
            ts_list = [round(max(0.0, min(dur - 0.05, float(t))), 2) for t in timestamps_sec[:total_tiles]]
        else:
            ts_list = _pick_contact_sheet_timestamps(dur, total_tiles, focus_timestamps_sec=focus_timestamps_sec)

        raw_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or probe.get("width") or 1280)
        raw_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or probe.get("height") or 720)
        if raw_h > raw_w and raw_w > 0:
            # Portrait 9:16: keep compact portrait tiles without wide empty sidebars
            th = max(280, min(426, int(round(tile_width * 1.15))))
            tw = max(160, min(320, int(round(th * (raw_w / float(raw_h))))))
        else:
            aspect = (raw_h / float(raw_w)) if raw_w > 0 else (9.0 / 16.0)
            tw = max(180, int(tile_width))
            th = max(140, min(420, int(round(tw * aspect))))

        sampled_tiles: list[tuple[float, Image.Image]] = []
        for ts in ts_list:
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                # Fallback seek by frame index
                f_idx = max(0, min(max(0, frame_cnt - 1), int(round(ts * fps))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            # Letterbox fit inside (tw, th) on obsidian background
            img.thumbnail((tw, th), Image.Resampling.LANCZOS)
            tile = Image.new("RGB", (tw, th), (10, 12, 18))
            ox = (tw - img.width) // 2
            oy = (th - img.height) // 2
            tile.paste(img, (ox, oy))
            sampled_tiles.append((ts, tile))
    finally:
        cap.release()

    if not sampled_tiles:
        return None

    pad = 8
    header_h = 34
    canvas_w = cols * tw + (cols + 1) * pad
    canvas_h = header_h + rows * th + (rows + 1) * pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), (8, 9, 13))
    draw = ImageDraw.Draw(canvas)

    font = ImageFont.load_default()
    font_small = font
    for font_cand in (
        r"C:\Windows\Fonts\consolab.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ):
        if Path(font_cand).is_file():
            try:
                font = ImageFont.truetype(font_cand, 15)
                font_small = ImageFont.truetype(font_cand, 14)
                break
            except Exception:
                pass

    header_txt = f"MASKED QA CONTACT SHEET · {vp.name} · {dur:.1f}s · {grid_clean}"
    draw.text((pad + 2, 8), header_txt[:110], fill=(229, 193, 88), font=font_small)

    used_timestamps: list[float] = []
    for idx_t, (ts, tile) in enumerate(sampled_tiles[:total_tiles]):
        r_i = idx_t // cols
        c_i = idx_t % cols
        x0 = pad + c_i * (tw + pad)
        y0 = header_h + pad + r_i * (th + pad)
        canvas.paste(tile, (x0, y0))
        # Subtle obsidian border around tile
        draw.rectangle([x0, y0, x0 + tw - 1, y0 + th - 1], outline=(48, 54, 70), width=1)
        # High-contrast timestamp badge in top-left corner of every tile
        ts_label = f"#{idx_t + 1:02d} {format_timestamp_mmss(ts)}"
        try:
            bbox = draw.textbbox((0, 0), ts_label, font=font)
            txt_w = bbox[2] - bbox[0]
            txt_h = bbox[3] - bbox[1]
        except Exception:
            txt_w, txt_h = len(ts_label) * 9, 16
        bx0, by0 = x0 + 6, y0 + 6
        bx1, by1 = min(x0 + tw - 4, bx0 + txt_w + 14), min(y0 + th - 4, by0 + txt_h + 10)
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=5, fill=(8, 9, 13), outline=(16, 185, 129), width=1)
        draw.text((bx0 + 7, by0 + 4), ts_label, fill=(248, 250, 252), font=font)
        used_timestamps.append(round(float(ts), 2))

    out_p = Path(out_image_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_jpg = out_p.with_name(f"{out_p.stem}.tmp.jpg")
    canvas.save(str(tmp_jpg), format="JPEG", quality=88, optimize=True)
    os.replace(tmp_jpg, out_p)

    return {
        "path": str(out_p),
        "grid": grid_clean,
        "frame_count": len(used_timestamps),
        "timestamps_sec": used_timestamps,
        "width": canvas_w,
        "height": canvas_h,
        "masked_source": True,
    }


# ==============================================================================
# GATE 5: AI VISUAL / CONTENT CRITIC (RESPECTS local_only PRIVACY GUARD)
# ==============================================================================

def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    txt = str(raw_text or "").strip()
    if not txt:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        txt = fenced.group(1).strip()
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    first = txt.find("{")
    last = txt.rfind("}")
    if first >= 0 and last > first:
        try:
            parsed = json.loads(txt[first : last + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


def _build_critic_prompt(
    qa_context: dict[str, Any],
    *,
    local_only: bool,
    contact_sheet_info: dict[str, Any] | None,
) -> str:
    pacing = qa_context.get("plan_pacing") if isinstance(qa_context.get("plan_pacing"), dict) else {}
    compact_ctx = {
        "rubric_version": QA_RUBRIC_VERSION,
        "video_name": qa_context.get("video_name") or "",
        "vibe": qa_context.get("content_vibe") or "",
        "aspect_ratio": qa_context.get("aspect_ratio") or "",
        "duration_sec": qa_context.get("duration_sec") or 0,
        "gates_1_to_4": qa_context.get("gates_summary") or {},
        "existing_issues": (qa_context.get("existing_issues") or [])[:12],
        "clip_dominance": (pacing.get("clip_dominance") or [])[:5],
        "golden_moments": (pacing.get("golden_moments") or [])[:4],
        "chapter_coverage": (pacing.get("chapter_coverage") or [])[:6],
        "opening_35s": {
            "golden_non_melody_sec": pacing.get("opening_35s_golden_sec", 0),
            "ai_voiced_sec": pacing.get("opening_35s_ai_sec"),
            "silent_sec": pacing.get("opening_35s_silent_sec"),
            "ch1_timing_conflicts": pacing.get("ch1_timing_conflicts", 0),
            "missing_turns_count": pacing.get("missing_turns_count", 0),
        },
        "ae_overlay_events": (qa_context.get("ae_overlay_events") or [])[:18],
        "script_excerpt": str(qa_context.get("script_excerpt") or "")[:1400],
        "contact_sheet_timestamps_sec": (
            contact_sheet_info.get("timestamps_sec")
            if (not local_only and isinstance(contact_sheet_info, dict))
            else []
        ),
    }
    visual_instruction = (
        "CHẾ ĐỘ local_only=true: KHÔNG có ảnh đính kèm. Chỉ đánh giá dựa trên JSON telemetry & kịch bản bên dưới."
        if local_only
        else (
            "Ảnh đính kèm là contact sheet cắt từ video ĐÃ CHE MẶT và có in sẵn mốc thời gian `#NN MM:SS.s` ở góc trên trái mỗi ô. "
            "Khi phát hiện lỗi hình ảnh (phụ đề đè mặt/khung, che mặt lỗi/lệch, khung đen, bố cục xấu), BẮT BUỘC trích dẫn đúng `timestamp_sec` từ nhãn góc ô."
        )
    )
    rubric_checks = (
        "BẮT BUỘC rà soát đầy đủ 5 tiêu chí sau:\n"
        "1) Lặp góc quay / bối cảnh liên tiếp: clip có <= 4 shot và <= 14% timeline là ĐẠT chuẩn đa dạng — CHỈ báo `CRITIC_PACING_ISSUE` (`retry_action=\"rerender_segment\"`) khi 1 nguồn vượt > 16% hoặc >= 5 cảnh tĩnh liên tiếp.\n"
        "2) Giữ chân 30–35s đầu (opening drag): Lưu ý `golden_moments = []` là BÌNH THƯỜNG nếu người dùng không yêu cầu giữ âm gốc — TUYỆT ĐỐI KHÔNG chê thiếu Golden Moment khi `opening_35s.ai_voiced_sec >= 24s`! Chỉ báo lỗi mở đầu trì khi `opening_35s.silent_sec >= 14s` hoặc có Golden Moment nhiễu/rớt thoại nặng (`retry_action=\"rewrite_script\"`).\n"
        "3) Cân bằng 3 hồi (mở đầu/chuẩn bị vs cao trào vs kết thúc) và độ mượt nhịp kể theo vibe.\n"
        "4) Trùng lặp banner chữ trên với phụ đề dưới, phụ đề đè chữ gốc, che mặt lỗi/lệch và đồng bộ nền mờ (blurred pillarbox).\n"
        "5) Chất lượng hiệu ứng After Effects (`ae_overlay_events` & ảnh contact sheet): soi kỹ `dual_collage` có chồng che nhau không, tiêu đề AE có bị cụt từ tiếng Việt không, vòng `spotlight` có bám đúng mặt chủ thể và nền trong suốt (không phủ đen tối) không.\n"
    )
    return (
        "Bạn là MiHu Agent — Đạo diễn QA Video chuyên nghiệp cho TikTok OpenReel AI. Hãy chấm điểm video theo rubric nghiêm ngặt (tự nhiên, có hồn, không bắt lỗi giả) và trả về DUY NHẤT 1 JSON hợp lệ.\n"
        f"{visual_instruction}\n"
        f"{rubric_checks}"
        "Schema JSON bắt buộc:\n"
        '{\n'
        '  "verdict": "PASS" | "WARN" | "BLOCK",\n'
        '  "score": 0..100,\n'
        '  "summary": "Tóm tắt ngắn gọn tiếng Việt 1-2 câu",\n'
        '  "highlights": ["Điểm tốt 1", "Điểm tốt 2"],\n'
        '  "issues": [\n'
        '    {\n'
        '      "severity": "BLOCK" | "WARN",\n'
        '      "code": "CRITIC_VISUAL_ISSUE" | "CRITIC_SUBTITLE_OVERLAP" | "CRITIC_PACING_ISSUE" | "CRITIC_STORY_ISSUE",\n'
        '      "message": "Mô tả rõ lỗi và cách khắc phục",\n'
        '      "timestamp_sec": 12.4,\n'
        '      "target_ref": {"chapter": null, "line": null, "clip_id": null, "speaker": null},\n'
        '      "retry_action": "resynth_line" | "rerender_segment" | "rewrite_script" | "manual_review"\n'
        '    }\n'
        '  ]\n'
        '}\n'
        "Dữ liệu đầu vào:\n"
        + json.dumps(compact_ctx, ensure_ascii=False, indent=2)
    )


def evaluate_gate5_critic(
    qa_context: dict[str, Any],
    *,
    contact_sheet_info: dict[str, Any] | None = None,
    local_only: bool = False,
    ai_caller: Callable[..., dict[str, Any]] | None = None,
    run_critic: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Gate 5: Multimodal or text-only AI Critic.
    When `local_only=True`, strictly NEVER attaches or sends any images (`images=()`).
    Returns `(gate_result, ai_critic_payload)`.
    """
    if not run_critic or ai_caller is None:
        reason = "Chưa bật AI Critic." if not run_critic else "Chưa cấu hình AI Critic caller (chỉ chạy kiểm tra kỹ thuật cục bộ)."
        critic_meta = {
            "used": False,
            "provider": "",
            "model": "",
            "local_only": bool(local_only),
            "sent_images": False,
            "verdict": "SKIP",
            "score": None,
            "summary": reason,
            "highlights": [],
            "issues": [],
            "raw_error": "",
        }
        gate_res = {
            "gate": "GATE_5_CRITIC",
            "status": "SKIP",
            "score": 100,
            "summary": reason,
            "metrics": {"local_only": bool(local_only), "sent_images": False, "used": False},
            "issues": [],
        }
        return gate_res, critic_meta

    prompt = _build_critic_prompt(
        qa_context,
        local_only=bool(local_only),
        contact_sheet_info=contact_sheet_info,
    )
    images_arg: tuple[Path, ...] = ()
    if not local_only and isinstance(contact_sheet_info, dict) and contact_sheet_info.get("path"):
        cs_p = Path(str(contact_sheet_info["path"]))
        if cs_p.is_file():
            images_arg = (cs_p,)

    try:
        raw_res = ai_caller(prompt, images=images_arg, local_only=bool(local_only))
    except Exception as exc:
        err_str = str(getattr(exc, "detail", exc))[:260]
        rpd_hit = is_rpd_exhausted_error(err_str)
        issue = make_issue(
            "G5_CRITIC_UNAVAILABLE",
            "GATE_5_CRITIC",
            "WARN",
            "CRITIC_QUOTA_OR_ERROR",
            f"AI Critic tạm không phản hồi ({err_str}) — giữ nguyên kết quả 4 tầng kỹ thuật.",
            retry_action="manual_review",
            details={"rpd_exhausted": rpd_hit, "error": err_str},
        )
        critic_meta = {
            "used": False,
            "provider": "",
            "model": "",
            "local_only": bool(local_only),
            "sent_images": bool(images_arg),
            "verdict": "WARN",
            "score": None,
            "summary": issue["message"],
            "highlights": [],
            "issues": [issue],
            "raw_error": err_str,
            "rpd_exhausted": rpd_hit,
        }
        return (
            _finalize_gate_result(
                "GATE_5_CRITIC",
                [issue],
                metrics={"local_only": bool(local_only), "sent_images": bool(images_arg), "rpd_exhausted": rpd_hit},
                ok_summary="",
            ),
            critic_meta,
        )

    raw_text = str((raw_res or {}).get("response") or "")
    parsed_raw = _extract_json_object(raw_text)
    parse_failed = parsed_raw is None
    parsed = parsed_raw if isinstance(parsed_raw, dict) else {}
    if parse_failed:
        verdict = "WARN"
        score = 60
        summary = (
            f"AI Critic trả về văn bản không đúng chuẩn JSON (cần kiểm tra thủ công): {raw_text[:180].strip()}"
            if raw_text.strip()
            else "AI Critic trả về phản hồi rỗng (không đúng chuẩn JSON)."
        )
        highlights = []
    else:
        verdict = str(parsed.get("verdict") or "WARN").strip().upper()
        if verdict not in ("PASS", "WARN", "BLOCK"):
            verdict = "WARN"
        try:
            score = max(0, min(100, int(round(float(parsed.get("score", 85 if verdict == "PASS" else 65))))))
        except (TypeError, ValueError):
            score = 85 if verdict == "PASS" else 65
        summary = str(parsed.get("summary") or raw_text[:200] or "AI Critic đã hoàn tất đánh giá.").strip()
        highlights = [str(x).strip() for x in (parsed.get("highlights") or []) if str(x).strip()][:6]

    issues: list[dict[str, Any]] = []
    if parse_failed:
        issues.append(
            make_issue(
                "G5_CRITIC_PARSE_ERROR",
                "GATE_5_CRITIC",
                "WARN",
                "CRITIC_PARSE_ERROR",
                summary,
                retry_action="manual_review",
                details={"source": "ai_critic", "raw_excerpt": raw_text[:300]},
            )
        )
    for idx_i, item in enumerate(parsed.get("issues") or []):
        if not isinstance(item, dict):
            continue
        issues.append(
            make_issue(
                f"G5_CRITIC_{idx_i}",
                "GATE_5_CRITIC",
                str(item.get("severity") or ("BLOCK" if verdict == "BLOCK" else "WARN")),
                str(item.get("code") or "CRITIC_VISUAL_ISSUE"),
                str(item.get("message") or "AI Critic phát hiện điểm cần chỉnh."),
                timestamp_sec=item.get("timestamp_sec"),
                target_ref=item.get("target_ref") if isinstance(item.get("target_ref"), dict) else None,
                retry_action=str(item.get("retry_action") or "manual_review"),
                details={"source": "ai_critic"},
            )
        )
    if verdict == "BLOCK" and not any(x["severity"] == "BLOCK" for x in issues):
        issues.append(
            make_issue(
                "G5_CRITIC_BLOCK_SUMMARY",
                "GATE_5_CRITIC",
                "BLOCK",
                "CRITIC_BLOCK",
                summary,
                retry_action="manual_review",
            )
        )

    critic_meta = {
        "used": True,
        "provider": str((raw_res or {}).get("provider") or ""),
        "model": str((raw_res or {}).get("model") or ""),
        "local_only": bool(local_only),
        "sent_images": bool(images_arg),
        "verdict": verdict,
        "score": score,
        "summary": summary,
        "highlights": highlights,
        "issues": issues,
        "raw_error": "JSON parse failed" if parse_failed else "",
        "rpd_exhausted": False,
    }
    gate_res = _finalize_gate_result(
        "GATE_5_CRITIC",
        issues,
        metrics={
            "local_only": bool(local_only),
            "sent_images": bool(images_arg),
            "provider": critic_meta["provider"],
            "model": critic_meta["model"],
            "critic_score": score,
            "verdict": verdict,
        },
        ok_summary=summary,
        override_score=score,
        override_status=verdict if not issues and verdict != "PASS" else None,
    )
    return gate_res, critic_meta


# ==============================================================================
# AGGREGATOR & FULL QA RUNNER
# ==============================================================================

def _finalize_gate_result(
    gate_id: str,
    issues: list[dict[str, Any]],
    *,
    metrics: dict[str, Any],
    ok_summary: str,
    override_score: int | None = None,
    override_status: str | None = None,
) -> dict[str, Any]:
    block_cnt = sum(1 for x in issues if x.get("severity") == "BLOCK")
    warn_cnt = sum(1 for x in issues if x.get("severity") == "WARN")
    if override_status in ("PASS", "WARN", "BLOCK", "SKIP"):
        status = override_status
    elif block_cnt > 0:
        status = "BLOCK"
    elif warn_cnt > 0:
        status = "WARN"
    else:
        status = "PASS"

    if override_score is not None:
        score = max(0, min(100, int(override_score)))
    else:
        score = max(0, 100 - block_cnt * 35 - warn_cnt * 10)
        if status == "BLOCK":
            score = min(score, 55)

    if issues:
        summary = issues[0]["message"]
        if len(issues) > 1:
            summary += f" (+{len(issues) - 1} vấn đề khác)"
    else:
        summary = ok_summary or "Đạt kiểm tra."

    return {
        "gate": gate_id,
        "status": status,
        "score": score,
        "summary": summary,
        "metrics": metrics,
        "issues": issues,
    }


def plan_auto_heal_action(
    qa_payload: dict[str, Any] | None,
    *,
    heal_used: int = 0,
    max_heals: int = 1,
    critic_min_score: int = 72,
) -> dict[str, Any] | None:
    """
    Pure policy helper for controlled `auto_heal` mode ("Chiêu cuối").
    Hard guardrails:
      - NEVER heal once `heal_used >= max_heals` (default 1).
      - NEVER auto-retry when `rpd_exhausted` is True anywhere in the payload/issues.
    Accepts either a single gate result dict or a full `qa_report` dict.
    """
    if not isinstance(qa_payload, dict) or int(heal_used) >= int(max_heals):
        return None

    def _has_rpd(obj: dict[str, Any]) -> bool:
        if obj.get("rpd_exhausted"):
            return True
        if isinstance(obj.get("metrics"), dict) and obj["metrics"].get("rpd_exhausted"):
            return True
        for iss in (obj.get("issues") or []):
            if isinstance(iss, dict) and isinstance(iss.get("details"), dict) and iss["details"].get("rpd_exhausted"):
                return True
        if isinstance(obj.get("gates"), dict):
            for gv in obj["gates"].values():
                if isinstance(gv, dict) and _has_rpd(gv):
                    return True
        return False

    if _has_rpd(qa_payload):
        return None

    # Case A: single gate result dict
    gate_id = str(qa_payload.get("gate") or "").strip().upper()
    if gate_id and "gates" not in qa_payload:
        status = str(qa_payload.get("status") or "").strip().upper()
        issues = [i for i in (qa_payload.get("issues") or []) if isinstance(i, dict)]
        codes = {str(i.get("code") or "").strip().upper() for i in issues}
        if gate_id == "GATE_1_SCRIPT":
            has_dom = "SINGLE_CLIP_DOMINANCE" in codes
            has_drag = "OPENING_DRAG_SILENCE" in codes
            has_script_blocker = (
                status == "BLOCK"
                and any(
                    i.get("severity") == "BLOCK" and str(i.get("code") or "").upper() != "SINGLE_CLIP_DOMINANCE"
                    for i in issues
                )
            )
            if status == "BLOCK" or has_dom or has_drag:
                return {
                    "stage": "pre_tts",
                    "action": "rebuild_plan_or_script",
                    "tighten_clip_cap": bool(has_dom),
                    "disable_golden_moments": bool(has_drag),
                    "rewrite_script": bool(has_script_blocker or has_drag),
                    "reason": str(qa_payload.get("summary") or "Phát hiện lỗi bố cục/nhịp mở đầu ở Gate 1"),
                }
            return None
        if gate_id == "GATE_2_VOICE":
            if status == "BLOCK":
                return {
                    "stage": "voice",
                    "action": "resynth_voice",
                    "tighten_clip_cap": False,
                    "disable_golden_moments": False,
                    "rewrite_script": False,
                    "reason": str(qa_payload.get("summary") or "Gate 2 chặn do lỗi tạo giọng không phải 429 RPD"),
                }
            return None
        return None

    # Case B: full qa_report dict (Gate 4 / Gate 5 post-render)
    gates = qa_payload.get("gates") if isinstance(qa_payload.get("gates"), dict) else {}
    g4 = gates.get("gate_4_media") if isinstance(gates.get("gate_4_media"), dict) else {}
    g5 = gates.get("gate_5_critic") if isinstance(gates.get("gate_5_critic"), dict) else {}
    critic = qa_payload.get("ai_critic") if isinstance(qa_payload.get("ai_critic"), dict) else {}
    issues = [i for i in (qa_payload.get("issues") or []) if isinstance(i, dict)]
    codes = {str(i.get("code") or "").strip().upper() for i in issues}

    g4_block = str(g4.get("status") or "").upper() == "BLOCK"
    g5_block = str(g5.get("status") or "").upper() == "BLOCK"
    critic_used = bool(critic.get("used"))
    critic_score_raw = critic.get("score")
    try:
        critic_score = int(round(float(critic_score_raw))) if critic_score_raw is not None else None
    except (TypeError, ValueError):
        critic_score = None

    actionable = [
        i for i in issues
        if str(i.get("retry_action") or "").strip().lower() in ("rerender_segment", "rewrite_script", "resynth_line")
        and str(i.get("severity") or "").upper() in ("BLOCK", "WARN")
    ]
    low_critic = bool(critic_used and critic_score is not None and critic_score < int(critic_min_score) and actionable)
    if not (g4_block or g5_block or low_critic):
        return None

    has_dom = "SINGLE_CLIP_DOMINANCE" in codes or any(
        "lặp" in str(i.get("message") or "").lower() and str(i.get("code") or "").upper() == "CRITIC_PACING_ISSUE"
        for i in actionable
    )
    has_drag = "OPENING_DRAG_SILENCE" in codes or any(
        ("khúc đầu" in str(i.get("message") or "").lower() or "35s đầu" in str(i.get("message") or "").lower() or "30s đầu" in str(i.get("message") or "").lower())
        and str(i.get("code") or "").upper() == "CRITIC_PACING_ISSUE"
        for i in actionable
    )

    block_actionable = [i for i in actionable if str(i.get("severity") or "").upper() == "BLOCK"]
    pick_pool = block_actionable or actionable
    actions_present = {str(i.get("retry_action") or "").strip().lower() for i in pick_pool}
    if "rewrite_script" in actions_present or has_drag:
        primary_action = "rewrite_script"
    elif "resynth_line" in actions_present:
        primary_action = "resynth_line"
    else:
        primary_action = "rerender_segment"

    reason_src = (
        str(g4.get("summary") or "") if g4_block
        else (str(critic.get("summary") or g5.get("summary") or ""))
    )
    return {
        "stage": "post_render",
        "action": primary_action,
        "tighten_clip_cap": bool(has_dom),
        "disable_golden_moments": bool(has_drag),
        "rewrite_script": primary_action == "rewrite_script",
        "reason": reason_src.strip()[:180] or f"QA post-render cần tự sửa ({primary_action})",
    }


def summarize_qa_report(report: dict[str, Any]) -> dict[str, Any]:
    """Compact QA summary stored inside `render_history.json` & API output listings."""
    issues = report.get("issues") if isinstance(report.get("issues"), list) else []
    cs = report.get("contact_sheet") if isinstance(report.get("contact_sheet"), dict) else {}
    g5 = (report.get("gates") or {}).get("gate_5_critic") if isinstance(report.get("gates"), dict) else {}
    g5 = g5 if isinstance(g5, dict) else {}
    first_issue = next((x for x in issues if isinstance(x, dict) and x.get("severity") in ("BLOCK", "WARN")), None)
    return {
        "schema_version": str(report.get("schema_version") or QA_SCHEMA_VERSION),
        "rubric_version": str(report.get("rubric_version") or QA_RUBRIC_VERSION),
        "input_hash": str(report.get("input_hash") or ""),
        "overall_status": str(report.get("overall_status") or "PASS"),
        "blocked_gate": report.get("blocked_gate"),
        "blocked_status": report.get("blocked_status"),
        "overall_score": int((report.get("scores") or {}).get("overall") or 0),
        "block_count": sum(1 for x in issues if isinstance(x, dict) and x.get("severity") == "BLOCK"),
        "warn_count": sum(1 for x in issues if isinstance(x, dict) and x.get("severity") == "WARN"),
        "issue_count": len(issues),
        "mode": str(report.get("mode") or "multimodal"),
        "rpd_exhausted": bool(report.get("rpd_exhausted")),
        "contact_sheet_rel_path": cs.get("rel_path") or "",
        "critic_status": str(g5.get("status") or "SKIP"),
        "critic_score": int(g5.get("score") or 0),
        "critic_summary": str(g5.get("summary") or "").strip()[:180],
        "top_issue": str((first_issue or {}).get("message") or "").strip()[:160],
        "generated_at": str(report.get("generated_at") or ""),
    }


def run_full_video_qa(
    *,
    video_path: Path | None,
    project_root: Path | None = None,
    project_id: str = "",
    render_meta: dict[str, Any] | None = None,
    chapter_script: dict[str, Any] | None = None,
    script_text: str = "",
    banned_words: list[str] | None = None,
    voice_telemetry: dict[str, Any] | None = None,
    privacy_telemetry: dict[str, Any] | list[dict[str, Any]] | None = None,
    local_only: bool = False,
    run_critic: bool = True,
    ai_caller: Callable[..., dict[str, Any]] | None = None,
    grid: str = "4x3",
    force: bool = False,
    plan_pacing: dict[str, Any] | None = None,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> dict[str, Any]:
    """Run all 5 Stage-Gates + masked contact sheet + cacheable `qa_report.json`."""
    vp = Path(video_path) if video_path is not None else None
    meta = render_meta if isinstance(render_meta, dict) else {}
    video_name = vp.name if vp is not None else str(meta.get("video_name") or "pipeline_stage")
    eff_plan_pacing = (
        plan_pacing
        if isinstance(plan_pacing, dict) and plan_pacing
        else (meta.get("plan_pacing") if isinstance(meta.get("plan_pacing"), dict) else None)
    )

    # Resolve defaults from render_meta if caller didn't pass explicit telemetry
    eff_mute = bool(meta.get("mute_voice"))
    eff_voice_tel = voice_telemetry
    if eff_voice_tel is None and isinstance(meta, dict):
        cov = meta.get("narration_coverage")
        ve_cnts = meta.get("voice_engine_counts")
        if isinstance(cov, dict) or isinstance(ve_cnts, dict):
            eff_voice_tel = {
                "narration_coverage": cov if isinstance(cov, dict) else {},
                "voice_engine_counts": ve_cnts if isinstance(ve_cnts, dict) else ((cov or {}).get("voice_engine_counts") if isinstance(cov, dict) else {}),
                "fallback_counts": (cov or {}).get("fallback_counts") if isinstance(cov, dict) else {},
                "line_records": (cov or {}).get("line_records") if isinstance(cov, dict) else [],
            }
    eff_priv_tel = privacy_telemetry if privacy_telemetry is not None else meta.get("privacy_telemetry")
    eff_spk_voices: dict[str, str] = {}
    if meta.get("voice_preset") and meta.get("voice_preset") != "muted":
        eff_spk_voices["A"] = str(meta["voice_preset"])
    if meta.get("secondary_voice_preset"):
        eff_spk_voices["B"] = str(meta["secondary_voice_preset"])
    for g_idx, g_row in enumerate((meta.get("dialogue_guests") or [])[:2]):
        if isinstance(g_row, dict) and g_row.get("voice_preset"):
            eff_spk_voices["CD"[g_idx]] = str(g_row["voice_preset"])

    input_hash = compute_qa_input_hash(
        vp,
        rubric_version=QA_RUBRIC_VERSION,
        local_only=bool(local_only),
        run_critic=bool(run_critic and ai_caller is not None),
        grid=grid,
        metadata=meta,
        script_data=chapter_script,
        voice_telemetry=eff_voice_tel,
        privacy_telemetry=eff_priv_tel,
    )

    report_path: Path | None = None
    if project_root is not None:
        report_path = qa_report_path_for(project_root, video_name)
        if not force:
            cached = load_cached_qa_report(report_path, input_hash, QA_RUBRIC_VERSION)
            if cached is not None:
                return {**cached, "cache_hit": True}

    eff_tts_engines: dict[str, str] = {}
    for spk_k, vp_val in eff_spk_voices.items():
        vp_low = str(vp_val or "").strip().lower()
        if vp_low.startswith("vietvoice_"):
            eff_tts_engines[spk_k] = "vietvoice_tts"
        elif vp_low.startswith("gemini_"):
            eff_tts_engines[spk_k] = "gemini_tts"
        elif vp_low.startswith("vieneu_"):
            eff_tts_engines[spk_k] = "vieneu_preset"
        elif vp_low.startswith("edge_"):
            eff_tts_engines[spk_k] = "edge_tts"
        elif vp_low.startswith("f5_") or vp_low.startswith("voice_"):
            eff_tts_engines[spk_k] = "f5_tts"

    g1 = evaluate_gate1_script(
        chapter_script,
        script_text=script_text or str(meta.get("script_text") or ""),
        banned_words=banned_words,
        dual_voice_mode=str(meta.get("dual_voice_mode") or ""),
        secondary_voice_preset=str(meta.get("secondary_voice_preset") or ""),
        tts_engines=eff_tts_engines,
        target_duration_sec=float(meta.get("target_duration_sec") or 0.0),
        mute_voice=eff_mute or (chapter_script is None and not (script_text or meta.get("script_text"))),
        plan_pacing=eff_plan_pacing,
    )
    g2 = evaluate_gate2_voice(
        eff_voice_tel,
        mute_voice=eff_mute or (eff_voice_tel is None),
        speaker_voices=eff_spk_voices,
    )
    g3 = evaluate_gate3_privacy(
        eff_priv_tel,
        face_blur_enabled=bool(meta.get("face_blur_enabled")),
        face_blur_style=str(meta.get("face_blur_style") or ""),
        draft_skip_privacy=bool(meta.get("draft_skip_privacy")),
        is_draft=bool(meta.get("is_super_draft") or meta.get("is_smoke_test") or meta.get("is_selective_draft")),
    )
    eff_srt_path: Path | None = None
    if not eff_mute and project_root is not None:
        _cand_srt = Path(project_root) / "04_workspace" / "longform_voice.srt"
        if _cand_srt.is_file():
            eff_srt_path = _cand_srt
    eff_ae_events = meta.get("ae_overlay_events") if isinstance(meta.get("ae_overlay_events"), list) else []
    g4 = evaluate_gate4_media(
        vp,
        av_audit=meta.get("av_audit") if isinstance(meta.get("av_audit"), dict) else None,
        audio_mix=meta.get("audio_mix") if isinstance(meta.get("audio_mix"), dict) else None,
        cut_review=meta.get("cut_review") if isinstance(meta.get("cut_review"), dict) else None,
        mute_voice=eff_mute,
        expected_duration_sec=float(meta.get("target_duration_sec") or 0.0),
        srt_path=eff_srt_path,
        ae_overlay_events=eff_ae_events,
        aspect_ratio=str(meta.get("aspect_ratio") or ""),
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )

    pre_issues = [*g1["issues"], *g2["issues"], *g3["issues"], *g4["issues"]]
    focus_ts = [float(i["timestamp_sec"]) for i in pre_issues if i.get("timestamp_sec") is not None]
    # Ensure Contact Sheet directly samples key AE effect timestamps so MiHu Agent sees them
    _ae_prio = {"spotlight": 0, "mag_cover": 1, "dual_collage": 2, "typo": 3, "film_freeze": 4, "popout": 5}
    _ae_focus = sorted(
        [ev for ev in eff_ae_events if isinstance(ev, dict) and ev.get("mid_sec") is not None],
        key=lambda e: (_ae_prio.get(str(e.get("kind") or ""), 9), float(e.get("mid_sec") or 0.0)),
    )
    for _af in _ae_focus[:3]:
        _mt = float(_af["mid_sec"])
        if not any(abs(_mt - ft) < 3.0 for ft in focus_ts):
            focus_ts.append(_mt)

    contact_sheet_info: dict[str, Any] | None = None
    if vp is not None and vp.is_file() and project_root is not None:
        cs_out = contact_sheet_path_for(project_root, video_name)
        eff_grid = grid if grid in ("3x3", "4x3") else ("3x3" if float(g4["metrics"].get("duration_sec") or 0.0) < 25.0 else "4x3")
        contact_sheet_info = build_contact_sheet(
            vp,
            cs_out,
            grid=eff_grid,
            focus_timestamps_sec=focus_ts,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
        )
        if contact_sheet_info is not None:
            try:
                contact_sheet_info["rel_path"] = cs_out.relative_to(Path(project_root)).as_posix()
            except Exception:
                contact_sheet_info["rel_path"] = f"04_workspace/_qa_reports/{cs_out.name}"

    script_excerpt = script_text or str(meta.get("script_text") or "")
    if not script_excerpt and isinstance(chapter_script, dict):
        script_excerpt = " ".join(
            str(b.get("text") or "").strip()
            for ch in (chapter_script.get("chapters") or [])
            if isinstance(ch, dict)
            for b in (ch.get("narration_blocks") or [])
            if isinstance(b, dict)
        )

    qa_ctx = {
        "video_name": video_name,
        "content_vibe": str(meta.get("content_vibe") or ""),
        "aspect_ratio": str(meta.get("aspect_ratio") or ""),
        "duration_sec": g4["metrics"].get("duration_sec") or meta.get("duration_sec") or 0,
        "gates_summary": {
            "gate_1_script": {"status": g1["status"], "summary": g1["summary"]},
            "gate_2_voice": {"status": g2["status"], "summary": g2["summary"]},
            "gate_3_privacy": {"status": g3["status"], "summary": g3["summary"]},
            "gate_4_media": {"status": g4["status"], "summary": g4["summary"]},
        },
        "existing_issues": pre_issues,
        "plan_pacing": eff_plan_pacing or {},
        "ae_overlay_events": eff_ae_events[:18],
        "script_excerpt": script_excerpt,
    }
    g5, critic_payload = evaluate_gate5_critic(
        qa_ctx,
        contact_sheet_info=contact_sheet_info,
        local_only=bool(local_only),
        ai_caller=ai_caller,
        run_critic=bool(run_critic),
    )

    all_gates = [g1, g2, g3, g4, g5]
    all_issues = [*pre_issues, *g5["issues"]]

    blocked_gate: str | None = None
    for g in all_gates:
        if g["status"] == "BLOCK":
            blocked_gate = g["gate"]
            break

    if blocked_gate:
        overall_status = "BLOCK"
    elif any(g["status"] == "WARN" for g in all_gates):
        overall_status = "WARN"
    else:
        overall_status = "PASS"

    active_scores = [int(g["score"]) for g in all_gates if g["status"] != "SKIP"]
    overall_score = int(round(sum(active_scores) / max(1, len(active_scores)))) if active_scores else 100
    if overall_status == "BLOCK":
        overall_score = min(overall_score, 59)

    rpd_hit = bool(
        (g2.get("metrics") or {}).get("rpd_exhausted")
        or (g5.get("metrics") or {}).get("rpd_exhausted")
        or any((i.get("details") or {}).get("rpd_exhausted") for i in all_issues)
    )

    report: dict[str, Any] = {
        "schema_version": QA_SCHEMA_VERSION,
        "rubric_version": QA_RUBRIC_VERSION,
        "input_hash": input_hash,
        "cache_hit": False,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project_id": str(project_id or ""),
        "video_name": video_name,
        "video_path": str(vp) if vp is not None else "",
        "mode": "local_only" if local_only else "multimodal",
        "overall_status": overall_status,
        "blocked_gate": blocked_gate,
        "blocked_status": GATE_BLOCKED_STATUS.get(blocked_gate) if blocked_gate else None,
        "rpd_exhausted": rpd_hit,
        "scores": {
            "script": g1["score"],
            "voice": g2["score"],
            "privacy": g3["score"],
            "media": g4["score"],
            "critic": g5["score"],
            "overall": overall_score,
        },
        "gates": {
            "gate_1_script": g1,
            "gate_2_voice": g2,
            "gate_3_privacy": g3,
            "gate_4_media": g4,
            "gate_5_critic": g5,
        },
        "issues": all_issues,
        "contact_sheet": contact_sheet_info,
        "ai_critic": critic_payload,
    }

    if report_path is not None:
        save_qa_report(report_path, report)
        report["report_path"] = str(report_path)
    return report


def _cli_main() -> int:
    parser = argparse.ArgumentParser(description="TikTok OpenReel AI — Automated 5-Gate Video QA")
    parser.add_argument("--video", required=True, help="Path to rendered (already masked) MP4 video")
    parser.add_argument("--project-root", default="", help="Optional project root directory for saving qa_report.json")
    parser.add_argument("--grid", choices=("3x3", "4x3"), default="4x3", help="Contact sheet grid")
    parser.add_argument("--local-only", action="store_true", help="Do not send contact sheet images to AI")
    parser.add_argument("--no-critic", action="store_true", help="Skip Gate 5 AI Critic")
    parser.add_argument("--force", action="store_true", help="Bypass QA cache")
    args = parser.parse_args()

    vp = Path(args.video).resolve()
    proj_root = Path(args.project_root).resolve() if args.project_root else vp.parent.parent
    report = run_full_video_qa(
        video_path=vp,
        project_root=proj_root,
        local_only=args.local_only,
        run_critic=not args.no_critic,
        grid=args.grid,
        force=args.force,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("overall_status") != "BLOCK" else 2


if __name__ == "__main__":
    raise SystemExit(_cli_main())
