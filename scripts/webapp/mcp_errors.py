"""Safe MCP task errors. Never echo exception text, URLs, paths or request payloads."""
import time
import traceback


class TaskError(ValueError):
    def __init__(self, code, message, hint="", retryable=False):
        super().__init__(message)
        self.details = dict(code=code, message=message, retryable=retryable,
                            suggested_action=hint or "Kiểm tra lại dữ liệu và nhật ký trên máy.")


def failure(task, exc):
    stage = task["stage"]
    if task["session"].is_set():
        problem = TaskError("SESSION_REVOKED", "Phiên MCP đã đóng.")
    elif task["cancel"].is_set():
        problem = TaskError("CANCELLED", "Tác vụ đã dừng theo yêu cầu.")
    elif isinstance(exc, TaskError):
        problem = exc
    elif isinstance(exc, OSError) and exc.errno == 28:
        problem = TaskError("STORAGE_FULL", "Ổ đĩa không đủ dung lượng.")
    elif stage in ("save_sticker","apply_effect"):
        problem = TaskError("STICKER_SAVE_FAILED", "Không lưu được sticker hoặc hiệu ứng.")
    elif isinstance(exc, PermissionError):
        problem = TaskError("ACCESS_DENIED", "Không đủ quyền với project hoặc tệp.")
    elif stage == "create_sticker":
        problem = TaskError("STICKER_CREATE_FAILED", "Không tạo được sticker.")
    elif "tunnel" in stage or "internet_access" in stage or "quick_review" in stage:
        problem = TaskError("TUNNEL_FAILED", "Thao tác Cloudflare thất bại.",
                            "Kiểm tra cloudflared, cấu hình truy cập và trạng thái tunnel.")
    else:
        problem = TaskError("TASK_FAILED", "Tác vụ chưa hoàn thành ở bước " + stage + ".")
    # Frame names and line numbers only. Never persist locals, source lines or signed URLs.
    task["trace"] = " > ".join(f"{frame.name}:{frame.lineno}" for frame in
                              traceback.extract_tb(exc.__traceback__, limit=-6))
    details = dict(task.get("diagnostics", {}), elapsed_ms=int((time.monotonic()-task["started"])*1000))
    return dict(stage=stage, error=problem.details, diagnostics=details)
