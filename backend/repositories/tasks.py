from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from uuid import uuid4

from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from core.firebase import get_firestore
from services.talk_metrics import recording_duration_seconds

STALE_SECONDS = 180
_BATCH_LIMIT = 400


class TaskWork(NamedTuple):
    task_id: str
    company_id: str
    call_id: str
    role_revision: int
    audio_path: str
    owner_id: str
    stage: str


class RetryNotAllowed(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def is_speech_stage(stage: object) -> bool:
    return stage is None or stage == "speech"


def is_worker_stage(stage: object) -> bool:
    return stage is None or stage in {"speech", "evaluation"}


def next_stage_for_retry(processing_stage: object) -> str:
    if processing_stage == "evaluation":
        return "evaluation"
    return "speech"


def coerce_datetime(value: object) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def is_stale_timestamp(
    value: object,
    now: datetime,
    stale_seconds: int = STALE_SECONDS,
) -> bool:
    moment = coerce_datetime(value)
    if moment is None:
        return True
    current = coerce_datetime(now) or now
    return current - moment >= timedelta(seconds=stale_seconds)


def enqueue_sort_value(task: dict) -> tuple[int, datetime]:
    moment = coerce_datetime(task.get("createdAt")) or coerce_datetime(
        task.get("lastUpdated")
    )
    if moment is None:
        return (1, datetime.max.replace(tzinfo=timezone.utc))
    return (0, moment)


def choose_claim(
    active: list[dict],
    pending: list[dict],
    owner_id: str,
    now: datetime,
) -> dict | None | str:
    active_items = [item for item in active if item.get("state") == "Active"]
    workable = [item for item in active_items if is_worker_stage(item.get("stage"))]
    unknown = [item for item in active_items if not is_worker_stage(item.get("stage"))]
    own = [item for item in workable if item.get("ownerId") == owner_id]
    if own:
        return min(own, key=enqueue_sort_value)
    held = [
        item
        for item in workable
        if item.get("ownerId")
        and item.get("ownerId") != owner_id
        and not is_stale_timestamp(item.get("lastUpdated"), now)
    ]
    if held or unknown:
        return "busy"
    recoverable = [
        item
        for item in workable
        if not item.get("ownerId") or is_stale_timestamp(item.get("lastUpdated"), now)
    ]
    if recoverable:
        return min(recoverable, key=enqueue_sort_value)
    waiting = [
        item
        for item in pending
        if item.get("state") == "Pending" and is_worker_stage(item.get("stage"))
    ]
    if not waiting:
        return None
    return min(waiting, key=enqueue_sort_value)


def write_gate(
    task: dict,
    call: dict | None,
    *,
    owner_id: str,
    company_id: str,
    call_id: str,
    role_revision: int,
) -> str:
    if task.get("state") == "Invalidated":
        return "discard"
    if task.get("companyId") != company_id or task.get("callId") != call_id:
        return "invalidate"
    if task.get("state") != "Active" or task.get("ownerId") != owner_id:
        return "discard"
    if task.get("roleRevision") != role_revision:
        return "invalidate"
    if call is None:
        return "invalidate"
    if call.get("companyId") != company_id:
        return "invalidate"
    if call.get("processingStatus") == "Deleting":
        return "invalidate"
    if call.get("roleRevision") != role_revision:
        return "invalidate"
    return "ok"


def claim_speech_task(owner_id: str) -> TaskWork | None:
    for _ in range(20):
        outcome = _claim_once(owner_id)
        if isinstance(outcome, TaskWork):
            return outcome
        if outcome == "invalidated":
            continue
        return None
    return None


def touch_task(task_id: str, owner_id: str) -> None:
    database = get_firestore()
    task_ref = database.collection("processingTasks").document(task_id)
    transaction = database.transaction()

    @firestore.transactional
    def _touch(transaction: firestore.Transaction) -> None:
        snapshot = task_ref.get(transaction=transaction)
        if not snapshot.exists:
            return
        data = snapshot.to_dict() or {}
        if data.get("state") != "Active" or data.get("ownerId") != owner_id:
            return
        transaction.update(
            task_ref,
            {"lastUpdated": firestore.SERVER_TIMESTAMP},
        )

    _touch(transaction)


def save_transcript(work: TaskWork, segments: list[dict]) -> bool:
    gate = _read_gate(work)
    if gate == "discard":
        return False
    if gate == "invalidate":
        _invalidate(work)
        return False
    replace_segments(work.company_id, work.call_id, segments)
    duration = recording_duration_seconds(segments)
    final = _commit_success(work, recording_duration_seconds=duration)
    if final == "ok":
        return True
    if final == "invalidate":
        delete_segments(work.company_id, work.call_id)
        return False
    return False


def fail_speech(work: TaskWork, category: str, message: str) -> str:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()
    stored_message = message.strip()[:200]

    @firestore.transactional
    def _fail(transaction: firestore.Transaction) -> str:
        gate, _task, _call = _gate_from_transaction(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)
            return "invalidated"
        if gate != "ok":
            return "discarded"
        transaction.update(
            call_ref,
            {
                "processingStatus": "Failed",
                "processingStage": "speech",
                "errorCategory": category,
                "errorMessage": stored_message,
            },
        )
        transaction.update(
            task_ref,
            {
                "state": "Failed",
                "stage": "speech",
                "ownerId": None,
                "errorCategory": category,
                "lastUpdated": firestore.SERVER_TIMESTAMP,
            },
        )
        return "failed"

    return _fail(transaction)


def retry_is_blocked(tasks: list[dict], now: datetime) -> bool:
    return any(
        item.get("state") == "Active"
        and not is_stale_timestamp(item.get("lastUpdated"), now)
        for item in tasks
    )


def choose_retry_task(tasks: list[dict], now: datetime) -> dict | None:
    reusable = [
        item
        for item in tasks
        if item.get("state") in {"Failed", "Pending"}
        or (
            item.get("state") == "Active"
            and is_stale_timestamp(item.get("lastUpdated"), now)
        )
    ]
    failed = [item for item in reusable if item.get("state") == "Failed"]
    pool = failed or reusable
    if not pool:
        return None
    return min(pool, key=enqueue_sort_value)


def requeue_failed_call(company_id: str, call_id: str) -> dict[str, str | None]:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    tasks = database.collection("processingTasks")
    known_ids = _task_ids_for_call(tasks, company_id, call_id)
    transaction = database.transaction()

    @firestore.transactional
    def _requeue(transaction: firestore.Transaction) -> dict[str, str | None]:
        call_snapshot = call_ref.get(transaction=transaction)
        if not call_snapshot.exists:
            raise RetryNotAllowed("missing")
        call = call_snapshot.to_dict() or {}
        if call.get("companyId") != company_id:
            raise RetryNotAllowed("missing")
        if call.get("processingStatus") != "Failed":
            raise RetryNotAllowed("state")
        matched = _tasks_by_id(transaction, tasks, known_ids, company_id, call_id)
        now = datetime.now(timezone.utc)
        if retry_is_blocked(matched, now):
            raise RetryNotAllowed("busy")
        primary = choose_retry_task(matched, now)
        revision = call.get("roleRevision")
        if not isinstance(revision, int):
            raise RetryNotAllowed("state")
        next_stage = next_stage_for_retry(call.get("processingStage"))
        others = [
            item
            for item in matched
            if item.get("state") != "Invalidated"
            and item.get("taskId") != (primary or {}).get("taskId")
        ]
        stamp = firestore.SERVER_TIMESTAMP
        if primary is not None:
            transaction.update(
                tasks.document(str(primary["taskId"])),
                {
                    "state": "Pending",
                    "stage": next_stage,
                    "ownerId": None,
                    "startedAt": None,
                    "errorCategory": None,
                    "roleRevision": revision,
                    "lastUpdated": stamp,
                },
            )
        else:
            task_id = uuid4().hex
            transaction.set(
                tasks.document(task_id),
                {
                    "taskId": task_id,
                    "companyId": company_id,
                    "callId": call_id,
                    "stage": next_stage,
                    "state": "Pending",
                    "roleRevision": revision,
                    "ownerId": None,
                    "startedAt": None,
                    "createdAt": stamp,
                    "lastUpdated": stamp,
                    "errorCategory": None,
                },
            )
        for extra in others:
            transaction.update(
                tasks.document(str(extra["taskId"])),
                {
                    "state": "Invalidated",
                    "ownerId": None,
                    "errorCategory": "stale_task",
                    "lastUpdated": stamp,
                },
            )
        stage_value = "evaluation" if next_stage == "evaluation" else None
        transaction.update(
            call_ref,
            {
                "processingStatus": "Pending",
                "processingStage": stage_value,
                "errorCategory": None,
                "errorMessage": None,
            },
        )
        representative_id = call.get("representativeId")
        call_date = call.get("callDate")
        stored_name = call.get("representativeName")
        return {
            "callId": call_id,
            "representativeId": representative_id if isinstance(representative_id, str) else "",
            "representativeName": stored_name.strip() if isinstance(stored_name, str) and stored_name.strip() else None,
            "callDate": call_date if isinstance(call_date, str) else "",
            "processingStatus": "Pending",
            "processingStage": stage_value,
            "errorMessage": None,
            "evaluationStatus": None,
            "currentScore": None,
        }

    return _requeue(transaction)


def replace_segments(company_id: str, call_id: str, segments: list[dict]) -> None:
    database = get_firestore()
    collection = _call_ref(database, company_id, call_id).collection("segments")
    existing = {document.id: document.reference for document in collection.stream()}
    keep = {segment["segmentId"] for segment in segments}
    batch = database.batch()
    operations = 0

    def commit_if_full(force: bool = False) -> None:
        nonlocal batch, operations
        if operations == 0:
            return
        if force or operations >= _BATCH_LIMIT:
            batch.commit()
            batch = database.batch()
            operations = 0

    for segment_id, reference in existing.items():
        if segment_id in keep:
            continue
        batch.delete(reference)
        operations += 1
        commit_if_full()
    for segment in segments:
        batch.set(collection.document(segment["segmentId"]), segment)
        operations += 1
        commit_if_full()
    commit_if_full(force=True)


def delete_segments(company_id: str, call_id: str) -> None:
    replace_segments(company_id, call_id, [])


def _claim_once(owner_id: str) -> TaskWork | str | None:
    database = get_firestore()
    tasks = database.collection("processingTasks")
    transaction = database.transaction()

    @firestore.transactional
    def _claim(transaction: firestore.Transaction) -> TaskWork | str | None:
        now = datetime.now(timezone.utc)
        active = _load_tasks(transaction, tasks.where(filter=FieldFilter("state", "==", "Active")))
        pending: list[dict] = []
        chosen = choose_claim(active, pending, owner_id, now)
        if chosen is None:
            pending = _load_tasks(
                transaction,
                tasks.where(filter=FieldFilter("state", "==", "Pending")),
            )
            chosen = choose_claim(active, pending, owner_id, now)
        if chosen is None:
            return None
        if chosen == "busy":
            return "busy"
        if not isinstance(chosen, dict):
            return None
        return _activate(transaction, database, chosen, owner_id)

    return _claim(transaction)


def _activate(
    transaction: firestore.Transaction,
    database: firestore.Client,
    chosen: dict,
    owner_id: str,
) -> TaskWork | str:
    company_id = chosen.get("companyId")
    call_id = chosen.get("callId")
    task_id = chosen.get("taskId")
    revision = chosen.get("roleRevision")
    if (
        not isinstance(company_id, str)
        or not isinstance(call_id, str)
        or not isinstance(task_id, str)
        or not isinstance(revision, int)
    ):
        if isinstance(task_id, str):
            _mark_invalidated(transaction, database.collection("processingTasks").document(task_id))
        return "invalidated"
    call_ref = _call_ref(database, company_id, call_id)
    call_snapshot = call_ref.get(transaction=transaction)
    call = call_snapshot.to_dict() if call_snapshot.exists else None
    if (
        call is None
        or call.get("companyId") != company_id
        or call.get("processingStatus") == "Deleting"
        or call.get("roleRevision") != revision
    ):
        _mark_invalidated(
            transaction,
            database.collection("processingTasks").document(task_id),
        )
        return "invalidated"
    audio_path = call.get("audioPath")
    if not isinstance(audio_path, str):
        audio_path = ""
    stage = chosen.get("stage")
    if stage != "evaluation":
        stage = "speech"
    stamp = firestore.SERVER_TIMESTAMP
    task_update: dict = {
        "state": "Active",
        "stage": stage,
        "ownerId": owner_id,
        "lastUpdated": stamp,
        "errorCategory": None,
    }
    if chosen.get("state") != "Active" or chosen.get("startedAt") is None:
        task_update["startedAt"] = stamp
    if stage == "speech" and chosen.get("speechStartedAt") is None:
        task_update["speechStartedAt"] = stamp
    transaction.update(
        database.collection("processingTasks").document(task_id),
        task_update,
    )
    transaction.update(
        call_ref,
        {
            "processingStatus": "Processing",
            "processingStage": stage,
            "errorCategory": None,
            "errorMessage": None,
        },
    )
    return TaskWork(task_id, company_id, call_id, revision, audio_path, owner_id, stage)


def _load_tasks(transaction: firestore.Transaction, query) -> list[dict]:
    items: list[dict] = []
    for snapshot in query.get(transaction=transaction):
        data = snapshot.to_dict() or {}
        data["taskId"] = snapshot.id
        items.append(data)
    return items


def _task_ids_for_call(tasks, company_id: str, call_id: str) -> list[str]:
    try:
        snapshots = list(tasks.where(filter=FieldFilter("callId", "==", call_id)).stream())
    except Exception as exc:
        if type(exc).__name__ not in {"FailedPrecondition", "InvalidArgument"}:
            raise
        snapshots = [
            snapshot
            for snapshot in tasks.stream()
            if (snapshot.to_dict() or {}).get("callId") == call_id
        ]
    identifiers: list[str] = []
    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        if data.get("companyId") == company_id and data.get("callId") == call_id:
            identifiers.append(snapshot.id)
    return identifiers


def _tasks_by_id(
    transaction: firestore.Transaction,
    tasks,
    identifiers: list[str],
    company_id: str,
    call_id: str,
) -> list[dict]:
    matched: list[dict] = []
    for task_id in identifiers:
        snapshot = tasks.document(task_id).get(transaction=transaction)
        if not snapshot.exists:
            continue
        data = snapshot.to_dict() or {}
        if data.get("companyId") != company_id or data.get("callId") != call_id:
            continue
        data["taskId"] = snapshot.id
        matched.append(data)
    return matched


def _tasks_for_call(
    transaction: firestore.Transaction,
    tasks,
    company_id: str,
    call_id: str,
) -> list[dict]:
    return _tasks_by_id(
        transaction,
        tasks,
        _task_ids_for_call(tasks, company_id, call_id),
        company_id,
        call_id,
    )


def _read_gate(work: TaskWork) -> str:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()

    @firestore.transactional
    def _read(transaction: firestore.Transaction) -> str:
        gate, _task, _call = _gate_from_transaction(transaction, task_ref, call_ref, work)
        return gate

    return _read(transaction)


def _invalidate(work: TaskWork) -> None:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()

    @firestore.transactional
    def _run(transaction: firestore.Transaction) -> None:
        gate, _task, _call = _gate_from_transaction(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)

    _run(transaction)


def _commit_success(
    work: TaskWork,
    *,
    recording_duration_seconds: float | None = None,
) -> str:
    database = get_firestore()
    task_ref, call_ref = _refs(database, work)
    transaction = database.transaction()

    @firestore.transactional
    def _commit(transaction: firestore.Transaction) -> str:
        gate, _task, _call = _gate_from_transaction(transaction, task_ref, call_ref, work)
        if gate == "invalidate":
            _mark_invalidated(transaction, task_ref)
            return "invalidate"
        if gate != "ok":
            return "discard"
        call_update: dict = {
            "processingStatus": "Pending",
            "processingStage": "evaluation",
            "errorCategory": None,
            "errorMessage": None,
        }
        if (
            isinstance(recording_duration_seconds, (int, float))
            and not isinstance(recording_duration_seconds, bool)
            and recording_duration_seconds >= 0
        ):
            call_update["recordingDurationSeconds"] = float(recording_duration_seconds)
        transaction.update(call_ref, call_update)
        transaction.update(
            task_ref,
            {
                "state": "Pending",
                "stage": "evaluation",
                "ownerId": None,
                "errorCategory": None,
                "lastUpdated": firestore.SERVER_TIMESTAMP,
            },
        )
        return "ok"

    return _commit(transaction)


def _gate_from_transaction(transaction, task_ref, call_ref, work: TaskWork):
    task_snapshot = task_ref.get(transaction=transaction)
    call_snapshot = call_ref.get(transaction=transaction)
    task = task_snapshot.to_dict() if task_snapshot.exists else {}
    call = call_snapshot.to_dict() if call_snapshot.exists else None
    if not task_snapshot.exists:
        task = {"state": "Invalidated"}
    gate = write_gate(
        task,
        call,
        owner_id=work.owner_id,
        company_id=work.company_id,
        call_id=work.call_id,
        role_revision=work.role_revision,
    )
    return gate, task, call


def _mark_invalidated(transaction: firestore.Transaction, task_ref) -> None:
    transaction.update(
        task_ref,
        {
            "state": "Invalidated",
            "ownerId": None,
            "errorCategory": "stale_task",
            "lastUpdated": firestore.SERVER_TIMESTAMP,
        },
    )


def list_open_task_ids(
    transaction: firestore.Transaction,
    company_id: str,
    call_id: str,
) -> list[str]:
    database = get_firestore()
    tasks = database.collection("processingTasks")
    ids: list[str] = []
    for item in _tasks_for_call(transaction, tasks, company_id, call_id):
        task_id = item.get("taskId")
        if item.get("state") in {"Pending", "Active"} and isinstance(task_id, str) and task_id:
            ids.append(task_id)
    return ids


def invalidate_open_tasks(
    transaction: firestore.Transaction,
    company_id: str,
    call_id: str,
) -> None:
    database = get_firestore()
    tasks = database.collection("processingTasks")
    stamp = firestore.SERVER_TIMESTAMP
    for item in _tasks_for_call(transaction, tasks, company_id, call_id):
        task_id = item.get("taskId")
        if item.get("state") not in {"Pending", "Active"} or not isinstance(task_id, str):
            continue
        transaction.update(
            tasks.document(task_id),
            {
                "state": "Invalidated",
                "ownerId": None,
                "errorCategory": "stale_task",
                "lastUpdated": stamp,
            },
        )


def _call_ref(database: firestore.Client, company_id: str, call_id: str):
    return (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )


def _refs(database: firestore.Client, work: TaskWork):
    return (
        database.collection("processingTasks").document(work.task_id),
        _call_ref(database, work.company_id, work.call_id),
    )
