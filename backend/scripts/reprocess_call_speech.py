"""Tamamlanmış bir çağrının konuşma + değerlendirme hattını yeniden kuyruğa alır.

Yalnızca belirtilen callId; transkript yeniden yazılır ve değerlendirme silinir.

  cd backend
  ./venv/bin/python scripts/reprocess_call_speech.py --company-id sirket-a --call-id C-029
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from firebase_admin import firestore  # noqa: E402

from core.firebase import get_firestore, init_firebase_for_startup  # noqa: E402
from repositories.tasks import _task_ids_for_call, claim_speech_task  # noqa: E402
from services.call_signals import cleared_signal_update  # noqa: E402
from services.processing import process_claimed  # noqa: E402
from services.review_rules import cleared_calibration, cleared_duration_update  # noqa: E402
from services.talk_metrics import cleared_talk_metrics  # noqa: E402

SPEECH_TASK_FIELDS = (
    "taskId",
    "companyId",
    "callId",
    "stage",
    "state",
    "roleRevision",
    "ownerId",
    "errorCategory",
)


def _speech_task_body(company_id: str, call_id: str, task_id: str, revision: int) -> dict:
    return {
        "taskId": task_id,
        "companyId": company_id,
        "callId": call_id,
        "stage": "speech",
        "state": "Pending",
        "roleRevision": revision,
        "ownerId": None,
        "errorCategory": None,
    }


def _call_ref(database, company_id: str, call_id: str):
    return (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )


def enqueue_speech_rerun(company_id: str, call_id: str) -> str:
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    tasks = database.collection("processingTasks")
    task_id = uuid4().hex
    known_task_ids = _task_ids_for_call(tasks, company_id, call_id)
    delete_refs: list[firestore.DocumentReference] = []
    for evaluation in call_ref.collection("evaluations").stream():
        delete_refs.append(evaluation.reference)
        for item in evaluation.reference.collection("items").stream():
            delete_refs.append(item.reference)
    transaction = database.transaction()

    @firestore.transactional
    def _run(transaction: firestore.Transaction) -> int:
        snap = call_ref.get(transaction=transaction)
        if not snap.exists:
            raise SystemExit(f"Çağrı bulunamadı: {call_id}")
        call = snap.to_dict() or {}
        if call.get("companyId") != company_id:
            raise SystemExit(f"Şirket uyuşmuyor: {call_id}")
        if call.get("processingStatus") == "Deleting":
            raise SystemExit("Çağrı siliniyor.")
        revision = call.get("roleRevision")
        if not isinstance(revision, int):
            raise SystemExit("roleRevision geçersiz.")
        open_tasks: list[dict] = []
        for old_id in known_task_ids:
            task_snap = tasks.document(old_id).get(transaction=transaction)
            if not task_snap.exists:
                continue
            data = task_snap.to_dict() or {}
            if data.get("companyId") != company_id or data.get("callId") != call_id:
                continue
            data["taskId"] = old_id
            open_tasks.append(data)
        for ref in delete_refs:
            transaction.delete(ref)
        stamp = firestore.SERVER_TIMESTAMP
        for item in open_tasks:
            if item.get("state") not in {"Pending", "Active"}:
                continue
            transaction.update(
                tasks.document(str(item["taskId"])),
                {
                    "state": "Invalidated",
                    "ownerId": None,
                    "errorCategory": "stale_task",
                    "lastUpdated": stamp,
                },
            )
        body = _speech_task_body(company_id, call_id, task_id, revision)
        body["createdAt"] = stamp
        body["lastUpdated"] = stamp
        transaction.set(tasks.document(task_id), body)
        transaction.update(
            call_ref,
            {
                "processingStatus": "Pending",
                "processingStage": "speech",
                "currentScore": None,
                "originalScore": None,
                "evaluationStatus": None,
                "knockoutFailed": False,
                "errorCategory": None,
                "errorMessage": None,
                **cleared_signal_update(),
                **cleared_talk_metrics(),
                **cleared_calibration(),
                **cleared_duration_update(),
            },
        )
        return revision

    _run(transaction)
    return task_id


def run_until_done(company_id: str, call_id: str, *, timeout_s: float = 900.0) -> None:
    owner = uuid4().hex
    deadline = time.perf_counter() + timeout_s
    database = get_firestore()
    call_ref = _call_ref(database, company_id, call_id)
    while time.perf_counter() < deadline:
        work = claim_speech_task(owner)
        if work is None:
            snap = call_ref.get()
            data = snap.to_dict() or {} if snap.exists else {}
            status = data.get("processingStatus")
            if status in {"Completed", "Failed", "Role Review"}:
                print(f"callId={call_id} processingStatus={status}")
                return
            time.sleep(2.0)
            continue
        if work.company_id != company_id or work.call_id != call_id:
            raise SystemExit(
                f"Beklenmeyen görev: {work.call_id} (yalnızca {call_id} işlenmeli)."
            )
        print(f"İşleniyor stage={work.stage} taskId={work.task_id}")
        process_claimed(work)
    raise SystemExit("Zaman aşımı: işlem tamamlanmadı.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Çağrı konuşma hattını yeniden çalıştır")
    parser.add_argument("--company-id", default="sirket-a")
    parser.add_argument("--call-id", required=True)
    parser.add_argument("--timeout", type=float, default=900.0)
    args = parser.parse_args()
    init_firebase_for_startup()
    task_id = enqueue_speech_rerun(args.company_id, args.call_id)
    print(f"Kuyruk: taskId={task_id} stage=speech")
    run_until_done(args.company_id, args.call_id, timeout_s=args.timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())