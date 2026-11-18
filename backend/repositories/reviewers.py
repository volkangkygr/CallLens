from core.firebase import get_firestore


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
    database = get_firestore()
    matches: list[tuple[object, object]] = []
    for company in database.collection("companies").stream():
        reviewer = company.reference.collection("reviewers").document(uid).get()
        if reviewer.exists:
            matches.append((company, reviewer))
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
