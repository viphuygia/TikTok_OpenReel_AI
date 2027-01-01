#!/usr/bin/env python3
"""Pre-generate permanent MP3 voice previews into 06_assets_audio/voice_previews/."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import voice_engine as _ve


def main() -> int:
    parser = argparse.ArgumentParser(description="Build permanent voice preview MP3 library.")
    parser.add_argument("--accent", default="south", help="Accent for Gemini TTS previews (default: south).")
    parser.add_argument("--force", action="store_true", help="Overwrite existing preview MP3 files.")
    parser.add_argument(
        "--engines",
        default="edge_tts,vieneu_preset,vietvoice_tts,gemini_tts",
        help="Comma-separated engines to generate (default: all non-clone engines).",
    )
    args = parser.parse_args()
    wanted = {e.strip().lower() for e in str(args.engines or "").split(",") if e.strip()}
    presets = [
        p for p in _ve.list_free_voice_catalog()["presets"]
        if str(p.get("tts_engine") or "").lower() in wanted
    ]

    # Order offline zero-cost engines cleanly so VRAM is released right after each engine batch
    order = {"edge_tts": 0, "vieneu_preset": 1, "vietvoice_tts": 2, "gemini_tts": 3}
    presets.sort(key=lambda p: (order.get(str(p.get("tts_engine") or ""), 9), str(p.get("id") or "")))

    ok_cnt = 0
    skip_cnt = 0
    fail_list: list[tuple[str, str]] = []
    last_eng = ""

    for idx, p in enumerate(presets, 1):
        eng = str(p.get("tts_engine") or "")
        pid = str(p.get("id") or "")
        if last_eng and last_eng != eng:
            if last_eng == "vieneu_preset":
                _ve.release_cached_vieneu_model()
            elif last_eng == "vietvoice_tts":
                _ve.release_cached_vietvoice_model()
        last_eng = eng

        out_mp3 = _ve.get_permanent_voice_preview_path(pid, accent=args.accent)
        if not args.force and out_mp3.is_file() and out_mp3.stat().st_size > 1000:
            skip_cnt += 1
            print(f"[{idx:02d}/{len(presets)}] SKIP {pid} ({out_mp3.name})", flush=True)
            continue

        t0 = time.perf_counter()
        try:
            mp3_p, _ = _ve.ensure_permanent_voice_preview(pid, accent=args.accent, force=args.force)
            ok_cnt += 1
            print(
                f"[{idx:02d}/{len(presets)}] OK   {pid} -> {mp3_p.name} "
                f"({mp3_p.stat().st_size // 1024} KB · {time.perf_counter() - t0:.1f}s)",
                flush=True,
            )
        except PermissionError as exc:
            fail_list.append((pid, str(exc)))
            print(f"[{idx:02d}/{len(presets)}] STOP {pid}: {exc}", flush=True)
            if eng == "gemini_tts":
                print("Gemini RPD exhausted — stopping Gemini batch (already saved previews are preserved).", flush=True)
                break
        except Exception as exc:
            fail_list.append((pid, str(exc)))
            print(f"[{idx:02d}/{len(presets)}] FAIL {pid}: {exc}", flush=True)

    _ve.release_cached_vieneu_model()
    _ve.release_cached_vietvoice_model()

    total_kb = sum(
        f.stat().st_size for f in _ve.VOICE_PREVIEWS_DIR.glob("*.mp3")
    ) / 1024.0 if _ve.VOICE_PREVIEWS_DIR.is_dir() else 0.0
    print(
        f"\nDONE: created={ok_cnt}, skipped={skip_cnt}, failed={len(fail_list)}, "
        f"library_size={total_kb:.1f} KB ({_ve.VOICE_PREVIEWS_DIR})",
        flush=True,
    )
    if fail_list:
        for pid, err in fail_list:
            print(f"  - {pid}: {err}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
