"""Per-install CUDA overlay. Never uninstall or upgrade packages in the live venv."""
import hashlib
import importlib.metadata as md
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
INDEX = "https://download.pytorch.org/whl/cu128"
READY = threading.Event()
READY.set()
LOCK = threading.Lock()
STATE = {"phase": "idle", "message": "Chưa kiểm tra CUDA"}
DEVICES = {}
LAYERS = {}


def child_env():
    env = os.environ.copy()
    if LAYERS:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (*LAYERS.values(), env.get("PYTHONPATH"))))
    return env


def status():
    return {**STATE, "devices": DEVICES.copy()}


def report(component, device):
    DEVICES[component] = str(device)


def _state(phase, message):
    STATE.update(phase=phase, message=message)


def torch_lib():
    READY.wait()
    spec = importlib.util.find_spec("torch")
    return Path(spec.origin).parent / "lib" if spec and spec.origin else ROOT / "03_voice_clone/venv/Lib/site-packages/torch/lib"


def _probe(kind):
    import torch
    if not torch.cuda.is_available() or (torch.ones(3, device="cuda") @ torch.ones(3, device="cuda")).item() != 3:
        raise RuntimeError("CUDA")
    if kind == "voice":
        import numpy as np
        import voice_engine as ve
        model = ve.get_cached_f5_model()
        ref = ve.find_ref_audio(None)
        text_file = next((p for p in (ref.with_suffix(".txt"), ve.DEFAULT_REF_TEXT_FILE,
                          ve.FALLBACK_REF_TEXT_FILE) if p.is_file()), None)
        transcript = text_file.read_text(encoding="utf-8-sig").strip() if text_file else ""
        if not transcript or not str(model.device).startswith("cuda"):
            raise RuntimeError("F5")
        import contextlib
        with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink):
            audio, sr, _ = model.infer(ref_file=str(ref), ref_text=transcript,
                gen_text="Hôm nay trời đẹp, cả nhà mình cùng đi dạo nhé.", nfe_step=16, seed=42)
        if len(audio) < sr / 10 or not np.isfinite(audio).all() or not np.any(audio):
            raise RuntimeError("audio")
    elif kind == "plate":
        import numpy as np
        import onnxruntime as ort
        from face_privacy import FACE_MODEL_DIR, PLATE_MODEL_NAME
        session = ort.InferenceSession(str(FACE_MODEL_DIR / PLATE_MODEL_NAME), providers=["CUDAExecutionProvider"])
        if "CUDAExecutionProvider" not in session.get_providers():
            raise RuntimeError("ORT")
        x = session.get_inputs()[0]
        session.run(None, {x.name: np.zeros([d if isinstance(d, int) else n for d, n in zip(x.shape, (1,3,640,640))], np.float32)})


def _run(args, log, timeout=180):
    with log.open("ab") as out:
        try:
            return subprocess.run([sys.executable, "-X", "utf8", *args], cwd=ROOT,
                stdout=out, stderr=out, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={**child_env(), "PYTHONIOENCODING":"utf-8", "PYTHONDONTWRITEBYTECODE":"1"}).returncode == 0
        except (OSError, subprocess.TimeoutExpired) as exc:
            out.write(str(exc).encode())
            return False


