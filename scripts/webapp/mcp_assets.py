"""Project-scoped assets. Never accept local paths or invoke download commands."""
import base64
import io
import os
import ipaddress
import socket
import re
import secrets
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from mcp_server import catalog, plans
from mcp_server.security import check_project_access

JOBS = {"import_asset","extract_best_photos","create_sticker","import_sticker","download_asset_bundle","enhance_photo"}
KINDS = ["preview","video","thumbnail","photo","raw","srt","script","sticker"]
FILE = {"type":"object","properties":{k:{"type":"string"} for k in ("download_url","file_id","mime_type","file_name")},
        "required":["download_url","file_id"],"additionalProperties":False}


def project(pid):
    root = check_project_access(pid,require_cloud_media_allowed=True)
    for name in ("02_video_tho","04_workspace","05_output","05_output/best_photos"):
        if (root/name).resolve()!=root/name:
            raise ValueError("Không nhận thư mục liên kết.")
    return root


def path_for(api,pid,kind,name):
    root = project(pid)
    out = root/"05_output"
    if kind not in KINDS or not isinstance(name,str) or not name or re.search(r"[/\\:\x00-\x1f]",name) or name.rstrip(". ")!=name:
        raise ValueError("Tên tài nguyên không hợp lệ.")
    if kind=="photo":
        path = out/"best_photos"/name
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+",name) or path.suffix.lower() not in (".jpg",".jpeg",".png"):
            raise ValueError("Cần ảnh đã tách.")
    elif kind=="sticker":
        import sticker_studio as ss
        if name not in {x["filename"] for x in ss.list_custom_stickers()}:
            raise ValueError("Không tìm thấy sticker.")
        path = ss.DIR_CUSTOM_STICKERS/name
    elif kind=="raw":
        path = plans.files(root).get(name)
    else:
        if not name.lower().endswith(".mp4") or not (out/name).is_file():
            raise ValueError("Chọn đúng tên MP4.")
        path = out/name
        if kind=="preview":
            path,_ = api._find_existing_review_path(root,name)
            if path==out/name:
                raise ValueError("Chưa có bản xem thử.")
        elif kind=="thumbnail":
            path = api._thumb_path(root,name)
        elif kind in ("srt","script"):
            path = root/"04_workspace"/"_render_snapshots"/Path(name).stem/("tts_voice.srt" if kind=="srt" else "chapters.json")
    if not path or not path.is_file() or path.resolve()!=path or (kind!="sticker" and not path.is_relative_to(root)):
        raise ValueError("Thiếu tài nguyên hoặc đường dẫn ngoài phạm vi.")
    return path


def inventory(api,args):
    pid = args["project_id"]
    project(pid)
    if args["kind"]=="sticker":
        import sticker_studio as ss
        return dict(catalog.page([catalog.pick(row,{"id","filename","effect","kind"}) for row in ss.list_custom_stickers()],args),
                    effects=ss.STICKER_EFFECTS)
    rows = api.api_best_photos_state(pid)["photos"]
    return catalog.page([catalog.pick(row,{"filename","score","reason","clip_rel","time_sec"}) for row in rows],args)


def preview(api,args):
    from PIL import Image
    names = args["names"]
    if not isinstance(names,list) or not 1<=len(names)<=9:
        raise ValueError("Chọn 1–9 ảnh.")
    blocks = []
    for name in names:
        path = path_for(api,args["project_id"],args["kind"],name)
        with Image.open(path) as im:
            im.thumbnail((480,480))
            buf = io.BytesIO()
            im.convert("RGB").save(buf,"JPEG",quality=80)
            blocks.extend([{"type":"text","text":name},{"type":"image","mimeType":"image/jpeg",
                           "data":base64.b64encode(buf.getvalue()).decode()}])
    return {"_mcp_content":blocks}


def external_source(url):
    host = urlsplit(url)
    allow = {s.strip().lower() for s in os.getenv("OPENREEL_ASSET_HOSTS","").split(",") if s.strip()}
    if (host.scheme!="https" or not re.fullmatch(r"[a-z0-9.-]+",host.netloc) or host.netloc not in allow
            or host.fragment or "\\" in url or any(ord(c)<32 for c in url)):
        raise ValueError("Chỉ nhận HTTPS từ host đã cấp quyền OPENREEL_ASSET_HOSTS trên PC.")
    return host


