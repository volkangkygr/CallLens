import logging

from core.config import settings
from repositories.evaluations import (
    complete_role_review,
    fail_evaluation,
    load_call_inputs,
    save_completed_evaluation,
)
from repositories.tasks import TaskWork
from workers.evaluation import (
    EvaluationRejected,
    assess_model_output,
    normalize_questions,
    normalize_segments,
    request_model_evaluation,
)

logger = logging.getLogger(__name__)

MESSAGES = {
    "no_active_questions": "Bu çağrı için kayıtlı soru bulunamadı.",
    "evaluation_config": "Değerlendirme yapılandırması eksik.",
    "invalid_segments": "Kayıtlı konuşma bölümleri değerlendirme için uygun değil. Yeniden deneyebilirsiniz.",
    "evaluation_failed": "Değerlendirme tamamlanamadı. Yeniden deneyebilirsiniz.",
}
ROLE_REVIEW_MESSAGE = "Konuşmacı rolleri belirlenemedi. Değerlendirme başlatılmadı."


def process_evaluation(work: TaskWork) -> None:
    try:
        raw_segments, raw_questions = load_call_inputs(work.company_id, work.call_id)
    except Exception:
        _fail(work, "evaluation_failed", "evaluation")
        return
    segments = normalize_segments(raw_segments)
    if segments is None:
        _fail(work, "invalid_segments", "speech")
        return
    questions = normalize_questions(raw_questions)
    if questions is None:
        _fail(work, "evaluation_failed", "evaluation")
        return
    if not questions:
        _fail(work, "no_active_questions", "evaluation")
        return
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()
    if not api_key or not model:
        _fail(work, "evaluation_config", "evaluation")
        return
    try:
        model_output = request_model_evaluation(segments, questions, api_key, model)
        assessment = assess_model_output(model_output, segments, questions)
    except EvaluationRejected as error:
        category = error.category if error.category in MESSAGES else "evaluation_failed"
        _fail(work, category, "evaluation")
        return
    except Exception:
        _fail(work, "evaluation_failed", "evaluation")
        return
    if assessment.kind == "role_review" or assessment.evaluation is None:
        _role_review(work)
        return
    try:
        saved = save_completed_evaluation(work, assessment.evaluation)
    except Exception:
        _fail(work, "evaluation_failed", "evaluation")
        return
    if not saved:
        _log(work, "stale_task")


def _fail(work: TaskWork, category: str, processing_stage: str) -> None:
    if category not in MESSAGES:
        category = "evaluation_failed"
    try:
        outcome = fail_evaluation(work, category, MESSAGES[category], processing_stage)
    except Exception:
        _log(work, "evaluation_failed")
        return
    if outcome == "failed":
        _log(work, category)
        return
    _log(work, "stale_task")


def _role_review(work: TaskWork) -> None:
    try:
        outcome = complete_role_review(work, ROLE_REVIEW_MESSAGE)
    except Exception:
        _log(work, "evaluation_failed")
        return
    if outcome == "completed":
        _log(work, "role_unresolved")
        return
    _log(work, "stale_task")


def _log(work: TaskWork, category: str) -> None:
    logger.error(
        "callId=%s taskId=%s stage=%s errorCategory=%s",
        work.call_id,
        work.task_id,
        "evaluation",
        category,
    )
