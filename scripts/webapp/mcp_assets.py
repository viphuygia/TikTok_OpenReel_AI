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
from urllib.parse import urlsplit, urljoin

from .mcp_errors import TaskError
from .attachment_policy import attachment_host

from mcp_server import catalog, plans
from mcp_server.security import check_project_access

JOBS = {"update_photo_selection","update_sticker_metadata","import_asset","extract_best_photos","create_sticker","import_sticker","download_asset_bundle","enhance_photo"}
KINDS = ["preview","video","thumbnail","photo","raw","srt","script","sticker"]
STICKER_JOBS = {"create_sticker", "import_sticker", "update_sticker_metadata"}


def resource_group(action, args):
    if action in STICKER_JOBS or (action == "import_asset" and args.get("kind") == "sticker"):
        return "sticker"
    if action == "update_photo_selection" or (action == "extract_best_photos" and args.get("persistent_queue") is True):
        return "light"
    return "exclusive"


SHARED_WRITES = {"update_sticker_metadata","import_sticker", "import_asset", "get_asset_url"}


def is_shared(action, args):
    return action in ("import_sticker","update_sticker_metadata") or (action in SHARED_WRITES and args.get("kind") == "sticker")


FILE = {"type":"object","properties":{k:{"type":"string"} for k in ("download_url","file_id","mime_type","file_name")},
        "required":["download_url","file_id"],"additionalProperties":False}


def project(pid):
    if not isinstance(pid, str) or not pid.strip():
        raise ValueError("Cần project_id cho tài nguyên của project.")
    root = check_project_access(pid,require_cloud_media_allowed=True)
    for name in ("02_video_tho","04_workspace","05_output","05_output/best_photos"):
        if (root/name).resolve()!=root/name:
            raise ValueError("Không nhận thư mục liên kết.")
    return root


def path_for(api,pid,kind,name):
    if kind != "sticker":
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
    if args["kind"]=="sticker":
        import sticker_studio as ss
        return dict(catalog.page([catalog.pick(row,{"id","filename","effect","kind","reaction"}) for row in ss.list_custom_stickers()],args),
                    effects=ss.STICKER_EFFECTS)
    pid = args.get("project_id")
    project(pid)
    rows = api.api_best_photos_state(pid)["photos"]
    if args.get("selection"):
        rows = [r for r in rows if r.get("selection","picked")==args["selection"]]
    return catalog.page([catalog.pick(row,{"filename","score","reason","clip_rel","time_sec","timestamp_sec","selection"}) for row in rows],args)


def preview(api,args, *, widget=True):
    from PIL import Image
    names = args["names"]
    if not isinstance(names,list) or not 1<=len(names)<=9:
        raise ValueError("Chọn 1–9 ảnh.")
    blocks, items, previews = [], [], []
    sticker = args["kind"] == "sticker"
    if sticker and widget:
        import sticker_studio as ss
        labels = {e["id"]:e["label"] for e in ss.STICKER_EFFECTS}
    for name in names:
        path = path_for(api,args.get("project_id"),args["kind"],name)
        with Image.open(path) as im:
            item = dict(filename=name,width=im.width,height=im.height,
                        first_frame=bool(getattr(im,"is_animated",False)))
            im.thumbnail((480,480))
            buf = io.BytesIO()
            frame = im
            if sticker:
                layer = im.convert("RGBA")
                if widget:
                    effect = ss.get_sticker_effect(name)
                    item.update(effect=effect,effect_label=labels.get(effect,""))
                    # Bound the gallery payload even for incompressible RGBA.
                    if len(names)>1:
                        layer.thumbnail((320,320))
                    alpha = io.BytesIO()
                    layer.save(alpha,"PNG")
                    previews.append(dict(mimeType="image/png",data=base64.b64encode(alpha.getvalue()).decode()))
                frame = Image.alpha_composite(Image.new("RGBA", layer.size, "#52525b"), layer)
            frame.convert("RGB").save(buf,"JPEG",quality=80)
            image = dict(mimeType="image/jpeg",data=base64.b64encode(buf.getvalue()).decode())
            blocks.append(dict(type="image",**image))
            if widget:
                items.append(item)
                if not sticker:
                    previews.append(image)
    result = {"_mcp_content":blocks}
    if widget:
        result.update(structuredContent=dict(kind=args["kind"],items=items),_meta=dict(previews=previews))
    return result


