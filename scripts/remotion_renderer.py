#!/usr/bin/env python3
"""Headless Remotion Hybrid Graphic Renderer & Props Builder."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "scripts"))

from audio_bgm import ensure_royalty_free_bgm_library
from project_manager import get_project_root
import style_dna as _style_dna_mod
from style_dna import (
    DIR_READY,
    DIR_WORKSPACE,
    FILE_STYLE_DNA,
    _assign_camera_motion,
    _brief_mentions_haircare,
    _extract_feature_pill_from_text,
    _is_legacy_shampoo_pill,
    ensure_words_json_from_srt,
    load_brand_brief,
    load_script_options,
    load_style_dna,
    repair_subtitles_and_beats,
    update_style_dna,
)

DIR_ASSETS = ROOT_DIR / "assets"
DIR_CLIPS = DIR_READY / "01_clips"
PROJECT_ROOT_DIR = get_project_root()
DIR_OUTPUT = PROJECT_ROOT_DIR / "05_output"
DIR_ASSETS_AUDIO = ROOT_DIR / "06_assets_audio"
DIR_ASSETS_BGM = DIR_ASSETS_AUDIO / "bgm"
DIR_REMOTION = ROOT_DIR / "remotion_studio"
DIR_REMOTION_PUBLIC = DIR_REMOTION / "public"
DIR_REMOTION_WS = DIR_REMOTION_PUBLIC / "workspace"

FILE_TTS_WAV = DIR_READY / "02_giong_doc_ai.wav"
FILE_TTS_SRT = DIR_READY / "03_phu_de.srt"
FILE_WORDS_JSON = DIR_READY / "03_words.json"
FILE_CLIPS_MANIFEST = DIR_READY / "clips_manifest.json"
FILE_DIRECTOR_PLAN = DIR_WORKSPACE / "director_plan.json"
FILE_HOOK_CTA_MD = DIR_WORKSPACE / "openreel_hook_cta.md"
FILE_EDIT_PLAN = DIR_WORKSPACE / "edit_plan.json"
FILE_REMOTION_PROPS = DIR_WORKSPACE / "remotion_props.json"
FILE_PREVIEW_FRAMES_DIR = DIR_WORKSPACE / "render_preview_frames"
FILE_DEFAULT_OUTPUT = DIR_OUTPUT / "final_tiktok.mp4"


def refresh_project_paths(project_root: Path | None = None) -> Path:
    global PROJECT_ROOT_DIR, DIR_WORKSPACE, DIR_READY, DIR_CLIPS, DIR_OUTPUT
    global FILE_STYLE_DNA, FILE_TTS_WAV, FILE_TTS_SRT, FILE_WORDS_JSON
    global FILE_CLIPS_MANIFEST, FILE_DIRECTOR_PLAN, FILE_HOOK_CTA_MD
    global FILE_EDIT_PLAN, FILE_REMOTION_PROPS, FILE_PREVIEW_FRAMES_DIR, FILE_DEFAULT_OUTPUT
    PROJECT_ROOT_DIR = _style_dna_mod.refresh_project_paths(project_root)
    DIR_WORKSPACE = _style_dna_mod.DIR_WORKSPACE
    DIR_READY = _style_dna_mod.DIR_READY
    FILE_STYLE_DNA = _style_dna_mod.FILE_STYLE_DNA
    DIR_CLIPS = DIR_READY / "01_clips"
    DIR_OUTPUT = PROJECT_ROOT_DIR / "05_output"
    FILE_TTS_WAV = DIR_READY / "02_giong_doc_ai.wav"
    FILE_TTS_SRT = DIR_READY / "03_phu_de.srt"
    FILE_WORDS_JSON = DIR_READY / "03_words.json"
    FILE_CLIPS_MANIFEST = DIR_READY / "clips_manifest.json"
    FILE_DIRECTOR_PLAN = DIR_WORKSPACE / "director_plan.json"
    FILE_HOOK_CTA_MD = DIR_WORKSPACE / "openreel_hook_cta.md"
    FILE_EDIT_PLAN = DIR_WORKSPACE / "edit_plan.json"
    FILE_REMOTION_PROPS = DIR_WORKSPACE / "remotion_props.json"
    FILE_PREVIEW_FRAMES_DIR = DIR_WORKSPACE / "render_preview_frames"
    FILE_DEFAULT_OUTPUT = DIR_OUTPUT / "final_tiktok.mp4"
    return PROJECT_ROOT_DIR


def find_npx() -> str:
    for cand in ("npx.cmd", "npx"):
        found = shutil.which(cand)
        if found:
            return found
    raise FileNotFoundError("Không tìm thấy `npx` / Node.js trong PATH.")


def find_browser_executable() -> str | None:
    """Resolve system Chrome or Edge executable to avoid Remotion chrome-headless-shell EFTYPE on Windows."""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            return cand
    for bin_name in ("chrome", "google-chrome", "msedge", "chromium"):
        found = shutil.which(bin_name)
        if found:
            return found
    return None


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if exe:
        return exe
    winget_root = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"))
    if winget_root.exists():
        for cand in winget_root.rglob("ffmpeg.exe"):
            return str(cand)
    raise FileNotFoundError("Không tìm thấy ffmpeg.")


def find_ffprobe() -> str:
    exe = shutil.which("ffprobe") or shutil.which("ffprobe.exe")
    if exe:
        return exe
    winget_root = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"))
    if winget_root.exists():
        for cand in winget_root.rglob("ffprobe.exe"):
            return str(cand)
    raise FileNotFoundError("Không tìm thấy ffprobe.")


def probe_duration_sec(media_path: Path) -> float:
    if not media_path.exists():
        return 0.0
    try:
        out = subprocess.check_output(
            [
                find_ffprobe(),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            text=True,
            encoding="utf-8",
            timeout=15,
        ).strip()
        return round(float(out), 3) if out else 0.0
    except Exception:
        return 0.0


def _wrap_two_lines(text: str, max_chars: int = 24) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    words = clean.split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and len(cand) > max_chars and len(lines) < 1:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines[:2]


def tokenize_multicolor_line(
    line: str,
    palette: list[str] | None = None,
    stroke_color: str = "#000000",
    offset: int = 0,
) -> list[dict[str, str]]:
    """Split a Vietnamese line into 2-4 high-contrast colored spans matching @vievie090398 style."""
    colors = palette or ["#FFF380", "#FFFFFF", "#FF4D6D", "#FF9F1C", "#A8DADC", "#95D5B2"]
    # Split on comma boundaries first, else group 2-3 words
    raw_clauses = [c.strip() for c in re.split(r"(?<=,)\s+", line.strip()) if c.strip()]
    chunks: list[str] = []
    if len(raw_clauses) >= 2:
        chunks = raw_clauses
    else:
        words = line.strip().split()
        if len(words) <= 3:
            chunks = [" ".join(words)] if words else []
        else:
            step = 2 if len(words) <= 6 else 3
            for i in range(0, len(words), step):
                chunks.append(" ".join(words[i : i + step]))

    tokens: list[dict[str, str]] = []
    for idx, ch in enumerate(chunks):
        c = colors[(idx + offset) % len(colors)]
        sc = "#FFFFFF" if c.upper() in ("#FF4D6D", "#EF4444", "#E11D48") and idx % 2 == 1 else stroke_color
        tokens.append({"text": ch, "color": c, "strokeColor": sc})
    return tokens


def text_to_callout_lines(
    text: str,
    palette: list[str] | None = None,
    stroke_color: str = "#000000",
) -> list[dict[str, Any]]:
    lines = _wrap_two_lines(text, max_chars=24)
    out: list[dict[str, Any]] = []
    for idx, ln in enumerate(lines):
        out.append({"tokens": tokenize_multicolor_line(ln, palette=palette, stroke_color=stroke_color, offset=idx * 2)})
    return out


def _read_hook_cta_md() -> dict[str, Any]:
    if not FILE_HOOK_CTA_MD.exists():
        return {}
    try:
        raw = FILE_HOOK_CTA_MD.read_text(encoding="utf-8-sig")
        m = re.search(r"```json\s*(\{.*?\})\s*```", raw, flags=re.S)
        if m:
            return json.loads(m.group(1))
    except Exception:
        pass
    return {}


def _infer_floral_parts(
    hook_text: str,
    title: str = "",
    brand_brief: dict[str, Any] | None = None,
    story_mode: bool = False,
) -> tuple[str, str, str]:
    brief = {} if story_mode else (brand_brief or {})
    b_brand = "" if story_mode else str(brief.get("brand") or "").strip()
    raw_info = "" if story_mode else str(brief.get("usps") or brief.get("raw_brief") or "").strip()
    if raw_info:
        first_seg = re.split(r"[\n;]+", raw_info)[0]
        first_seg = re.sub(r"\[[^\]]+\]", " ", first_seg)
        if b_brand:
            first_seg = re.sub(re.escape(b_brand), " ", first_seg, flags=re.I)
        first_seg = re.sub(r"^\s*[\-:|•]+\s*", "", first_seg)
        seg_words = [w for w in re.sub(r"[^\w\sÀ-ỹà-ỹ0-9%+\-]", " ", first_seg).split() if w]
        if seg_words:
            inf_brand = b_brand.upper() if b_brand else seg_words[0].upper()
            split_idx = 5 if (len(seg_words) >= 5 and seg_words[3].lower() in ("trong", "in", "&", "/")) else 4
            inf_prod = " ".join(seg_words[:split_idx]).upper()
            inf_cat = " ".join(seg_words[split_idx : split_idx + 4]).lower() if len(seg_words) > split_idx else "chính hãng deal hời"
            return inf_brand, inf_prod, inf_cat

    if not story_mode:
        combined = f"{title} {hook_text}".lower()
        if "dell" in combined and "laptop" in combined:
            return "LAPTOP", "DELL", "bền mượt giá hời"
    src = hook_text.strip() or title.strip()
    clean = re.sub(r"[^\w\sÀ-ỹà-ỹ0-9-]", " ", src).strip()
    words = [w for w in clean.split() if len(w) > 1]
    if story_mode:
        if len(words) >= 4:
            return "STORY", " ".join(words[:3]).upper(), "nhật ký cảm xúc"
        if len(words) >= 2:
            return "STORY", " ".join(words[:2]).upper(), "khoảnh khắc thật"
        return "STORY", "NHẬT KÝ", "khoảnh khắc đời thường"
    if b_brand and words:
        return b_brand.upper(), " ".join(words[:3]).upper(), "deal hời giỏ hàng"
    if len(words) >= 4:
        return words[0].upper(), " ".join(words[1:4]).upper(), "deal hời giỏ hàng"
    if len(words) >= 2:
        return words[0].upper(), " ".join(words[:2]).upper(), "deal hời giỏ hàng"
    return "DEAL HỜI", "TIKTOK", "giá siêu mềm"


def _link_or_copy(src: Path, dst: Path) -> None:
    """Ưu tiên hardlink (0ms, 0 byte ổ đĩa) trên cùng volume, tự fallback copy2 nếu khác ổ/lỗi quyền."""
    try:
        if dst.exists():
            dst.unlink()
        os.link(src, dst)
        return
    except OSError:
        shutil.copy2(src, dst)


def sync_media_to_remotion_public(
    bgm_track: str | None = None,
    preserve_existing_bgm: bool = False,
) -> dict[str, Any]:
    """Sync workspace media & assets into remotion_studio/public/ for zero-error staticFile() loading."""
    DIR_REMOTION_PUBLIC.mkdir(parents=True, exist_ok=True)
    pub_assets = DIR_REMOTION_PUBLIC / "assets"
    for sub in ("fonts", "stickers", "emojis", "animated_stickers", "lottie_stickers", "overlays"):
        src_sub = DIR_ASSETS / sub
        dst_sub = pub_assets / sub
        dst_sub.mkdir(parents=True, exist_ok=True)
        if src_sub.exists():
            src_names = {f.name for f in src_sub.iterdir() if f.is_file()}
            for old_dst in dst_sub.iterdir():
                if old_dst.is_file() and old_dst.name not in src_names:
                    old_dst.unlink(missing_ok=True)
            for f in src_sub.iterdir():
                if f.is_file():
                    dst_f = dst_sub / f.name
                    if not dst_f.exists() or dst_f.stat().st_size != f.stat().st_size:
                        _link_or_copy(f, dst_f)
    lottie_js = DIR_ASSETS / "lottie.min.js"
    if lottie_js.exists():
        dst_ljs = pub_assets / "lottie.min.js"
        if not dst_ljs.exists() or dst_ljs.stat().st_size != lottie_js.stat().st_size:
            _link_or_copy(lottie_js, dst_ljs)

    ws_clips_dir = DIR_REMOTION_WS / "clips"
    ws_audio_dir = DIR_REMOTION_WS / "audio"
    ws_clips_dir.mkdir(parents=True, exist_ok=True)
    ws_audio_dir.mkdir(parents=True, exist_ok=True)

    # Clear stale clips before syncing active 01_clips
    for old in ws_clips_dir.glob("*.mp4"):
        old.unlink()

    synced_clips: list[str] = []
    if DIR_CLIPS.exists():
        for mp4 in sorted(DIR_CLIPS.glob("*.mp4")):
            _link_or_copy(mp4, ws_clips_dir / mp4.name)
            synced_clips.append(f"workspace/clips/{mp4.name}")

    # Clear stale voice.wav before syncing active project's 02_giong_doc_ai.wav
    pub_voice = ws_audio_dir / "voice.wav"
    if pub_voice.exists():
        pub_voice.unlink()

    voice_rel = ""
    if FILE_TTS_WAV.exists():
        _link_or_copy(FILE_TTS_WAV, pub_voice)
        voice_rel = "workspace/audio/voice.wav"

    bgm_rel = ""
    _existing_bgms = (
        [p for p in sorted(ws_audio_dir.glob("bgm.*")) if p.is_file() and p.stat().st_size > 0]
        if (preserve_existing_bgm and not bgm_track)
        else []
    )
    if _existing_bgms:
        bgm_rel = f"workspace/audio/{_existing_bgms[0].name}"
    else:
        for old_bgm in ws_audio_dir.glob("bgm.*"):
            old_bgm.unlink(missing_ok=True)
        ensure_royalty_free_bgm_library()
        if DIR_ASSETS_BGM.exists():
            bgm_files = [
                p for p in sorted(DIR_ASSETS_BGM.iterdir())
                if p.is_file() and p.suffix.lower() in (".wav", ".mp3", ".m4a")
            ]
            chosen_bgm = None
            if bgm_track:
                cand = DIR_ASSETS_BGM / Path(bgm_track).name
                if cand.exists() and cand.is_file():
                    chosen_bgm = cand
            if chosen_bgm is None:
                for pref_name in ("bgm_upbeat_tiktok.wav", "bgm_chill_lofi.wav", "bgm_flash_sale.wav"):
                    pref_p = DIR_ASSETS_BGM / pref_name
                    if pref_p.exists():
                        chosen_bgm = pref_p
                        break
            if chosen_bgm is None and bgm_files:
                custom = [p for p in bgm_files if p.name != "bgm_upbeat_default.wav"]
                chosen_bgm = custom[0] if custom else bgm_files[0]
            if chosen_bgm:
                bgm_name = f"bgm{chosen_bgm.suffix.lower()}"
                _link_or_copy(chosen_bgm, ws_audio_dir / bgm_name)
                bgm_rel = f"workspace/audio/{bgm_name}"

    sfx_map: dict[str, str] = {}
    if DIR_ASSETS_AUDIO.exists():
        src_sfx_names = {src.name for src in DIR_ASSETS_AUDIO.glob("sfx_*.wav")}
        for old_sfx in ws_audio_dir.glob("sfx_*.wav"):
            if old_sfx.name not in src_sfx_names:
                old_sfx.unlink(missing_ok=True)
        for src in sorted(DIR_ASSETS_AUDIO.glob("sfx_*.wav")):
            dst_sfx = ws_audio_dir / src.name
            if not dst_sfx.exists() or dst_sfx.stat().st_size != src.stat().st_size:
                _link_or_copy(src, dst_sfx)
            sfx_map[src.name] = f"workspace/audio/{src.name}"

    return {
        "clips": synced_clips,
        "voice": voice_rel,
        "bgm": bgm_rel,
        "sfx": sfx_map,
    }


def _slug_ascii(text: str, max_len: int = 24) -> str:
    norm = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    ascii_str = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    words = re.findall(r"[A-Za-z0-9]+", ascii_str)
    joined = "".join(w[:1].upper() + w[1:] for w in words if w)
    return (joined or "SanPham")[:max_len]


SHORT_OUTPUT_STYLES = {
    "kinetic_pop", "flash_deal_banner", "koc_authentic",
    "before_after_card", "magazine_split", "neon_pulse",
}


def short_output_style(render_engine: str, innovation_preset: str) -> str:
    if render_engine == "remotion_classic":
        return "classic_dna"
    if render_engine == "remotion_innovation":
        return innovation_preset if innovation_preset in SHORT_OUTPUT_STYLES else "kinetic_pop"
    return ""


def _short_composition_id(props: dict[str, Any]) -> str:
    return "TikTokInnovation" if props.get("renderEngine") == "remotion_innovation" else "TikTokVideo"


def _comparison_pair(sources: list[tuple[str, str]]) -> dict[str, str] | None:
    """Only pair explicitly marked clips with the same base name."""
    pairs: dict[str, dict[str, tuple[str, str]]] = {}
    for clip_id, source in sources:
        path = Path(source)
        marked = re.fullmatch(r"(.+?)(?:\s*\[(truoc|sau|trước|before|after)\]|_(truoc|sau|before|after))", path.stem, re.IGNORECASE)
        if not marked:
            continue
        name, bracket_tag, suffix_tag = marked.groups()
        tag = bracket_tag or suffix_tag
        role = "afterId" if tag.casefold() in ("sau", "after") else "beforeId"
        pair = pairs.setdefault(name.strip().casefold(), {})
        # Repeated cuts of the same source are fine. Conflicting sources are ambiguous.
        if role in pair and pair[role][1] != source:
            pair[role] = ("", "")
        else:
            pair.setdefault(role, (clip_id, source))
    for pair in pairs.values():
        if pair.get("beforeId", ("", ""))[0] and pair.get("afterId", ("", ""))[0]:
            return {role: entry[0] for role, entry in pair.items()}
    return None


def resolve_script_named_output_path(
    total_duration: float | None = None, output_style: str = "",
) -> tuple[Path, dict[str, Any]]:
    """Build a script-identifiable output filename in 05_output/ matching the chosen script option."""
    bundle = load_script_options()
    brief = load_brand_brief()
    options = bundle.get("options") if isinstance(bundle.get("options"), list) else []
    sel_id = str(bundle.get("selected_id") or (options[0].get("id") if options else "opt1"))
    chosen = next((o for o in options if o.get("id") == sel_id), options[0] if options else None)

    num_m = re.search(r"(\d+)", sel_id)
    kb_tag = f"KB{num_m.group(1)}" if num_m else "KB1"
    angle_raw = str((chosen or {}).get("angle") or (chosen or {}).get("title") or "NoiDau")
    angle_slug = _slug_ascii(angle_raw, 22)
    brand_slug = _slug_ascii(str(brief.get("brand") or "TikTokShop"), 18)
    dur_int = max(5, int(round(float(total_duration or brief.get("target_duration_sec") or 30.0))))

    style_suffix = f"_{output_style}" if output_style in SHORT_OUTPUT_STYLES or output_style == "classic_dna" else ""
    filename = f"tiktok_{kb_tag}_{angle_slug}_{brand_slug}_{dur_int}s{style_suffix}.mp4"
    label = (
        f"{kb_tag}: {(chosen or {}).get('title') or angle_raw}"
        if chosen
        else f"{kb_tag}: Kịch bản hiện tại ({dur_int}s)"
    )
    meta = {
        "selected_id": sel_id,
        "kb_tag": kb_tag,
        "title": str((chosen or {}).get("title") or label),
        "angle": angle_raw,
        "hook_badge": str((chosen or {}).get("hook_badge") or "").strip(),
        "cta_text": str((chosen or {}).get("cta_text") or "").strip(),
        "duration_sec": dur_int,
        "output_filename": filename,
        "label": label,
    }
    return DIR_OUTPUT / filename, meta


THEME_CALLOUT_PALETTES: dict[str, list[str]] = {
    "floral_rose": ["#FFF380", "#FFFFFF", "#FF4D6D", "#FF9F1C", "#A8DADC", "#95D5B2"],
    "fresh_mint": ["#67E8F9", "#FFFFFF", "#34D399", "#A7F3D0", "#38BDF8", "#FDE047"],
    "flash_gold": ["#FFE500", "#FFFFFF", "#FB7185", "#F97316", "#FEF08A", "#34D399"],
    "luxury_dark": ["#FDE68A", "#FFFFFF", "#FBBF24", "#E2E8F0", "#F59E0B", "#94A3B8"],
    "ribbon_sticker": ["#FFFFFF", "#FFE500", "#FF4D6D", "#38BDF8", "#34D399", "#F472B6"],
}


_SHORT_STICKER_KW_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (("đừng mua", "cảnh báo", "lưu ý", "nhầm", "lỗi", "đừng"), "26a1", "⚡"),
    (("giỏ hàng", "góc trái", "chốt đơn", "chốt", "đặt", "mua"), "1f6d2", "🛒"),
    (("deal", "giảm", "sale", "freeship", "hời", "rẻ"), "1f525", "🔥"),
    (("tiền", "giá", "tiết kiệm", "ví", "chi phí"), "1f4b8", "💸"),
    (("sốc", "bất ngờ", "ngờ", "wao", "wow", "trời"), "1f62e", "😮"),
    (("đẹp", "xịn", "mượt", "thơm", "sạch", "lung linh"), "2728", "✨"),
    (("đỉnh", "xuất sắc", "mê", "ưng"), "1f929", "🤩"),
    (("mẹo", "bí mật", "cách", "chỉ", "hướng dẫn"), "1f4a1", "💡"),
    (("mềm", "mịn", "ẩm", "dưỡng", "thấm", "nước"), "1f4a7", "💧"),
    (("sang", "cao cấp", "chính hãng", "xịn xò", "lấp lánh"), "1f48e", "💎"),
    (("bền", "chắc", "khỏe", "cứng cáp", "dày dặn"), "1f4aa", "💪"),
    (("test", "thử", "so sánh", "kiểm tra", "đối chiếu"), "1f440", "👀"),
    (("chuẩn", "đúng", "chất lượng", "100%", "ổn áp"), "1f4af", "💯"),
    (("tập trung", "điểm nhấn", "chìa khóa", "nhắm"), "1f3af", "🎯"),
    (("ngon", "béo", "giòn", "thử món", "đã miệng"), "1f60b", "😋"),
    (("mùi", "hoa", "hương", "nhẹ nhàng", "thư giãn"), "1f338", "🌸"),
    (("yêu", "thích", "chân ái", "tuyệt"), "2764_fe0f", "❤️"),
    (("tốt", "ok", "nên dùng", "recommend", "đáng"), "1f44d", "👍"),
    (("cười", "hài", "vui", "lầy", "cà khịa"), "1f602", "😂"),
    (("gọn", "nhanh", "tiện", "xong ngay", "tức thì"), "1f680", "🚀"),
    (("quà", "tặng", "kèm", "combo", "fullbox"), "1f381", "🎁"),
    (("nổi bật", "top", "best", "bán chạy", "số một"), "1f451", "👑"),
    (("nổ", "bùng nổ", "khác biệt", "lột xác"), "1f4a5", "💥"),
    (("đặc biệt", "cực kỳ", "siêu", "thần thánh"), "1f31f", "🌟"),
]


def _build_product_proof_card(
    brand_brief: dict[str, Any] | None,
    *,
    is_story_or_vlog: bool,
    total_duration: float,
    content_vibe: str = "",
    banned_list: list[str] | None = None,
    ai_proof_usps: list[str] | None = None,
    ai_proof_badge: str = "",
) -> dict[str, Any]:
    """Build a compact 2-3s mid-clip ProductProofCard strictly from confirmed brief facts."""
    if is_story_or_vlog or total_duration < 10.5 or not isinstance(brand_brief, dict):
        return {"enabled": False, "productName": "", "usps": [], "startSec": 0.0, "endSec": 0.0}
    prod = str(brand_brief.get("product_name") or brand_brief.get("product_line") or "").strip()
    brand = str(brand_brief.get("brand") or "").strip()
    name = (f"{brand} {prod}".strip() if (brand and prod and brand.lower() not in prod.lower()) else (prod or brand))[:42]
    if isinstance(ai_proof_usps, (list, tuple)) and any(str(u or "").strip() for u in ai_proof_usps):
        raw_usps = [str(u).strip() for u in ai_proof_usps if str(u or "").strip()]
    else:
        raw_usps = (
            brand_brief.get("key_selling_points")
            or brand_brief.get("usps")
            or brand_brief.get("highlights")
            or brand_brief.get("product_line")
            or []
        )
    if isinstance(raw_usps, str):
        raw_usps = [u.strip() for u in re.split(r"[\n;|]+", raw_usps) if u.strip()]
    usps = [str(u).strip()[:48] for u in raw_usps if str(u).strip()][:2]
    clean_ai_badge = str(ai_proof_badge or "").strip()[:28]
    if banned_list:
        name = _style_dna_mod.sanitize_banned_text(name, banned_words=banned_list).strip()
        usps = [_style_dna_mod.sanitize_banned_text(u, banned_words=banned_list).strip() for u in usps if u]
        usps = [u for u in usps if u]
        if clean_ai_badge:
            clean_ai_badge = _style_dna_mod.sanitize_banned_text(clean_ai_badge, banned_words=banned_list).strip()
    if not name or not usps:
        return {"enabled": False, "productName": "", "usps": [], "startSec": 0.0, "endSec": 0.0}
    st = round(max(4.5, total_duration * 0.34), 2)
    card_dur = 2.4 if total_duration < 20.5 else 3.2
    en = round(min(total_duration - 4.2, st + card_dur), 2)
    if en - st < 1.8:
        return {"enabled": False, "productName": "", "usps": [], "startSec": 0.0, "endSec": 0.0}
    identity = _style_dna_mod.get_short_vibe_channel_identity(content_vibe) if not is_story_or_vlog else {}
    badge_map = {
        "shop_truth_bomb": "🚨 ĐIỂM CẦN BIẾT",
        "shop_result_first": "⚡ KẾT QUẢ THỰC TẾ",
        "shop_compare_test": "🧪 ĐỐI CHIẾU THỰC TẾ",
        "shop_pain_solution": "💡 GIẢI PHÁP GỌN NHẸ",
    }
    return {
        "enabled": True,
        "badge": clean_ai_badge or identity.get("badge") or badge_map.get(content_vibe, "✓ ĐIỂM NỔI BẬT"),
        "productName": name,
        "usps": usps,
        "startSec": st,
        "endSec": en,
        "accentColor": identity.get("accent") or "#FACC15",
    }


_AE_DANGLING_TAIL = {"TRÊN", "DƯỚI", "VÀ", "CỦA", "VỚI", "CHO", "LÀ", "ĐỂ", "Ở", "TẠI", "TRONG", "MÀ", "THÌ", "HAY", "HOẶC"}


def _short_ae_clean_headline(raw: str, fallback: str, max_len: int = 22) -> str:
    txt = re.sub(r"[^\w\sÀ-ỹà-ỹ0-9%+\-!]", " ", str(raw or "")).strip()
    txt = re.sub(r"\s+", " ", txt)
    if not txt:
        return fallback
    words = txt.split()
    picked: list[str] = []
    cur_len = 0
    for w in words:
        add = len(w) + (1 if picked else 0)
        if picked and cur_len + add > max_len:
            break
        picked.append(w)
        cur_len += add
    while len(picked) > 2 and picked[-1].upper().rstrip("!") in _AE_DANGLING_TAIL:
        picked.pop()
    return (" ".join(picked) or fallback).upper()


def _build_short_ae_cutout_events(
    clip_items: list[dict[str, Any]],
    callouts: list[dict[str, Any]],
    brand_brief: dict[str, Any] | None,
    total_duration: float,
    *,
    is_story_or_vlog: bool = False,
    banned_list: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Generate up to 2 real IS-Net AI cutout AE moments (magazine_cover + split_cutout) for short videos."""
    if not clip_items or total_duration < 11.0:
        return []
    try:
        import numpy as np
        from PIL import Image
        import ae_motion_fx
        import sticker_background
    except Exception:
        return []

    out_dir = DIR_REMOTION_WS / "ae_short"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_f in out_dir.glob("ae_short_*"):
        old_f.unlink(missing_ok=True)

    brief = brand_brief if isinstance(brand_brief, dict) else {}
    brand_raw = str(brief.get("brand") or "").strip()
    prod_raw = str(brief.get("product_line") or brief.get("product_name") or "").strip()
    mid_callouts = [
        c for c in (callouts or [])
        if isinstance(c, dict) and str(c.get("id") or "").startswith("callout_mid_")
    ]

    def _callout_text(co: dict[str, Any]) -> str:
        parts = []
        for ln in co.get("lines") or []:
            for tk in ln.get("tokens") or []:
                t = str(tk.get("text") or "").strip()
                if t:
                    parts.append(t)
        return " ".join(parts).strip()

    def _sanitize_hl(val: str, fb: str) -> str:
        cleaned = _short_ae_clean_headline(val, fb, max_len=22)
        if banned_list:
            cleaned = _style_dna_mod.sanitize_banned_text(cleaned, banned_words=banned_list).strip() or fb
        return cleaned

    hl_mag = _sanitize_hl(
        (brand_raw if (brand_raw and not is_story_or_vlog) else "")
        or (_callout_text(mid_callouts[0]) if mid_callouts else ""),
        "CỰC PHẨM" if not is_story_or_vlog else "ICONIC",
    )
    hl_split = _sanitize_hl(
        (_callout_text(mid_callouts[1]) if len(mid_callouts) > 1 else "")
        or (prod_raw if (prod_raw and not is_story_or_vlog) else "")
        or (_callout_text(mid_callouts[0]) if mid_callouts else ""),
        "CHỐT NGAY!" if not is_story_or_vlog else "CỰC CHÁY!",
    )

    cutout_dur = 1.7 if total_duration < 20.5 else 2.0
    slots = [
        ("magazine_cover", round(min(max(4.4, total_duration * 0.25), total_duration - 6.8), 2), cutout_dur, hl_mag, "#FACC15", "#38BDF8"),
        ("split_cutout", round(min(max(total_duration * 0.62, 10.5), total_duration - 5.8), 2), cutout_dur, hl_split, "#FDE047", "#38BDF8"),
    ]
    events: list[dict[str, Any]] = []
    for idx, (kind, target_t, dur_s, headline, accent, secondary) in enumerate(slots):
        if any(abs(target_t - float(ev["atSec"])) < 4.0 for ev in events):
            continue
        # Find the clip covering target_t (or closest clip >= 0.8s)
        chosen = None
        for cl in clip_items:
            st = float(cl.get("startInTimeline") or 0.0)
            du = float(cl.get("duration") or 0.0)
            if st <= target_t <= st + du and du >= 0.6:
                chosen = cl
                break
        if chosen is None:
            chosen = min(
                clip_items,
                key=lambda cl: abs((float(cl.get("startInTimeline") or 0.0) + float(cl.get("duration") or 0.0) * 0.5) - target_t),
            )
        src_name = Path(str(chosen.get("src") or "")).name
        abs_clip = DIR_CLIPS / src_name
        if not abs_clip.is_file():
            continue
        cl_dur = max(0.5, float(chosen.get("duration") or 1.5))
        sample_candidates = [
            round(min(max(0.15, target_t - float(chosen.get("startInTimeline") or 0.0)), max(0.15, cl_dur - 0.15)), 2),
            round(cl_dur * 0.5, 2),
            round(cl_dur * 0.25, 2),
        ]
        bg_name = f"ae_short_{idx}_{kind}_bg.jpg"
        fg_name = f"ae_short_{idx}_{kind}_fg.png"
        accepted = False
        src_aspect = 0.5625
        face_cy = 48.0
        for s_t in sample_candidates:
            rgb = ae_motion_fx._read_video_frame_rgb(str(abs_clip), s_t, max_dim=1080)
            if rgb is None or rgb.size == 0:
                continue
            h, w = rgb.shape[:2]
            src_aspect = round(float(w) / float(max(1, h)), 4)
            pil_in = Image.fromarray(rgb, mode="RGB").convert("RGBA")
            try:
                fg_rgba, _info = sticker_background.cutout(pil_in, mode="ai")
            except Exception:
                continue
            alpha_arr = np.asarray(fg_rgba.getchannel("A"), dtype=np.uint8)
            fg_ratio = float(np.mean(alpha_arr > 127))
            if not (0.06 <= fg_ratio <= 0.78):
                continue
            Image.fromarray(rgb, mode="RGB").save(out_dir / bg_name, quality=92)
            fg_rgba.save(out_dir / fg_name, optimize=True)
            try:
                yfaces = ae_motion_fx._detect_faces_yunet(rgb, score_thresh=0.6)
                if yfaces:
                    largest_f = max(yfaces, key=lambda f: float(f[2]) * float(f[3]))
                    face_cy = round(min(92.0, max(12.0, ((float(largest_f[1]) + float(largest_f[3]) * 0.5) / float(max(1, h))) * 100.0)), 1)
                else:
                    face_cy = 52.0
            except Exception:
                face_cy = 52.0
            accepted = True
            break
        if accepted:
            issue_label = (f"{brand_raw.upper()} · 2026" if (brand_raw and not is_story_or_vlog) else "ISSUE 2026 · HOT")[:24]
            events.append({
                "id": f"short_ae_{idx}_{kind}",
                "kind": kind,
                "bgSrc": f"workspace/ae_short/{bg_name}",
                "fgSrc": f"workspace/ae_short/{fg_name}",
                "headline": headline,
                "issueText": issue_label,
                "sublabel": "REVIEW HOT" if not is_story_or_vlog else "TWIST",
                "accentColor": accent,
                "secondaryColor": secondary,
                "sourceAspect": src_aspect,
                "faceCy": face_cy,
                "atSec": target_t,
                "durationSec": dur_s,
            })
    return events


