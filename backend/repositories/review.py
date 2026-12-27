from datetime import datetime, timezone
from uuid import uuid4

from firebase_admin import firestore

from core.firebase import get_firestore
from repositories.evaluations import evaluation_id_for
from repositories.tasks import invalidate_open_tasks, list_open_task_ids
from repositories.csat import delete_csat_link, list_csat_comments
from services.audio_files import UploadRejected, resolve_stored_audio
from services.call_signals import call_signal_view
from services.csat_rules import csat_view, mismatch_update
from services.review_rules import (
    advance_role_revision,
    apply_item_decision,
    deletion_call_update,
    evaluation_task_body,
    manually_overridden,
    normalize_role_assignments,
    override_flag_update,
    revert_item_decisions,
    role_call_update,
    role_change_allowed,
)
from services.scoring import (
    KnockoutItem,
    ScoredItem,
    calibration_counts,
    current_score,
    evaluation_status,
    knockout_failed,
)
from services.talk_metrics import stored_talk_metrics


class ReviewStoreError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def load_call_detail(company_id: str, call_id: str) -> dict | None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    snapshot = call_ref.get()
    if not snapshot.exists:
        return None
    call = snapshot.to_dict() or {}
    if call.get("companyId") != company_id or call.get("processingStatus") == "Deleting":
        return None
    status = call.get("processingStatus")
    representative_id = call.get("representativeId")
    call_date = call.get("callDate")
    revision = call.get("roleRevision")
    if not isinstance(status, str) or not isinstance(representative_id, str):
        return None
    if not isinstance(call_date, str) or not isinstance(revision, int):
        return None
    stage = _optional_text(call.get("processingStage"))
    message = _optional_text(call.get("errorMessage"))
    evaluation = _load_evaluation(call_ref, revision)
    notes = _load_notes(database, company_id, call_ref)
    stored_name = call.get("representativeName")
    overridden = call.get("isManuallyOverridden")
    if not isinstance(overridden, bool):
        overridden = manually_overridden(evaluation["items"])
    return {
        "callId": call_id,
        "representativeId": representative_id,
        "representativeName": stored_name.strip() if isinstance(stored_name, str) and stored_name.strip() else None,
        "callDate": call_date,
        "processingStatus": status,
        "processingStage": stage,
        "errorMessage": message,
        "roleRevision": revision,
        "speakerRoles": _roles(call.get("speakerRoles")),
        "evaluationStatus": _evaluation_status(call.get("evaluationStatus")),
        "currentScore": _score(call.get("currentScore")),
        "originalScore": evaluation["originalScore"],
        "aiScore": evaluation["originalScore"],
        "finalScore": _score(call.get("currentScore")),
        "isManuallyOverridden": overridden,
        "lastOverriddenBy": call.get("lastOverriddenBy") if isinstance(call.get("lastOverriddenBy"), str) else None,
        "lastOverriddenAt": _iso(call.get("lastOverriddenAt")),
        **csat_view(
            call,
            include_token=True,
            updated_at=_iso(call.get("csatUpdatedAt"))
            if not isinstance(call.get("csatUpdatedAt"), str)
            else _optional_text(call.get("csatUpdatedAt")),
        ),
        "segments": _load_segments(call_ref),
        "transcriptCorrections": evaluation.get("transcriptCorrections") or [],
        "questions": _load_questions(call_ref),
        "items": evaluation["items"],
        "notes": notes,
        "hasEvaluation": evaluation["exists"],
        "csatComments": list_csat_comments(call_ref),
        **call_signal_view(call),
        **stored_talk_metrics(call),
    }


