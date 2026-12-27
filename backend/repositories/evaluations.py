from datetime import datetime, timezone

from firebase_admin import firestore

from core.firebase import get_firestore
from repositories.tasks import TaskWork, write_gate
from schemas.evaluation import PreparedEvaluation
from services.call_signals import cleared_signal_update, evaluation_signal_update
from services.csat_rules import mismatch_update
from services.processing_time import call_duration_update, cleared_duration_update, processing_durations
from services.scoring import ScoredItem, calibration_counts, cleared_calibration
from services.talk_metrics import cleared_talk_metrics, talk_metrics


def evaluation_id_for(role_revision: int) -> str:
    return f"EV-{role_revision:03d}"


def load_call_inputs(
    company_id: str,
    call_id: str,
    role_revision: int,
) -> tuple[list[dict], list[dict], dict[str, str] | None]:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    call_snapshot = call_ref.get()
    call = call_snapshot.to_dict() if call_snapshot.exists else None
    confirmed = _confirmed_role_map(call, role_revision)
    segments: list[dict] = []
    for document in call_ref.collection("segments").stream():
        data = document.to_dict() or {}
        if "segmentId" not in data:
            data["segmentId"] = document.id
        segments.append(data)
    questions: list[dict] = []
    for document in call_ref.collection("questionSnapshot").stream():
        data = document.to_dict() or {}
        if "questionId" not in data:
            data["questionId"] = document.id
        questions.append(data)
    return segments, questions, confirmed


def question_snapshot_texts(company_id: str, call_id: str) -> list[str]:
    if not isinstance(company_id, str) or not company_id.strip():
        return []
    if not isinstance(call_id, str) or not call_id.strip():
        return []
    try:
        documents = (
            _call_ref(get_firestore(), company_id, call_id)
            .collection("questionSnapshot")
            .stream()
        )
        texts: list[str] = []
        for document in documents:
            text = (document.to_dict() or {}).get("text")
            if isinstance(text, str) and text.strip():
                texts.append(text)
    except Exception:
        return []
    return texts


def _confirmed_role_map(call: dict | None, role_revision: int) -> dict[str, str] | None:
    if not isinstance(call, dict) or call.get("roleRevision") != role_revision:
        return None
    raw = call.get("confirmedRoleMap")
    if not isinstance(raw, dict) or not raw:
        return None
    confirmed: dict[str, str] = {}
    for label, role in raw.items():
        if not isinstance(label, str) or not isinstance(role, str):
            return None
        confirmed[label] = role
    return confirmed


