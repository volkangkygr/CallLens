from uuid import uuid4

from firebase_admin import firestore

from core.firebase import get_firestore


class RepresentativeNameRequired(Exception):
    pass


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
        if rep_snapshot.exists:
            stored = (rep_snapshot.to_dict() or {}).get("name")
            resolved_name = stored.strip() if isinstance(stored, str) else ""
            if not resolved_name:
                resolved_name = representative_name or representative_id
        else:
            if not representative_name:
                raise RepresentativeNameRequired
            resolved_name = representative_name
            transaction.set(
                rep_ref,
                {
                    "representativeId": representative_id,
                    "companyId": company_id,
                    "name": resolved_name,
                    "createdAt": firestore.SERVER_TIMESTAMP,
                },
            )
        stamp = firestore.SERVER_TIMESTAMP
        transaction.set(
            call_ref,
            {
                "callId": call_id,
                "companyId": company_id,
                "representativeId": representative_id,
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
    }


def list_call_records(company_id: str) -> list[dict]:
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
        items.append(
            {
                "callId": call_id,
                "representativeId": representative_id,
                "callDate": call_date,
                "processingStatus": status,
                "processingStage": stage if isinstance(stage, str) and stage else None,
                "errorMessage": message if isinstance(message, str) and message else None,
                "evaluationStatus": evaluation_status,
                "currentScore": current_score,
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
