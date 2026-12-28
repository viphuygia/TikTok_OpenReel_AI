"""Managed approvals. Persist only identifiers, hashes and minimal result metadata."""
from contextlib import closing
import hashlib
import json
import secrets
from pathlib import Path
import sqlite3
import threading
import time

from mcp_server import catalog, managed, plans, production
from . import mcp_access, mcp_assets, mcp_review
from .mcp_errors import TaskError, failure

REMOTE = {"get_asset_url","submit_production_bundle","submit_director_plan","start_production_job","start_batch_production","record_video_performance","stop_after_current","resume_queue","set_resource_mode"}
NETWORK = {"enable_internet_access","disable_internet_access"}


QUICK = {"open_quick_review","close_quick_review"}
NETWORK.update(QUICK)

# Closed list, independent of tool discovery. New writes default to manual approval.
AUTO_SCOPES = {
    **dict.fromkeys(("edit_pending_job","stop_after_current","stop_now","resume_queue",
                     "set_restart_mode","retry_failed_job","set_resource_mode","start_production_job"),
                    ("control",)),
    "submit_director_plan": ("plans","projects"),
    "submit_production_bundle": ("plans","projects","control"),
    "start_batch_production": ("control","projects"),
    "record_video_performance": ("control","history"),
    "prepare_media_analysis": ("projects","control"),
    "cancel_task": ("projects","control"),
    **dict.fromkeys(("update_photo_selection","extract_best_photos","enhance_photo","create_sticker","download_asset_bundle"),
                    ("assets","projects","images","control")),
    **dict.fromkeys(mcp_assets.SHARED_WRITES, ("assets","control")),
    **dict.fromkeys(("open_quick_review","close_quick_review"),
                    ("internet","assets","projects","images","history","control")),
    "enable_internet_access": ("internet",),
    "disable_internet_access": ("internet",),
}


