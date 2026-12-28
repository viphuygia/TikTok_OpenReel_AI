"""Chronological shot selection and read-only checks on completed vlog frames."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np


def samples(path, ffmpeg, cancel, *, source=False):
    # Sample seekable keyframes for long originals. Check every frame on the output.
    args = [ffmpeg, "-v", "error", "-threads", "2"]
    if source:
        args += ["-skip_frame", "nokey"]
    vf = ("fps=1," if source else "") + "scale=16:10:flags=area,format=gray"
    args += ["-i", str(path), "-an", "-vf", vf, "-f", "rawvideo", "-"]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("PIPELINE_CANCELLED")
                try:
                    data, _ = proc.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
    if proc.returncode or not data or len(data) % 160:
        raise ValueError("Không đọc được khung hình")
    return np.frombuffer(data, np.uint8).reshape(-1, 160)


def source_samples(path, cache_dir, ffmpeg, cancel):
    if not ffmpeg or not path.is_file() or not path.stat().st_size:
        return None
    stat = path.stat()
    key = hashlib.sha256(f"v1:{path}:{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()
    dest = Path(cache_dir) / "_scene_samples" / (key + ".npy") if cache_dir else None
    if dest and dest.exists():
        try:
            data = np.load(dest, allow_pickle=False)
            if data.dtype == np.uint8 and data.ndim == 2 and data.shape[1] == 160:
                return data
        except (OSError, ValueError, EOFError):
            pass
    try:
        data = samples(path, ffmpeg, cancel, source=True)
    except (OSError, ValueError):
        return None
    if dest:
        temp_path = None
        try:
            dest.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                temp_path = Path(tmp.name)
                np.save(tmp, data)
            os.replace(tmp.name, dest)
        except OSError:
            if temp_path:
                temp_path.unlink(missing_ok=True)
    return data


def source_warning(seconds, total=0):
    share = seconds / total if total else 0
    if seconds <= 600 and not (seconds >= 60 and .30 < share < 1):
        return ""
    level = next((f"trên {m} phút" for m in (30, 20, 10) if seconds > 60*m), "chiếm nhiều thời lượng")
    return level + (f" · {share:.0%} nguồn" if share else "")


def diverse_shots(frames, shots, speech):
    """Prefer the strongest representative of a repeated view, retaining dialogue."""
    f = frames.astype(np.float32)
    candidates = []
    for i, (start, length) in enumerate(shots):
        part = f[int(start):int(start + length) + 1]
        if not len(part):
            continue
        spoken = any(s["start"] < start + length and s["end"] > start for s in speech)
        motion = np.abs(part[-1] - part[0]).mean()
        quality = part.std(axis=1).mean() + min(motion, 15)
        candidates.append((spoken, quality, i, part.mean(axis=0), motion))
    keep, views = [], []
    for spoken, _, i, view, motion in sorted(candidates, key=lambda x:x[:3], reverse=True):
        if not spoken and motion < 10 and any(np.abs(view - other).mean() < 10 for other in views):
            continue
        keep.append(i)
        views.append(view)
    return [shots[i] for i in sorted(keep)] or shots


def select_shots(frames, start, span, count, duration, speech):
    """Rank candidates within each chronological slot and redistribute time by activity."""
    f = frames.astype(np.float32)
    delta = np.abs(np.diff(f, axis=0, prepend=f[:1])).mean(axis=1)
    cuts = np.flatnonzero(delta > 38)
    score = np.minimum(f.std(axis=1), 45) + np.minimum(delta, 18)
    score[(f.mean(axis=1) < 25) | (f.mean(axis=1) > 230)] -= 60
    for line in speech:
        a, b = int(line["start"]), int(line["end"]) + 1
        score[max(0, a):b] += 18
    slot = span / count
    selected = []
    for i in range(count):
        left = start + slot * i
        right = left + slot
        choices = np.arange(int(np.ceil(left)), min(len(f), int(right)))
        if not len(choices):
            selected.append((left, 0))
            continue
        rank = score[choices].copy()
        if selected:
            previous = min(len(f) - 1, int(selected[-1][0]))
            rank[np.abs(f[choices] - f[previous]).mean(axis=1) < 8] -= 40
        best = int(choices[rank.argmax()])
        selected.append((best, float(rank.max())))
    weights = np.clip(np.array([s for _, s in selected]) / 55, .7, 1.4)
    lengths = np.full(count, duration)
    # Transfer time only between adjacent shots, preserving total duration.
    for i in range(1, count):
        shift = np.clip((weights[i] - weights[i-1]) * duration * .45,
                        -min(slot-lengths[i-1], lengths[i]-1.8),
                        min(slot-lengths[i], lengths[i-1]-1.8))
        lengths[i-1] -= shift
        lengths[i] += shift
    for i, (moment, _) in enumerate(selected):
        left = start + slot * i
        length = round(float(lengths[i]), 2)
        right = left + slot - length
        begin = min(right, max(left, moment - length * .35))
        nearby = cuts[(cuts >= left) & (cuts <= right) & (cuts <= moment) & (cuts > moment-length)]
        if len(nearby):
            begin = float(nearby[-1])
        for line in speech:
            if left <= line["start"] < begin < line["end"] and line["start"] + length >= moment:
                begin = line["start"]
                break
        yield float(begin), length


def hold_shot(shots, i, seconds):
    """Borrow only unused B-roll time within a chapter. Keep its end and audio clock fixed."""
    if i + 1 >= len(shots) or seconds <= 0:
        return False
    a, b = shots[i:i+2]
    if a.get("chapter_index") != b.get("chapter_index") or any(
        s.get("has_speech") or s.get("speech_windows_tl") or s.get("keep_original_speech")
        or s.get("overlay_source_windows")
        or s.get("is_overview") or s.get("is_trailer") or s.get("speed", 1) != 1
        for s in (a, b)
    ):
        return False
    room = a.get("hold_room", 0)
    if seconds > min(room, b["duration"] - 1.8, 2.5):
        return False
    a["hold_room"] = round(room - seconds, 3)
    for obj, key, delta in ((a,"end",seconds), (a,"duration",seconds), (a,"timeline_end",seconds),
                            (b,"start",seconds), (b,"duration",-seconds), (b,"timeline_start",seconds)):
        obj[key] = round(obj[key] + delta, 3)
    return True


def inspect_output(path, ffmpeg, cancel, fps=30):
    frames = samples(path, ffmpeg, cancel)
    light = frames.mean(axis=1)
    dark, white = [], []
    for i in range(4, len(light)-5):
        if light[i] < 26 and min(light[i-4],light[i+5]) > light[i]+30 and light[i] == min(light[i-3:i+4]):
            dark.append(round(i/fps, 2))
        if light[i] > 235 and max(light[i-4],light[i+5]) < light[i]-30 and light[i] == max(light[i-3:i+4]):
            white.append(round(i/fps, 2))
    # A burst can span several frames. Report the start of each event only.
    for events in (dark, white):
        events[:] = [t for i, t in enumerate(events) if not i or t-events[i-1] > .12]
    return {"dark": dark, "white": white, "seconds": round(len(light)/fps, 2)}


def align_picture(plan, alignment, matches):
    """Apply only the accepted voice take. Keep the next confirmed visual anchor visible."""
    shots = plan["segments"]
    for chapter, line, end, extra in alignment.get("visual_holds", []):
        for i, shot in enumerate(shots[:-1]):
            if shot.get("chapter_index") != chapter or abs(shot["timeline_end"] - end) > .01:
                continue
            if any(end <= m["shown_sec"] < end + extra for m in matches):
                break
            if hold_shot(shots, i, extra):
                alignment["review"] = [r for r in alignment.get("review", [])
                                       if (r["chapter"], r["line"], r["reason"]) != (chapter, line, "timing_conflict")]
                alignment["held_shots"] = alignment.get("held_shots", 0) + 1
            break


def shot_seconds(mode, profile):
    if mode in ("slow", "balanced", "fast"):
        return {"slow": 7., "balanced": 4.5, "fast": 2.5}[mode]
    base = float(profile.get("shot_sec") or 6.2)
    if str(profile.get("pacing_preset") or "").strip().lower() in ("nonstop", "turbo"):
        return min(2.5, base)
    return base