def fetch_external(url,kind,cancel=None):
    import urllib3
    from tempfile import SpooledTemporaryFile
    host=external_source(url)
    ips = [ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(host.netloc,443,type=socket.SOCK_STREAM)]
    if not ips or not all(ip.is_global and not ip.is_multicast for ip in ips):
        raise ValueError("Máy chủ nguồn không hợp lệ.")
    # Pin the verified address for this connection while validating the original TLS name.
    pool=urllib3.HTTPSConnectionPool(str(ips[0]),443,server_hostname=host.netloc,assert_hostname=host.netloc,
                                    cert_reqs="CERT_REQUIRED",timeout=urllib3.Timeout(connect=5,read=10))
    path=(host.path or "/")+("?"+host.query if host.query else "")
    limit=(256 if kind=="raw" else 15)*1024*1024
    stream=SpooledTemporaryFile(max_size=1024*1024)
    try:
        with pool.urlopen("GET",path,headers={"Host":host.netloc},redirect=False,retries=False,preload_content=False) as r:
            if r.status!=200:
                raise ValueError("URL không trực tiếp hoặc đã hết hạn.")
            start=time.monotonic()
            for part in r.stream(65536,decode_content=False):
                if cancel and cancel.is_set():
                    raise ValueError("Đã dừng.")
                if stream.tell()+len(part)>limit or time.monotonic()-start>90:
                    raise ValueError("Tệp quá lớn hoặc quá thời gian.")
                stream.write(part)
        stream.seek(0)
        return stream
    except Exception:
        stream.close()
        raise
    finally:
        pool.close()