def save_item_decision(
    company_id: str,
    call_id: str,
    question_id: str,
    decision: str,
    uid: str,
    override_reason: str | None = None,
) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _save(transaction: firestore.Transaction) -> None:
        call = _readable_call(transaction, call_ref, company_id)
        revision = call.get("roleRevision")
        if not isinstance(revision, int):
            raise ReviewStoreError("stale")
        evaluation_ref = call_ref.collection("evaluations").document(evaluation_id_for(revision))
        evaluation = evaluation_ref.get(transaction=transaction)
        if not evaluation.exists:
            raise ReviewStoreError("stale")
        stored_revision = (evaluation.to_dict() or {}).get("roleRevision")
        if stored_revision != revision:
            raise ReviewStoreError("stale")
        questions, knockouts = _question_ids(transaction, call_ref)
        items = list(evaluation_ref.collection("items").get(transaction=transaction))
        by_id: dict[str, dict] = {}
        refs = {}
        for item in items:
            data = item.to_dict() or {}
            item_id = data.get("questionId")
            if not isinstance(item_id, str) or not item_id:
                item_id = item.id
            by_id[item_id] = data
            refs[item_id] = item.reference
        if question_id not in by_id:
            raise ReviewStoreError("stale")
        scored: list[ScoredItem] = []
        knockout_items: list[KnockoutItem] = []
        for item_id in _ordered_ids(questions, by_id):
            data = by_id.get(item_id)
            if data is None:
                scored.append(ScoredItem("Unresolved", None, True))
                knockout_items.append(KnockoutItem(knockouts.get(item_id, False), "Unresolved", None))
                continue
            chosen = decision if item_id == question_id else _decision(data.get("reviewerDecision"))
            ai_answer = data.get("aiAnswer")
            if not isinstance(ai_answer, str):
                ai_answer = ""
            scored.append(ScoredItem(ai_answer, chosen, data.get("uncertaintyFlag") is True))
            knockout_items.append(KnockoutItem(knockouts.get(item_id, False), ai_answer, chosen))
        patch = apply_item_decision({}, decision, uid, firestore.SERVER_TIMESTAMP)
        transaction.update(
            refs[question_id],
            {
                "reviewerDecision": patch["reviewerDecision"],
                "decidedBy": patch["decidedBy"],
                "decidedAt": patch["decidedAt"],
                "overrideReason": override_reason,
            },
        )
        score = current_score(scored)
        status = evaluation_status(scored)
        decided_at = firestore.SERVER_TIMESTAMP
        transaction.update(
            evaluation_ref,
            {"currentScore": score, "status": status},
        )
        transaction.update(
            call_ref,
            {
                "currentScore": score,
                "evaluationStatus": status,
                "knockoutFailed": knockout_failed(knockout_items),
                **override_flag_update(True, uid, decided_at),
                **mismatch_update(call, score),
                **calibration_counts(scored),
            },
        )

    _save(transaction)