def _prepare(home, kind, packages, index):
    log = home / (kind + ".log")
    if log.exists() and log.stat().st_size > 2_000_000:
        log.write_bytes(b"")
    pointer = home / (kind + ".json")
    try:
        saved = json.loads(pointer.read_text())
    except (OSError, ValueError):
        saved = {}
    def test(folder, level):
        return _run([str(Path(__file__).resolve()), level, str(folder or "")], log)
    if not isinstance(saved, dict):
        saved = {}
    name = saved.get("folder", "")
    if not isinstance(name, str) or len(name) != 32 or any(c not in "0123456789abcdef" for c in name):
        name = ""
    candidate = home / name if name and Path(name).name == name and (home / name).is_dir() else None
    verified = saved.get("verified") and bool(name) == bool(candidate)
    if not test(candidate, "compute" if verified and kind == "voice" else kind):
        if kind == "voice" and not verified and test(candidate, "compute"):
            return "CUDA hoạt động nhưng F5 chưa tạo được giọng. Kiểm tra model và giọng mẫu"
        if candidate and test(None, kind):
            candidate = None
        else:
            if not (3, 10) <= sys.version_info[:2] <= (3, 14):
                return "Phiên bản Python chưa được hỗ trợ"
            if shutil.disk_usage(home).free < (7 if kind == "voice" else 1) * 1024**3:
                return "Ổ đĩa không đủ chỗ để chuẩn bị CUDA"
            if kind == "voice":
                _state("install", "Đang tải PyTorch CUDA riêng cho app · có thể mất vài phút")
            folder = home / uuid.uuid4().hex
            if not _run(["-m","pip","--isolated","install","--disable-pip-version-check","--no-input",
                         "--no-cache-dir","--only-binary=:all:","--no-deps","--target",str(folder),
                         "--index-url",index,*packages], log, 2700 if kind == "voice" else 300):
                shutil.rmtree(folder, ignore_errors=True)
                return "Không tải được thư viện CUDA. Kiểm tra mạng và phiên bản Python"
            if kind == "voice":
                _state("test", "Đang thử tạo giọng F5 trên GPU")
            if not test(folder, kind):
                shutil.rmtree(folder, ignore_errors=True)
                return "Thử nghiệm GPU thất bại. Kiểm tra driver, model và giọng mẫu"
            candidate = folder
    # Persist only a tested layer. If the old module is already loaded it stays
    # active for this process and the next boot can reuse the verified download.
    tmp = pointer.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps({"verified": True, "folder": candidate.name if candidate else ""}))
    tmp.replace(pointer)
    if candidate:
        module = "torch" if kind == "voice" else "onnxruntime"
        if module in sys.modules and not Path(sys.modules[module].__file__).is_relative_to(candidate):
            return "Thư viện cũ đang được dùng. Khởi động lại app để nhận GPU"
        sys.path.insert(0, str(candidate))
        LAYERS[kind] = str(candidate)
    return ""


def _worker():
    try:
        if os.name != "nt" or not shutil.which("nvidia-smi"):
            _state("cpu", "Không tìm thấy nvidia-smi · giữ môi trường hiện tại")
            return
        gpu = subprocess.check_output(["nvidia-smi","--query-gpu=driver_version,compute_cap","--format=csv,noheader"],
            timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()
        if not gpu:
            raise RuntimeError("GPU")
        if int(gpu.split(".")[0]) < 528:
            _state("failed", "Driver NVIDIA quá cũ cho CUDA 12 · giữ môi trường hiện tại")
            return
        identity = [str(ROOT), sys.executable, sys.version_info[:2], md.version("torch"), "cu128-v1"]
        home = Path(os.environ["LOCALAPPDATA"]) / "OpenReel" / "gpu" / hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16]
        home.mkdir(parents=True, exist_ok=True)
        packages = ["torch==2.11.0+cu128","torchaudio==2.11.0+cu128"]
        if importlib.util.find_spec("torchvision"):
            packages.append("torchvision==0.26.0+cu128")
        reason = _prepare(home, "voice", packages, INDEX)
        if reason:
            _state("failed", reason + " · giữ môi trường cũ")
            return
        _state("ready", "F5 đã kiểm tra CUDA")
        from face_privacy import FACE_MODEL_DIR, PLATE_MODEL_NAME
        if (FACE_MODEL_DIR / PLATE_MODEL_NAME).is_file() and "onnxruntime" not in sys.modules:
            _state("plate", "F5 đã kiểm tra CUDA · đang chuẩn bị nhận diện biển số")
            reason = _prepare(home, "plate", ["onnxruntime-gpu==1.24.4"], "https://pypi.org/simple")
            if reason:
                report("Biển số", "CPU · " + reason)
            _state("ready", "F5 đã kiểm tra CUDA")
    except Exception as exc:
        if STATE["phase"] == "plate":
            report("Biển số", "Chưa xác minh CUDA")
            _state("ready", "F5 đã kiểm tra CUDA")
        elif STATE["phase"] != "ready":
            _state("failed", "Chưa xác minh GPU · giữ môi trường cũ (" + type(exc).__name__ + ")")
    finally:
        READY.set()
        LOCK.release()


def start():
    if not LOCK.acquire(False):
        return False
    READY.clear()
    DEVICES.pop("F5", None)
    _state("test", "Đang kiểm tra CUDA và F5")
    threading.Thread(target=_worker, daemon=True, name="gpu-setup").start()
    return True


if __name__ == "__main__":
    if sys.argv[2]:
        sys.path.insert(0, sys.argv[2])
    _probe(sys.argv[1])
