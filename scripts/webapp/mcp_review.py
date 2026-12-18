"""Ephemeral review capabilities. Quick Tunnel terminates at an isolated preview-only ASGI app."""
import os
import re
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from . import mcp_access, mcp_assets, tunnel_service


def email():
    value = os.getenv("OPENREEL_ACCESS_EMAIL","").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",value):
        raise ValueError("Đặt OPENREEL_ACCESS_EMAIL cho một người nhận OTP trên PC.")
    return value


class QuickReview:
    def __init__(self, bridge):
        self.bridge = bridge
        self.service = tunnel_service.TunnelService()
        self.lock = threading.Lock()
        self.server = None
        self.expires = 0

    def status(self):
        active = self.service.status=="ACTIVE" and self.expires>time.time()
        return dict(kind="quick_preview",status="ACTIVE" if active else "STOPPED",
                    url=self.service.public_url if active else None, expires=self.expires if active else None)

    def stop(self,expected=None):
        with self.lock:
            if expected and expected is not self.server:
                return self.status()
            self.service.stop_tunnel()
            if self.server:
                self.server.should_exit=True
                self.server=None
            self.expires=0
            return self.status()

    def start(self,minutes):
        import uvicorn
        mail = email()
        with self.lock:
            if self.status()["url"]:
                return self.status()
            if self.server:
                self.server.should_exit=True
            self.service.stop_tunnel()
            self.expires=0
            app = FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
            @app.api_route("/review/{key}",methods=["GET","HEAD"])
            def view(key:str,request:Request):
                if not self.status()["url"] or request.url.hostname!=urlsplit(self.service.public_url).hostname:
                    raise HTTPException(404)
                return self.bridge.serve(key,"quick")
            sock = socket.socket()
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app,access_log=False,log_config=None,proxy_headers=False))
            self.server=server
            threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True).start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.05)
                if not server.started:
                    raise ValueError("Không mở được cổng xem trước.")
                res = self.service.start_tunnel(port,review_email=mail,cancel=self.bridge.closed)
                if not res["success"] or not re.fullmatch(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com",res.get("publicUrl") or ""):
                    raise ValueError("Không xác minh được Quick Tunnel.")
                self.expires = time.time()+minutes*60
                timer=threading.Timer(minutes*60,self.stop,args=(server,))
                timer.daemon=True
                timer.start()
                return self.status()
            except Exception:
                server.should_exit=True
                self.service.stop_tunnel()
                raise


class SessionFile(FileResponse):
    """Retain Starlette's byte-range handling but never delegate the whole path."""
    def __init__(self,*args,valid,**kwargs):
        self.valid = valid
        super().__init__(*args,**kwargs)

    async def __call__(self,scope,receive,send):
        async def guarded(message):
            if not self.valid():
                # Abort a partial response, never mark a truncated download complete.
                from starlette.requests import ClientDisconnect
                raise ClientDisconnect()
            await send(message)
        if not self.valid():
            from fastapi.responses import Response
            return await Response(status_code=404)(scope,receive,send)
        await super().__call__({**scope,"extensions":{}},receive,guarded)


class Links:
    def clear_links(self):
        links,self.links = self.links,{}
        for row in links.values():
            if row["kind"]=="zip":
                try:
                    row["path"].unlink(missing_ok=True)
                except OSError:
                    pass  # existing cleanup timer retries after the reader closes

    def issue_link(self,pid,kind,path,minutes,scope="lan",deadline=None,*,session=None):
        with self.lock:
            if not self.running() or (session is not None and session is not self.closed):
                raise ValueError("Phiên đã đóng.")
            now=time.time()
            self.links = {k:v for k,v in self.links.items() if v["expires"]>now}
            self.results = {k:v for k,v in self.results.items() if v.get("expires",0)>now}
            if len(self.links)>=100:
                raise ValueError("Thu hồi liên kết cũ trước.")
            key = secrets.token_urlsafe(32)
            expires = min(now+minutes*60,deadline or float("inf"))
            if scope=="quick":
                st=self.quick.status()
                if kind!="preview" or not st["url"]:
                    raise ValueError("Chỉ chia sẻ preview qua Quick Tunnel đã bật.")
                urls=[st["url"]]
                expires=min(expires,st["expires"])
            elif scope=="named":
                st=mcp_access.status(self.api)
                if not st["configured"] or not st["url"] or st["url"]!="https://"+mcp_access.policy()[0]:
                    raise ValueError("Chưa bật Named Tunnel có Access.")
                urls=[st["url"]]
            elif scope=="lan":
                urls=list(dict.fromkeys([f"http://127.0.0.1:{self.port}",*tunnel_service.get_lan_addresses(self.port)[1]]))
            else:
                raise ValueError("Phạm vi không hợp lệ.")
            stat=path.stat()
            self.links[key]=dict(path=path,expires=expires,pid=pid,scope=scope,kind=kind,
                                 identity=(stat.st_size,stat.st_mtime_ns),hits=[])
            return dict(urls=[url+"/review/"+key for url in urls],expires=expires,scope=scope,kind=kind,
                        size=stat.st_size,reachability="unverified")

    def serve(self,key,scope):
        with self.lock:
            row=self.links.get(key)
            now=time.time()
            if not row or not self.running() or row["expires"]<=now or row["scope"]!=scope:
                raise HTTPException(404)
            path=row["path"]
            try:
                if row["kind"] == "sticker":
                    if mcp_assets.path_for(self.api,None,"sticker",path.name) != path:
                        raise HTTPException(404)
                else:
                    mcp_assets.project(row["pid"])
                stat=path.stat()
                if path.resolve()!=path or (stat.st_size,stat.st_mtime_ns)!=row["identity"]:
                    raise HTTPException(404)
            except (ValueError,PermissionError,OSError):
                raise HTTPException(404)
            row["hits"]=[t for t in row["hits"] if t>now-60]
            if len(row["hits"])>=180:
                raise HTTPException(429)
            row["hits"].append(now)
            self.audit.log(tool="review."+row["kind"],project_id=row["pid"],ok=True,duration_ms=0)
            if row["kind"]=="script":
                from fastapi.responses import PlainTextResponse
                from mcp_server.managed import clean
                import json
                script=json.loads(path.read_text("utf-8-sig"))
                lines=[]
                for chapter in script.get("chapters",[]):
                    lines.append(str(chapter.get("title","")))
                    for block in chapter.get("narration_blocks") or []:
                        lines.append(str(block.get("speaker",""))+" · "+str(block.get("text","")))
                return PlainTextResponse(clean("\n".join(lines)),headers={"Content-Disposition":"attachment; filename=script.txt",
                                                                         "Cache-Control":"private, no-store"})
            inline=row["kind"] in ("preview","video","raw","photo","thumbnail")
            session = self.closed
            def valid():
                return (not session.is_set() and self.running() and self.links.get(key) is row
                        and row["expires"]>time.time())
            return SessionFile(path, valid=valid, filename=path.name,content_disposition_type="inline" if inline else "attachment",
                    headers={"Cache-Control":"private, no-store","Referrer-Policy":"no-referrer",
                             "X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; media-src 'self'; img-src 'self'"})


def register(app,bridge):
    @app.api_route("/review/{key}",methods=["GET","HEAD"])
    def review_asset(key:str,request:Request):
        if request.scope.get("access_verified"):
            return bridge.serve(key,"named")
        if "cf-ray" in request.headers or "x-forwarded-for" in request.headers:
            raise HTTPException(404)
        return bridge.serve(key,"lan")
