"""Inspect source audio and keep clip-local decisions separate from the media."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

import numpy as np


RATE = 8000
SCAN_LIMIT = 600


def _record_path(workspace: Path, source: Path) -> Path:
    stat = source.stat()
    identity = (stat.st_dev, stat.st_ino or str(source.resolve()), stat.st_size, stat.st_mtime_ns)
    key = hashlib.sha256(repr(identity).encode()).hexdigest()[:24]
    return workspace / "_source_audio" / f"{key}.json"


def read_source_audio(workspace: Path, source: Path) -> dict:
    try:
        data = json.loads(_record_path(workspace, source).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("version") == 1 else {}
    except (OSError, ValueError):
        return {}


def write_source_audio(workspace: Path, source: Path, report: dict) -> dict:
    path = _record_path(workspace, source)
    path.parent.mkdir(parents=True, exist_ok=True)
    updated = {**report, "version": 1}
    temp = path.with_name(f".{path.stem}-{uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return updated


def clip_rules(root: Path) -> dict:
    path = root / "04_workspace" / "clip_audio_rules.json"
    if not path.exists():
        return {}
    rules = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(rules, dict):
        raise ValueError("Không đọc được thiết lập âm thanh từng clip.")
    return rules


def save_clip_rules(root, rules):
    path = root / "04_workspace" / "clip_audio_rules.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(rules, ensure_ascii=False), encoding="utf8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def rule_for(rules, source):
    return rules.get(rule_id(source), {}) if rules else {}


def rule_id(source):
    return _record_path(Path(), source).stem


def rule_digest(rules):
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest() if rules else ""


def merge_ranges(ranges) -> list[list[float]]:
    """Sort and merge overlapping [start, end] ranges."""
    clean = sorted(
        ([round(float(a), 2), round(float(b), 2)] for a, b in (ranges or []) if float(b) > float(a)),
        key=lambda r: (r[0], r[1]),
    )
    out: list[list[float]] = []
    for a, b in clean:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def filter_intel(entry, rule):
    """Never edit the shared Whisper cache. Discard whole phrases straddling a cut."""
    if not rule or not entry:
        return entry
    ranges = list(rule.get("ranges", []) or []) + list(rule.get("skip_ranges", []) or [])
    private = rule.get("mode") == "off" or not rule.get("allow_ai", True)
    if not private and not ranges:
        return entry
    result = dict(entry)
    def allowed(a, b):
        return not private and a is not None and b is not None and not any(
            float(a) < end and float(b) > start for start, end in ranges)
    phrases = [s for s in entry.get("speech_segments", [])
               if allowed(s.get("start", s.get("start_sec")), s.get("end", s.get("end_sec")))]
    result.update(speech_segments=phrases, speech_sec=sum(
        float(s.get("end", s.get("end_sec"))) - float(s.get("start", s.get("start_sec"))) for s in phrases))
    for key in ("foreground_v1", "foreground_v2"):
        if key in entry or private:
            result[key] = [r for r in entry.get(key, []) if allowed(*r[:2])]
    result.pop("audio_profile_v1", None)
    return result


def cache_rule(root, rules, cache_key):
    if not rules and not (root / "_raw_trash").exists():
        return {}
    # Never expose orphaned transcripts after renames or replacements.
    path = (root / "02_video_tho").resolve()
    source = (path / cache_key.split("|")[0]).resolve()
    if source.is_relative_to(path) and source.is_file():
        stat = source.stat()
        if cache_key.endswith(f"|{stat.st_size}|{stat.st_mtime_ns}"):
            return rule_for(rules, source)
    return {"exclude": True}


def required_filters(rule, start, duration):
    filters = ["volume=0.30"] if rule.get("mode") == "lower" else []
    for a, b in rule.get("ranges", []):
        # Guard both packet boundaries, including a shot beginning inside the range.
        lo, hi = max(0, a-start-.1), min(duration, b-start+.1)
        if hi > lo:
            filters.append(f"volume=0:enable='between(t,{lo:.6f},{hi:.6f})'")
    return ",".join(filters)


def classify_audio(samples: np.ndarray, speech: list[tuple[float, float]]) -> list[dict]:
    marks = []
    taper = np.hanning(RATE)
    for second in range(len(samples) // RATE):
        block = samples[second * RATE:(second + 1) * RATE]
        rms = float(np.sqrt(np.mean(block ** 2)))
        if rms < 0.009:
            continue
        power = np.abs(np.fft.rfft(block * taper)) ** 2
        total = float(power[25:].sum()) or 1.0
        tone = max((50, 60), key=lambda hz: power[hz - 1:hz + 2].sum())
        has_speech = any(left < second + 1 and right > second for left, right in speech)
        if np.mean(np.abs(block) >= 0.98) > 0.01:
            reason = "clipping"
        elif power[tone - 1:tone + 2].sum() > total * 0.72:
            reason = "hum"
        elif power[25:105].sum() > total * 0.8 or rms > 0.24:
            reason = "review"
        else:
            continue
        if reason != "hum":
            tone = 0
        if (marks and marks[-1]["end"] == second and marks[-1]["reason"] == reason
                and marks[-1]["speech"] == has_speech and marks[-1]["tone"] == tone):
            marks[-1]["end"] += 1
        else:
            marks.append({"start": second, "end": second + 1, "reason": reason,
                          "speech": has_speech, "tone": tone})
    for mark in marks:
        mark["auto"] = mark["reason"] == "hum" and mark["end"] - mark["start"] >= 3 and not mark["speech"]
    return marks


def scan_source_audio(ffmpeg: str, source: Path, speech: list[tuple[float, float]]) -> dict:
    proc = subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-i", str(source), "-map", "0:a:0", "-t", str(SCAN_LIMIT),
         "-vn", "-ar", str(RATE), "-ac", "1", "-f", "f32le", "pipe:1"],
        capture_output=True, timeout=45,
    )
    if proc.returncode:
        if b"matches no streams" in proc.stderr:
            return {"status": "no_audio", "marks": []}
        raise RuntimeError("Không đọc được rãnh âm thanh của clip thô.")
    samples = np.frombuffer(proc.stdout, dtype="<f4")
    marks = classify_audio(samples, speech)
    status = "review" if any(not mark["auto"] for mark in marks) else "light" if marks else "clear"
    return {"status": status, "marks": marks, "scan_seconds": round(len(samples) / RATE, 2)}


def treatment_windows(report: dict) -> list[dict]:
    windows = []
    for mark in report.get("marks", []):
        action = mark.get("action", "auto")
        if action not in ("keep", "auto") or (action == "auto" and mark.get("auto")):
            windows.append({**mark, "action": action if action != "auto" else "notch"})
    return windows


def load_speech_cache(workspace: Path) -> dict:
    try:
        return json.loads((workspace / "_media_intel_cache.json").read_text(encoding="utf-8")).get("clips", {})
    except (OSError, ValueError):
        return {}


def source_speech(source: Path, cache: dict) -> list[tuple[float, float]]:
    stat = source.stat()
    clip = cache.get(f"{source.name}|{stat.st_size}|{stat.st_mtime_ns}") or {}
    return [(row["start"], row["end"]) for row in clip.get("speech_segments") or []]


def treatment_filters(windows: list[dict], start: float, duration: float) -> str:
    filters = []
    for action in ("lower", "reduce", "notch"):
        tones = (50, 60) if action == "notch" else (None,)
        for tone in tones:
            spans = [
                (max(0.0, mark["start"] - start), min(duration, mark["end"] - start))
                for mark in windows if mark.get("action") == action and (tone is None or mark.get("tone") == tone)
            ]
            when = "+".join(f"between(t,{left:.3f},{right:.3f})" for left, right in spans if right > left)
            if not when:
                continue
            filter_name = {"lower": "volume=0.30:eval=frame",
                           "reduce": "afftdn=nr=6:nf=-40",
                           "notch": f"equalizer=f={tone}:t=q:w=5:g=-9"}[action]
            filters.append(f"{filter_name}:enable='{when}'")
    return ",".join(filters)
