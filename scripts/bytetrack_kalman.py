"""MIT-licensed ByteTrack + 8-State Kalman Filter tracker for faces, license plates, and AE effects.

Uses only NumPy and SciPy (`scipy.optimize.linear_sum_assignment`) — zero GPL dependencies.
Inspired by ByteTrack (Zhang et al., ECCV 2022, MIT License):
  - Stage 1 associates high-confidence detections to Kalman-predicted active tracks.
  - Stage 2 rescues unmatched active tracks using low-confidence detections without
    spawning spurious new tracks from background noise.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

try:
    from scipy.optimize import linear_sum_assignment as _hungarian  # type: ignore
except Exception:  # pragma: no cover - scipy is installed in venv, keep graceful fallback
    _hungarian = None


def _box_iou_xywh(
    a_cx: float, a_cy: float, a_w: float, a_h: float,
    b_cx: float, b_cy: float, b_w: float, b_h: float,
) -> float:
    ax1, ay1 = a_cx - a_w * 0.5, a_cy - a_h * 0.5
    ax2, ay2 = a_cx + a_w * 0.5, a_cy + a_h * 0.5
    bx1, by1 = b_cx - b_w * 0.5, b_cy - b_h * 0.5
    bx2, by2 = b_cx + b_w * 0.5, b_cy + b_h * 0.5
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = max(1e-6, a_w * a_h + b_w * b_h - inter)
    return float(inter / union)


class KalmanBoxFilter:
    """Constant-velocity 8-state Kalman filter over [cx, cy, w, h, vx, vy, vw, vh]."""

    def __init__(self, cx: float, cy: float, w: float, h: float, frame_idx: int) -> None:
        self.x = np.array([cx, cy, max(4.0, w), max(4.0, h), 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
        self.P = np.diag([25.0, 25.0, 25.0, 25.0, 400.0, 400.0, 250.0, 250.0]).astype(np.float64)
        self.H = np.hstack([np.eye(4, dtype=np.float64), np.zeros((4, 4), dtype=np.float64)])
        self.R = np.diag([16.0, 16.0, 20.0, 20.0]).astype(np.float64)
        self.last_frame = int(frame_idx)

    def predict_state(self, frame_idx: int) -> np.ndarray:
        """Non-mutating Kalman state projection to `frame_idx` with velocity damping on long gaps."""
        dt = float(max(0, int(frame_idx) - self.last_frame))
        if dt <= 0.0:
            return self.x.copy()
        # Damp velocity slightly on multi-frame occlusion so boxes don't overshoot wildly
        damp = math.exp(-0.08 * max(0.0, dt - 2.0))
        eff_dt = dt * damp
        out = self.x.copy()
        out[0] += out[4] * eff_dt
        out[1] += out[5] * eff_dt
        out[2] = max(4.0, out[2] + out[6] * eff_dt)
        out[3] = max(4.0, out[3] + out[7] * eff_dt)
        out[4:8] *= damp
        return out

    def update(self, cx: float, cy: float, w: float, h: float, frame_idx: int) -> np.ndarray:
        dt = float(max(1, int(frame_idx) - self.last_frame))
        F = np.eye(8, dtype=np.float64)
        damp = math.exp(-0.08 * max(0.0, dt - 2.0))
        eff_dt = dt * damp
        for i in range(4):
            F[i, i + 4] = eff_dt
            F[i + 4, i + 4] = damp
        q_pos = 12.0 * dt
        q_vel = 30.0 * dt
        Q = np.diag([q_pos, q_pos, q_pos * 0.7, q_pos * 0.7, q_vel, q_vel, q_vel * 0.5, q_vel * 0.5])

        # Predict step
        x_pred = F @ self.x
        x_pred[2] = max(4.0, x_pred[2])
        x_pred[3] = max(4.0, x_pred[3])
        P_pred = F @ self.P @ F.T + Q

        # Update step
        z = np.array([cx, cy, max(4.0, w), max(4.0, h)], dtype=np.float64)
        y = z - (self.H @ x_pred)
        S = self.H @ P_pred @ self.H.T + self.R
        K = P_pred @ self.H.T @ np.linalg.inv(S)
        self.x = x_pred + K @ y
        self.x[2] = max(4.0, self.x[2])
        self.x[3] = max(4.0, self.x[3])
        # Clamp extreme velocities caused by noisy detections
        self.x[4:8] = np.clip(self.x[4:8], -60.0, 60.0)
        I = np.eye(8, dtype=np.float64)
        self.P = (I - K @ self.H) @ P_pred
        self.last_frame = int(frame_idx)
        return self.x.copy()


def _solve_assignment(cost_matrix: np.ndarray, max_cost: float) -> list[tuple[int, int]]:
    rows, cols = cost_matrix.shape
    if rows == 0 or cols == 0:
        return []
    pairs: list[tuple[int, int]] = []
    if _hungarian is not None:
        r_ind, c_ind = _hungarian(cost_matrix)
        for ri, ci in zip(r_ind.tolist(), c_ind.tolist()):
            if float(cost_matrix[ri, ci]) <= max_cost:
                pairs.append((ri, ci))
        return pairs
    # Deterministic greedy fallback if scipy unavailable
    flat = [
        (float(cost_matrix[ri, ci]), ri, ci)
        for ri in range(rows)
        for ci in range(cols)
        if float(cost_matrix[ri, ci]) <= max_cost
    ]
    flat.sort(key=lambda t: t[0])
    used_r: set[int] = set()
    used_c: set[int] = set()
    for _, ri, ci in flat:
        if ri in used_r or ci in used_c:
            continue
        used_r.add(ri)
        used_c.add(ci)
        pairs.append((ri, ci))
    return pairs


def _build_cost_matrix(
    track_preds: list[np.ndarray],
    dets: list[dict[str, Any]],
    frame_gaps: list[int],
    *,
    fps: float,
    iou_weight: float,
    base_dist_mult: float,
) -> np.ndarray:
    n_t = len(track_preds)
    n_d = len(dets)
    cost = np.full((n_t, n_d), 99.0, dtype=np.float64)
    for ti in range(n_t):
        px, py, pw, ph = float(track_preds[ti][0]), float(track_preds[ti][1]), float(track_preds[ti][2]), float(track_preds[ti][3])
        gap = max(1, frame_gaps[ti])
        for di, d in enumerate(dets):
            dcx, dcy = float(d["cx"]), float(d["cy"])
            dw, dh = max(4.0, float(d["w"])), max(4.0, float(d["h"]))
            iou = _box_iou_xywh(px, py, pw, ph, dcx, dcy, dw, dh)
            dist = math.hypot(dcx - px, dcy - py)
            ref_size = max(12.0, (pw + ph + dw + dh) * 0.25)
            allowed_dist = ref_size * (base_dist_mult + 0.22 * (gap / max(1.0, fps * 0.15)))
            if iou < 0.05 and dist > allowed_dist:
                continue
            norm_dist = min(1.5, dist / max(1.0, allowed_dist))
            combined = iou_weight * (1.0 - iou) + (1.0 - iou_weight) * norm_dist
            cost[ti, di] = combined
    return cost


def link_detections_bytetrack(
    keyframes: list[tuple[int, list[dict[str, Any]]]],
    *,
    fps: float = 30.0,
    high_thresh: float = 0.42,
    low_thresh: float = 0.20,
    max_gap_frames: int = 30,
    iou_weight: float = 0.55,
    base_dist_mult: float = 1.60,
    max_cost_high: float = 0.88,
    max_cost_low: float = 0.80,
) -> list[list[dict[str, Any]]]:
    """Link per-keyframe detections into smooth Kalman-filtered ByteTrack trajectories.

    Stage 1 matches high-confidence detections (`score >= high_thresh`) to active tracks.
    Stage 2 rescues remaining active tracks with low-confidence detections
    (`low_thresh <= score < high_thresh`) without spawning spurious new tracks.
    """
    if not keyframes:
        return []

    tracks: list[list[dict[str, Any]]] = []
    filters: list[KalmanBoxFilter] = []

    for f_idx_raw, dets in keyframes:
        f_idx = int(f_idx_raw)
        if not dets:
            continue

        high_dets: list[dict[str, Any]] = []
        low_dets: list[dict[str, Any]] = []
        for d in dets:
            sc = float(d.get("score") if d.get("score") is not None else 0.75)
            if sc >= high_thresh:
                high_dets.append(d)
            elif sc >= low_thresh:
                low_dets.append(d)

        active_ti: list[int] = []
        active_preds: list[np.ndarray] = []
        active_gaps: list[int] = []
        for ti, kf in enumerate(filters):
            gap = f_idx - kf.last_frame
            if 0 < gap <= max_gap_frames:
                active_ti.append(ti)
                active_preds.append(kf.predict_state(f_idx))
                active_gaps.append(gap)

        matched_ti: set[int] = set()
        matched_hi_di: set[int] = set()

        # Stage 1: High-confidence Hungarian matching
        if active_ti and high_dets:
            cost_hi = _build_cost_matrix(
                active_preds, high_dets, active_gaps,
                fps=fps, iou_weight=iou_weight, base_dist_mult=base_dist_mult,
            )
            for local_ti, di in _solve_assignment(cost_hi, max_cost=max_cost_high):
                ti = active_ti[local_ti]
                d = high_dets[di]
                kf_state = filters[ti].update(float(d["cx"]), float(d["cy"]), float(d["w"]), float(d["h"]), f_idx)
                node = {
                    "frame": f_idx,
                    **d,
                    "kf_vx": round(float(kf_state[4]), 3),
                    "kf_vy": round(float(kf_state[5]), 3),
                }
                tracks[ti].append(node)
                matched_ti.add(ti)
                matched_hi_di.add(di)

        # Stage 2 (ByteTrack Rescue): Unmatched active tracks vs low-confidence detections
        rem_active = [
            (ti, pred, gap)
            for ti, pred, gap in zip(active_ti, active_preds, active_gaps)
            if ti not in matched_ti
        ]
        if rem_active and low_dets:
            rem_tis = [x[0] for x in rem_active]
            rem_preds = [x[1] for x in rem_active]
            rem_gaps = [x[2] for x in rem_active]
            cost_lo = _build_cost_matrix(
                rem_preds, low_dets, rem_gaps,
                fps=fps, iou_weight=max(0.60, iou_weight), base_dist_mult=max(1.25, base_dist_mult * 0.90),
            )
            for local_ti, di in _solve_assignment(cost_lo, max_cost=max_cost_low):
                ti = rem_tis[local_ti]
                d = low_dets[di]
                kf_state = filters[ti].update(float(d["cx"]), float(d["cy"]), float(d["w"]), float(d["h"]), f_idx)
                node = {
                    "frame": f_idx,
                    **d,
                    "rescued_low": True,
                    "kf_vx": round(float(kf_state[4]), 3),
                    "kf_vy": round(float(kf_state[5]), 3),
                }
                tracks[ti].append(node)
                matched_ti.add(ti)

        # Spawn new tracks ONLY from unmatched high-confidence detections
        for di, d in enumerate(high_dets):
            if di in matched_hi_di:
                continue
            kf = KalmanBoxFilter(float(d["cx"]), float(d["cy"]), float(d["w"]), float(d["h"]), f_idx)
            filters.append(kf)
            tracks.append([{"frame": f_idx, **d, "kf_vx": 0.0, "kf_vy": 0.0}])

    return tracks
