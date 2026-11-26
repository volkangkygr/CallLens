import time
from threading import Lock

from google.api_core.exceptions import ResourceExhausted

from core.firebase import get_firestore

_CACHE_TTL_SEC = 300.0
_cache: dict[str, tuple[float, dict[str, str] | None]] = {}
_cache_lock = Lock()


def clear_reviewer_cache() -> None:
    with _cache_lock:
        _cache.clear()


def company_name(company_id: str) -> str:
    if not isinstance(company_id, str) or not company_id.strip():
        return ""
    try:
        snapshot = get_firestore().collection("companies").document(company_id).get()
    except Exception:
        return ""
    if not snapshot.exists:
        return ""
    name = (snapshot.to_dict() or {}).get("name")
    if not isinstance(name, str):
        return ""
    return " ".join(name.split())


def find_reviewer_by_uid(uid: str) -> dict[str, str] | None:
    if not isinstance(uid, str) or not uid.strip():
        return None

    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(uid)
        if entry is not None and now - entry[0] < _CACHE_TTL_SEC:
            return entry[1]

    try:
        result = _lookup_reviewer_firestore(uid)
    except ResourceExhausted:
        with _cache_lock:
            stale = _cache.get(uid)
            if stale is not None:
                return stale[1]
        raise

    with _cache_lock:
        _cache[uid] = (now, result)
    return result


def _lookup_reviewer_firestore(uid: str) -> dict[str, str] | None:
    database = get_firestore()
    matches: list[tuple[object, object]] = []
    for company in database.collection("companies").stream():
        reviewer = company.reference.collection("reviewers").document(uid).get()
        if not reviewer.exists:
            continue
        matches.append((company, reviewer))
        if len(matches) > 1:
            return None
    if len(matches) != 1:
        return None
    company, reviewer = matches[0]
    reviewer_data = reviewer.to_dict() or {}
    company_data = company.to_dict() or {}
    return {
        "uid": uid,
        "email": str(reviewer_data.get("email") or ""),
        "companyId": company.id,
        "companyName": str(company_data.get("name") or ""),
    }