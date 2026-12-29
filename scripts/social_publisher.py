"""Social Publisher foundation for YouTube Data API v3 & TikTok Content Posting API v2.

Uses only stdlib + httpx so zero extra heavyweight dependencies are required.
Never logs or returns OAuth secrets/tokens. All uploads default to safe private/inbox draft mode.
"""
from __future__ import annotations

import json
import mimetypes
import re
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]


YOUTUBE_SECRETS_REL = Path("config") / "youtube_client_secrets.json"
YOUTUBE_TOKEN_REL = Path("config") / "youtube_token.json"
TIKTOK_CREDS_REL = Path("config") / "tiktok_credentials.json"

YOUTUBE_UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
YOUTUBE_TOKEN_URL = "https://oauth2.googleapis.com/token"
TIKTOK_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_publish_status(base_dir: Path) -> dict[str, Any]:
    """Inspect local OAuth config files (without exposing secrets) and report readiness."""
    root = Path(base_dir)
    yt_secrets = root / YOUTUBE_SECRETS_REL
    yt_token = root / YOUTUBE_TOKEN_REL
    tt_creds = root / TIKTOK_CREDS_REL

    yt_secret_data = _read_json_safe(yt_secrets)
    yt_token_data = _read_json_safe(yt_token)
    tt_data = _read_json_safe(tt_creds)

    yt_has_secret = bool(
        yt_secrets.is_file() and (yt_secret_data.get("installed") or yt_secret_data.get("web"))
    )
    yt_has_token = bool(
        yt_token.is_file() and (yt_token_data.get("access_token") or yt_token_data.get("refresh_token"))
    )
    tt_has_token = bool(tt_creds.is_file() and tt_data.get("access_token"))

    return {
        "ok": True,
        "youtube": {
            "ready": bool(yt_has_secret and yt_has_token),
            "client_secrets_configured": yt_has_secret,
            "token_configured": yt_has_token,
            "expected_files": [str(YOUTUBE_SECRETS_REL), str(YOUTUBE_TOKEN_REL)],
            "default_privacy": "private",
            "daily_free_quota_note": "10,000 units/day (~6 uploads/day on default quota)",
            "setup_steps": [
                "1. Create a Google Cloud project & enable YouTube Data API v3.",
                "2. Create an OAuth 2.0 Desktop Client ID and save JSON to config/youtube_client_secrets.json.",
                "3. Run local OAuth consent flow (scope: youtube.upload) and save token JSON to config/youtube_token.json.",
            ],
        },
        "tiktok": {
            "ready": bool(tt_has_token),
            "credentials_configured": tt_has_token,
            "expected_files": [str(TIKTOK_CREDS_REL)],
            "default_privacy": "SELF_ONLY",
            "mode": "inbox_draft",
            "setup_steps": [
                "1. Register a TikTok Developer App with Content Posting API v2 (scope: video.upload).",
                "2. Authorize your creator account and save {'access_token': '...', 'open_id': '...'} to config/tiktok_credentials.json.",
                "3. Unaudited apps post to TikTok Inbox Drafts (finish caption/cover & tap Post inside the app).",
            ],
        },
    }


def _slug_hashtags(text: str, max_tags: int = 5) -> list[str]:
    base_tags = ["#Shorts", "#VlogVietNam", "#TikTokVN"]
    clean = re.sub(r"[^\w\sÀ-ỹ]", " ", str(text or ""), flags=re.UNICODE).lower()
    if any(k in clean for k in ("yep", "party", "opswat", "đồng nghiệp")):
        base_tags = ["#YEP", "#YearEndParty", "#POV", "#HaiHuoc", "#Shorts"]
    elif any(k in clean for k in ("trà vinh", "tra vinh", "thám tử", "detective")):
        base_tags = ["#TraVinh", "#VlogDuLich", "#POV", "#BiAn", "#Shorts"]
    return base_tags[:max_tags]


