from firebase_admin import firestore

from core.firebase import get_firestore


def list_representative_records(company_id: str) -> list[dict[str, str]]:
    database = get_firestore()
    documents = (
        database.collection("companies")
        .document(company_id)
        .collection("representatives")
        .stream()
    )
    items: list[dict[str, str]] = []
    for document in documents:
        data = document.to_dict() or {}
        representative_id = data.get("representativeId") or document.id
        name = data.get("name")
        if not isinstance(representative_id, str) or not isinstance(name, str):
            continue
        if not representative_id or not name.strip():
            continue
        items.append(
            {
                "representativeId": representative_id,
                "name": name.strip(),
            }
        )
    items.sort(key=lambda item: item["representativeId"])
    return items


def get_representative_record(company_id: str, representative_id: str) -> dict[str, str] | None:
    database = get_firestore()
    document = (
        database.collection("companies")
        .document(company_id)
        .collection("representatives")
        .document(representative_id)
        .get()
    )
    if not document.exists:
        return None
    data = document.to_dict() or {}
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return {"representativeId": representative_id, "name": ""}
    return {"representativeId": representative_id, "name": name.strip()}