def remote_image(file,cancel=None):
    import requests
    if not isinstance(file,dict) or not file.get("file_id") or not isinstance(file.get("download_url"),str):
        raise ValueError("Chọn tệp ảnh đính kèm.")
    url = file["download_url"]
    parsed = urlsplit(url)
    if parsed.scheme!="https" or not re.fullmatch(r"(?:[a-z0-9-]+\.)*(?:oaiusercontent\.com|files\.openai\.com|files\.chatgpt\.com)",parsed.netloc):
        raise ValueError("Chỉ nhận URL tệp đính kèm ChatGPT hợp lệ.")
    data = bytearray()
    with requests.get(url,stream=True,timeout=(4,12),allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("Tệp hết hạn hoặc không thể tải.")
        start = time.monotonic()
        for part in r.iter_content(65536):
            if cancel and cancel.is_set():
                raise ValueError("Đã dừng.")
            data.extend(part)
            if len(data)>15*1024*1024 or time.monotonic()-start>30:
                raise ValueError("Ảnh quá lớn hoặc tải quá lâu.")
    return image_bytes(data)


def image_bytes(data):
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in ("PNG","JPEG","WEBP","GIF") or im.width*im.height>20000000 or getattr(im,"n_frames",1)*im.width*im.height>60000000:
            raise ValueError("Định dạng hoặc kích thước ảnh không hỗ trợ.")
        ext = im.format.lower()
        animated = getattr(im,"is_animated",False)
        im.verify()
    return bytes(data),ext,animated


def validate(api,action,a):
    pid = a["project_id"]
    root = project(pid)
    if action=="import_asset":
        external_source(a["source_url"])
    elif action=="extract_best_photos":
        names = a["clips"]
        sources = plans.files(root)
        if not isinstance(names,list) or len(names)>100 or any(n not in sources for n in names):
            raise ValueError("Kiểm tra clip nguồn.")
        if type(a["count"])!=int or not 1<=a["count"]<=50 or type(a["use_ai"])!=bool:
            raise ValueError("Chọn 1–50 ảnh.")
    elif action=="download_asset_bundle":
        names = a["names"]
        if not isinstance(names,list) or not 1<=len(names)<=50 or len(set(names))!=len(names):
            raise ValueError("Chọn 1–50 tệp khác nhau.")
        paths = [path_for(api,pid,a["kind"],n) for n in names]
        import shutil
        if sum(p.stat().st_size for p in paths) > min(shutil.disk_usage(root).free//2, 16*1024**3):
            raise ValueError("ZIP quá lớn so với dung lượng trống.")
    elif action!="import_sticker":
        path_for(api,pid,a["kind"],a["name"])
    else:
        f = a.get("image")
        if not isinstance(f,dict) or not f.get("file_id") or not isinstance(f.get("download_url"),str):
            raise ValueError("Thiếu ảnh.")
    if action in ("create_sticker","import_sticker","import_asset"):
        import sticker_studio as ss
        if a["effect"] not in ss.VALID_STICKER_EFFECT_IDS or type(a["border"])!=int or not 4<=a["border"]<=28:
            raise ValueError("Kiểm tra hiệu ứng và độ dày viền.")
        if a.get("kind") in ("raw","video") and (type(a["second"]) not in (float,int) or not 0<=a["second"]<=86400):
            raise ValueError("Kiểm tra thời điểm lấy ảnh.")


def run(bridge,item,task):
    api,a,action = bridge.api,item["args"],item["action"]
    def checkpoint():
        if task.get("cancel") and task["cancel"].is_set():
            raise ValueError("Đã dừng.")
    validate(api,action,a)
    checkpoint()
    pid = a["project_id"]
    if action=="extract_best_photos":
        req = api.BestPhotosExtractReq(project_id=pid,count=a["count"],count_mode="total",selected_clips=a["clips"],
                                      use_ai=a["use_ai"],apply_privacy=True,save_mode="append")
        if api.api_best_photos_extract(req)["already_running"]:
            raise ValueError("Project đang tách ảnh.")
        while True:
            job = api._get_best_photos_job(pid)
            task["progress"]={"percent":job.get("percent")}
            if job["status"]!="running":
                if job["status"]!="done":
                    raise ValueError("Tách ảnh thất bại.")
                return {"photo_count":len(api.api_best_photos_state(pid)["photos"])}
            time.sleep(.5)
    if action=="download_asset_bundle":
        folder = bridge.home/"bundles"
        folder.mkdir(exist_ok=True)
        for old in folder.glob("*.zip"):
            if old.stat().st_mtime < time.time()-3600:
                old.unlink(missing_ok=True)
        path = folder/(secrets.token_hex(16)+".zip")
        try:
            with zipfile.ZipFile(path,"x") as z:
                for i,name in enumerate(a["names"]):
                    src = path_for(api,pid,a["kind"],name)
                    if task["cancel"].is_set():
                        raise ValueError("Đã dừng.")
                    with src.open("rb") as source, z.open(src.name,"w",force_zip64=True) as out:
                        while chunk := source.read(1024*1024):
                            if task["cancel"].is_set():
                                raise ValueError("Đã dừng.")
                            out.write(chunk)
                    task["progress"] = dict(done=i+1,total=len(a["names"]))
            import threading
            cleanup=threading.Timer(1900,lambda: path.unlink(missing_ok=True))
            cleanup.daemon=True
            cleanup.start()
            return bridge.issue_link(pid,"zip",path,30,session=task["session"])
        except Exception:
            path.unlink(missing_ok=True)
            raise
    if action=="enhance_photo":
        api.api_best_photos_enhance(api.BestPhotoEnhanceReq(project_id=pid,filename=a["name"],enhance_mode=a["enhancement"]))
        return {"filename":a["name"]}
    import sticker_studio as ss
    if action=="import_asset":
        with fetch_external(a["source_url"],a["kind"],task.get("cancel")) as data:
            if a["kind"]=="raw":
                import shutil
                import cv2
                folder=project(pid)/"02_video_tho"
                src=folder/("import_"+secrets.token_hex(10)+".tmp")
                if data.read(12)[4:8]!=b"ftyp":
                    raise ValueError("Chỉ nhận nguồn MP4.")
                data.seek(0)
                try:
                    with src.open("xb") as f:
                        shutil.copyfileobj(data,f)
                    cap=cv2.VideoCapture(str(src),cv2.CAP_FFMPEG)
                    try:
                        if not cap.isOpened() or not cap.read()[0]:
                            raise ValueError("Video không đọc được.")
                    finally:
                        cap.release()
                    checkpoint()
                    src.rename(src.with_suffix(".mp4"))
                    return {"filename":src.with_suffix(".mp4").name}
                finally:
                    src.unlink(missing_ok=True)
            raw,ext,animated=image_bytes(data.read())
            checkpoint()
            if animated:
                return ss.save_animated_sticker(raw,"web."+ext)
    elif action=="import_sticker":
        raw,ext,animated = remote_image(a["image"],task.get("cancel"))
        checkpoint()
        if animated:
            return ss.save_animated_sticker(raw,"chat."+ext)
    else:
        src = path_for(api,pid,a["kind"],a["name"])
        if a["kind"] in ("raw","video"):
            import cv2
            cap = cv2.VideoCapture(str(src))
            try:
                cap.set(cv2.CAP_PROP_POS_MSEC,a["second"]*1000)
                ok,frame = cap.read()
                if not ok:
                    raise ValueError("Không lấy được khung hình.")
                raw = cv2.imencode(".png",frame)[1].tobytes()
            finally:
                cap.release()
        else:
            raw = src.read_bytes()
    checkpoint()
    result = ss.create_diecut_sticker(raw,"chat.png",border_px=a["border"])
    result["effect"] = ss.set_sticker_effect(result["filename"],a["effect"])
    return result
