#!/usr/bin/env python3
"""AI Voice Doctor: DSP quality audit, adaptive FFmpeg optimization, and safe backup/restore."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = PROJECT_ROOT / "03_voice_clone" / "voices" / "_orig_backup"
AUDIT_CACHE_PATH = PROJECT_ROOT / "03_voice_clone" / "voice_audit_cache.json"

_STRAY_TAG_RE = re.compile(r"\[[^\]]{1,40}\]")
_MULTI_SPACE_RE = re.compile(r"\s+")
_LUFS_RE = re.compile(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_TPK_RE = re.compile(r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")


def _load_audit_cache() -> dict[str, Any]:
    if not AUDIT_CACHE_PATH.is_file():
        return {}
    try:
        data = json.loads(AUDIT_CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_audit_cache(cache: dict[str, Any]) -> None:
    try:
        AUDIT_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = AUDIT_CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(AUDIT_CACHE_PATH))
    except Exception:
        pass


def _backup_paths(wav_path: Path, txt_path: Path | None = None) -> tuple[Path, Path]:
    stem = wav_path.stem
    if wav_path.name == "giong_mau.wav":
        stem = "_default_giong_mau"
    return BACKUP_DIR / f"{stem}.orig.wav", BACKUP_DIR / f"{stem}.orig.txt"


def has_voice_backup(wav_path: Path) -> bool:
    b_wav, _ = _backup_paths(wav_path)
    return b_wav.is_file() and b_wav.stat().st_size > 1000


def clean_voice_ref_text(text: str) -> str:
    """Normalize Whisper/user reference transcript for crisp F5-TTS / VieNeu-TTS alignment."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    cleaned = _STRAY_TAG_RE.sub(" ", raw)
    cleaned = cleaned.replace("…", "...").replace("“", '"').replace("”", '"').replace("’", "'")
    cleaned = re.sub(r"[*_`~#<>|]+", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([,.;:!?])\1+", r"\1", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip(" \t\r\n-–—")
    if not cleaned:
        return ""
    cleaned = cleaned[0].upper() + cleaned[1:]
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def _measure_ebur128(wav_path: Path, ffmpeg_bin: str = "ffmpeg") -> tuple[float | None, float | None]:
    try:
        res = subprocess.run(
            [
                ffmpeg_bin,
                "-hide_banner",
                "-i",
                str(wav_path),
                "-af",
                "ebur128=peak=true",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        blob = (res.stderr or "") + "\n" + (res.stdout or "")
        lufs_m = _LUFS_RE.findall(blob)
        tpk_m = _TPK_RE.findall(blob)
        lufs = float(lufs_m[-1]) if lufs_m else None
        tpk = float(tpk_m[-1]) if tpk_m else None
        if lufs is not None and not math.isfinite(lufs):
            lufs = None
        if tpk is not None and not math.isfinite(tpk):
            tpk = None
        return lufs, tpk
    except Exception:
        return None, None


def _read_mono_float32(wav_path: Path) -> tuple[np.ndarray, int]:
    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)
    audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    return audio.astype(np.float32, copy=False), int(sr)


def _db(val: float, floor: float = -80.0) -> float:
    return max(floor, 20.0 * math.log10(max(val, 1e-8)))


def _find_best_window(audio: np.ndarray, sr: int, win_sec: float = 9.5) -> tuple[float, float]:
    """Scan 0.5s steps for the cleanest, highest-speech-density continuous window."""
    dur = len(audio) / float(max(1, sr))
    if dur <= win_sec + 0.5:
        return 0.0, dur
    hop = max(1, int(0.5 * sr))
    win_n = int(win_sec * sr)
    frame_n = max(1, int(0.05 * sr))
    best_st = 0.0
    best_score = -1e9
    for st in range(0, max(1, len(audio) - win_n + 1), hop):
        seg = audio[st : st + win_n]
        n_fr = len(seg) // frame_n
        if n_fr < 4:
            continue
        frames = seg[: n_fr * frame_n].reshape(n_fr, frame_n)
        rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
        rms_db = 20.0 * np.log10(np.maximum(rms, 1e-8))
        noise_db = float(np.percentile(rms_db, 15))
        speech_db = float(np.percentile(rms_db, 75))
        active_ratio = float(np.mean(rms_db > max(-42.0, noise_db + 8.0)))
        clip_pen = float(np.mean(np.abs(seg) > 0.98)) * 40.0
        # Reward clear speech-to-noise ratio and lively density (65–90%), avoid silence & clipping
        score = (speech_db - noise_db) + (active_ratio * 12.0) - clip_pen
        if score > best_score:
            best_score = score
            best_st = st / float(sr)
    return round(best_st, 2), round(min(dur, best_st + win_sec), 2)


def audit_voice_sample(
    wav_path: Path,
    txt_path: Path | None = None,
    *,
    ffmpeg_bin: str = "ffmpeg",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Run local DSP audit on a voice reference WAV + transcript, returning 0–100 score & recipe."""
    wav_p = Path(wav_path)
    if not wav_p.is_file():
        return {
            "score": 0,
            "grade": "D",
            "duration_sec": 0.0,
            "lufs": -70.0,
            "peak_db": -80.0,
            "noise_floor_db": -80.0,
            "snr_db": 0.0,
            "silence_ratio": 1.0,
            "leading_silence_sec": 0.0,
            "trailing_silence_sec": 0.0,
            "word_count": 0,
            "wps": 0.0,
            "issues": ["Không tìm thấy tệp âm thanh."],
            "recommendations": ["Tải lên hoặc thu âm lại giọng mẫu."],
            "has_backup": False,
            "recipe": {},
        }

    w_stat = wav_p.stat()
    t_path = Path(txt_path) if txt_path else wav_p.with_suffix(".txt")
    t_mtime = t_path.stat().st_mtime_ns if t_path.is_file() else 0
    cache_key = f"{wav_p.resolve().as_posix()}"
    sig = f"{w_stat.st_mtime_ns}:{w_stat.st_size}:{t_mtime}"
    cache = _load_audit_cache()
    if not force_refresh:
        hit = cache.get(cache_key)
        if isinstance(hit, dict) and hit.get("sig") == sig and isinstance(hit.get("audit"), dict):
            res = dict(hit["audit"])
            res["has_backup"] = has_voice_backup(wav_p)
            return res

    audio, sr = _read_mono_float32(wav_p)
    duration_sec = round(len(audio) / float(max(1, sr)), 2)
    peak_lin = float(np.max(np.abs(audio))) if audio.size else 0.0
    peak_db = round(_db(peak_lin), 2)

    frame_n = max(1, int(0.05 * sr))
    n_fr = max(1, len(audio) // frame_n)
    if len(audio) >= frame_n:
        frames = audio[: n_fr * frame_n].reshape(n_fr, frame_n)
        frame_rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
        frame_db = 20.0 * np.log10(np.maximum(frame_rms, 1e-8))
    else:
        frame_db = np.array([_db(float(np.sqrt(np.mean(audio * audio) + 1e-12)))], dtype=np.float32)

    noise_floor_db = round(float(np.percentile(frame_db, 15)), 2)
    active_mask = frame_db > -45.0
    silence_ratio = round(float(np.mean(~active_mask)), 3)
    if np.any(active_mask):
        active_rms_db = round(float(np.percentile(frame_db[active_mask], 65)), 2)
        first_idx = int(np.argmax(active_mask))
        last_idx = int(len(active_mask) - 1 - np.argmax(active_mask[::-1]))
        leading_silence_sec = round(first_idx * 0.05, 2)
        trailing_silence_sec = round((len(active_mask) - 1 - last_idx) * 0.05, 2)
    else:
        active_rms_db = -70.0
        leading_silence_sec = duration_sec
        trailing_silence_sec = 0.0
    # When a clip is tightly trimmed continuous speech (very few quiet frames),
    # the 15th percentile hits speech itself rather than noise floor.
    quiet_frames = frame_db[frame_db < (active_rms_db - 12.0)]
    if quiet_frames.size >= 3:
        noise_floor_db = round(float(np.percentile(quiet_frames, 40)), 2)
        snr_db = round(max(0.0, active_rms_db - noise_floor_db), 2)
    elif silence_ratio < 0.06 and active_rms_db > -30.0:
        # Tightly trimmed active speech with no measurable quiet gaps
        snr_db = 32.0
    else:
        snr_db = round(max(0.0, active_rms_db - noise_floor_db), 2)

    ebur_lufs, ebur_tpk = _measure_ebur128(wav_p, ffmpeg_bin=ffmpeg_bin)
    lufs = round(ebur_lufs if ebur_lufs is not None else (active_rms_db - 1.5), 2)
    if ebur_tpk is not None:
        peak_db = round(max(peak_db, ebur_tpk), 2)

    ref_text = ""
    if t_path.is_file():
        try:
            ref_text = t_path.read_text(encoding="utf-8-sig").strip()
        except Exception:
            ref_text = ""
    word_count = len(ref_text.split()) if ref_text else 0
    active_dur = max(0.5, duration_sec * (1.0 - silence_ratio))
    wps = round(word_count / active_dur, 2) if word_count > 0 else 0.0

    score = 100
    issues: list[str] = []
    recs: list[str] = []

    if duration_sec < 4.0:
        score -= 18
        issues.append(f"Mẫu hơi ngắn ({duration_sec:.1f}s)")
        recs.append("Nên thu 6–10s để AI bắt trọn chất giọng.")
    elif duration_sec > 13.0:
        score -= 14
        issues.append(f"Mẫu dài ({duration_sec:.1f}s > 13s)")
        recs.append("Tự cắt chọn đoạn 9.5s sạch nhất, tròn câu nhất.")

    if lufs < -20.0:
        score -= 14
        issues.append(f"Âm lượng nhỏ ({lufs:.1f} LUFS)")
        recs.append("Nâng & chuẩn hóa về -14 LUFS cho dày giọng.")
    elif lufs > -10.0:
        score -= 12
        issues.append(f"Âm lượng gắt ({lufs:.1f} LUFS)")
        recs.append("Hạ chuẩn về -14 LUFS tránh méo tiếng.")

    if peak_db > -0.5:
        score -= 12
        issues.append(f"Nguy cơ rè/clip (peak {peak_db:.1f} dBFS)")
        recs.append("Áp limiter -1.0 dBFS giữ âm sạch.")

    if snr_db < 18.0:
        score -= 18
        issues.append(f"Ồn nền cao (SNR {snr_db:.1f} dB)")
        recs.append("Bật highpass + khử nhiễu nhẹ (afftdn).")
    elif snr_db < 24.0:
        score -= 8
        issues.append(f"Hơi có tạp âm nền (SNR {snr_db:.1f} dB)")
        recs.append("Khử nhiễu nền nhẹ không gây tiếng robot.")

    if leading_silence_sec > 0.45 or trailing_silence_sec > 0.45:
        score -= 8
        issues.append(f"Thừa khoảng lặng đầu/đuôi ({leading_silence_sec:.1f}s/{trailing_silence_sec:.1f}s)")
        recs.append("Cắt gọn lặng đầu/đuôi tự động.")
    if silence_ratio > 0.35:
        score -= 10
        issues.append(f"Ngắt nghỉ nhiều ({int(silence_ratio * 100)}%)")
        recs.append("Nên chọn đoạn nói liền mạch hơn.")

    if word_count < 5:
        score -= 15
        issues.append("Thiếu hoặc quá ít nội dung ref_text")
        recs.append("Bóc băng lại & chuẩn hóa dấu câu cho khớp 100%.")
    elif ref_text != clean_voice_ref_text(ref_text):
        score -= 4
        issues.append("Ref text chưa sạch dấu câu")
        recs.append("Chuẩn hóa lại dấu câu, bỏ ký tự lạ.")

    score = max(0, min(100, int(round(score))))
    grade = "A" if score >= 88 else ("B" if score >= 74 else ("C" if score >= 58 else "D"))
    need_denoise = (snr_db < 24.0) or (noise_floor_db > -44.0)
    trim_thr_db = max(-48, min(-34, int(round(noise_floor_db + 7.0))))
    best_win = _find_best_window(audio, sr, 9.5) if duration_sec > 13.0 else (0.0, duration_sec)

    result: dict[str, Any] = {
        "score": score,
        "grade": grade,
        "duration_sec": duration_sec,
        "sample_rate": sr,
        "rms_db": active_rms_db,
        "lufs": lufs,
        "peak_db": peak_db,
        "noise_floor_db": noise_floor_db,
        "snr_db": snr_db,
        "silence_ratio": silence_ratio,
        "leading_silence_sec": leading_silence_sec,
        "trailing_silence_sec": trailing_silence_sec,
        "ref_text": ref_text,
        "word_count": word_count,
        "wps": wps,
        "issues": issues,
        "recommendations": recs,
        "has_backup": has_voice_backup(wav_p),
        "recipe": {
            "denoise": need_denoise,
            "trim_threshold_db": trim_thr_db,
            "target_lufs": -14.0,
            "crop_window": list(best_win) if duration_sec > 13.0 else None,
        },
    }

    cache[cache_key] = {"sig": sig, "audit": result}
    _save_audit_cache(cache)
    return result


def optimize_voice_sample(
    wav_path: Path,
    txt_path: Path | None = None,
    *,
    ffmpeg_bin: str = "ffmpeg",
    transcribe_fn: Callable[[Path], str | None] | None = None,
) -> dict[str, Any]:
    """Safely back up original voice sample, apply adaptive DSP mastering, and clean ref_text."""
    wav_p = Path(wav_path)
    if not wav_p.is_file():
        raise FileNotFoundError(f"Không tìm thấy giọng mẫu: {wav_p}")
    t_path = Path(txt_path) if txt_path else wav_p.with_suffix(".txt")

    before = audit_voice_sample(wav_p, t_path, ffmpeg_bin=ffmpeg_bin, force_refresh=True)
    b_wav, b_txt = _backup_paths(wav_p, t_path)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not b_wav.is_file():
        shutil.copy2(wav_p, b_wav)
    if t_path.is_file() and not b_txt.is_file():
        shutil.copy2(t_path, b_txt)

    recipe = before.get("recipe") or {}
    applied_steps: list[str] = []
    af_parts = ["highpass=f=85"]
    applied_steps.append("highpass 85Hz")

    if recipe.get("denoise"):
        af_parts.append("afftdn=nf=-25:tn=1")
        applied_steps.append("khử nhiễu nền nhẹ")

    thr_db = int(recipe.get("trim_threshold_db") or -42)
    af_parts.append(
        f"silenceremove=start_periods=1:start_silence=0.06:start_threshold={thr_db}dB,"
        f"areverse,silenceremove=start_periods=1:start_silence=0.08:start_threshold={thr_db}dB,areverse"
    )
    applied_steps.append(f"cắt lặng đầu/đuôi ({thr_db}dB)")

    af_parts.append("loudnorm=I=-14:TP=-1.5:LRA=7,alimiter=limit=0.84:attack=5:release=50:level=false")
    applied_steps.append("mastering -14 LUFS / -1.5dB limiter")

    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    crop_win = recipe.get("crop_window")
    trimmed_large = False
    if isinstance(crop_win, list) and len(crop_win) == 2 and float(crop_win[1]) > float(crop_win[0]) + 4.0:
        st_w = max(0.0, float(crop_win[0]))
        dur_w = float(crop_win[1]) - st_w
        cmd.extend(["-ss", f"{st_w:.2f}", "-t", f"{dur_w:.2f}"])
        applied_steps.append(f"chọn cửa sổ sạch {st_w:.1f}s–{float(crop_win[1]):.1f}s")
        trimmed_large = True

    tmp_wav = wav_p.with_name(f".{wav_p.stem}.opt.wav")
    cmd.extend([
        "-i", str(wav_p),
        "-vn",
        "-af", ",".join(af_parts),
        "-acodec", "pcm_s16le",
        "-ar", "24000",
        "-ac", "1",
        str(tmp_wav),
    ])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if res.returncode != 0 or not tmp_wav.is_file() or tmp_wav.stat().st_size < 4000:
            raise RuntimeError(f"FFmpeg tối ưu giọng thất bại: {(res.stderr or '').strip()[:200]}")
        # Sanity check duration >= 1.5s before replacing
        opt_audio, opt_sr = _read_mono_float32(tmp_wav)
        opt_dur = len(opt_audio) / float(max(1, opt_sr))
        if opt_dur < 1.5:
            # Retry without silence trim so short voices stay intact
            safe_af = [p for p in af_parts if "silenceremove" not in p]
            cmd_safe = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav_p), "-vn",
                        "-af", ",".join(safe_af), "-acodec", "pcm_s16le", "-ar", "24000", "-ac", "1", str(tmp_wav)]
            res2 = subprocess.run(cmd_safe, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            if res2.returncode != 0 or not tmp_wav.is_file() or tmp_wav.stat().st_size < 4000:
                raise RuntimeError("Không thể tối ưu file giọng quá ngắn.")
            applied_steps = [s for s in applied_steps if "cắt lặng" not in s]
        os.replace(str(tmp_wav), str(wav_p))
    finally:
        if tmp_wav.exists():
            try:
                tmp_wav.unlink()
            except Exception:
                pass

    orig_txt = before.get("ref_text") or ""
    next_txt = orig_txt
    after_dur_guess = round(float(sf.info(str(wav_p)).duration), 2)
    if (trimmed_large or abs(after_dur_guess - float(before.get("duration_sec") or 0.0)) > 1.5 or not orig_txt) and callable(transcribe_fn):
        try:
            tr = transcribe_fn(wav_p)
            if tr and str(tr).strip():
                next_txt = str(tr).strip()
                applied_steps.append("bóc băng lại Whisper")
        except Exception:
            pass

    clean_txt = clean_voice_ref_text(next_txt)
    if clean_txt != orig_txt and clean_txt:
        t_path.write_text(clean_txt + "\n", encoding="utf-8")
        applied_steps.append("chuẩn hóa ref_text")
    elif not t_path.is_file() and clean_txt:
        t_path.write_text(clean_txt + "\n", encoding="utf-8")

    after = audit_voice_sample(wav_p, t_path, ffmpeg_bin=ffmpeg_bin, force_refresh=True)
    return {
        "ok": True,
        "before": before,
        "after": after,
        "applied_steps": applied_steps,
        "ref_text": clean_txt,
        "score_delta": int(after["score"]) - int(before["score"]),
    }


def restore_voice_sample(
    wav_path: Path,
    txt_path: Path | None = None,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> dict[str, Any]:
    """Restore original voice sample & ref_text from backup."""
    wav_p = Path(wav_path)
    t_path = Path(txt_path) if txt_path else wav_p.with_suffix(".txt")
    b_wav, b_txt = _backup_paths(wav_p, t_path)
    if not b_wav.is_file():
        raise FileNotFoundError("Không tìm thấy bản sao lưu gốc cho giọng mẫu này.")
    shutil.copy2(b_wav, wav_p)
    if b_txt.is_file():
        shutil.copy2(b_txt, t_path)
    audit = audit_voice_sample(wav_p, t_path, ffmpeg_bin=ffmpeg_bin, force_refresh=True)
    return {"ok": True, "audit": audit, "ref_text": audit.get("ref_text") or ""}
