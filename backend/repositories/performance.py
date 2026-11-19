from core.firebase import get_firestore
from repositories.evaluations import evaluation_id_for
from repositories.representatives import list_representative_records


def load_company_performance(company_id: str, *, include_criteria: bool = True) -> dict:
    database = get_firestore()
    company = database.collection("companies").document(company_id)
    representatives = []
    for record in list_representative_records(company_id):
        representatives.append({**record, "companyId": company_id})
    calls: list[dict] = []
    for document in company.collection("calls").stream():
        data = document.to_dict() or {}
        call_id = data.get("callId") or document.id
        representative_id = data.get("representativeId")
        call_date = data.get("callDate")
        status = data.get("processingStatus")
        revision = data.get("roleRevision")
        if (
            not isinstance(call_id, str)
            or not isinstance(representative_id, str)
            or not isinstance(call_date, str)
            or not isinstance(status, str)
            or isinstance(revision, bool)
            or not isinstance(revision, int)
        ):
            continue
        calls.append(
            {
                "companyId": company_id,
                "callId": call_id,
                "representativeId": representative_id,
                "callDate": call_date,
                "processingStatus": status,
                "roleRevision": revision,
                "evaluation": (
                    _current_evaluation(document.reference, revision)
                    if include_criteria
                    else _evaluation_from_call(data, revision)
                ),
                **_csat_fields(data),
                **_telemetry_fields(data),
            }
        )
    return {
        "representatives": representatives,
        "calls": calls,
        "criteriaIncluded": include_criteria,
    }


def _evaluation_from_call(data: dict, revision: int) -> dict | None:
    status = data.get("evaluationStatus")
    if status not in {"Provisional", "Final"}:
        return None
    return {
        "roleRevision": revision,
        "status": status,
        "currentScore": _score(data.get("currentScore")),
        "items": [],
    }


def _current_evaluation(call_ref, revision: int) -> dict | None:
    evaluation_ref = call_ref.collection("evaluations").document(evaluation_id_for(revision))
    snapshot = evaluation_ref.get()
    if not snapshot.exists:
        return None
    data = snapshot.to_dict() or {}
    if data.get("roleRevision") != revision:
        return None
    status = data.get("status")
    if status not in {"Provisional", "Final"}:
        status = None
    return {
        "roleRevision": revision,
        "status": status,
        "currentScore": _score(data.get("currentScore")),
        "items": _items(evaluation_ref),
    }


def _items(evaluation_ref) -> list[dict]:
    items: list[dict] = []
    for document in evaluation_ref.collection("items").stream():
        data = document.to_dict() or {}
        question_id = data.get("questionId")
        if not isinstance(question_id, str) or not question_id:
            question_id = document.id
        version = data.get("questionVersion")
        if isinstance(version, bool) or not isinstance(version, int):
            continue
        ai_answer = data.get("aiAnswer")
        decision = data.get("reviewerDecision")
        items.append(
            {
                "questionId": question_id,
                "questionVersion": version,
                "aiAnswer": ai_answer if isinstance(ai_answer, str) else "",
                "reviewerDecision": decision if decision in {"Yes", "No"} else None,
            }
        )
    return items


def _csat_fields(data: dict) -> dict:
    count = data.get("csatCount")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        count = 0
    score = data.get("csatScore")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        score = None
    else:
        score = float(score)
    return {
        "csatScore": score,
        "csatCount": count,
        "csatMismatchFlag": data.get("csatMismatchFlag") is True,
    }


def _telemetry_fields(data: dict) -> dict:
    return {
        "originalScore": _score(data.get("originalScore")),
        "aiYesNoCount": _count(data.get("aiYesNoCount")),
        "reviewerOverrideCount": _count(data.get("reviewerOverrideCount")),
        "uncertaintyCount": _count(data.get("uncertaintyCount")),
        "humanResolvedCount": _count(data.get("humanResolvedCount")),
        "activeSeconds": _duration(data.get("activeSeconds")),
        "queueWaitSeconds": _duration(data.get("queueWaitSeconds")),
        "endToEndSeconds": _duration(data.get("endToEndSeconds")),
    }


def _duration(value: object) -> float | None:
    number = _score(value)
    if number is None or number < 0:
        return None
    return number


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _score(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
