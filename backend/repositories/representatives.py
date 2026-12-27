from datetime import datetime, timezone

from firebase_admin import firestore

from core.firebase import get_firestore


class DuplicateRepresentativeName(Exception):
    pass


class RepresentativeNotFound(Exception):
    pass


def fold_representative_name(value: str) -> str:
    collapsed = " ".join(value.strip().split())
    flattened = collapsed.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return flattened.casefold()


def name_taken_in_company(
    records: list[dict],
    company_id: str,
    candidate: str,
    ignore_id: str | None = None,
) -> bool:
    folded = fold_representative_name(candidate)
    if not folded:
        return False
    for record in records:
        if record.get("companyId") not in (None, company_id):
            continue
        representative_id = record.get("representativeId") or record.get("id")
        if ignore_id is not None and representative_id == ignore_id:
            continue
        stored = record.get("name")
        if not isinstance(stored, str):
            stored = record.get("fullName")
        if not isinstance(stored, str):
            continue
        if fold_representative_name(stored) == folded:
            return True
    return False


def representative_is_active(record: dict | None) -> bool:
    if not isinstance(record, dict):
        return False
    if "isActive" not in record or record.get("isActive") is None:
        return True
    return record.get("isActive") is True


def resolve_representative_name(
    stored_on_call: object,
    record_name: object,
    representative_id: str,
) -> str:
    if isinstance(stored_on_call, str) and stored_on_call.strip():
        return stored_on_call.strip()
    if isinstance(record_name, str) and record_name.strip():
        return record_name.strip()
    return representative_id


def upload_representative_status(record: dict | None) -> str:
    if record is None or not representative_is_active(record):
        if record is None:
            return "missing"
        return "inactive"
    return "ok"


def representative_call_stats(calls: list[dict], representative_id: str, company_id: str) -> dict:
    visible: list[dict] = []
    scores: list[float] = []
    for call in calls:
        if call.get("companyId") not in (None, company_id):
            continue
        if call.get("representativeId") != representative_id:
            continue
        if call.get("processingStatus") == "Deleting":
            continue
        visible.append(call)
        if call.get("processingStatus") != "Completed":
            continue
        if call.get("evaluationStatus") != "Final":
            continue
        revision = call.get("roleRevision")
        evaluation_revision = call.get("evaluationRoleRevision")
        if (
            evaluation_revision is not None
            and revision is not None
            and evaluation_revision != revision
        ):
            continue
        score = call.get("currentScore")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            continue
        scores.append(float(score))
    average = None if not scores else sum(scores) / len(scores)
    return {"callCount": len(visible), "averageScore": average}


def _clean_name(value: str) -> str:
    return " ".join(value.strip().split())


