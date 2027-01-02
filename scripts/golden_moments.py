#!/usr/bin/env python3
"""AI Must-Keep Golden Moment Finder.

Extracts highlight requests from the user's free-form topic note (e.g.
"có đoạn bác gái nói bác trai không nhậu nữa, sau bác trai hát đáp trả"),
scans Whisper speech transcripts + foreground singing/melody windows across
raw clips, optionally refines with an AI semantic selector, and returns
chronological unbroken must-keep windows with full original audio.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable

_VI_STOPWORDS: frozenset[str] = frozenset({
    "va", "voi", "nhung", "cung", "cua", "cho", "la", "co", "khong", "duoc",
    "thi", "ma", "nay", "kia", "do", "day", "se", "da", "dang", "mot", "hai",
    "cac", "nhung", "nguoi", "nhu", "de", "tu", "den", "len", "xuong", "ra",
    "vao", "sau", "truoc", "khi", "luc", "doan", "khuc", "canh", "giu", "lai",
    "dung", "cat", "nho", "hay", "rat", "lam", "hon", "nhat", "nha", "nhe",
    "moi", "ben", "tren", "duoi", "trong", "ngoai", "the", "gi", "sao", "roi",
    "nua", "luon", "con", "moi", "biet", "thay", "project", "video", "clip",
    "sap", "toi", "vi", "du", "nhu", "ro", "noi", "bat", "tai", "xem", "muon",
    "minh", "tui", "em", "anh", "chi", "ban", "hoi", "nhom", "ca", "cung",
    "mat", "dau", "xinh", "dep", "den", "trang", "nhe", "nhang", "tinh", "te",
    "khen", "dam", "vay", "ao", "toc", "nhin", "chup", "quay", "hinh", "kieu",
    "pha",
})

_HIGHLIGHT_CLAUSE_RE = re.compile(
    r"(?:có\s+(?:đoạn|khúc|cảnh|pha)|giữ\s+lại|nhớ\s+giữ|đừng\s+cắt|"
    r"khoảnh\s+khắc\s+đắt\s+giá|khúc\s+hay|đoạn\s+hay|cao\s+trào)[^.!;\n]{4,180}",
    re.IGNORECASE,
)

_CO_CANH_CLAUSE_RE = re.compile(r"^co\s+canh\b")
_EXPLICIT_KEEP_AUDIO_RE = re.compile(
    r"\b(giu\s+am\s+goc|giu\s+tieng\s+that|doan\s+noi|khuc\s+hat|cau\s+noi|"
    r"doi\s+dap|dap\s+tra|tuyen\s+bo|giu\s+lai\s+doan|dung\s+cat\s+doan)\b"
)
_VISUAL_ONLY_CUE_RE = re.compile(
    r"\b(dam|vay|ao|xinh|dep|nguoi\s+dep|toc|trang\s+diem|goc\s+quay|canh\s+dep|"
    r"mau\s+sac|khung\s+hinh|mac\s+do)\b"
)

_SING_RE = re.compile(r"\b(hat|karaoke|vong co|nhac|dan|tinh ca|giai dieu|ca si)\b")
_LAUGH_RE = re.compile(r"\b(cuoi|vo tran|lay|hai huoc|mac cuoi|xiu)\b")
_SPEECH_RE = re.compile(r"\b(noi|dan|dap tra|hoi|tuyen bo|chui|that hay thach|hua|thach|keu)\b")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _strip_vi_accents(text: str) -> str:
    raw = str(text or "").replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()


def _norm_tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(_strip_vi_accents(text)) if len(t) >= 2]


def extract_must_keep_hints(topic_note: str) -> dict[str, Any]:
    """Extract normalized Vietnamese keyword hints and modality cues from topic_note."""
    note = str(topic_note or "").strip()
    if not note:
        return {
            "active": False,
            "raw_clause": "",
            "tokens": set(),
            "bigrams": set(),
            "wants_singing": False,
            "wants_laughter": False,
            "wants_speech": False,
        }

    m = _HIGHLIGHT_CLAUSE_RE.search(note)
    clause = m.group(0).strip() if m else ""
    active = bool(clause)
    if not active:
        # Also trigger when user names concrete spoken/sung action clues inside a note
        norm_all = _strip_vi_accents(note)
        if _SING_RE.search(norm_all) and _SPEECH_RE.search(norm_all):
            active = True
            clause = note[:180]
        elif any(k in norm_all for k in ("dap tra", "tuyen bo", "khong nhau", "thoi xong", "bat ngo")):
            active = True
            clause = note[:180]

    target_txt = clause or note
    norm_txt = _strip_vi_accents(target_txt)
    wants_singing = bool(_SING_RE.search(norm_txt))
    wants_laughter = bool(_LAUGH_RE.search(norm_txt))
    wants_speech = bool(_SPEECH_RE.search(norm_txt))
    has_explicit_audio = bool(_EXPLICIT_KEEP_AUDIO_RE.search(norm_txt))

    # A pure visual description like "Có cảnh nữ đầm đen xinh, khen nhẹ nhàng"
    # must NOT trigger audio Golden Moments unless an audio/speech/singing/laughter cue is present.
    if active and clause and _CO_CANH_CLAUSE_RE.match(norm_txt):
        if not (wants_singing or wants_laughter or wants_speech or has_explicit_audio):
            active = False
    elif active and clause and _VISUAL_ONLY_CUE_RE.search(norm_txt) and not (
        wants_singing or wants_laughter or wants_speech or has_explicit_audio
    ):
        active = False

    raw_toks = _norm_tokens(target_txt)
    tokens = {t for t in raw_toks if t not in _VI_STOPWORDS}
    bigrams: set[str] = set()
    for i in range(len(raw_toks) - 1):
        a, b = raw_toks[i], raw_toks[i + 1]
        if a in _VI_STOPWORDS and b in _VI_STOPWORDS:
            continue
        bigrams.add(f"{a} {b}")

    return {
        "active": active,
        "raw_clause": clause or target_txt[:160],
        "tokens": tokens,
        "bigrams": bigrams,
        "wants_singing": wants_singing,
        "wants_laughter": wants_laughter,
        "wants_speech": wants_speech,
    }


def _is_garbled_transcript(text: str) -> bool:
    """Detect repetitive/incoherent Whisper hallucination transcripts."""
    raw = str(text or "").strip()
    if not raw or raw == "[Đoạn hát / nhạc nổi bật]":
        return False
    toks = _norm_tokens(raw)
    if len(toks) >= 10 and (len(set(toks)) / float(len(toks))) < 0.42:
        return True
    for n in (2, 3):
        if len(toks) >= n * 3:
            counts: dict[tuple[str, ...], int] = {}
            for i in range(len(toks) - n + 1):
                ng = tuple(toks[i : i + n])
                counts[ng] = counts.get(ng, 0) + 1
                if counts[ng] >= 3:
                    return True
    if raw.count("?") >= 4:
        chunks = [c.strip() for c in raw.split("?") if c.strip()]
        if chunks:
            avg_words = sum(len(_norm_tokens(c)) for c in chunks) / float(len(chunks))
            if avg_words < 4.5:
                return True
    return False


def _build_clip_candidates(
    clip: dict[str, Any],
    intel: dict[str, Any],
    hints: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build grouped speech/melody candidate beat windows (3.5s..15.0s) for one clip."""
    c_dur = float(clip.get("duration_sec") or 0.0)
    if c_dur < 1.5:
        return []
    ap = str(clip.get("abs_path") or "")
    rp = str(clip.get("rel_path") or clip.get("name") or ap)

    raw_utts = sorted(
        [u for u in (intel.get("speech_segments") or []) if isinstance(u, dict) and str(u.get("text") or "").strip()],
        key=lambda u: float(u.get("start") or 0.0),
    )
    fg_wins = [
        (float(w[0]), float(w[1]), str(w[2] or "").lower())
        for w in (intel.get("foreground_v2") or [])
        if isinstance(w, (list, tuple)) and len(w) >= 3 and float(w[1]) > float(w[0])
    ]
    melody_wins = sorted([(a, b) for a, b, kind in fg_wins if kind in ("melody", "singing", "music")])

    groups: list[list[dict[str, Any]]] = []
    for u in raw_utts:
        st = max(0.0, float(u.get("start") or 0.0))
        en = min(c_dur, float(u.get("end") or st))
        if en <= st + 0.15:
            continue
        if groups:
            prev_end = float(groups[-1][-1].get("end") or 0.0)
            grp_start = float(groups[-1][0].get("start") or 0.0)
            if (st - prev_end) <= 2.2 and (en - grp_start) <= 13.5:
                groups[-1].append(u)
                continue
        groups.append([u])

    candidates: list[dict[str, Any]] = []
    for grp in groups:
        st = max(0.0, float(grp[0].get("start") or 0.0) - 0.35)
        en = min(c_dur, float(grp[-1].get("end") or st) + 0.45)
        has_melody = any(a < en + 0.4 and b > st - 0.4 for a, b in melody_wins)
        if hints.get("wants_singing"):
            # Extend right to capture singing/response immediately following the spoken setup!
            for ma, mb in melody_wins:
                if en - 0.5 <= ma <= en + 2.8 and (mb - st) <= 15.5:
                    en = min(c_dur, max(en, mb + 0.35))
                    has_melody = True
                    break
                if ma <= st + 1.0 and mb > en and (mb - st) <= 15.5:
                    en = min(c_dur, mb + 0.35)
                    has_melody = True
                    break
        # Ensure minimum breathing room around short punchlines
        if (en - st) < 3.5:
            pad = (3.5 - (en - st)) / 2.0
            st = max(0.0, st - pad)
            en = min(c_dur, en + pad)
        if (en - st) > 15.0:
            en = min(c_dur, st + 15.0)
        transcript = " ".join(str(u.get("text") or "").strip() for u in grp if str(u.get("text") or "").strip())
        if not has_melody and _is_garbled_transcript(transcript):
            continue
        candidates.append({
            "order": int(clip.get("order") or 0),
            "abs_path": ap,
            "rel_path": rp,
            "start_sec": round(st, 2),
            "end_sec": round(en, 2),
            "duration_sec": round(en - st, 2),
            "transcript": transcript,
            "has_melody": has_melody,
        })

    # If clip has a standalone melody/singing segment with no nearby speech and user wants singing
    if hints.get("wants_singing"):
        for ma, mb in melody_wins:
            if (mb - ma) < 2.2:
                continue
            if any(abs(ma - c["start_sec"]) < 2.5 or (ma < c["end_sec"] and mb > c["start_sec"]) for c in candidates):
                continue
            st = max(0.0, ma - 0.5)
            en = min(c_dur, min(st + 12.0, mb + 0.4))
            candidates.append({
                "order": int(clip.get("order") or 0),
                "abs_path": ap,
                "rel_path": rp,
                "start_sec": round(st, 2),
                "end_sec": round(en, 2),
                "duration_sec": round(en - st, 2),
                "transcript": "[Đoạn hát / nhạc nổi bật]",
                "has_melody": True,
            })

    return candidates


