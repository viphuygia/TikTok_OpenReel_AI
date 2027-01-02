#!/usr/bin/env python3
"""
Engine nhân bản giọng nói tiếng Việt (F5-TTS Vietnamese) & tạo phụ đề từng mili-giây (Faster-Whisper).

Quy trình:
1. Tự động chuẩn hóa file giọng mẫu (03_voice_clone/giong_mau.*) về Mono, 24000Hz, cắt khoảng lặng thừa.
2. Đọc văn bản tham chiếu từ 03_voice_clone/noi_dung_giong_mau.txt (tự nhận diện nếu chưa có).
3. Chuẩn hóa văn bản kịch bản mới (phiên âm từ tiếng Anh TikTok Shop, chuẩn hóa số/ký tự, chữ thường).
4. Tổng hợp giọng đọc nhân bản bằng F5-TTS (hynt/F5-TTS-Vietnamese) -> 04_workspace/ready_for_openreel/02_giong_doc_ai.wav.
5. Giải phóng VRAM và chạy Faster-Whisper (word_timestamps=True) -> 04_workspace/ready_for_openreel/03_phu_de.srt.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gpu_runtime

from project_manager import get_project_root
from style_dna import (
    FILE_VOICE_BEATS,
    HALLUCINATION_RE,
    load_brand_brief,
    repair_subtitles_and_beats,
    restore_display_text,
)

DEFAULT_MODEL_CKPT = PROJECT_ROOT / "03_voice_clone" / "model" / "model_last.pt"
DEFAULT_VOCAB_FILE = PROJECT_ROOT / "03_voice_clone" / "model" / "vocab.txt"
DEFAULT_REF_TEXT_FILE = PROJECT_ROOT / "03_voice_clone" / "model" / "noi_dung_giong_mau.txt"
FALLBACK_REF_TEXT_FILE = PROJECT_ROOT / "03_voice_clone" / "noi_dung_giong_mau.txt"
ACTIVE_PROJECT_ROOT = get_project_root()
DEFAULT_SCRIPT_FILE = ACTIVE_PROJECT_ROOT / "04_workspace" / "kich_ban.txt"
DEFAULT_OUT_WAV = ACTIVE_PROJECT_ROOT / "04_workspace" / "ready_for_openreel" / "02_giong_doc_ai.wav"
DEFAULT_OUT_SRT = ACTIVE_PROJECT_ROOT / "04_workspace" / "ready_for_openreel" / "03_phu_de.srt"

SUPPORTED_AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".wma")

PIPER_VOICES_DIR = PROJECT_ROOT / "03_voice_clone" / "piper_voices"
PIPER_HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
PIPER_VOICE_MODELS: dict[str, dict[str, str]] = {
    "vi_VN-vais1000-medium": {
        "filename": "vi_VN-vais1000-medium.onnx",
        "hf_path": "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx",
    },
    "vi_VN-25hours_single-low": {
        "filename": "vi_VN-25hours_single-low.onnx",
        "hf_path": "vi/vi_VN/25hours_single/low/vi_VN-25hours_single-low.onnx",
    },
    "vi_VN-vivos-x_low": {
        "filename": "vi_VN-vivos-x_low.onnx",
        "hf_path": "vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx",
    },
}

VOCAL_EQ_FILTERS: dict[str, str] = {
    "neutral": "",
    "bright": "equalizer=f=280:t=q:w=1.2:g=-1.5,equalizer=f=4800:t=q:w=1.3:g=2.5,",
    "warm": "equalizer=f=220:t=q:w=1.1:g=2.2,equalizer=f=5500:t=q:w=1.2:g=-1.5,",
    "crisp": "equalizer=f=250:t=q:w=1.1:g=-2.0,equalizer=f=3800:t=q:w=1.2:g=2.0,equalizer=f=7000:t=q:w=1.3:g=1.5,",
    "deep": "equalizer=f=150:t=q:w=1.0:g=3.0,equalizer=f=4200:t=q:w=1.2:g=-2.0,",
    "radio": "highpass=f=130,equalizer=f=320:t=q:w=1.0:g=-1.5,equalizer=f=2600:t=q:w=1.2:g=2.8,",
    "soft": "equalizer=f=300:t=q:w=1.0:g=1.2,equalizer=f=4500:t=q:w=1.3:g=-2.2,",
    "energetic": "equalizer=f=190:t=q:w=1.1:g=1.5,equalizer=f=3500:t=q:w=1.2:g=2.2,",
}

GEMINI_TTS_DEFAULT_MODEL = "gemini-3.8-flash-tts"
GEMINI_TTS_ACCENT_STYLES: dict[str, str] = {
    "south": (
        "Authentic Southern Vietnamese (Saigon / Ho Chi Minh City) accent ONLY (never Northern Hanoi accent). "
        "Warm, natural, expressive conversational delivery."
    ),
    "north": (
        "Authentic Northern Vietnamese (Hanoi) accent ONLY. "
        "Clear, natural, expressive conversational delivery."
    ),
    "central": (
        "Authentic Central Vietnamese (Da Nang / Hue) accent ONLY. "
        "Warm, clear, expressive conversational delivery."
    ),
    "neutral": "Natural, clear, expressive Vietnamese conversational delivery.",
}
GEMINI_TTS_DEFAULT_ACCENT_STYLE = GEMINI_TTS_ACCENT_STYLES["south"]
GEMINI_TTS_EMOTION_DIRECTIONS: dict[str, str] = {
    "amused": "Playful amused tone with a light genuine chuckle, smiling comedic delivery",
    "laugh": "Playful amused tone with a light genuine chuckle, smiling comedic delivery",
    "chuckle": "Playful amused tone with a light genuine chuckle, smiling comedic delivery",
    "sigh": "Playful exasperated sigh before speaking, warm teasing friend tone",
    "throat_clear": "Brief subtle throat-clear before speaking with mock-serious comedic timing",
    "whisper": "Hushed conspiratorial whisper, intimate gossipy tone",
    "surprised": "Genuine surprised gasp and lively rising inflection",
    "shocked": "Genuine surprised gasp and lively rising inflection",
    "gasp": "Genuine surprised gasp and lively rising inflection",
    "excited": "High-energy enthusiastic excitement, sparkling animated cadence",
    "dramatic": "Mock-dramatic movie-trailer intensity with crisp comedic pauses",
    "chill": "Warm relaxed laid-back storytelling tone",
}


def normalize_voice_accent(accent: str = "") -> str:
    low = str(accent or "").strip().lower()
    if low in GEMINI_TTS_ACCENT_STYLES:
        return low
    if any(k in low for k in ("north", "bac", "bắc", "hanoi", "hà nội")):
        return "north"
    if any(k in low for k in ("central", "trung", "hue", "huế", "danang", "đà nẵng")):
        return "central"
    if any(k in low for k in ("neutral", "auto", "default", "tự nhiên")):
        return "neutral"
    return "south"


GEMINI_TTS_ALLOWED_MODELS = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
)
GEMINI_TTS_CONFIG_FILE = PROJECT_ROOT / "04_workspace" / "gemini_tts_config.json"
GEMINI_TTS_USAGE_FILE = PROJECT_ROOT / "04_workspace" / "gemini_tts_usage.json"
GEMINI_TTS_DAILY_LIMIT_PER_MODEL = 100
GEMINI_TTS_CACHE_DIR = Path(tempfile.gettempdir()) / "tiktok_openreel_gemini_tts_cache"
GEMINI_TTS_CACHE_MAX_FILES = 600
_GEMINI_TTS_FAILOVER_MODELS = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
)
_GEMINI_TTS_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}
_GEMINI_TTS_USAGE_LOCK = __import__("threading").Lock()
_GEMINI_TTS_LAST_NET_TS = 0.0
_GEMINI_TTS_MIN_GAP_SEC = 1.5

_GEMINI_FEMALE_GROUP = "✨ Gemini 3.8 TTS · Giọng Nữ (14 · Cảm xúc + Vùng miền)"
_GEMINI_MALE_GROUP = "✨ Gemini 3.8 TTS · Giọng Nam (16 · Cảm xúc + Vùng miền)"

GEMINI_TTS_VOICE_CATALOG: list[dict[str, Any]] = [
    # --- 14 Giọng Nữ Gemini (giữ nguyên 4 ID cũ) ---
    {
        "id": "gemini_kore_nu_lanh",
        "label": "✨ Kore (Nữ · Sắc sảo, Kể chuyện)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Kore",
        "gemini_style": "Sharp, witty, natural storyteller pace",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "gemini_aoede_nu_diu",
        "label": "✨ Aoede (Nữ · Ấm áp, Dịu dàng)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Aoede",
        "gemini_style": "Warm, gentle, friendly close-friend tone",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
    {
        "id": "gemini_leda_nu_hai",
        "label": "✨ Leda (Nữ · Tươi tắn, Lém lỉnh)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Leda",
        "gemini_style": "Playful, cheerful, lively vlog energy",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "gemini_zephyr_nu_sang",
        "label": "✨ Zephyr (Nữ · Sáng rõ, Năng động)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Zephyr",
        "gemini_style": "Bright, crisp, energetic modern review pace",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
    {
        "id": "gemini_sulafat_nu_am",
        "label": "✨ Sulafat (Nữ · Ấm áp, Gần gũi)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Sulafat",
        "gemini_style": "Warm, reassuring, inviting conversational tone",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
    {
        "id": "gemini_achernar_nu_mem",
        "label": "✨ Achernar (Nữ · Mềm dịu, Nhẹ nhàng)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Achernar",
        "gemini_style": "Soft, soothing, calm storytelling vibe",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
    {
        "id": "gemini_vindemiatrix_nu_nhe",
        "label": "✨ Vindemiatrix (Nữ · Dịu êm, Tâm sự)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Vindemiatrix",
        "gemini_style": "Gentle, empathetic, heartfelt narration",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
    {
        "id": "gemini_laomedeia_nu_tuoi",
        "label": "✨ Laomedeia (Nữ · Tươi vui, Nhí nhảnh)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Laomedeia",
        "gemini_style": "Upbeat, bubbly, fun lifestyle vlog",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "gemini_autonoe_nu_sang",
        "label": "✨ Autonoe (Nữ · Sáng tươi, Hoạt ngôn)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Autonoe",
        "gemini_style": "Bright, articulate, upbeat presenter",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
    {
        "id": "gemini_despina_nu_muot",
        "label": "✨ Despina (Nữ · Mượt mà, Thanh lịch)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Despina",
        "gemini_style": "Smooth, polished, graceful narration",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "gemini_erinome_nu_ro",
        "label": "✨ Erinome (Nữ · Rõ chữ, Chuyên nghiệp)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Erinome",
        "gemini_style": "Clear, crisp, confident review delivery",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
    {
        "id": "gemini_callirrhoe_nu_thoai",
        "label": "✨ Callirrhoe (Nữ · Thoải mái, Tự nhiên)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Callirrhoe",
        "gemini_style": "Easy-going, relaxed, candid friend chat",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "gemini_pulcherrima_nu_tin",
        "label": "✨ Pulcherrima (Nữ · Tự tin, Cuốn hút)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Pulcherrima",
        "gemini_style": "Forward, confident, engaging host style",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
    # --- 16 Giọng Nam Gemini (giữ nguyên 4 ID cũ) ---
    {
        "id": "gemini_sadachbia_nam_hoat",
        "label": "✨ Sadachbia (Nam · Hoạt bát, Rộn ràng)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Sadachbia",
        "gemini_style": "Lively, animated, energetic storytelling",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_puck_nam_hai",
        "label": "✨ Puck (Nam · Lầy, Tung hứng)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Puck",
        "gemini_style": "Witty, cheeky, comedic banter",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_fenrir_nam_tram",
        "label": "✨ Fenrir (Nam · Trầm, Mặt lạnh)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Fenrir",
        "gemini_style": "Deep, calm, deadpan comedic timing",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "deep",
        "gender": "male",
    },
    {
        "id": "gemini_charon_nam_ke",
        "label": "✨ Charon (Nam · Chững chạc, Kể chuyện)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Charon",
        "gemini_style": "Steady, mature, engaging narrator delivery",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "gemini_orus_nam_soi",
        "label": "✨ Orus (Nam · Dứt khoát, Cà khịa)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Orus",
        "gemini_style": "Confident, punchy, light teasing",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "gemini_achird_nam_than",
        "label": "✨ Achird (Nam · Thân thiện, Dễ nghe)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Achird",
        "gemini_style": "Friendly, warm, approachable buddy vibe",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_zubenelgenubi_nam_doi",
        "label": "✨ Zubenelgenubi (Nam · Đời thường, Tếu táo)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Zubenelgenubi",
        "gemini_style": "Casual, natural everyday hanging-out tone",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_algieba_nam_muot",
        "label": "✨ Algieba (Nam · Trầm mượt, Êm tai)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Algieba",
        "gemini_style": "Smooth, velvety, relaxed narration",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "deep",
        "gender": "male",
    },
    {
        "id": "gemini_alnilam_nam_dut",
        "label": "✨ Alnilam (Nam · Dứt khoát, Rõ ràng)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Alnilam",
        "gemini_style": "Firm, crisp, decisive commentary",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "gemini_algenib_nam_khan",
        "label": "✨ Algenib (Nam · Khàn ngầu, Cá tính)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Algenib",
        "gemini_style": "Gravelly, distinctive, witty low tone",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "deep",
        "gender": "male",
    },
    {
        "id": "gemini_enceladus_nam_hoi",
        "label": "✨ Enceladus (Nam · Trầm hơi, Thủ thỉ)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Enceladus",
        "gemini_style": "Breathy, intimate, chill late-night talk",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "male",
    },
    {
        "id": "gemini_gacrux_nam_truong",
        "label": "✨ Gacrux (Nữ · Trưởng thành, Đĩnh đạc)",
        "group": _GEMINI_FEMALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Gacrux",
        "gemini_style": "Mature, calm, trustworthy storyteller",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "deep",
        "gender": "female",
    },
    {
        "id": "gemini_iapetus_nam_ro",
        "label": "✨ Iapetus (Nam · Rõ chữ, Mạch lạc)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Iapetus",
        "gemini_style": "Clear, articulate, clean vlog pacing",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "gemini_rasalgethi_nam_dan",
        "label": "✨ Rasalgethi (Nam · Dẫn chuyện, Sâu sắc)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Rasalgethi",
        "gemini_style": "Informative, expressive documentary narrator",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "gemini_sadaltager_nam_hieu",
        "label": "✨ Sadaltager (Nam · Điềm đạm, Hiểu biết)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Sadaltager",
        "gemini_style": "Knowledgeable, poised, analytical tone",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_schedar_nam_deu",
        "label": "✨ Schedar (Nam · Đều nhịp, Ổn định)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Schedar",
        "gemini_style": "Even, steady, balanced narration",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "gemini_umbriel_nam_thong",
        "label": "✨ Umbriel (Nam · Thong thả, Thư giãn)",
        "group": _GEMINI_MALE_GROUP,
        "tts_engine": "gemini_tts",
        "gemini_voice": "Umbriel",
        "gemini_style": "Easy-going, unhurried, mellow travel vlog",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "male",
    },
]


def is_valid_gemini_tts_model(model: str) -> bool:
    return bool(re.fullmatch(r"gemini-[a-z0-9._-]{1,64}tts[a-z0-9._-]{0,24}", (model or "").strip().lower()))


def _gemini_tts_model_label(model_id: str) -> str:
    low = model_id.lower()
    if low == "gemini-3.8-flash-tts":
        return f"{model_id} (Khuyên dùng)"
    if low == "gemini-3.8-flash-lite-tts":
        return f"{model_id} (Siêu tiết kiệm)"
    if "3.1" in low:
        return f"{model_id} (Dự phòng 3.1)"
    if low.startswith("gemini-2.5"):
        return f"{model_id} (Bản cũ)"
    return model_id


def _gemini_tts_model_sort_key(model_id: str) -> tuple[int, str]:
    low = model_id.lower()
    if low == "gemini-3.8-flash-tts":
        return (0, low)
    if low == "gemini-3.8-flash-lite-tts":
        return (1, low)
    if low.startswith("gemini-3."):
        return (2, low)
    if low.startswith("gemini-2.5"):
        return (9, low)
    return (5, low)


def list_gemini_tts_models(api_key: str = "", timeout: float = 15.0) -> list[dict[str, str]]:
    """Query Google Generative Language API for TTS models accessible to the given key."""
    import httpx

    eff_key = (api_key or "").strip() or get_gemini_tts_config()["api_key"]
    if not eff_key:
        raise RuntimeError("Chưa nhập Gemini API Key cho giọng đọc TTS.")
    url = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(url, headers={"x-goog-api-key": eff_key})
    if resp.status_code >= 400:
        msg = ""
        try:
            msg = str((resp.json().get("error") or {}).get("message") or "")[:180]
        except Exception:
            msg = ""
        raise RuntimeError(f"HTTP {resp.status_code}: {msg or 'Không đọc được danh sách model từ Gemini API.'}")
    models_raw = (resp.json() or {}).get("models") or []
    found: set[str] = set()
    for m in models_raw:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or "").replace("models/", "").strip()
        if "tts" not in name.lower():
            continue
        methods = m.get("supportedGenerationMethods") or []
        if methods and "generateContent" not in methods:
            continue
        if is_valid_gemini_tts_model(name):
            found.add(name)
    if any(m.lower().startswith("gemini-3.8") for m in found):
        found = {m for m in found if "3.1" not in m.lower()}
    ordered = sorted(found, key=_gemini_tts_model_sort_key)
    return [{"id": mid, "label": _gemini_tts_model_label(mid)} for mid in ordered]


def get_gemini_tts_config(config_path: Path | None = None) -> dict[str, Any]:
    """Read ONLY the isolated Gemini TTS API key/model (never reads gemini_api_key)."""
    cfg: dict[str, Any] = {}
    if config_path is not None:
        candidates = [config_path]
    else:
        candidates = [GEMINI_TTS_CONFIG_FILE]
        try:
            proj_cfg = get_project_root() / "04_workspace" / "webapp_config.json"
            if proj_cfg not in candidates:
                candidates.append(proj_cfg)
        except Exception:
            pass
        candidates.append(PROJECT_ROOT / "config.json")

    api_key = ""
    model = ""
    for p in candidates:
        try:
            if not p.exists():
                continue
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
            if not api_key:
                api_key = str(raw.get("gemini_tts_api_key") or "").strip()
            if not model:
                model = str(raw.get("gemini_tts_model") or "").strip()
            if api_key and model:
                break
        except Exception:
            continue

    if not api_key:
        api_key = str(os.environ.get("GEMINI_TTS_API_KEY") or "").strip()
    if not is_valid_gemini_tts_model(model):
        model = GEMINI_TTS_DEFAULT_MODEL
    return {"api_key": api_key, "model": model, "ready": bool(api_key)}


def _build_gemini_tts_style(style_hint: str = "", emotion: str = "", delivery: str = "", accent: str = "south", gender: str = "") -> str:
    """Build concise speechMetadata.style locking speaker gender + chosen Vietnamese regional accent."""
    accent_key = normalize_voice_accent(accent)
    g_low = str(gender or "").strip().lower()
    parts: list[str] = []
    if g_low == "male":
        parts.append("Distinct masculine MALE voice.")
    elif g_low == "female":
        parts.append("Clear feminine FEMALE voice.")
    parts.append(GEMINI_TTS_ACCENT_STYLES[accent_key])
    emo_key = str(emotion or "").strip().lower()
    emo_dir = GEMINI_TTS_EMOTION_DIRECTIONS.get(emo_key, emotion)
    for raw in (emo_dir, style_hint, delivery):
        s = re.sub(r"\s+", " ", str(raw or "")).strip(" .,;:")
        if s:
            parts.append(s)
    combined = " ".join(parts)
    if len(combined) > 480:
        combined = combined[:480].rsplit(" ", 1)[0].strip()
    return combined


def _build_gemini_tts_bracket_tag(accent: str = "south", gender: str = "") -> str:
    """Build concise inline bracket tag for Gemini 3.1 TTS failover (preserves accent + gender, 0 prompt leak)."""
    accent_key = normalize_voice_accent(accent)
    accent_map = {
        "south": "Authentic Southern Vietnamese Saigon accent",
        "north": "Authentic Northern Vietnamese Hanoi accent",
        "central": "Authentic Central Vietnamese Da Nang Hue accent",
        "neutral": "Natural Vietnamese conversational tone",
    }
    tag = accent_map.get(accent_key, accent_map["south"])
    g_low = str(gender or "").strip().lower()
    if g_low == "male":
        tag += ", masculine male voice"
    elif g_low == "female":
        tag += ", feminine female voice"
    return f"[{tag}]"


def _gemini_tts_cache_path(text: str, voice_name: str, model: str, style_txt: str = "") -> Path:
    import hashlib

    key = hashlib.sha1(
        f"gtts-v5|{model}|{voice_name}|{(style_txt or '').strip()}|{(text or '').strip()}".encode("utf-8")
    ).hexdigest()
    return GEMINI_TTS_CACHE_DIR / f"{key}.wav"


def _gemini_tts_pt_date() -> str:
    """Return current date in Pacific Time (UTC-8) matching Google's daily RPD reset window."""
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=-8))).strftime("%Y-%m-%d")


