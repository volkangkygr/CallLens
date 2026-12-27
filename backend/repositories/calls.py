from datetime import datetime, timezone
from uuid import uuid4

from firebase_admin import firestore

from core.firebase import get_firestore
from repositories.evaluations import evaluation_id_for
from repositories.representatives import representative_is_active, resolve_representative_name
from services.call_signals import call_signal_view
from services.csat_rules import csat_view


class RepresentativeNameRequired(Exception):
    pass


class RepresentativeNotAssignable(Exception):
    pass


def call_list_overlay(
    data: dict,
    derived_original: float | None = None,
    derived_overridden: bool | None = None,
) -> dict:
    representative_id = data.get("representativeId")
    if not isinstance(representative_id, str) or not representative_id:
        representative_id = ""
    flag = data.get("isManuallyOverridden")
    if not isinstance(flag, bool):
        flag = bool(derived_overridden)
    original = _number(data.get("originalScore"))
    if original is None:
        original = derived_original
    current = _number(data.get("currentScore"))
    return {
        "representativeName": resolve_representative_name(
            data.get("representativeName"),
            None,
            representative_id,
        )
        if isinstance(data.get("representativeName"), str) and data.get("representativeName").strip()
        else None,
        "isManuallyOverridden": flag,
        "originalScore": original,
        "aiScore": original,
        "finalScore": current,
    }


def _csat_updated(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.isoformat()


def _override_count(data: dict) -> int | None:
    flag = data.get("isManuallyOverridden")
    if flag is True:
        return 1
    if flag is False:
        return 0
    return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def allocate_call_id(company_id: str) -> str:
    database = get_firestore()
    counter_ref = (
        database.collection("companies")
        .document(company_id)
        .collection("counters")
        .document("calls")
    )
    transaction = database.transaction()

    @firestore.transactional
    def _allocate(transaction: firestore.Transaction) -> str:
        counter = counter_ref.get(transaction=transaction)
        next_no = 1
        if counter.exists:
            raw = (counter.to_dict() or {}).get("next")
            if isinstance(raw, int) and raw >= 1:
                next_no = raw
        transaction.set(counter_ref, {"next": next_no + 1})
        return f"C-{next_no:03d}"

    return _allocate(transaction)


def commit_accepted_call(
    company_id: str,
    uid: str,
    call_id: str,
    call_date: str,
    representative_id: str,
    representative_name: str,
    audio_path: str,
    questions: list[dict[str, str | int]],
) -> dict[str, str | None]:
    database = get_firestore()
    company = database.collection("companies").document(company_id)
    rep_ref = company.collection("representatives").document(representative_id)
    call_ref = company.collection("calls").document(call_id)
    task_id = uuid4().hex
    task_ref = database.collection("processingTasks").document(task_id)
    transaction = database.transaction()

    @firestore.transactional
    def _commit(transaction: firestore.Transaction) -> str:
        rep_snapshot = rep_ref.get(transaction=transaction)
        if not rep_snapshot.exists:
            raise RepresentativeNotAssignable
        rep_data = rep_snapshot.to_dict() or {}
        if rep_data.get("companyId") not in (None, company_id):
            raise RepresentativeNotAssignable
        if not representative_is_active(rep_data):
            raise RepresentativeNotAssignable
        stored = rep_data.get("name")
        resolved_name = stored.strip() if isinstance(stored, str) and stored.strip() else ""
        if not resolved_name:
            resolved_name = representative_id
        stamp = firestore.SERVER_TIMESTAMP
        transaction.set(
            call_ref,
            {
                "callId": call_id,
                "companyId": company_id,
                "representativeId": representative_id,
                "representativeName": resolved_name,
                "callDate": call_date,
                "audioPath": audio_path,
                "processingStatus": "Pending",
                "processingStage": None,
                "roleRevision": 1,
                "speakerRoles": {},
                "errorCategory": None,
                "createdAt": stamp,
                "createdBy": uid,
            },
        )
        for question in questions:
            question_id = question["questionId"]
            text = question["text"]
            version = question["currentVersion"]
            if (
                not isinstance(question_id, str)
                or not isinstance(text, str)
                or not isinstance(version, int)
            ):
                raise ValueError("invalid question snapshot")
            snapshot_ref = call_ref.collection("questionSnapshot").document(question_id)
            transaction.set(
                snapshot_ref,
                {
                    "questionId": question_id,
                    "text": text,
                    "version": version,
                    "knockout": question.get("knockout") is True,
                },
            )
        transaction.set(
            task_ref,
            {
                "taskId": task_id,
                "companyId": company_id,
                "callId": call_id,
                "stage": None,
                "state": "Pending",
                "roleRevision": 1,
                "ownerId": None,
                "startedAt": None,
                "createdAt": stamp,
                "lastUpdated": stamp,
                "errorCategory": None,
            },
        )
        return resolved_name

    resolved_name = _commit(transaction)
    return {
        "callId": call_id,
        "representativeId": representative_id,
        "representativeName": resolved_name,
        "callDate": call_date,
        "processingStatus": "Pending",
        "evaluationStatus": None,
        "currentScore": None,
        "originalScore": None,
        "aiScore": None,
        "finalScore": None,
        "isManuallyOverridden": False,
    }


def list_call_records(company_id: str, *, include_overlay: bool = True) -> list[dict]:
    database = get_firestore()
    documents = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .stream()
    )
    items: list[dict[str, str | None]] = []
    for document in documents:
        data = document.to_dict() or {}
        call_id = data.get("callId") or document.id
        representative_id = data.get("representativeId")
        call_date = data.get("callDate")
        status = data.get("processingStatus")
        if not isinstance(call_id, str) or not isinstance(representative_id, str):
            continue
        if not isinstance(call_date, str) or not isinstance(status, str):
            continue
        stage = data.get("processingStage")
        message = data.get("errorMessage")
        evaluation_status = data.get("evaluationStatus")
        score = data.get("currentScore")
        if evaluation_status not in {"Provisional", "Final"}:
            evaluation_status = None
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            current_score = None
        else:
            current_score = float(score)
        derived_original = None
        derived_overridden = None
        needs_original = _number(data.get("originalScore")) is None
        needs_flag = not isinstance(data.get("isManuallyOverridden"), bool)
        revision = data.get("roleRevision")
        if (
            include_overlay
            and status == "Completed"
            and isinstance(revision, int)
            and not isinstance(revision, bool)
        ):
            if needs_original or needs_flag:
                derived_original, derived_overridden = _evaluation_overlay(document.reference, revision)
        overlay = call_list_overlay(data, derived_original, derived_overridden)
        items.append(
            {
                "callId": call_id,
                "representativeId": representative_id,
                "representativeName": overlay["representativeName"],
                "callDate": call_date,
                "processingStatus": status,
                "processingStage": stage if isinstance(stage, str) and stage else None,
                "errorMessage": message if isinstance(message, str) and message else None,
                "evaluationStatus": evaluation_status,
                "currentScore": current_score,
                "originalScore": overlay["originalScore"],
                "aiScore": overlay["aiScore"],
                "finalScore": current_score,
                "isManuallyOverridden": overlay["isManuallyOverridden"],
        "manualOverrideCount": _override_count(data),
                **csat_view(data, updated_at=_csat_updated(data.get("csatUpdatedAt"))),
                **call_signal_view(data),
            }
        )

    def sort_key(item: dict[str, str | None]) -> int:
        call_id = item["callId"]
        if isinstance(call_id, str) and call_id.startswith("C-"):
            number = call_id[2:]
            if number.isdigit():
                return int(number)
        return -1

    items.sort(key=sort_key, reverse=True)
    return items


