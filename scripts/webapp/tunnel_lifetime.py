"""Own a single OpenReel tunnel client per Tunnel ID on Windows."""
import ctypes
from ctypes import wintypes as wt
import hashlib
from pathlib import Path
import re

DUPLICATE = "Tunnel này đang chạy ở một phiên khác. Ngắt kết nối ở phiên đó trước."
HEADER = "X-OpenReel-Bridge: env:OPENREEL_BRIDGE"


class _Limits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", wt.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
        ("active", wt.DWORD), ("affinity", ctypes.c_size_t),
        ("priority", wt.DWORD), ("scheduling", wt.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _Limits), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class TunnelJob:
    """Non-inheritable handle. Windows closes it even when Python cannot run shutdown."""
    def __init__(self, tunnel):
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [wt.LPVOID, wt.LPCWSTR]
        kernel.CreateJobObjectW.restype = wt.HANDLE
        kernel.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
        kernel.CloseHandle.argtypes = [wt.HANDLE]
        name = "Global\\OpenReel-MCP-" + hashlib.sha256(tunnel.encode()).hexdigest()
        ctypes.set_last_error(0)
        self.handle = kernel.CreateJobObjectW(None, name)
        error = ctypes.get_last_error()
        if not self.handle:
            raise ctypes.WinError(error)
        if error == 183:  # ERROR_ALREADY_EXISTS
            self.close()
            raise ValueError(DUPLICATE)
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(error)

    def attach(self, proc):
        if not self.kernel.AssignProcessToJobObject(self.handle, int(proc._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def is_bridge(args, tunnel):
    return (len(args) == 10 and args[1:4] == ["run", "--control-plane.tunnel-id", tunnel]
            and args[4] == "--health.listen-addr" and re.fullmatch(r"127\.0\.0\.1:\d+", args[5])
            and args[6] == "--mcp.server-url"
            and re.fullmatch(r"http://127\.0\.0\.1:\d+/api/chatgpt/mcp", args[7])
            and args[8:] == ["--mcp.extra-headers", HEADER])


def retire_orphans(exe, tunnel):
    """Migrate older versions. Never stop a live owner's client or a different install."""
    import psutil
    retired = 0
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() != "tunnel-client.exe":
            continue
        try:
            if not is_bridge(p.cmdline(), tunnel):
                continue
            if Path(p.exe()) != exe or p.parent() is not None:
                raise ValueError(DUPLICATE)
            # psutil checks creation time before terminating, including PID reuse.
            p.terminate()
            p.wait(timeout=3)
            retired += 1
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.TimeoutExpired) as exc:
            raise ValueError("Không xác minh hoặc đóng được Tunnel Client cũ. Kiểm tra trên PC.") from exc
    return retired
