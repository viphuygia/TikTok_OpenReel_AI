"""Optional per-install ChatGPT tunnel. No network or subprocess until enabled."""
import ctypes
from collections import deque
from . import mcp_review, mcp_access, tunnel_lifetime
from .mcp_tasks import Tasks, REMOTE
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import subprocess
import threading
import time
import zipfile

import requests
from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from mcp_server import managed
from mcp_server.security import AuditLogger, MCPSecurityConfig

ARCHIVE = "https://github.com/openai/tunnel-client/releases/download/v0.0.23/tunnel-client-v0.0.23-windows-amd64.zip"
SHA = "9a6916c05318ec1eca4caeb2b1706e6f888560476633784aa93b887519bc5e36"
EXE_SHA = "c1a06b0ee0f6f5c50eef66069d97a1936188420717f20f9461e39d5f127932a4"
FLAGS = {"assets": False, "projects": True, "history": True, "images": False, "plans": False,
         "control": False, "auto": False, "remote": False, "internet": False}


def recent_poll(metrics):
    # /readyz alone also returns 200 for a nonexistent tunnel.
    for line in metrics.splitlines():
        if line.startswith("commands_poll_last_successful_timestamp_seconds"):
            try:
                if 0 <= time.time() - float(line.rsplit(" ", 1)[-1]) < 95:
                    return True
            except ValueError:
                continue
    return False


