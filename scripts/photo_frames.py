"""Decode HDR photos from original 10-bit samples. No changes to video render filters."""
import json
import subprocess
from contextlib import closing
from threading import Timer, local

import numpy as np

from hdr_utils import probe_video_color_info, resolve_ffprobe_bin
from prepare_clips import find_binary

PROFILE = "natural-srgb-v1"


def hdr_filter(path):
    info = probe_video_color_info(path, ffmpeg_bin=find_binary("ffmpeg"))
    transfer = info["color_transfer"]
    if not info["pix_fmt"]:
        raise ValueError(f"Không đọc được thông tin màu {path.name}. Kiểm tra FFprobe.")
    # 10-bit or wide gamut alone is insufficient evidence of HDR.
    if transfer not in ("arib-std-b67", "smpte2084"):
        return ""
    matrix = "bt2020c" if info["color_space"] == "bt2020c" else "bt2020nc"
    primaries = "bt709" if info["color_primaries"] == "bt709" else "bt2020"
    return (f"zscale=tin={transfer}:pin={primaries}:min={matrix}:t=linear:npl=120,"
            "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0:peak=10,"
            "zscale=t=iec61966-2-1:p=bt709:r=full,format=gbrp")


def _seek_times(path, ids):
    """MOV presentation times, not average FPS. Fall back to indexed decoding on ambiguity."""
    if path.suffix.lower() not in (".mov",".mp4",".m4v") or len(ids)>5:
        return None
    try:
        result = subprocess.run([resolve_ffprobe_bin(ffmpeg_bin=find_binary("ffmpeg")),
            "-v","error","-select_streams","v:0","-read_intervals","%+#180000","-show_entries",
            "stream=nb_frames,start_time,codec_name:packet=pts_time,flags","-of","json",str(path)],
            capture_output=True,timeout=20,check=True)
        data=json.loads(result.stdout)
        stream=data["streams"][0]
        packets=data["packets"]
        if (stream["codec_name"] not in ("hevc","h264") or int(stream["nb_frames"])!=len(packets)
                or float(stream["start_time"])!=0 or any("D" in p["flags"] for p in packets)):
            return None
        times=sorted(float(p["pts_time"]) for p in packets)
        if times[0]!=0 or any(b-a<.002 for a,b in zip(times,times[1:])):
            return None
        # Seek just before each PTS to avoid rounding to the following frame.
        return [max(0.,times[i]-.001) for i in ids]
    except (OSError,subprocess.SubprocessError,ValueError,TypeError,KeyError,IndexError):
        return None


def frames(path,indices,vf,small=False):
    ids=sorted(set(int(i) for i in indices))
    if not small and ids and ids[0]>=0 and ids[-1]>120 and vf:
        times=_seek_times(path,ids)
        if times and times[-1]>len(times)*1.5:
            for idx,seconds in zip(ids,times):
                with closing(_decode(path,[0],vf,False,seconds)) as decoded:
                    yield idx,next(decoded)[1]
            return
    yield from _decode(path,ids,vf,small)


def _decode(path, indices, vf, small=False, seconds=None):
    """One sequential pass. Select by frame index, including for variable frame rate sources."""
    ids = sorted(set(int(n) for n in indices))
    if not ids or ids[0] < 0 or not vf:
        raise ValueError("Thiếu mốc ảnh hoặc cấu hình HDR.")
    selection = "+".join(f"eq(n\\,{i})" for i in ids)
    scale = "scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2," if small else ""
    cmd = [find_binary("ffmpeg"), "-nostdin", "-loglevel", "error", "-threads", "2",
           "-filter_threads", "2", *(["-ss",f"{seconds:.6f}"] if seconds is not None else []), "-i", str(path), "-map", "0:v:0", "-an", "-sn",
           "-vf", f"select={selection},{scale}{vf}", "-fps_mode", "passthrough",
           "-frames:v", str(len(ids)), "-c:v", "ppm", "-f", "image2pipe", "pipe:1"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0) | getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0)) as proc:
        stream = proc.stdout
        watchdog = Timer(1800, proc.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            for idx in ids:
                if stream.readline(16).strip() != b"P6":
                    raise RuntimeError(f"Không đọc được ảnh HDR {path.name} tại frame {idx}. Kiểm tra FFmpeg zscale và tonemap.")
                w, h = map(int, stream.readline(64).split())
                if stream.readline(16).strip() != b"255" or not 0 < w*h <= 64000000:
                    raise ValueError("Kích thước ảnh HDR không hợp lệ.")
                data = stream.read(w*h*3)
                if len(data) != w*h*3:
                    raise RuntimeError("Khung hình HDR chưa đủ dữ liệu.")
                yield idx, np.frombuffer(data,np.uint8).reshape(h,w,3)[:,:,::-1].copy()
            if proc.wait(timeout=15):
                raise RuntimeError("FFmpeg không hoàn tất chuyển màu.")
        finally:
            watchdog.cancel()
            if proc.poll() is None:
                proc.kill()


def one(path, idx, vf, small=False):
    with closing(frames(path,[idx],vf,small)) as rows:
        return next(rows)[1]


def probes(count, fps, base, speed):
    # More opportunities on long clips. Keep a short burst inside each time window.
    duration = count / fps
    budget = {"fast": (12,1), "balanced": (36,3), "deep": (54,5)}
    maximum, burst = budget[speed]
    n = min(count,maximum,max(min(base,maximum),round(duration/3)))
    edges = np.linspace(0,count,n+1,dtype=int)
    result = {}
    for a,b in zip(edges,edges[1:]):
        mid = (a+b-1)//2
        radius = min(int(fps*.6),mid-a,b-1-mid)
        ids = [mid] if burst==1 else np.linspace(mid-radius,mid+radius,burst).round().astype(int)
        for idx in ids:
            result[int(idx)] = int(a)
    return result


_models = local()


def expression_hint(cv2, face):
    """Soft preference only. A missing detection never means closed eyes."""
    if min(face.shape)<48 or not hasattr(cv2,"data"):
        return 0.
    if not hasattr(_models,"pair"):
        _models.pair = [cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_"+name+".xml")
                        for name in ("eye","smile")]
    eye, smile = _models.pair
    roi = cv2.resize(face,(96,96))
    eyes = [] if eye.empty() else eye.detectMultiScale(roi[8:60],1.15,5,minSize=(12,12))
    smiling = not smile.empty() and len(smile.detectMultiScale(roi[44:],1.2,21,minSize=(28,12)))>0
    return (.055 if len(eyes)>=2 else 0.) + (.055 if smiling else 0.)
