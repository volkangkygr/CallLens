import logging
import time
from datetime import datetime, timezone
from typing import NamedTuple

from core.config import settings
from core.pipeline_log import log_stage
from repositories.calls import get_call_accepted_at
from repositories.evaluations import (
    complete_role_review,
    fail_evaluation,
    load_call_inputs,
    save_completed_evaluation,
)
from repositories.tasks import TaskWork
from services.processing_time import processing_durations
from workers.evaluation import (
    EvaluationRejected,
    assess_model_output,
    confirmed_role_assignment,
    describe_failure,
    log_role_resolution,
    normalize_questions,
    normalize_segments,
    request_model_evaluation,
    request_transcript_corrections,
)

logger = logging.getLogger(__name__)

MESSAGES = {
    "no_active_questions": "Bu çağrı için kayıtlı soru bulunamadı.",
    "evaluation_config": "Değerlendirme yapılandırması eksik.",
    "invalid_segments": "Kayıtlı konuşma bölümleri değerlendirme için uygun değil. Yeniden deneyebilirsiniz.",
    "evaluation_failed": "Değerlendirme tamamlanamadı. Yeniden deneyebilirsiniz.",
}
ROLE_REVIEW_MESSAGE = "Konuşmacı rolleri belirlenemedi. Değerlendirme başlatılmadı."


class _Outcome(NamedTuple):
    category: str | None
    error_type: str | None = None
    error_detail: str | None = None


def process_evaluation(work: TaskWork) -> None:
    started = time.perf_counter()
    outcome = _Outcome(None)
    log_stage(work.call_id, "evaluation", event="start", task_id=work.task_id)
    try:
        outcome = _run_evaluation(work)
    finally:
        _finish(work, started, outcome)


def _run_evaluation(work: TaskWork) -> _Outcome:
    try:
        raw_segments, raw_questions, confirmed_roles = load_call_inputs(
            work.company_id,
            work.call_id,
            work.role_revision,
        )
    except Exception as error:
        return _fail(work, "evaluation_failed", "evaluation", error)
    segments = normalize_segments(raw_segments)
    if segments is None:
        return _fail(work, "invalid_segments", "speech")
    questions = normalize_questions(raw_questions)
    if questions is None:
        return _fail(work, "evaluation_failed", "evaluation")
    if not questions:
        return _fail(work, "no_active_questions", "evaluation")
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()
    if not api_key or not model:
        return _fail(work, "evaluation_config", "evaluation")
    role_started = time.perf_counter()
    supplied, locked_roles = confirmed_role_assignment(confirmed_roles, segments)
    if supplied and locked_roles is None:
        log_role_resolution(
            work.call_id,
            work.task_id,
            confirmed_roles,
            True,
            _duration_ms(role_started),
        )
        _role_review(work, raw_segments)
        return _Outcome("role_unresolved")
    assessment = None
    rejected: EvaluationRejected | None = None
    for corrective in (False, True):
        try:
            if corrective:
                eval_result = request_model_evaluation(
                    segments,
                    questions,
                    api_key,
                    model,
                    locked_roles,
                    corrective=True,
                    call_id=work.call_id,
                )
            else:
                eval_result = request_model_evaluation(
                    segments,
                    questions,
                    api_key,
                    model,
                    locked_roles,
                    call_id=work.call_id,
                )
            assessment = assess_model_output(
                eval_result.output,
                segments,
                questions,
                locked_roles,
                evaluation_model=eval_result.model,
                evaluation_fallback_used=eval_result.evaluation_fallback_used,
            )
            rejected = None
            break
        except EvaluationRejected as error:
            rejected = error
            if corrective or not _content_rejection(error):
                break
        except Exception as error:
            return _fail(work, "evaluation_failed", "evaluation", error)
    if rejected is not None or assessment is None:
        category = (
            rejected.category
            if rejected is not None and rejected.category in MESSAGES
            else "evaluation_failed"
        )
        return _fail(work, category, "evaluation", rejected)
    log_role_resolution(
        work.call_id,
        work.task_id,
        confirmed_roles,
        assessment.kind == "role_review" or assessment.evaluation is None,
        _duration_ms(role_started),
    )
    if assessment.kind == "role_review" or assessment.evaluation is None:
        _role_review(work, raw_segments)
        return _Outcome("role_unresolved")
    prepared = assessment.evaluation
    supplemental = request_transcript_corrections(
        segments,
        api_key,
        model,
        work.call_id,
    )
    if supplemental:
        prepared = prepared._replace(transcript_corrections=supplemental)
    try:
        saved = save_completed_evaluation(work, prepared, raw_segments)
    except Exception as error:
        return _fail(work, "evaluation_failed", "evaluation", error)
    if not saved:
        _log(work, "stale_task")
        return _Outcome("stale_task")
    return _Outcome(None)


