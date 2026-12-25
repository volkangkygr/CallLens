import logging
import re
from datetime import datetime

logger = logging.getLogger("uvicorn.error")

_GEMINI_FIELD_SAFE = re.compile(r"[^0-9A-Za-z_.:+-]+")


def _local_time_prefix() -> str:
    return datetime.now().astimezone().strftime("[%H:%M:%S]")


def format_duration_s(duration_ms: int) -> str:
    return f"{duration_ms / 1000:.1f}s"


def _emit_pipeline_log(parts: list[str]) -> None:
    logger.info(f"{_local_time_prefix()} {' '.join(parts)}")


def _append_duration(parts: list[str], duration_ms: int) -> None:
    parts.append(f"durationMs={duration_ms}")
    parts.append(f"duration={format_duration_s(duration_ms)}")


def log_call_upload(call_id: str, *, batch: bool = False) -> None:
    parts = [f"callId={call_id}", "stage=upload", "event=accepted"]
    if batch:
        parts.append("via=batch")
    _emit_pipeline_log(parts)


def log_stage(
    call_id: str,
    stage: str,
    *,
    event: str,
    task_id: str | None = None,
    duration_ms: int | None = None,
    confirmed_role_map: str | None = None,
    error_category: str | None = None,
    error_type: str | None = None,
    error_detail: str | None = None,
    asr_provider: str | None = None,
    asr_mode: str | None = None,
    groq_429: int | None = None,
    fallback_mlx: str | None = None,
    mlx_patch_count: int | None = None,
    total_e2e_s: float | None = None,
) -> None:
    parts = [f"callId={call_id}", f"stage={stage}", f"event={event}"]
    if task_id:
        parts.append(f"taskId={task_id}")
    if duration_ms is not None:
        _append_duration(parts, duration_ms)
    if confirmed_role_map in {"present", "absent"}:
        parts.append(f"confirmedRoleMap={confirmed_role_map}")
    if error_category:
        parts.append(f"errorCategory={error_category}")
    if error_type:
        parts.append(f"errorType={error_type}")
    if error_detail:
        parts.append(f"errorDetail={error_detail}")
    if asr_provider:
        token = _GEMINI_FIELD_SAFE.sub("_", asr_provider.strip())[:40]
        parts.append(f"asr_provider={token or 'unknown'}")
    if asr_mode:
        token = _GEMINI_FIELD_SAFE.sub("_", asr_mode.strip())[:40]
        parts.append(f"asr_mode={token or 'unknown'}")
    if groq_429 is not None:
        parts.append(f"groq_429={groq_429}")
    if fallback_mlx in {"present", "absent"}:
        parts.append(f"fallback_mlx={fallback_mlx}")
    if mlx_patch_count is not None:
        parts.append(f"mlx_patch_count={mlx_patch_count}")
    if stage == "completed" and event == "end" and total_e2e_s is not None and total_e2e_s >= 0:
        parts.append(f"total_e2e={total_e2e_s:.1f}s")
    _emit_pipeline_log(parts)


_API_KEY_SHAPE = re.compile(r"AIza[0-9A-Za-z\-_]{8,}")


def _sanitize_gemini_log_text(value: str | None, *, limit: int = 200) -> str | None:
    if not isinstance(value, str):
        return None
    folded = value.strip()
    if not folded:
        return None
    folded = _API_KEY_SHAPE.sub("[redacted]", folded)
    folded = _GEMINI_FIELD_SAFE.sub("_", folded)
    folded = re.sub(r"_+", "_", folded).strip("_")
    if not folded:
        return None
    return folded[:limit]


def log_gemini_attempt(
    call_id: str,
    *,
    model: str,
    attempt: int,
    duration_ms: int,
    outcome: str,
    api_status: str | None = None,
    api_message: str | None = None,
) -> None:
    model_token = _GEMINI_FIELD_SAFE.sub("_", model.strip())
    model_token = re.sub(r"_+", "_", model_token).strip("_") or "unknown"
    outcome_token = _GEMINI_FIELD_SAFE.sub("_", outcome.strip())
    outcome_token = re.sub(r"_+", "_", outcome_token).strip("_") or "unknown"
    parts = [
        f"callId={call_id}",
        "stage=gemini",
        f"model={model_token[:80]}",
        f"attempt={attempt}",
        f"durationMs={duration_ms}",
        f"outcome={outcome_token[:40]}",
    ]
    status_token = _sanitize_gemini_log_text(api_status, limit=80)
    if status_token:
        parts.append(f"apiStatus={status_token}")
    message_token = _sanitize_gemini_log_text(api_message, limit=200)
    if message_token:
        parts.append(f"apiMessage={message_token}")
    logger.info(" ".join(parts))


def log_groq_attempt(
    call_id: str,
    *,
    model: str,
    attempt: int,
    duration_ms: int,
    outcome: str,
    ratelimit_remaining_tokens: str | None = None,
    ratelimit_limit_tokens: str | None = None,
    retry_after: str | None = None,
) -> None:
    model_token = _GEMINI_FIELD_SAFE.sub("_", model.strip())
    model_token = re.sub(r"_+", "_", model_token).strip("_") or "unknown"
    outcome_token = _GEMINI_FIELD_SAFE.sub("_", outcome.strip())
    outcome_token = re.sub(r"_+", "_", outcome_token).strip("_") or "unknown"
    parts = [
        f"callId={call_id}",
        "stage=groq",
        f"model={model_token[:80]}",
        f"attempt={attempt}",
        f"durationMs={duration_ms}",
        f"outcome={outcome_token[:40]}",
    ]
    for label, value in (
        ("x-ratelimit-remaining-tokens", ratelimit_remaining_tokens),
        ("x-ratelimit-limit-tokens", ratelimit_limit_tokens),
        ("retry-after", retry_after),
    ):
        token = _sanitize_gemini_log_text(value, limit=40)
        if token:
            parts.append(f"{label}={token}")
    logger.info(" ".join(parts))