def external_source(url):
    host = urlsplit(url)
    allow = {s.strip().lower() for s in os.getenv("OPENREEL_ASSET_HOSTS","").split(",") if s.strip()}
    if (host.scheme!="https" or not re.fullmatch(r"[a-z0-9.-]+",host.netloc) or host.netloc not in allow
            or host.fragment or "\\" in url or any(ord(c)<32 for c in url)):
        raise ValueError("Chỉ nhận HTTPS từ host đã cấp quyền OPENREEL_ASSET_HOSTS trên PC.")
    return host


def public_pool(hostname, *, deadline=None):
    """Use the same verified address for DNS policy, TLS SNI and the request socket."""
    import urllib3
    ips = [ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(
        hostname,443,type=socket.SOCK_STREAM)]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                      or ip.is_link_local or (ip.version == 6 and (ip.is_site_local or ip.sixtofour
                      or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96")))
                      or str(ip)=="168.63.129.16" or getattr(ip,"ipv4_mapped",None)
                      for ip in ips):
        raise TaskError("ATTACHMENT_ADDRESS_BLOCKED","Địa chỉ tải không công khai.")
    ip=next((ip for ip in ips if ip.version==4),ips[0])
    remaining = deadline - time.monotonic() if deadline is not None else None
    if remaining is not None and remaining <= 0:
        raise TimeoutError()
    return urllib3.HTTPSConnectionPool(str(ip),443,server_hostname=hostname,assert_hostname=hostname,
                                      cert_reqs="CERT_REQUIRED",timeout=urllib3.Timeout(total=remaining,connect=4,read=12))


def fetch_external(url,kind,cancel=None):
    from tempfile import SpooledTemporaryFile
    host=external_source(url)
    pool=public_pool(host.hostname)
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


def remote_image(file,cancel=None,task=None,*,bridge=None):
    import urllib3
    task = task if task is not None else {}
    task["stage"]="validate_download_url"
    info = task["diagnostics"] = dict(download_started=False,bytes_received=0,redirects=0)
    if (not isinstance(file,dict) or not isinstance(file.get("file_id"),str)
            or not re.fullmatch(r"[!-~]{1,512}",file["file_id"]) or not isinstance(file.get("download_url"),str)):
        raise TaskError("ATTACHMENT_INVALID","Chọn tệp ảnh đính kèm.")
    url = file["download_url"]
    start = time.monotonic()
    flexible = bridge is not None and bridge.settings.get("attachment_mode") == "flexible"
    counted = False
    limit = 15*1024*1024
    data = bytearray()

    def check():
        if cancel and cancel.is_set():
            raise ValueError("Đã dừng.")
        if time.monotonic()-start>30:
            raise TimeoutError()

    try:
        for hop in range(4):
            check()
            task["stage"]="validate_download_url" if not hop else "validate_redirect"
            host=attachment_host(url,info,flexible=flexible)
            if info["dynamic"] and not counted:
                # One charge per import, including failed DNS, across MCP reconnects.
                with bridge.lock:
                    attempts = bridge.attachment_attempts
                    now = time.monotonic()
                    if len(attempts) == attempts.maxlen and now-attempts[0] < 60:
                        raise TaskError("ATTACHMENT_RATE_LIMIT","Đã đạt giới hạn nguồn ảnh mới.",
                                        "Chờ một phút rồi thử lại.",True)
                    attempts.append(now)
                    counted = True
                check()
            task["stage"]="resolve_host"
            pool=public_pool(host.hostname,deadline=start+30)
            path=(host.path or "/")+("?"+host.query if host.query else "")
            try:
                check()
                task["stage"]="download_image"
                info["download_started"]=True
                with pool.urlopen("GET",path,headers={"Host":host.hostname,"Accept-Encoding":"identity"},
                                  redirect=False,retries=False,preload_content=False) as r:
                    info["http_status"]=r.status
                    if r.status in (301,302,303,307,308):
                        target=r.headers.get("Location")
                        if hop==3 or not target:
                            raise TaskError("DOWNLOAD_REDIRECT_BLOCKED","Chuyển hướng thiếu đích hoặc quá 3 lần.")
                        if "\\" in target or any(ord(c)<=32 for c in target):
                            raise TaskError("ATTACHMENT_REDIRECT_BLOCKED","Đích chuyển hướng không hợp lệ.")
                        try:
                            url=urljoin(url,target)
                            # Never forward a signed Azure URL to another storage account.
                            if (info["dynamic"] or info["provider"]=="azure_blob") and urlsplit(url).hostname!=host.hostname:
                                raise ValueError()
                        except ValueError:
                            raise TaskError("ATTACHMENT_REDIRECT_BLOCKED","Đích chuyển hướng không hợp lệ hoặc khác máy chủ cho phép.") from None
                        info["redirects"]+=1
                        continue
                    if r.status==410:
                        raise TaskError("ATTACHMENT_GONE","Tệp không còn khả dụng.","Đính kèm lại ảnh.")
                    if r.status!=200:
                        temporary = r.status in (408,429) or 500<=r.status<600
                        raise TaskError("DOWNLOAD_HTTP_ERROR",f"Máy chủ ảnh trả HTTP {r.status}.",
                                        "Chờ rồi thử lại một lần." if temporary else "Cấp lại tệp từ ChatGPT.",temporary)
                    mime = r.headers.get("Content-Type","").split(";",1)[0].strip().lower()
                    if info["dynamic"] and mime not in ("","application/octet-stream","binary/octet-stream",
                                                        "image/jpeg","image/jpg","image/png","image/webp","image/gif"):
                        raise TaskError("IMAGE_FORMAT_UNSUPPORTED","Máy chủ mới không trả định dạng ảnh được hỗ trợ.")
                    length = r.headers.get("Content-Length")
                    if (length is not None and not re.fullmatch(r"[0-9]{1,20}",length)
                            or r.headers.get("Content-Encoding","identity").lower() != "identity"):
                        raise TaskError("ATTACHMENT_INVALID_RESPONSE","Phản hồi tải ảnh không hợp lệ.")
                    if int(length or 0)>limit:
                        raise TaskError("IMAGE_TOO_LARGE","Ảnh vượt 15 MiB.","Giảm dung lượng ảnh.")
                    for part in r.stream(65536,decode_content=False):
                        check()
                        info["bytes_received"]+=len(part)
                        if info["bytes_received"]>limit:
                            raise TaskError("IMAGE_TOO_LARGE","Ảnh vượt 15 MiB.","Giảm dung lượng ảnh.")
                        data.extend(part)
                    check()
                    break
            finally:
                pool.close()
    except urllib3.exceptions.SSLError as exc:
        raise TaskError("ATTACHMENT_TLS_ERROR","Không xác minh được kết nối TLS tới máy chủ ảnh.",
                        "Kiểm tra chứng chỉ và đồng hồ trên máy render.") from exc
    except urllib3.exceptions.NewConnectionError as exc:
        raise TaskError("DOWNLOAD_NETWORK_ERROR","Không kết nối được máy chủ ảnh.","Kiểm tra kết nối mạng.",True) from exc
    except (TimeoutError,urllib3.exceptions.TimeoutError) as exc:
        raise TaskError("DOWNLOAD_TIMEOUT","Tải ảnh quá thời gian.","Kiểm tra mạng rồi thử lại một lần.",True) from exc
    except (OSError,urllib3.exceptions.HTTPError) as exc:
        raise TaskError("DOWNLOAD_NETWORK_ERROR","Không kết nối được máy chủ ảnh.","Kiểm tra DNS, TLS và kết nối mạng.",True) from exc
    task["stage"]="decode_image"
    return image_bytes(data,info)


def image_bytes(data,info=None):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG","PNG","WEBP","GIF")) as im:
            if im.format not in ("PNG","JPEG","WEBP","GIF"):
                raise TaskError("IMAGE_FORMAT_UNSUPPORTED","Cần JPEG, PNG, WebP hoặc GIF.")
            if info is not None:
                info.update(width=im.width,height=im.height,mime_type=Image.MIME[im.format])
            if im.width*im.height>20000000 or getattr(im,"n_frames",1)*im.width*im.height>60000000:
                raise TaskError("IMAGE_PIXEL_LIMIT","Ảnh vượt giới hạn điểm ảnh.","Giảm kích thước ảnh.")
            ext = im.format.lower()
            animated = getattr(im,"is_animated",False)
            if animated and ext not in ("gif","webp"):
                raise TaskError("IMAGE_FORMAT_UNSUPPORTED","Ảnh động cần GIF hoặc WebP.")
            im.verify()
        with Image.open(io.BytesIO(data), formats=("JPEG","PNG","WEBP","GIF")) as im:
            im.load()
    except TaskError:
        raise
    except Image.DecompressionBombError as exc:
        raise TaskError("IMAGE_PIXEL_LIMIT","Ảnh quá lớn.") from exc
    except (ValueError,OSError,SyntaxError,EOFError) as exc:
        raise TaskError("IMAGE_DECODE_FAILED","Không đọc được nội dung ảnh.","Gửi lại ảnh JPEG hoặc PNG nguyên vẹn.") from exc
    return bytes(data),ext,animated


def validate(api,action,a):
    pid = a.get("project_id")
    if not is_shared(action,a):
        root = project(pid)
    if action=="update_sticker_metadata":
        import sticker_studio as ss
        path_for(api,None,"sticker",a["name"])
        ss.validate_reaction(a["reaction"])
    elif action=="update_photo_selection":
        path_for(api,pid,"photo",a["name"])
    elif action=="import_asset":
        external_source(a["source_url"])
    elif action=="extract_best_photos":
        if type(a.get("persistent_queue", False)) is not bool:
            raise ValueError("persistent_queue phải là boolean.")
        if a.get("count_mode","total") not in ("total","per_video","best_per_video"):
            raise ValueError("Chế độ tuyển ảnh không hợp lệ.")
        score = a.get("min_score",7.5)
        if type(score) not in (float,int) or not 5<=score<=9.5:
            raise ValueError("Điểm từ 5 đến 9.5.")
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
        import sticker_background as bg
        bg.validate(a.get("background_mode","auto"), a.get("quality","auto"))
        if a["effect"] not in ss.VALID_STICKER_EFFECT_IDS or type(a["border"])!=int or not 4<=a["border"]<=28:
            raise ValueError("Kiểm tra hiệu ứng và độ dày viền.")
        if action=="create_sticker" and a.get("kind") in ("raw","video") and (type(a["second"]) not in (float,int) or not 0<=a["second"]<=86400):
            raise ValueError("Kiểm tra thời điểm lấy ảnh.")


def run(bridge,item,task):
    api,a,action = bridge.api,item["args"],item["action"]
    def checkpoint():
        if task.get("cancel") and task["cancel"].is_set():
            raise ValueError("Đã dừng.")
    validate(api,action,a)
    checkpoint()
    pid = a.get("project_id")
    if action=="update_sticker_metadata":
        import sticker_studio as ss
        ss.save_reaction(a["name"],a["reaction"])
        return {"filename":a["name"]}
    if action=="update_photo_selection":
        return api.api_album_choice(api.AlbumChoice(project_id=pid,filename=a["name"],selection=a["selection"]))
    if action=="extract_best_photos":
        req = api.BestPhotosExtractReq(project_id=pid,count=a["count"],count_mode=a.get("count_mode","total"),selected_clips=a["clips"],
                                      use_ai=a["use_ai"],apply_privacy=True,save_mode="append",
                                      focus=a.get("focus","auto"), min_score=a.get("min_score",7.5))
        if a.get("persistent_queue"):
            response = api._enqueue_photo_jobs(api.PhotoQueueRequest(jobs=[req]), origin="mcp")
            rows = [row for row in response["items"] if row["project_id"] == pid and row["status"] in ("queued", "running")]
            return {"jobs": [{k: row[k] for k in ("project_id", "status", "clips")} for row in rows]}
        if api._start_album_job(req, "extract", owns_media_gate=True)["already_running"]:
            raise ValueError("Project đang tách ảnh.")
        while True:
            job = api._get_best_photos_job(pid)
            task["progress"]={"percent":job.get("percent")}
            if job["status"]!="running":
                if job["status"]!="done":
                    raise ValueError("Tách ảnh thất bại.")
                return {"photo_count":len(api.api_best_photos_state(pid)["photos"]),
                        "new_count":job.get("new_count",0),"reserve_count":job.get("reserve_count",0),
                        "skipped_count":len(job.get("skipped_clips", []))}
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
        task["stage"]="download_asset"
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
            task["stage"]="decode_image"
            raw,ext,animated=image_bytes(data.read())
            checkpoint()
            if animated:
                task["stage"]="save_sticker"
                return ss.save_animated_sticker(raw,"web_"+secrets.token_hex(4)+"."+ext)
    elif action=="import_sticker":
        raw,ext,animated = remote_image(a["image"],task.get("cancel"),task,bridge=bridge)
        checkpoint()
        if animated:
            task["stage"]="save_sticker"
            return ss.save_animated_sticker(raw,"chat_"+secrets.token_hex(4)+"."+ext)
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
    import sticker_background as bg
    task["stage"]="create_sticker"
    try:
        result = ss.create_diecut_sticker(raw,"chat_"+secrets.token_hex(4)+".png",border_px=a["border"],
            background_mode=a.get("background_mode","auto"), quality=a.get("quality","auto"))
    except bg.CutoutError as exc:
        task["stage"]="remove_background"
        raise TaskError(exc.code, str(exc), "Xem lại ảnh hoặc chọn background_mode=keep nếu muốn giữ nền.") from exc
    except OSError:
        task["stage"]="save_sticker"
        raise
    task["stage"]="apply_effect"
    try:
        checkpoint()
        result["effect"] = ss.set_sticker_effect(result["filename"],a["effect"])
    except Exception:
        (ss.DIR_CUSTOM_STICKERS/result["filename"]).unlink(missing_ok=True)
        raise
    return result
