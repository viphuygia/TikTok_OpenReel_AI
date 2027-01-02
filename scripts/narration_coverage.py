from __future__ import annotations

import math
import re
from typing import Any

Window = tuple[float, float]
DENSE_TARGET = 0.75
DENSE_GAP_SECONDS = 6.0
MIN_FILL_SECONDS = 1.5


def _merge(windows: list[Window], start: float, end: float) -> list[Window]:
    result: list[Window] = []
    for left, right in sorted(windows):
        left, right = max(start, left), min(end, right)
        if left >= right:
            continue
        if result and result[-1][1] >= left:
            result[-1] = result[-1][0], max(result[-1][1], right)
        else:
            result.append((left, right))
    return result


def detect_foreground_audio(samples):
    """16 kHz mono. Keep VAD speech and sustained, moving tonal peaks (e.g. singing)."""
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    speech = get_speech_timestamps(samples, VadOptions(
        threshold=.55, min_speech_duration_ms=350, min_silence_duration_ms=350, speech_pad_ms=100))
    windows = []
    for row in speech:
        left, right = row["start"], row["end"]
        chunk = samples[left:right]
        # Quiet background voices can duck under commentary. Recognized dialogue
        # is independently protected by the transcript, even at a low level.
        rms = float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0
        kind = "distant" if rms < .006 and right-left < 32000 else "voice"
        windows.append([left/16000, right/16000, kind])
    # Require both melodic movement and sustained energy. A steady motor tone is insufficient.
    melodic = []
    for offset in range(0, len(samples)-47999, 64000):
        chunk = samples[offset:offset+64000]
        frames = chunk[:len(chunk)//1600*1600].reshape(-1,1600)
        power = abs(np.fft.rfft(frames * np.hanning(1600)))[:,18:150] ** 2
        peaks = power.max(axis=1)
        notes = power.argmax(axis=1)[(peaks > 80) & (peaks > .18 * power.sum(axis=1))]
        if len(notes) >= len(frames)*.28 and len(np.unique(notes//3)) >= 4:
            melodic.append((offset/16000, (offset+len(chunk))/16000))
    for left, right in _merge(melodic, 0, len(samples)/16000):
        speech_time = sum(max(0, min(b,right)-max(a,left)) for a,b,_ in windows)
        if right-left >= 8 and speech_time < .25*(right-left):
            windows.append([left, right, "melody"])
    return windows


def foreground_phrases(entry):
    """Whisper can assign a short phrase to a long stretch including background sound."""
    phrases = entry.get("speech_segments") or []
    if "foreground_v2" not in entry and "foreground_v1" not in entry:
        return phrases
    voice = [(a,b) for a,b,kind in entry.get("foreground_v2", entry.get("foreground_v1", [])) if kind in ("voice", "distant")]
    refined = []
    for phrase in phrases:
        start, end = phrase["start"], phrase["end"]
        if end-start <= 4 or not voice:
            refined.append(phrase)
            continue
        overlaps = [(max(a,start),min(b,end)) for a,b in voice if min(b,end)-max(a,start) > .3]
        # A single VAD hit may catch only the last word of a quiet conversation.
        if not overlaps or (len(overlaps) == 1 and overlaps[0][0] > start + .7*(end-start)):
            refined.append(phrase)
        else:
            for i, (a,b) in enumerate(overlaps):
                refined.append({**phrase, "start": a, "end": b, "text": phrase.get("text", "") if not i else ""})
    return refined


def auto_duck_background(entry):
    """Allow narration only where audio analysis identifies background sound."""
    foreground = entry.get("foreground_v2")
    if foreground is None:
        return entry
    quiet = {tuple(row) for row in entry.get("quiet_speech_v1", [])}
    foreground_voice = [row for row in foreground if row[2] not in ("distant", "melody") and tuple(row[:2]) not in quiet]
    background = [(a, b) for a, b, kind in foreground if kind in ("distant", "melody")]
    phrases = []
    for phrase in entry.get("speech_segments", []):
        start, end = phrase["start"], phrase["end"]
        if (any(a <= start + .2 and b >= end - .2 for a, b in background)
                and not any(min(b, end) - max(a, start) > .3 for a, b, _ in foreground_voice)):
            continue
        phrases.append(phrase)
    return {**entry, "foreground_v2": foreground_voice, "speech_segments": phrases}


_BACKGROUND_RESPONSE = re.compile(r"(?:ừ|ờ|à|ừm|ờm|dạ|vâng|okay|ok|rồi|được rồi|ừ đúng rồi)[.!?,… ]*")


def flexible_audio_background(entry):
    """Open space around short background responses and weak transcript evidence."""
    adjusted = auto_duck_background(entry)
    phrases = adjusted.get("speech_segments") or []
    voices = adjusted.get("foreground_v2")
    if voices is None:
        return adjusted
    responses = [
        row for row in phrases if row["end"] - row["start"] <= 2
        and _BACKGROUND_RESPONSE.fullmatch(str(row.get("text") or "").strip().casefold())
    ]
    weak = {tuple(row) for row in entry.get("flexible_quiet_voice_v1", [])}
    protected = []
    released = []
    for left, right, kind in voices:
        overlaps = [row for row in phrases if row["end"] > left - .2 and row["start"] < right + .2]
        if kind == "voice":
            short_response = right - left <= 2.5 and overlaps and all(row in responses for row in overlaps)
            # Do not release part of a transcript cue, even if the VAD hit itself is quiet.
            quiet_background = (left, right) in weak and all(
                row["start"] >= left - .08 and row["end"] <= right + .08 for row in overlaps
            )
            if short_response or quiet_background:
                released.append([left, right])
                continue
        protected.append([left, right, kind])
    # Preserve sustained music and singing. The energy detector cannot tell whether
    # an event is an important performance, so leave it available to the viewer.
    protected.extend(row for row in entry.get("foreground_v2", []) if row[2] == "melody")
    overlay = [[a, b] for a, b, kind in entry.get("foreground_v2", []) if kind != "melody"
               and [a, b, kind] not in protected]
    return {
        **adjusted,
        "foreground_v2": protected,
        "overlay_source_windows": overlay,
        "speech_segments": [row for row in phrases if not any(
            a - .08 <= row["start"] and row["end"] <= b + .08 for a, b in released
        ) or any(a < row["end"] and b > row["start"] for a, b, _ in protected)],
    }


def flexible_quiet_voice(samples, foreground):
    """Identify short voices well below several nearby speech peaks in the same clip."""
    import numpy as np

    levels = []
    for start, end, kind in foreground:
        if kind not in ("voice", "distant"):
            continue
        chunk = samples[round(start * 16000):round(end * 16000)]
        if chunk.size:
            rms = float(np.sqrt(np.dot(chunk, chunk) / chunk.size))
            peak = float(np.max(np.abs(chunk)))
            levels.append((start, end, rms, peak))
    return [[start, end] for start, end, rms, peak in levels
            if end - start <= 3.5 and 0 < rms <= .025 and peak <= .12
            and sum(abs(other_start - start) <= 16 and other_rms >= max(.04, rms * 4)
                    for other_start, _, other_rms, _ in levels) >= 3]


def measure_flexible_overlay(plan, spoken, protected, total):
    overlay = []
    for shot in plan.get("segments", []):
        if shot.get("speed", 1) != 1 or shot.get("is_flash_cut"):
            continue
        for left, right in shot.get("overlay_source_windows", []):
            start, end = max(left, shot["start"]), min(right, shot["end"])
            if end > start:
                offset = shot["timeline_start"] - shot["start"]
                overlay.append((start + offset, min(end + offset, shot["timeline_end"])))
    available = [gap for a, b in _merge(overlay, 0, total) for gap in free_windows(protected, a, b)]
    voiced = _merge(spoken, 0, total)
    return {
        "overlay_eligible_sec": round(sum(b - a for a, b in available), 2),
        "overlay_used_sec": round(sum(max(0, min(b, d) - max(a, c))
                                      for a, b in available for c, d in voiced), 2),
    }


def quiet_untranscribed_speech(samples, foreground, phrases):
    """Find short, weak voices with no usable transcript, relative to the same clip."""
    import numpy as np

    levels = []
    for start, end, kind in foreground:
        if kind != "voice":
            continue
        chunk = samples[round(start * 16000):round(end * 16000)]
        if chunk.size:
            levels.append((start, end, float(np.sqrt(np.dot(chunk, chunk) / chunk.size))))
    if len(levels) < 5 or not any(p.get("text", "").strip() for p in phrases):
        return []
    threshold = min(.025, float(np.percentile([level for _, _, level in levels], 75)) * .28)
    return [[start, end] for start, end, level in levels if end - start <= 3.5 and level < threshold
            and not any(p.get("text", "").strip() and p["start"] < end + .2 and p["end"] > start - .2
                        for p in phrases)]


def narration_windows(chapters, main, tight):
    """Use the same title, chapter and ending margins during writing and voice placement."""
    first, last = main
    long = last-first >= 20
    safe_start = first + ((2.3 if tight else 4.8) if long else .3)
    safe_end = max(safe_start+3, last - ((3.5 if tight else 6.5) if long else .4))
    result = {}
    for i, ch in enumerate(chapters):
        a, b = float(ch["start_sec"]), float(ch["end_sec"])
        left = max(safe_start, a + (.65 if tight else (1 if not i else 2)))
        right = min(safe_end, b - (.45 if tight else (1 if i == len(chapters)-1 else 1.4)))
        if right-left <= 1.2:
            left, right = a+.5, b-.5
        result[int(ch.get("index") or i+1)] = (left, right)
    return result


def voice_rates(blocks):
    totals = {}
    for block in blocks:
        if block["chapter_index"] in (0, 999) or not block.get("word_count"):
            continue
        count, duration = totals.get(block["voice_slot"], (0, 0))
        totals[block["voice_slot"]] = (count+block["word_count"], duration+block["duration"])
    return {"AB"[slot]: round(max(1.5, min(6, count/duration)), 2)
            for slot, (count, duration) in totals.items() if duration > 0 and slot in (0,1)}


def schedule_dense(blocks, baseline, matches, start, end, protected, *, prefer_visual=False, allow_squeeze=True):
    """Pack complete turns in order. Prefer an anchor only if later turns still fit."""
    gaps = free_windows(protected, start, end)
    desired = {line: at for line, at, _ in baseline}
    latest = {}
    cursor = end
    for block in reversed(blocks):
        length = block["duration"]
        for left, right in reversed(gaps):
            at = min(cursor, right) - length
            if at >= left:
                latest[block["line"]] = at
                cursor = at - .18
                break
    placed, rejected = [], []
    crowded = len(latest) < len(blocks)
    turn_gap = 0.08 if crowded else 0.18
    if prefer_visual and not crowded:
        # Reserve room before a visual cue without sacrificing an earlier complete turn.
        earliest = {}
        cursor = start
        for block in blocks:
            for left, right in gaps:
                at = max(cursor, left)
                if at + block["duration"] <= right:
                    earliest[block["line"]] = at
                    cursor = at + block["duration"] + .18
                    break
        cursor = end
        for block in reversed(blocks):
            line, length = block["line"], block["duration"]
            match = matches.get(line)
            if line not in earliest:
                break
            limit = min(latest[line], cursor-length)
            if match:
                limit = min(limit, max(match["shown_sec"]-.8, match["end_sec"]+.3-length))
            # Even an unreachable anchor must keep the reservation for the next line.
            latest[line] = earliest[line]
            for left, right in reversed(gaps):
                at = min(limit, right-length)
                if at >= max(left, earliest[line]):
                    latest[line] = at
                    break
            cursor = latest[line] - .18
    cursor = start
    for block in blocks:
        line, length = block["line"], block["duration"]
        match = matches.get(line)
        target = match["shown_sec"] if match else desired.get(line, cursor)
        options = []
        for left, right in gaps:
            a, b = max(cursor, left), right-length
            if a > b:
                continue
            limit = a if crowded else min(b, latest.get(line, a))
            if limit + .001 >= a:
                options.append(max(a, min(limit, target)))
        if not options:
            rejected.append(line)
            continue
        aligned = [at for at in options if match and at >= match["shown_sec"] - .8
                   and at + length <= match["end_sec"] + .3]
        at = min(aligned, key=lambda x: abs(x-target)) if aligned else (
            options[0] if crowded else min(options, key=lambda x: abs(x-target)))
        placed.append((line, at, length))
        if match and (at < match["shown_sec"]-.8 or at+length > match["end_sec"]+.3):
            rejected.append(line)
        cursor = at+length+turn_gap
    # Zero-Conflict Fit: rescue rejected turns that miss an available gap by <=22%
    # via gentle per-turn tempo squeeze (<=1.22x) instead of dropping the line.
    if allow_squeeze and rejected:
        placed_lines = {ln for ln, _, _ in placed}
        occ = [*protected, *((at, at + ln) for _, at, ln in placed)]
        for block in blocks:
            line = block["line"]
            if line in placed_lines:
                continue
            length = float(block["duration"])
            best_gap = None
            target = desired.get(line, start)
            for left, right in free_windows(occ, start, end):
                avail = (right - left) - 0.08
                if avail > 0.35 and (length / avail) <= 1.22:
                    cand_at = round(left + 0.04, 3)
                    cand_len = round(avail, 3)
                    dist = abs(cand_at - target)
                    if best_gap is None or dist < best_gap[0]:
                        best_gap = (dist, cand_at, cand_len)
            if best_gap is not None:
                _, cand_at, cand_len = best_gap
                placed.append((line, cand_at, cand_len))
                occ.append((cand_at, cand_at + cand_len))
                placed_lines.add(line)
                rejected = [r for r in rejected if r != line]
        placed.sort(key=lambda item: item[1])
    # Consolidate unusable fragments around contextual lines within the same gap.
    # Leave anchored speech and the original order intact.
    for i, (line, at, length) in enumerate(placed):
        if line in matches:
            continue
        left = max(start, placed[i-1][1] + placed[i-1][2] + turn_gap) if i else start
        right = placed[i+1][1] - turn_gap if i+1 < len(placed) else end
        for a, b in gaps:
            if a <= at and at + length <= b + .001:
                left, right = max(a, left), min(b, right)
                break
        before, after = at-left, right-at-length
        if 0 < before < MIN_FILL_SECONDS and 0 <= after < MIN_FILL_SECONDS and before+after >= MIN_FILL_SECONDS:
            placed[i] = (line, left, length)
    if prefer_visual:
        original = schedule_dense(blocks, baseline, matches, start, end, protected, allow_squeeze=allow_squeeze)
        if len(placed) < len(original[0]) or len(rejected) >= len(original[2]):
            return original
    return placed, sum(abs(at-desired.get(line,at))>.08 for line,at,_ in placed), rejected


def flexible_target(pacing):
    return {"chill": (20, 35), "fast": (45, 60), "turbo": (55, 70), "nonstop": (78, 92)}.get(pacing, (35, 50))


def flexible_status(spoken, duration, pacing, *, eligible_sec: float | None = None):
    low, high = flexible_target(pacing)
    seconds = sum(b-a for a, b in _merge(spoken, 0, duration))
    if eligible_sec is not None and duration > 0:
        max_feasible_pct = round((max(0.0, float(eligible_sec)) / float(duration)) * 100.0 * 0.90, 1)
        effective_low = min(float(low), max_feasible_pct) if float(eligible_sec) < float(duration) else float(low)
        return {
            "target_basis": "timeline",
            "target_pct": low,
            "effective_target_pct": round(effective_low, 1),
            "flexible_target_pct": [low, high],
            "target_met": seconds >= duration * effective_low / 100.0,
        }
    return {"target_basis": "timeline", "target_pct": low, "flexible_target_pct": [low, high],
            "target_met": seconds >= duration * low / 100 if duration else None}


def needs_fill(coverage, row):
    if row["coverage_pct"] is None:
        return False
    if coverage.get("target_basis") == "timeline":
        return coverage.get("target_met") is False
    return row["coverage_pct"] < (coverage.get("target_pct") or DENSE_TARGET * 100)


def fill_improves(old, new):
    whole = old.get("target_basis") == "timeline"
    metric = "timeline_pct" if whole else "broll_pct"
    before, after = old.get(metric) or 0, new.get(metric) or 0
    def longest(report):
        return max((gap["end_sec"] - gap["start_sec"]
                    for row in report["chapters"] for gap in row["gaps"]), default=0)
    prev_gap, next_gap = longest(old), longest(new)
    chapters = {row["index"]: row["coverage_pct"] or 0 for row in old["chapters"]}
    if whole and (len(new.get("missing_turns", [])) > len(old.get("missing_turns", []))
                  or after < before or after > old["flexible_target_pct"][1]):
        return False
    return (new["placed_blocks"] >= old["placed_blocks"]
            and (after > before + .5 or (next_gap < prev_gap - 1 and after >= before - .5)
                 or (whole and not old["target_met"] and new["target_met"]))
            and next_gap <= prev_gap + 1
            and all((row["coverage_pct"] or 0) >= chapters.get(row["index"], 0) - 1
                    for row in new["chapters"]))


def flexible_budget(plan, pacing, protected, tight, words_per_sec=4.6):
    chapters = plan["chapters"]
    windows = narration_windows(chapters, plan["main_window"], tight)
    low, high = flexible_target(pacing)
    target = float(plan["target_duration_sec"]) * (low + high) / 200
    slots = {idx: [(a, b) for a, b in free_windows(protected, start, end) if b-a >= 1.5]
             for idx, (start, end) in windows.items()}
    available = sum(b-a for spans in slots.values() for a, b in spans)
    _boost = 1.02 if pacing in ("nonstop", "turbo") else 1.0
    fraction = min(.88, (target * _boost) / max(available, 1))
    budget = {}
    for idx, spans in slots.items():
        seconds = sum(b-a for a, b in spans) * fraction
        budget[idx] = {
            "target_voice_sec": round(seconds, 1),
            "target_words": round(seconds * words_per_sec),
            "target_turns": max(1, round(seconds / (2.85 if tight else 4.5))) if seconds else 0,
            "windows": [[round(a, 1), round(b, 1)] for a, b in spans],
        }
    return budget


def original_speech_windows(plan: dict[str, Any], enabled: bool) -> list[Window]:
    if not enabled:
        return []
    result = []
    for segment in plan.get("segments") or []:
        if plan.get("flexible_audio_version") == 3:
            rule = (plan.get("clip_rules") or {}).get(str(segment.get("abs_path")), {})
            mode = rule.get("mode", "inherit")
            if mode == "raw_full":
                result.append((float(segment["timeline_start"]), float(segment["timeline_end"])))
                continue
            if mode != "auto_duck":
                continue
        if not segment.get("keep_original_speech"):
            continue
        start, end = float(segment["timeline_start"]), float(segment["timeline_end"])
        for window in segment.get("speech_windows_tl") or []:
            if not isinstance(window, (list, tuple)) or len(window) != 2:
                continue
            left, right = max(start, float(window[0])), min(end, float(window[1]))
            if right - left > 0.3:
                result.append((left, right))
    return result


def free_windows(occupied: list[Window], start: float, end: float) -> list[Window]:
    gaps = []
    cursor = start
    for left, right in [*_merge(occupied, start, end), (end, end)]:
        if left > cursor:
            gaps.append((cursor, left))
        cursor = right
    return gaps


def measure_narration(
    chapters: list[dict[str, Any]],
    sentence_windows: list[Window],
    raw_speech_windows: list[Window],
    chapter_windows: dict[int, Window],
    total_seconds: float,
    scripted_blocks: int,
    placed_blocks: int,
    dense: bool,
) -> dict[str, Any]:
    """Measure scheduled synthesized speech before music, SFX and microphone audio are mixed."""
    speech = _merge(sentence_windows, 0, total_seconds)
    rows = []
    total_broll_seconds = total_narrated_seconds = 0.0
    for index, chapter in enumerate(chapters, 1):
        chapter_id = int(chapter.get("index") or index)
        chapter_start = float(chapter["start_sec"])
        chapter_end = float(chapter["end_sec"])
        start, end = chapter_windows.get(chapter_id, (chapter_start, chapter_end))
        if end <= start:
            continue
        raw = _merge(raw_speech_windows, start, end)
        spoken = _merge(speech, start, end)
        excluded = sum(right - left for left, right in raw)
        overlap = sum(max(0, min(b, d) - max(a, c)) for a, b in spoken for c, d in raw)
        voiced = max(0.0, sum(b - a for a, b in spoken) - overlap)
        eligible = max(0.0, end - start - excluded)
        total_broll_seconds += eligible
        total_narrated_seconds += voiced
        free = free_windows([*spoken, *raw], start, end)
        gaps = [{"start_sec": round(left, 2), "end_sec": round(right, 2)}
                for left, right in free if right - left > DENSE_GAP_SECONDS]
        fill_windows = [{"start_sec": round(left, 2), "end_sec": round(right, 2)}
                        for left, right in free if right - left >= MIN_FILL_SECONDS]
        rows.append({
            "index": chapter_id,
            "eligible_sec": round(eligible, 2),
            "ai_sec": round(voiced, 2),
            "raw_speech_excluded_sec": round(excluded, 2),
            "coverage_pct": round(100 * voiced / eligible, 1) if eligible else None,
            "gaps": gaps,
            "fill_windows": fill_windows,
        })
    return {
        "long_gaps": [
            {"start_sec":round(a,2),"end_sec":round(b,2),
             "protected_sec":round(sum(y-x for x,y in _merge(raw_speech_windows,a,b)),2)}
            for a,b in sorted(free_windows(speech,0,total_seconds),key=lambda w:w[0]-w[1])[:5]
            if b-a >= 15
        ],
        "timeline_sec": round(total_seconds, 2),
        "timeline_pct": round(100 * sum(b-a for a,b in speech) / total_seconds, 1) if total_seconds else None,
        "ai_sec": round(sum(b - a for a, b in speech), 2),
        "eligible_sec": round(total_broll_seconds, 2),
        "broll_ai_sec": round(total_narrated_seconds, 2),
        "broll_pct": round(100 * total_narrated_seconds / total_broll_seconds, 1) if total_broll_seconds else None,
        "scripted_blocks": scripted_blocks,
        "placed_blocks": placed_blocks,
        "target_pct": round(DENSE_TARGET * 100) if dense else None,
        "target_met": total_narrated_seconds >= total_broll_seconds * DENSE_TARGET if dense and total_broll_seconds else None,
        "chapters": rows,
    }


def narration_quality_flags(measured):
    """Use measured placement before the expensive video pass."""
    if not measured:
        return []
    flags = []
    if measured.get("scripted_blocks", 0) and not measured.get("placed_blocks"):
        flags.append({"code": "no_narration_placed"})
    elif measured.get("target_pct") and measured.get("timeline_sec", 0) >= 60 and (
            (measured.get("timeline_pct") or 0) < 15
            or ((measured.get("timeline_pct") or 0) < 35
                and measured.get("eligible_sec", 0) >= .35 * measured["timeline_sec"])):
        flags.append({"code": "low_narration_share", "pct": measured.get("timeline_pct") or 0})
    for gap in measured.get("long_gaps") or []:
        duration = gap["end_sec"] - gap["start_sec"]
        if duration >= 30:
            flags.append({"code": "protected_original_audio" if gap["protected_sec"] >= duration * .75
                          else "long_narration_gap", **gap})
    for row in measured.get("chapters") or []:
        if row["eligible_sec"] >= 10 and row["ai_sec"] <= 0:
            flags.append({"code": "chapter_without_narration", "chapter": row["index"]})
    return flags


_EMPTY_COMMENTARY = re.compile(
    r"(?:mới đổi góc.{0,32}(?:màu trắng|mờ|nhòe)|"
    r"(?:đổi góc|góc kế|góc khác).{0,25}(?:thấy được gì|nhìn ra gì|rõ hơn không)|"
    r"(?:nghe lại đi|câu sau nối kiểu gì|ông hỏi câu gì|còn câu nào bật ra)|"
    r"(?:tôi|mình) (?:vừa |mới )?.{0,10}(?:nghe kịp|bắt được) (?:một câu|đoạn cuối)|"
    r"(?:người ló vào đúng một góc thôi|tôi thấy một góc xanh sáng|mép phải vẫn tối nguyên một dải))",
    re.IGNORECASE,
)


def is_empty_commentary(text: str) -> bool:
    """Recognize recurring filler from generated vlog scripts."""
    clean = re.sub(r"\[SFX:[^\]]+\]", "", text).strip()
    return bool(clean and len(clean.split()) <= 32 and _EMPTY_COMMENTARY.search(clean))


def prune_narration(script, alignment, discard):
    """Remove selected lines and retain the review/match positions of the surviving lines."""
    positions = {}
    removed = 0
    for chapter in script["chapters"]:
        index = chapter["index"]
        kept = []
        for line, block in enumerate(chapter.get("narration_blocks") or [], 1):
            if discard(index, line, block):
                removed += 1
                continue
            kept.append(block)
            positions[index, line] = len(kept)
        chapter["narration_blocks"] = kept
    if removed:
        alignment.pop("key", None)
        for key in ("matches", "review", "contextual"):
            alignment[key] = [
                {**row, "line": positions[row["chapter"], row["line"]]}
                for row in alignment.get(key, []) if (row["chapter"], row["line"]) in positions
            ]
        recount_alignment(script, alignment)
    return removed


def recount_alignment(script, alignment):
    seen = {(str(row["chapter"]), row["line"])
            for category in ("matches", "review", "contextual") for row in alignment.get(category, [])}
    counts = {}
    for chapter, _ in seen:
        counts[chapter] = counts.get(chapter, 0) + 1
    alignment.update(checked_by_chapter=counts, checked_lines=len(seen))
    if seen or alignment.get("status") in ("checked", "partial"):
        total = sum(len(ch.get("narration_blocks") or []) for ch in script["chapters"])
        alignment["status"] = "checked" if len(seen) == total else "partial"


def repeated_line(value, known):
    def words(s):
        return re.findall(r"\w+", re.sub(r"\[sfx:[^]]+\]", "", s.casefold()))
    tokens = words(value)
    for line in known:
        other = words(line)
        if tokens == other:
            return True
        if min(len(tokens),len(other)) >= 7:
            pairs = set(zip(tokens,tokens[1:]))
            previous = set(zip(other,other[1:]))
            if len(pairs & previous) >= .80 * max(len(pairs),len(previous)):
                return True
    return False


def acting_notes(item):
    notes = {}
    if item.get("emotion") in ("neutral","amused","surprised","chill","dramatic","sigh","excited"):
        notes["emotion"] = item["emotion"]
    if item.get("visual_highlight") in ("reaction","comeback","punchline"):
        notes["visual_highlight"] = item["visual_highlight"]
    if item.get("delivery") in ("soft","strong"):
        notes["delivery"] = item["delivery"]
    return notes


def apply_gap_suggestions(
    script: dict[str, Any], suggestions: list[dict[str, Any]], slots: list[dict[str, Any]], plan: dict[str, Any],
) -> int:
    """Keep generated additions inside measured windows and preserve original chapter content."""
    by_slot = {slot["slot"]: slot for slot in slots}
    chapters = {int(row["index"]): row for row in script.get("chapters") or []}
    windows = {int(row["index"]): row for row in plan.get("chapters") or []}
    original_blocks = {index: list(chapter.get("narration_blocks") or []) for index, chapter in chapters.items()}
    known = {
        " ".join(str(block.get("text") or "").casefold().split())
        for chapter in chapters.values() for block in chapter.get("narration_blocks") or []
    }
    count = 0
    for item in suggestions:
        if not isinstance(item, dict) or type(item.get("slot")) is not int:
            continue
        slot = by_slot.get(item["slot"])
        if slot is None:
            continue
        chapter = chapters.get(slot["index"])
        window = windows.get(slot["index"])
        value = " ".join(str(item.get("text") or "").split())
        budget = slot.get("max_words", int((slot["end_sec"] - slot["start_sec"] - 0.7) * 2.6))
        min_words = 3 if slot.get("max_words", 5) < 6 else 5
        if (not chapter or not window or not min_words <= len(value.split()) <= min(48, budget)
                or repeated_line(value, known) or is_empty_commentary(value)):
            continue
        start, end = float(window["start_sec"]), float(window["end_sec"])
        anchor = slot["start_sec"] + 0.2
        if not math.isfinite(anchor) or not start <= anchor < end:
            continue
        blocks = chapter.setdefault("narration_blocks", [])
        blocks.append({
            "text": value, "speaker": "B" if item.get("speaker") == "B" else "A",
            "offset_ratio": (anchor - start) / max(0.1, end - start),
            **acting_notes(item),
            "anchor_sec": anchor, "coverage_fill": True,
            "coverage_window": [slot["start_sec"], slot["end_sec"]],
            "narration_kind": "contextual" if item.get("kind") == "contextual" else "visual",
        })
        blocks.sort(key=lambda block: float(block.get("offset_ratio") or 0))
        known.add(value.casefold())
        by_slot.pop(item["slot"])
        count += 1
    alignment = script.get("narration_alignment")
    if count and isinstance(alignment, dict):
        positions = {
            idx: {id(block): line for line, block in enumerate(ch.get("narration_blocks") or [], 1)}
            for idx, ch in chapters.items()
        }
        for key in ("matches", "review", "contextual"):
            for row in alignment.get(key, []):
                original = original_blocks.get(row["chapter"], [])
                if 1 <= row["line"] <= len(original):
                    row["line"] = positions[row["chapter"]][id(original[row["line"] - 1])]
    return count
