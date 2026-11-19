from repositories.representatives import get_representative_record
from repositories.review import (
    ReviewStoreError,
    add_call_note,
    commit_role_change,
    load_call_detail,
    mark_call_deleting,
    purge_deleting_call,
    revert_evaluation_decisions,
    save_item_decision,
)
from schemas.review import (
    CallDetailResponse,
    DecisionWrite,
    NoteWrite,
    RolesWrite,
)
from services.calls import CallNotFoundError
from services.review_rules import OverrideReasonTooLong, clean_override_reason
from workers.wake import request_worker_wake

MSG_REASON_LONG = "Düzeltme gerekçesi en fazla 300 karakter olabilir."
MSG_NO_EVALUATION = "Değerlendirme bulunamadı."
MSG_DECISION_STALE = "Bu değerlendirme kalemi güncel değil."
MSG_ROLES = "Tam olarak bir temsilci ve en az bir müşteri seçin."
MSG_ROLES_STATE = "Bu çağrıda konuşmacı rolleri düzeltilemez."
MSG_NOTE_BLANK = "Not metni boş olamaz."
MSG_NOTE_LONG = "Not en fazla 4000 karakter olabilir."
MSG_DELETE_INCOMPLETE = (
    "Silme tamamlanamadı. Çağrı erişilemez durumda kaldı. Silmeyi sürdürebilirsiniz."
)


class ReviewRejected(Exception):
    def __init__(self, detail: str, status_code: int) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class DeleteIncomplete(Exception):
    def __init__(self) -> None:
        super().__init__(MSG_DELETE_INCOMPLETE)


def get_call_detail(company_id: str, call_id: str) -> CallDetailResponse:
    detail = load_call_detail(company_id, call_id)
    if detail is None:
        raise CallNotFoundError
    return _response(company_id, detail)


def save_decision(
    company_id: str,
    call_id: str,
    question_id: str,
    body: DecisionWrite,
    uid: str,
) -> CallDetailResponse:
    try:
        reason = clean_override_reason(body.overrideReason)
    except OverrideReasonTooLong:
        raise ReviewRejected(MSG_REASON_LONG, 422) from None
    try:
        save_item_decision(
            company_id,
            call_id,
            question_id,
            body.reviewerDecision,
            uid,
            reason,
        )
    except ReviewStoreError as error:
        _raise_store(error)
    return get_call_detail(company_id, call_id)


def revert_evaluation(
    company_id: str,
    call_id: str,
    question_id: str | None,
) -> CallDetailResponse:
    try:
        revert_evaluation_decisions(company_id, call_id, question_id)
    except ReviewStoreError as error:
        _raise_store(error)
    return get_call_detail(company_id, call_id)


def save_roles(company_id: str, call_id: str, body: RolesWrite) -> CallDetailResponse:
    assignments: dict[str, str] = {}
    for item in body.assignments:
        label = item.speakerLabel.strip()
        if not label or label in assignments:
            raise ReviewRejected(MSG_ROLES, 422)
        assignments[label] = item.role
    if not assignments:
        raise ReviewRejected(MSG_ROLES, 422)
    try:
        commit_role_change(company_id, call_id, assignments)
    except ReviewStoreError as error:
        _raise_store(error)
    request_worker_wake()
    return get_call_detail(company_id, call_id)


def save_note(
    company_id: str,
    call_id: str,
    body: NoteWrite,
    uid: str,
) -> CallDetailResponse:
    content = body.content.strip()
    if not content:
        raise ReviewRejected(MSG_NOTE_BLANK, 422)
    if len(content) > 4000:
        raise ReviewRejected(MSG_NOTE_LONG, 422)
    try:
        add_call_note(company_id, call_id, content, uid)
    except ReviewStoreError as error:
        _raise_store(error)
    return get_call_detail(company_id, call_id)


def delete_call(company_id: str, call_id: str) -> None:
    if not mark_call_deleting(company_id, call_id):
        raise CallNotFoundError
    try:
        purge_deleting_call(company_id, call_id)
    except ReviewStoreError as error:
        if error.reason == "missing":
            raise CallNotFoundError from None
        raise DeleteIncomplete from None


def _raise_store(error: ReviewStoreError) -> None:
    if error.reason == "missing":
        raise CallNotFoundError from None
    if error.reason == "no_evaluation":
        raise ReviewRejected(MSG_NO_EVALUATION, 404) from None
    if error.reason == "stale":
        raise ReviewRejected(MSG_DECISION_STALE, 409) from None
    if error.reason == "roles":
        raise ReviewRejected(MSG_ROLES, 422) from None
    if error.reason == "state":
        raise ReviewRejected(MSG_ROLES_STATE, 422) from None
    raise DeleteIncomplete from None


def _response(company_id: str, detail: dict) -> CallDetailResponse:
    representative_id = detail["representativeId"]
    stored = detail.get("representativeName")
    name = stored.strip() if isinstance(stored, str) and stored.strip() else None
    if name is None:
        name = representative_id
        if isinstance(representative_id, str):
            existing = get_representative_record(company_id, representative_id)
            if existing is not None:
                record_name = existing.get("name")
                if isinstance(record_name, str) and record_name.strip():
                    name = record_name.strip()
    return CallDetailResponse.model_validate(
        {
            **detail,
            "representativeName": name,
            "aiScore": detail.get("originalScore"),
            "finalScore": detail.get("currentScore"),
        }
    )
