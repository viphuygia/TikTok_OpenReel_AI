from __future__ import annotations

import json
import time
import subprocess
from pathlib import Path
from typing import Any, Callable, TypedDict

import requests


DEFAULT_GEMINI_EFFORT_BUDGET: dict[str, int] = {
    "low": 512,
    "medium": 2048,
    "high": 8192,
}


class AIProviderError(RuntimeError):
    """Structured error raised by unified AI providers with HTTP-compatible status code."""

    def __init__(self, detail: str, status_code: int = 502) -> None:
        super().__init__(detail)
        self.detail = str(detail)
        self.status_code = int(status_code)


class ProviderResult(TypedDict, total=False):
    response: str
    provider: str
    model: str
    reported_model: str
    reported_effort: str
    usage: Any
    image_count: int
    duration_sec: float | None
    duration_seconds: float | None
    conversation_id: str | None


def call_agy_provider(
    prompt: str,
    *,
    executable: str | None,
    cwd: str | Path,
    model: str | None = None,
    effort: str | None = None,
    mode: str = "auto",
    disable_slash_commands: bool = False,
    timeout: int = 300,
    valid_efforts: tuple[str, ...] | set[str] = (),
) -> ProviderResult:
    """Execute Antigravity CLI (`agy`) and parse its JSON event stream into a ProviderResult."""
    if not executable:
        raise AIProviderError(
            "Không tìm thấy Antigravity CLI (`agy.exe`) trên máy. Hãy cài đặt Antigravity CLI hoặc dùng Gemini API Key.",
            status_code=400,
        )

    use_stdin = len(prompt) > 6000
    cmd: list[str] = [executable]
    if use_stdin:
        cmd.extend(["--input-format", "text"])
    else:
        cmd.extend(["-p", prompt])
    cmd.extend([
        "--output-format",
        "stream-json",
        "--mode",
        mode,
        "--dangerously-skip-permissions",
        "--print-timeout",
        f"{timeout}s",
    ])
    model_clean = model.strip() if model else ""
    if model_clean in ("gemini-3.8-flash-medium", "gemini-3.8-flash-high"):
        model_clean = "gemini-4-hydrogen-medium"
    if model_clean:
        cmd.extend(["--model", model_clean])
    has_effort_suffix = any(model_clean.endswith(f"-{lvl}") for lvl in valid_efforts)
    if effort and effort.strip() in valid_efforts and not has_effort_suffix:
        cmd.extend(["--effort", effort.strip()])
    if disable_slash_commands:
        cmd.append("--disable-slash-commands")

    run_io: dict[str, Any] = {"input": prompt} if use_stdin else {"stdin": subprocess.DEVNULL}
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 20,
            **run_io,
        )
    except subprocess.TimeoutExpired as exc:
        raise AIProviderError(
            f"Antigravity CLI vượt quá thời gian chờ ({timeout}s).",
            status_code=504,
        ) from exc

    result_payload: dict[str, Any] | None = None
    last_text_deltas: list[str] = []
    for raw_line in (proc.stdout or "").splitlines():
        raw_line = raw_line.strip()
        if not raw_line.startswith("{"):
            continue
        try:
            ev = json.loads(raw_line)
        except Exception:
            continue
        if ev.get("event") == "step_update":
            su = ev.get("step_update") or {}
            if su.get("step_type") == "agent_response" and su.get("text_delta"):
                last_text_deltas.append(str(su["text_delta"]))
        elif ev.get("event") == "result" and isinstance(ev.get("result"), dict):
            result_payload = ev["result"]

    if proc.returncode != 0 and not result_payload:
        err = (proc.stderr or proc.stdout or "").strip()[:500]
        raise AIProviderError(f"Antigravity CLI lỗi (code {proc.returncode}): {err}", status_code=502)

    if result_payload and result_payload.get("status") not in (None, "SUCCESS"):
        raise AIProviderError(
            f"Antigravity CLI thất bại ({result_payload.get('status')}): {result_payload.get('error') or result_payload}",
            status_code=502,
        )

    response_text = ""
    duration_sec = None
    if result_payload:
        response_text = str(result_payload.get("response") or "").strip()
        duration_sec = result_payload.get("duration_seconds")
    if not response_text:
        response_text = "".join(last_text_deltas).strip()
    if "[agy] print timeout" in (proc.stdout or "") and not response_text:
        raise AIProviderError("Antigravity CLI hết thời gian chờ xử lý.", status_code=504)

    return {
        "response": response_text,
        "provider": "agy_cli",
        "model": model_clean,
        "duration_seconds": duration_sec,
        "duration_sec": duration_sec,
        "conversation_id": result_payload.get("conversation_id") if result_payload else None,
        "usage": result_payload.get("usage") if result_payload else None,
    }