def build_publish_package(project_dir: Path, mp4_path: Path | None = None) -> dict[str, Any]:
    """Build YouTube Shorts & TikTok metadata package from project chapters/social_copy."""
    pdir = Path(project_dir)
    ws = pdir / "04_workspace"
    chapters = _read_json_safe(ws / "longform_chapters.json")
    social_copy = _read_json_safe(ws / "social_copy.json")

    raw_title = str(
        social_copy.get("title")
        or chapters.get("video_title")
        or pdir.name.replace("_", " ").title()
    ).strip()
    subtitle = str(chapters.get("video_subtitle") or "").strip()
    cta = str(chapters.get("outro_cta") or "").strip()
    hook = str(chapters.get("overview_hook") or "").strip()

    tags = social_copy.get("hashtags")
    if isinstance(tags, list) and tags:
        clean_tags = [str(t).strip() if str(t).strip().startswith("#") else f"#{str(t).strip()}" for t in tags if str(t).strip()][:8]
    else:
        clean_tags = _slug_hashtags(f"{pdir.name} {raw_title} {subtitle}")

    tag_str = " ".join(clean_tags)
    yt_title = raw_title
    if "#shorts" not in yt_title.lower() and len(yt_title) <= 91:
        yt_title = f"{yt_title} #Shorts"
    yt_title = yt_title[:100].strip()

    desc_parts = [p for p in (hook, subtitle, cta, tag_str) if p]
    yt_description = "\n\n".join(desc_parts)[:4900]

    tt_parts = [p for p in (raw_title, hook, tag_str) if p]
    tt_title = " · ".join(tt_parts[:2])
    if tag_str and tag_str not in tt_title:
        tt_title = f"{tt_title}\n{tag_str}"
    tt_title = tt_title[:150].strip()

    resolved_mp4 = ""
    if mp4_path is not None:
        resolved_mp4 = str(Path(mp4_path))
    else:
        out_dir = pdir / "05_output"
        if out_dir.is_dir():
            cands = sorted(out_dir.glob("VLOG_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
            if cands:
                resolved_mp4 = str(cands[0])

    return {
        "ok": True,
        "project_id": pdir.name,
        "mp4_path": resolved_mp4,
        "youtube": {
            "snippet": {
                "title": yt_title,
                "description": yt_description,
                "tags": [t.lstrip("#") for t in clean_tags],
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": "private",
                "selfDeclaredMadeForKids": False,
            },
        },
        "tiktok": {
            "title": tt_title,
            "privacy_level": "SELF_ONLY",
            "source": "FILE_UPLOAD",
            "mode": "inbox_draft",
        },
    }


def _refresh_youtube_token(base_dir: Path) -> str:
    root = Path(base_dir)
    secret_data = _read_json_safe(root / YOUTUBE_SECRETS_REL)
    client = secret_data.get("installed") or secret_data.get("web") or {}
    token_path = root / YOUTUBE_TOKEN_REL
    token_data = _read_json_safe(token_path)

    access_token = str(token_data.get("access_token") or "").strip()
    refresh_token = str(token_data.get("refresh_token") or "").strip()
    client_id = str(client.get("client_id") or "").strip()
    client_secret = str(client.get("client_secret") or "").strip()

    if refresh_token and client_id and client_secret and httpx is not None:
        resp = httpx.post(
            YOUTUBE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=20.0,
        )
        if resp.status_code == 200:
            payload = resp.json()
            new_tok = str(payload.get("access_token") or "").strip()
            if new_tok:
                token_data["access_token"] = new_tok
                token_path.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
                return new_tok
    if access_token:
        return access_token
    raise RuntimeError(
        "Chưa cấu hình OAuth YouTube (cần config/youtube_client_secrets.json và config/youtube_token.json)."
    )


def upload_youtube_resumable(
    base_dir: Path,
    mp4_path: Path,
    metadata: dict[str, Any],
    *,
    privacy_status: str = "private",
    timeout_sec: float = 300.0,
) -> dict[str, Any]:
    """Upload a video via YouTube Data API v3 resumable endpoint (defaults to private)."""
    if httpx is None:
        raise RuntimeError("Thiếu thư viện httpx để upload YouTube.")
    video = Path(mp4_path)
    if not video.is_file():
        raise FileNotFoundError(f"Không tìm thấy video: {video}")
    status = get_publish_status(base_dir)
    if not status["youtube"]["ready"]:
        raise RuntimeError(
            "YouTube OAuth chưa sẵn sàng. Hãy đặt config/youtube_client_secrets.json và config/youtube_token.json."
        )
    token = _refresh_youtube_token(base_dir)
    snippet = dict(metadata.get("snippet") or {})
    snippet["title"] = str(snippet.get("title") or video.stem)[:100]
    body = {
        "snippet": snippet,
        "status": {
            "privacyStatus": privacy_status if privacy_status in ("private", "unlisted", "public") else "private",
            "selfDeclaredMadeForKids": False,
        },
    }
    file_size = video.stat().st_size
    content_type = mimetypes.guess_type(str(video))[0] or "video/mp4"
    init_headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(file_size),
        "X-Upload-Content-Type": content_type,
    }
    with httpx.Client(timeout=timeout_sec) as client:
        init_res = client.post(YOUTUBE_UPLOAD_URL, headers=init_headers, json=body)
        if init_res.status_code not in (200, 201):
            raise RuntimeError(f"YouTube init upload lỗi ({init_res.status_code}): {init_res.text[:240]}")
        upload_url = init_res.headers.get("Location") or ""
        if not upload_url:
            raise RuntimeError("YouTube không trả về Location header cho phiên resumable upload.")
        with video.open("rb") as fh:
            put_res = client.put(
                upload_url,
                headers={"Content-Length": str(file_size), "Content-Type": content_type},
                content=fh,
            )
        if put_res.status_code not in (200, 201):
            raise RuntimeError(f"YouTube upload dữ liệu lỗi ({put_res.status_code}): {put_res.text[:240]}")
        res_json = put_res.json() if put_res.content else {}
    return {
        "ok": True,
        "platform": "youtube",
        "video_id": str(res_json.get("id") or ""),
        "privacy_status": body["status"]["privacyStatus"],
    }


def upload_tiktok_inbox(
    base_dir: Path,
    mp4_path: Path,
    *,
    chunk_size: int = 10 * 1024 * 1024,
    timeout_sec: float = 300.0,
) -> dict[str, Any]:
    """Upload a video to TikTok Creator Inbox Drafts via Content Posting API v2."""
    if httpx is None:
        raise RuntimeError("Thiếu thư viện httpx để upload TikTok.")
    video = Path(mp4_path)
    if not video.is_file():
        raise FileNotFoundError(f"Không tìm thấy video: {video}")
    creds = _read_json_safe(Path(base_dir) / TIKTOK_CREDS_REL)
    token = str(creds.get("access_token") or "").strip()
    if not token:
        raise RuntimeError(
            "TikTok API chưa sẵn sàng. Hãy đặt access_token hợp lệ vào config/tiktok_credentials.json."
        )
    file_size = video.stat().st_size
    eff_chunk = min(max(5 * 1024 * 1024, int(chunk_size)), file_size) if file_size >= 5 * 1024 * 1024 else file_size
    total_chunks = max(1, (file_size + eff_chunk - 1) // eff_chunk)
    init_payload = {
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": file_size,
            "chunk_size": eff_chunk,
            "total_chunk_count": total_chunks,
        }
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=UTF-8",
    }
    with httpx.Client(timeout=timeout_sec) as client:
        init_res = client.post(TIKTOK_INIT_URL, headers=headers, json=init_payload)
        if init_res.status_code != 200:
            raise RuntimeError(f"TikTok init upload lỗi ({init_res.status_code}): {init_res.text[:240]}")
        data = (init_res.json() or {}).get("data") or {}
        upload_url = str(data.get("upload_url") or "")
        publish_id = str(data.get("publish_id") or "")
        if not upload_url:
            raise RuntimeError("TikTok không trả về upload_url.")
        with video.open("rb") as fh:
            for idx in range(total_chunks):
                start = idx * eff_chunk
                chunk = fh.read(eff_chunk)
                end = start + len(chunk) - 1
                put_res = client.put(
                    upload_url,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {start}-{end}/{file_size}",
                    },
                    content=chunk,
                )
                if put_res.status_code not in (200, 201, 206):
                    raise RuntimeError(f"TikTok upload chunk {idx + 1}/{total_chunks} lỗi ({put_res.status_code})")
    return {
        "ok": True,
        "platform": "tiktok",
        "publish_id": publish_id,
        "mode": "inbox_draft",
    }