def _fail(
    work: TaskWork,
    category: str,
    processing_stage: str,
    error: BaseException | None = None,
) -> _Outcome:
    if category not in MESSAGES:
        category = "evaluation_failed"
    error_type, error_detail = _failure_fields(category, error)
    try:
        outcome = fail_evaluation(work, category, MESSAGES[category], processing_stage)
    except Exception as fail_error:
        if error_type is None:
            error_type, error_detail = _failure_fields("evaluation_failed", fail_error)
        _log(work, "evaluation_failed", error_type, error_detail)
        return _Outcome("evaluation_failed", error_type, error_detail)
    if outcome == "failed":
        _log(work, category, error_type, error_detail)
        if category != "evaluation_failed":
            return _Outcome(category)
        return _Outcome(category, error_type, error_detail)
    _log(work, "stale_task")
    return _Outcome("stale_task")


def _content_rejection(error: EvaluationRejected) -> bool:
    if error.error_type in {None, "ModelOutput"}:
        return True
    detail = error.error_detail or ""
    return detail.startswith("schema")


def _failure_fields(
    category: str,
    error: BaseException | None,
) -> tuple[str | None, str | None]:
    if category != "evaluation_failed" or error is None:
        return None, None
    if isinstance(error, EvaluationRejected) and error.error_type and error.error_detail:
        return error.error_type, error.error_detail
    if isinstance(error, EvaluationRejected):
        return "EvaluationRejected", "evaluation_failed"
    return describe_failure(error)


def _role_review(work: TaskWork, segments: list[dict]) -> None:
    try:
        outcome = complete_role_review(work, ROLE_REVIEW_MESSAGE, segments)
    except Exception as error:
        error_type, error_detail = describe_failure(error)
        _log(work, "evaluation_failed", error_type, error_detail)
        return
    if outcome == "completed":
        _log(work, "role_unresolved")
        return
    _log(work, "stale_task")


def _finish(work: TaskWork, started: float, outcome: _Outcome) -> None:
    stage = "failed" if outcome.category else "completed"
    error_type = outcome.error_type if outcome.category == "evaluation_failed" else None
    error_detail = outcome.error_detail if outcome.category == "evaluation_failed" else None
    total_e2e_s: float | None = None
    if stage == "completed":
        accepted = get_call_accepted_at(work.company_id, work.call_id)
        durations = processing_durations(
            accepted if isinstance(accepted, datetime) else None,
            None,
            datetime.now(timezone.utc),
        )
        total_e2e_s = durations.get("endToEndSeconds")
    log_stage(
        work.call_id,
        stage,
        event="end",
        task_id=work.task_id,
        duration_ms=_duration_ms(started),
        error_category=outcome.category,
        error_type=error_type,
        error_detail=error_detail,
        total_e2e_s=total_e2e_s,
    )


def _duration_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _log(
    work: TaskWork,
    category: str,
    error_type: str | None = None,
    error_detail: str | None = None,
) -> None:
    if category == "evaluation_failed" and error_type and error_detail:
        logger.error(
            "callId=%s taskId=%s stage=%s errorCategory=%s errorType=%s errorDetail=%s",
            work.call_id,
            work.task_id,
            "evaluation",
            category,
            error_type,
            error_detail,
        )
        return
    logger.error(
        "callId=%s taskId=%s stage=%s errorCategory=%s",
        work.call_id,
        work.task_id,
        "evaluation",
        category,
    )