def save_completed_evaluation(
    work: TaskWork,
    prepared: PreparedEvaluation,
    segments: list[dict] | None = None,
) -> bool:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()

    @firestore.transactional
    def _commit(transaction: firestore.Transaction) -> str:
        gate, task, call = _gate(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)
            return "invalidate"
        if gate != "ok":
            return "discard"
        finished = datetime.now(timezone.utc)
        speech_started = task.get("speechStartedAt")
        if not isinstance(speech_started, datetime):
            speech_started = task.get("startedAt")
        accepted = call.get("createdAt") if isinstance(call, dict) else None
        durations = processing_durations(
            accepted if isinstance(accepted, datetime) else None,
            speech_started if isinstance(speech_started, datetime) else None,
            finished,
        )
        evaluation_id = evaluation_id_for(work.role_revision)
        evaluation_ref = call_ref.collection("evaluations").document(evaluation_id)
        transaction.set(
            evaluation_ref,
            {
                "evaluationId": evaluation_id,
                "roleRevision": work.role_revision,
                "originalScore": prepared.original_score,
                "currentScore": prepared.current_score,
                "status": prepared.status,
                "transcriptCorrections": [
                    {
                        "segmentId": item.segment_id,
                        "original": item.original,
                        "corrected": item.corrected,
                        "reason": item.reason,
                    }
                    for item in prepared.transcript_corrections
                ],
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )
        for item in prepared.items:
            transaction.set(
                evaluation_ref.collection("items").document(item.question_id),
                {
                    "questionId": item.question_id,
                    "questionVersion": item.question_version,
                    "aiAnswer": item.ai_answer,
                    "explanation": item.explanation,
                    "evidence": [
                        {"segmentId": segment_id, "quote": quote}
                        for segment_id, quote in item.evidence
                    ],
                    "uncertaintyFlag": item.uncertainty_flag,
                    "uncertaintyCode": item.uncertainty_code,
                    "reviewReason": item.review_reason,
                    "reviewerDecision": None,
                    "decidedBy": None,
                    "decidedAt": None,
                },
            )
        transaction.update(
            call_ref,
            {
                "speakerRoles": prepared.speaker_roles,
                "processingStatus": "Completed",
                "processingStage": "evaluation",
                "errorCategory": None,
                "errorMessage": None,
                "evaluationStatus": prepared.status,
                "evaluationModel": prepared.evaluation_model or None,
                "evaluationFallbackUsed": True if prepared.evaluation_fallback_used else None,
                "currentScore": prepared.current_score,
                "originalScore": prepared.original_score,
                "isManuallyOverridden": False,
                **evaluation_signal_update(
                    prepared.sentiment,
                    prepared.escalation_risk,
                    prepared.knockout_failed,
                ),
                **mismatch_update(call, prepared.current_score),
                "lastOverriddenBy": None,
                "lastOverriddenAt": None,
                **talk_metrics(segments, prepared.speaker_roles),
                **calibration_counts(
                    [
                        ScoredItem(item.ai_answer, None, item.uncertainty_flag)
                        for item in prepared.items
                    ]
                ),
                **call_duration_update(durations),
            },
        )
        transaction.update(
            task_ref,
            {
                "state": "Completed",
                "stage": "evaluation",
                "ownerId": None,
                "errorCategory": None,
                "lastUpdated": firestore.SERVER_TIMESTAMP,
                "evaluatedAt": finished,
                **durations,
            },
        )
        return "ok"

    return _commit(transaction) == "ok"


def fail_evaluation(
    work: TaskWork,
    category: str,
    message: str,
    processing_stage: str,
) -> str:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()
    stage = processing_stage if processing_stage in {"speech", "evaluation"} else "evaluation"
    stored_message = message.strip()[:200]

    @firestore.transactional
    def _fail(transaction: firestore.Transaction) -> str:
        gate, _task, call = _gate(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)
            return "invalidated"
        if gate != "ok":
            return "discarded"
        transaction.update(
            call_ref,
            {
                "processingStatus": "Failed",
                "processingStage": stage,
                "errorCategory": category,
                "errorMessage": stored_message,
                "evaluationStatus": None,
                "currentScore": None,
                **cleared_signal_update(),
                **mismatch_update(call, None),
                **cleared_talk_metrics(),
                **cleared_calibration(),
                **cleared_duration_update(),
            },
        )
        transaction.update(
            task_ref,
            {
                "state": "Failed",
                "stage": stage,
                "ownerId": None,
                "errorCategory": category,
                "lastUpdated": firestore.SERVER_TIMESTAMP,
            },
        )
        return "failed"

    return _fail(transaction)


def complete_role_review(
    work: TaskWork,
    message: str,
    segments: list[dict] | None = None,
) -> str:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()
    stored_message = message.strip()[:200]

    @firestore.transactional
    def _complete(transaction: firestore.Transaction) -> str:
        gate, _task, call = _gate(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)
            return "invalidated"
        if gate != "ok":
            return "discarded"
        transaction.update(
            call_ref,
            {
                "processingStatus": "Role Review",
                "processingStage": "evaluation",
                "speakerRoles": {},
                "errorCategory": "role_unresolved",
                "errorMessage": stored_message,
                "evaluationStatus": None,
                "currentScore": None,
                **cleared_signal_update(),
                **mismatch_update(call, None),
                **talk_metrics(segments, None),
                **cleared_calibration(),
                **cleared_duration_update(),
            },
        )
        transaction.update(
            task_ref,
            {
                "state": "Completed",
                "stage": "evaluation",
                "ownerId": None,
                "errorCategory": "role_unresolved",
                "lastUpdated": firestore.SERVER_TIMESTAMP,
            },
        )
        return "completed"

    return _complete(transaction)


def _gate(transaction, task_ref, call_ref, work: TaskWork) -> tuple[str, dict, dict | None]:
    task_snapshot = task_ref.get(transaction=transaction)
    call_snapshot = call_ref.get(transaction=transaction)
    if task_snapshot.exists:
        task = task_snapshot.to_dict() or {}
    else:
        task = {"state": "Invalidated"}
    call = call_snapshot.to_dict() if call_snapshot.exists else None
    gate = write_gate(
        task,
        call,
        owner_id=work.owner_id,
        company_id=work.company_id,
        call_id=work.call_id,
        role_revision=work.role_revision,
    )
    return gate, task, call


def _mark_invalidated(transaction: firestore.Transaction, task_ref) -> None:
    transaction.update(
        task_ref,
        {
            "state": "Invalidated",
            "ownerId": None,
            "errorCategory": "stale_task",
            "lastUpdated": firestore.SERVER_TIMESTAMP,
        },
    )


def _call_ref(database, company_id: str, call_id: str):
    return (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )


def _refs(database, work: TaskWork):
    return (
        database.collection("processingTasks").document(work.task_id),
        _call_ref(database, work.company_id, work.call_id),
    )
