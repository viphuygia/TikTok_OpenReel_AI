"""Optional per-install ChatGPT tunnel. No network or subprocess until enabled."""
import ctypes
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import sqlite3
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
FLAGS = {"projects": True, "history": True, "images": False, "plans": False,
         "control": False, "auto": False}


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


class Bridge:
    def __init__(self, api, home):
        self.api, self.home = api, home
        self.lock = threading.RLock()
        self.config = home / "machine.json"
        self.key = home / "runtime.dpapi"
        self.exe = home / "tunnel-client.exe"
        self.audit = AuditLogger(api.PROJECT_ROOT / "logs" / "mcp_audit.jsonl")
        self.proc = self.secret = self.rpc = None
        self.note = ""
        self.last_call = 0
        self.pending = {}
        try:
            self.ip = socket.gethostbyname(socket.gethostname())
        except OSError:
            self.ip = ""
        self.settings = {**FLAGS, "name": socket.gethostname()[:48], "tunnel": "",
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
        data = {**flags, "name": name, "tunnel": tunnel, "machine_id": self.settings["machine_id"]}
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

    def stop(self):
        self.secret = self.rpc = None
        self.pending.clear()
        self.last_call = 0
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.note = "Đã ngắt kết nối."

    def connect(self, port=8000):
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
                    "--mcp.extra-headers", "X-OpenReel-Bridge: env:OPENREEL_BRIDGE"]
            effective = self.settings.copy()
            policy = MCPSecurityConfig.from_env(self.api.PROJECT_ROOT)
            if policy.read_only:
                effective.update(plans=False, control=False)
            if not policy.allow_cloud_media:
                effective["images"] = False
            if effective != self.settings:
                self.note = "Chính sách MCP trên máy đã giới hạn thêm quyền."
            self.rpc = managed.dispatcher(self.api, effective, self.propose, self.audit)
            self.proc = subprocess.Popen(args, env=env, cwd=self.home, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.secret = secret

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def expire(self):
        self.pending = {k: v for k,v in self.pending.items() if v["expires"] > time.time()}

    def status(self, admin):
        with self.lock:
            self.expire()
            running = self.running()
            ready = False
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
            note = self.note
            if self.proc and not running:
                note = f"Tunnel Client đã thoát (mã {self.proc.returncode}). Kiểm tra khóa, Tunnel ID và quyền Use."
            return {**self.settings, "admin": admin, "installed": self.exe.exists(),
                    "has_key": self.key.exists(), "running": running, "ready": ready,
                    "last_call": self.last_call, "note": note, "gpu": self.api.get_gpu_name(), "ip": self.ip,
                    "pending": list(self.pending.values()) if admin and running else [],
                    "tunnel": self.settings["tunnel"] if admin else ""}

    def propose(self, action, args):
        with self.lock:
            self.expire()
            if not self.running():
                raise ValueError("Đã ngắt kết nối.")
            digest = hashlib.sha256(args["idempotency_key"].encode()).hexdigest()
            with closing(sqlite3.connect(self.home / "actions.db")) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, status TEXT)")
                old = db.execute("SELECT status FROM actions WHERE id=?", (digest,)).fetchone()
            if old:
                return {"status": old[0], "replayed": True}
            if digest in self.pending:
                item = self.pending[digest]
                if item["args"] != args or item["action"] != action:
                    raise ValueError("Mã yêu cầu đã dùng cho thao tác khác.")
            else:
                if len(self.pending) >= 10:
                    raise ValueError("Đã có 10 yêu cầu chờ xác nhận.")
                project = managed.validate_action(self.api, action, args)
                self.pending[digest] = {"action": action, "label": managed.ACTIONS[action], "args": args,
                                        "project": project or args.get("project_id"),
                                        "id": secrets.token_hex(16), "expires": time.time()+300}
            return {"status": "pending_approval", "message": "Chưa thực thi. Duyệt trên PC trong 5 phút tại 🔌 ChatGPT."}

    def decide(self, uid, approve):
        self.expire()
        match = next(((d,v) for d,v in self.pending.items() if v["id"] == uid), None)
        if not match or not self.running():
            raise ValueError("Yêu cầu hết hạn hoặc đã xử lý.")
        digest, item = match
        with closing(sqlite3.connect(self.home / "actions.db")) as db, db:
            db.execute("INSERT INTO actions VALUES (?,?)", (digest, "processing" if approve else "denied"))
        del self.pending[digest]
        status = "denied"
        try:
            if approve:
                status = "failed_check_queue"
                managed.execute(self.api, item["action"], item["args"])
                status = "accepted"
            self.note = "Đã gửi lệnh tới app." if approve else "Đã từ chối."
        finally:
            self.audit.log(tool=status+"."+item["action"], project_id=item["args"].get("project_id"), ok=status=="accepted", duration_ms=0)
            with closing(sqlite3.connect(self.home / "actions.db")) as db, db:
                db.execute("UPDATE actions SET status=? WHERE id=?", (status, digest))

    def dispatch(self, secret, payload):
        with self.lock:
            if not self.secret or not secrets.compare_digest(secret.encode(), self.secret.encode()) or not self.running():
                raise HTTPException(403)
            if payload.get("method") == "tools/call":
                self.last_call = int(time.time())
            return self.rpc.handle_message(payload)


def register(api, home=None):
    app = api.app
    folder = hashlib.sha256(str(api.PROJECT_ROOT).lower().encode()).hexdigest()[:12]
    bridge = Bridge(api, home or Path(os.getenv("LOCALAPPDATA", Path.home())) / "OpenReel" / folder)

    @app.on_event("startup")
    def auto_connect():
        if bridge.settings["auto"]:
            try:
                bridge.connect()
            except Exception:
                bridge.note = "Không tự kết nối được. Kiểm tra bộ cài, khóa và Tunnel ID."

    @app.on_event("shutdown")
    def disconnect():
        with bridge.lock:
            bridge.stop()

    @app.get("/api/chatgpt/status")
    def status(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if request.headers.get("origin") not in (None, str(request.base_url).rstrip("/")):
            raise HTTPException(403)
        return bridge.status(bool(local(request)))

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
                    bridge.save({**bridge.settings, "auto": False})
                    bridge.note = "Đã xóa khóa khỏi máy."
                elif op == "connect":
                    bridge.connect(request.url.port or 80)
                elif op == "disconnect":
                    bridge.stop()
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
        if not secrets.compare_digest(secret.encode(), bridge.secret.encode()):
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