class Tasks(mcp_review.Links):
    @staticmethod
    def display(item):
        if item["action"]=="import_asset":
            from urllib.parse import urlsplit
            host = urlsplit(item["args"]["source_url"]).netloc
            return {**item,"args":{**item["args"],"source_url":host}}
        if item["action"]=="import_sticker":
            image = item["args"]["image"]
            try:
                host = mcp_assets.attachment_host(image["download_url"], {},
                    flexible=item["preview"].get("attachment_mode")=="flexible").hostname
            except TaskError:
                host = "Nguồn ảnh chưa hợp lệ"
            return {**item,"args":{**item["args"],"image":host}}
        return item

    def record(self, action, decision, item=None, required=False):
        item = item or {}
        sid = item.get("session_id",self.session_id)
        mode = item.get("mode","autonomous" if self.autonomous else "manual")
        ctx = dict(session_id=sid, machine_id=self.settings["machine_id"], mode=mode,
                   request_id=item.get("key"), job_id=item.get("args",{}).get("job_id"), decision=decision)
        ctx.update(item.get("audit_context",{}))
        self.audit.log(tool=action,project_id=item.get("project"),context=ctx,required=required,error=ctx.get("error_code"),
                       ok=decision not in {"denied","failed","failed_check_queue","cancelled"},
                       duration_ms=int((time.monotonic()-item["start"])*1000) if "start" in item else 0)
        if sid == self.session_id:
            self.recent.append(dict(time=int(time.time()),tool=action,decision=decision))
            del self.recent[:-10]

    def automatic(self, name):
        return (self.autonomous and not self.closed.is_set() and self.running() and self.rpc
                and name in self.rpc.tool_names and name in AUTO_SCOPES
                and all(self.rpc.effective.get(scope) for scope in AUTO_SCOPES[name]))

    def policy(self):
        if self.autonomous and self.running() and self.rpc:
            return dict(mode="autonomous",until="disconnect",always_allow=self.settings.get("always_allow") is True,
                        automatic_tools=sorted(k for k in AUTO_SCOPES if self.automatic(k)))
        if self.grant.get("expires",0) <= time.time() or not self.running():
            self.grant = {}
        return dict(self.grant) or {"mode":"manual"}

    def configure_policy(self, body):
        if self.autonomous:
            raise ValueError("Dừng MCP để thu hồi phiên toàn quyền.")
        # Local-only, never persisted or inherited by the next connection.
        if body["action"]=="revoke":
            self.grant = {}
            self.clear_links()
            self.results.clear()
            self.note = "Đã thu hồi quyền và liên kết. Tác vụ đã gửi vẫn giữ nguyên."
        else:
            hours,limit = body.get("hours"),body.get("jobs")
            pid = body.get("project_id")
            if not self.running() or not all(self.rpc.effective.get(k) for k in ("projects","control")):
                raise ValueError("Cần kết nối và bật Projects, Control.")
            if hours not in (8,12,24) or type(limit)!=int or not 1<=limit<=5:
                raise ValueError("Kiểm tra thời hạn và số job.")
            managed.check_project_access(pid,require_cloud_media_allowed=True)
            self.grant = dict(mode="trusted",project_id=pid,expires=time.time()+hours*3600,
                              remaining=limit,plans_left=limit if self.rpc.effective.get("plans") else 0,
                              preview_links_left=limit*2 if body.get("preview_links") is True and
                                all(self.rpc.effective.get(k) for k in ("images","history","assets")) else 0,
                              analyses_left=1 if body.get("analysis") is True else 0)
            self.note = "Đã cấp quyền cho phiên kết nối này."
        self.audit.log(tool=body["action"],project_id=self.grant.get("project_id"),ok=True,duration_ms=0)

    def _trusted(self, action, args, preview):
        g = self.policy()
        if not self.running() or g["mode"]!="trusted" or g["project_id"]!=args.get("project_id"):
            return False
        if action=="get_asset_url" and args["kind"]=="preview" and args["scope"]=="lan" and args["minutes"]==30:
            field = "preview_links_left"
        elif action=="prepare_media_analysis":
            field = "analyses_left"
        elif action=="submit_director_plan" and preview.get("plan_id"):
            field = "plans_left"
        elif action in ("start_production_job","submit_production_bundle") and preview.get("config_digest"):
            if args["options"].get("production_mode") not in ("native","director","hybrid"):
                return False
            field = "remaining"
        else:
            return False
        if not g[field] or (field!="preview_links_left" and not g["remaining"]) or (action=="submit_production_bundle" and not g["plans_left"]):
            return False
        managed.check_project_access(g["project_id"],require_cloud_media_allowed=True)
        self.grant[field] -= 1
        if action=="submit_production_bundle":
            self.grant["plans_left"] -= 1
        return True

    def register_tools(self,add,settings,propose):
        def action(name,desc,extra):
            fields = {"machine_id":{"type":"string","enum":[settings["machine_id"]]},
                      "idempotency_key":catalog.TEXT, **extra}
            def submit(a):
                if a["machine_id"]!=settings["machine_id"]:
                    raise ValueError("Sai máy.")
                return propose(name,a)
            optional = {"background_mode","quality"} if "background_mode" in fields else set()
            if optional:
                desc += " Ảnh tĩnh mặc định auto giữ alpha, tách nền trắng hoặc AI local. keep giữ nền. Kiểm tra background.needs_review."
            if name=="extract_best_photos":
                optional.update({"focus","min_score","count_mode","persistent_queue"})
            if name in mcp_assets.SHARED_WRITES:
                optional.add("project_id")
                desc += " Sticker dùng kho chung, bỏ project_id. Dữ liệu project bắt buộc có project_id."
            add(name,desc + " Theo chính sách phiên MCP.",fields,submit,True,optional=optional)
        if settings["control"]:
            add("get_production_policy","Chế độ manual, trusted hoặc autonomous và lệnh tự duyệt trong phiên.",{},lambda a:self.policy())
            if settings["projects"] and settings["plans"]:
                action("submit_production_bundle","Duyệt một lần để lưu plan 2.0 và chạy director.",
                       {**catalog.PROJECT,"plan":{"type":"object"},"options":{"type":"object",
                        "properties":{k:v for k,v in managed.OPTIONS.items() if k!="plan_id" and (k not in managed.ASSET_OPTIONS or settings.get("assets"))},
                        "required":["pipeline_category"],"additionalProperties":False}})
        if settings.get("assets"):
            media = settings["projects"] and settings["images"]
            library = ["photo","sticker"] if media else ["sticker"]
            assets = list(library)
            if media and settings["history"]:
                assets.append("thumbnail")
            kinds = lambda names: {"type":"string","enum":names}
            names = {"type":"array","items":catalog.TEXT,"maxItems":50}
            add("list_assets","Kho sticker chung bỏ project_id. Ảnh đã tách cần project_id.",
                {**catalog.PROJECT,"kind":kinds(library),"selection":kinds(["picked","favorite","reserve","hidden"]),**catalog.PAGE},
                lambda a:mcp_assets.inventory(self.api,a),optional={*catalog.PAGE,"project_id","selection"})
            if media:
                def smb(a):
                    mcp_assets.project(a["project_id"])
                    return self.api.smb_links(a["project_id"],a["kind"],a.get("name",""))
                add("get_smb_links","Địa chỉ SMB trong LAN. Chọn video hoặc photo kèm tên tệp. Không bật SMB. Quyền do Windows quản lý.",
                    {**catalog.PROJECT,"kind":kinds(["raw","album","photo"]+(["project","output","video"] if settings["history"] else [])),
                     "name":catalog.TEXT},smb,optional={"name"})
            add("get_asset_preview","Hiển thị widget xem trước tối đa 9 ảnh. Bỏ project_id cho sticker, bắt buộc cho loại khác. Thumbnail dùng tên MP4.",
                {**catalog.PROJECT,"kind":kinds(assets),"names":dict(names,maxItems=9)},
                lambda a:mcp_assets.preview(self.api,a),optional={"project_id"})
            if settings["control"]:
                import sticker_studio as ss
                import sticker_background as bg
                styles = {"background_mode":kinds(list(bg.MODES)), "quality":kinds(list(bg.QUALITY)),
                          "effect":kinds(sorted(ss.VALID_STICKER_EFFECT_IDS)),
                          "border":{"type":"integer","minimum":4,"maximum":28}}
                reaction = {"type":"object","additionalProperties":False,
                    "properties":{**{k:{"type":"string","maxLength":180} for k in ("character","expression","triggers","avoid")},
                                  "role":kinds(["reaction","meme"]),"enabled":{"type":"boolean"},
                                  "motion":kinds(["","peek","pop","slide","tilt","shock","run","snapshot","spin","hide","double"])}}
                action("update_sticker_metadata","Thay ngữ cảnh sticker chung. Đọc list_assets trước. Chỉ bật enabled khi chủ ảnh cho phép. triggers và avoid phân cách bằng dấu phẩy.",
                       {"name":catalog.TEXT,"reaction":reaction})
                if media:
                    action("update_photo_selection","Đánh dấu ảnh, không xóa tệp.",
                           {**catalog.PROJECT,"name":catalog.TEXT,"selection":kinds(["picked","favorite","reserve","hidden"])})
                    action("extract_best_photos","Tách bổ sung 1–50 ảnh có bảo vệ riêng tư. clips=[] chọn tất cả. AI có thể tính phí.",
                        {**catalog.PROJECT,"count":{"type":"integer","minimum":1,"maximum":50},
                         "clips":dict(names,maxItems=100),"use_ai":{"type":"boolean"},
                         "count_mode":kinds(["total","per_video","best_per_video"]),
                         "persistent_queue":{"type":"boolean","description":"Lưu vào hàng đợi ảnh qua đêm."},
                         "focus":kinds(["auto","portrait","scenic","candid","travel","cinema","family","couple","event"]),
                         "min_score":{"type":"number","minimum":5,"maximum":9.5}})
                    action("create_sticker","Lấy ảnh hoặc khung hình thành sticker dùng chung. second=0 với ảnh.",
                        {**catalog.PROJECT,**styles,"kind":kinds(["photo","raw"]+(["video","thumbnail"] if settings["history"] else [])),
                         "name":catalog.TEXT,"second":{"type":"number","minimum":0,"maximum":86400}})
                action("import_asset","Nhập URL HTTPS từ host cho phép trên PC, dạng MP4 mới hoặc sticker. Không ghi đè.",
                       {**catalog.PROJECT,**styles,"kind":kinds(["raw","sticker"] if media else ["sticker"]),
                        "source_url":{"type":"string","maxLength":2048}})
                action("import_sticker","Chỉ dùng tệp người dùng đính kèm qua image, không tự tạo URL. JPEG/PNG/WebP/GIF (≤15 MiB, 20 MP). GIF/WebP động giữ chuyển động gốc. Xem get_task_status.",
                       {**catalog.PROJECT,**styles,"image":mcp_assets.FILE})
                if media:
                    action("enhance_photo","Nâng chất lượng ảnh đã tách, thay đổi ảnh trên máy.",
                           {**catalog.PROJECT,"kind":kinds(["photo"]),"name":catalog.TEXT,"enhancement":kinds(["sharpen","ai_face"])})
                    action("download_asset_bundle","Đóng ZIP tạm, chỉ tải qua LAN trong 30 phút.",
                           {**catalog.PROJECT,"kind":kinds(["photo"]+(["video"] if settings["history"] else [])),"names":names})
                action("get_asset_url","Tạo liên kết tạm theo chính sách phiên. Dùng tên MP4 cho preview, thumbnail, script, srt. Nhận URLs từ get_task_status.",
                    {**catalog.PROJECT,"name":catalog.TEXT,"kind":kinds((mcp_assets.KINDS if settings["history"] else ["photo","raw","sticker"]) if media else ["sticker"]),
                     "scope":kinds(["lan","named","quick"] if settings.get("internet") else ["lan"]),
                     "minutes":{"type":"integer","enum":[30,60,240]}})
        if settings.get("internet"):
            if settings.get("assets") and settings["images"] and settings["history"] and settings["projects"] and settings["control"]:
                action("open_quick_review","Mở Quick Tunnel riêng chỉ cho preview có OTP.",{"minutes":{"type":"integer","enum":[30,60,240]}})
                action("close_quick_review","Tắt Quick Tunnel xem trước.",{})
            add("get_internet_access_status","Cloudflare, độc lập với OpenAI Tunnel.",{},lambda a:dict(mcp_access.status(self.api),quick_review=self.quick.status()))
            action("enable_internet_access","Bật Named Tunnel có Cloudflare Access trên PC.",
                   {"minutes":{"type":"integer","enum":[30,60,240]}})
            action("disable_internet_access","Tắt Cloudflare, giữ OpenAI Tunnel.",{})
        if settings["control"] and settings["projects"]:
            action("prepare_media_analysis","Bổ sung cache thiếu bằng FFmpeg/Whisper local khi máy rảnh.",catalog.PROJECT)
            action("cancel_task","Hủy tác vụ chưa bắt đầu, dừng phân tích MCP hoặc đóng ZIP.",{"task_id":catalog.TEXT})
        if settings["control"] or settings["plans"] or settings.get("internet"):
            add("get_task_status","Theo dõi request_id. queued đang chờ tài nguyên, dùng lại request_id để theo dõi. Khi failed xem stage, error.code, retryable, suggested_action. Sticker kèm ảnh một lần. Để hiện widget gọi preview.tool với preview.arguments, chỉ dùng preview.legacy_arguments nếu client bắt buộc project_id.",
                {"request_id":catalog.TEXT,"include_preview":{"type":"boolean"}},
                lambda a:self.task_status(a,settings),optional={"include_preview"})

    def _db(self):
        self.home.mkdir(parents=True,exist_ok=True)
        db = sqlite3.connect(self.home/"actions.db")
        db.execute("CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, status TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS receipts (
            id TEXT PRIMARY KEY, action TEXT, signature TEXT, result TEXT)""")
        return db

    def _previous(self,key):
        with closing(self._db()) as db:
            return db.execute("""SELECT status,action,signature,result FROM actions
                LEFT JOIN receipts USING(id) WHERE id=?""",(key,)).fetchone()

    def receipt(self,key,settings):
        with self.lock:
            self.expire()
            if key in self.pending:
                return {"status":"pending_approval","expires":self.pending[key]["expires"]}
            if self.results.get(key,{}).get("expires",0)<=time.time():
                self.results.pop(key,None)
            row = self._previous(key)
            if not row:
                return {"status":"expired_or_unknown"}
            state,name,_,result = row
            permission = "internet" if name in NETWORK else "plans" if name=="submit_director_plan" else "control"
            if not settings.get(permission):
                raise ValueError("Thiếu quyền.")
            if state=="processing" and key not in self.tasks:
                state="interrupted_check_queue"
            stored = json.loads(result or "{}")
            if name in mcp_assets.JOBS|{"get_asset_url"}:
                shared = name in mcp_assets.SHARED_WRITES and stored.get("library")=="sticker"
                if not settings.get("assets") or not (shared or settings["projects"] and settings["images"]):
                    raise ValueError("Thiếu quyền tài nguyên.")
            stored.pop("url",None)  # pre-2.2 receipts may contain expired tunnel addresses
            if name in NETWORK and settings.get("internet") and state=="completed" and self.running():
                current = self.quick.status() if name in QUICK else mcp_access.status(self.api)
                stored["current_access"] = current
            return {"status":state, "action":name, **stored,
                    **self.results.get(key,{}),
                    **self.tasks.get(key,{}).get("progress",{})}

    def task_status(self, args, settings):
        key = args["request_id"]
        if "include_preview" in args and type(args["include_preview"]) is not bool:
            raise ValueError("include_preview phải là true hoặc false.")
        result = self.receipt(key,settings)
        if (result["status"] != "completed" or result.get("action") not in
                {"import_sticker","create_sticker","import_asset"} or not result.get("filename")
                or (result.get("preview") or {}).get("tool") != "get_asset_preview"):
            return result
        request = {"kind":"sticker","names":[result["filename"]]}
        result["preview"] = dict(tool="get_asset_preview",arguments=request,
            legacy_arguments=dict(request,project_id="__shared_stickers__"),
            hint="Gọi get_asset_preview để hiện widget. Chỉ dùng legacy_arguments nếu client bắt buộc project_id.")
        with self.lock:
            first = self.pending_previews.pop(key,False)
        if not args.get("include_preview",first):
            return result
        try:
            blocks = mcp_assets.preview(self.api,request,widget=False)["_mcp_content"]
        except Exception:
            result["preview"]["warning"] = "Không đọc được ảnh xem trước. Kiểm tra lại Kho Sticker."
            return result
        return {"_mcp_content":blocks,"structuredContent":result}

    def propose(self,action,args):
        with self.lock:
            self.expire()
            if not self.running():
                raise ValueError("Đã ngắt kết nối.")
            original = args
            shared = mcp_assets.is_shared(action,args)
            if shared:
                args = {k:v for k,v in args.items() if k != "project_id"}
            elif action in mcp_assets.SHARED_WRITES:
                if not args.get("project_id") or not all(self.rpc.effective.get(k) for k in ("projects","images")):
                    raise ValueError("Cần project_id và quyền đọc project, ảnh.")
            key = hashlib.sha256(args["idempotency_key"].encode()).hexdigest()
            signature = plans.digest([action,args])
            old = self._previous(key)
            if old:
                if signature!=old[2] and not (shared and plans.digest([action,original])==old[2]):
                    raise ValueError("Mã đã dùng cho nội dung khác hoặc phiên bản cũ.")
                return {"request_id":key,"status":old[0],"replayed":True}
            if key in self.pending:
                if self.pending[key]["signature"]!=signature:
                    raise ValueError("Mã yêu cầu trùng.")
            else:
                if len(self.pending)>=10:
                    raise ValueError("Đã có 10 yêu cầu chờ.")
                project = args.get("project_id")
                preview = {}
                if self.autonomous and action in AUTO_SCOPES and not self.automatic(action):
                    raise ValueError("Thiếu quyền trong phiên MCP.")
                if action=="submit_production_bundle":
                    root = managed.check_project_access(project)
                    record = plans.prepare(root,args["plan"])
                    if not isinstance(args["options"],dict) or "plan_id" in args["options"] or args["options"].get("production_mode","director")!="director":
                        raise ValueError("Gói sản xuất chỉ nhận director và plan mới.")
                    opts = dict(args["options"],production_mode="director",plan_id=record["plan_id"])
                    if managed.ASSET_OPTIONS.intersection(opts) and not self.rpc.effective.get("assets"):
                        raise ValueError("Cần quyền tài nguyên ảnh và sticker.")
                    managed.validate_options(opts)
                    preview = production.preview(self.api,project,opts,record["plan"])
                    preview["plan_id"]=record["plan_id"]
                elif action in mcp_assets.JOBS:
                    mcp_assets.validate(self.api,action,args)
                    if action=="import_sticker":
                        preview["attachment_mode"] = self.settings.get("attachment_mode","strict")
                elif action=="get_asset_url":
                    path=mcp_assets.path_for(self.api,project,args["kind"],args["name"])
                    preview={"size":path.stat().st_size,"updated":path.stat().st_mtime_ns}
                elif action in QUICK:
                    if action=="open_quick_review":
                        mcp_review.email()
                    preview=self.quick.status()
                elif action in NETWORK:
                    if not mcp_access.policy():
                        raise ValueError("Chưa cấu hình Named Tunnel và Cloudflare Access.")
                    preview = mcp_access.status(self.api)
                    preview["host"] = mcp_access.policy()[0]
                elif action=="prepare_media_analysis":
                    managed.check_project_access(project)
                elif action=="cancel_task":
                    task = self.tasks.get(args["task_id"], {})
                    if task.get("action") not in ("prepare_media_analysis","download_asset_bundle") and task.get("progress",{}).get("status") != "queued":
                        raise ValueError("Không còn tác vụ phân tích.")
                else:
                    project = managed.validate_action(self.api,action,args) or project
                    if action=="start_batch_production":
                        previews = []
                        digests = []
                        for j in args["jobs"]:
                            pv = production.preview(self.api, j["project_id"], j["options"])
                            previews.append({"project_id": j["project_id"], "config_digest": pv["config_digest"], "warnings": pv.get("warnings") or []})
                            digests.append(pv["config_digest"])
                        bd = plans.digest(digests)
                        if "expected_config_digest" in args and args["expected_config_digest"] != bd:
                            raise ValueError("Nguồn, cấu hình hoặc thứ tự lô đã thay đổi. Xem lại đề xuất trước khi chạy.")
                        preview = {"count": len(previews), "jobs": previews, "batch_digest": bd, "config_digest": bd}
                    if action=="start_production_job" and hasattr(self.api,"api_get_pipeline_defaults"):
                        preview = production.preview(self.api,project,args["options"])
                        if "expected_config_digest" in args and args["expected_config_digest"] != preview["config_digest"]:
                            raise ValueError("Cấu hình hoặc nguồn đã thay đổi. Gọi lại preview_production trước khi chạy.")
                    if action=="submit_director_plan" and args["plan"].get("schema_version","1.0")!="1.0":
                        obj = plans.prepare(managed.check_project_access(project),args["plan"])
                        preview = {"plan_id":obj["plan_id"]}
                label = {"submit_production_bundle":"Lưu kế hoạch và chạy video","enable_internet_access":"Bật truy cập Internet","disable_internet_access":"Tắt truy cập Internet",
                         "prepare_media_analysis":"Phân tích nguyên liệu trên máy","cancel_task":"Dừng phân tích"}
                label.update(import_asset="Nhập tệp Internet vào project hoặc thư viện",extract_best_photos="Tách thêm ảnh (có thể gửi AI)",create_sticker="Tạo sticker chung",
                             import_sticker="Nhập ảnh ChatGPT vào thư viện chung",enhance_photo="Thay đổi ảnh đã tách",
                             download_asset_bundle="Tạo ZIP trên LAN",get_asset_url="Cấp link tạm",
                             open_quick_review="Mở Quick Tunnel xem trước có OTP",close_quick_review="Đóng Quick Tunnel xem trước")
                self.pending[key] = dict(action=action,label=managed.ACTIONS.get(action,label.get(action)),args=args,
                                         project=project,signature=signature,preview=preview,
                                         id=secrets.token_hex(16),expires=time.time()+300)
                item = self.pending[key]
                item.update(key=key,session_id=self.session_id,start=time.monotonic(),mode="manual")
                auto = self.automatic(action)
                if auto or self._trusted(action,args,preview):
                    item["mode"] = "autonomous" if auto else "trusted"
                    item["trusted"] = not auto
                    try:
                        if auto and project:
                            managed.check_project_access(project, require_cloud_media_allowed=True)
                        if auto and action == "start_batch_production":
                            for j in args["jobs"]:
                                managed.check_project_access(j["project_id"], require_cloud_media_allowed=True)
                        # Coalesce accidental retries with a new transport key. Only identical
                        # production inputs in this session, including the resolved config.
                        fingerprint = None
                        if auto and action in {"start_production_job","start_batch_production","submit_production_bundle","retry_failed_job"}:
                            now = time.monotonic()
                            self.submissions = {k:v for k,v in self.submissions.items() if v[1]>now}
                            # Disk space and warnings are observations, not command identity.
                            fingerprint = plans.digest([action,preview.get("config_digest"),
                                                        {k:v for k,v in args.items() if k not in {"idempotency_key","expected_config_digest"}}])
                            if fingerprint in self.submissions:
                                prior,_ = self.submissions[fingerprint]
                                self.record(action,"duplicate",item)
                                return {"request_id":prior,"status":self._previous(prior)[0],"replayed":True}
                        self.record(action,"authorized",item,required=True)
                        self.decide(item["id"],True)
                        if fingerprint:
                            self.submissions[fingerprint]=(key,time.monotonic()+60)
                    finally:
                        self.pending.pop(key,None)
                    response = {"status":self._previous(key)[0],"request_id":key,"trusted":not auto,
                                "autonomous":bool(auto)}
                    if action in {"start_production_job","start_batch_production","submit_production_bundle"}:
                        jobs = json.loads(self._previous(key)[3] or "{}").get("jobs", [])
                        response["jobs"] = [catalog.pick(j, {"job_id","log_id"}) for j in jobs if isinstance(j,dict)]
                    return response
            return {"status":"pending_approval","request_id":key,"expires":self.pending[key]["expires"],
                    "message":"Chưa chạy. Duyệt trong 5 phút tại 🔌 ChatGPT."}

    def _finish(self,key,item,status,result):
        if isinstance(result,dict) and self.running() and item.get("session_id")==self.session_id:
            if status == "completed" and result.get("preview"):
                self.pending_previews[key] = True
                if len(self.pending_previews)>64:
                    self.pending_previews.pop(next(iter(self.pending_previews)))
            if result.get("urls"):
                self.results[key]=result
        safe = catalog.pick(result, {"photo_count","new_count","reserve_count","skipped_count","selection","id","filename","effect","expires","plan_id","jobs","kind","clip_count","cancel_requested","width","height","frames","preview","background"}) if isinstance(result,dict) else {}
        if mcp_assets.is_shared(item["action"],item["args"]):
            safe["library"] = "sticker"
        if status == "completed" and item["action"] == "import_sticker":
            safe["source"] = catalog.pick(result["source"], {"attachment_mode","provider","dynamic","redirects"})
            item["audit_context"] = safe["source"]
        if status in {"failed","cancelled"} and result.get("error"):
            safe.update(catalog.pick(result,{"stage","error","diagnostics"}))
        with closing(self._db()) as db, db:
            db.execute("UPDATE actions SET status=? WHERE id=?",(status,key))
            db.execute("UPDATE receipts SET result=? WHERE id=?",(json.dumps(safe),key))
        self.tasks.pop(key,None)
        self.record(item["action"],status,item)

    def _background(self,key,item,task):
        status,result = "failed",{}
        owns_analysis = owns_sticker = False
        action = item["action"]
        task.update(stage="check_resources",started=time.monotonic())
        try:
            if task["cancel"].is_set() or task["session"].is_set():
                raise ValueError("Đã dừng.")
            if action in mcp_assets.JOBS or action == "prepare_media_analysis":
                group = mcp_assets.resource_group(action, item["args"])
                while not task["cancel"].is_set() and not task["session"].is_set():
                    if group == "light":
                        break
                    if group == "sticker":
                        owns_sticker = self.sticker_lock.acquire(blocking=False)
                        if owns_sticker:
                            break
                        task["progress"] = {"status":"queued", "waiting_for":"sticker"}
                        task["cancel"].wait(.2)
                        continue
                    with self.api.PIPELINE_LOCK:
                        if not self.api.PIPELINE_STATE["running"] and self.api.MCP_ANALYSIS_IDLE.is_set():
                            self.api.MCP_ANALYSIS_IDLE.clear()
                            owns_analysis = True
                            break
                    task["progress"] = {"status":"queued", "waiting_for":"machine"}
                    task["cancel"].wait(.2)
                if task["cancel"].is_set() or task["session"].is_set():
                    raise ValueError("Đã dừng.")
                task["progress"] = {}
            if action in mcp_assets.JOBS:
                task["stage"] = action
                result = mcp_assets.run(self,item,task)
                if action == "import_sticker":
                    result["source"] = task.get("diagnostics", {})
                if action in {"create_sticker","import_sticker","import_asset"} and result.get("id"):
                    result["preview"] = {"tool":"get_asset_preview","arguments":{
                        "kind":"sticker","names":[result["filename"]]}}
            elif item["action"] in NETWORK:
                # Never acquire bridge.lock inside this section. Stop invalidates the
                # session first and drains network actions before a new connection.
                task["stage"]=item["action"]
                with self.network_lock:
                    if task["session"].is_set():
                        raise ValueError("Đã đóng phiên.")
                    minutes = item["args"].get("minutes",60)
                    if item["action"] in QUICK:
                        result = self.quick.start(minutes) if item["action"]=="open_quick_review" else self.quick.stop()
                    else:
                        result = mcp_access.change(self.api,item["action"]=="enable_internet_access",
                                                   minutes,bridge=self,session=task["session"])
            else:
                import longform_vlog as lf
                with self.api.PIPELINE_LOCK:
                    self.api.MCP_ANALYSIS_CANCEL.clear()
                    if task["cancel"].is_set():
                        self.api.MCP_ANALYSIS_CANCEL.set()
                    task["cancel"]=self.api.MCP_ANALYSIS_CANCEL
                task["stage"]="prepare_media_analysis"
                root = managed.check_project_access(item["project"])
                def progress(done,total,_text):
                    task["progress"]={"done":done,"total":total}
                media = lf.collect_ordered_raw_clips(root/"02_video_tho")
                if not media or any(not Path(m["abs_path"]).resolve().is_relative_to(root) for m in media):
                    raise ValueError("Nguồn không hợp lệ.")
                data = lf.analyze_project_media_intel(media,cache_dir=root/"04_workspace",progress_cb=progress,
                                                      cancel_event=task["cancel"],complete_profiles=True)
                result = {"clip_count":len(data)}
            if task["cancel"].is_set() or task["session"].is_set():
                raise ValueError("Đã dừng.")
            status="completed"
        except Exception as exc:
            status="cancelled" if task["cancel"].is_set() or task["session"].is_set() else "failed"
            result=failure(task,exc)
            item["audit_context"]=dict(stage=result["stage"],error_code=result["error"]["code"],
                exception=type(exc.__cause__ or exc).__name__,trace=task["trace"],
                **catalog.pick(result["diagnostics"],{"host","http_status","bytes_received","redirects","provider","policy_version","dynamic","attachment_mode"}))
        finally:
            if owns_analysis:
                self.api.MCP_ANALYSIS_IDLE.set()
            if owns_sticker:
                self.sticker_lock.release()
            with self.lock:
                self._finish(key,item,status,result)

    def decide(self,uid,approve,remote=False):
        with self.lock:
            self.expire()
            match=next(((k,v) for k,v in self.pending.items() if v["id"]==uid),None)
            if not match or not self.running():
                raise ValueError("Yêu cầu hết hạn hoặc đã xử lý.")
            key,item=match
            action,args = item["action"],dict(item["args"])
            if remote and (action not in REMOTE or not self.settings.get("remote")):
                raise ValueError("Chỉ duyệt trên PC.")
            if approve and action in QUICK and any(t["action"] in NETWORK for t in self.tasks.values()):
                raise ValueError("Đợi thao tác mạng hoàn tất.")
            if approve and action in NETWORK-QUICK:
                if not mcp_access.policy() or item["preview"]["host"]!=mcp_access.policy()[0] or any(
                        t["action"] in NETWORK for t in self.tasks.values()):
                    raise ValueError("Kiểm tra lại host và trạng thái Cloudflare.")
            with closing(self._db()) as db,db:
                db.execute("INSERT INTO actions VALUES (?,?)",(key,"processing"))
                initial = {"library":"sticker"} if mcp_assets.is_shared(action,args) else {}
                db.execute("INSERT INTO receipts VALUES (?,?,?,?)",(key,action,item["signature"],json.dumps(initial)))
            del self.pending[key]
            if approve and (action in NETWORK|mcp_assets.JOBS or action=="prepare_media_analysis"):
                task=dict(action=action,cancel=threading.Event(),progress={},session=self.closed)
                self.tasks[key]=task
                threading.Thread(target=self._background,args=(key,item,task),daemon=True).start()
                self.note="Đã bắt đầu xử lý nền."
                return
            state,result="denied",{}
            try:
                if approve:
                    state="failed_check_queue"
                    if action=="get_asset_url":
                        path=mcp_assets.path_for(self.api,item["project"],args["kind"],args["name"])
                        if item["preview"]!={"size":path.stat().st_size,"updated":path.stat().st_mtime_ns}:
                            raise ValueError("Tệp đã thay đổi.")
                        result=self.issue_link(item["project"],args["kind"],path,args["minutes"],args["scope"],
                                               self.grant["expires"] if item.get("trusted") else None)
                    elif action=="submit_production_bundle":
                        root = managed.check_project_access(item["project"])
                        record = plans.prepare(root,args["plan"])
                        opts = dict(args["options"],production_mode="director",plan_id=record["plan_id"])
                        digest = item["preview"]["config_digest"]
                        if production.preview(self.api,item["project"],opts,record["plan"])["config_digest"]!=digest:
                            raise ValueError("Nguồn hoặc cấu hình đã thay đổi.")
                        result = plans.save(root,record)
                        jobs=managed.execute(self.api,"start_production_job",
                                      dict(project_id=item["project"],options=opts,_config_digest=digest))
                        result["jobs"]=jobs.get("jobs",[])
                    elif action=="cancel_task":
                        task = self.tasks.get(args["task_id"])
                        if not task:
                            raise ValueError("Tác vụ đã kết thúc.")
                        task["cancel"].set()
                        result={"cancel_requested":True}
                    else:
                        if action=="submit_director_plan" and item["preview"]:
                            record=plans.prepare(managed.check_project_access(item["project"]),args["plan"])
                            if record["plan_id"]!=item["preview"]["plan_id"]:
                                raise ValueError("Đầu vào đã đổi.")
                            args["_record"]=record
                        if action=="start_production_job" and item["preview"]:
                            args["_config_digest"]=item["preview"]["config_digest"]
                        if action=="start_batch_production" and item["preview"]:
                            args["_batch_digest"]=item["preview"]["batch_digest"]
                        result=managed.execute(self.api,action,args)
                    state="accepted"
                self.note="Đã gửi lệnh tới app." if approve else "Đã từ chối."
            finally:
                self._finish(key,item,state,result)