def revert_evaluation_decisions(
    company_id: str,
    call_id: str,
    question_id: str | None,
) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _revert(transaction: firestore.Transaction) -> None:
        call = _readable_call(transaction, call_ref, company_id)
        revision = call.get("roleRevision")
        if not isinstance(revision, int):
            raise ReviewStoreError("no_evaluation")
        evaluation_ref = call_ref.collection("evaluations").document(evaluation_id_for(revision))
        evaluation = evaluation_ref.get(transaction=transaction)
        if not evaluation.exists:
            raise ReviewStoreError("no_evaluation")
        stored = evaluation.to_dict() or {}
        if stored.get("roleRevision") != revision:
            raise ReviewStoreError("no_evaluation")
        questions, knockouts = _question_ids(transaction, call_ref)
        items = list(evaluation_ref.collection("items").get(transaction=transaction))
        by_id: dict[str, dict] = {}
        refs = {}
        for item in items:
            data = item.to_dict() or {}
            item_id = data.get("questionId")
            if not isinstance(item_id, str) or not item_id:
                item_id = item.id
            by_id[item_id] = data
            refs[item_id] = item.reference
        if question_id is not None and question_id not in by_id:
            raise ReviewStoreError("stale")
        working = [
            {
                "questionId": item_id,
                "aiAnswer": data.get("aiAnswer") if isinstance(data.get("aiAnswer"), str) else "",
                "reviewerDecision": _decision(data.get("reviewerDecision")),
                "uncertaintyFlag": data.get("uncertaintyFlag") is True,
            }
            for item_id, data in by_id.items()
        ]
        reverted = revert_item_decisions(working, question_id)
        clear_ids = [item["questionId"] for item in reverted if item.get("reviewerDecision") is None]
        if question_id is not None:
            clear_ids = [question_id]
        for item_id in clear_ids:
            transaction.update(
                refs[item_id],
                {
                    "reviewerDecision": None,
                    "decidedBy": None,
                    "decidedAt": None,
                    "overrideReason": None,
                },
            )
        scored: list[ScoredItem] = []
        knockout_items: list[KnockoutItem] = []
        reverted_by_id = {item["questionId"]: item for item in reverted}
        for item_id in _ordered_ids(questions, by_id):
            data = by_id.get(item_id)
            if data is None:
                scored.append(ScoredItem("Unresolved", None, True))
                knockout_items.append(KnockoutItem(knockouts.get(item_id, False), "Unresolved", None))
                continue
            current = reverted_by_id.get(item_id, data)
            ai_answer = current.get("aiAnswer")
            if not isinstance(ai_answer, str):
                ai_answer = ""
            chosen = _decision(current.get("reviewerDecision"))
            scored.append(
                ScoredItem(
                    ai_answer,
                    chosen,
                    current.get("uncertaintyFlag") is True,
                )
            )
            knockout_items.append(KnockoutItem(knockouts.get(item_id, False), ai_answer, chosen))
        score = current_score(scored)
        status = evaluation_status(scored)
        still_overridden = manually_overridden(reverted)
        previous_by = call.get("lastOverriddenBy") if isinstance(call.get("lastOverriddenBy"), str) else None
        previous_at = call.get("lastOverriddenAt")
        if still_overridden:
            flags = override_flag_update(True, previous_by, previous_at)
        else:
            flags = override_flag_update(False, None, None)
        transaction.update(evaluation_ref, {"currentScore": score, "status": status})
        transaction.update(
            call_ref,
            {
                "currentScore": score,
                "evaluationStatus": status,
                "knockoutFailed": knockout_failed(knockout_items),
                **flags,
                **mismatch_update(call, score),
                **calibration_counts(scored),
            },
        )

    _revert(transaction)


def commit_role_change(
    company_id: str,
    call_id: str,
    assignments: dict[str, str],
) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    tasks = database.collection("processingTasks")
    transaction = database.transaction()

    @firestore.transactional
    def _commit(transaction: firestore.Transaction) -> None:
        call = _readable_call(transaction, call_ref, company_id)
        labels: set[str] = set()
        for segment in call_ref.collection("segments").get(transaction=transaction):
            label = (segment.to_dict() or {}).get("speakerLabel")
            if isinstance(label, str) and label:
                labels.add(label)
        stage = call.get("processingStage")
        if not isinstance(stage, str) or not stage:
            stage = None
        status = call.get("processingStatus")
        if not isinstance(status, str) or not role_change_allowed(status, stage, labels):
            raise ReviewStoreError("state")
        roles = normalize_role_assignments(labels, assignments)
        if roles is None:
            raise ReviewStoreError("roles")
        revision = advance_role_revision(call.get("roleRevision"))
        if revision is None:
            raise ReviewStoreError("state")
        item_refs = []
        evaluation_refs = []
        for evaluation in call_ref.collection("evaluations").get(transaction=transaction):
            evaluation_refs.append(evaluation.reference)
            for item in evaluation.reference.collection("items").get(transaction=transaction):
                item_refs.append(item.reference)
        open_tasks = list_open_task_ids(transaction, company_id, call_id)
        for item_ref in item_refs:
            transaction.delete(item_ref)
        for evaluation_ref in evaluation_refs:
            transaction.delete(evaluation_ref)
        stamp = firestore.SERVER_TIMESTAMP
        for task_id in open_tasks:
            transaction.update(
                tasks.document(task_id),
                {
                    "state": "Invalidated",
                    "ownerId": None,
                    "errorCategory": "stale_task",
                    "lastUpdated": stamp,
                },
            )
        transaction.update(call_ref, role_call_update(revision, roles))
        task_id = uuid4().hex
        body = evaluation_task_body(company_id, call_id, task_id, revision)
        stamp = firestore.SERVER_TIMESTAMP
        body["startedAt"] = None
        body["createdAt"] = stamp
        body["lastUpdated"] = stamp
        transaction.set(tasks.document(task_id), body)

    _commit(transaction)


