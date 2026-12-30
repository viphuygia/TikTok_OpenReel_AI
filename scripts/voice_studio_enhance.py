#!/usr/bin/env python3
"""Psychoacoustic studio voice enhancer for muffled local TTS (e.g., 24kHz F5-TTS).

Rebuilds missing 3kHz-9kHz vocal presence harmonics naturally via soft asymmetric
band-limited saturation (never harsh EQ boosting of near-zero noise floor),
applies a gentle 90Hz rumble filter, upsamples 24kHz -> 48kHz, levels RMS toward
-15.5 dBFS, and applies a smooth soft-knee peak limiter at -1.2 dBFS.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


def _compute_spectrum_stats(x: np.ndarray, sr: int) -> dict[str, Any]:
    mono = np.asarray(x, dtype=np.float32)
    if mono.ndim > 1:
        mono = mono.mean(axis=1)
    if mono.size == 0:
        return {
            "sr": int(sr),
            "dur": 0.0,
            "rms_dbfs": -96.0,
            "peak_dbfs": -96.0,
            "low_pct": 0.0,
            "mid_pct": 0.0,
            "pres_pct": 0.0,
            "air_pct": 0.0,
            "sil_pct": 100.0,
        }
    rms = float(np.sqrt(np.mean(mono ** 2)))
    peak = float(np.max(np.abs(mono)))
    fft = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(len(mono), 1.0 / float(sr))
    power = fft ** 2
    total_e = float(np.sum(power)) + 1e-12
    low_pct = float(np.sum(power[(freqs >= 80.0) & (freqs < 300.0)])) / total_e * 100.0
    mid_pct = float(np.sum(power[(freqs >= 300.0) & (freqs < 3000.0)])) / total_e * 100.0
    pres_pct = float(np.sum(power[(freqs >= 3000.0) & (freqs < 8000.0)])) / total_e * 100.0
    air_pct = float(np.sum(power[freqs >= 8000.0])) / total_e * 100.0
    win = max(1, int(sr * 0.03))
    n_frames = len(mono) // win
    if n_frames > 0:
        framed = mono[: n_frames * win].reshape(n_frames, win)
        f_rms = np.sqrt(np.mean(framed ** 2, axis=1))
        sil_pct = float(np.mean(f_rms < 0.015)) * 100.0
    else:
        sil_pct = 0.0
    return {
        "sr": int(sr),
        "dur": round(len(mono) / float(sr), 3),
        "rms_dbfs": round(20.0 * float(np.log10(max(rms, 1e-9))), 2),
        "peak_dbfs": round(20.0 * float(np.log10(max(peak, 1e-9))), 2),
        "low_pct": round(low_pct, 2),
        "mid_pct": round(mid_pct, 2),
        "pres_pct": round(pres_pct, 2),
        "air_pct": round(air_pct, 2),
        "sil_pct": round(sil_pct, 1),
    }


def measure_voice_spectrum(wav_path: str | Path) -> dict[str, Any]:
    data, sr = sf.read(str(wav_path), dtype="float32")
    return _compute_spectrum_stats(data, int(sr))


def enhance_studio_voice(
    wav_path: str | Path,
    out_path: str | Path | None = None,
    *,
    auto_detect: bool = True,
) -> dict[str, Any]:
    """Enhance a vocal WAV into crisp 48kHz studio clarity without harsh EQ."""
    from scipy.signal import butter, resample_poly, sosfiltfilt

    src = Path(wav_path)
    dst = Path(out_path) if out_path is not None else src
    data, sr = sf.read(str(src), dtype="float32")
    sr = int(sr)
    if data.ndim > 1:
        data = data.mean(axis=1)
    x = np.nan_to_num(np.asarray(data, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    before = _compute_spectrum_stats(x, sr)
    if x.size < max(256, sr // 10):
        if dst != src:
            sf.write(str(dst), x, sr, subtype="PCM_16")
        return {"before": before, "after": before, "enhanced": False, "blend": 0.0}

    # 1. Upsample 24kHz (or <44.1kHz) to 48kHz cleanly so harmonics above 8kHz never alias
    if sr < 44100:
        if sr == 24000:
            x = resample_poly(x, 2, 1).astype(np.float32)
            sr = 48000
        elif sr == 16000:
            x = resample_poly(x, 3, 1).astype(np.float32)
            sr = 48000
        else:
            up = 48000 // max(1, int(np.gcd(48000, sr)))
            dn = sr // max(1, int(np.gcd(48000, sr)))
            if up <= 16 and dn <= 16:
                x = resample_poly(x, up, dn).astype(np.float32)
                sr = 48000

    nyq = sr * 0.5

    # 2. Gentle 90Hz rumble/mud filter (2nd-order Butterworth, zero phase distortion)
    hp_90 = butter(2, 90.0 / nyq, btype="highpass", output="sos")
    clean = sosfiltfilt(hp_90, x).astype(np.float32)

    # 3. Psychoacoustic harmonic exciter scaled by existing 3k-8kHz presence
    if auto_detect:
        pres = float(before["pres_pct"])
        if pres < 1.5:
            blend = 0.22
        elif pres < 4.0:
            blend = 0.11
        else:
            blend = 0.0
    else:
        blend = 0.22

    if blend > 0.0 and nyq > 4000.0:
        lo_hz = 1100.0 / nyq
        hi_hz = min(0.85, 3600.0 / nyq)
        bp_mid = butter(4, [lo_hz, hi_hz], btype="bandpass", output="sos")
        band = sosfiltfilt(bp_mid, clean).astype(np.float32)
        b_rms = float(np.sqrt(np.mean(band ** 2))) + 1e-8
        norm_band = np.clip(band / (b_rms * 2.5), -3.0, 3.0)
        # Even + odd harmonics recreate crisp consonants (s, x, t, ch, tr) and air
        excited = np.tanh(2.4 * norm_band) + 0.24 * (norm_band ** 2) - 0.12
        hp_hz = min(0.82, 2800.0 / nyq)
        lp_hz = min(0.92, 11500.0 / nyq)
        bp_harm = butter(3, [hp_hz, lp_hz], btype="bandpass", output="sos")
        harm = sosfiltfilt(bp_harm, excited).astype(np.float32)
        h_rms = float(np.sqrt(np.mean(harm ** 2))) + 1e-8
        c_rms = float(np.sqrt(np.mean(clean ** 2))) + 1e-8
        harm = harm * (c_rms / h_rms)
        clean = (clean + blend * harm).astype(np.float32)

        # Gentle presence shelf polish (+2.2 dB above 3.2kHz via split-band sum, capped so no hiss)
        if before["pres_pct"] < 1.5 and nyq > 4500.0:
            bp_air = butter(2, [min(0.80, 3200.0 / nyq), min(0.90, 9000.0 / nyq)], btype="bandpass", output="sos")
            clean = (clean + 0.22 * sosfiltfilt(bp_air, clean)).astype(np.float32)

    # 4. Smooth RMS leveling toward -15.5 dBFS (gain capped <= +8 dB)
    cur_rms = float(np.sqrt(np.mean(clean ** 2))) + 1e-9
    target_rms = 10.0 ** (-15.5 / 20.0)
    max_gain = 10.0 ** (8.0 / 20.0)
    gain = min(max_gain, target_rms / cur_rms)
    clean = clean * gain

    # 5. Soft-knee peak limiter at -1.2 dBFS (ceiling = 0.87)
    ceiling = 0.87
    knee = 0.72
    mag = np.abs(clean)
    over = mag > knee
    if np.any(over):
        excess = (mag[over] - knee) / max(1e-6, (ceiling - knee))
        compressed = knee + (ceiling - knee) * np.tanh(excess)
        clean[over] = np.sign(clean[over]) * np.minimum(compressed, ceiling)
    clean = np.clip(clean, -ceiling, ceiling).astype(np.float32)

    dst.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(dst), clean, sr, subtype="PCM_16")
    after = _compute_spectrum_stats(clean, sr)
    return {"before": before, "after": after, "enhanced": blend > 0.0, "blend": blend}