def call_gemini_api_provider(
    parts: list[dict[str, Any]],
    *,
    api_key: str,
    model: str = "gemini-2.5-flash",
    effort: str = "medium",
    effort_budgets: dict[str, int] | None = None,
    response_mime_type: str | None = None,
    timeout: int = 120,
) -> ProviderResult:
    """Call Gemini REST generateContent endpoint directly and return normalized response + usage."""
    key = api_key.strip()
    if not key:
        raise AIProviderError(
            "Chưa nhập Gemini API Key. Hãy bấm vào badge AI trên Header để nhập key hoặc dùng Antigravity (/hoc-phong-cach, /dung-tiktok).",
            status_code=400,
        )
    budgets = effort_budgets or DEFAULT_GEMINI_EFFORT_BUDGET
    model_id = (model or "gemini-2.5-flash").strip()
    effort_key = effort if effort in budgets else "medium"

    gen_cfg: dict[str, Any] = {"temperature": 0.4}
    if response_mime_type:
        gen_cfg["responseMimeType"] = response_mime_type
    if any(tag in model_id for tag in ("2.5", "3")):
        gen_cfg["thinkingConfig"] = {"thinkingBudget": budgets[effort_key]}

    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={key}"
    resp = requests.post(
        endpoint,
        json={"contents": [{"parts": parts}], "generationConfig": gen_cfg},
        headers={"Content-Type": "application/json"},
        timeout=timeout,
    )
    if resp.status_code >= 400:
        try:
            err_msg = resp.json().get("error", {}).get("message") or resp.text[:300]
        except Exception:
            err_msg = resp.text[:300]
        raise AIProviderError(f"Gemini API lỗi ({resp.status_code}): {err_msg}", status_code=502)

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise AIProviderError(f"Gemini không trả về nội dung: {data}", status_code=502)
    out_parts = candidates[0].get("content", {}).get("parts") or []
    texts = [p.get("text", "") for p in out_parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
    if not texts:
        texts = [p.get("text", "") for p in out_parts if isinstance(p, dict) and p.get("text")]
    result = "\n".join(texts).strip()
    if not result:
        raise AIProviderError("Gemini trả về phản hồi rỗng.", status_code=502)

    return {
        "response": result,
        "provider": "gemini_api",
        "model": model_id,
        "reported_model": model_id,
        "reported_effort": effort_key,
        "usage": data.get("usageMetadata"),
    }


def call_configured_cli_providers(
    prompt: str,
    *,
    cfg: dict[str, Any],
    codex_caller: Callable[..., dict[str, Any]],
    agy_caller: Callable[..., dict[str, Any]],
    images: tuple[Path, ...] = (),
    schema: dict[str, Any] | None = None,
    codex_prompt: str | None = None,
    stage: str = "other",
    retry: bool = False,
    check_cancel: Callable[[], None] | None = None,
    record_call: Callable[..., dict[str, Any]] | None = None,
    log_cb: Callable[[str], None] | None = None,
    extra_catch_errors: tuple[type[BaseException], ...] = (),
    **options: Any,
) -> dict[str, Any]:
    """Run primary configured AI CLI provider with automatic fallback and trace logging."""
    selected = "codex" if cfg.get("ai_provider") == "codex" else "agy"
    providers = [selected]
    if cfg.get("ai_provider_fallback"):
        providers.append("agy" if selected == "codex" else "codex")

    caught: tuple[type[BaseException], ...] = (AIProviderError, RuntimeError, ValueError, OSError, *extra_catch_errors)
    last_error: BaseException | None = None

    for provider in providers:
        model = str((cfg.get("codex_model") if provider == "codex" else options.get("model") or cfg.get("agy_model")) or "").strip()
        effort = str((cfg.get("codex_effort") if provider == "codex" else options.get("effort") or cfg.get("agy_effort")) or "")
        if "_mcp_calls_remaining" in cfg:
            if cfg["_mcp_calls_remaining"]<=0:
                raise AIProviderError("Đã hết số lượt gọi CLI được cấp cho job.")
            cfg["_mcp_calls_remaining"]-=1
        started = time.monotonic()
        attempt = {"retry": retry, "fallback_from": selected if provider != selected else ""}
        if check_cancel is not None:
            check_cancel()
        try:
            if provider == "codex":
                result = codex_caller(
                    codex_prompt or prompt,
                    images=images,
                    schema=schema,
                    model=str(cfg.get("codex_model") or "").strip(),
                    effort=str(cfg.get("codex_effort") or ""),
                    timeout=int(options.get("timeout") or 240),
                )
            else:
                agy_options = {
                    **options,
                    "model": options.get("model") or cfg.get("agy_model"),
                    "effort": options.get("effort") or cfg.get("agy_effort"),
                }
                agy_prompt = prompt
                if images:
                    agy_prompt += "\nẢnh đại diện đã chuẩn bị: " + ", ".join(str(Path(path).resolve()) for path in images)
                result = agy_caller(agy_prompt, **agy_options)
                result = dict(result)
                result.update(provider="agy_cli", model=agy_options["model"] or "", image_count=len(images))
            if not str(result.get("response") or "").strip():
                raise RuntimeError("AI CLI không trả lời.")
        except caught as exc:
            last_error = exc
            reason = str(getattr(exc, "detail", exc))[:180]
            if record_call is not None:
                record_call(
                    stage,
                    provider + "_cli",
                    model=model,
                    effort=effort,
                    status="error",
                    duration_ms=int((time.monotonic()-started)*1000),
                    reason=reason,
                    image_count=len(images),
                    **attempt,
                )
            if log_cb is not None:
                log_cb(f"[AI] {provider}_cli lỗi · {reason}")
            continue

        entry: dict[str, Any] | None = None
        if record_call is not None:
            entry = record_call(
                stage,
                result["provider"],
                model=result.get("model") or model,
                effort=result.get("reported_effort") or effort,
                duration_ms=int((time.monotonic()-started)*1000),
                reported_model=result.get("reported_model") or None,
                reported_effort=result.get("reported_effort") or None,
                usage=result.get("usage"),
                image_count=result.get("image_count", 0),
                **attempt,
            )
        if log_cb is not None:
            prov_label = entry["provider"] if entry else result.get("provider", provider + "_cli")
            img_cnt = entry["image_count"] if entry else result.get("image_count", 0)
            log_cb(
                f"[AI] {prov_label} · {img_cnt} ảnh"
                + (f" · dự phòng từ {selected}" if provider != selected else "")
            )
        return result

    raise AIProviderError(
        str(getattr(last_error, "detail", last_error) or "AI CLI không phản hồi."),
        status_code=502,
    )
