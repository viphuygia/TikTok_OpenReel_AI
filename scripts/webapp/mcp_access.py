"""Opt-in named Cloudflare Access host. Never use Quick Tunnel for MCP actions."""
import base64
from functools import lru_cache
import json
import os
import re
import threading
import time

import requests


def policy():
    host = os.getenv("CLOUDFLARE_PUBLIC_HOSTNAME","").strip().lower().removeprefix("https://").rstrip("/")
    team = os.getenv("OPENREEL_ACCESS_TEAM","").strip().lower()
    aud = os.getenv("OPENREEL_ACCESS_AUD","").strip()
    email = os.getenv("OPENREEL_ACCESS_EMAIL","").strip().lower()
    if not (re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+",host) and re.fullmatch("[a-z0-9-]+",team)
            and os.getenv("CLOUDFLARE_TUNNEL_TOKEN","").strip() and aud and email):
        return None
    return host, "https://" + team + ".cloudflareaccess.com", aud, email


def decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text)%4))


@lru_cache(maxsize=4)
def signing_keys(issuer, bucket):
    response = requests.get(issuer + "/cdn-cgi/access/certs",timeout=4,allow_redirects=False)
    response.raise_for_status()
    return response.json()["keys"]


def authorized(request):
    cfg = policy()
    if not cfg or request.url.hostname != cfg[0]:
        return False
    _,issuer,aud,email = cfg
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa, padding
        from cryptography.hazmat.primitives import hashes
        token = request.headers["cf-access-jwt-assertion"]
        head,body,sig = token.split(".")
        h = json.loads(decode(head))
        if h["alg"] != "RS256":
            return False
        now = time.time()
        jwk = next(k for k in signing_keys(issuer,int(now//600)) if k["kid"]==h["kid"] and k["kty"]=="RSA")
        pub = rsa.RSAPublicNumbers(*(int.from_bytes(decode(jwk[k]),"big") for k in ("e","n"))).public_key()
        pub.verify(decode(sig), (head+"."+body).encode(),padding.PKCS1v15(),hashes.SHA256())
        claims = json.loads(decode(body))
        return (claims["iss"]==issuer and isinstance(claims["aud"],list) and aud in claims["aud"]
                and claims["email"].lower()==email and claims.get("nbf",0)<=now<claims["exp"])
    except Exception:
        return False


class AccessGuard:
    def __init__(self,app):
        self.app = app

    async def __call__(self,scope,receive,send):
        if scope["type"] in {"http","websocket"}:
            from starlette.requests import HTTPConnection
            from starlette.responses import PlainTextResponse
            from starlette.concurrency import run_in_threadpool
            req = HTTPConnection(scope)
            path = scope["path"].lower().rstrip("/")
            host = req.url.hostname
            configured = policy()
            external = "cf-ray" in req.headers or (configured and host==configured[0])
            if external:
                denied = (path.startswith(("/api/chatgpt/manage","/api/chatgpt/mcp","/api/system/tunnel","/api/system/smb-share"))
                          or (configured and path.startswith(("/api/settings-transfer", "/api/system/update",
                              "/api/system/open-explorer", "/api/system/smb-share", "/api/system/create-dir",
                              "/api/system/browse-dirs")))
                          or (configured and not await run_in_threadpool(authorized,req)))
                if denied:
                    if scope["type"]=="websocket":
                        return await send({"type":"websocket.close","code":1008})
                    return await PlainTextResponse("Forbidden",403)(scope,receive,send)
                scope["access_verified"] = bool(configured)
        return await self.app(scope,receive,send)


def status(api):
    t = api.tunnel_service.get_status()["tunnel"]
    url = t["publicUrl"] if t["status"]=="ACTIVE" and t["pid"] else None
    return dict(status=t["status"], kind=t["tunnelType"], configured=bool(policy()),
                url=url if url and url.startswith("https://") else None, started_at=t["startedAt"])


def change(api,enable,minutes=60,*,bridge=None,session=None):
    service = api.tunnel_service
    with service.lifecycle:
        if session and session.is_set():
            raise ValueError("Phiên đã đóng.")
        return _change(api, enable, minutes, bridge, session)


def _change(api, enable, minutes, bridge, session):
    cfg = policy()
    if not cfg:
        raise ValueError("Cần Named Tunnel và xác thực Cloudflare Access trên PC.")
    service = api.tunnel_service
    if not enable:
        service.stop_tunnel()
        if bridge:
            bridge.named_proc = None
    elif status(api)["status"] != "ACTIVE":
        if service._proc and service._proc.poll() is None:
            raise ValueError("Tunnel khác đang khởi động.")
        result = service.start_tunnel(cancel=session)
        if not result["success"] or result["publicUrl"] != "https://" + cfg[0]:
            service.stop_tunnel()
            raise ValueError("Chưa xác minh được URL Cloudflare.")
        proc = service._proc
        if bridge:
            bridge.named_proc = proc
        if session and session.is_set():
            service.stop_tunnel(expected=proc)
            raise ValueError("Phiên đã đóng.")
        timer = threading.Timer(minutes*60,lambda: service.stop_tunnel(expected=proc) if proc else None)
        timer.daemon=True
        timer.start()
    return status(api)
