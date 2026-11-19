from firebase_admin import firestore

from core.firebase import get_firestore


def list_question_records(company_id: str) -> list[dict[str, str | int | bool]]:
    database = get_firestore()
    documents = (
        database.collection("companies")
        .document(company_id)
        .collection("questions")
        .stream()
    )
    items: list[dict[str, str | int | bool]] = []
    for document in documents:
        data = document.to_dict() or {}
        question_id = data.get("questionId") or document.id
        text = data.get("text")
        version = data.get("currentVersion")
        if not isinstance(question_id, str) or not isinstance(text, str):
            continue
        if not isinstance(version, int):
            continue
        items.append(
            {
                "questionId": question_id,
                "text": text,
                "currentVersion": version,
                "knockout": data.get("knockout") is True,
            }
        )
    items.sort(key=lambda item: item["questionId"])
    return items


def create_question_record(
    company_id: str,
    text: str,
    knockout: bool = False,
) -> dict[str, str | int | bool]:
    database = get_firestore()
    company = database.collection("companies").document(company_id)
    counter_ref = company.collection("counters").document("questions")
    transaction = database.transaction()

    @firestore.transactional
    def _create(transaction: firestore.Transaction) -> dict[str, str | int | bool]:
        counter = counter_ref.get(transaction=transaction)
        next_no = 1
        if counter.exists:
            raw = (counter.to_dict() or {}).get("next")
            if isinstance(raw, int) and raw >= 1:
                next_no = raw
        question_id = f"S-{next_no:03d}"
        question_ref = company.collection("questions").document(question_id)
        version_ref = question_ref.collection("versions").document("1")
        stamp = firestore.SERVER_TIMESTAMP
        transaction.set(counter_ref, {"next": next_no + 1})
        transaction.set(
            question_ref,
            {
                "questionId": question_id,
                "text": text,
                "currentVersion": 1,
                "knockout": knockout is True,
                "createdAt": stamp,
                "updatedAt": stamp,
            },
        )
        transaction.set(
            version_ref,
            {
                "versionNo": 1,
                "text": text,
                "knockout": knockout is True,
                "createdAt": stamp,
            },
        )
        return {
            "questionId": question_id,
            "text": text,
            "currentVersion": 1,
            "knockout": knockout is True,
        }

    return _create(transaction)


def update_question_record(
    company_id: str,
    question_id: str,
    text: str,
    knockout: bool = False,
) -> dict[str, str | int | bool] | None:
    database = get_firestore()
    question_ref = (
        database.collection("companies")
        .document(company_id)
        .collection("questions")
        .document(question_id)
    )
    transaction = database.transaction()

    @firestore.transactional
    def _update(transaction: firestore.Transaction) -> dict[str, str | int | bool] | None:
        snapshot = question_ref.get(transaction=transaction)
        if not snapshot.exists:
            return None
        data = snapshot.to_dict() or {}
        current_text = data.get("text")
        current_version = data.get("currentVersion")
        if not isinstance(current_text, str) or not isinstance(current_version, int):
            return None
        current_knockout = data.get("knockout") is True
        next_knockout = knockout is True
        if current_text == text and current_knockout == next_knockout:
            return {
                "questionId": question_id,
                "text": current_text,
                "currentVersion": current_version,
                "knockout": current_knockout,
            }
        stamp = firestore.SERVER_TIMESTAMP
        if current_text == text:
            version_ref = question_ref.collection("versions").document(str(current_version))
            transaction.update(
                question_ref,
                {"knockout": next_knockout, "updatedAt": stamp},
            )
            transaction.set(
                version_ref,
                {"knockout": next_knockout},
                merge=True,
            )
            return {
                "questionId": question_id,
                "text": current_text,
                "currentVersion": current_version,
                "knockout": next_knockout,
            }
        next_version = current_version + 1
        version_ref = question_ref.collection("versions").document(str(next_version))
        transaction.update(
            question_ref,
            {
                "text": text,
                "currentVersion": next_version,
                "knockout": next_knockout,
                "updatedAt": stamp,
            },
        )
        transaction.set(
            version_ref,
            {
                "versionNo": next_version,
                "text": text,
                "knockout": next_knockout,
                "createdAt": stamp,
            },
        )
        return {
            "questionId": question_id,
            "text": text,
            "currentVersion": next_version,
            "knockout": next_knockout,
        }

    return _update(transaction)
