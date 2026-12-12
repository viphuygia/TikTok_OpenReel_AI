from __future__ import annotations

import math
import re
from typing import Any

Window = tuple[float, float]
DENSE_TARGET = 0.75
DENSE_GAP_SECONDS = 6.0
MIN_FILL_SECONDS = 2.7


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


def original_speech_windows(plan: dict[str, Any], enabled: bool) -> list[Window]:
    if not enabled:
        return []
    result = []
    for segment in plan.get("segments") or []:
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
        "timeline_sec": round(total_seconds, 2),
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
    return removed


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
        budget = int((slot["end_sec"] - slot["start_sec"] - 0.7) * 2.6)
        if (not chapter or not window or not 5 <= len(value.split()) <= min(34, budget)
                or value.casefold() in known or is_empty_commentary(value)):
            continue
        start, end = float(window["start_sec"]), float(window["end_sec"])
        anchor = slot["start_sec"] + 0.2
        if not math.isfinite(anchor) or not start <= anchor < end:
            continue
        blocks = chapter.setdefault("narration_blocks", [])
        blocks.append({
            "text": value, "speaker": "B" if item.get("speaker") == "B" else "A",
            "offset_ratio": (anchor - start) / max(0.1, end - start),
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
