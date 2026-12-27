from firebase_admin import firestore

from core.firebase import get_firestore
from repositories.evaluations import evaluation_id_for
from services.scoring import effective_answer


def load_coaching_header(company_id: str, representative_id: str) -> dict | None:
    database = get_firestore()
    representative = (
        database.collection("companies")
        .document(company_id)
        .collection("representatives")
        .document(representative_id)
        .get()
    )
    if not representative.exists:
        return None
    data = representative.to_dict() or {}
    if data.get("companyId") not in (None, company_id):
        return None
    calls: list[dict] = []
    for document in (
        database.collection("companies").document(company_id).collection("calls").stream()
    ):
        call = document.to_dict() or {}
        if call.get("representativeId") != representative_id:
            continue
        if call.get("processingStatus") == "Deleting":
            continue
        call_id = call.get("callId") or document.id
        if not isinstance(call_id, str) or not call_id:
            continue
        revision = call.get("roleRevision")
        if isinstance(revision, bool) or not isinstance(revision, int):
            revision = None
        comment = call.get("csatLastComment")
        calls.append(
            {
                "callId": call_id,
                "callDate": call.get("callDate") if isinstance(call.get("callDate"), str) else "",
                "processingStatus": call.get("processingStatus"),
                "evaluationStatus": call.get("evaluationStatus"),
                "roleRevision": revision,
                "csatLastComment": comment if isinstance(comment, str) else None,
            }
        )
    stored_ids = data.get("coachingSourceCallIds")
    name = data.get("name")
    return {
        "summary": data.get("coachingSummary"),
        "plan": data.get("coachingPlan") if isinstance(data.get("coachingPlan"), dict) else None,
        "representativeName": name.strip() if isinstance(name, str) and name.strip() else None,
        "sourceIds": stored_ids if isinstance(stored_ids, list) else None,
        "calls": calls,
    }


def load_answer_rows(company_id: str, call_id: str, role_revision: int | None) -> list[dict]:
    if not isinstance(role_revision, int):
        return []
    database = get_firestore()
    call_ref = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )
    titles: dict[str, str] = {}
    for document in call_ref.collection("questionSnapshot").stream():
        data = document.to_dict() or {}
        question_id = data.get("questionId") or document.id
        text = data.get("text")
        if isinstance(question_id, str) and isinstance(text, str) and text.strip():
            titles[question_id] = text.strip()
    evaluation = call_ref.collection("evaluations").document(evaluation_id_for(role_revision)).get()
    if not evaluation.exists:
        return []
    if (evaluation.to_dict() or {}).get("roleRevision") != role_revision:
        return []
    rows: list[dict] = []
    for document in evaluation.reference.collection("items").stream():
        data = document.to_dict() or {}
        question_id = data.get("questionId") or document.id
        if not isinstance(question_id, str) or question_id not in titles:
            continue
        ai_answer = data.get("aiAnswer") if isinstance(data.get("aiAnswer"), str) else ""
        decision = data.get("reviewerDecision")
        if decision not in {"Yes", "No"}:
            decision = None
        answer = effective_answer(ai_answer, decision)
        if answer is None:
            continue
        rows.append({"callId": call_id, "title": titles[question_id], "answer": answer})
    return rows


def save_coaching_summary(
    company_id: str,
    representative_id: str,
    summary: str,
    source_ids: list[str],
    *,
    plan: dict | None = None,
) -> None:
    database = get_firestore()
    reference = (
        database.collection("companies")
        .document(company_id)
        .collection("representatives")
        .document(representative_id)
    )
    payload: dict = {
        "coachingSummary": summary,
        "coachingSourceCallIds": list(source_ids),
        "coachingUpdatedAt": firestore.SERVER_TIMESTAMP,
    }
    if isinstance(plan, dict) and plan:
        payload["coachingPlan"] = plan
    reference.update(payload)