def _load_gemini_tts_usage_raw() -> dict[str, Any]:
    pt_today = _gemini_tts_pt_date()
    try:
        if GEMINI_TTS_USAGE_FILE.exists():
            data = json.loads(GEMINI_TTS_USAGE_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and data.get("pt_date") == pt_today:
                if not isinstance(data.get("models"), dict):
                    data["models"] = {}
                return data
    except Exception:
        pass
    return {"pt_date": pt_today, "models": {}}


def _record_gemini_tts_event(
    model: str,
    *,
    api_call: int = 0,
    cache_hit: int = 0,
    batch_saved: int = 0,
    rpd_exhausted_sec: float = 0.0,
) -> None:
    """Persist per-model daily Gemini TTS telemetry atomically (no secrets stored)."""
    import time as _t

    mid = str(model or GEMINI_TTS_DEFAULT_MODEL).strip() or GEMINI_TTS_DEFAULT_MODEL
    with _GEMINI_TTS_USAGE_LOCK:
        data = _load_gemini_tts_usage_raw()
        models = data.setdefault("models", {})
        rec = models.get(mid)
        if not isinstance(rec, dict):
            rec = {"api_calls": 0, "cache_hits": 0, "batch_saved": 0, "rpd_exhausted_until": 0.0}
        rec["api_calls"] = int(rec.get("api_calls") or 0) + max(0, int(api_call))
        rec["cache_hits"] = int(rec.get("cache_hits") or 0) + max(0, int(cache_hit))
        rec["batch_saved"] = int(rec.get("batch_saved") or 0) + max(0, int(batch_saved))
        if rpd_exhausted_sec > 0.0:
            rec["rpd_exhausted_until"] = max(float(rec.get("rpd_exhausted_until") or 0.0), _t.time() + float(rpd_exhausted_sec))
        models[mid] = rec
        data["updated_at"] = round(_t.time(), 2)
        try:
            GEMINI_TTS_USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp_p = GEMINI_TTS_USAGE_FILE.with_name(f"{GEMINI_TTS_USAGE_FILE.stem}_{os.getpid()}.tmp.json")
            tmp_p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(str(tmp_p), str(GEMINI_TTS_USAGE_FILE))
        except Exception:
            pass


def get_gemini_tts_usage_summary() -> dict[str, Any]:
    """Return safe daily Gemini TTS usage summary (never exposes API keys)."""
    import time as _t

    cfg = get_gemini_tts_config()
    now_wall = _t.time()
    now_mono = _t.monotonic()
    with _GEMINI_TTS_USAGE_LOCK:
        data = _load_gemini_tts_usage_raw()
    raw_models = data.get("models") if isinstance(data.get("models"), dict) else {}
    out_models: list[dict[str, Any]] = []
    tot_calls = 0
    tot_cache = 0
    tot_saved = 0
    exhausted = 0
    for mid in GEMINI_TTS_ALLOWED_MODELS:
        rec = raw_models.get(mid) if isinstance(raw_models.get(mid), dict) else {}
        calls = int(rec.get("api_calls") or 0)
        chits = int(rec.get("cache_hits") or 0)
        bsaved = int(rec.get("batch_saved") or 0)
        disk_cd = max(0.0, float(rec.get("rpd_exhausted_until") or 0.0) - now_wall)
        mem_cd = max(0.0, float(_GEMINI_TTS_MODEL_COOLDOWN_UNTIL.get(mid, 0.0)) - now_mono)
        cd_left = max(disk_cd, mem_cd)
        is_ex = cd_left > 1.0
        if is_ex:
            exhausted += 1
        tot_calls += calls
        tot_cache += chits
        tot_saved += bsaved
        out_models.append({
            "id": mid,
            "api_calls": calls,
            "cache_hits": chits,
            "batch_saved": bsaved,
            "limit": GEMINI_TTS_DAILY_LIMIT_PER_MODEL,
            "rpd_exhausted": is_ex,
            "cooldown_left_sec": int(round(cd_left)),
        })
    return {
        "ready": bool(cfg.get("ready")),
        "active_model": str(cfg.get("model") or GEMINI_TTS_DEFAULT_MODEL),
        "pt_date": str(data.get("pt_date") or _gemini_tts_pt_date()),
        "daily_limit_per_model": GEMINI_TTS_DAILY_LIMIT_PER_MODEL,
        "total_daily_limit": GEMINI_TTS_DAILY_LIMIT_PER_MODEL * len(GEMINI_TTS_ALLOWED_MODELS),
        "total_api_calls": tot_calls,
        "total_cache_hits": tot_cache,
        "total_batch_saved": tot_saved,
        "exhausted_models": exhausted,
        "models": out_models,
    }


def _get_gemini_tts_model_cooldown_left(model_id: str) -> float:
    """Return remaining RPD cooldown seconds combining in-memory and persistent disk state."""
    import time as _t

    mem_cd = max(0.0, float(_GEMINI_TTS_MODEL_COOLDOWN_UNTIL.get(model_id, 0.0)) - _t.monotonic())
    disk_cd = 0.0
    try:
        with _GEMINI_TTS_USAGE_LOCK:
            data = _load_gemini_tts_usage_raw()
        raw_models = data.get("models") if isinstance(data.get("models"), dict) else {}
        rec = raw_models.get(model_id) if isinstance(raw_models.get(model_id), dict) else {}
        disk_cd = max(0.0, float(rec.get("rpd_exhausted_until") or 0.0) - _t.time())
    except Exception:
        disk_cd = 0.0
    return max(mem_cd, disk_cd)


def is_gemini_tts_all_rpd_exhausted() -> bool:
    """Return True when every allowed Gemini 3.8 TTS model is currently in RPD cooldown."""
    try:
        s = get_gemini_tts_usage_summary()
        return bool(len(GEMINI_TTS_ALLOWED_MODELS) > 0 and int(s.get("exhausted_models") or 0) >= len(GEMINI_TTS_ALLOWED_MODELS))
    except Exception:
        return False


def _prune_gemini_tts_cache() -> None:
    try:
        files = sorted(GEMINI_TTS_CACHE_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        excess = len(files) - GEMINI_TTS_CACHE_MAX_FILES
        for old_p in files[: max(0, excess)]:
            old_p.unlink(missing_ok=True)
    except Exception:
        pass


def write_gemini_tts_cache_pcm(
    text: str,
    voice_name: str,
    pcm_1d: Any,
    sample_rate: int = 24000,
    *,
    style_hint: str = "",
    emotion: str = "",
    delivery: str = "",
    accent: str = "south",
    gender: str = "",
    model: str = "",
) -> Path | None:
    """Persist a pre-sliced mono PCM block into the per-block Gemini TTS disk cache."""
    import numpy as _np
    import wave as _wave

    clean_text = (text or "").strip()
    if not clean_text or pcm_1d is None:
        return None
    arr = _np.asarray(pcm_1d, dtype=_np.float32).reshape(-1)
    if arr.size < 400:
        return None
    cfg = get_gemini_tts_config()
    eff_model = (model or "").strip() or cfg["model"]
    if not is_valid_gemini_tts_model(eff_model):
        eff_model = GEMINI_TTS_DEFAULT_MODEL
    eff_style = _build_gemini_tts_style(
        style_hint=style_hint, emotion=emotion, delivery=delivery, accent=accent, gender=gender
    )
    cached_p = _gemini_tts_cache_path(clean_text, voice_name, eff_model, eff_style)
    try:
        GEMINI_TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        pcm_i16 = _np.clip(arr * 32767.0, -32768.0, 32767.0).astype("<i2")
        tmp_c = cached_p.with_name(f"{cached_p.stem}_{os.getpid()}.tmp.wav")
        with _wave.open(str(tmp_c), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sample_rate))
            wf.writeframes(pcm_i16.tobytes())
        os.replace(str(tmp_c), str(cached_p))
        _prune_gemini_tts_cache()
        return cached_p
    except Exception:
        return None


def synth_gemini_tts_wav(
    text: str,
    out_wav: Path,
    voice_name: str = "Kore",
    *,
    style_hint: str = "",
    emotion: str = "",
    delivery: str = "",
    accent: str = "south",
    gender: str = "",
    api_key: str = "",
    model: str = "",
    retries: int = 3,
    timeout: float = 45.0,
    extra_pause_sec: float = 0.0,
) -> bool:
    """Synthesize Vietnamese speech via Gemini REST TTS API (key strictly in x-goog-api-key header)."""
    global _GEMINI_TTS_LAST_NET_TS
    import base64
    import httpx
    import time as _t
    import wave as _wave

    clean_text = strip_vieneu_emotion_tags(text or "").strip()
    if not clean_text:
        return False

    cfg = get_gemini_tts_config()
    eff_key = (api_key or "").strip() or cfg["api_key"]
    eff_model = (model or "").strip() or cfg["model"]
    if not is_valid_gemini_tts_model(eff_model):
        eff_model = GEMINI_TTS_DEFAULT_MODEL
    if not eff_key:
        print("[Gemini TTS] Chưa cấu hình gemini_tts_api_key -> không thể gọi Gemini TTS.", flush=True)
        return False

    # v116.2: Keep parts[0].text pure for 3.8 (speechMetadata.style); prepend bracket tag on 3.1 failover.
    prompt = clean_text
    eff_style = _build_gemini_tts_style(style_hint=style_hint, emotion=emotion, delivery=delivery, accent=accent, gender=gender)
    bracket_tag = _build_gemini_tts_bracket_tag(accent=accent, gender=gender)

    cached_p = _gemini_tts_cache_path(clean_text, voice_name, eff_model, eff_style)
    try:
        if cached_p.exists() and cached_p.stat().st_size > 1000:
            out_wav.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(cached_p), str(out_wav))
            if out_wav.exists() and out_wav.stat().st_size > 1000:
                _record_gemini_tts_event(eff_model, cache_hit=1)
                return True
    except Exception:
        pass

    base_gen_cfg = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": str(voice_name or "Kore")}
            }
        },
    }
    headers = {"Content-Type": "application/json", "x-goog-api-key": eff_key}
    model_candidates = [eff_model] + [m for m in _GEMINI_TTS_FAILOVER_MODELS if m != eff_model]
    backoffs = (10.0, 18.0, 28.0)
    attempts = max(1, int(retries))

    def _parse_retry_after_raw(resp: Any) -> float | None:
        raw_h = str((getattr(resp, "headers", None) or {}).get("retry-after") or "").strip()
        if raw_h:
            try:
                return max(1.0, float(raw_h))
            except ValueError:
                pass
        try:
            err_body = resp.json() or {}
            for det in ((err_body.get("error") or {}).get("details") or []):
                if isinstance(det, dict) and det.get("retryDelay"):
                    m_rd = re.search(r"(\d+(?:\.\d+)?)", str(det["retryDelay"]))
                    if m_rd:
                        return max(1.0, float(m_rd.group(1)))
        except Exception:
            pass
        return None

    def _is_true_rpd_exhaustion(resp: Any, ra_raw: float | None) -> bool:
        """Return True ONLY on verified daily quota exhaustion (never on short RPM/TPM 429s)."""
        if ra_raw is not None and ra_raw >= 600.0:
            return True
        try:
            err_body = resp.json() or {}
            for det in ((err_body.get("error") or {}).get("details") or []):
                if not isinstance(det, dict):
                    continue
                for viol in (det.get("violations") or []):
                    if not isinstance(viol, dict):
                        continue
                    qid = str(viol.get("quotaId") or "").lower()
                    qmet = str(viol.get("quotaMetric") or "").lower()
                    if "perday" in qid or "per_day" in qid or "perday" in qmet or "per_day" in qmet:
                        return True
        except Exception:
            pass
        return False

    for attempt in range(1, attempts + 1):
        suggested_wait: float | None = None
        last_exc: Exception | None = None
        active_models = [m for m in model_candidates if _get_gemini_tts_model_cooldown_left(m) <= 1.0]
        if not active_models:
            soonest_left = min(_get_gemini_tts_model_cooldown_left(m) for m in model_candidates)
            if soonest_left > 120.0:
                print(f"[Gemini TTS] All {len(model_candidates)} Gemini TTS models in RPD cooldown ({int(soonest_left)}s left) -> fast fallback.", flush=True)
                return False
            active_models = list(model_candidates)
        for cand_model in active_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent"
            cand_low = cand_model.lower()
            if cand_low.startswith("gemini-3.8"):
                part_obj: dict[str, Any] = {"text": prompt}
                if eff_style:
                    part_obj["speechMetadata"] = {"style": eff_style}
            elif cand_low.startswith("gemini-3.1"):
                part_obj = {"text": f"{bracket_tag} {prompt}"}
            else:
                part_obj = {"text": prompt}
            payload = {
                "contents": [{"role": "user", "parts": [part_obj]}],
                "generationConfig": base_gen_cfg,
            }
            try:
                elapsed = _t.monotonic() - _GEMINI_TTS_LAST_NET_TS
                if _GEMINI_TTS_LAST_NET_TS > 0.0 and elapsed < _GEMINI_TTS_MIN_GAP_SEC:
                    _t.sleep(_GEMINI_TTS_MIN_GAP_SEC - elapsed)
                _GEMINI_TTS_LAST_NET_TS = _t.monotonic()
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(url, headers=headers, json=payload)
                _record_gemini_tts_event(cand_model, api_call=1)
                _GEMINI_TTS_LAST_NET_TS = _t.monotonic()
                if resp.status_code in (429, 500, 502, 503, 504):
                    if resp.status_code == 429:
                        ra_raw = _parse_retry_after_raw(resp)
                        if _is_true_rpd_exhaustion(resp, ra_raw):
                            cd_sec = min(3600.0, float(ra_raw) if ra_raw else 1200.0)
                            _GEMINI_TTS_MODEL_COOLDOWN_UNTIL[cand_model] = _t.monotonic() + cd_sec
                            _record_gemini_tts_event(cand_model, rpd_exhausted_sec=cd_sec)
                            print(f"[Gemini TTS] RPD exhausted ({cand_model}/{voice_name}) -> cooldown {int(cd_sec)}s, switching bucket...", flush=True)
                            last_exc = RuntimeError("HTTP 429 RPD")
                            continue
                        ra_clamped = max(8.0, min(35.0, float(ra_raw) if ra_raw is not None else 15.0))
                        suggested_wait = ra_clamped if suggested_wait is None else min(suggested_wait, ra_clamped)
                    print(f"[Gemini TTS] HTTP {resp.status_code} ({cand_model}/{voice_name}) -> rotating sibling...", flush=True)
                    last_exc = RuntimeError(f"HTTP {resp.status_code}")
                    continue
                if resp.status_code >= 400:
                    msg = ""
                    try:
                        msg = str((resp.json().get("error") or {}).get("message") or "")[:180]
                    except Exception:
                        msg = ""
                    print(f"[Gemini TTS] HTTP {resp.status_code} ({cand_model}/{voice_name}): {msg or 'request rejected'}", flush=True)
                    return False

                data = resp.json()
                audio_b64 = ""
                mime_type = ""
                for cand in (data.get("candidates") or []):
                    for part in ((cand.get("content") or {}).get("parts") or []):
                        inl = part.get("inlineData") or part.get("inline_data") or {}
                        if inl.get("data"):
                            audio_b64 = str(inl["data"])
                            mime_type = str(inl.get("mimeType") or inl.get("mime_type") or "")
                            break
                    if audio_b64:
                        break
                if not audio_b64:
                    raise RuntimeError("No inline audio returned")

                raw_bytes = base64.b64decode(audio_b64)
                out_wav.parent.mkdir(parents=True, exist_ok=True)
                mime_low = mime_type.lower()
                if "l16" in mime_low or "pcm" in mime_low or not mime_low:
                    rate_m = re.search(r"rate=(\d+)", mime_low)
                    src_rate = int(rate_m.group(1)) if rate_m else 24000
                    if src_rate == 24000:
                        with _wave.open(str(out_wav), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(24000)
                            wf.writeframes(raw_bytes)
                    else:
                        tmp_raw = out_wav.with_name(f"{out_wav.stem}_gpcm.wav")
                        with _wave.open(str(tmp_raw), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(src_rate)
                            wf.writeframes(raw_bytes)
                        ff_bin = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe") or "ffmpeg"
                        subprocess.run(
                            [ff_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                            check=True,
                            timeout=45,
                        )
                        tmp_raw.unlink(missing_ok=True)
                else:
                    tmp_in = out_wav.with_name(f"{out_wav.stem}_gin.bin")
                    tmp_in.write_bytes(raw_bytes)
                    ff_bin = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe") or "ffmpeg"
                    subprocess.run(
                        [ff_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_in), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                        check=True,
                        timeout=45,
                    )
                    tmp_in.unlink(missing_ok=True)

                if out_wav.exists() and out_wav.stat().st_size > 1000:
                    try:
                        with _wave.open(str(out_wav), "rb") as wf_chk:
                            dur_sec = wf_chk.getnframes() / float(max(1, wf_chk.getframerate()))
                        max_dur = max(4.0, len(clean_text.split()) * 0.55 + 2.5 + max(0.0, float(extra_pause_sec)))
                        if dur_sec > max_dur:
                            out_wav.unlink(missing_ok=True)
                            print(f"[Gemini TTS] Rejected abnormal duration ({dur_sec:.1f}s > {max_dur:.1f}s) — possible prompt leak", flush=True)
                            return False
                    except Exception:
                        pass
                    try:
                        GEMINI_TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                        tmp_c = cached_p.with_name(f"{cached_p.stem}_{os.getpid()}.tmp.wav")
                        shutil.copy2(str(out_wav), str(tmp_c))
                        os.replace(str(tmp_c), str(cached_p))
                        _prune_gemini_tts_cache()
                    except Exception:
                        pass
                    return True
                raise RuntimeError("Decoded Gemini WAV is empty")
            except Exception as exc:
                _GEMINI_TTS_LAST_NET_TS = _t.monotonic()
                last_exc = exc
                print(f"[Gemini TTS] attempt {attempt}/{attempts} failed ({cand_model}/{voice_name}): {type(exc).__name__}: {exc}", flush=True)
        if attempt < attempts:
            if all(_get_gemini_tts_model_cooldown_left(m) > 120.0 for m in model_candidates):
                print("[Gemini TTS] All Gemini TTS models in RPD cooldown -> fast fallback.", flush=True)
                return False
            delay = suggested_wait if suggested_wait is not None else backoffs[min(attempt - 1, len(backoffs) - 1)]
            print(f"[Gemini TTS] All Gemini siblings busy ({last_exc}) -> sleeping {delay:.1f}s before retry {attempt+1}/{attempts}", flush=True)
            _t.sleep(delay)
    return False


_VIENEU_SOUTH_GROUP = "🎭 VieNeu-TTS Miền Nam (GPU · 48kHz · 0đ · Có cảm xúc [cười]/[thở dài])"
VIENEU_SOUTHERN_VOICE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "vieneu_south_adam",
        "label": "🎙️ Adam · Nam Miền Nam (Tự nhiên · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Adam",
        "region": "south",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "vieneu_south_thaison",
        "label": "🎙️ Thái Sơn · Nam Miền Nam (Kể chuyện · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Thái Sơn",
        "region": "south",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "vieneu_south_minhtriet",
        "label": "🎙️ Minh Triết · Nam Miền Nam (Tin tức · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Minh Triết",
        "region": "south",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "vieneu_south_ductri",
        "label": "🎙️ Đức Trí · Nam Miền Nam (Đọc truyện · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Đức Trí",
        "region": "south",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "male",
    },
    {
        "id": "vieneu_south_thuydung",
        "label": "🎙️ Thùy Dung · Nữ Miền Nam (Tin tức · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Thùy Dung",
        "region": "south",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
    {
        "id": "vieneu_south_thucdoan",
        "label": "🎙️ Thục Đoan · Nữ Miền Nam (Kể chuyện · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Thục Đoan",
        "region": "south",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "vieneu_south_myduyen",
        "label": "🎙️ Mỹ Duyên · Nữ Miền Nam (Đọc truyện · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Mỹ Duyên",
        "region": "south",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
    {
        "id": "vieneu_south_kimthanh",
        "label": "🎙️ Kim Thanh · Nữ Miền Nam (Đọc truyện · 48kHz)",
        "group": _VIENEU_SOUTH_GROUP,
        "tts_engine": "vieneu_preset",
        "vieneu_voice": "Kim Thanh",
        "region": "south",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "soft",
        "gender": "female",
    },
]

_VIETVOICE_SOUTH_GROUP = "🌴 VietVoice-TTS Miền Nam (ONNX · 0đ · Khóa 1 giọng cố định)"
VIETVOICE_SOUTHERN_VOICE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "vietvoice_south_nam_interview",
        "label": "🌴 Nam Miền Nam · Trò chuyện tự nhiên (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "male",
        "vietvoice_area": "southern",
        "vietvoice_group": "interview",
        "vietvoice_sample_file": "HTVTinTuc_20403_edf205d2.wav",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "vietvoice_south_nam_story",
        "label": "🌴 Nam Miền Nam · Kể chuyện (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "male",
        "vietvoice_area": "southern",
        "vietvoice_group": "story",
        "vietvoice_sample_file": "VoizFM_iVixmyBVbP0_036.wav",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "male",
    },
    {
        "id": "vietvoice_south_nam_review",
        "label": "🌴 Nam Miền Nam · Review / Bình luận (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "male",
        "vietvoice_area": "southern",
        "vietvoice_group": "review",
        "vietvoice_sample_file": "HuynhDuyKhuongofficial_2969_edc455ce.wav",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
    {
        "id": "vietvoice_south_nu_interview",
        "label": "🌴 Nữ Miền Nam · Trò chuyện tự nhiên (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "female",
        "vietvoice_area": "southern",
        "vietvoice_group": "interview",
        "vietvoice_sample_file": "HTVTinTuc_14250_1b71bf9e.wav",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "vietvoice_south_nu_story",
        "label": "🌴 Nữ Miền Nam · Kể chuyện (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "female",
        "vietvoice_area": "southern",
        "vietvoice_group": "story",
        "vietvoice_sample_file": "muaradio360_UzcqjaKIVW4_751.wav",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "vietvoice_south_nu_review",
        "label": "🌴 Nữ Miền Nam · Review / Bình luận (VietVoice)",
        "group": _VIETVOICE_SOUTH_GROUP,
        "tts_engine": "vietvoice_tts",
        "vietvoice_gender": "female",
        "vietvoice_area": "southern",
        "vietvoice_group": "review",
        "vietvoice_sample_file": "dienmay_2280_35f7e9cb.wav",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "female",
    },
]

FREE_VOICE_CATALOG: list[dict[str, Any]] = [
    # Chỉ giữ đúng 2 giọng Edge Neural chuẩn gốc (+0Hz nguyên bản, không kéo pitch méo tiếng, không chọn nhầm F5/Piper)
    {
        "id": "edge_hoaimy_koc",
        "label": "👩 Hoài My · Tự nhiên",
        "group": "☁️ Edge-TTS Online (0đ · Không có cảm xúc/cười)",
        "tts_engine": "edge_tts",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "neutral",
        "gender": "female",
    },
    {
        "id": "edge_namminh_review",
        "label": "👨 Nam Minh · Tự nhiên",
        "group": "☁️ Edge-TTS Online (0đ · Không có cảm xúc/cười)",
        "tts_engine": "edge_tts",
        "edge_voice": "vi-VN-NamMinhNeural",
        "edge_rate": "+2%",
        "edge_pitch": "+0Hz",
        "vocal_eq": "crisp",
        "gender": "male",
    },
]

RANDOM_VOICE_MODES: list[dict[str, str]] = [
    {
        "id": "random_neural",
        "label": "🎲 Random: Hoài My / Nam Minh (+0Hz)",
    },
]


VOICE_LABELS_FILE = PROJECT_ROOT / "03_voice_clone" / "voice_labels.json"


def load_voice_labels() -> dict[str, str]:
    """Load custom user display names for voice clone profiles."""
    if not VOICE_LABELS_FILE.exists():
        return {}
    try:
        data = json.loads(VOICE_LABELS_FILE.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            return {str(k): str(v).strip() for k, v in data.items() if str(k).strip() and str(v).strip()}
    except Exception:
        pass
    return {}


def save_voice_label(profile_id: str, display_name: str) -> dict[str, str]:
    """Persist or clear a friendly display name for a voice clone profile."""
    pid = str(profile_id or "").strip()
    if not pid:
        return load_voice_labels()
    labels = load_voice_labels()
    clean_name = str(display_name or "").strip()
    if clean_name:
        labels[pid] = clean_name[:80]
    else:
        labels.pop(pid, None)
    VOICE_LABELS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = VOICE_LABELS_FILE.with_suffix(".tmp.json")
    tmp_p.write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_p.replace(VOICE_LABELS_FILE)
    return labels


VOICE_PERSONAS_FILE = PROJECT_ROOT / "03_voice_clone" / "voice_personas.json"


def _normalize_persona_key(profile_id: str) -> str:
    raw = str(profile_id or "").strip()
    if raw.startswith("f5_profile:"):
        raw = raw.split(":", 1)[1].strip()
    return raw


def acting_profiles(profile_id):
    key = _normalize_persona_key(profile_id)
    if key == "f5_clone_default":
        key = "default"
    return load_voice_personas().get(key, {}).get("acting", {})


def acting_refs(profile_id):
    mapping = acting_profiles(profile_id)
    if not mapping:
        return {}
    files = {p["profile_id"]: p["ref_audio"] for p in _discover_f5_voice_profiles() if p.get("ref_audio")}
    return {mood:files[pid] for mood,pid in mapping.items() if pid in files}


def load_voice_personas(personas_file: Path | None = None) -> dict[str, dict[str, str]]:
    """Load saved speaker_name & default_sticker bindings per voice profile."""
    fp = Path(personas_file or VOICE_PERSONAS_FILE)
    if not fp.exists():
        return {}
    try:
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return {}
        out: dict[str, dict[str, str]] = {}
        for k, v in data.items():
            key = str(k or "").strip()
            if not key or not isinstance(v, dict):
                continue
            sname = str(v.get("speaker_name") or "").strip()[:40]
            dstk = str(v.get("default_sticker") or "").strip()[:120]
            acting = v.get("acting")
            refs = {k:v for k,v in acting.items() if k in ("warm","lively","serious") and isinstance(v,str) and v} if isinstance(acting,dict) else {}
            if sname or dstk or refs:
                out[key] = {"speaker_name": sname, "default_sticker": dstk, **({"acting":refs} if refs else {})}
        return out
    except Exception:
        return {}


def save_voice_persona(
    profile_id: str,
    *,
    speaker_name: str = "",
    default_sticker: str = "",
    acting: dict[str,str] | None = None,
    personas_file: Path | None = None,
) -> dict[str, dict[str, str]]:
    """Save or clear speaker_name & default_sticker bound to a voice profile."""
    key = _normalize_persona_key(profile_id)
    fp = Path(personas_file or VOICE_PERSONAS_FILE)
    personas = load_voice_personas(fp)
    if not key:
        return personas
    sname = str(speaker_name or "").strip()[:40]
    dstk = str(default_sticker or "").strip()[:120]
    refs = personas.get(key, {}).get("acting", {}) if acting is None else acting
    if sname or dstk or refs:
        personas[key] = {"speaker_name": sname, "default_sticker": dstk, **({"acting":refs} if refs else {})}
    else:
        personas.pop(key, None)
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = fp.with_suffix(".tmp.json")
    tmp_p.write_text(json.dumps(personas, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_p.replace(fp)
    return personas


def _read_voice_snippet_and_dur(audio_path: Path, txt_candidates: list[Path]) -> tuple[float, str]:
    """Read audio duration (seconds) and short reference text preview quickly."""
    dur = 0.0
    if audio_path.suffix.lower() == ".wav" and audio_path.exists():
        try:
            with wave.open(str(audio_path), "rb") as wf:
                fr = wf.getframerate()
                if fr > 0:
                    dur = wf.getnframes() / float(fr)
        except Exception:
            dur = 0.0
    if dur <= 0.0 and audio_path.exists():
        try:
            import soundfile as _sf

            info = _sf.info(str(audio_path))
            dur = float(info.duration or 0.0)
        except Exception:
            dur = 0.0
    snip = ""
    for tp in txt_candidates:
        if tp.exists():
            try:
                raw = tp.read_text(encoding="utf-8-sig").strip()
                if raw:
                    snip = re.sub(r"\s+", " ", raw)
                    if len(snip) > 42:
                        snip = snip[:42].rstrip() + "..."
                    break
            except Exception:
                pass
    return dur, snip


def _discover_f5_voice_profiles() -> list[dict[str, Any]]:
    labels = load_voice_labels()
    profiles: list[dict[str, Any]] = []
    group_user = "🎙️ Giọng Mẫu Của Bạn (F5-TTS / VieNeu · 0đ)"

    main_wav: Path | None = None
    for vdir in (PROJECT_ROOT / "03_voice_clone" / "model", PROJECT_ROOT / "03_voice_clone"):
        for ext in SUPPORTED_AUDIO_EXTS:
            cand = vdir / f"giong_mau{ext}"
            if cand.exists():
                main_wav = cand
                break
        if main_wav is not None:
            break
    if main_wav is not None:
        m_dur, m_snip = _read_voice_snippet_and_dur(main_wav, [DEFAULT_REF_TEXT_FILE, FALLBACK_REF_TEXT_FILE])
        m_name = labels.get("default") or "Giọng Mẫu Chính"
        meta_parts = []
        if m_dur > 0.1:
            meta_parts.append(f"{m_dur:.0f}s")
        if m_snip:
            meta_parts.append(f'"{m_snip}"')
        meta_txt = f" ({' · '.join(meta_parts)})" if meta_parts else ""
        try:
            rel_main = main_wav.relative_to(PROJECT_ROOT).as_posix()
        except Exception:
            rel_main = "03_voice_clone/model/giong_mau.wav"
        profiles.append(
            {
                "id": "f5_clone_default",
                "profile_id": "default",
                "display_name": m_name,
                "label": f"⭐ {m_name}{meta_txt}",
                "group": group_user,
                "tts_engine": "f5_tts",
                "ref_audio": None,
                "audio_url": f"/files/{rel_main}",
                "speed": 1.04,
                "vocal_eq": "neutral",
                "gender": "custom",
                "is_default": True,
            }
        )

    voices_dir = PROJECT_ROOT / "03_voice_clone" / "voices"
    if voices_dir.exists():
        for p in sorted(voices_dir.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in SUPPORTED_AUDIO_EXTS:
                continue
            if "_orig_backup" in p.parts:
                continue
            rel_id = p.relative_to(voices_dir).with_suffix("").as_posix()
            if rel_id in ("nam_minh_local_ref", "hoai_my_local_ref"):
                continue
            dur, snip = _read_voice_snippet_and_dur(p, [p.with_suffix(".txt")])
            disp_name = labels.get(rel_id) or labels.get(p.stem) or p.stem
            meta_parts = []
            if dur > 0.1:
                meta_parts.append(f"{dur:.0f}s")
            if snip:
                meta_parts.append(f'"{snip}"')
            meta_txt = f" ({' · '.join(meta_parts)})" if meta_parts else ""
            rel_file = p.relative_to(PROJECT_ROOT).as_posix()
            profiles.append(
                {
                    "id": f"f5_profile:{rel_id}",
                    "profile_id": rel_id,
                    "display_name": disp_name,
                    "label": f"🎙️ {disp_name}{meta_txt}",
                    "group": group_user,
                    "tts_engine": "f5_tts",
                    "ref_audio": str(p),
                    "audio_url": f"/files/{rel_file}",
                    "speed": 1.05,
                    "vocal_eq": "neutral",
                    "gender": "custom",
                    "is_default": False,
                }
            )
    return profiles


def list_free_voice_catalog() -> dict[str, Any]:
    """Voice catalog: user cloned voices + VietVoice Southern + VieNeu Southern + Edge + Gemini TTS."""
    g_cfg = get_gemini_tts_config()
    has_f5_model = DEFAULT_MODEL_CKPT.exists()
    has_vv = has_vietvoice_tts()
    has_vn = has_vieneu_tts()
    presets: list[dict[str, Any]] = []
    for fp in _discover_f5_voice_profiles():
        item = dict(fp)
        item["available"] = bool(has_f5_model or has_vn)
        presets.append(item)
    for vp in VIETVOICE_SOUTHERN_VOICE_CATALOG:
        item = dict(vp)
        item["available"] = bool(has_vv)
        presets.append(item)
    for np_item in VIENEU_SOUTHERN_VOICE_CATALOG:
        item = dict(np_item)
        item["available"] = bool(has_vn)
        presets.append(item)
    presets.extend(dict(p) for p in FREE_VOICE_CATALOG)
    for gp in GEMINI_TTS_VOICE_CATALOG:
        item = dict(gp)
        item["requires_gemini_tts_key"] = True
        item["available"] = bool(g_cfg["ready"])
        presets.append(item)
    return {
        "presets": presets,
        "random_modes": [dict(m) for m in RANDOM_VOICE_MODES],
        "accents": [
            {"id": "south", "label": "Miền Nam (Sài Gòn)"},
            {"id": "north", "label": "Miền Bắc (Hà Nội)"},
            {"id": "central", "label": "Miền Trung"},
            {"id": "neutral", "label": "Tự nhiên (Mặc định AI)"},
        ],
        "count": len(presets),
        "gemini_tts_ready": bool(g_cfg["ready"]),
        "gemini_tts_model": g_cfg["model"],
        "vietvoice_tts_ready": bool(has_vv),
        "vieneu_tts_ready": bool(has_vn),
    }


def resolve_voice_preset(preset_id: str) -> dict[str, Any]:
    pid = (preset_id or "").strip()
    pid_low = pid.lower()
    catalog = list_free_voice_catalog()["presets"]
    catalog_map = {item["id"]: item for item in catalog}
    if pid in catalog_map:
        return dict(catalog_map[pid])
    case_ids = {
        p["id"].lower(): p["id"]
        for p in (*VIETVOICE_SOUTHERN_VOICE_CATALOG, *VIENEU_SOUTHERN_VOICE_CATALOG, *GEMINI_TTS_VOICE_CATALOG)
    }
    if pid_low == "gemini_sadachbia_nu_hoat":
        pid = "gemini_sadachbia_nam_hoat"
    elif pid_low in case_ids:
        pid = case_ids[pid_low]
    elif pid_low in ("edge_namminh_review", "edge_namminh_warm", "edge_namminh_fast", "edge_namminh_deep", "edge_namminh_podcast", "f5_namminh_local") or "namminh" in pid_low or "nam_minh" in pid_low:
        pid = "edge_namminh_review"
    else:
        pid = "edge_hoaimy_koc"

    if pid in catalog_map:
        return dict(catalog_map[pid])
    return dict(catalog[0])


def pick_random_voice_presets(mode: str, count: int = 3) -> list[dict[str, Any]]:
    import random as _rnd

    catalog = list_free_voice_catalog()["presets"]
    has_f5_model = DEFAULT_MODEL_CKPT.exists()
    mode_key = (mode or "random_neural").strip()

    if mode_key == "random_neural":
        pool = [p for p in catalog if p["tts_engine"] == "edge_tts"]
    elif mode_key == "random_piper_neural":
        pool = [p for p in catalog if p["tts_engine"] in ("edge_tts", "piper_tts")]
    else:
        pool = [p for p in catalog if p["tts_engine"] != "f5_tts" or has_f5_model]

    if not pool:
        pool = [p for p in catalog if p["tts_engine"] == "edge_tts"]

    picked: list[dict[str, Any]] = []
    if len(pool) <= count:
        shuffled = list(pool)
        _rnd.shuffle(shuffled)
        while len(picked) < count:
            picked.append(dict(shuffled[len(picked) % len(shuffled)]))
        return picked

    # Encourage diversity across engines/genders when picking 3 voices
    females = [p for p in pool if p.get("gender") == "female"]
    males = [p for p in pool if p.get("gender") == "male"]
    others = [p for p in pool if p.get("gender") not in ("female", "male")]
    used_ids: set[str] = set()
    for bucket in (females, males, others):
        if bucket and len(picked) < count:
            choice = _rnd.choice(bucket)
            if choice["id"] not in used_ids:
                picked.append(dict(choice))
                used_ids.add(choice["id"])
    remaining = [p for p in pool if p["id"] not in used_ids]
    _rnd.shuffle(remaining)
    for item in remaining:
        if len(picked) >= count:
            break
        picked.append(dict(item))
    _rnd.shuffle(picked)
    return picked[:count]

# Bảng phiên âm các từ tiếng Anh TikTok Shop phổ biến sang cách đọc tiếng Việt cho F5-TTS
ENGLISH_PHONETIC_MAP: list[tuple[str, str]] = [
    (r"\bhead\s*(?:&|and)\s*shoulders\b", "hét en sâu đơ"),
    (r"\bniacinamide\b", "ni a xi na mai"),
    (r"\bmenthol\b", "men thô"),
    (r"\b5\s*in\s*1\b", "năm trong một"),
    (r"\b5in1\b", "năm trong một"),
    (r"\btonic\b", "tô ních"),
    (r"\bleave[- ]on\b", "líp on"),
    (r"\b(\d+)\s*ml\b", r"\1 mi li lít"),
    (r"\bpantene\b", "Pan ten"),
    (r"\bmiracles\b", "Mi ra cồ"),
    (r"\bfreeship\s+xtra\b", "miễn phí vận chuyển"),
    (r"\bfree\s*ship\b", "miễn phí vận chuyển"),
    (r"\bflash\s*sale\b", "giảm giá sốc"),
    (r"\bbest\s*seller\b", "bán chạy hàng đầu"),
    (r"\blive\s*stream\b", "phát trực tiếp"),
    (r"\btik\s*tok\s*shop\b", "tích tóc sóp"),
    (r"\btik\s*tok\b", "tích tóc"),
    (r"\bvoucher\b", "mã giảm giá"),
    (r"\bfeedback\b", "phản hồi"),
    (r"\bskincare\b", "dưỡng da"),
    (r"\bmakeup\b", "trang điểm"),
    (r"\bunbox\b", "mở hộp"),
    (r"\breview\b", "đánh giá"),
    (r"\bcomment\b", "bình luận"),
    (r"\bfollow\b", "theo dõi"),
    (r"\binbox\b", "nhắn tin"),
    (r"\border\b", "đặt hàng"),
    (r"\bcombo\b", "com bo"),
    (r"\bserum\b", "xê rum"),
    (r"\btoner\b", "nước cân bằng"),
    (r"\bcheck\b", "kiểm tra"),
    (r"\bdeal\s+hời\b", "giá hời"),
    (r"\bdeal\b", "ưu đãi"),
    (r"\bsale\b", "giảm giá"),
    (r"\bsize\b", "sai"),
    (r"\bform\b", "phom"),
    (r"\blink\b", "linh"),
    (r"\bshop\b", "sóp"),
    (r"\bship\b", "síp"),
    (r"\blive\b", "lai"),
    (r"\bhot\b", "hót"),
    (r"\btop\b", "tóp"),
    (r"\bvip\b", "víp"),
]


def configure_runtime_paths() -> None:
    """Bổ sung đường dẫn FFmpeg (WinGet) và DLL CUDA trên Windows trước khi nạp thư viện."""
    if os.name != "nt":
        return

    extra_dirs: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        winget_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if winget_dir.exists():
            for pkg in winget_dir.glob("Gyan.FFmpeg*"):
                for exe in pkg.rglob("ffmpeg.exe"):
                    extra_dirs.append(exe.parent)
                    break

    site_pkgs = Path(sys.executable).resolve().parent.parent / "Lib" / "site-packages"
    for rel in [Path("torch/lib"), Path("ctranslate2")]:
        p = site_pkgs / rel
        if p.exists():
            extra_dirs.append(p)
    nvidia_dir = site_pkgs / "nvidia"
    if nvidia_dir.exists():
        for bin_dir in nvidia_dir.glob("*/bin"):
            if bin_dir.is_dir():
                extra_dirs.append(bin_dir)

    current_path = os.environ.get("PATH", "")
    for d in extra_dirs:
        s = str(d)
        if s not in current_path:
            current_path = s + os.pathsep + current_path
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(s)
            except OSError:
                pass
    os.environ["PATH"] = current_path


configure_runtime_paths()


def _preload_cuda_dlls() -> bool:
    """Nạp sẵn các DLL CUDA trên Windows; trả về False nếu thiếu cublas64_12.dll để chuyển CPU."""
    if os.name != "nt":
        return True
    import ctypes

    configure_runtime_paths()
    site_pkgs = Path(sys.executable).resolve().parent.parent / "Lib" / "site-packages"
    search_dirs = [gpu_runtime.torch_lib(), site_pkgs / "ctranslate2"]
    nvidia_dir = site_pkgs / "nvidia"
    if nvidia_dir.exists():
        search_dirs.extend(p for p in nvidia_dir.glob("*/bin") if p.is_dir())

    for d in search_dirs:
        if not d.exists():
            continue
        for pat in ("cudart64_*.dll", "cublasLt64_12.dll", "cublas64_12.dll", "cudnn64_*.dll"):
            for dll_p in d.glob(pat):
                try:
                    ctypes.WinDLL(str(dll_p))
                except OSError:
                    pass

    for candidate in [*(d / "cublas64_12.dll" for d in search_dirs if d.exists()), Path("cublas64_12.dll")]:
        try:
            ctypes.WinDLL(str(candidate))
            return True
        except OSError:
            continue
    return False


def patch_torchaudio_load() -> None:
    """
    Monkey-patch torchaudio.load dùng soundfile làm fallback an toàn trên Windows
    (tránh lỗi thiếu DLL của torchcodec khi đọc file .wav).
    """
    import soundfile as sf
    gpu_runtime.READY.wait()
    import torch
    import torchaudio
    if getattr(torchaudio.load, "_openreel", False):
        return

    orig_load = torchaudio.load

    def safe_load(uri: Any, *args: Any, **kwargs: Any):
        try:
            return orig_load(uri, *args, **kwargs)
        except Exception:
            data, sr = sf.read(str(uri), dtype="float32", always_2d=True)
            # soundfile trả về (frames, channels) -> chuyển thành (channels, frames)
            tensor = torch.from_numpy(data.T.copy())
            return tensor, sr

    safe_load._openreel = True
    torchaudio.load = safe_load


_CACHED_F5_MODEL: Any = None


def cuda_failure(exc):
    return any(token in str(exc).lower() for token in ("cuda", "cudnn", "cublas", "out of memory"))


def get_cached_f5_model(cpu_retry=False) -> Any:
    """Lazy-load and cache F5TTS_Base in memory across sequential videos."""
    global _CACHED_F5_MODEL
    if _CACHED_F5_MODEL is not None and not cpu_retry:
        return _CACHED_F5_MODEL
    if not DEFAULT_MODEL_CKPT.exists() or not DEFAULT_VOCAB_FILE.exists():
        raise FileNotFoundError("Thiếu model F5-TTS-Vietnamese (model_last.pt / vocab.txt).")
    configure_runtime_paths()
    patch_torchaudio_load()
    from f5_tts.api import F5TTS

    def create(device):
        return F5TTS(model="F5TTS_Base", ckpt_file=str(DEFAULT_MODEL_CKPT),
                     vocab_file=str(DEFAULT_VOCAB_FILE), device=device)

    if not cpu_retry:
        device = select_device()
        try:
            _CACHED_F5_MODEL = create(device)
        except Exception as exc:
            if device != "cuda" or not cuda_failure(exc):
                raise
            cpu_retry = True
    if cpu_retry:
        _CACHED_F5_MODEL = None
        gpu_runtime.report("F5", "CPU · lỗi CUDA")
        return create("cpu")
    return _CACHED_F5_MODEL


def release_f5_if_needed(model):
    global _CACHED_F5_MODEL
    torch = sys.modules.get("torch")
    if model is _CACHED_F5_MODEL and torch and torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        if total <= 4 * 1024**3 or free < 2 * 1024**3:
            _CACHED_F5_MODEL = None


_CACHED_VIENEU_MODEL: Any = None
VIENEU_EMOTION_TAG_RE = re.compile(
    r"\[(?:cười|cuoi|cười\s+nhẹ|cuoi\s+nhe|cười\s+khẽ|cuoi\s+khe|cười\s+khúc\s+khích|cuoi\s+khuc\s+khich|"
    r"chuckle|chuckles|laughing|laugh|giggles|awkward\s+laugh|snickers|"
    r"thở\s+dài|tho\s+dai|thở\s+dài\s+nhẹ|tho\s+dai\s+nhe|thở\s+hổn\s+hển|tho\s+hon\s+hen|"
    r"sigh|sighs|relieved|disappointed|"
    r"hắng\s+giọng|hang\s+giong|tằng\s+hắng|tang\s+hang|clear\s+throat|clears\s+throat|"
    r"thì\s+thầm|thi\s+tham|whispering|whisper|"
    r"ngạc\s+nhiên|ngac\s+nhien|bất\s+ngờ|bat\s+ngo|há\s+hốc|ha\s+hoc|gasps|gasp|surprised|"
    r"smacks\s+lips|excited|cheering|yelling|shouting|exclaims|thinking|hmm|confused|hesitates|sobbing|crying)\]",
    re.IGNORECASE,
)
_RESIDUAL_STAGE_TAG_RE = re.compile(r"\[(?!(?:SFX|sfx):)[^\]\d]{2,28}\]")


def strip_vieneu_emotion_tags(text: str) -> str:
    """Remove inline emotion/stage-direction bracket tags so subtitles and TTS never speak or display them."""
    s = VIENEU_EMOTION_TAG_RE.sub("", str(text or ""))
    s = _RESIDUAL_STAGE_TAG_RE.sub("", s)
    s = re.sub(r"\s+([.,!?…;:])", r"\1", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def has_vieneu_tts() -> bool:
    """Return True if optional `vieneu` package is importable in the current environment."""
    try:
        import importlib.util
        return importlib.util.find_spec("vieneu") is not None
    except Exception:
        return False


def get_cached_vieneu_model(cpu_retry: bool = False) -> Any:
    """Lazy-load and cache VieNeu-TTS v3 Turbo (~485 MB VRAM on CUDA, or ONNX on CPU)."""
    global _CACHED_VIENEU_MODEL
    if _CACHED_VIENEU_MODEL is not None and not cpu_retry:
        return _CACHED_VIENEU_MODEL
    configure_runtime_paths()
    from vieneu import Vieneu

    if not cpu_retry:
        device = select_device()
        try:
            _CACHED_VIENEU_MODEL = Vieneu(mode="v3turbo", device=device)
            gpu_runtime.report("VieNeu", str(device).upper())
            return _CACHED_VIENEU_MODEL
        except Exception as exc:
            if device != "cuda" or not cuda_failure(exc):
                raise
            cpu_retry = True
    if cpu_retry:
        _CACHED_VIENEU_MODEL = None
        gpu_runtime.report("VieNeu", "CPU · ONNX")
        _CACHED_VIENEU_MODEL = Vieneu(mode="v3turbo", device="cpu")
        return _CACHED_VIENEU_MODEL
    return _CACHED_VIENEU_MODEL


def release_cached_vieneu_model() -> None:
    """Release cached VieNeu model and free CUDA VRAM before Remotion/NVENC render."""
    global _CACHED_VIENEU_MODEL
    if _CACHED_VIENEU_MODEL is not None:
        try:
            if hasattr(_CACHED_VIENEU_MODEL, "close"):
                _CACHED_VIENEU_MODEL.close()
        except Exception:
            pass
        _CACHED_VIENEU_MODEL = None
    torch = sys.modules.get("torch")
    if torch and torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


def synth_vieneu_preset_wav(
    text: str,
    out_wav: Path,
    *,
    voice_name: str = "Adam",
    temperature: float = 0.68,
    sr: int = 24000,
) -> bool:
    """Synthesize Vietnamese speech using a built-in VieNeu-TTS v3 Turbo preset voice."""
    clean_txt = str(text or "").strip()
    if not clean_txt or not has_vieneu_tts():
        return False
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    vm = get_cached_vieneu_model()
    spoken_txt = apply_default_vlog_phonetics(clean_txt) if callable(globals().get("apply_default_vlog_phonetics")) else clean_txt
    part_wav = vm.infer(
        text=spoken_txt,
        voice=str(voice_name or "Adam").strip() or "Adam",
        temperature=float(temperature),
        apply_watermark=False,
    )
    if part_wav is None or len(part_wav) == 0:
        return False
    import numpy as _np
    import soundfile as _sf

    arr_1d = _np.asarray(part_wav, dtype=_np.float32).reshape(-1)
    if arr_1d.size < 300 or not _np.isfinite(arr_1d).all() or not arr_1d.any():
        return False
    out_sr = int(getattr(vm, "sample_rate", 48000) or 48000)
    ff_bin = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if ff_bin and out_sr != sr:
        tmp_raw = out_p.with_name(f"{out_p.stem}_vnpre.wav")
        _sf.write(str(tmp_raw), arr_1d, out_sr)
        try:
            subprocess.run(
                [ff_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw), "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(out_p)],
                check=True,
                timeout=60,
            )
        finally:
            tmp_raw.unlink(missing_ok=True)
    else:
        _sf.write(str(out_p), arr_1d, out_sr, subtype="PCM_16")
    return out_p.is_file() and out_p.stat().st_size > 800


_CACHED_VIETVOICE_API: Any = None


def has_vietvoice_tts() -> bool:
    """Return True if optional `vietvoicetts` package is importable in the current environment."""
    try:
        import importlib.util
        return importlib.util.find_spec("vietvoicetts") is not None
    except Exception:
        return False


def map_emotion_to_vietvoice(emotion: str, serious_ctx: bool = False) -> str:
    """Map pipeline emotion labels onto VietVoice-TTS native emotion categories."""
    e = str(emotion or "neutral").strip().lower()
    if e in ("amused", "excited", "laugh", "chuckle"):
        return "serious" if serious_ctx else "happy"
    if e in ("surprised", "shocked", "gasp"):
        return "surprised"
    if e == "dramatic":
        return "serious" if serious_ctx else "angry"
    if e == "sigh":
        return "sad"
    return "serious" if serious_ctx else "neutral"


def _resolve_vietvoice_sample_args(
    metadata: list[dict[str, Any]],
    *,
    gender: str = "male",
    area: str = "southern",
    group: str = "interview",
    emotion: str = "neutral",
) -> tuple[str, str, str, str]:
    """Pick a valid (gender, area, group, emotion) tuple so VietVoice never falls back to metadata[0]."""
    g = str(gender or "male").strip().lower()
    a = str(area or "southern").strip().lower()
    grp = str(group or "interview").strip().lower()
    emo = str(emotion or "neutral").strip().lower()
    if not metadata:
        return (g, a, grp, emo)

    def _has(gg: str, aa: str, gr: str, em: str) -> bool:
        return any(
            m.get("gender") == gg and m.get("area") == aa and m.get("group") == gr and m.get("emotion") == em
            for m in metadata
        )

    if _has(g, a, grp, emo):
        return (g, a, grp, emo)
    # Prefer keeping exact gender + regional accent + requested emotion across compatible speaking groups
    for cand_grp in ("interview", "story", "audiobook", "news", "review"):
        if cand_grp != grp and _has(g, a, cand_grp, emo):
            return (g, a, cand_grp, emo)
    # Otherwise keep exact gender + regional accent + requested group with neutral tone
    if _has(g, a, grp, "neutral"):
        return (g, a, grp, "neutral")
    for cand_grp in ("interview", "story", "audiobook", "news", "review"):
        if _has(g, a, cand_grp, "neutral"):
            return (g, a, cand_grp, "neutral")
    # Last resort: any sample matching exact gender + regional accent
    for m in metadata:
        if m.get("gender") == g and m.get("area") == a:
            return (g, a, str(m.get("group") or grp), str(m.get("emotion") or "neutral"))
    return (g, a, grp, emo)


def get_cached_vietvoice_model() -> Any:
    """Lazy-load and cache VietVoice-TTS ONNX session manager (one instance shared across TTS)."""
    global _CACHED_VIETVOICE_API
    if _CACHED_VIETVOICE_API is not None:
        return _CACHED_VIETVOICE_API
    configure_runtime_paths()
    from vietvoicetts import ModelConfig, TTSApi

    _CACHED_VIETVOICE_API = TTSApi(ModelConfig())
    try:
        provs = getattr(getattr(_CACHED_VIETVOICE_API.engine, "model_session_manager", None), "providers", []) or []
        gpu_runtime.report("VietVoice", "CUDA" if "CUDAExecutionProvider" in provs else "CPU · ONNX")
    except Exception:
        pass
    return _CACHED_VIETVOICE_API


def release_cached_vietvoice_model() -> None:
    """Release cached VietVoice ONNX sessions and free GPU VRAM before Remotion/NVENC render."""
    global _CACHED_VIETVOICE_API
    if _CACHED_VIETVOICE_API is not None:
        try:
            if hasattr(_CACHED_VIETVOICE_API, "cleanup"):
                _CACHED_VIETVOICE_API.cleanup()
        except Exception:
            pass
        _CACHED_VIETVOICE_API = None
    import gc as _gc
    _gc.collect()
    torch = sys.modules.get("torch")
    if torch and torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


_VIETVOICE_FIXED_REF_CACHE: dict[str, tuple[str, str]] = {}


def _extract_vietvoice_fixed_ref(api: Any, sample_file: str) -> tuple[str, str] | None:
    """Extract and cache one fixed speaker sample WAV + text from VietVoice model-bin.pt (Voice Identity Lock)."""
    name = str(sample_file or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    cached = _VIETVOICE_FIXED_REF_CACHE.get(name)
    if cached and Path(cached[0]).is_file() and cached[1]:
        return cached
    import tarfile as _tarfile

    mgr = getattr(getattr(api, "engine", None), "model_session_manager", None)
    cfg = getattr(getattr(api, "engine", None), "config", None)
    meta = getattr(mgr, "sample_metadata", []) or []
    match = next((m for m in meta if str(m.get("file_name") or "").strip() == name), None)
    if not match or cfg is None:
        return None
    ref_text = str(match.get("text") or "").strip()
    if not ref_text:
        return None
    ref_dir = Path(tempfile.gettempdir()) / "tiktok_openreel_vietvoice_refs"
    ref_dir.mkdir(parents=True, exist_ok=True)
    out_ref = ref_dir / name
    if not (out_ref.is_file() and out_ref.stat().st_size > 800):
        model_path = cfg.ensure_model_downloaded()
        with _tarfile.open(model_path, "r") as tar:
            fh = tar.extractfile(f"cleaned_audios/{name}")
            if not fh:
                return None
            out_ref.write_bytes(fh.read())
    res = (str(out_ref), ref_text)
    _VIETVOICE_FIXED_REF_CACHE[name] = res
    return res


def synth_vietvoice_tts_wav(
    text: str,
    out_wav: Path,
    *,
    gender: str = "male",
    area: str = "southern",
    group: str = "interview",
    emotion: str = "neutral",
    speed: float = 1.0,
    sample_file: str = "",
    pitch_pct: float = 0.0,
    reference_audio: str | None = None,
    reference_text: str | None = None,
    sr: int = 24000,
) -> bool:
    """Synthesize Southern/regional Vietnamese speech via VietVoice-TTS ONNX (locked speaker when sample_file set)."""
    clean_txt = strip_vieneu_emotion_tags(str(text or "")).strip()
    if not clean_txt or not has_vietvoice_tts():
        return False
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    api = get_cached_vietvoice_model()
    try:
        api.engine.config.speed = max(0.75, min(1.35, float(speed or 1.0)))
    except Exception:
        pass
    tmp_raw = out_p.with_name(f"{out_p.stem}_vvraw.wav")
    try:
        eff_ref_audio = reference_audio
        eff_ref_text = reference_text
        if not (eff_ref_audio and eff_ref_text) and sample_file:
            fixed = _extract_vietvoice_fixed_ref(api, sample_file)
            if fixed is not None:
                eff_ref_audio, eff_ref_text = fixed
            else:
                print(f"[VietVoice Lock WARN] Không trích được mẫu cố định '{sample_file}' -> hủy lượt để tránh đổi sang giọng ngẫu nhiên.", flush=True)
                return False
        if eff_ref_audio and eff_ref_text:
            api.synthesize_to_file(
                clean_txt,
                str(tmp_raw),
                reference_audio=str(eff_ref_audio),
                reference_text=str(eff_ref_text),
            )
        else:
            meta = getattr(getattr(api.engine, "model_session_manager", None), "sample_metadata", []) or []
            rg, ra, rgrp, remo = _resolve_vietvoice_sample_args(
                meta,
                gender=gender,
                area=area,
                group=group,
                emotion=emotion,
            )
            api.synthesize_to_file(
                clean_txt,
                str(tmp_raw),
                gender=rg,
                area=ra,
                group=rgrp,
                emotion=remo,
            )
        if not tmp_raw.is_file() or tmp_raw.stat().st_size <= 800:
            return False
        ff_bin = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if ff_bin:
            vv_filters: list[str] = []
            clamped_pitch = max(-2.0, min(2.0, float(pitch_pct or 0.0)))
            if abs(clamped_pitch) >= 0.5:
                pf = 1.0 + (clamped_pitch / 100.0)
                vv_filters.append(f"aresample={sr},asetrate={int(round(sr * pf))},atempo={1.0 / pf:.5f},aresample={sr}")
            ff_cmd = [ff_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_raw)]
            if vv_filters:
                ff_cmd.extend(["-af", ",".join(vv_filters)])
            ff_cmd.extend(["-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(out_p)])
            subprocess.run(ff_cmd, check=True, timeout=60)
        else:
            import shutil as _sh
            _sh.copy2(str(tmp_raw), str(out_p))
        return out_p.is_file() and out_p.stat().st_size > 800
    finally:
        tmp_raw.unlink(missing_ok=True)


VOICE_PREVIEWS_DIR = PROJECT_ROOT / "06_assets_audio" / "voice_previews"
VOICE_PREVIEW_SAMPLE_TEXT = "Xin chào mấy bạn, hôm nay tụi mình cùng khám phá video mới siêu vui nha!"


def get_permanent_voice_preview_path(preset_id: str, accent: str = "south") -> Path:
    """Return canonical permanent MP3 preview path for any catalog voice preset."""
    spec = resolve_voice_preset(preset_id)
    eng = str(spec.get("tts_engine") or "edge_tts").strip().lower()
    if eng == "gemini_tts":
        norm_acc = normalize_voice_accent(accent)
        return VOICE_PREVIEWS_DIR / f"{spec['id']}__{norm_acc}.mp3"
    return VOICE_PREVIEWS_DIR / f"{spec['id']}.mp3"


def ensure_permanent_voice_preview(
    preset_id: str,
    accent: str = "south",
    *,
    force: bool = False,
) -> tuple[Path, str]:
    """Return (path, media_type) for a voice preview, synthesizing & saving MP3 permanently on miss."""
    spec = resolve_voice_preset(preset_id)
    eng = str(spec.get("tts_engine") or "edge_tts").strip().lower()
    if eng == "f5_tts":
        ref_raw = find_ref_audio(spec.get("ref_audio"))
        if ref_raw and ref_raw.is_file():
            return ref_raw, "audio/wav"
        raise FileNotFoundError("Không tìm thấy file âm thanh mẫu cho giọng này.")

    out_mp3 = get_permanent_voice_preview_path(spec["id"], accent)
    if not force and out_mp3.is_file() and out_mp3.stat().st_size > 1000:
        return out_mp3, "audio/mpeg"

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    norm_acc = normalize_voice_accent(accent)
    with tempfile.TemporaryDirectory() as td:
        tmp_wav = Path(td) / "preview.wav"
        if eng == "gemini_tts":
            g_cfg = get_gemini_tts_config()
            if not g_cfg.get("ready"):
                raise ValueError("Chưa cấu hình Gemini API Key cho giọng đọc TTS trong Cài đặt AI.")
            if is_gemini_tts_all_rpd_exhausted():
                raise PermissionError("Cả 2 model Gemini 3.8 TTS đã hết lượt RPD hôm nay (reset ~14h–15h giờ VN).")
            ok = synth_gemini_tts_wav(
                VOICE_PREVIEW_SAMPLE_TEXT,
                tmp_wav,
                voice_name=str(spec.get("gemini_voice") or "Kore"),
                style_hint=str(spec.get("gemini_style") or ""),
                accent=norm_acc,
                gender=str(spec.get("gender") or ""),
                retries=2,
            )
            if not ok or not tmp_wav.is_file():
                raise RuntimeError("Không tạo được mẫu giọng Gemini lúc này. Thử lại sau vài giây.")
        elif eng == "vieneu_preset":
            if not has_vieneu_tts():
                raise ValueError("Chưa cài đặt VieNeu-TTS trong môi trường Python này.")
            ok = synth_vieneu_preset_wav(
                VOICE_PREVIEW_SAMPLE_TEXT,
                tmp_wav,
                voice_name=str(spec.get("vieneu_voice") or "Adam"),
                temperature=0.68,
            )
            if not ok or not tmp_wav.is_file():
                raise RuntimeError("Không tạo được mẫu giọng VieNeu-TTS lúc này.")
        elif eng == "vietvoice_tts":
            if not has_vietvoice_tts():
                raise ValueError("Chưa cài đặt VietVoice-TTS trong môi trường Python này.")
            ok = synth_vietvoice_tts_wav(
                VOICE_PREVIEW_SAMPLE_TEXT,
                tmp_wav,
                gender=str(spec.get("vietvoice_gender") or spec.get("gender") or "male"),
                area=str(spec.get("vietvoice_area") or "southern"),
                group=str(spec.get("vietvoice_group") or "interview"),
                emotion="happy",
                sample_file=str(spec.get("vietvoice_sample_file") or ""),
            )
            if not ok or not tmp_wav.is_file():
                raise RuntimeError("Không tạo được mẫu giọng VietVoice-TTS lúc này.")
        else:
            from longform_vlog import _synth_edge_tts_wav
            ok = _synth_edge_tts_wav(
                VOICE_PREVIEW_SAMPLE_TEXT,
                tmp_wav,
                str(spec.get("edge_voice") or "vi-VN-HoaiMyNeural"),
                str(spec.get("edge_rate") or "+2%"),
                str(spec.get("edge_pitch") or "+0Hz"),
                retries=3,
            )
            if not ok or not tmp_wav.is_file():
                raise RuntimeError("Không tạo được mẫu giọng Edge-TTS lúc này.")

        ff_bin = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if not ff_bin:
            raise RuntimeError("Thiếu ffmpeg để xuất file nghe thử MP3.")
        tmp_part = out_mp3.with_name(f".{out_mp3.stem}.part.mp3")
        try:
            subprocess.run(
                [
                    ff_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(tmp_wav),
                    "-ac", "1", "-ar", "24000", "-b:a", "128k",
                    str(tmp_part),
                ],
                check=True,
                timeout=60,
            )
            if not tmp_part.is_file() or tmp_part.stat().st_size <= 1000:
                raise RuntimeError("File nghe thử MP3 tạo ra không hợp lệ.")
            tmp_part.replace(out_mp3)
        finally:
            tmp_part.unlink(missing_ok=True)
    return out_mp3, "audio/mpeg"


def find_ref_audio(explicit_path: str | None) -> Path:
    if explicit_path:
        p = Path(explicit_path)
        if not p.is_absolute():
            p = (PROJECT_ROOT / p).resolve()
        if not p.exists():
            raise FileNotFoundError(f"Không tìm thấy file giọng mẫu: {p}")
        return p

    for voice_dir in (PROJECT_ROOT / "03_voice_clone" / "model", PROJECT_ROOT / "03_voice_clone"):
        for ext in SUPPORTED_AUDIO_EXTS:
            candidate = voice_dir / f"giong_mau{ext}"
            if candidate.exists():
                return candidate

    raise FileNotFoundError(
        "Không tìm thấy file giọng mẫu 03_voice_clone/model/giong_mau.(wav|mp3|m4a|flac). "
        "Hãy trích xuất hoặc thu âm giọng thật 8-15s trên Dashboard hoặc chép vào 03_voice_clone/model/giong_mau.wav."
    )


def normalize_reference_audio(src_audio: Path, dst_wav: Path) -> tuple[Path, bool]:
    """
    Chuẩn hóa file giọng mẫu về Mono, 24000Hz, 16-bit PCM, lọc tạp âm nhẹ (highpass 80Hz + loudnorm)
    và cắt khoảng lặng thừa để F5-TTS bám sát âm sắc gốc nhất.
    Trả về (đường dẫn file wav chuẩn hóa, đã bị cắt ngắn từ file >12s hay chưa).
    """
    from pydub import AudioSegment, silence

    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    cleaned_tmp = dst_wav.with_name(f"{dst_wav.stem}_ffclean.wav")
    ffmpeg_exe = shutil.which("ffmpeg")
    load_path = src_audio
    if ffmpeg_exe:
        _clean_filters = (
            "highpass=f=80,lowpass=f=11000,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5:LRA=11",
            "highpass=f=80,lowpass=f=11000,loudnorm=I=-16:TP=-1.5:LRA=11",
        )
        for _af_clean in _clean_filters:
            try:
                subprocess.run(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-i",
                        str(src_audio),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "24000",
                        "-af",
                        _af_clean,
                        "-c:a",
                        "pcm_s16le",
                        str(cleaned_tmp),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=120,
                )
                if cleaned_tmp.exists() and cleaned_tmp.stat().st_size > 1000:
                    load_path = cleaned_tmp
                    break
            except Exception:
                load_path = src_audio

    audio = AudioSegment.from_file(str(load_path))
    if cleaned_tmp.exists():
        try:
            cleaned_tmp.unlink()
        except Exception:
            pass
    audio = audio.set_channels(1).set_frame_rate(24000).set_sample_width(2)

    # Cắt khoảng lặng ở đầu và cuối
    thresh = min(-40.0, audio.dBFS - 16.0) if audio.dBFS != float("-inf") else -42.0
    lead = silence.detect_leading_silence(audio, silence_threshold=thresh)
    audio = audio[lead:]
    trail = silence.detect_leading_silence(audio.reverse(), silence_threshold=thresh)
    if trail > 0 and trail < len(audio):
        audio = audio[: len(audio) - trail]

    was_clipped = False
    if len(audio) > 12000:
        # F5-TTS bám âm sắc chuẩn nhất với đoạn mẫu sạch 6-11s
        chunks = silence.split_on_silence(
            audio,
            min_silence_len=350,
            silence_thresh=thresh,
            keep_silence=180,
            seek_step=10,
        )
        merged = AudioSegment.silent(duration=0, frame_rate=24000)
        for seg in chunks:
            if len(merged) >= 6000 and len(merged) + len(seg) > 11000:
                break
            merged += seg
        if len(merged) < 4000:
            merged = audio[:11000]
        audio = merged
        was_clipped = True

    audio = audio + AudioSegment.silent(duration=50, frame_rate=24000)
    audio.export(str(dst_wav), format="wav")
    return dst_wav, was_clipped


def patch_av_open() -> None:
    """Đảm bảo av.open tương thích giữa faster-whisper và PyAV >= 17 (bỏ metadata_errors)."""
    import av

    if getattr(av.open, "_tiktok_patched", False):
        return
    orig_open = av.open

    def compat_open(*args: Any, **kwargs: Any):
        try:
            return orig_open(*args, **kwargs)
        except TypeError:
            kwargs.pop("metadata_errors", None)
            return orig_open(*args, **kwargs)

    compat_open._tiktok_patched = True  # type: ignore[attr-defined]
    av.open = compat_open


def transcribe_checked(model, audio, check_cancel=None, **kwargs):
    # Consume lazy segments before returning so a CUDA failure never duplicates half a transcript.
    def run(current):
        segments, info = current.transcribe(audio, **kwargs)
        result = []
        for segment in segments:
            if check_cancel:
                check_cancel()
            result.append(segment)
        gpu_runtime.report("Whisper", getattr(getattr(current, "model", None), "device", "?"))
        return result, info

    try:
        return run(getattr(model, "_cpu_retry", model))
    except Exception:
        if check_cancel:
            check_cancel()
        if getattr(getattr(model, "model", None), "device", "") != "cuda" or hasattr(model, "_cpu_retry"):
            raise
        from faster_whisper import WhisperModel
        model._cpu_retry = WhisperModel(model._openreel_size, device="cpu", compute_type="int8")
        return run(model._cpu_retry)


def load_whisper(model_size: str):
    patch_av_open()
    from faster_whisper import WhisperModel

    use_cuda = False
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0 and _preload_cuda_dlls():
            use_cuda = True
    except Exception:
        use_cuda = False

    if use_cuda:
        for compute_type in ("float16", "int8_float16", "int8"):
            try:
                model = WhisperModel(model_size, device="cuda", compute_type=compute_type)
                model._openreel_size = model_size
                return model
            except Exception:
                pass
    return WhisperModel(model_size, device="cpu", compute_type="int8")


def transcribe_audio_text(wav_path: Path, model_size: str = "small") -> str:
    from faster_whisper import WhisperModel

    model = load_whisper(model_size)
    try:
        segments_iter, _ = model.transcribe(
            str(wav_path), language="vi", beam_size=5, vad_filter=True
        )
        text = " ".join(seg.text.strip() for seg in segments_iter if seg.text.strip())
    except Exception as exc:
        print(f"  [WARN] Whisper CUDA transcribe lỗi ({exc}) -> Tự động chuyển sang CPU (int8)...")
        del model
        gc.collect()
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments_iter, _ = model.transcribe(
            str(wav_path), language="vi", beam_size=5, vad_filter=True
        )
        text = " ".join(seg.text.strip() for seg in segments_iter if seg.text.strip())
    model = None
    gc.collect()
    return text.strip()


_DIGITS_VI = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _read_three_digits(num: int, full: bool = False) -> str:
    hundreds = num // 100
    tens = (num % 100) // 10
    units = num % 10
    parts: list[str] = []

    if hundreds > 0 or full:
        parts.append(f"{_DIGITS_VI[hundreds]} trăm")
        if tens == 0 and units > 0:
            parts.append("lẻ")

    if tens > 1:
        parts.append(f"{_DIGITS_VI[tens]} mươi")
        if units == 1:
            parts.append("mốt")
        elif units == 4:
            parts.append("tư")
        elif units == 5:
            parts.append("lăm")
        elif units > 0:
            parts.append(_DIGITS_VI[units])
    elif tens == 1:
        parts.append("mười")
        if units == 5:
            parts.append("lăm")
        elif units > 0:
            parts.append(_DIGITS_VI[units])
    elif units > 0:
        parts.append(_DIGITS_VI[units])

    return " ".join(parts)


def number_to_vietnamese_words(n: int) -> str:
    """Chuyển số nguyên sang cách đọc tiếng Việt tự nhiên cho F5-TTS."""
    if n < 0:
        return "âm " + number_to_vietnamese_words(-n)
    if n == 0:
        return "không"

    units = ["", "nghìn", "triệu", "tỷ"]
    groups: list[int] = []
    while n > 0:
        groups.append(n % 1000)
        n //= 1000

    parts: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        g = groups[idx]
        if g == 0:
            continue
        is_full = idx < len(groups) - 1
        chunk = _read_three_digits(g, full=is_full)
        unit = units[idx] if idx < len(units) else ""
        parts.append(f"{chunk} {unit}".strip())
    return " ".join(parts)


def normalize_vietnamese_numbers(text: str) -> str:
    """Chuẩn hóa ngày tháng, số thập phân và số nguyên sang chữ tiếng Việt khi vinorm không chạy."""
    # Ngày/tháng dạng 14/11 hoặc 14/11/2026
    text = re.sub(
        r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b",
        lambda m: (
            f"ngày {number_to_vietnamese_words(int(m.group(1)))} "
            f"tháng {number_to_vietnamese_words(int(m.group(2)))} "
            f"năm {number_to_vietnamese_words(int(m.group(3)))}"
        ),
        text,
    )
    text = re.sub(
        r"\b(\d{1,2})/(\d{1,2})\b",
        lambda m: (
            f"{number_to_vietnamese_words(int(m.group(1)))} "
            f"tháng {number_to_vietnamese_words(int(m.group(2)))}"
        ),
        text,
    )
    # Số thập phân 1.5 hoặc 1,5
    text = re.sub(
        r"\b(\d+)[.,](\d+)\b",
        lambda m: (
            f"{number_to_vietnamese_words(int(m.group(1)))} phẩy "
            f"{' '.join(_DIGITS_VI[int(d)] for d in m.group(2))}"
            if len(m.group(2)) <= 2
            else f"{number_to_vietnamese_words(int(m.group(1) + m.group(2)))}"
        ),
        text,
    )
    # Số nguyên còn lại
    text = re.sub(
        r"\b\d+\b",
        lambda m: number_to_vietnamese_words(int(m.group(0))),
        text,
    )
    return text


def normalize_vietnamese_script(raw_text: str) -> str:
    """Chuẩn hóa kịch bản tiếng Việt để F5-TTS đọc chuẩn, không ngọng hoặc bỏ chữ."""
    text = raw_text.strip()

    # Áp dụng từ điển phiên âm tùy biến từ brand_brief.json trước
    try:
        brief = load_brand_brief()
        pm = brief.get("phonetic_map") or {}
        for display_tok, spoken_tok in sorted(pm.items(), key=lambda kv: -len(str(kv[0]))):
            dt = str(display_tok).strip()
            st = str(spoken_tok).strip()
            if dt and st:
                text = re.sub(re.escape(dt), st, text, flags=re.IGNORECASE)
    except Exception:
        pass

    # Thay thế từ tiếng Anh TikTok Shop sang phiên âm tiếng Việt (tránh thay chồng chéo)
    for pattern, repl in ENGLISH_PHONETIC_MAP:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)

    # Chuẩn hóa dấu câu & ký hiệu để F5-TTS ngắt nhịp tự nhiên thay vì đọc tuột
    text = re.sub(r"\[([^\]]+)\]", r"\1, ", text)
    text = re.sub(r"\s*&\s*", " và ", text)
    text = re.sub(r"\s+[-–—]\s+", ", ", text)
    text = re.sub(r"\s*[:;]\s*", ", ", text)
    text = re.sub(r"(?:,\s*){2,}", ", ", text)

    # Chuyển đổi đơn vị phổ biến
    text = re.sub(r"(\d+)\s*%", r"\1 phần trăm", text)
    text = re.sub(r"\b(\d+)\s*[kK]\b", r"\1 nghìn", text)

    # Chuẩn hóa số / ngày tháng bằng vinorm (nếu khả dụng), fallback sang bộ thuần Python
    used_vinorm = False
    try:
        from vinorm import TTSnorm

        normed = TTSnorm(text, punc=False, unknown=True, lower=True, rule=False)
        if normed and normed.strip():
            text = normed
            used_vinorm = True
    except Exception:
        used_vinorm = False

    if not used_vinorm:
        text = normalize_vietnamese_numbers(text)

    text = text.replace('"', "").replace("“", "").replace("”", "")
    text = re.sub(r"\s*([.,!?])\s*", r" \1 ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    if text and text[-1] not in ".!?":
        text += "."
    return text


_VLOG_PHONETIC_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"\bvf3\b", "vê ép ba"),
    (r"\bvf5\b", "vê ép năm"),
    (r"\bvf6\b", "vê ép sáu"),
    (r"\bvf7\b", "vê ép bảy"),
    (r"\bvf8\b", "vê ép tám"),
    (r"\bvf9\b", "vê ép chín"),
    (r"\bgen\s*z\b", "gien zét"),
    (r"\bcheck[\s\-]?in\b", "chếch in"),
    (r"\bcheck[\s\-]?out\b", "chếch ao"),
    (r"\breview\b", "rì viu"),
    (r"\bchill\b", "chiu"),
    (r"\bhomestay\b", "hôm sờ tây"),
    (r"\bresort\b", "rì giọt"),
    (r"\bbuffet\b", "búp phê"),
    (r"\bcamping\b", "cam ping"),
    (r"\bglamping\b", "glam ping"),
    (r"\bvlog\b", "vờ lốc"),
    (r"\btiktok\b", "tích tốc"),
    (r"\byoutube\b", "du túp"),
    (r"\boutfit\b", "ao phít"),
    (r"\bcaf[eé]\b", "cà phê"),
    (r"(\d+)\s*ml\b", r"\1 mi li lít"),
    (r"\bpantene\b", "Pan ten"),
    (r"\bmiracles\b", "Mi ra cồ"),
)


def apply_default_vlog_phonetics(text: str) -> str:
    """Transliterate common English vlog loanwords/brands into smooth Vietnamese phonetics for TTS."""
    out = str(text or "")
    for pat, repl in _VLOG_PHONETIC_REPLACEMENTS:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_tiktok_srt_entries(
    whisper_segments: list[Any],
    max_words: int = 4,
    max_chars: int = 22,
    pause_threshold: float = 0.25,
) -> list[tuple[float, float, str]]:
    """Nhóm từng từ từ Faster-Whisper thành các dòng phụ đề ngắn chuẩn TikTok (3-5 từ/cụm, <=22 ký tự)."""
    words: list[tuple[float, float, str]] = []
    for seg in whisper_segments:
        if getattr(seg, "words", None):
            for w in seg.words:
                token = w.word.strip()
                if token:
                    words.append((float(w.start), float(w.end), token))
        else:
            text = seg.text.strip()
            if text:
                words.append((float(seg.start), float(seg.end), text))

    if not words:
        return []

    entries: list[tuple[float, float, str]] = []
    buf: list[tuple[float, float, str]] = []

    def flush_buf() -> None:
        if not buf:
            return
        line = " ".join(item[2] for item in buf)
        line = re.sub(r"\s+([.,!?;:])", r"\1", line).strip()
        if line:
            entries.append((buf[0][0], buf[-1][1], line))
        buf.clear()

    for idx, item in enumerate(words):
        start, end, token = item
        if buf:
            prev_end = buf[-1][1]
            cur_text_len = sum(len(x[2]) + 1 for x in buf) + len(token)
            gap = start - prev_end
            if (
                len(buf) >= max_words
                or cur_text_len > max_chars
                or gap > pause_threshold
            ):
                flush_buf()

        buf.append((start, end, token))

        # Ngắt ngay sau dấu kết câu
        if token.endswith((".", "!", "?", ";")) and len(buf) >= 2:
            flush_buf()
        elif token.endswith(",") and len(buf) >= 4:
            flush_buf()

    flush_buf()
    return entries


def extract_word_timestamps(whisper_segments: list[Any]) -> list[dict[str, Any]]:
    """Trích xuất danh sách word-level timestamps từ Faster-Whisper cho Remotion Karaoke."""
    words_out: list[dict[str, Any]] = []
    for seg in whisper_segments:
        if getattr(seg, "words", None):
            for w in seg.words:
                token = str(getattr(w, "word", "")).strip()
                if token:
                    words_out.append(
                        {
                            "word": token,
                            "start": round(float(w.start), 3),
                            "end": round(float(w.end), 3),
                        }
                    )
        else:
            raw_tokens = str(getattr(seg, "text", "")).strip().split()
            if not raw_tokens:
                continue
            s_t = float(seg.start)
            e_t = float(seg.end)
            dur = max(0.1, e_t - s_t)
            total_chars = sum(len(t) for t in raw_tokens) or 1
            cur = s_t
            for idx, tok in enumerate(raw_tokens):
                share = dur * (len(tok) / total_chars)
                nxt = e_t if idx == len(raw_tokens) - 1 else round(cur + max(0.06, share), 3)
                words_out.append({"word": tok, "start": round(cur, 3), "end": round(nxt, 3)})
                cur = nxt
    return words_out


def generate_srt_from_audio(
    wav_path: Path,
    srt_path: Path,
    whisper_model_size: str,
    prompt_hint: str,
    voice_beats_file: Path | None = None,
) -> int:
    from faster_whisper import WhisperModel

    model = load_whisper(whisper_model_size)
    segments: list[Any] = []
    # KHÔNG truyền kịch bản làm initial_prompt để tránh Whisper bỏ qua đoạn đầu audio
    try:
        segments_iter, _ = model.transcribe(
            str(wav_path),
            language="vi",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            word_timestamps=True,
        )
        segments = [
            seg for seg in segments_iter
            if not HALLUCINATION_RE.search(str(getattr(seg, "text", "") or ""))
        ]
    except Exception as exc:
        print(f"  [WARN] Whisper CUDA lỗi ({exc}) -> Tự động chuyển sang CPU (int8)...")
        del model
        model = None
        gc.collect()
        try:
            model = WhisperModel(whisper_model_size, device="cpu", compute_type="int8")
            segments_iter, _ = model.transcribe(
                str(wav_path),
                language="vi",
                beam_size=5,
                vad_filter=True,
                condition_on_previous_text=False,
                word_timestamps=True,
            )
            segments = [
                seg for seg in segments_iter
                if not HALLUCINATION_RE.search(str(getattr(seg, "text", "") or ""))
            ]
        except Exception as cpu_exc:
            print(f"  [WARN] Whisper CPU fallback lỗi ({cpu_exc}) -> Dùng timing voice_beats.json...")
            segments = []

    entries = build_tiktok_srt_entries(segments)
    words_out = extract_word_timestamps(segments)

    srt_blocks = []
    for i, (start, end, text) in enumerate(entries, start=1):
        srt_blocks.append(
            f"{i}\n{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}\n{text}\n"
        )

    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text("\n".join(srt_blocks), encoding="utf-8")

    words_path = srt_path.parent / "03_words.json"
    words_path.write_text(json.dumps(words_out, ensure_ascii=False, indent=2), encoding="utf-8")

    # Lưu mốc thời gian thô từ audio thật để repair_subtitles_and_beats neo đúng nhịp đọc
    whisper_raw_path = srt_path.parent / "03_whisper_raw.json"
    whisper_raw_path.write_text(json.dumps(words_out, ensure_ascii=False, indent=2), encoding="utf-8")

    model = None
    gc.collect()

    # Luôn đồng bộ lại phụ đề từ display_text chuẩn trong voice_beats.json + mốc audio thật
    if voice_beats_file is not None and voice_beats_file.exists():
        rep = repair_subtitles_and_beats(force_rebuild=True)
        return int(rep.get("srt_lines") or len(entries))
    return len(entries)


def select_device() -> str:
    gpu_runtime.READY.wait()
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _synth_short_gemini_batch_beats(
    clean_beats: list[tuple[str, str]],
    *,
    voice_name: str,
    style_hint: str,
    accent: str,
    gender: str,
    tmp_dir: Path,
) -> list[tuple[Any, int, str, str]] | None:
    """Synthesize a short-form Gemini TTS script (<= 130 words) in 1 API call and split by silence valleys."""
    if len(clean_beats) < 2:
        return None
    total_words = sum(len(s.split()) for s, _ in clean_beats)
    if total_words > 130 or is_gemini_tts_all_rpd_exhausted():
        return None
    g_cfg = get_gemini_tts_config()
    eff_model = str(g_cfg.get("model") or GEMINI_TTS_DEFAULT_MODEL)
    eff_style = _build_gemini_tts_style(style_hint=style_hint, accent=accent, gender=gender)
    # Skip batch if every beat already hits disk cache (0 RPD!)
    all_cached = True
    for speak_s, _ in clean_beats:
        cp = _gemini_tts_cache_path(speak_s, voice_name, eff_model, eff_style)
        if not (cp.exists() and cp.stat().st_size > 1000):
            all_cached = False
            break
    if all_cached:
        return None
    try:
        import numpy as np
        import soundfile as sf
        import longform_vlog as _lf

        clean_texts = [_lf._sanitize_batch_turn_text(s) for s, _ in clean_beats]
        joined_txt = "\n\n".join(clean_texts)
        b_style = f"{style_hint}. Pause 1.0s silently between paragraphs.".strip(". ")
        b_wav = tmp_dir / "gshort_batch.wav"
        ok_b = synth_gemini_tts_wav(
            joined_txt,
            b_wav,
            voice_name=voice_name,
            style_hint=b_style,
            accent=accent,
            gender=gender,
            retries=2,
            timeout=75.0,
            extra_pause_sec=float(len(clean_beats) - 1) * 1.4,
        )
        if not ok_b or not b_wav.exists():
            return None
        b_pcm, b_sr = sf.read(str(b_wav), dtype="float32")
        b_pcm_1d = np.asarray(b_pcm, dtype=np.float32).reshape(-1)
        slices = _lf._split_batch_pcm_by_silence(b_pcm_1d, int(b_sr), clean_texts)
        if slices is None or len(slices) != len(clean_beats):
            print("[Gemini Short Batch WARN] Ranh giới chưa sạch -> tự tách đọc lẻ.", flush=True)
            return None
        out: list[tuple[Any, int, str, str]] = []
        for (speak_s, disp_s), sl in zip(clean_beats, slices):
            write_gemini_tts_cache_pcm(
                speak_s,
                voice_name,
                sl,
                int(b_sr),
                style_hint=style_hint,
                accent=accent,
                gender=gender,
                model=eff_model,
            )
            out.append((sl, int(b_sr), speak_s, disp_s))
        _record_gemini_tts_event(eff_model, batch_saved=max(0, len(clean_beats) - 1))
        print(f"[Gemini Short Batch] {voice_name}: {len(clean_beats)} beats trong 1 API call (tiết kiệm {len(clean_beats) - 1} lượt).", flush=True)
        return out
    except Exception as exc:
        print(f"[Gemini Short Batch WARN] {type(exc).__name__}: {exc} -> tự tách đọc lẻ.", flush=True)
        return None


def main() -> int:
    configure_runtime_paths()

    parser = argparse.ArgumentParser(
        description="Nhân bản giọng tiếng Việt (F5-TTS) và tạo phụ đề SRT chuẩn mili-giây (Faster-Whisper)."
    )
    parser.add_argument(
        "--script",
        default=str(DEFAULT_SCRIPT_FILE),
        help="File văn bản kịch bản tiếng Việt đầu vào (mặc định: 04_workspace/kich_ban.txt).",
    )
    parser.add_argument(
        "--text",
        default=None,
        help="Truyền trực tiếp chuỗi kịch bản (ghi đè --script nếu có).",
    )
    parser.add_argument(
        "--ref-audio",
        default=None,
        help="Đường dẫn file giọng mẫu (mặc định tự tìm 03_voice_clone/giong_mau.*).",
    )
    parser.add_argument(
        "--ref-text",
        default=str(DEFAULT_REF_TEXT_FILE),
        help="Đường dẫn file text giọng mẫu (mặc định: 03_voice_clone/noi_dung_giong_mau.txt).",
    )
    parser.add_argument(
        "--output-audio",
        default=str(DEFAULT_OUT_WAV),
        help="File âm thanh đầu ra (mặc định: 04_workspace/ready_for_openreel/02_giong_doc_ai.wav).",
    )
    parser.add_argument(
        "--output-srt",
        default=str(DEFAULT_OUT_SRT),
        help="File phụ đề .srt đầu ra (mặc định: 04_workspace/ready_for_openreel/03_phu_de.srt).",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Tốc độ đọc (mặc định: 1.0; gợi ý TikTok: 1.0 - 1.15).",
    )
    parser.add_argument(
        "--nfe-step",
        type=int,
        default=48,
        help="Số bước diffusion của F5-TTS (32 nhanh, 48-64 giống giọng thật nhất). Mặc định: 48.",
    )
    parser.add_argument(
        "--cfg-strength",
        type=float,
        default=2.2,
        help="Độ bám sát âm sắc giọng mẫu (1.8 - 2.5). Mặc định: 2.2.",
    )
    parser.add_argument(
        "--sway-coef",
        type=float,
        default=-1.0,
        help="Sway sampling coefficient của F5-TTS. Mặc định: -1.0.",
    )
    parser.add_argument(
        "--model-ckpt",
        default=str(DEFAULT_MODEL_CKPT),
        help="Đường dẫn checkpoint model_last.pt.",
    )
    parser.add_argument(
        "--vocab-file",
        default=str(DEFAULT_VOCAB_FILE),
        help="Đường dẫn file vocab.txt.",
    )
    parser.add_argument(
        "--whisper-model",
        default="small",
        help="Model Faster-Whisper để tạo phụ đề SRT (mặc định: small).",
    )
    parser.add_argument(
        "--target-duration",
        type=float,
        default=0.0,
        help="Thời lượng mục tiêu (giây); 0 = tự đọc từ 04_workspace/brand_brief.json.",
    )
    parser.add_argument(
        "--tts-engine",
        default="edge_tts",
        choices=["edge_tts", "gemini_tts", "piper_tts", "f5_tts", "auto"],
        help="Engine đọc giọng: edge_tts (Neural KOC), gemini_tts (Gemini API đa nhân vật), piper_tts (Offline Việt Nam), f5_tts (Clone GPU), auto.",
    )
    parser.add_argument(
        "--voice-preset",
        default="",
        help="ID preset trong kho giọng miễn phí (ví dụ: edge_hoaimy_koc, piper_vais1000, f5_clone_default).",
    )
    parser.add_argument(
        "--vocal-eq",
        default="neutral",
        choices=sorted(VOCAL_EQ_FILTERS.keys()),
        help="Màu âm sắc FFmpeg cho giọng đọc (neutral, bright, warm, crisp, deep, radio, soft, energetic).",
    )
    parser.add_argument(
        "--edge-voice",
        default="vi-VN-HoaiMyNeural",
        help="Giọng Edge Neural TTS (mặc định: vi-VN-HoaiMyNeural; hoặc vi-VN-NamMinhNeural).",
    )
    parser.add_argument(
        "--edge-rate",
        default="+4%",
        help="Tốc độ đọc Edge Neural TTS (mặc định: +4%%).",
    )
    parser.add_argument(
        "--edge-pitch",
        default="+0Hz",
        help="Cao độ Edge Neural TTS (mặc định: +0Hz).",
    )
    parser.add_argument(
        "--piper-model",
        default="vi_VN-vais1000-medium",
        help="Model Piper TTS tiếng Việt offline.",
    )
    parser.add_argument(
        "--piper-length-scale",
        type=float,
        default=0.96,
        help="Tốc độ Piper TTS (nhỏ hơn = nhanh hơn, mặc định 0.96).",
    )
    parser.add_argument(
        "--piper-speaker",
        type=int,
        default=-1,
        help="Speaker ID cho Piper multi-speaker (vivos), -1 để mặc định.",
    )
    parser.add_argument(
        "--no-srt",
        action="store_true",
        help="Chỉ xuất file giọng đọc WAV, bỏ qua bước tạo phụ đề SRT.",
    )
    args = parser.parse_args()
    if args.voice_preset:
        preset_cfg = resolve_voice_preset(args.voice_preset)
        args.tts_engine = preset_cfg.get("tts_engine", args.tts_engine)
        if preset_cfg.get("edge_voice"):
            args.edge_voice = str(preset_cfg["edge_voice"])
        if preset_cfg.get("edge_rate"):
            args.edge_rate = str(preset_cfg["edge_rate"])
        if preset_cfg.get("edge_pitch"):
            args.edge_pitch = str(preset_cfg["edge_pitch"])
        if preset_cfg.get("piper_model"):
            args.piper_model = str(preset_cfg["piper_model"])
        if preset_cfg.get("piper_length_scale") is not None:
            args.piper_length_scale = float(preset_cfg["piper_length_scale"])
        if preset_cfg.get("piper_speaker") is not None:
            args.piper_speaker = int(preset_cfg["piper_speaker"])
        if preset_cfg.get("ref_audio"):
            args.ref_audio = str(preset_cfg["ref_audio"])
        if preset_cfg.get("speed") is not None:
            args.speed = float(preset_cfg["speed"])
        if preset_cfg.get("vocal_eq"):
            args.vocal_eq = str(preset_cfg["vocal_eq"])
        print(f"[Voice Preset] {preset_cfg.get('label')} ({preset_cfg.get('id')})")
    active_root = get_project_root()
    import style_dna as _sd
    _sd.refresh_project_paths(active_root)

    # 1. Đọc kịch bản đầu vào
    if args.text is not None:
        raw_script = args.text.strip()
    else:
        script_path = Path(args.script)
        if not script_path.is_absolute():
            script_path = (active_root / script_path).resolve()
        if not script_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file kịch bản: {script_path}")
        raw_script = script_path.read_text(encoding="utf-8-sig").strip()

    if not raw_script:
        raise ValueError("Nội dung kịch bản đầu vào đang rỗng.")

    use_edge_tts = args.tts_engine in ("edge_tts", "auto")
    use_gemini_tts = args.tts_engine == "gemini_tts"
    use_piper_tts = args.tts_engine == "piper_tts"
    out_wav_path = Path(args.output_audio)
    if not out_wav_path.is_absolute():
        out_wav_path = (active_root / out_wav_path).resolve()
    out_wav_path.parent.mkdir(parents=True, exist_ok=True)

    import tempfile
    import numpy as np
    import soundfile as sf
    import torch

    f5tts: Any = None
    ref_wav_path: Path | None = None
    ref_text_norm = ""

    def _init_f5_tts() -> tuple[Any, Path, str]:
        ref_src = find_ref_audio(args.ref_audio)
        norm_ref_wav = active_root / "04_workspace" / "ref_audio_normalized.wav"
        print(f"[1/4] Chuẩn hóa giọng mẫu: {ref_src.name} -> Mono 24000Hz...")
        r_wav, was_clipped = normalize_reference_audio(ref_src, norm_ref_wav)

        r_txt_path = Path(args.ref_text)
        if not r_txt_path.is_absolute():
            r_txt_path = (PROJECT_ROOT / r_txt_path).resolve()
        if not r_txt_path.exists() and r_txt_path == DEFAULT_REF_TEXT_FILE and FALLBACK_REF_TEXT_FILE.exists():
            r_txt_path = FALLBACK_REF_TEXT_FILE

        r_txt = ""
        if r_txt_path.exists() and not was_clipped:
            r_txt = r_txt_path.read_text(encoding="utf-8-sig").strip()
        if not r_txt:
            print("[1b/4] Đang tự nhận diện nội dung file giọng mẫu bằng Faster-Whisper...")
            r_txt = transcribe_audio_text(r_wav, model_size=args.whisper_model)
            if not r_txt_path.exists() or not r_txt_path.read_text(encoding="utf-8-sig").strip():
                r_txt_path.write_text(r_txt + "\n", encoding="utf-8")

        r_txt_norm = r_txt.strip().lower()
        if r_txt_norm and r_txt_norm[-1] not in ".!?":
            r_txt_norm += "."

        gen_text_norm = normalize_vietnamese_script(raw_script)
        print(f"  -> Giọng mẫu ref_text: \"{r_txt_norm}\"")
        print(f"  -> Kịch bản TTS đã chuẩn hóa: \"{gen_text_norm}\"")

        patch_torchaudio_load()
        from f5_tts.api import F5TTS

        device = select_device()
        ckpt_path = Path(args.model_ckpt)
        vocab_path = Path(args.vocab_file)
        if not ckpt_path.exists() or not vocab_path.exists():
            raise FileNotFoundError(f"Thiếu model tiếng Việt tại {ckpt_path} hoặc {vocab_path}.")

        print(f"[2/4] Đang nạp F5-TTS-Vietnamese trên thiết bị: {device.upper()}...")
        model_inst = F5TTS(
            model="F5TTS_Base",
            ckpt_file=str(ckpt_path),
            vocab_file=str(vocab_path),
            device=device,
        )
        print(f"[3/4] Đang nhân bản giọng nói (tốc độ {args.speed}x, nfe_step={args.nfe_step}, cfg={args.cfg_strength})...")
        return model_inst, r_wav, r_txt_norm

    def _time_stretch_pcm_ffmpeg(samples: Any, sample_rate: int, atempo: float) -> Any:
        ratio = max(0.5, min(2.0, float(atempo)))
        if abs(ratio - 1.0) <= 0.02:
            return samples
        ffmpeg_exe = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if not ffmpeg_exe:
            return samples
        with tempfile.TemporaryDirectory() as tmpd:
            in_w = Path(tmpd) / "in.wav"
            out_w = Path(tmpd) / "out.wav"
            sf.write(str(in_w), samples, sample_rate)
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(in_w),
                    "-filter:a",
                    f"atempo={ratio:.4f}",
                    "-ar",
                    str(sample_rate),
                    "-ac",
                    "1",
                    str(out_w),
                ],
                check=True,
                timeout=60,
            )
            stretched, _ = sf.read(str(out_w), dtype="float32")
            return np.asarray(stretched, dtype=np.float32).reshape(-1)

    def _split_long_clause(sent: str, max_words: int = 24) -> list[str]:
        words_s = sent.split()
        if len(words_s) <= max_words:
            return [sent]
        # Split cleanly ONLY at commas or whole-clause conjunctions; never split inside "5 trong 1" or numbers!
        parts_out: list[str] = []
        norm_s = re.sub(r"\s+[-–—]\s+", ", ", sent)
        norm_s = re.sub(
            r"\s+(nhưng|nên|giúp|để|vì|đồng thời|đặc biệt là|chưa kể|mà)\s+",
            r", \1 ",
            norm_s,
            flags=re.IGNORECASE,
        )
        raw_clauses = [c.strip() for c in re.split(r",\s+", norm_s) if c.strip()]
        cur = ""
        for cl in raw_clauses:
            cand = f"{cur}, {cl}" if cur else cl
            if cur and len(cand.split()) > max_words and len(cur.split()) >= 7:
                parts_out.append(cur.rstrip(", ") + ",")
                cur = cl
            else:
                cur = cand
        if cur:
            if parts_out and len(cur.split()) < 6:
                parts_out[-1] = parts_out[-1].rstrip(", ") + ", " + cur
            else:
                parts_out.append(cur)
        return parts_out or [sent]

    def _group_natural_breath_sentences(sents: list[str]) -> list[str]:
        """Split overly long sentences (>22 words) and merge overly short fragments (<7 words) for natural F5-TTS breath groups."""
        expanded: list[str] = []
        for s in sents:
            s_c = s.strip()
            if s_c:
                expanded.extend(_split_long_clause(s_c, max_words=22))
        if len(expanded) <= 1:
            return expanded or sents
        grouped: list[str] = []
        buf = ""
        for idx, s in enumerate(expanded):
            s_clean = s.strip()
            if not s_clean:
                continue
            is_last = idx == len(expanded) - 1
            if not buf:
                buf = s_clean
            elif len(buf.split()) < 7 and not is_last:
                buf = buf.rstrip(".!?, ") + ", " + (s_clean[0].lower() + s_clean[1:] if len(s_clean) > 1 else s_clean)
            else:
                grouped.append(buf)
                buf = s_clean
            if len(buf.split()) >= 18 and not is_last:
                grouped.append(buf)
                buf = ""
        if buf:
            if grouped and len(buf.split()) < 5:
                prev = grouped[-1].rstrip(".!?, ")
                grouped[-1] = f"{prev}, {buf[0].lower() + buf[1:] if len(buf) > 1 else buf}"
            else:
                grouped.append(buf)
        return grouped or expanded

    def _trim_pcm_edges(wav_arr: Any, sample_rate: int, keep_lead_ms: float = 30.0, keep_tail_ms: float = 50.0) -> Any:
        """Trim dead F5-TTS leading/trailing silence while keeping natural breath & 20ms smooth fades."""
        arr = np.asarray(wav_arr, dtype=np.float32).reshape(-1)
        if len(arr) < int(sample_rate * 0.25):
            return arr
        win = max(1, int(sample_rate * 0.015))
        rms_vals = [
            float(np.sqrt(np.mean(arr[i : i + win] ** 2)))
            for i in range(0, len(arr), win)
        ]
        peak = max(rms_vals) if rms_vals else 0.0
        if peak < 1e-4:
            return arr
        thresh = max(peak * 0.06, 0.004)
        active = [idx for idx, val in enumerate(rms_vals) if val >= thresh]
        if not active:
            return arr
        lead_samp = int(sample_rate * (keep_lead_ms / 1000.0))
        tail_samp = int(sample_rate * (keep_tail_ms / 1000.0))
        s_idx = max(0, active[0] * win - lead_samp)
        e_idx = min(len(arr), (active[-1] + 1) * win + tail_samp)
        trimmed = arr[s_idx:e_idx].copy()
        fade_len = min(len(trimmed) // 4, int(sample_rate * 0.02))
        if fade_len > 1:
            trimmed[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            trimmed[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)
        return trimmed

    def _clean_text_for_edge_tts(disp_sentence: str) -> str:
        t = re.sub(r"\[([^\]]+)\]", r"\1, ", disp_sentence)
        t = re.sub(r"\b5\s*in\s*1\b|\b5in1\b", "5 trong 1", t, flags=re.IGNORECASE)
        t = re.sub(r"(?i)head\s*&\s*shoulders", "Head and Shoulders", t)
        t = re.sub(r"\s*&\s*", " và ", t)
        t = re.sub(r"\s+[-–—]\s+", ", ", t)
        t = re.sub(r"(\d+)\s*%", r"\1 phần trăm", t)
        t = re.sub(r"\b(\d+)\s*[kK]\b", r"\1 nghìn", t)
        t = re.sub(r"\s+", " ", t).strip()
        if t and t[-1] not in ".!?":
            t += "."
        return t

    def _synthesize_beats_gemini_tts(sents: list[str], brief_d: dict[str, Any]) -> list[tuple[Any, int, str, str]]:
        preset = resolve_voice_preset(getattr(args, "voice_preset", "") or "gemini_kore_nu_lanh")
        v_name = str(preset.get("gemini_voice") or "Kore")
        v_style = str(preset.get("gemini_style") or "")
        v_accent = str(getattr(args, "voice_accent", "") or "south")
        v_gender = str(preset.get("gender") or "")
        print(f"[2/4] Đang tạo giọng Gemini API TTS ({v_name})...")
        clean_beats: list[tuple[str, str]] = []
        for raw_s in sents:
            disp_s = restore_display_text(raw_s, brief_d)
            speak_s = _clean_text_for_edge_tts(disp_s)
            if speak_s:
                clean_beats.append((speak_s, disp_s))
        out_beats: list[tuple[Any, int, str, str]] = []
        with tempfile.TemporaryDirectory() as tmpd:
            batched = _synth_short_gemini_batch_beats(
                clean_beats,
                voice_name=v_name,
                style_hint=v_style,
                accent=v_accent,
                gender=v_gender,
                tmp_dir=Path(tmpd),
            )
            if batched is not None:
                return [(_trim_pcm_edges(pcm, sr_i), sr_i, sp, dp) for pcm, sr_i, sp, dp in batched]
            for ci, (speak_s, disp_s) in enumerate(clean_beats, start=1):
                wav_p = Path(tmpd) / f"gbeat_{ci}.wav"
                print(f"  -> Gemini Beat {ci}/{len(clean_beats)}: \"{speak_s[:70]}\"")
                if not synth_gemini_tts_wav(
                    speak_s,
                    wav_p,
                    voice_name=v_name,
                    style_hint=v_style,
                    accent=v_accent,
                    gender=v_gender,
                    retries=2,
                ):
                    raise RuntimeError(f"Gemini TTS failed on beat {ci}")
                pcm_arr, p_sr = sf.read(str(wav_p), dtype="float32")
                cleaned_wav = _trim_pcm_edges(np.asarray(pcm_arr, dtype=np.float32).reshape(-1), int(p_sr))
                out_beats.append((cleaned_wav, int(p_sr), speak_s, disp_s))
        return out_beats

    def _synthesize_beats_edge_tts(sents: list[str], brief_d: dict[str, Any]) -> list[tuple[Any, int, str, str]]:
        import asyncio
        import edge_tts

        ffmpeg_exe = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if not ffmpeg_exe:
            raise RuntimeError("FFmpeg required to decode edge-tts MP3")

        rate_str = str(args.edge_rate or "+4%")
        if args.speed and abs(float(args.speed) - 1.0) > 0.015 and rate_str == "+4%":
            pct = max(-15, min(20, int(round((float(args.speed) - 1.0) * 100))))
            rate_str = f"{pct:+d}%"

        print(f"[2/4] Đang tạo giọng Neural TTS mượt như người thật ({args.edge_voice}, rate={rate_str})...")
        out_beats: list[tuple[Any, int, str, str]] = []
        with tempfile.TemporaryDirectory() as tmpd:
            for ci, raw_s in enumerate(sents, start=1):
                disp_s = restore_display_text(raw_s, brief_d)
                speak_s = _clean_text_for_edge_tts(disp_s)
                print(f"  -> Tổng hợp Beat {ci}/{len(sents)}: \"{speak_s[:70]}\"")
                mp3_p = Path(tmpd) / f"beat_{ci}.mp3"
                wav_p = Path(tmpd) / f"beat_{ci}.wav"

                async def _run_edge(txt: str = speak_s, dst: Path = mp3_p) -> None:
                    comm = edge_tts.Communicate(
                        txt,
                        voice=args.edge_voice,
                        rate=rate_str,
                        pitch=str(args.edge_pitch or "+0Hz"),
                    )
                    await comm.save(str(dst))

                asyncio.run(_run_edge())
                subprocess.run(
                    [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(wav_p)],
                    check=True,
                    timeout=30,
                )
                pcm_arr, p_sr = sf.read(str(wav_p), dtype="float32")
                cleaned_wav = _trim_pcm_edges(np.asarray(pcm_arr, dtype=np.float32).reshape(-1), int(p_sr))
                out_beats.append((cleaned_wav, int(p_sr), speak_s, disp_s))
        return out_beats

    def _ensure_piper_model(model_key: str) -> Path:
        meta = PIPER_VOICE_MODELS.get(model_key) or PIPER_VOICE_MODELS["vi_VN-vais1000-medium"]
        PIPER_VOICES_DIR.mkdir(parents=True, exist_ok=True)
        onnx_path = PIPER_VOICES_DIR / meta["filename"]
        json_path = PIPER_VOICES_DIR / f"{meta['filename']}.json"
        if not onnx_path.exists() or not json_path.exists():
            import urllib.request

            hf_rel = meta["hf_path"]
            print(f"[Piper TTS] Đang tải model giọng Việt offline ({meta['filename']})...")
            if not onnx_path.exists():
                urllib.request.urlretrieve(f"{PIPER_HF_BASE}{hf_rel}", str(onnx_path))
            if not json_path.exists():
                urllib.request.urlretrieve(f"{PIPER_HF_BASE}{hf_rel}.json", str(json_path))
        return onnx_path

    def _synthesize_beats_piper_tts(
        sentences_disp: list[str],
        brief_cfg: dict[str, Any],
    ) -> list[tuple[Any, int, str, str]]:
        import wave
        from piper.voice import PiperVoice
        from piper.config import SynthesisConfig

        model_key = str(getattr(args, "piper_model", "vi_VN-vais1000-medium") or "vi_VN-vais1000-medium")
        model_path = _ensure_piper_model(model_key)
        length_scale = float(getattr(args, "piper_length_scale", 0.96) or 0.96)
        speaker_id = int(getattr(args, "piper_speaker", -1))
        syn_cfg = SynthesisConfig(
            length_scale=length_scale,
            speaker_id=(speaker_id if speaker_id >= 0 else None),
        )
        print(f"[Piper TTS Offline] Khởi tạo model: {model_key} (length_scale={length_scale}, speaker={speaker_id})")
        voice = PiperVoice.load(str(model_path))

        out_beats: list[tuple[Any, int, str, str]] = []
        with tempfile.TemporaryDirectory() as tmpdir:
            for bi, disp_s in enumerate(sentences_disp, start=1):
                speak_s = _clean_text_for_edge_tts(disp_s)
                if not speak_s:
                    continue
                wav_p = Path(tmpdir) / f"piper_beat_{bi:03d}.wav"
                print(f"  -> Piper Beat {bi}/{len(sentences_disp)}: \"{speak_s[:70]}\"")
                with wave.open(str(wav_p), "wb") as wf:
                    voice.synthesize_wav(speak_s, wf, syn_config=syn_cfg)
                pcm_arr, p_sr = sf.read(str(wav_p), dtype="float32")
                cleaned_wav = _trim_pcm_edges(np.asarray(pcm_arr, dtype=np.float32).reshape(-1), int(p_sr))
                out_beats.append((cleaned_wav, int(p_sr), speak_s, disp_s))
        return out_beats

    # Prefer clean display script sentences when available so Edge-TTS gets crisp bilingual text
    disp_file = active_root / "04_workspace" / "kich_ban_hien_thi.md"
    src_for_split = raw_script
    if disp_file.exists() and args.script.endswith("kich_ban.txt"):
        disp_cand = disp_file.read_text(encoding="utf-8-sig").strip()
        if disp_cand and len(disp_cand.split()) >= max(8, int(len(raw_script.split()) * 0.6)):
            src_for_split = disp_cand

    raw_sentences = _group_natural_breath_sentences(
        [s.strip() for s in re.split(r"(?<=[.!?])\s+", src_for_split) if s.strip()] or [src_for_split]
    )
    sentences_norm = [normalize_vietnamese_script(s) for s in raw_sentences]

    brief_cfg = load_brand_brief()
    target_dur = float(args.target_duration or 0.0)
    if target_dur <= 0.0:
        target_dur = float(brief_cfg.get("target_duration_sec") or 0.0)

    sr = 24000
    raw_beats: list[tuple[Any, int, str, str]] = []
    used_engine = "f5_tts"
    if use_gemini_tts:
        try:
            raw_beats = _synthesize_beats_gemini_tts(raw_sentences, brief_cfg)
            if raw_beats:
                used_engine = "gemini_tts"
        except Exception as exc:
            print(f"  [WARN] Gemini TTS lỗi ({exc}) -> Fallback về Edge-TTS cùng giới...")
            raw_beats = []
            use_edge_tts = True

    if not raw_beats and use_piper_tts:
        try:
            raw_beats = _synthesize_beats_piper_tts(raw_sentences, brief_cfg)
            if raw_beats:
                used_engine = "piper_tts"
        except Exception as exc:
            print(f"  [WARN] Piper-TTS lỗi ({exc}) -> Thử Edge-TTS...")
            raw_beats = []
            use_edge_tts = True

    if not raw_beats and use_edge_tts:
        try:
            raw_beats = _synthesize_beats_edge_tts(raw_sentences, brief_cfg)
            if raw_beats:
                used_engine = "edge_tts"
        except Exception as exc:
            print(f"  [WARN] Edge-TTS không khả dụng ({exc}) -> Thử Piper-TTS Offline...")
            raw_beats = []
            try:
                raw_beats = _synthesize_beats_piper_tts(raw_sentences, brief_cfg)
                if raw_beats:
                    used_engine = "piper_tts"
            except Exception as p_exc:
                print(f"  [WARN] Piper-TTS cũng không khả dụng ({p_exc}) -> Chuyển sang F5-TTS Local...")
                raw_beats = []

    if not raw_beats:
        f5tts, ref_wav_path, ref_text_norm = _init_f5_tts()
        for ci, ch in enumerate(sentences_norm, start=1):
            print(f"  -> Tổng hợp Beat {ci}/{len(sentences_norm)}: \"{ch[:70]}\"")
            part_wav, part_sr, _ = f5tts.infer(
                ref_file=str(ref_wav_path),
                ref_text=ref_text_norm,
                gen_text=ch,
                speed=args.speed,
                nfe_step=args.nfe_step,
                cfg_strength=args.cfg_strength,
                sway_sampling_coef=args.sway_coef,
                seed=42,
                remove_silence=False,
            )
            sr = int(part_sr or sr)
            if part_wav is not None and len(part_wav) > 0:
                cleaned_wav = _trim_pcm_edges(part_wav, sr)
                raw_s = raw_sentences[ci - 1]
                disp_s = restore_display_text(raw_s, brief_cfg)
                raw_beats.append((cleaned_wav, sr, raw_s, disp_s))

    raw_speech_dur = sum(len(w) / float(s_rate) for w, s_rate, _, _ in raw_beats)
    n_gaps = max(0, len(raw_beats) - 1)
    pause_sec = 0.14 if n_gaps else 0.0
    tail_sec = 0.14
    tempo_ratio = 1.0

    if target_dur >= 8.0 and raw_beats and raw_speech_dur > 1.0:
        gap_delta = target_dur - raw_speech_dur
        if -0.4 <= gap_delta <= 2.8 and n_gaps > 0:
            pause_sec = min(0.22, max(0.12, (gap_delta - 0.16) / n_gaps))
            tail_sec = max(0.10, min(0.32, target_dur - raw_speech_dur - pause_sec * n_gaps))
        elif abs(gap_delta) > 0.4:
            pause_sec = 0.18 if gap_delta > 0 else 0.12
            tail_sec = 0.20 if gap_delta > 0 else 0.10
            desired_speech = max(4.0, target_dur - (pause_sec * n_gaps + tail_sec))
            tempo_ratio = max(0.98, min(1.06, raw_speech_dur / desired_speech))
            print(
                f"  -> Căn chuẩn thời lượng mục tiêu {target_dur:.1f}s ({used_engine}): "
                f"raw={raw_speech_dur:.2f}s, atempo={tempo_ratio:.3f}, pause={pause_sec:.2f}s"
            )

    voice_beats_list: list[dict[str, Any]] = []
    combined_parts: list[Any] = []
    cursor_sec = 0.0

    for ci, (part_wav, p_sr, raw_s, disp_s) in enumerate(raw_beats, start=1):
        adj_wav = _time_stretch_pcm_ffmpeg(part_wav, p_sr, tempo_ratio)
        if combined_parts and pause_sec > 0.0:
            pause = np.zeros(int(p_sr * pause_sec), dtype=adj_wav.dtype)
            combined_parts.append(pause)
            cursor_sec += pause_sec
        beat_dur = len(adj_wav) / float(p_sr)
        voice_beats_list.append(
            {
                "index": ci,
                "start": round(cursor_sec, 3),
                "end": round(cursor_sec + beat_dur, 3),
                "duration": round(beat_dur, 3),
                "tts_text": raw_s,
                "display_text": disp_s,
            }
        )
        combined_parts.append(adj_wav)
        cursor_sec += beat_dur

    if target_dur >= 8.0 and cursor_sec < target_dur - 0.15:
        extra_tail = min(1.2, max(tail_sec, target_dur - cursor_sec))
        if extra_tail > 0.05 and combined_parts:
            combined_parts.append(np.zeros(int(sr * extra_tail), dtype=combined_parts[-1].dtype))
            cursor_sec += extra_tail

    wav = np.concatenate(combined_parts) if combined_parts else np.zeros(sr, dtype=np.float32)
    sf.write(str(out_wav_path), wav, sr)

    # Psychoacoustic Studio Voice Enhancer (upsample 24k->48k, harmonic 3k-8kHz clarity, smooth RMS & limiter)
    _studio_enhanced = False
    if out_wav_path.exists():
        try:
            import voice_studio_enhance as _vse

            _enh_res = _vse.enhance_studio_voice(out_wav_path, out_wav_path, auto_detect=True)
            _aft = _enh_res.get("after") or {}
            _bef = _enh_res.get("before") or {}
            sr = int(_aft.get("sr") or sr)
            _studio_enhanced = True
            print(
                f"  -> [Studio Voice] {_bef.get('sr')}Hz→{sr}Hz | "
                f"pres(3k-8k): {_bef.get('pres_pct')}%→{_aft.get('pres_pct')}% | "
                f"RMS: {_bef.get('rms_dbfs')}→{_aft.get('rms_dbfs')}dBFS | "
                f"peak: {_aft.get('peak_dbfs')}dBFS"
            )
        except Exception as _vse_exc:
            print(f"  [WARN] Bỏ qua Studio Voice Enhancer: {_vse_exc}")

    if not _studio_enhanced:
        ffmpeg_exe = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
        if ffmpeg_exe and out_wav_path.exists():
            master_tmp = out_wav_path.with_name(f"{out_wav_path.stem}_master_tmp.wav")
            try:
                subprocess.run(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(out_wav_path),
                        "-af",
                        "highpass=f=85,alimiter=limit=0.95",
                        "-ar",
                        str(sr),
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(master_tmp),
                    ],
                    check=True,
                    timeout=60,
                )
                if master_tmp.exists() and master_tmp.stat().st_size > 1000:
                    os.replace(str(master_tmp), str(out_wav_path))
            except Exception as exc:
                print(f"  [WARN] Bỏ qua FFmpeg mastering: {exc}")
                if master_tmp.exists():
                    try:
                        master_tmp.unlink()
                    except Exception:
                        pass

    duration_sec = round(len(wav) / float(sr), 3) if wav is not None else 0.0
    print(f"  -> Đã xuất file lồng tiếng: {out_wav_path} ({duration_sec}s @ {sr}Hz)")

    voice_beats_file = active_root / "04_workspace" / "voice_beats.json"
    voice_beats_file.parent.mkdir(parents=True, exist_ok=True)
    voice_beats_file.write_text(
        json.dumps(
            {"total_duration_sec": duration_sec, "beats": voice_beats_list},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"  -> Đã lưu timing từng câu: {voice_beats_file} ({len(voice_beats_list)} beats)")

    # Giải phóng VRAM trước khi nạp Faster-Whisper
    if f5tts is not None:
        del f5tts
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # 4. Tạo phụ đề SRT chuẩn từng mili-giây bằng Faster-Whisper
    if not args.no_srt:
        out_srt_path = Path(args.output_srt)
        if not out_srt_path.is_absolute():
            out_srt_path = (active_root / out_srt_path).resolve()
        print(f"[4/4] Đang tạo phụ đề SRT bằng Faster-Whisper ({args.whisper_model})...")
        line_count = generate_srt_from_audio(
            wav_path=out_wav_path,
            srt_path=out_srt_path,
            whisper_model_size=args.whisper_model,
            prompt_hint=raw_script,
            voice_beats_file=voice_beats_file,
        )
        print(f"  -> Đã xuất {line_count} dòng phụ đề: {out_srt_path}")

    print("\n[HOÀN TẤT] Voice Engine xử lý thành công.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