def add_call_note(company_id: str, call_id: str, content: str, uid: str) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    note_ref = call_ref.collection("notes").document(uuid4().hex)
    transaction = database.transaction()

    @firestore.transactional
    def _add(transaction: firestore.Transaction) -> None:
        _readable_call(transaction, call_ref, company_id)
        transaction.set(
            note_ref,
            {
                "noteId": note_ref.id,
                "callId": call_id,
                "content": content,
                "authorId": uid,
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )

    _add(transaction)


def mark_call_deleting(company_id: str, call_id: str) -> bool:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _mark(transaction: firestore.Transaction) -> bool:
        snapshot = call_ref.get(transaction=transaction)
        if not snapshot.exists:
            return False
        call = snapshot.to_dict() or {}
        if call.get("companyId") != company_id:
            return False
        invalidate_open_tasks(transaction, company_id, call_id)
        if call.get("processingStatus") != "Deleting":
            transaction.update(call_ref, deletion_call_update())
        return True

    return _mark(transaction)


def purge_deleting_call(company_id: str, call_id: str) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    snapshot = call_ref.get()
    csat_token = None
    if snapshot.exists:
        call = snapshot.to_dict() or {}
        if call.get("companyId") != company_id:
            raise ReviewStoreError("missing")
        if call.get("processingStatus") != "Deleting":
            raise ReviewStoreError("incomplete")
        csat_token = call.get("csatToken")
        _remove_audio(company_id, call_id, call.get("audioPath"))
    _wipe_call_tree(database, call_ref)
    snapshot = call_ref.get()
    if snapshot.exists:
        call = snapshot.to_dict() or {}
        if call.get("companyId") != company_id or call.get("processingStatus") != "Deleting":
            raise ReviewStoreError("incomplete")
        if not _tree_empty(call_ref):
            _wipe_call_tree(database, call_ref)
        if not _tree_empty(call_ref):
            raise ReviewStoreError("incomplete")
        call_ref.delete()
        if call_ref.get().exists:
            raise ReviewStoreError("incomplete")
        delete_csat_link(csat_token)
    _wipe_call_tree(database, call_ref)
    if not _tree_empty(call_ref):
        raise ReviewStoreError("incomplete")


def _readable_call(transaction, call_ref, company_id: str) -> dict:
    snapshot = call_ref.get(transaction=transaction)
    if not snapshot.exists:
        raise ReviewStoreError("missing")
    call = snapshot.to_dict() or {}
    if call.get("companyId") != company_id or call.get("processingStatus") == "Deleting":
        raise ReviewStoreError("missing")
    return call


def _question_ids(transaction, call_ref) -> tuple[list[str], dict[str, bool]]:
    ids: list[str] = []
    knockouts: dict[str, bool] = {}
    for document in call_ref.collection("questionSnapshot").get(transaction=transaction):
        data = document.to_dict() or {}
        question_id = data.get("questionId")
        if not isinstance(question_id, str) or not question_id:
            question_id = document.id
        ids.append(question_id)
        knockouts[question_id] = data.get("knockout") is True
    return ids, knockouts


def _ordered_ids(questions: list[str], items: dict[str, dict]) -> list[str]:
    ordered = sorted(set(questions) | set(items))
    return ordered


_ALLOWED_UNCERTAINTY_CODES = frozenset(
    {
        "evidence_missing",
        "evidence_invalid",
        "asr_name_conflict",
    }
)


def _uncertainty_code(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if cleaned in _ALLOWED_UNCERTAINTY_CODES:
        return cleaned
    return None


def _decision(value: object) -> str | None:
    if value in {"Yes", "No"}:
        return str(value)
    return None


def _load_evaluation(call_ref, revision: int) -> dict:
    evaluation_ref = call_ref.collection("evaluations").document(evaluation_id_for(revision))
    snapshot = evaluation_ref.get()
    if not snapshot.exists:
        return {"exists": False, "originalScore": None, "items": [], "transcriptCorrections": []}
    data = snapshot.to_dict() or {}
    if data.get("roleRevision") != revision:
        return {"exists": False, "originalScore": None, "items": [], "transcriptCorrections": []}
    questions = {
        item["questionId"]: item
        for item in _load_questions(call_ref)
    }
    items: list[dict] = []
    for document in evaluation_ref.collection("items").stream():
        item = document.to_dict() or {}
        question_id = item.get("questionId")
        if not isinstance(question_id, str) or not question_id:
            question_id = document.id
        question = questions.get(question_id, {})
        version = item.get("questionVersion")
        if isinstance(version, bool) or not isinstance(version, int):
            version = question.get("version") if isinstance(question.get("version"), int) else 0
        text = question.get("text") if isinstance(question.get("text"), str) else ""
        evidence = []
        raw_evidence = item.get("evidence")
        if isinstance(raw_evidence, list):
            for entry in raw_evidence:
                if not isinstance(entry, dict):
                    continue
                segment_id = entry.get("segmentId")
                quote = entry.get("quote")
                if isinstance(segment_id, str) and isinstance(quote, str):
                    evidence.append({"segmentId": segment_id, "quote": quote})
        reason = item.get("reviewReason")
        explanation = item.get("explanation")
        ai_answer = item.get("aiAnswer")
        items.append(
            {
                "questionId": question_id,
                "questionVersion": version,
                "questionText": text,
                "aiAnswer": ai_answer if ai_answer in {"Yes", "No", "Unresolved"} else "Unresolved",
                "explanation": explanation if isinstance(explanation, str) else "",
                "evidence": evidence,
                "uncertaintyFlag": item.get("uncertaintyFlag") is True,
                "uncertaintyCode": _uncertainty_code(item.get("uncertaintyCode")),
                "reviewReason": reason if isinstance(reason, str) and reason else None,
                "reviewerDecision": _decision(item.get("reviewerDecision")),
                "decidedBy": item.get("decidedBy") if isinstance(item.get("decidedBy"), str) else None,
                "decidedAt": _iso(item.get("decidedAt")),
                "overrideReason": item.get("overrideReason") if isinstance(item.get("overrideReason"), str) and item.get("overrideReason").strip() else None,
            }
        )
    items.sort(key=lambda item: item["questionId"])
    return {
        "exists": True,
        "originalScore": _score(data.get("originalScore")),
        "items": items,
        "transcriptCorrections": _transcript_corrections(data.get("transcriptCorrections")),
    }


def _transcript_corrections(value: object) -> list[dict]:
    if not isinstance(value, list):
        return []
    kept: list[dict] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        segment_id = entry.get("segmentId")
        original = entry.get("original")
        corrected = entry.get("corrected")
        if not isinstance(segment_id, str) or not segment_id.strip():
            continue
        if not isinstance(original, str) or not original.strip():
            continue
        if not isinstance(corrected, str) or not corrected.strip():
            continue
        reason = entry.get("reason")
        kept.append(
            {
                "segmentId": segment_id.strip(),
                "original": original.strip(),
                "corrected": corrected.strip(),
                "reason": reason.strip() if isinstance(reason, str) and reason.strip() else "",
            }
        )
    return kept


def _load_segments(call_ref) -> list[dict]:
    segments: list[dict] = []
    for document in call_ref.collection("segments").stream():
        data = document.to_dict() or {}
        segment_id = data.get("segmentId")
        label = data.get("speakerLabel")
        text = data.get("text")
        order = data.get("order")
        if not isinstance(segment_id, str) or not segment_id:
            segment_id = document.id
        if not isinstance(label, str) or not isinstance(text, str):
            continue
        if isinstance(order, bool) or not isinstance(order, int):
            order = 0
        segments.append(
            {
                "segmentId": segment_id,
                "order": order,
                "speakerLabel": label,
                "startTime": _seconds(data.get("startTime")),
                "endTime": _seconds(data.get("endTime")),
                "text": text,
            }
        )
    segments.sort(key=lambda item: (item["order"], item["segmentId"]))
    return segments


def _load_questions(call_ref) -> list[dict]:
    questions: list[dict] = []
    for document in call_ref.collection("questionSnapshot").stream():
        data = document.to_dict() or {}
        question_id = data.get("questionId")
        text = data.get("text")
        version = data.get("version")
        if not isinstance(question_id, str) or not question_id:
            question_id = document.id
        if not isinstance(text, str) or isinstance(version, bool) or not isinstance(version, int):
            continue
        questions.append(
            {
                "questionId": question_id,
                "text": text,
                "version": version,
                "knockout": data.get("knockout") is True,
            }
        )
    questions.sort(key=lambda item: item["questionId"])
    return questions


def _load_notes(database, company_id: str, call_ref) -> list[dict]:
    raw: list[dict] = []
    authors: set[str] = set()
    for document in call_ref.collection("notes").stream():
        data = document.to_dict() or {}
        note_id = data.get("noteId")
        content = data.get("content")
        author_id = data.get("authorId")
        if not isinstance(note_id, str) or not note_id:
            note_id = document.id
        if not isinstance(content, str) or not isinstance(author_id, str):
            continue
        authors.add(author_id)
        raw.append(
            {
                "noteId": note_id,
                "content": content,
                "authorId": author_id,
                "createdAt": data.get("createdAt"),
            }
        )
    emails = _reviewer_emails(database, company_id, authors)
    notes: list[dict] = []
    for note in raw:
        created = note["createdAt"]
        notes.append(
            {
                "noteId": note["noteId"],
                "content": note["content"],
                "authorId": note["authorId"],
                "authorEmail": emails.get(note["authorId"], ""),
                "createdAt": _iso(created),
                "_sort": created if isinstance(created, datetime) else None,
            }
        )
    notes.sort(key=lambda item: (item["_sort"] is None, item["_sort"] or datetime.min, item["noteId"]))
    for note in notes:
        note.pop("_sort", None)
    return notes


def _reviewer_emails(database, company_id: str, authors: set[str]) -> dict[str, str]:
    emails: dict[str, str] = {}
    reviewers = (
        database.collection("companies")
        .document(company_id)
        .collection("reviewers")
    )
    for uid in authors:
        document = reviewers.document(uid).get()
        if not document.exists:
            continue
        email = (document.to_dict() or {}).get("email")
        if isinstance(email, str) and email:
            emails[uid] = email
    return emails


def _remove_audio(company_id: str, call_id: str, audio_path: object) -> None:
    if not isinstance(audio_path, str) or not audio_path:
        raise ReviewStoreError("incomplete")
    try:
        path = resolve_stored_audio(company_id, call_id, audio_path)
    except (FileNotFoundError, UploadRejected):
        raise ReviewStoreError("incomplete") from None
    if path.is_file():
        path.unlink()
    elif path.exists():
        raise ReviewStoreError("incomplete")


def _wipe_call_tree(database, call_ref) -> None:
    _wipe(database, call_ref.collection("segments"))
    _wipe(database, call_ref.collection("questionSnapshot"))
    _wipe(database, call_ref.collection("notes"))
    _wipe(database, call_ref.collection("csatVotes"))
    while True:
        evaluations = list(call_ref.collection("evaluations").limit(50).stream())
        if not evaluations:
            return
        for evaluation in evaluations:
            _wipe(database, evaluation.reference.collection("items"))
            evaluation.reference.delete()


def _wipe(database, collection) -> None:
    while True:
        documents = list(collection.limit(400).stream())
        if not documents:
            return
        batch = database.batch()
        for document in documents:
            batch.delete(document.reference)
        batch.commit()


def _tree_empty(call_ref) -> bool:
    names = ("segments", "questionSnapshot", "notes", "evaluations", "csatVotes")
    for name in names:
        if next(call_ref.collection(name).limit(1).stream(), None) is not None:
            return False
    return True


def _roles(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    roles: dict[str, str] = {}
    for label, role in value.items():
        if isinstance(label, str) and role in {"Customer", "Representative"}:
            roles[label] = role
    return roles


def _score(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return float(value)


def _evaluation_status(value: object) -> str | None:
    if value in {"Provisional", "Final"}:
        return str(value)
    return None


def _optional_text(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _iso(value: object) -> str | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.isoformat()


def _call_ref(database, company_id: str, call_id: str):
    return (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )
