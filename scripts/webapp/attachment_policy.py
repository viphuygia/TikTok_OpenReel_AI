"""Only for ChatGPT file parameters. Never use this policy for arbitrary imports."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .mcp_errors import TaskError


def _load_sources():
    try:
        policy = json.loads(Path(__file__).with_name("attachment_sources.json").read_text("utf8"))
        if (policy["version"] == 1
                and all(isinstance(policy[k],list) for k in ("trusted_domains","azure_blob_accounts"))
                and all(isinstance(d,str) and "." in d and all(_LABEL.fullmatch(s) for s in d.split("."))
                        for d in policy["trusted_domains"])
                and all(isinstance(a,str) and re.fullmatch("[a-z0-9]{3,24}",a)
                        for a in policy["azure_blob_accounts"])):
            return policy
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None


_AZURE = ".blob.core.windows.net"
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


_SOURCES = _load_sources()


def _check_blob(host, *, dynamic=False):
    # Validate only the scope we can inspect. Azure verifies the signature itself.
    invalid = TaskError("ATTACHMENT_INVALID_SCOPE", "Cần liên kết đọc một tệp Azure Blob.",
                        "Đính kèm lại ảnh từ ChatGPT.")
    if not re.fullmatch(r"/[^/]+/.+", host.path):
        raise invalid
    try:
        query = parse_qs(host.query, keep_blank_values=True, max_num_fields=64)
        # SAS is a storage access grant, not proof of OpenAI ownership.
        if dynamic and not {"sig", "sp", "sr", "se"}.issubset(query):
            raise invalid
        if any(k.lower() in {"comp","restype","ss","srt"} for k in query):
            raise invalid
        if not any(k in query for k in ("sig","sp","sr","se","sv")):
            return
        if (len(query.get("sig", [])) != 1 or not query["sig"][0]
                or query.get("sp", ["r"]) != ["r"]
                or query.get("sr", ["b"]) not in (["b"], ["bs"], ["bv"])):
            raise invalid
        if "se" in query:
            expiry, = query["se"]
            until = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            if until.tzinfo is None:
                raise invalid
            if until <= datetime.now(timezone.utc):
                raise TaskError("ATTACHMENT_SIGNATURE_EXPIRED","Liên kết Azure đã hết hạn.",
                                "Đính kèm lại ảnh để nhận liên kết mới.")
    except TaskError:
        raise
    except ValueError:
        raise invalid from None


def attachment_host(url, diagnostics, *, flexible=False):
    if not _SOURCES:
        raise TaskError("ATTACHMENT_POLICY_INVALID","Thiếu hoặc lỗi cấu hình nguồn ảnh. Kiểm tra bản cài.")
    diagnostics.update(policy_version=_SOURCES["version"], source_allowed=False, provider="unknown",
                       dynamic=False, attachment_mode="flexible" if flexible else "strict")
    diagnostics.pop("host", None)
    try:
        host = urlsplit(url)
    except ValueError:
        host = None
    if (not host or host.scheme != "https" or not host.hostname or "#" in url or len(url)>8192
            or host.path.startswith("//")
            or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::443)?",host.netloc)
            or len(host.hostname)>253 or any(not _LABEL.fullmatch(s) for s in host.hostname.split("."))
            or "\\" in url or any(ord(c)<=32 or ord(c)==127 for c in url)):
        raise TaskError("ATTACHMENT_INVALID","URL ảnh không hợp lệ.","Đính kèm lại ảnh từ ChatGPT.")
    name = host.hostname
    if ("." not in name or not re.search(r"[a-z]", name.rsplit(".",1)[1])
            or name.endswith((".local", ".localhost", ".localdomain", ".internal", ".lan", ".home.arpa"))
            or re.fullmatch(r"(?:0x[\da-f]+|\d+)(?:\.(?:0x[\da-f]+|\d+))*", name)):
        raise TaskError("ATTACHMENT_INVALID","Cần tên miền Internet hợp lệ.")
    diagnostics["host"] = name
    extra = {s.strip().lower() for s in os.getenv("OPENREEL_ATTACHMENT_HOSTS","").split(",")}
    if name.endswith(_AZURE):
        diagnostics["provider"] = "azure_blob"
        account = name[:-len(_AZURE)]
        dynamic = account not in _SOURCES["azure_blob_accounts"] and name not in extra
        if not re.fullmatch("[a-z0-9]{3,24}", account) or (dynamic and not flexible):
            raise TaskError("ATTACHMENT_SOURCE_UNVERIFIED","Tài khoản Azure chưa được cho phép.",
                            "Xác minh nguồn trên máy hoặc dùng Sticker Studio. Không tự cấp quyền.")
        diagnostics["dynamic"] = dynamic
        _check_blob(host, dynamic=dynamic)
    elif any(name == d or name.endswith("." + d) for d in _SOURCES["trusted_domains"]):
        diagnostics["provider"] = "openai"
    elif name in extra:
        diagnostics["provider"] = "administrator"
    elif flexible:
        if not host.path.strip("/"):
            raise TaskError("ATTACHMENT_INVALID","Thiếu đường dẫn tệp đính kèm.")
        diagnostics.update(provider="public_https", dynamic=True)
    else:
        raise TaskError("ATTACHMENT_HOST_NOT_ALLOWED","Máy chủ ảnh chưa được hỗ trợ.",
                        "Xác minh tên miền trên máy trước khi cấp quyền, hoặc dùng Sticker Studio.")
    diagnostics["source_allowed"] = True
    return host