def _clean_code(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("code")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 64:
        raise ValueError("code")
    return cleaned


def _iso_datetime(value: object) -> str | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.isoformat()


def _creation_sort_key(item: dict) -> tuple:
    created = item.get("createdAt")
    if isinstance(created, str) and created:
        return (0, created, item["representativeId"])
    return (1, item["representativeId"])


def _public_record(company_id: str, representative_id: str, data: dict) -> dict:
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        name = representative_id
    else:
        name = name.strip()
    code = data.get("employeeCode")
    if not isinstance(code, str) or not code.strip():
        code = None
    else:
        code = code.strip()
    return {
        "id": representative_id,
        "representativeId": representative_id,
        "companyId": company_id,
        "name": name,
        "fullName": name,
        "employeeCode": code,
        "isActive": representative_is_active(data),
        "createdAt": _iso_datetime(data.get("createdAt")),
    }


class RepresentativesRepository:
    def list_records(self, company_id: str) -> list[dict]:
        database = get_firestore()
        documents = (
            database.collection("companies")
            .document(company_id)
            .collection("representatives")
            .stream()
        )
        items: list[dict] = []
        for document in documents:
            data = document.to_dict() or {}
            representative_id = data.get("representativeId") or document.id
            name = data.get("name")
            if not isinstance(representative_id, str) or not representative_id:
                continue
            if not isinstance(name, str) or not name.strip():
                continue
            items.append(_public_record(company_id, representative_id, data))
        items.sort(key=_creation_sort_key)
        return items

    def get_record(self, company_id: str, representative_id: str) -> dict | None:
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
        if data.get("companyId") not in (None, company_id):
            return None
        return _public_record(company_id, representative_id, data)

    def list_call_metric_rows(self, company_id: str) -> list[dict]:
        database = get_firestore()
        documents = (
            database.collection("companies")
            .document(company_id)
            .collection("calls")
            .stream()
        )
        rows: list[dict] = []
        for document in documents:
            data = document.to_dict() or {}
            representative_id = data.get("representativeId")
            status = data.get("processingStatus")
            if not isinstance(representative_id, str) or not isinstance(status, str):
                continue
            score = data.get("currentScore")
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                current_score = None
            else:
                current_score = float(score)
            evaluation_status = data.get("evaluationStatus")
            if evaluation_status not in {"Provisional", "Final"}:
                evaluation_status = None
            revision = data.get("roleRevision")
            if isinstance(revision, bool) or not isinstance(revision, int):
                revision = None
            rows.append(
                {
                    "companyId": company_id,
                    "representativeId": representative_id,
                    "processingStatus": status,
                    "evaluationStatus": evaluation_status,
                    "currentScore": current_score,
                    "roleRevision": revision,
                }
            )
        return rows

    def create(self, company_id: str, full_name: str, employee_code: str | None) -> dict:
        name = _clean_name(full_name)
        if not name:
            raise ValueError("name")
        code = _clean_code(employee_code)
        database = get_firestore()
        company = database.collection("companies").document(company_id)
        counter_ref = company.collection("counters").document("representatives")
        collection = company.collection("representatives")
        transaction = database.transaction()

        @firestore.transactional
        def _create(transaction: firestore.Transaction) -> dict:
            existing = [
                {"companyId": company_id, **(snapshot.to_dict() or {}), "representativeId": (snapshot.to_dict() or {}).get("representativeId") or snapshot.id}
                for snapshot in collection.get(transaction=transaction)
            ]
            if name_taken_in_company(existing, company_id, name):
                raise DuplicateRepresentativeName
            counter = counter_ref.get(transaction=transaction)
            next_no = 1
            if counter.exists:
                raw = (counter.to_dict() or {}).get("next")
                if isinstance(raw, int) and raw >= 1:
                    next_no = raw
            representative_id = f"R-{next_no:03d}"
            ref = collection.document(representative_id)
            stamp = firestore.SERVER_TIMESTAMP
            transaction.set(counter_ref, {"next": next_no + 1})
            transaction.set(
                ref,
                {
                    "representativeId": representative_id,
                    "companyId": company_id,
                    "name": name,
                    "employeeCode": code,
                    "isActive": True,
                    "createdAt": stamp,
                    "updatedAt": stamp,
                },
            )
            return _public_record(
                company_id,
                representative_id,
                {"name": name, "employeeCode": code, "isActive": True},
            )

        return _create(transaction)

    def update(
        self,
        company_id: str,
        representative_id: str,
        full_name: str | None,
        employee_code: str | None,
        employee_code_set: bool,
        is_active: bool | None,
    ) -> dict:
        database = get_firestore()
        company = database.collection("companies").document(company_id)
        collection = company.collection("representatives")
        ref = collection.document(representative_id)
        transaction = database.transaction()

        @firestore.transactional
        def _update(transaction: firestore.Transaction) -> dict:
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                raise RepresentativeNotFound
            current = snapshot.to_dict() or {}
            if current.get("companyId") not in (None, company_id):
                raise RepresentativeNotFound
            stored_name = current.get("name")
            if not isinstance(stored_name, str) or not stored_name.strip():
                stored_name = representative_id
            name = stored_name.strip()
            if full_name is not None:
                name = _clean_name(full_name)
                if not name:
                    raise ValueError("name")
                existing = [
                    {
                        "companyId": company_id,
                        **(item.to_dict() or {}),
                        "representativeId": (item.to_dict() or {}).get("representativeId") or item.id,
                    }
                    for item in collection.get(transaction=transaction)
                ]
                if name_taken_in_company(existing, company_id, name, ignore_id=representative_id):
                    raise DuplicateRepresentativeName
            code = current.get("employeeCode")
            if employee_code_set:
                code = _clean_code(employee_code)
            active = representative_is_active(current)
            if is_active is not None:
                active = is_active
            transaction.update(
                ref,
                {
                    "name": name,
                    "employeeCode": code if isinstance(code, str) and code.strip() else None,
                    "isActive": active,
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
            )
            return _public_record(
                company_id,
                representative_id,
                {"name": name, "employeeCode": code, "isActive": active},
            )

        return _update(transaction)


_repository = RepresentativesRepository()


def list_representative_records(company_id: str) -> list[dict[str, str]]:
    return [
        {"representativeId": item["representativeId"], "name": item["name"]}
        for item in _repository.list_records(company_id)
    ]


def get_representative_record(company_id: str, representative_id: str) -> dict | None:
    record = _repository.get_record(company_id, representative_id)
    if record is None:
        return None
    return {
        "representativeId": record["representativeId"],
        "name": record["name"],
        "isActive": record["isActive"],
    }
