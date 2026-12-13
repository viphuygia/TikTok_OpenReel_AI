"""Conservative acceleration for SDR sources. Callers keep the original CPU commands."""
from functools import lru_cache
import json
import subprocess
from pathlib import Path


@lru_cache(maxsize=512)
def _dimensions(probe, path, mtime, size):
    data = subprocess.check_output([probe, "-v", "error", "-select_streams", "v:0",
        "-show_streams", "-of", "json", path], timeout=8)
    v = json.loads(data)["streams"][0]
    if (v.get("codec_name") not in ("h264", "hevc") or v.get("pix_fmt") != "yuv420p"
            or v.get("sample_aspect_ratio", "1:1") != "1:1"
            or v.get("color_transfer") in ("smpte2084", "arib-std-b67")
            or v.get("color_range") == "pc" or v.get("tags", {}).get("rotate")
            or any(x.get("rotation") for x in v.get("side_data_list", []))):
        return None
    return int(v["width"]), int(v["height"])


def dimensions(probe, src):
    try:
        st = Path(src).stat()
        return _dimensions(probe, str(src), st.st_mtime_ns, st.st_size)
    except (OSError, ValueError, TypeError, IndexError, KeyError, subprocess.SubprocessError):
        return None


def _cuda(cmd, vf):
    args = cmd.copy()
    args[args.index("-vf") + 1] = vf
    i = args.index("-i")
    args[i:i] = ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    return args


def review_command(cmd, probe, src):
    dims = dimensions(probe, src)
    if not dims or min(dims) <= 0:
        return None
    w, h = dims
    long_side = 2 * round(240 * max(dims) / min(dims))
    width, height = (long_side, 480) if w >= h else (480, long_side)
    return _cuda(cmd, f"scale_cuda={width}:{height}:interp_algo=lanczos")


def cut_command(cmd, probe, src, width, height):
    if max(width, height) < 3000:
        return None
    dims = dimensions(probe, src)
    if not dims or dims[0] * height != dims[1] * width:
        return None
    vf = cmd[cmd.index("-vf") + 1]
    start = vf.find(",crop=")
    end = vf.find(f",scale={width}:{height}:flags=lanczos,")
    if start < 0 or end <= start:
        return None
    # Keep trim and timestamp selection before scaling. Full-frame crop is a no-op.
    tail = vf[vf.index(",", end + 1):]
    return _cuda(cmd, vf[:start] + f",scale_cuda={width}:{height}:interp_algo=lanczos,hwdownload,format=nv12,format=yuv420p" + tail)


def overlay_command(cmd, count, limits):
    """Only batch contiguous full-canvas alpha layers. Keep ASS, masks and audio unchanged."""
    vram = limits.get("vram") or {}
    spare = int(vram.get("free_mb") or 0) - int(limits.get("vram_reserve_mb") or 0)
    if not 2 <= count <= 6 or spare < 2400 or limits.get("effective_mode") == "eco":
        return None
    if "-filter_complex" not in cmd or "h264_nvenc" not in cmd:
        return None
    result = cmd.copy()
    index = result.index("-filter_complex") + 1
    graph = result[index].split(";")
    for n in range(count):
        label = f"[ov{n}]"
        pair = next((i for i, f in enumerate(graph) if f.endswith(label)), None)
        if pair is None or pair + 1 >= len(graph):
            return None
        layer = graph[pair + 1]
        marker = label + "overlay=0:0:eof_action=pass:shortest=0"
        if marker not in layer or not layer.endswith(f"[vov{n}]"):
            return None
        graph[pair] = graph[pair][:-len(label)] + ",hwupload_cuda" + label
        if n == 0:
            base = layer.split(label)[0]
            graph[pair] = base + "format=yuv420p,hwupload_cuda[gpumain];" + graph[pair]
            layer = "[gpumain]" + layer[len(base):]
        if n == count - 1:
            layer = layer.replace(f"[vov{n}]", f",hwdownload,format=yuv420p[vov{n}]")
        graph[pair + 1] = layer.replace("overlay=0:0:", "overlay_cuda=0:0:")
    result[index] = ";".join(graph)
    return result