def _score_candidate(cand: dict[str, Any], hints: dict[str, Any]) -> float:
    toks = _norm_tokens(cand.get("transcript") or "")
    tok_set = set(toks)
    cand_bigrams = {f"{toks[i]} {toks[i + 1]}" for i in range(len(toks) - 1)}

    score = 0.0
    score += 3.0 * len(cand_bigrams & (hints.get("bigrams") or set()))
    score += 1.2 * len(tok_set & (hints.get("tokens") or set()))
    if hints.get("wants_singing") and cand.get("has_melody"):
        score += 2.2
    if hints.get("wants_speech") and len(toks) >= 5 and cand.get("transcript") != "[Đoạn hát / nhạc nổi bật]":
        score += 0.8
    if hints.get("wants_laughter") and _LAUGH_RE.search(_strip_vi_accents(cand.get("transcript") or "")):
        score += 1.2
    return round(score, 2)


def find_golden_moments(
    ordered_clips: list[dict[str, Any]],
    intel_by_path: dict[str, dict[str, Any]],
    topic_note: str,
    *,
    max_moments: int = 2,
    ai_selector_fn: Callable[[str], str] | None = None,
) -> list[dict[str, Any]]:
    """Locate up to `max_moments` must-keep golden moments matching user's topic_note."""
    note = str(topic_note or "").strip()
    if not note or not ordered_clips or not intel_by_path:
        return []
    hints = extract_must_keep_hints(note)
    if not hints.get("active"):
        return []

    all_cands: list[dict[str, Any]] = []
    for clip in ordered_clips:
        ap = str(clip.get("abs_path") or "")
        intel = intel_by_path.get(ap)
        if not isinstance(intel, dict):
            continue
        all_cands.extend(_build_clip_candidates(clip, intel, hints))

    if not all_cands:
        return []

    for cand in all_cands:
        cand["score"] = _score_candidate(cand, hints)
        cand["reason"] = ""

    ai_picked_ids: dict[int, str] = {}
    if callable(ai_selector_fn) and len(all_cands) >= 2:
        ranked_for_ai = sorted(all_cands, key=lambda c: (-c["score"], c["order"], c["start_sec"]))[:18]
        lines = [
            f"[{i + 1}] {c['rel_path']} {c['start_sec']:.1f}-{c['end_sec']:.1f}s"
            f"{' [CO HAT/NHAC]' if c['has_melody'] else ''}: \"{c['transcript'][:180]}\""
            for i, c in enumerate(ranked_for_ai)
        ]
        prompt = (
            "Tìm tối đa 2 khoảnh khắc (ID số) khớp NHẤT với yêu cầu giữ lại trong mô tả dưới đây.\n"
            f"Mô tả người dùng: {hints['raw_clause']}\n"
            "Danh sách ứng viên:\n" + "\n".join(lines) + "\n"
            'Chỉ trả về JSON: {"picks": [{"id": 1, "reason": "lý do ngắn <= 50 ký tự"}]}'
        )
        try:
            raw = ai_selector_fn(prompt) or ""
            m_json = re.search(r"\{.*\}", raw, re.S)
            if m_json:
                data = json.loads(m_json.group(0))
                for p in (data.get("picks") or [])[:max_moments]:
                    if not isinstance(p, dict):
                        continue
                    idx = int(p.get("id") or 0) - 1
                    if 0 <= idx < len(ranked_for_ai):
                        orig_idx = all_cands.index(ranked_for_ai[idx])
                        ai_picked_ids[orig_idx] = str(p.get("reason") or "Khớp mô tả điểm nhấn").strip()[:60]
                        all_cands[orig_idx]["score"] = round(all_cands[orig_idx]["score"] + 5.0, 2)
        except Exception:
            pass

    min_score = 2.2 if not ai_picked_ids else 1.5
    hint_tokens = hints.get("tokens") or set()
    hint_bigrams = hints.get("bigrams") or set()
    early_cutoff = max(2, int(len(ordered_clips) * 0.25)) if (len(ordered_clips) >= 6 and max_moments >= 2) else 0
    early_chosen = 0
    chosen: list[dict[str, Any]] = []
    for idx, cand in sorted(enumerate(all_cands), key=lambda kv: (-kv[1]["score"], kv[1]["order"], kv[1]["start_sec"])):
        if cand["score"] < min_score:
            continue
        if not ai_picked_ids and not cand.get("has_melody"):
            c_toks = _norm_tokens(cand.get("transcript") or "")
            c_tok_set = set(c_toks)
            c_bigrams = {f"{c_toks[i]} {c_toks[i + 1]}" for i in range(len(c_toks) - 1)}
            if not ((c_tok_set & hint_tokens) or (c_bigrams & hint_bigrams)):
                continue
        if early_cutoff > 0 and int(cand.get("order") or 0) <= early_cutoff and early_chosen >= 1:
            continue
        if any(
            c["abs_path"] == cand["abs_path"]
            and not (cand["end_sec"] <= c["start_sec"] + 0.5 or cand["start_sec"] >= c["end_sec"] - 0.5)
            for c in chosen
        ):
            continue
        reason = ai_picked_ids.get(idx) or (
            "Khớp lời thoại + đoạn hát/nhạc theo mô tả"
            if (cand["has_melody"] and hints.get("wants_singing"))
            else "Khớp từ khóa khoảnh khắc đắt giá"
        )
        chosen.append({
            "order": cand["order"],
            "abs_path": cand["abs_path"],
            "rel_path": cand["rel_path"],
            "start_sec": cand["start_sec"],
            "end_sec": cand["end_sec"],
            "duration_sec": cand["duration_sec"],
            "transcript": cand["transcript"],
            "reason": reason,
            "score": cand["score"],
            "has_melody": bool(cand["has_melody"]),
            "must_keep": True,
        })
        if early_cutoff > 0 and int(cand.get("order") or 0) <= early_cutoff:
            early_chosen += 1
        if len(chosen) >= max_moments:
            break

    chosen.sort(key=lambda x: (x["order"], x["start_sec"]))
    return chosen