def _build_short_ae_typo_events(
    words: list[dict[str, Any]],
    brand_brief: dict[str, Any] | None,
    total_duration: float,
    ae_cutout_events: list[dict[str, Any]],
    *,
    proof_card: dict[str, Any] | None = None,
    is_story_or_vlog: bool = False,
    banned_list: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build 2 AutoSub Typo v2 mixed-font bursts avoiding Hook (0-4s), CTA (last 3.8s), AE cutouts, and proof card."""
    if total_duration < 12.0:
        return []
    blocked: list[tuple[float, float]] = [(0.0, 4.1), (max(4.1, total_duration - 3.9), total_duration + 1.0)]
    for ev in ae_cutout_events or []:
        st = float(ev.get("atSec") or 0.0)
        du = float(ev.get("durationSec") or 2.0)
        blocked.append((st - 0.35, st + du + 0.35))
    if isinstance(proof_card, dict) and proof_card.get("enabled"):
        blocked.append((float(proof_card.get("startSec") or 0.0) - 0.3, float(proof_card.get("endSec") or 0.0) + 0.3))

    def _is_free(st: float, dur: float = 1.6) -> bool:
        en = st + dur
        return all(en <= b0 or st >= b1 for (b0, b1) in blocked)

    def _is_free_outside_cutouts(st: float, dur: float = 1.6) -> bool:
        en = st + dur
        cut_blocks: list[tuple[float, float]] = [(0.0, 3.65), (max(3.65, total_duration - 3.65), total_duration + 1.0)]
        for ev in ae_cutout_events or []:
            e0 = float(ev.get("atSec") or 0.0)
            e1 = e0 + float(ev.get("durationSec") or 1.7)
            cut_blocks.append((e0 - 0.15, e1 + 0.15))
        return all(en <= b0 or st >= b1 for (b0, b1) in cut_blocks)

    def _phrase_at(t_sec: float) -> tuple[str, str]:
        win = [str(w.get("word") or "").strip() for w in (words or []) if t_sec - 0.2 <= float(w.get("start") or 0.0) <= t_sec + 2.1]
        win = [re.sub(r"[^\wÀ-ỹà-ỹ0-9%+\-]", "", x) for x in win if x]
        win = [x for x in win if x]
        if len(win) >= 4:
            return " ".join(win[:2]).upper(), " ".join(win[2:4]).lower()
        if len(win) >= 2:
            return win[0].upper(), " ".join(win[1:]).lower()
        return ("", "")

    brief = brand_brief if isinstance(brand_brief, dict) else {}
    prod_fb = str(brief.get("product_line") or brief.get("brand") or "").strip()
    fallbacks = (
        [("ĐỈNH CHÓP", "coi tới cuối"), ("KHÔNG THỂ", "bỏ qua")]
        if is_story_or_vlog
        else [(f"XỊN TỚI", prod_fb.lower()[:12] if prod_fb else "bất ngờ"), ("CHẤT LƯỢNG", "thấy rõ luôn")]
    )
    presets = [
        ("upper_right", "stacked_script", "#FACC15", 0.44),
        ("mid_left", "script_editorial", "#38BDF8", 0.75),
    ]
    out: list[dict[str, Any]] = []
    typo_dur = 1.6 if total_duration < 20.5 else 1.8
    for idx, (pos_preset, variant, accent, frac) in enumerate(presets):
        ideal = max(3.7, min(total_duration - 4.2, total_duration * frac))
        cand_t = None
        for delta in (0.0, -0.8, 0.8, -1.6, 1.6, -2.5, 2.5, -3.5, 3.5, -4.5, 4.5, 5.5, -5.5):
            t = round(ideal + delta, 2)
            if 3.7 <= t <= total_duration - (typo_dur + 2.6) and _is_free(t, typo_dur):
                cand_t = t
                break
        if cand_t is None:
            continue
        top_t, script_t = _phrase_at(cand_t)
        if not top_t or not script_t:
            top_t, script_t = fallbacks[idx % len(fallbacks)]
        if banned_list:
            top_t = _style_dna_mod.sanitize_banned_text(top_t, banned_words=banned_list).strip() or fallbacks[idx % len(fallbacks)][0]
            script_t = _style_dna_mod.sanitize_banned_text(script_t, banned_words=banned_list).strip() or fallbacks[idx % len(fallbacks)][1]
        out.append({
            "id": f"short_typo_{idx}",
            "topText": top_t[:18],
            "scriptWord": script_t[:18],
            "variant": variant,
            "positionPreset": pos_preset,
            "accentColor": accent,
            "atSec": cand_t,
            "durationSec": typo_dur,
        })
        blocked.append((cand_t - 0.3, cand_t + typo_dur + 0.3))
    if not out and isinstance(proof_card, dict) and proof_card.get("enabled"):
        # Short clip fallback: place AutoSub Typo v2 at mid_right during ProductProofCard (which sits top-left)
        pc_st = float(proof_card.get("startSec") or 0.0)
        cand_t = round(max(3.7, min(total_duration - 4.2, pc_st + 0.25)), 2)
        if _is_free_outside_cutouts(cand_t, 1.6):
            top_t, script_t = _phrase_at(cand_t)
            if not top_t or not script_t:
                top_t, script_t = fallbacks[0]
            if banned_list:
                top_t = _style_dna_mod.sanitize_banned_text(top_t, banned_words=banned_list).strip() or fallbacks[0][0]
                script_t = _style_dna_mod.sanitize_banned_text(script_t, banned_words=banned_list).strip() or fallbacks[0][1]
            out.append({
                "id": "short_typo_mid_right",
                "topText": top_t[:18],
                "scriptWord": script_t[:18],
                "variant": "stacked_script",
                "positionPreset": "mid_right",
                "accentColor": "#FACC15",
                "atSec": cand_t,
                "durationSec": 1.6,
            })
    return out


_SHORT_DIRECTOR_EMOJI_WEBP = {
    "🔥": "assets/animated_stickers/1f525.webp",
    "🤩": "assets/animated_stickers/1f929.webp",
    "😍": "assets/animated_stickers/1f929.webp",
    "😮": "assets/animated_stickers/1f62e.webp",
    "😱": "assets/animated_stickers/1f62e.webp",
    "😲": "assets/animated_stickers/1f62e.webp",
    "💯": "assets/animated_stickers/1f4af.webp",
    "🎉": "assets/animated_stickers/1f389.webp",
    "👍": "assets/animated_stickers/1f44d.webp",
    "✨": "assets/animated_stickers/1f389.webp",
    "🛒": "assets/animated_stickers/1f6d2.webp",
    "👇": "assets/animated_stickers/1f447.webp",
    "😂": "assets/animated_stickers/1f602.webp",
    "🤣": "assets/animated_stickers/1f602.webp",
    "⚡": "assets/animated_stickers/1f525.webp",
    "💎": "assets/animated_stickers/1f4af.webp",
    "❤️": "assets/animated_stickers/1f929.webp",
    "💔": "assets/animated_stickers/1f62e.webp",
    "🚨": "assets/animated_stickers/1f525.webp",
}


def _resolve_short_director_sticker_src(item: dict[str, Any]) -> str:
    em = str(item.get("emoji") or "").strip()
    if em in _SHORT_DIRECTOR_EMOJI_WEBP and (ROOT_DIR / _SHORT_DIRECTOR_EMOJI_WEBP[em]).is_file():
        return _SHORT_DIRECTOR_EMOJI_WEBP[em]
    mood = f"{em} {item.get('mood') or ''} {item.get('label') or ''}".lower()
    if any(k in mood for k in ("fire", "hot", "cháy", "nóng", "cảnh báo", "warn", "gấp")):
        return "assets/animated_stickers/1f525.webp"
    if any(k in mood for k in ("wow", "star", "đỉnh", "xịn", "mê", "mượt", "đẹp")):
        return "assets/animated_stickers/1f929.webp"
    if any(k in mood for k in ("shock", "bất ngờ", "ngỡ", "hết hồn", "plot")):
        return "assets/animated_stickers/1f62e.webp"
    if any(k in mood for k in ("100", "perfect", "chuẩn", "thật", "verify")):
        return "assets/animated_stickers/1f4af.webp"
    if any(k in mood for k in ("party", "chốt", "vui", "yay")):
        return "assets/animated_stickers/1f389.webp"
    if any(k in mood for k in ("like", "good", "tốt", "ok", "duyệt")):
        return "assets/animated_stickers/1f44d.webp"
    return ""


def _enrich_short_sticker_events(
    words: list[dict[str, Any]],
    existing_events: list[dict[str, Any]] | None,
    duration_sec: float,
    *,
    is_shop: bool = True,
    max_events: int = 6,
    min_gap_sec: float = 2.8,
) -> list[dict[str, Any]]:
    """Fill uncovered moments in short videos with context-matched Lottie stickerEvents from word timestamps."""
    events = [dict(e) for e in (existing_events or []) if isinstance(e, dict)]
    if duration_sec < 4.5 or not words or len(events) >= max_events:
        return events

    occupied_starts = [float(e.get("start") or 0.0) for e in events]
    used_stems = {
        Path(str(e.get("stickerAsset") or "")).stem.lower()
        for e in events
        if e.get("stickerAsset")
    }
    safe_end = max(3.0, float(duration_sec) - 1.2)
    idx = 0
    n_words = len(words)
    while idx < n_words and len(events) < max_events:
        w = words[idx]
        st = float(w.get("start") or 0.0)
        if st < 1.2 or st > safe_end:
            idx += 1
            continue
        if any(abs(st - occ) < min_gap_sec for occ in occupied_starts):
            idx += 1
            continue
        phrase_1 = str(w.get("word") or "").strip().lower()
        phrase_2 = f"{phrase_1} {str(words[idx + 1].get('word') or '').strip().lower()}".strip() if idx + 1 < n_words else phrase_1
        matched_stem = ""
        matched_emoji = ""
        for kws, stem, emoji in _SHORT_STICKER_KW_RULES:
            if not is_shop and stem in ("1f6d2", "1f525", "1f4b8"):
                continue
            if stem in used_stems:
                continue
            if any(kw in phrase_2 or kw == phrase_1 for kw in kws):
                matched_stem, matched_emoji = stem, emoji
                break
        if matched_stem:
            side_left = (len(events) % 2) == 1
            events.append({
                "start": round(st, 2),
                "duration": 1.65,
                "emoji": matched_emoji,
                "label": phrase_1[:16],
                "stickerAsset": f"assets/lottie_stickers/{matched_stem}.json",
                "xPct": 0.24 if side_left else 0.76,
                "yPct": 0.26 if (len(events) % 3) != 2 else 0.32,
            })
            occupied_starts.append(st)
            used_stems.add(matched_stem)
        idx += 1

    events.sort(key=lambda item: float(item.get("start") or 0.0))
    return events


def build_remotion_props(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble remotion_props.json from style_dna, brand_brief, voice_beats, director_plan, clips_manifest, and 03_words.json."""
    ov = overrides or {}
    dna = load_style_dna() if FILE_STYLE_DNA.exists() else update_style_dna()
    content_vibe = str(ov.get("content_vibe") or "learned_dna").strip()
    vibe_meta = _style_dna_mod.get_content_vibe_meta(content_vibe)
    short_identity = _style_dna_mod.get_short_vibe_channel_identity(content_vibe) if not vibe_meta.get("is_vlog") else {}
    bgm_track = str(ov.get("bgm_track") or dna.get("bgm_track") or "bgm_upbeat_tiktok.wav")
    if bgm_track in ("bgm_upbeat_tiktok.wav", "auto_ai", "") and short_identity.get("bgm_pool"):
        for _cand_bgm in short_identity["bgm_pool"]:
            if (PROJECT_ROOT_DIR.parent.parent / "06_assets_audio" / "bgm" / _cand_bgm).is_file() or (Path(__file__).resolve().parent.parent / "06_assets_audio" / "bgm" / _cand_bgm).is_file():
                bgm_track = _cand_bgm
                break
    synced = sync_media_to_remotion_public(bgm_track=bgm_track)
    is_story_or_vlog = (
        bool(vibe_meta["is_vlog"])
        or str(ov.get("short_content_mode") or "").strip().lower() == "story_note"
    )
    brand_brief = {} if is_story_or_vlog else load_brand_brief()
    rep_res = repair_subtitles_and_beats()
    words = ensure_words_json_from_srt()

    director_plan: dict[str, Any] = {}
    if FILE_DIRECTOR_PLAN.exists():
        try:
            director_plan = json.loads(FILE_DIRECTOR_PLAN.read_text(encoding="utf-8-sig"))
        except Exception:
            pass

    hook_cfg = _read_hook_cta_md()
    edit_plan: dict[str, Any] = {}
    if FILE_EDIT_PLAN.exists():
        try:
            edit_plan = json.loads(FILE_EDIT_PLAN.read_text(encoding="utf-8-sig"))
        except Exception:
            pass

    # Build clip sequence from clips_manifest or 01_clips
    clip_items: list[dict[str, Any]] = []
    manifest_clips: list[dict[str, Any]] = []
    if FILE_CLIPS_MANIFEST.exists():
        try:
            manifest = json.loads(FILE_CLIPS_MANIFEST.read_text(encoding="utf-8-sig"))
            manifest_clips = manifest.get("clips") or []
        except Exception:
            pass

    plan_clips = edit_plan.get("clips") if isinstance(edit_plan.get("clips"), list) else []
    cursor = 0.0
    comparison_sources: list[tuple[str, str]] = []
    if manifest_clips:
        for idx, mc in enumerate(manifest_clips):
            out_file = Path(str(mc.get("clip") or mc.get("output") or "")).name
            src_rel = f"workspace/clips/{out_file}"
            if not out_file or src_rel not in synced["clips"]:
                continue
            pc = plan_clips[idx] if idx < len(plan_clips) and isinstance(plan_clips[idx], dict) else {}
            dur = float(
                mc.get("actual_duration_sec")
                or mc.get("duration")
                or mc.get("actual_duration")
                or probe_duration_sec(DIR_CLIPS / out_file)
                or 2.5
            )
            spoken = str(mc.get("spoken_text") or pc.get("spoken_text") or "").strip()
            c_callout = str(mc.get("callout_text") or pc.get("callout_text") or "").strip()
            cam_fallback = _assign_camera_motion(idx, max(1, len(manifest_clips)), spoken)

            z_mode = str(mc.get("zoom_mode") or pc.get("zoom_mode") or cam_fallback["zoom_mode"])
            z_from = float(
                mc.get("zoom_from")
                if mc.get("zoom_from") is not None
                else (pc.get("zoom_from") if pc.get("zoom_from") is not None else cam_fallback["zoom_from"])
            )
            z_to = float(
                mc.get("zoom_to")
                if mc.get("zoom_to") is not None
                else (pc.get("zoom_to") if pc.get("zoom_to") is not None else cam_fallback["zoom_to"])
            )
            if abs(z_to - z_from) < 0.08:
                z_from = float(cam_fallback["zoom_from"])
                z_to = float(cam_fallback["zoom_to"])
            pan_x = int(mc.get("pan_x") if mc.get("pan_x") is not None else (pc.get("pan_x") or cam_fallback["pan_x"]))
            pan_y = int(mc.get("pan_y") if mc.get("pan_y") is not None else (pc.get("pan_y") or cam_fallback["pan_y"]))
            trans_type = str(mc.get("transition_type") or pc.get("transition_type") or cam_fallback["transition_type"])
            raw_pill = str(mc.get("feature_pill") or pc.get("feature_pill") or "").strip()
            if not raw_pill or _is_legacy_shampoo_pill(raw_pill, brand_brief):
                f_pill = _extract_feature_pill_from_text(spoken or c_callout, brand_brief, idx)
            else:
                f_pill = raw_pill

            clip_entry: dict[str, Any] = {
                "id": f"clip_{idx+1}",
                "src": src_rel,
                "startInTimeline": round(cursor, 3),
                "duration": round(dur, 3),
                "zoomMode": z_mode,
                "zoomFrom": z_from,
                "zoomTo": z_to,
                "panX": pan_x,
                "panY": pan_y,
                "transitionType": trans_type,
                "featurePill": f_pill,
            }
            beat_idx = mc.get("beat_index") if mc.get("beat_index") is not None else pc.get("beat_index")
            if beat_idx is not None:
                clip_entry["beatIndex"] = int(beat_idx)
            if spoken:
                clip_entry["spokenText"] = spoken
            if c_callout:
                clip_entry["calloutText"] = c_callout
            c_note = str(mc.get("note") or pc.get("note") or "").strip()
            if c_note:
                clip_entry["note"] = c_note
            clip_items.append(clip_entry)
            if dur >= 0.8:
                comparison_sources.append((clip_entry["id"], str(mc.get("source") or "")))
            cursor += dur
    if not clip_items:
        for idx, src_rel in enumerate(synced["clips"]):
            fname = Path(src_rel).name
            dur = probe_duration_sec(DIR_CLIPS / fname) or 2.5
            cam_fb = _assign_camera_motion(idx, max(1, len(synced["clips"])), "")
            clip_items.append(
                {
                    "id": f"clip_{idx+1}",
                    "src": src_rel,
                    "startInTimeline": round(cursor, 3),
                    "duration": round(dur, 3),
                    "zoomMode": cam_fb["zoom_mode"],
                    "zoomFrom": cam_fb["zoom_from"],
                    "zoomTo": cam_fb["zoom_to"],
                    "panX": cam_fb["pan_x"],
                    "panY": cam_fb["pan_y"],
                    "transitionType": cam_fb["transition_type"],
                    "featurePill": _extract_feature_pill_from_text("", brand_brief, idx),
                }
            )
            cursor += dur

    voice_dur = probe_duration_sec(FILE_TTS_WAV) if FILE_TTS_WAV.exists() else 0.0
    # Loop clips gently if total video is shorter than voiceover
    if clip_items and voice_dur > cursor + 0.5:
        base_clips = list(clip_items)
        rep = 0
        while cursor < voice_dur and rep < 20:
            src_c = base_clips[rep % len(base_clips)]
            add_dur = min(src_c["duration"], round(voice_dur - cursor + 0.3, 3))
            if add_dur < 0.5:
                break
            clip_items.append(
                {
                    "id": f"clip_ext_{rep}",
                    "src": src_c["src"],
                    "startInTimeline": round(cursor, 3),
                    "duration": round(add_dur, 3),
                    "zoomMode": "zoom_out" if rep % 2 == 0 else "punch_in",
                    "zoomFrom": 1.18 if rep % 2 == 0 else 1.0,
                    "zoomTo": 1.02 if rep % 2 == 0 else 1.2,
                    "transitionType": "flash",
                    "featurePill": src_c.get("featurePill") or "",
                }
            )
            cursor += add_dur
            rep += 1

    # Deduplicate consecutive featurePill values across clips so badges never repeat awkwardly
    _prev_pill = ""
    for _ci_item in clip_items:
        _cur_p = str(_ci_item.get("featurePill") or "").strip()
        if _cur_p and _cur_p.lower() == _prev_pill.lower():
            _alt_p = str(_ci_item.get("calloutText") or "").strip()
            _ci_item["featurePill"] = _alt_p if (_alt_p and _alt_p.lower() != _prev_pill.lower()) else ""
        if _ci_item.get("featurePill"):
            _prev_pill = str(_ci_item["featurePill"]).strip()

    total_duration = round(max(cursor, voice_dur, 4.0), 3)

    badge_style = str(ov.get("badge_style") or dna.get("badge_style") or "floral_plus_callouts")
    raw_theme = str(ov.get("visual_theme") or dna.get("visual_theme") or "auto")
    named_out_path, selected_meta = resolve_script_named_output_path(total_duration)
    if raw_theme == "auto":
        if short_identity.get("visual_theme") in THEME_CALLOUT_PALETTES:
            resolved_theme = short_identity["visual_theme"]
        else:
            auto_theme_map = {"opt1": "fresh_mint", "opt2": "floral_rose", "opt3": "flash_gold"}
            resolved_theme = auto_theme_map.get(selected_meta.get("selected_id", ""), "floral_rose")
    elif raw_theme in THEME_CALLOUT_PALETTES:
        resolved_theme = raw_theme
    else:
        resolved_theme = "floral_rose"

    def _clean_non_stale(val: Any) -> str:
        txt = str(val or "").strip()
        if not txt:
            return ""
        has_active_brand = bool(str(brand_brief.get("brand") or "").strip())
        if has_active_brand and not _brief_mentions_haircare(brand_brief):
            low = txt.lower()
            if any(k in low for k in ("head", "shoulder", "5in1 tonic", "niacinamide", "menthol", "sạch gàu", "dầu gội", "không cần xả")):
                return ""
        return txt

    brief_hook_fb = "" if is_story_or_vlog else " - ".join(
        p for p in (str(brand_brief.get("brand") or "").strip(), str(brand_brief.get("product_line") or "").strip()) if p
    )
    hook_text = (
        str(ov.get("hook_text") or "").strip()
        or str(selected_meta.get("hook_badge") or "").strip()
        or _clean_non_stale(hook_cfg.get("hook_text"))
        or _clean_non_stale(director_plan.get("best_hook"))
        or brief_hook_fb
        or ("Khoảnh khắc đáng nhớ" if is_story_or_vlog else "Deal hời siêu xịn đừng bỏ lỡ!")
    )
    story_cta_fb = (
        str(vibe_meta.get("cta_default") or "").strip()
        if vibe_meta["is_vlog"]
        else "Lưu lại khoảnh khắc này nhé."
    )
    cta_text = (
        str(ov.get("cta_text") or "").strip()
        or str(selected_meta.get("cta_text") or "").strip()
        or ("" if is_story_or_vlog else str(brand_brief.get("offer_cta") or "").strip())
        or ("" if is_story_or_vlog else _clean_non_stale(hook_cfg.get("cta_text")))
        or _clean_non_stale(director_plan.get("cta_text"))
        or (story_cta_fb if is_story_or_vlog else "Chốt đơn ngay giỏ hàng góc trái 👇")
    )

    palette = list(THEME_CALLOUT_PALETTES.get(resolved_theme) or dna.get("palette") or ["#FFF380", "#FFFFFF", "#FF4D6D"])
    if badge_style == "multicolor_pill" and raw_theme == "auto":
        palette = list(dna.get("palette") or palette)
    hook_y = float(ov.get("hook_y") or hook_cfg.get("hook_y") or dna.get("hook_y") or 0.16)
    subtitle_y = float(ov.get("subtitle_y") or dna.get("subtitle_y") or 0.72)
    subtitle_active_color = str(
        ov.get("subtitle_active_color")
        or short_identity.get("subtitle_active_color")
        or hook_cfg.get("caption_highlight_color")
        or dna.get("subtitle_active_color")
        or "#FFE500"
    )

    fb_dir = director_plan.get("floral_badge") if isinstance(director_plan.get("floral_badge"), dict) else {}
    safe_plan_title = _clean_non_stale(edit_plan.get("title"))
    inf_brand, inf_prod, inf_cat = _infer_floral_parts(
        hook_text,
        safe_plan_title,
        brand_brief=brand_brief,
        story_mode=is_story_or_vlog,
    )
    floral_badge = {
        "enabled": badge_style in ("floral_badge", "floral_plus_callouts"),
        "brand": str(ov.get("brand") or ("" if is_story_or_vlog else brand_brief.get("brand")) or _clean_non_stale(fb_dir.get("brand")) or inf_brand),
        "productLine": str(ov.get("product_line") or ("" if is_story_or_vlog else brand_brief.get("product_line")) or _clean_non_stale(fb_dir.get("product_line")) or inf_prod),
        "category": str(ov.get("category") or ("" if is_story_or_vlog else brand_brief.get("category")) or _clean_non_stale(fb_dir.get("category")) or inf_cat),
        "brandColor": "#FFFFFF",
        "productColor": "#38BDF8",
        "categoryColor": "#FFF380",
        "accentStrokeColor": "#BE185D",
        "outerStrokeColor": "#FFFFFF",
        "start": 0.0,
        "end": round(min(4.0, total_duration * 0.4), 2),
        "y": hook_y,
    }

    # Build multicolor callouts: Hook (0-3.8s), mid-video callouts, and CTA (last 3.5s)
    callouts: list[dict[str, Any]] = [
        {
            "id": "callout_hook",
            "start": 0.1,
            "end": round(min(3.8, total_duration * 0.35), 2),
            "y": hook_y,
            "lines": text_to_callout_lines(hook_text, palette=palette, stroke_color=str(dna.get("stroke_color") or "#000000")),
        }
    ]
    raw_callouts = director_plan.get("callouts") or []
    for ci, c in enumerate(raw_callouts):
        if not isinstance(c, dict):
            continue
        c_text = _clean_non_stale(c.get("text"))
        if not c_text:
            continue
        raw_start = c.get("start") if c.get("start") is not None else c.get("startTime")
        c_start = max(
            4.1 if badge_style == "floral_plus_callouts" else 3.8,
            float(raw_start if raw_start is not None else (5.0 + ci * 4.5)),
        )
        if c.get("end") is not None:
            raw_end = float(c["end"])
        elif c.get("duration") is not None:
            raw_end = c_start + float(c["duration"])
        else:
            raw_end = c_start + 3.0
        c_end = min(total_duration - 3.6, raw_end)
        if c_end - c_start < 1.2:
            continue
        raw_y = float(c.get("y") or 0.17)
        safe_y = round(min(0.24, max(0.14, raw_y)), 2)
        callouts.append(
            {
                "id": f"callout_mid_{ci+1}",
                "start": round(c_start, 2),
                "end": round(c_end, 2),
                "y": safe_y,
                "lines": text_to_callout_lines(c_text, palette=palette, stroke_color=str(dna.get("stroke_color") or "#000000")),
            }
        )

    if is_story_or_vlog:
        cta_text = str(ov.get("cta_text") or story_cta_fb or cta_text)

    cta_start = round(max(4.0, total_duration - 3.6), 2)
    if total_duration > 5.0:
        callouts.append(
            {
                "id": "callout_cta",
                "start": cta_start,
                "end": round(total_duration - 0.1, 2),
                "y": 0.22,
                "lines": text_to_callout_lines(cta_text, palette=["#FFE500", "#FFFFFF", "#34D399"], stroke_color="#000000"),
            }
        )

    sfx_level = str(ov.get("sfx_level") or dna.get("sfx_level") or "subtle").strip().lower()
    if sfx_level not in ("subtle", "balanced", "off"):
        sfx_level = "subtle"

    # Audio SFX events locked to Hook, Beat Callouts, Transitions, and CTA (clean subtle pool, no corny game/bell SFX)
    sfx_events: list[dict[str, Any]] = []
    sfx_map = synced["sfx"]
    if sfx_level != "off":
        id_hook_sfx = short_identity.get("hook_sfx") if not is_story_or_vlog else None
        hook_sfx = (
            (sfx_map.get(id_hook_sfx) if id_hook_sfx else None)
            or (sfx_map.get("sfx_whoosh_impact.wav") if not is_story_or_vlog else None)
            or sfx_map.get("sfx_bubble_pop.wav")
            or sfx_map.get("sfx_pop.wav")
        )
        callout_sfx_pool = [
            k for k in ("sfx_bubble_pop.wav", "sfx_pop.wav", "sfx_sparkle_chime.wav") if sfx_map.get(k)
        ]
        trans_sfx_pool = [
            k for k in ("sfx_swoosh_soft.wav", "sfx_pop.wav") if sfx_map.get(k)
        ]
        vol_scale = 0.72 if sfx_level == "subtle" else 1.0

        if hook_sfx:
            sfx_events.append(
                {"id": "sfx_hook_pop", "src": hook_sfx, "start": 0.08, "duration": 0.48, "volume": round(0.32 * vol_scale, 3)}
            )
        if not is_story_or_vlog and content_vibe == "shop_result_first" and sfx_map.get("sfx_tape_rewind.wav") and total_duration > 7.5:
            sfx_events.append(
                {"id": "sfx_result_rewind", "src": sfx_map["sfx_tape_rewind.wav"], "start": 3.2, "duration": 0.42, "volume": round(0.34 * vol_scale, 3)}
            )

        if sfx_level in ("balanced", "auto") and callout_sfx_pool:
            for ci, co in enumerate(callouts):
                co_id = str(co.get("id") or "")
                co_start = float(co.get("start") or 0.0)
                if co_id.startswith("callout_mid_") and 1.0 < co_start < total_duration - 0.8:
                    chosen_c_sfx = sfx_map[callout_sfx_pool[ci % len(callout_sfx_pool)]]
                    sfx_events.append(
                        {
                            "id": f"sfx_callout_pop_{ci}",
                            "src": chosen_c_sfx,
                            "start": round(co_start, 2),
                            "duration": 0.50,
                            "volume": 0.24,
                        }
                    )

        if trans_sfx_pool and len(clip_items) > 1:
            max_trans = 2 if sfx_level == "subtle" else 5
            trans_added = 0
            for wi, cl in enumerate(clip_items[1:], start=1):
                if trans_added >= max_trans:
                    break
                if (cl.get("transitionType") == "flash" or wi in (1, 3, 5, 7)) and cl["startInTimeline"] < total_duration - 1.0:
                    chosen_t_sfx = sfx_map[trans_sfx_pool[wi % len(trans_sfx_pool)]]
                    sfx_events.append(
                        {
                            "id": f"sfx_whoosh_{wi}",
                            "src": chosen_t_sfx,
                            "start": max(0.0, round(cl["startInTimeline"] - 0.12, 2)),
                            "duration": 0.60,
                            "volume": round(0.26 * vol_scale, 3),
                        }
                    )
                    trans_added += 1

        id_cta_sfx = short_identity.get("cta_sfx") if not is_story_or_vlog else None
        cta_sfx = (
            (sfx_map.get(id_cta_sfx) if id_cta_sfx else None)
            or (sfx_map.get("sfx_cash_register.wav") if not is_story_or_vlog else None)
            or sfx_map.get("sfx_sparkle_chime.wav")
            or sfx_map.get("sfx_bubble_pop.wav")
        )
        if cta_sfx and total_duration > 5.0:
            sfx_events.append(
                {"id": "sfx_cta_chime", "src": cta_sfx, "start": cta_start, "duration": 0.75, "volume": round(0.34 * vol_scale, 3)}
            )
        if sfx_level == "subtle" and len(sfx_events) > 4:
            sfx_events = sfx_events[:3] + [sfx_events[-1]]

    creative_mode = str(ov.get("creative_mode") or dna.get("creative_mode") or "breakthrough_ai")
    camera_intensity = str(ov.get("camera_intensity") or dna.get("camera_intensity") or "dynamic_ai")
    layout_style = str(ov.get("layout_style") or short_identity.get("layout_style") or dna.get("layout_style") or "full")
    color_preset = str(ov.get("color_preset") or short_identity.get("color_preset") or dna.get("color_preset") or "natural")
    render_engine = str(ov.get("render_engine") or dna.get("render_engine") or "remotion_classic")
    innovation_preset = str(ov.get("innovation_preset") or dna.get("innovation_preset") or "kinetic_pop")
    output_style = short_output_style(render_engine, innovation_preset)
    transition_level = str(ov.get("transition_level") or dna.get("transition_level") or "balanced")
    icon_density = str(ov.get("icon_density") or dna.get("icon_density") or "balanced")
    sticker_density = str(ov.get("sticker_density") or dna.get("sticker_density") or "normal")
    disable_flash_shake = ov.get("disable_flash_shake") if ov.get("disable_flash_shake") is not None else dna.get("disable_flash_shake", True)
    named_out_path, selected_meta = resolve_script_named_output_path(total_duration, output_style)
    bgm_vol_val = ov.get("bgm_volume") if ov.get("bgm_volume") is not None else dna.get("bgm_volume")
    aspect_ratio = str(ov.get("aspect_ratio") or dna.get("aspect_ratio") or "9:16").strip()
    if aspect_ratio not in ("9:16", "16:9"):
        aspect_ratio = "9:16"
    target_w, target_h = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
    resolved_wildcard = ov.get("wildcard_spec")
    if not resolved_wildcard and render_engine in ("remotion_innovation", "hyperframes"):
        resolved_wildcard = _style_dna_mod.generate_ai_wildcard_style_spec(
            brand_brief,
            sticker_density=sticker_density,
            icon_density=icon_density,
            content_vibe=content_vibe,
            aspect_ratio=aspect_ratio,
        )
    if innovation_preset == "flash_deal_banner" and isinstance(resolved_wildcard, dict) and not is_story_or_vlog:
        offer = str(brand_brief.get("offer_cta") or "").strip()
        resolved_wildcard = {**resolved_wildcard, "tickerText": offer or brief_hook_fb or "Xem thông tin sản phẩm",
                             "ctaLabel": "Xem sản phẩm"}

    eff_hook_y = float(ov.get("hook_y") if ov.get("hook_y") is not None else hook_y)
    eff_sub_y = float(ov.get("subtitle_y") if ov.get("subtitle_y") is not None else subtitle_y)
    if aspect_ratio == "16:9":
        eff_hook_y = min(eff_hook_y, 0.11)
        eff_sub_y = max(eff_sub_y, 0.82)

    subtitle_lang = str(ov.get("subtitle_lang") or dna.get("subtitle_lang") or "vi").strip().lower()
    if subtitle_lang not in ("vi", "bilingual", "en"):
        subtitle_lang = "vi"
    en_subtitles: list[dict[str, Any]] = []
    words_for_props = [] if bool(ov.get("hide_subtitles")) else words
    if not bool(ov.get("hide_subtitles")) and subtitle_lang in ("bilingual", "en") and FILE_TTS_SRT.exists():
        try:
            srt_raw = FILE_TTS_SRT.read_text(encoding="utf-8-sig")
            srt_blocks = re.split(r"\r?\n\r?\n+", srt_raw.strip())
            parsed_srt: list[tuple[float, float, str]] = []
            for blk in srt_blocks:
                lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
                if len(lines) < 2:
                    continue
                ts_line = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
                if "-->" not in ts_line:
                    continue
                parts = [p.strip() for p in ts_line.split("-->")]
                st_s = _style_dna_mod._srt_ts_to_sec(parts[0])
                en_s = _style_dna_mod._srt_ts_to_sec(parts[1])
                txt_lines = lines[2:] if "-->" in lines[1] else lines[1:]
                vi_txt = re.sub(r"\s+", " ", " ".join(txt_lines).replace("\n", " ")).strip()
                if vi_txt and en_s > st_s:
                    parsed_srt.append((st_s, en_s, vi_txt))
            if parsed_srt:
                en_lines = _style_dna_mod.translate_srt_lines_to_english(
                    [b[2] for b in parsed_srt],
                    cache_dir=DIR_WORKSPACE,
                )
                for (st_s, en_s, _), en_txt in zip(parsed_srt, en_lines):
                    clean_en = str(en_txt or "").strip()
                    if clean_en:
                        en_subtitles.append({"start": round(st_s, 3), "end": round(en_s, 3), "text": clean_en})
                if subtitle_lang == "en" and en_subtitles:
                    en_words: list[dict[str, Any]] = []
                    for item in en_subtitles:
                        tokens = item["text"].split()
                        if not tokens:
                            continue
                        st_s, en_s = float(item["start"]), float(item["end"])
                        dur_s = max(0.15, en_s - st_s)
                        tot_ch = sum(len(t) for t in tokens) or 1
                        cur_t = st_s
                        for ti, tok in enumerate(tokens):
                            share = dur_s * (len(tok) / tot_ch)
                            w_end = en_s if ti == len(tokens) - 1 else round(cur_t + share, 3)
                            en_words.append({"word": tok, "start": round(cur_t, 3), "end": max(round(cur_t + 0.05, 3), w_end)})
                            cur_t = w_end
                    if en_words:
                        words_for_props = en_words
        except Exception:
            pass

    if sticker_density != "off" and isinstance(resolved_wildcard, dict):
        resolved_wildcard = {
            **resolved_wildcard,
            "stickerEvents": _enrich_short_sticker_events(
                words,
                resolved_wildcard.get("stickerEvents"),
                float(total_duration),
                is_shop=not is_story_or_vlog,
                max_events=8 if sticker_density in ("rich", "meme") else 6,
                min_gap_sec=2.3 if sticker_density in ("rich", "meme") else 2.8,
            ),
        }

    props = {
        "title": str(edit_plan.get("title") or ("Vlog Story" if is_story_or_vlog else "TikTok Shop Review")),
        "disclaimerText": str(ov.get("disclaimer_text") or "").strip(),
        "subtitleLang": subtitle_lang,
        "enSubtitles": en_subtitles,
        "durationSec": total_duration,
        "aspectRatio": aspect_ratio,
        "width": target_w,
        "height": target_h,
        "contentVibe": content_vibe,
        "badgeStyle": badge_style,
        "visualTheme": resolved_theme,
        "rawVisualTheme": raw_theme,
        "layoutStyle": layout_style,
        "colorPreset": color_preset,
        "creativeMode": creative_mode,
        "cameraIntensity": camera_intensity,
        "renderEngine": render_engine,
        "innovationPreset": innovation_preset,
        "comparisonPair": _comparison_pair(comparison_sources) if output_style == "before_after_card" else None,
        "flashOffer": "" if is_story_or_vlog else _style_dna_mod.sanitize_banned_text(
            str(brand_brief.get("offer_cta") or "").strip(),
            banned_words=_style_dna_mod.get_effective_banned_words(brand_brief),
        )[:120],
        "transitionLevel": transition_level,
        "iconDensity": icon_density,
        "stickerDensity": sticker_density,
        "overlayEffect": str(ov.get("overlay_effect") or dna.get("overlay_effect") or "auto"),
        "disableFlashShake": bool(disable_flash_shake),
        **({"wildcardSpec": resolved_wildcard} if resolved_wildcard else {}),
        **(
            {
                "mihuBrandIntro": {
                    "enabled": True,
                    "brandName": "MiHu",
                    "headline": str(selected_meta.get("label") or "XEM NGAY!")[:40],
                    "teaserText": "Coi tới cuối mới biết!" if is_story_or_vlog else "Deal xịn + Twist bất ngờ!",
                    "durationSec": 2.6,
                }
            }
            if str(ov.get("overview_mode") or "").strip().lower() == "mihu_brand_intro"
            else {}
        ),
        **(
            {
                "threeDProps": [
                    {
                        "id": "short-3d-hook",
                        "modelId": (
                            "mystery_loupe" if content_vibe == "detective_mystery"
                            else "cyber_mascot" if content_vibe == "vlog_genz"
                            else "heart_fire_burst" if content_vibe == "food_cafe"
                            else "plot_twist_bolt" if is_story_or_vlog
                            else "deal_bag_3d"
                        ),
                        "label": "PLOT TWIST!" if is_story_or_vlog else "DEAL HOT!",
                        "sublabel": "3D FX" if is_story_or_vlog else "3D AFFILIATE",
                        "position": "top-right",
                        "atSec": round(min(max(2.8, total_duration * 0.28), max(2.8, total_duration - 3.0)), 2),
                        "durationSec": 2.4,
                        "accentColor": "#FACC15",
                        "secondaryColor": "#10B981" if not is_story_or_vlog else "#38BDF8",
                    },
                    *(
                        [
                            {
                                "id": "short-3d-cta",
                                "modelId": "gold_trophy" if is_story_or_vlog else "plot_twist_bolt",
                                "label": "ĐỈNH CHÓP!" if is_story_or_vlog else "CHỐT LẸ!",
                                "sublabel": "HIGHLIGHT" if is_story_or_vlog else "FLASH SALE",
                                "position": "top-left",
                                "atSec": round(max(6.2, total_duration * 0.72), 2),
                                "durationSec": 2.2,
                                "accentColor": "#F59E0B",
                                "secondaryColor": "#6366F1",
                            }
                        ]
                        if total_duration >= 14.0
                        else []
                    ),
                ]
            }
            if sticker_density != "off" and bool(ov.get("enable_3d_props", False))
            else {}
        ),
        "selectedScriptId": selected_meta["selected_id"],
        "selectedScriptLabel": selected_meta["label"],
        "outputFilename": named_out_path.name,
        "bgmTrack": bgm_track,
        "transparentBg": False,
        "badgeOnly": False,
        "hookY": eff_hook_y,
        "subtitleY": eff_sub_y,
        "fontHeading": str(ov.get("font_heading") or dna.get("font_heading") or "Baloo 2"),
        "fontBrand": str(dna.get("font_brand") or "Montserrat Black"),
        "fontScript": str(dna.get("font_script") or "Dancing Script"),
        "subtitleActiveColor": subtitle_active_color,
        "floralBadge": floral_badge,
        "callouts": callouts,
        "words": words_for_props,
        "clips": clip_items,
        "voiceSrc": "" if bool(ov.get("mute_voice")) else synced["voice"],
        "bgmSrc": synced["bgm"],
        "bgmVolume": float(bgm_vol_val if bgm_vol_val is not None else 0.16),
        "sfxEvents": sfx_events,
        "sfxLevel": sfx_level,
        "sfxVolume": float(ov.get("sfx_volume") or dna.get("sfx_volume") or 0.42),
    }

    # Global + Brand Banned Words guardrail across all rendered visual text & captions
    banned_list = _style_dna_mod.get_effective_banned_words(brand_brief)
    if sfx_level != "subtle" and isinstance(props.get("threeDProps"), list):
        _p3d_sfx = sfx_map.get("sfx_gasp_pop.wav") or sfx_map.get("sfx_sparkle_chime.wav") or sfx_map.get("sfx_bubble_pop.wav")
        if _p3d_sfx:
            for _pi, _td in enumerate(props["threeDProps"]):
                _at = float(_td.get("atSec") or 0.0)
                if 0.6 < _at < max(1.0, total_duration - 0.8):
                    props["sfxEvents"].append(
                        {"id": f"sfx_3d_pop_{_pi}", "src": _p3d_sfx, "start": round(_at, 2), "duration": 0.55, "volume": 0.28}
                    )
    _dir_proof_usps = ov.get("proof_usps") if isinstance(ov.get("proof_usps"), list) else director_plan.get("proof_usps")
    _dir_proof_badge = str(ov.get("hook_badge_text") or director_plan.get("hook_badge_text") or "")
    props["productCard"] = _build_product_proof_card(
        brand_brief,
        is_story_or_vlog=is_story_or_vlog,
        total_duration=total_duration,
        content_vibe=content_vibe,
        banned_list=banned_list,
        ai_proof_usps=_dir_proof_usps if isinstance(_dir_proof_usps, list) else None,
        ai_proof_badge=_dir_proof_badge,
    )
    if render_engine == "remotion_innovation" and sticker_density != "off" and not bool(ov.get("disable_ae_cutouts")):
        _ae_cutouts = _build_short_ae_cutout_events(
            clip_items,
            callouts,
            brand_brief,
            float(total_duration),
            is_story_or_vlog=is_story_or_vlog,
            banned_list=banned_list,
        )
        props["aeCutoutEvents"] = _ae_cutouts
        # Shift ProductProofCard cleanly out of AE cutout windows if needed
        if _ae_cutouts and isinstance(props.get("productCard"), dict) and props["productCard"].get("enabled"):
            _pc = props["productCard"]
            _pc_st = float(_pc.get("startSec") or 0.0)
            _pc_dur = max(2.2, float(_pc.get("endSec") or 0.0) - _pc_st)
            for _ev in _ae_cutouts:
                _ev_st = float(_ev.get("atSec") or 0.0)
                _ev_en = _ev_st + float(_ev.get("durationSec") or 2.0)
                if not (_pc_st + _pc_dur <= _ev_st - 0.3 or _pc_st >= _ev_en + 0.3):
                    _shifted = round(_ev_en + 0.55, 2)
                    if _shifted + _pc_dur <= total_duration - 3.9:
                        _pc["startSec"] = _shifted
                        _pc["endSec"] = round(_shifted + _pc_dur, 2)
        if _ae_cutouts and sfx_level != "off":
            for _ai, _ev in enumerate(_ae_cutouts):
                _ae_sfx = (
                    sfx_map.get("sfx_camera_shutter.wav")
                    if _ev.get("kind") == "magazine_cover"
                    else (sfx_map.get("sfx_whoosh_impact.wav") or sfx_map.get("sfx_dramatic_boom.wav"))
                )
                if _ae_sfx:
                    props["sfxEvents"].append({
                        "id": f"sfx_ae_cutout_{_ai}",
                        "src": _ae_sfx,
                        "start": max(0.2, round(float(_ev["atSec"]), 2)),
                        "duration": 0.65,
                        "volume": 0.38 if sfx_level != "subtle" else 0.28,
                    })
        props["aeTypoEvents"] = _build_short_ae_typo_events(
            words,
            brand_brief,
            float(total_duration),
            _ae_cutouts,
            proof_card=props.get("productCard"),
            is_story_or_vlog=is_story_or_vlog,
            banned_list=banned_list,
        )
        if props["aeTypoEvents"] and sfx_level != "off":
            _typo_sfx = sfx_map.get("sfx_bubble_pop.wav") or sfx_map.get("sfx_pop.wav")
            if _typo_sfx:
                for _ti, _tv in enumerate(props["aeTypoEvents"]):
                    props["sfxEvents"].append({
                        "id": f"sfx_ae_typo_{_ti}",
                        "src": _typo_sfx,
                        "start": max(0.2, round(float(_tv["atSec"]), 2)),
                        "duration": 0.45,
                        "volume": 0.24,
                    })
    if banned_list:
        props["title"] = _style_dna_mod.sanitize_banned_text(props["title"], banned_words=banned_list) or ("Vlog Story" if is_story_or_vlog else "TikTok Shop Review")
        if isinstance(props.get("floralBadge"), dict):
            for fk in ("brand", "productLine", "category"):
                if props["floralBadge"].get(fk):
                    props["floralBadge"][fk] = _style_dna_mod.sanitize_banned_text(props["floralBadge"][fk], banned_words=banned_list)
        for co in props.get("callouts") or []:
            for ln in co.get("lines") or []:
                for tk in ln.get("tokens") or []:
                    if tk.get("text"):
                        tk["text"] = _style_dna_mod.sanitize_banned_text(tk["text"], banned_words=banned_list)
        for cl in props.get("clips") or []:
            if cl.get("featurePill"):
                cleaned_fp = _style_dna_mod.sanitize_banned_text(cl["featurePill"], banned_words=banned_list)
                cl["featurePill"] = (
                    (_style_dna_mod.strip_slop_emojis(cleaned_fp) if icon_density == "minimal" else cleaned_fp)
                    or ("✨ Khoảnh khắc" if is_story_or_vlog else "🔥 Deal Hot")
                )
        for wd in props.get("words") or []:
            if wd.get("word"):
                cleaned_w = _style_dna_mod.sanitize_banned_text(wd["word"], banned_words=banned_list)
                wd["word"] = cleaned_w if cleaned_w else "•"
        if isinstance(props.get("wildcardSpec"), dict):
            wc_obj = props["wildcardSpec"]
            wc_obj["showRatingBadge"] = False
            if sticker_density == "off":
                wc_obj["stickerEvents"] = []
            if wc_obj.get("tickerText"):
                cleaned_tk = _style_dna_mod.sanitize_banned_text(wc_obj["tickerText"], banned_words=banned_list)
                wc_obj["tickerText"] = _style_dna_mod.strip_slop_emojis(cleaned_tk) if icon_density == "minimal" else cleaned_tk
            if wc_obj.get("ctaLabel"):
                cleaned_cta = _style_dna_mod.sanitize_banned_text(wc_obj["ctaLabel"], banned_words=banned_list)
                wc_obj["ctaLabel"] = cleaned_cta or ("✨ Lưu Lại Xem Sau" if is_story_or_vlog else "🛒 Giỏ Hàng Góc Trái")
            for si, st in enumerate(wc_obj.get("stickerEvents") or []):
                if isinstance(st, dict) and st.get("label"):
                    st["label"] = _style_dna_mod.strip_slop_emojis(
                        _style_dna_mod.sanitize_banned_text(st["label"], banned_words=banned_list)
                    ) or ("STORY" if is_story_or_vlog else "DEAL HOT")
                    if not st.get("stickerAsset"):
                        st["stickerAsset"] = _style_dna_mod.resolve_animated_sticker_asset(str(st.get("emoji") or ""), si)

    return _save_video_props(props, ov, words, total_duration, sticker_density, render_engine)


def _save_video_props(props, ov, words, total_duration, sticker_density, render_engine):
    mode = ov.get("sticker_reactions","off")
    if mode in ("auto","reaction") and sticker_density!="off" and render_engine!="hyperframes" and words:
        from longform_vlog import _context_cues, reaction_library, _sync_lottie_stickers_to_remotion_public
        # Keep the actual time of the keyword, even when captions are hidden.
        timed = [[w["start"],w["end"]," ".join(x["word"] for x in words[i:i+3]
                 if x["start"]-w["start"]<1.4)] for i,w in enumerate(words)]
        events = _context_cues([],{},0,total_duration-1,sticker_density,timed,
                                reaction_library(mode, selected_files=ov.get("reaction_sticker_files")),[],{},str(ov.get("content_vibe") or ""))
        r_events = [{k:c[k] for k in ("reactionSrc","motion","position","at_sec","duration_sec")}
                    for c in events if c.get("reactionSrc")]
        ae_windows = [
            (float(e.get("atSec") or 0.0) - 0.25, float(e.get("atSec") or 0.0) + float(e.get("durationSec") or 2.0) + 0.25)
            for e in (props.get("aeCutoutEvents") or [])
            if isinstance(e, dict)
        ]

        def _in_ae_window(t_val: float) -> bool:
            return any(a <= t_val <= b for (a, b) in ae_windows)

        # AI Director sticker_moments (preferred over generic fallback)
        dir_moments = []
        if FILE_DIRECTOR_PLAN.exists():
            try:
                _dp = json.loads(FILE_DIRECTOR_PLAN.read_text(encoding="utf-8-sig"))
                if isinstance(_dp.get("sticker_moments"), list):
                    dir_moments = _dp["sticker_moments"]
            except Exception:
                pass
        if dir_moments:
            _ai_picked: list[dict[str, Any]] = []
            _ai_ts: list[float] = []
            _motions = ("bounce_pop", "stamp_slam", "drop_bounce")
            for _mi, _m in enumerate(dir_moments):
                if not isinstance(_m, dict):
                    continue
                _mt = float(_m.get("at_sec") if _m.get("at_sec") is not None else (_m.get("startTime") or 0.0))
                if not (4.0 <= _mt <= max(4.2, total_duration - 3.6)):
                    continue
                if _in_ae_window(_mt) or any(abs(_mt - _et) < 1.9 for _et in _ai_ts):
                    continue
                _src = _resolve_short_director_sticker_src(_m)
                if not _src:
                    continue
                _pos = str(_m.get("position") or ("top-right" if _mi % 2 == 0 else "top-left"))
                if _pos not in ("top-left", "top-right"):
                    _pos = "top-right" if _mi % 2 == 0 else "top-left"
                _ai_picked.append({
                    "reactionSrc": _src,
                    "motion": _motions[_mi % len(_motions)],
                    "position": _pos,
                    "at_sec": round(_mt, 2),
                    "duration_sec": min(2.0, max(1.3, float(_m.get("duration_sec") or 1.75))),
                })
                _ai_ts.append(_mt)
                if len(_ai_picked) >= 5:
                    break
            if _ai_picked:
                r_events = _ai_picked + [e for e in r_events if not _in_ae_window(float(e.get("at_sec") or 0.0)) and all(abs(float(e.get("at_sec") or 0.0) - _et) >= 2.2 for _et in _ai_ts)]
                r_events = sorted(r_events, key=lambda e: float(e.get("at_sec") or 0.0))[:5]
        else:
            r_events = [e for e in r_events if not _in_ae_window(float(e.get("at_sec") or 0.0))]

        if sticker_density in ("rich", "meme") and len(r_events) < 3 and total_duration >= 10.0:
            _fallback_pool = [
                ("assets/animated_stickers/1f525.webp", "bounce_pop", "top-right"),
                ("assets/animated_stickers/1f929.webp", "stamp_slam", "top-left"),
                ("assets/animated_stickers/1f62e.webp", "drop_bounce", "top-right"),
                ("assets/animated_stickers/1f4af.webp", "bounce_pop", "top-left"),
                ("assets/animated_stickers/1f389.webp", "stamp_slam", "top-right"),
            ]
            _desired = min(4, max(3, int(total_duration // 6.5)))
            _existing_ts = [float(e.get("at_sec") or 0.0) for e in r_events]
            _used_srcs = {str(e.get("reactionSrc") or "") for e in r_events}
            _start_w = min(4.2, total_duration * 0.19)
            _end_w = max(_start_w + 2.0, total_duration - 3.7)
            for _fi in range(16):
                if len(r_events) >= _desired:
                    break
                _cand_t = round(_start_w + (_end_w - _start_w) * ((_fi + 0.35) / 16.0), 2)
                if _in_ae_window(_cand_t) or any(abs(_cand_t - _et) < 2.2 for _et in _existing_ts):
                    continue
                _pick = next((x for x in _fallback_pool if x[0] not in _used_srcs), _fallback_pool[_fi % len(_fallback_pool)])
                r_events.append({
                    "reactionSrc": _pick[0],
                    "motion": _pick[1],
                    "position": _pick[2],
                    "at_sec": _cand_t,
                    "duration_sec": 1.8,
                })
                _existing_ts.append(_cand_t)
                _used_srcs.add(_pick[0])
            r_events.sort(key=lambda e: float(e.get("at_sec") or 0.0))
        # Ensure reactionEvents never collide with top-left ProductProofCard
        _pc = props.get("productCard") if isinstance(props.get("productCard"), dict) else {}
        if _pc.get("enabled"):
            _pc_st = float(_pc.get("startSec") or 0.0)
            _pc_en = float(_pc.get("endSec") or 0.0)
            for _re in r_events:
                _r_st = float(_re.get("at_sec") or 0.0)
                _r_en = _r_st + float(_re.get("duration_sec") or 1.75)
                if not (_r_en <= _pc_st or _r_st >= _pc_en):
                    _re["position"] = "top-right"
        props["reactionEvents"] = r_events
        if props["reactionEvents"]:
            _sync_lottie_stickers_to_remotion_public()
    FILE_REMOTION_PROPS.parent.mkdir(parents=True, exist_ok=True)
    FILE_REMOTION_PROPS.write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")
    return props


def render_title_badge_preview(
    props: dict[str, Any] | None = None,
    output_png: Path = DIR_WORKSPACE / "hook_badge_preview.png",
) -> dict[str, Any]:
    """Render a transparent high-res PNG still of the Hook Badge / Callout."""
    sync_media_to_remotion_public(preserve_existing_bgm=True)
    base_props = props or (
        json.loads(FILE_REMOTION_PROPS.read_text(encoding="utf-8-sig"))
        if FILE_REMOTION_PROPS.exists()
        else build_remotion_props()
    )
    badge_props = dict(base_props)
    badge_props["transparentBg"] = True
    badge_props["badgeOnly"] = True
    if isinstance(badge_props.get("floralBadge"), dict):
        badge_props["floralBadge"] = {**badge_props["floralBadge"], "enabled": True}
    if badge_props.get("badgeStyle") == "multicolor_pill":
        # Show first callout centered for preview
        badge_props["badgeOnly"] = False
        badge_props["clips"] = []
        badge_props["words"] = []
        badge_props["enSubtitles"] = []
        if isinstance(badge_props.get("floralBadge"), dict):
            badge_props["floralBadge"]["enabled"] = False

    tmp_props = DIR_WORKSPACE / "_badge_preview_props.json"
    tmp_props.write_text(json.dumps(badge_props, ensure_ascii=False, indent=2), encoding="utf-8")

    output_png.parent.mkdir(parents=True, exist_ok=True)
    npx = find_npx()
    browser_exe = find_browser_executable()
    rel_out = os.path.relpath(output_png, DIR_REMOTION)
    rel_props = os.path.relpath(tmp_props, DIR_REMOTION)
    cmd = [
        npx,
        "remotion",
        "still",
        "src/index.ts",
        _short_composition_id(badge_props),
        rel_out,
        f"--props={rel_props}",
        "--frame=25",
        "--image-format=png",
    ]
    if browser_exe:
        cmd.append(f"--browser-executable={browser_exe}")
    proc = subprocess.run(
        cmd,
        cwd=str(DIR_REMOTION),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Remotion still failed:\n{proc.stdout}\n{proc.stderr}")
    return {"ok": True, "output": str(output_png), "size_bytes": output_png.stat().st_size}


def extract_verification_frames(mp4_path: Path) -> list[dict[str, str]]:
    """Extract 3 verification frames (Hook 1s, Mid ~45%, CTA end) for user preview & AI Self-Check."""
    FILE_PREVIEW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    dur = probe_duration_sec(mp4_path) or 10.0
    timestamps = [
        ("frame_hook_1s.jpg", min(1.0, max(0.3, dur * 0.08))),
        ("frame_mid_12s.jpg", round(dur * 0.45, 2)),
        ("frame_cta_end.jpg", max(0.5, round(dur - 1.5, 2))),
    ]
    ffmpeg = find_ffmpeg()
    frames_out: list[dict[str, str]] = []
    ts_q = int(time.time())
    for fname, sec in timestamps:
        dst = FILE_PREVIEW_FRAMES_DIR / fname
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{sec:.2f}",
                "-i",
                str(mp4_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(dst),
            ],
            check=True,
            timeout=30,
        )
        frames_out.append(
            {
                "name": fname,
                "time_sec": f"{sec:.1f}s",
                "url": f"/files/04_workspace/render_preview_frames/{fname}?t={ts_q}",
            }
        )
    return frames_out


def render_creative_review_frames(
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render 3 Remotion timeline stills + Hook Badge PNG for creative review before full MP4 export."""
    props = build_remotion_props(overrides=overrides)
    if not props.get("clips"):
        raise RuntimeError("Chưa có clip video nào để dựng xem trước. Hãy chạy Bước cắt clip trước.")

    badge_res = render_title_badge_preview(props=props)
    FILE_PREVIEW_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    dur = max(4.0, float(props.get("durationSec") or 25.0))
    fps = 30
    total_frames = max(30, int(round(dur * fps)))
    targets = [
        ("frame_hook_1s.jpg", min(total_frames - 1, max(10, int(round(min(1.0, dur * 0.08) * fps))))),
        ("frame_mid_12s.jpg", min(total_frames - 1, max(15, int(round(dur * 0.45 * fps))))),
        ("frame_cta_end.jpg", min(total_frames - 1, max(20, int(round(max(0.5, dur - 1.5) * fps))))),
    ]

    npx = find_npx()
    browser_exe = find_browser_executable()
    rel_props = os.path.relpath(FILE_REMOTION_PROPS, DIR_REMOTION)
    frames_out: list[dict[str, str]] = []
    ts_q = int(time.time())

    for fname, frame_no in targets:
        dst = FILE_PREVIEW_FRAMES_DIR / fname
        rel_dst = os.path.relpath(dst, DIR_REMOTION)
        cmd = [
            npx,
            "remotion",
            "still",
            "src/index.ts",
            _short_composition_id(props),
            rel_dst,
            f"--props={rel_props}",
            f"--frame={frame_no}",
            "--image-format=jpeg",
        ]
        if browser_exe:
            cmd.append(f"--browser-executable={browser_exe}")
        proc = subprocess.run(
            cmd,
            cwd=str(DIR_REMOTION),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0 or not dst.exists():
            raise RuntimeError(f"Remotion review still failed ({fname}):\n{proc.stdout}\n{proc.stderr}")
        sec = frame_no / float(fps)
        frames_out.append(
            {
                "name": fname,
                "time_sec": f"{sec:.1f}s",
                "url": f"/files/04_workspace/render_preview_frames/{fname}?t={ts_q}",
            }
        )

    return {
        "ok": True,
        "remotion_props": props,
        "badge_preview": badge_res,
        "preview_frames": frames_out,
    }


def render_remotion_video(
    output_path: Path | None = None,
    rebuild_props: bool = True,
    overrides: dict[str, Any] | None = None,
    resource_cb: Any = None,
) -> dict[str, Any]:
    """Render full 1080x1920 MP4 via headless Remotion using a script-named output file."""
    if rebuild_props or not FILE_REMOTION_PROPS.exists():
        props = build_remotion_props(overrides=overrides)
    else:
        sync_media_to_remotion_public(preserve_existing_bgm=True)
        props = json.loads(FILE_REMOTION_PROPS.read_text(encoding="utf-8-sig"))
    # Guard against stale bgmSrc referencing a missing extension (prevents Remotion 404 delayRender timeout)
    _bgm_src_rel = str(props.get("bgmSrc") or "").strip().lstrip("/")
    if _bgm_src_rel and not (DIR_REMOTION_PUBLIC / _bgm_src_rel).is_file():
        _ws_aud = DIR_REMOTION_PUBLIC / "workspace" / "audio"
        _cand_bgms = [p for p in sorted(_ws_aud.glob("bgm.*")) if p.is_file() and p.stat().st_size > 0] if _ws_aud.is_dir() else []
        props["bgmSrc"] = f"workspace/audio/{_cand_bgms[0].name}" if _cand_bgms else ""
        FILE_REMOTION_PROPS.write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")

    if not props.get("clips"):
        raise RuntimeError("Chưa có clip video nào trong `04_workspace/ready_for_openreel/01_clips/`. Hãy chạy Bước cắt clip trước.")

    named_out_path, selected_meta = resolve_script_named_output_path(
        float(props.get("durationSec") or 30.0),
        short_output_style(str(props.get("renderEngine") or "remotion_classic"), str(props.get("innovationPreset") or "")),
    )
    use_script_naming = output_path is None or Path(output_path) == FILE_DEFAULT_OUTPUT
    target_output_path = named_out_path if use_script_naming else Path(output_path)

    target_output_path.parent.mkdir(parents=True, exist_ok=True)
    npx = find_npx()
    browser_exe = find_browser_executable()
    rel_out = os.path.relpath(target_output_path, DIR_REMOTION)
    rel_props = os.path.relpath(FILE_REMOTION_PROPS, DIR_REMOTION)
    composition_id = _short_composition_id(props)
    _lim: dict[str, Any] = {}
    rem_conc = 2
    rem_cflags = 0
    try:
        from resource_governor import get_effective_limits as _rg_limits
        _lim = _rg_limits(is_nvenc=False)
        rem_conc = int(_lim.get("remotion_concurrency") or 2)
        rem_cflags = int(_lim.get("creationflags") or 0)
    except Exception:
        try:
            from scripts.resource_governor import get_effective_limits as _rg_limits
            _lim = _rg_limits(is_nvenc=False)
            rem_conc = int(_lim.get("remotion_concurrency") or 2)
            rem_cflags = int(_lim.get("creationflags") or 0)
        except Exception:
            pass
    cmd = [
        npx,
        "remotion",
        "render",
        "src/index.ts",
        composition_id,
        rel_out,
        f"--props={rel_props}",
        "--codec=h264",
        "--pixel-format=yuv420p",
        "--gl=angle",
        f"--concurrency={rem_conc}",
    ]
    if browser_exe:
        cmd.append(f"--browser-executable={browser_exe}")
    if resource_cb:
        resource_cb(stage="Remotion · clip ngắn", mode=_lim.get("effective_mode"), workers=rem_conc, encoder="H.264")
    t0 = time.time()
    run_kw: dict[str, Any] = {}
    if rem_cflags:
        run_kw["creationflags"] = rem_cflags
    proc = subprocess.run(
        cmd,
        cwd=str(DIR_REMOTION),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        **run_kw,
    )
    elapsed = round(time.time() - t0, 2)
    if proc.returncode != 0 or not target_output_path.exists():
        if target_output_path.exists() and target_output_path.stat().st_size < 1024:
            target_output_path.unlink(missing_ok=True)
        raise RuntimeError(f"Remotion render failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

    frames = extract_verification_frames(target_output_path)
    out_dur = probe_duration_sec(target_output_path)
    return {
        "ok": True,
        "output": str(target_output_path),
        "output_filename": target_output_path.name,
        "output_url": f"/files/05_output/{target_output_path.name}?t={int(time.time())}",
        "selected_script": selected_meta,
        "size_bytes": target_output_path.stat().st_size,
        "duration_sec": out_dur,
        "render_seconds": elapsed,
        "preview_frames": frames,
        "props": props,
    }


if __name__ == "__main__":
    p = build_remotion_props()
    print(f"Built props: duration={p['durationSec']}s, clips={len(p['clips'])}, words={len(p['words'])}, callouts={len(p['callouts'])}")