def _evaluation_overlay(call_ref, revision: int) -> tuple[float | None, bool]:
    evaluation_ref = call_ref.collection("evaluations").document(evaluation_id_for(revision))
    snapshot = evaluation_ref.get()
    if not snapshot.exists:
        return None, False
    data = snapshot.to_dict() or {}
    if data.get("roleRevision") != revision:
        return None, False
    overridden = False
    for item in evaluation_ref.collection("items").stream():
        decision = (item.to_dict() or {}).get("reviewerDecision")
        if decision in {"Yes", "No"}:
            overridden = True
            break
    return _number(data.get("originalScore")), overridden


def read_call_summary(company_id: str, call_id: str) -> dict | None:
    database = get_firestore()
    document = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
        .get()
    )
    if not document.exists:
        return None
    data = document.to_dict() or {}
    if data.get("companyId") != company_id or data.get("processingStatus") == "Deleting":
        return None
    return summary_payload(call_id, data)


def summary_payload(call_id: str, data: dict) -> dict | None:
    status = data.get("processingStatus")
    if not isinstance(status, str) or status == "Deleting":
        return None
    stage = data.get("processingStage")
    evaluation_status = data.get("evaluationStatus")
    if evaluation_status not in {"Provisional", "Final"}:
        evaluation_status = None
    score = data.get("currentScore")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        current_score = None
    else:
        current_score = float(score)
    view = csat_view(data)
    return {
        "callId": call_id,
        "processingStatus": status,
        "processingStage": stage if isinstance(stage, str) and stage else None,
        "evaluationStatus": evaluation_status,
        "currentScore": current_score,
        "csatScore": view["csatScore"],
        "csatCount": view["csatCount"],
        "csatMismatchFlag": view["csatMismatchFlag"],
        "manualOverrideCount": _override_count(data),
        **call_signal_view(data),
    }


def get_call_accepted_at(company_id: str, call_id: str) -> datetime | None:
    database = get_firestore()
    document = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
        .get()
    )
    if not document.exists:
        return None
    data = document.to_dict() or {}
    if data.get("companyId") != company_id:
        return None
    accepted = data.get("createdAt")
    if isinstance(accepted, datetime):
        return accepted
    return None


def get_call_record(company_id: str, call_id: str) -> dict[str, str] | None:
    database = get_firestore()
    document = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
        .get()
    )
    if not document.exists:
        return None
    data = document.to_dict() or {}
    if data.get("companyId") != company_id or data.get("processingStatus") == "Deleting":
        return None
    audio_path = data.get("audioPath")
    if not isinstance(audio_path, str) or not audio_path:
        return None
    return {"callId": call_id, "audioPath": audio_path}