def protect(data, decrypt=False):
    """Windows DPAPI, bound to the current Windows user."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.c_void_p)]
    buf = ctypes.create_string_buffer(data)
    src, dst = Blob(len(data), ctypes.addressof(buf)), Blob()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("Không truy cập được khóa Windows.")
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def local(request):
    return (request.client is not None and request.client.host in {"127.0.0.1", "::1"}
            and re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?", request.headers.get("host", ""))
            and not any(h in request.headers for h in ("cf-ray","forwarded","x-forwarded-host","x-forwarded-for")))


class Bridge(Tasks):
    def __init__(self, api, home):
        self.api, self.home = api, home
        self.lock = threading.RLock()
        self.config = home / "machine.json"
        self.key = home / "runtime.dpapi"
        self.exe = home / "tunnel-client.exe"
        audit_raw = os.environ.get("OPENREEL_MCP_AUDIT_LOG", "").strip()
        self.audit = AuditLogger(Path(audit_raw) if audit_raw else (api.PROJECT_ROOT / "logs" / "mcp_audit.jsonl"))
        self.proc = self.secret = self.rpc = None
        self.job = None
        self.auth_failed = False
        self.note = ""
        self.last_call = 0
        self.pending = {}
        self.grant = {}
        self.autonomous = False
        self.session_id = ""
        self.closed = threading.Event()
        self.network_lock = threading.Lock()
        self.sticker_lock = threading.Lock()
        self.named_proc = None
        self.recent = []
        self.submissions = {}
        self.port = 8000
        self.links = {}
        self.results = {}
        self.pending_previews = {}
        self.quick = mcp_review.QuickReview(self)
        self.tasks = {}
        self.attachment_attempts = deque(maxlen=10)
        self.last_list = 0
        try:
            self.ip = socket.gethostbyname(socket.gethostname())
        except OSError:
            self.ip = ""
        self.settings = {**FLAGS, "attachment_mode": "strict", "always_allow": False,
                         "user_stopped": False, "name": socket.gethostname()[:48], "tunnel": "",
                         "machine_id": "OR-" + secrets.token_hex(6).upper()}
        if self.config.exists():
            try:
                self.settings.update(json.loads(self.config.read_text("utf8")))
            except (OSError, ValueError, TypeError):
                self.settings.update(FLAGS)
                self.note = "Không đọc được cấu hình kết nối. Hãy thiết lập lại."

    def save(self, body):
        name = str(body.get("name") or "").strip()
        tunnel = str(body.get("tunnel") or "").strip()
        if not 1 <= len(name) <= 48 or (tunnel and not re.fullmatch(r"tunnel_[\w-]{5,120}", tunnel)):
            raise ValueError("Kiểm tra tên máy và Tunnel ID (tunnel_…).")
        flags = {k: body.get(k) is True for k in FLAGS}
        if not flags["projects"]:
            flags.update(images=False, plans=False)
        mode = body.get("attachment_mode", "strict")
        if mode not in ("strict", "flexible"):
            raise ValueError("Chế độ nguồn ảnh không hợp lệ.")
        if not (flags["assets"] and flags["control"]):
            mode = "strict"
        data = {**flags, "attachment_mode": mode, "name": name, "tunnel": tunnel,
                "always_allow": body.get("always_allow") is True,
                "user_stopped": self.settings["user_stopped"],
                "machine_id": self.settings["machine_id"]}
        key = str(body.get("key") or "").strip()
        if key and (not key.startswith("sk-") or not 16 <= len(key) <= 1024 or not key.isascii()):
            raise ValueError("Khóa runtime không hợp lệ.")
        self.home.mkdir(parents=True, exist_ok=True)
        if key:
            atomic(self.key, protect(key.encode()))
        atomic(self.config, json.dumps(data).encode())
        self.settings = data
        self.note = "Đã lưu trên máy này."

    def install(self):
        if platform.system() != "Windows" or platform.machine().lower() not in ("amd64","x86_64"):
            raise ValueError("Bộ cài hiện hỗ trợ Windows x64.")
        self.home.mkdir(parents=True, exist_ok=True)
        result = requests.get(ARCHIVE, timeout=40)
        result.raise_for_status()
        if hashlib.sha256(result.content).hexdigest() != SHA:
            raise ValueError("Sai mã kiểm tra bộ cài. Đã hủy.")
        with zipfile.ZipFile(io.BytesIO(result.content)) as archive:
            binary = archive.read("tunnel-client.exe")
        if hashlib.sha256(binary).hexdigest() != EXE_SHA:
            raise ValueError("Không xác minh được Tunnel Client.")
        atomic(self.exe, binary)
        self.note = "Đã cài Tunnel Client 0.0.23."

    def _remember_stop(self, stopped):
        if self.settings["user_stopped"] is stopped:
            return
        data = dict(self.settings, user_stopped=stopped)
        atomic(self.config, json.dumps(data).encode())
        self.settings = data

    def user_disconnect(self):
        with self.lock:
            try:
                self._remember_stop(True)
            finally:
                self.stop()

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        self.closed.set()
        self.submissions.clear()
        for task in self.tasks.values():
            task["cancel"].set()
        if self.session_id:
            self.record("stop", "revoked")
        self.autonomous = False
        self.session_id = ""
        self.secret = self.rpc = None
        self.last_list = 0
        self.pending.clear()
        self.grant = {}
        self.clear_links()
        self.results.clear()
        self.pending_previews.clear()
        with self.network_lock:
            self.quick.stop()
            if self.named_proc is not None:
                self.api.tunnel_service.stop_tunnel(expected=self.named_proc)
                self.named_proc = None
        self.last_call = 0
        self.auth_failed = False
        if self.job:
            self.job.close()
            self.job = None
        elif self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=3)
        self.proc = None
        self.note = "Đã ngắt kết nối."

    def _watch_client(self, proc, closed):
        while not closed.wait(.5):
            if proc.poll() is not None:
                with self.lock:
                    if self.proc is proc and self.closed is closed:
                        self.stop()
                        self.note = "Tunnel Client đã thoát. Đã thu hồi phiên MCP."
                return

    def connect(self, port=8000, *, autonomous=False):
        with self.lock:
            if self.running():
                return
            if not self.exe.exists() or hashlib.sha256(self.exe.read_bytes()).hexdigest() != EXE_SHA:
                raise ValueError("Hãy cài lại Tunnel Client.")
            if not self.settings["tunnel"] or not self.key.exists():
                raise ValueError("Cần lưu Tunnel ID và khóa runtime.")
            self.stop()
            self.note = ""
            env = {k: v for k,v in os.environ.items() if k.upper() in
                   {"SYSTEMROOT","PATH","USERPROFILE","TEMP","TMP","LOCALAPPDATA","APPDATA","WINDIR"}}
            secret = secrets.token_urlsafe(32)
            env.update(CONTROL_PLANE_API_KEY=protect(self.key.read_bytes(), True).decode(),
                       OPENREEL_BRIDGE=secret)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                self.health = sock.getsockname()[1]
            args = [str(self.exe), "run", "--control-plane.tunnel-id", self.settings["tunnel"],
                    "--health.listen-addr", f"127.0.0.1:{self.health}",
                    "--mcp.server-url", f"http://127.0.0.1:{port}/api/chatgpt/mcp",
                    "--mcp.extra-headers", tunnel_lifetime.HEADER]
            effective = self.settings.copy()
            policy = MCPSecurityConfig.from_env(self.api.PROJECT_ROOT)
            if policy.read_only:
                effective.update(plans=False, control=False, internet=False)
            if not policy.allow_cloud_media:
                effective["images"] = effective["assets"] = False
            if effective != self.settings:
                self.note = "Chính sách MCP trên máy đã giới hạn thêm quyền."
            def propose(action,args):
                with self.lock:
                    if self.secret != secret:
                        raise ValueError("Phiên kết nối đã thay đổi.")
                    return self.propose(action,args)
            self.port = port
            self.rpc = managed.dispatcher(self.api, effective, propose, self.audit, self)
            try:
                self.job = tunnel_lifetime.TunnelJob(self.settings["tunnel"])
                count = tunnel_lifetime.retire_orphans(self.exe, self.settings["tunnel"])
                if count:
                    self.note = f"Đã đóng {count} Tunnel Client cũ mất kết nối với app. " + self.note
                self.proc = subprocess.Popen(args, env=env, cwd=self.home, stdin=subprocess.DEVNULL,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             creationflags=subprocess.CREATE_NO_WINDOW)
                self.job.attach(self.proc)
                self.closed = threading.Event()
                self.session_id = secrets.token_hex(12)
                self.autonomous = autonomous is True or self.settings["always_allow"] is True
                self.recent.clear()
                self.record("start","connected",required=self.autonomous)
                self._remember_stop(False)
                self.secret = secret
                threading.Thread(target=self._watch_client,args=(self.proc,self.closed),daemon=True).start()
            except Exception as exc:
                # If assignment failed, closing the empty job cannot stop this client.
                if self.proc and self.proc.poll() is None:
                    self.proc.terminate()
                self.stop()
                if isinstance(exc, ValueError):
                    raise
                raise ValueError("Không khởi chạy được Tunnel Client có bảo vệ. Kiểm tra quyền Windows và psutil.") from exc

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def expire(self):
        self.pending = {k: v for k,v in self.pending.items() if v["expires"] > time.time()}

    def status(self, admin):
        with self.lock:
            self.expire()
            running = self.running()
            ready = False
            note = self.note
            if running:
                try:
                    with requests.Session() as s:
                        s.trust_env = False
                        metrics = s.get(f"http://127.0.0.1:{self.health}/metrics", timeout=.6, allow_redirects=False)
                        ready = metrics.status_code == 200 and recent_poll(metrics.text)
                        if not ready and "commands_poll_errors_total" in metrics.text:
                            note = "Chưa liên lạc được với OpenAI. Kiểm tra Tunnel ID, quyền Read + Use và kết nối HTTPS."
                except requests.RequestException:
                    pass
            if running and self.auth_failed:
                ready = False
                note = "⚠️ MCP từ chối xác thực (403). Kiểm tra Tunnel Client trùng và kết nối lại trên PC."
            if self.proc and not running:
                code = self.proc.returncode
                self.stop()
                note = f"Tunnel Client đã thoát (mã {code}). Kiểm tra khóa, Tunnel ID và quyền Use."
            rpc = self.rpc if running else None
            return {**self.settings, "admin": admin, "autonomous": self.autonomous and running,
                    "recent_actions": self.recent[-10:] if admin else [],
                    "live_links":sum(v["expires"]>time.time() for v in self.links.values()) if admin else 0,
                    "quick_review":self.quick.status()["status"] if admin else "",
                    "named_owned":bool(admin and self.named_proc and self.named_proc.poll() is None),
                    "policy": self.policy() if admin else {}, "last_list":self.last_list,
                    "tool_count":len(rpc.tool_names) if rpc else 0,
                    "manifest_hash":rpc.manifest_hash if rpc else "",
                    "effective":rpc.effective if rpc else {}, "access_configured":bool(mcp_access.policy()), "installed": self.exe.exists(),
                    "has_key": self.key.exists(), "running": running, "ready": ready,
                    "last_call": self.last_call, "note": note, "gpu": self.api.get_gpu_name(), "ip": self.ip,
                    "pending": [self.display(v) for v in self.pending.values()] if admin and running else [],
                    "tunnel": self.settings["tunnel"] if admin else ""}

    def dispatch(self, secret, payload):
        with self.lock:
            if not self.secret or not secrets.compare_digest(secret.encode(), self.secret.encode()) or not self.running():
                raise HTTPException(403)
            self.auth_failed = False
            if payload.get("method") == "tools/call":
                self.last_call = int(time.time())
            if payload.get("method") == "tools/list":
                self.last_list = int(time.time())
            rpc = self.rpc
        result = rpc.handle_message(payload)
        with self.lock:
            if self.rpc is not rpc:
                raise HTTPException(403)
        return result


def register(api, home=None):
    app = api.app
    app.add_middleware(mcp_access.AccessGuard)
    folder = hashlib.sha256(str(api.PROJECT_ROOT).lower().encode()).hexdigest()[:12]
    bridge = Bridge(api, home or Path(os.getenv("LOCALAPPDATA", Path.home())) / "OpenReel" / folder)

    app.state.chatgpt_bridge = bridge
    mcp_review.register(app,bridge)

    @app.on_event("startup")
    def auto_connect():
        if bridge.settings["auto"] is True and bridge.settings["user_stopped"] is False:
            try:
                bridge.connect()
            except ValueError as exc:
                bridge.note = str(exc)[:240]
            except Exception:
                bridge.note = "Không tự kết nối được. Kiểm tra bộ cài, khóa và Tunnel ID."

    @app.on_event("shutdown")
    def disconnect():
        with bridge.lock:
            bridge.stop()

    @app.get("/api/chatgpt/status")
    def status(request: Request, response: Response, badge: bool = False):
        response.headers["Cache-Control"] = "no-store"
        if not request.scope.get("access_verified") and request.headers.get("origin") not in (None, str(request.base_url).rstrip("/")):
            raise HTTPException(403)
        if badge:
            return {"autonomous":bool(bridge.autonomous and bridge.running())}
        data = bridge.status(bool(local(request)))
        if request.scope.get("access_verified") and data["remote"] and data["running"]:
            with bridge.lock:
                data["can_review"]=True
                data["pending"]=[bridge.display(v) for v in bridge.pending.values() if v["action"] in REMOTE]
        return data

    @app.post("/api/chatgpt/review")
    def review(request: Request, body: dict):
        cfg = mcp_access.policy()
        if not (cfg and request.scope.get("access_verified") and request.headers.get("origin")=="https://"+cfg[0]
                and body.get("action") in ("approve","deny")):
            raise HTTPException(403)
        try:
            bridge.decide(body.get("id"), body["action"]=="approve", remote=True)
        except ValueError:
            raise HTTPException(409,"Xác nhận không còn hợp lệ. Kiểm tra trên PC.")
        return {"ok":True}

    @app.post("/api/chatgpt/manage")
    def manage(request: Request, body: dict):
        if not local(request) or request.headers.get("origin") != "http://" + request.headers["host"]:
            raise HTTPException(403, "Chỉ quản lý trên PC tại http://127.0.0.1:8000.")
        with bridge.lock:
            op = body.get("action")
            try:
                if op in ("install", "save", "forget") and bridge.running():
                    raise ValueError("Ngắt kết nối trước khi thay đổi.")
                if op == "install":
                    bridge.install()
                elif op == "save":
                    bridge.save(body)
                elif op == "forget":
                    bridge.key.unlink(missing_ok=True)
                    bridge.save({**bridge.settings, "auto": False, "always_allow": False})
                    bridge.note = "Đã xóa khóa khỏi máy."
                elif op == "connect":
                    bridge.connect(request.url.port or 80, autonomous=body.get("autonomous") is True)
                elif op == "disconnect":
                    bridge.user_disconnect()
                elif op in ("grant","revoke"):
                    bridge.configure_policy(body)
                elif op in ("approve", "deny"):
                    bridge.decide(body.get("id"), op == "approve")
                else:
                    raise ValueError("Lệnh không hợp lệ.")
            except HTTPException:
                raise
            except requests.RequestException:
                raise HTTPException(502, "Không tải được bộ cài từ GitHub.")
            except ValueError as e:
                raise HTTPException(400, str(e)[:240])
            except Exception:
                raise HTTPException(500, "Chưa hoàn thành. Kiểm tra quyền Windows, khóa và trạng thái hàng đợi.")
            return bridge.status(True)

    @app.post("/api/chatgpt/mcp")
    async def rpc(request: Request):
        if not local(request) or request.headers.get("origin") or not bridge.secret:
            raise HTTPException(403)
        secret = request.headers.get("x-openreel-bridge", "")
        with bridge.lock:
            if not bridge.secret or not secrets.compare_digest(secret.encode(), bridge.secret.encode()):
                if secret and bridge.secret:
                    bridge.auth_failed = True
                raise HTTPException(403)
        if len(await request.body()) > 512000:
            raise HTTPException(413)
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            raise HTTPException(400, "Expected JSON-RPC.")
        if not isinstance(data, dict):
            raise HTTPException(400)
        result = await run_in_threadpool(bridge.dispatch, secret, data)
        if result is None:
            return Response(status_code=202)
        return result

    return bridge
