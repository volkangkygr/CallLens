import re
from secrets import token_urlsafe
from uuid import uuid4

from firebase_admin import firestore

from core.firebase import get_firestore
from services.csat_rules import CsatRuleError, apply_vote, csat_reset_patch, vote_state


class CsatStoreError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def issue_csat_token(company_id: str, call_id: str) -> str:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _issue(transaction: firestore.Transaction) -> str:
        snapshot = call_ref.get(transaction=transaction)
        if not snapshot.exists:
            raise CsatStoreError("missing")
        call = snapshot.to_dict() or {}
        if call.get("companyId") != company_id or call.get("processingStatus") == "Deleting":
            raise CsatStoreError("missing")
        existing = call.get("csatToken")
        if isinstance(existing, str) and existing:
            link_ref = _link_ref(database, existing)
            link = link_ref.get(transaction=transaction)
            linked = link.to_dict() if link.exists else {}
            if linked.get("companyId") != company_id or linked.get("callId") != call_id:
                transaction.set(link_ref, {"companyId": company_id, "callId": call_id})
            return existing
        token = token_urlsafe(32)
        transaction.set(_link_ref(database, token), {"companyId": company_id, "callId": call_id})
        transaction.update(call_ref, {"csatToken": token})
        return token

    return _issue(transaction)


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def public_call_brief(token: str) -> dict | None:
    if not _token_ok(token):
        return None
    database = get_firestore()
    link = _link_ref(database, token).get()
    if not link.exists:
        return None
    data = link.to_dict() or {}
    company_id = data.get("companyId")
    call_id = data.get("callId")
    if not isinstance(company_id, str) or not isinstance(call_id, str):
        return None
    snapshot = _call_ref(database, company_id, call_id).get()
    if not snapshot.exists:
        return None
    call = snapshot.to_dict() or {}
    if call.get("companyId") != company_id or call.get("processingStatus") == "Deleting":
        return None
    if call.get("csatToken") != token:
        return None
    raw_date = call.get("callDate")
    call_date = raw_date if isinstance(raw_date, str) and _DATE.fullmatch(raw_date) else None
    return {"callId": call_id, "callDate": call_date}


def public_call_id(token: str) -> str | None:
    brief = public_call_brief(token)
    if brief is None:
        return None
    return brief["callId"]


def submit_csat_vote(token: str, stars: int, comment: str | None) -> str:
    if not _token_ok(token):
        raise CsatStoreError("missing")
    database = get_firestore()
    link_ref = _link_ref(database, token)
    transaction = database.transaction()

    @firestore.transactional
    def _submit(transaction: firestore.Transaction) -> str:
        link = link_ref.get(transaction=transaction)
        if not link.exists:
            raise CsatStoreError("missing")
        data = link.to_dict() or {}
        company_id = data.get("companyId")
        call_id = data.get("callId")
        if not isinstance(company_id, str) or not isinstance(call_id, str):
            raise CsatStoreError("missing")
        call_ref = _call_ref(database, company_id, call_id)
        snapshot = call_ref.get(transaction=transaction)
        if not snapshot.exists:
            raise CsatStoreError("missing")
        call = snapshot.to_dict() or {}
        if (
            call.get("companyId") != company_id
            or call.get("processingStatus") == "Deleting"
            or call.get("csatToken") != token
        ):
            raise CsatStoreError("missing")
        try:
            patch = apply_vote(vote_state(call), stars, comment)
        except CsatRuleError as error:
            if error.reason == "cap":
                raise CsatStoreError("cap") from None
            raise CsatStoreError("invalid") from None
        vote_ref = call_ref.collection("csatVotes").document(uuid4().hex)
        transaction.set(
            vote_ref,
            {
                "voteId": vote_ref.id,
                "score": stars,
                "comment": comment,
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )
        transaction.update(
            call_ref,
            {**patch, "csatUpdatedAt": firestore.SERVER_TIMESTAMP},
        )
        return call_id

    return _submit(transaction)


def list_csat_comments(call_ref) -> list[str]:
    rows: list[tuple[float, str]] = []
    for document in call_ref.collection("csatVotes").stream():
        data = document.to_dict() or {}
        comment = data.get("comment")
        if not isinstance(comment, str) or not comment.strip():
            continue
        created = data.get("createdAt")
        stamp = created.timestamp() if hasattr(created, "timestamp") else 0
        rows.append((float(stamp), comment.strip()))
    rows.sort(key=lambda item: item[0])
    return [comment for _, comment in rows]


def reset_call_csat(company_id: str, call_id: str) -> None:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _reset(transaction: firestore.Transaction) -> None:
        snapshot = call_ref.get(transaction=transaction)
        if not snapshot.exists:
            raise CsatStoreError("missing")
        call = snapshot.to_dict() or {}
        if call.get("companyId") != company_id or call.get("processingStatus") == "Deleting":
            raise CsatStoreError("missing")
        votes = list(call_ref.collection("csatVotes").get(transaction=transaction))
        for vote in votes:
            transaction.delete(vote.reference)
        transaction.update(call_ref, csat_reset_patch())

    _reset(transaction)


def delete_csat_link(token: object) -> None:
    if not isinstance(token, str) or not token:
        return
    get_firestore().collection("csatLinks").document(token).delete()


def _token_ok(token: str) -> bool:
    return isinstance(token, str) and 0 < len(token) <= 128


def _link_ref(database, token: str):
    return database.collection("csatLinks").document(token)


def _call_ref(database, company_id: str, call_id: str):
    return (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )
