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
from . import mcp_access

REMOTE = {"submit_director_plan","start_production_job","stop_after_current","resume_queue","set_resource_mode"}
NETWORK = {"enable_internet_access","disable_internet_access"}


class Tasks:
    def register_tools(self,add,settings,propose):
        def action(name,desc,extra):
            fields = {"machine_id":{"type":"string","enum":[settings["machine_id"]]},
                      "idempotency_key":catalog.TEXT, **extra}
            def submit(a):
                if a["machine_id"]!=settings["machine_id"]:
                    raise ValueError("Sai máy.")
                return propose(name,a)
            add(name,desc + " Cần phê duyệt.",fields,submit,True)
        if settings.get("internet"):
            add("get_internet_access_status","Cloudflare, độc lập với OpenAI Tunnel.",{},lambda a:mcp_access.status(self.api))
            action("enable_internet_access","Bật Named Tunnel có Cloudflare Access trên PC.",
                   {"minutes":{"type":"integer","enum":[30,60,240]}})
            action("disable_internet_access","Tắt Cloudflare, giữ OpenAI Tunnel.",{})
        if settings["control"] and settings["projects"]:
            action("prepare_media_analysis","Bổ sung cache thiếu bằng FFmpeg/Whisper local khi máy rảnh.",catalog.PROJECT)
            action("cancel_task","Hủy phân tích MCP trên máy.",{"task_id":catalog.TEXT})
        if settings["control"] or settings["plans"] or settings.get("internet"):
            add("get_task_status","Theo dõi duyệt, ID tác vụ, tiến độ hoặc kết quả theo request_id.",
                {"request_id":catalog.TEXT},lambda a:self.receipt(a["request_id"],settings))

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
            row = self._previous(key)
            if not row:
                return {"status":"expired_or_unknown"}
            state,name,_,result = row
            permission = "internet" if name in NETWORK else "plans" if name=="submit_director_plan" else "control"
            if not settings.get(permission):
                raise ValueError("Thiếu quyền.")
            if state=="processing" and key not in self.tasks:
                state="interrupted_check_queue"
            return {"status":state, "action":name, **json.loads(result or "{}"),
                    **self.tasks.get(key,{}).get("progress",{})}

    def propose(self,action,args):
        with self.lock:
            self.expire()
            if not self.running():
                raise ValueError("Đã ngắt kết nối.")
            key = hashlib.sha256(args["idempotency_key"].encode()).hexdigest()
            signature = plans.digest([action,args])
            old = self._previous(key)
            if old:
                if signature!=old[2]:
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
                if action in NETWORK:
                    if not mcp_access.policy():
                        raise ValueError("Chưa cấu hình Named Tunnel và Cloudflare Access.")
                    preview = mcp_access.status(self.api)
                    preview["host"] = mcp_access.policy()[0]
                elif action=="prepare_media_analysis":
                    managed.check_project_access(project)
                elif action=="cancel_task":
                    if self.tasks.get(args["task_id"],{}).get("action")!="prepare_media_analysis":
                        raise ValueError("Không còn tác vụ phân tích.")
                else:
                    project = managed.validate_action(self.api,action,args) or project
                    if action=="start_production_job" and hasattr(self.api,"api_get_pipeline_defaults"):
                        preview = production.preview(self.api,project,args["options"])
                    if action=="submit_director_plan" and args["plan"].get("schema_version","1.0")!="1.0":
                        obj = plans.prepare(managed.check_project_access(project),args["plan"])
                        preview = {"plan_id":obj["plan_id"]}
                label = {"enable_internet_access":"Bật truy cập Internet","disable_internet_access":"Tắt truy cập Internet",
                         "prepare_media_analysis":"Phân tích nguyên liệu trên máy","cancel_task":"Dừng phân tích"}
                self.pending[key] = dict(action=action,label=managed.ACTIONS.get(action,label.get(action)),args=args,
                                         project=project,signature=signature,preview=preview,
                                         id=secrets.token_hex(16),expires=time.time()+300)
            return {"status":"pending_approval","request_id":key,"expires":self.pending[key]["expires"],
                    "message":"Chưa chạy. Duyệt trong 5 phút tại 🔌 ChatGPT."}

    def _finish(self,key,item,status,result):
        safe = catalog.pick(result, {"plan_id","jobs","url","kind","clip_count","cancel_requested"}) if isinstance(result,dict) else {}
        with closing(self._db()) as db, db:
            db.execute("UPDATE actions SET status=? WHERE id=?",(status,key))
            db.execute("UPDATE receipts SET result=? WHERE id=?",(json.dumps(safe),key))
        self.tasks.pop(key,None)
        self.audit.log(tool=status+"."+item["action"],project_id=item["project"],ok=status in {"accepted","completed"},duration_ms=0)

    def _background(self,key,item,task):
        status,result = "failed",{}
        try:
            if item["action"] in NETWORK:
                result = mcp_access.change(self.api,item["action"]=="enable_internet_access",item["args"].get("minutes",60))
            else:
                import longform_vlog as lf
                with self.api.PIPELINE_LOCK:
                    if self.api.PIPELINE_STATE["running"]:
                        raise ValueError("Máy đã bắt đầu render.")
                    self.api.MCP_ANALYSIS_IDLE.clear()
                    self.api.MCP_ANALYSIS_CANCEL.clear()
                    if task["cancel"].is_set():
                        self.api.MCP_ANALYSIS_CANCEL.set()
                    task["cancel"]=self.api.MCP_ANALYSIS_CANCEL
                root = managed.check_project_access(item["project"])
                def progress(done,total,_text):
                    task["progress"]={"done":done,"total":total}
                media = lf.collect_ordered_raw_clips(root/"02_video_tho")
                if not media or any(not Path(m["abs_path"]).resolve().is_relative_to(root) for m in media):
                    raise ValueError("Nguồn không hợp lệ.")
                data = lf.analyze_project_media_intel(media,cache_dir=root/"04_workspace",progress_cb=progress,
                                                      cancel_event=task["cancel"],complete_profiles=True)
                result = {"clip_count":len(data)}
            status="cancelled" if task["cancel"].is_set() else "completed"
        except Exception:
            status="cancelled" if task["cancel"].is_set() else "failed"
        finally:
            if item["action"]=="prepare_media_analysis":
                self.api.MCP_ANALYSIS_IDLE.set()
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
            if approve and action=="prepare_media_analysis":
                if self.api.api_pipeline_status()["running"] or any(t["action"]==action for t in self.tasks.values()):
                    raise ValueError("Chờ máy kết thúc render hoặc phân tích.")
            if approve and action in NETWORK:
                if not mcp_access.policy() or item["preview"]["host"]!=mcp_access.policy()[0] or any(
                        t["action"] in NETWORK for t in self.tasks.values()):
                    raise ValueError("Kiểm tra lại host và trạng thái Cloudflare.")
            with closing(self._db()) as db,db:
                db.execute("INSERT INTO actions VALUES (?,?)",(key,"processing"))
                db.execute("INSERT INTO receipts VALUES (?,?,?,?)",(key,action,item["signature"],"{}"))
            del self.pending[key]
            if approve and (action in NETWORK or action=="prepare_media_analysis"):
                task=dict(action=action,cancel=threading.Event(),progress={})
                self.tasks[key]=task
                threading.Thread(target=self._background,args=(key,item,task),daemon=True).start()
                self.note="Đã bắt đầu xử lý nền."
                return
            state,result="denied",{}
            try:
                if approve:
                    state="failed_check_queue"
                    if action=="cancel_task":
                        self.tasks[args["task_id"]]["cancel"].set()
                        result={"cancel_requested":True}
                    else:
                        if action=="submit_director_plan" and item["preview"]:
                            record=plans.prepare(managed.check_project_access(item["project"]),args["plan"])
                            if record["plan_id"]!=item["preview"]["plan_id"]:
                                raise ValueError("Đầu vào đã đổi.")
                            args["_record"]=record
                        if action=="start_production_job" and item["preview"]:
                            args["_config_digest"]=item["preview"]["config_digest"]
                        result=managed.execute(self.api,action,args)
                    state="accepted"
                self.note="Đã gửi lệnh tới app." if approve else "Đã từ chối."
            finally:
                self._finish(key,item,state,result)
