import logging
import re

logger = logging.getLogger("uvicorn.error")

_GEMINI_FIELD_SAFE = re.compile(r"[^0-9A-Za-z_.:+-]+")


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
) -> None:
    parts = [f"callId={call_id}", f"stage={stage}", f"event={event}"]
    if task_id:
        parts.append(f"taskId={task_id}")
    if duration_ms is not None:
        parts.append(f"durationMs={duration_ms}")
    if confirmed_role_map in {"present", "absent"}:
        parts.append(f"confirmedRoleMap={confirmed_role_map}")
    if error_category:
        parts.append(f"errorCategory={error_category}")
    if error_type:
        parts.append(f"errorType={error_type}")
    if error_detail:
        parts.append(f"errorDetail={error_detail}")
    logger.info(" ".join(parts))


def log_gemini_attempt(
    call_id: str,
    *,
    model: str,
    attempt: int,
    duration_ms: int,
    outcome: str,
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
    logger.info(" ".join(parts))
