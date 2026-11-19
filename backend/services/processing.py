import logging

from repositories.evaluations import question_snapshot_texts
from repositories.reviewers import company_name
from repositories.tasks import TaskWork, fail_speech, save_transcript
from services.evaluation import process_evaluation
from workers.speech import SpeechFailed, build_transcript

logger = logging.getLogger(__name__)

MESSAGES = {
    "speech_processing": "Konuşma işlenemedi. Yeniden deneyebilirsiniz.",
    "speaker_count": "Kayıtta 2 ile 4 arasında konuşmacı bulunamadı. Değerlendirme başlatılmadı.",
    "audio_missing": "Ses dosyası bulunamadı.",
    "diarization_config": "Konuşmacı ayrıştırma yapılandırması eksik.",
}


def process_claimed(work: TaskWork) -> None:
    if work.stage == "evaluation":
        process_evaluation(work)
        return
    try:
        segments = build_transcript(
            work.company_id,
            work.call_id,
            work.audio_path,
            company_name(work.company_id),
            question_snapshot_texts(work.company_id, work.call_id),
        )
    except SpeechFailed as error:
        _fail(work, error.category)
        return
    except Exception:
        _fail(work, "speech_processing")
        return
    try:
        saved = save_transcript(work, segments)
    except Exception:
        _fail(work, "speech_processing")
        return
    if not saved:
        _log(work, "stale_task")


def _fail(work: TaskWork, category: str) -> None:
    if category not in MESSAGES:
        category = "speech_processing"
    try:
        outcome = fail_speech(work, category, MESSAGES[category])
    except Exception:
        _log(work, "speech_processing")
        return
    if outcome == "failed":
        _log(work, category)
        return
    _log(work, "stale_task")


def _log(work: TaskWork, category: str) -> None:
    logger.error(
        "callId=%s taskId=%s stage=%s errorCategory=%s",
        work.call_id,
        work.task_id,
        "speech",
        category,
    )
