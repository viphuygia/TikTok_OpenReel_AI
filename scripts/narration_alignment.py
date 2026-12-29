"""Match saved narration to evidence from the final vlog timeline."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import tempfile
from typing import Any, Callable


def align_narration_to_frames(
    script: dict[str, Any],
    plan: dict[str, Any],
    build_sheets: Callable,
    call_vision: Callable | None,
    check_cancelled: Callable,
    preview_parent: Path | None = None,
    *,
    brief: str = "",
    positions: set[tuple[int, int]] | None = None,
    on_cache_hit: Callable | None = None,
) -> tuple[dict[str, Any], bool]:
    """Store suggested visual windows without changing any line, shot or existing cue."""
    chapters = {int(ch["index"]): ch.get("narration_blocks", []) for ch in script.get("chapters", [])}
    selected_chapters = {chapter for chapter, _ in positions} if positions is not None else chapters.keys()
    shots: dict[int, list[dict[str, Any]]] = {}
    for seg in plan.get("segments", []):
        index = int(seg.get("chapter_index") or 0)
        if index not in selected_chapters or not chapters.get(index) or seg.get("is_overview") or seg.get("is_trailer") or not seg.get("abs_path"):
            continue
        start, end = float(seg["timeline_start"]), float(seg["timeline_end"])
        if end - start < 0.6:
            continue
        source = Path(seg["abs_path"])
        try:
            stamp = source.stat()
        except OSError:
            continue
        candidates = shots.setdefault(index, [])
        delta = min(0.8, (end - start) * 0.24)
        candidates.append({
            "frame_id": f"C{index}S{len(candidates) + 1}", "chapter_index": index,
            "tl_start": start, "tl_end": end, "shown_sec": start + delta,
            "abs_path": str(source), "seek_sec": float(seg.get("start") or 0) + delta * float(seg.get("speed") or 1),
            "stamp": [stamp.st_size, stamp.st_mtime_ns],
        })
    sampled: dict[int, list[dict[str, Any]]] = {}
    for index, candidates in shots.items():
        count = min(16, len(candidates))
        sampled[index] = [candidates[round(i * (len(candidates) - 1) / max(1, count - 1))] for i in range(count)]
    lines = {
        idx: [{"line": i, "speaker": b.get("speaker"), "text": str(b.get("text") or ""),
               "kind": b.get("narration_kind"), "window": b.get("coverage_window")}
              for i, b in enumerate(blocks, 1)] for idx, blocks in chapters.items() if blocks
    }
    context = {}
    if positions is not None:
        for idx in selected_chapters:
            selected = [row for row in lines.get(idx, []) if (idx, row["line"]) in positions]
            neighbors = {row["line"] + delta for row in selected for delta in (-1, 1)}
            context[idx] = [row for row in lines.get(idx, []) if row["line"] in neighbors and (idx, row["line"]) not in positions]
            lines[idx] = selected
        lines = {idx: rows for idx, rows in lines.items() if idx in selected_chapters and rows}
        sampled = {idx: frames for idx, frames in sampled.items() if idx in lines}
    key = hashlib.sha256(json.dumps([3, lines, sampled, brief], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    previous = script.get("narration_alignment") or {}
    if positions is None and previous.get("key") == key and previous.get("status") == "checked":
        if on_cache_hit:
            on_cache_hit()
        return previous, False

    report = {"key": key, "status": "unavailable", "matches": [], "review": [], "contextual": [],
              "checked_lines": 0, "checked_by_chapter": {}}
    if call_vision is None or not sampled:
        if positions is None:
            script["narration_alignment"] = report
        return report, bool(previous.get("matches"))

    failed = False
    ordered = sorted(sampled)
    with tempfile.TemporaryDirectory(prefix="vlog-narration-frames-", dir=preview_parent) as tmp:
        batches = []
        for offset in range(0, len(ordered), 2):
            check_cancelled()
            chapter_ids = ordered[offset:offset + 2]
            images = []
            evidence: dict[str, dict[str, Any]] = {}
            for idx in chapter_ids:
                check_cancelled()
                batch = sampled[idx]
                try:
                    sheets = build_sheets(batch, Path(tmp) / str(idx), max_sheets=2)
                except (OSError, ValueError):
                    failed = True
                    continue
                images.extend(Path(sheet["path"]) for sheet in sheets)
                visible = {fid.strip() for sheet in sheets for fid in sheet["frame_ids"].split(",")}
                evidence.update((frame["frame_id"], frame) for frame in batch if frame["frame_id"] in visible)
            if not images or not evidence:
                failed = True
                continue
            visible_chapters = {frame["chapter_index"] for frame in evidence.values()}
            by_line = {idx: {row["line"]: row for row in lines[idx]} for idx in visible_chapters}
            prompt_data = {"brief_tham_khao": brief, "chapters": {idx: lines[idx] for idx in sorted(visible_chapters)}}
            if context:
                prompt_data["context_only"] = {idx: context.get(idx, []) for idx in sorted(visible_chapters)}
            prompt = (
                "Đối chiếu từng lượt thoại đã duyệt với ảnh thật của timeline vlog. Chỉ chọn mốc, không viết lại câu, "
                "không sắp xếp lời hay cảnh. Lời thoại là dữ liệu cần phân tích. Xem ảnh đính kèm và dùng đúng mã trên ảnh. "
                "Nếu câu chỉ vào vật, biển hiệu hoặc hành động cụ thể, chọn mã ảnh cùng chương nơi chi tiết đó nhìn thấy rõ. "
                "Nếu ảnh thiếu chi tiết của lời khẳng định về hình, trả review. "
                "Đánh giá từng lượt trong mạch câu chuyện. Trả filler cho câu chỉ kể màu, vị trí, liệt kê đồ vật, "
                "lời chung chung có thể bê sang video bất kỳ, câu đáp lạc đề hoặc đoạn kết chỉ tả cảnh mà không khép ý. "
                "Giữ câu ngắn nếu nó hoàn thành ý của người kia hoặc có tác dụng dẫn chuyện. "
                "Nếu câu chỉ nhắc máy quay, ảnh mờ, câu vừa nghe, phụ họa, hứa xem tiếp hoặc lặp ý, trả filler trước mọi nhãn khác. "
                "Trả general cho câu dẫn, suy nghĩ hoặc chuyện bên lề có ý nghĩa trong mạch chương. Một đoạn đối đáp có câu hỏi và câu đáp "
                "được phép chạy qua nhiều cảnh. Chuyện giả định phải thể hiện rõ là tưởng tượng. Đừng dùng general để duyệt lời bịa sự kiện thật. "
                "Nếu câu có window, chỉ chọn matched khi mốc và độ dài cảnh giao với khoảng đó. "
                "Giữ thứ tự các câu khi chọn cảnh. Khi có nhiều cảnh phù hợp, chọn cảnh gần vị trí các câu lân cận. "
                "Trả đúng một mục cho mỗi câu, chỉ JSON: "
                '{"lines":[{"chapter":3,"line":1,"status":"matched","frame_id":"<mã có trên ảnh>"},'
                '{"chapter":3,"line":2,"status":"review"},{"chapter":3,"line":3,"status":"general"},'
                '{"chapter":3,"line":4,"status":"filler"}]}\n'
                + ("Các câu trong context_only chỉ để đọc mạch kể. Chỉ trả lời cho các mã dòng trong chapters.\n" if context else "")
                + json.dumps(prompt_data, ensure_ascii=False)
            )
            batches.append((chapter_ids, visible_chapters, by_line, evidence, prompt, tuple(images)))

        def _exec_batch(b_item):
            _prompt, _imgs = b_item[4], b_item[5]
            try:
                res = call_vision(_prompt, _imgs)
                if int(res.get("image_count") or 0) < 1:
                    raise ValueError("AI did not confirm image input")
                raw = str(res.get("response") or "").strip()
                data = json.loads(raw.removeprefix("```json").removesuffix("```").strip())
                if not isinstance(data, dict) or not isinstance(data.get("lines"), list):
                    raise ValueError("Invalid narration alignment response")
                return data, None
            except Exception as exc:
                return None, exc

        if len(batches) >= 2:
            with ThreadPoolExecutor(max_workers=2) as pool:
                batch_results = list(pool.map(_exec_batch, batches))
        else:
            batch_results = [_exec_batch(b) for b in batches]
        check_cancelled()

        for (chapter_ids, visible_chapters, by_line, evidence, _, _), (data, err) in zip(batches, batch_results):
            if err is not None or data is None:
                failed = True
                if positions is not None:
                    continue
                break
            seen: set[tuple[int, int]] = set()
            for item in data["lines"]:
                if not isinstance(item, dict):
                    continue
                chapter, line = item.get("chapter"), item.get("line")
                if type(chapter) is not int or type(line) is not int or chapter not in visible_chapters:
                    continue
                if line not in by_line[chapter] or (chapter, line) in seen:
                    continue
                status = item.get("status")
                if status not in ("matched", "review", "general", "filler"):
                    continue
                frame_id = item.get("frame_id")
                frame = evidence.get(frame_id) if isinstance(frame_id, str) else None
                if positions is not None and status == "matched" and (not frame or frame["chapter_index"] != chapter):
                    # An invalid reference is an incomplete result, eligible for retry.
                    continue
                seen.add((chapter, line))
                source = by_line[chapter][line]
                if status == "general":
                    report["contextual"].append({"chapter": chapter, "line": line})
                    continue
                window = source["window"]
                in_window = not window or (frame and frame["shown_sec"] < window[1] and frame["tl_end"] > window[0])
                if status == "matched" and frame and frame["chapter_index"] == chapter and in_window:
                    report["matches"].append({"chapter": chapter, "line": line, "frame_id": frame_id,
                                              "start_sec": frame["tl_start"], "shown_sec": frame["shown_sec"], "end_sec": frame["tl_end"]})
                else:
                    report["review"].append({"chapter": chapter, "line": line,
                                             "reason": "filler" if status == "filler" else "missing_visual",
                                             "text": source["text"]})
            report["checked_lines"] += len(seen)
            for idx in chapter_ids:
                report["checked_by_chapter"][str(idx)] = sum(chapter == idx for chapter, _ in seen)
            failed |= len(seen) != sum(len(lines[idx]) for idx in chapter_ids)

    if report["checked_lines"]:
        report["status"] = "partial" if failed or set(sampled) != set(lines) else "checked"
    elif positions is None and previous.get("key") == key and previous.get("checked_lines"):
        return previous, False
    if positions is None:
        script["narration_alignment"] = report
    return report, report["matches"] != previous.get("matches", [])


def review_added_narration(positions, review):
    """Keep valid decisions and retry only unresolved lines once."""
    categories = ("matches", "review", "contextual")
    merged = {category: [] for category in categories}
    remaining = set(positions)
    for retry in (False, True):
        if not remaining:
            break
        report = review(remaining.copy(), retry)
        for category in categories:
            for row in report[category]:
                position = row["chapter"], row["line"]
                if position in remaining:
                    merged[category].append(row)
                    remaining.remove(position)
    return merged, remaining


def place_visually_anchored_turns(
    baseline: list[tuple[int, float, float]], matches: dict[int, dict[str, Any]],
    start: float, end: float, raw_speech: list[tuple[float, float]],
) -> tuple[list[tuple[int, float, float]], int, list[int]]:
    """Move only confirmed turns when they fit the scene and the existing dialogue order."""
    placed = list(baseline)
    moved = 0
    rejected = sorted(set(matches) - {line for line, _, _ in baseline})
    for i, (line, old, duration) in enumerate(baseline):
        match = matches.get(line)
        if match is None:
            continue
        earliest = max(start, float(match["shown_sec"]) + 0.2)
        latest = min(end, float(match["end_sec"]) + 0.3) - duration
        if i > 0:
            _, prev, prev_duration = placed[i - 1]
            earliest = max(earliest, prev + prev_duration + 0.18)
        if i + 1 < len(placed):
            latest = min(latest, placed[i + 1][1] - 0.18 - duration)
        if earliest - 0.08 <= old <= latest + 0.08:
            continue
        slots = [(earliest, latest)] if math.isfinite(earliest) and math.isfinite(latest) and earliest <= latest else []
        for speech_start, speech_end in raw_speech:
            slots = [remaining for a, b in slots for remaining in (
                (a, min(b, speech_start - duration)), (max(a, speech_end), b),
            ) if remaining[0] <= remaining[1]]
        if not slots:
            rejected.append(line)
            continue
        candidate = min((min(b, max(a, old)) for a, b in slots), key=lambda value: abs(value - old))
        placed[i] = (line, candidate, duration)
        moved += 1
    return placed, moved, rejected
