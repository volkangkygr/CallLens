"""Faz 19 Adım 0 — salt okunur baseline ve yerel yedek.

Firestore'dan çağrı özetleri, transkript (segments), questionSnapshot ve
değerlendirme kalemlerini okur; ses ve API anahtarı yazmaz.

Çalıştırma (onay sonrası), backend/ içinden:

  python scripts/baseline_phase19.py

  python scripts/baseline_phase19.py --company-id sirket-a \\
      --focus C-010,C-012,C-013 --include-all
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.firebase import get_firestore  # noqa: E402

BENCHMARK_DIR = BACKEND_DIR / "benchmark"
DEFAULT_COMPANY = "sirket-a"
DEFAULT_FOCUS = ("C-010", "C-012", "C-013")
SKIP_CALL_FIELDS = frozenset(
    {
        "audioPath",
        "csatToken",
    }
)


def _iso(value: object) -> str | None:
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return None
    if isinstance(value, str):
        return value
    return None


def _json_safe(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "isoformat"):
        return _iso(value)
    return str(value)


def _load_collection(ref) -> list[dict]:
    items: list[dict] = []
    for doc in ref.stream():
        data = doc.to_dict() or {}
        if "segmentId" not in data and doc.id:
            data.setdefault("questionId", doc.id)
        items.append(_json_safe(data))
    return items


def _sort_segments(segments: list[dict]) -> list[dict]:
    return sorted(
        segments,
        key=lambda item: (
            item.get("order") if isinstance(item.get("order"), int) else 0,
            str(item.get("segmentId") or ""),
        ),
    )


def _sort_questions(questions: list[dict]) -> list[dict]:
    return sorted(questions, key=lambda item: str(item.get("questionId") or ""))


def _evaluation_for_call(call_ref, role_revision: int) -> dict | None:
    evaluation_id = f"EV-{role_revision:03d}"
    snap = call_ref.collection("evaluations").document(evaluation_id).get()
    if not snap.exists:
        evaluations = list(call_ref.collection("evaluations").limit(20).stream())
        if not evaluations:
            return None
        best = None
        for document in evaluations:
            data = document.to_dict() or {}
            rev = data.get("roleRevision")
            if isinstance(rev, int) and rev == role_revision:
                best = document
                break
        if best is None:
            best = max(
                evaluations,
                key=lambda doc: (doc.to_dict() or {}).get("roleRevision") or 0,
            )
        snap = best
    data = snap.to_dict() or {}
    items = _load_collection(snap.reference.collection("items"))
    items.sort(key=lambda item: str(item.get("questionId") or ""))
    return {
        "evaluationId": data.get("evaluationId") or snap.id,
        "roleRevision": data.get("roleRevision"),
        "status": data.get("status"),
        "originalScore": data.get("originalScore"),
        "currentScore": data.get("currentScore"),
        "items": items,
    }


def _call_record(company_id: str, call_id: str) -> dict | None:
    database = get_firestore()
    call_ref = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )
    snap = call_ref.get()
    if not snap.exists:
        return None
    raw = snap.to_dict() or {}
    role_revision = raw.get("roleRevision")
    if not isinstance(role_revision, int):
        role_revision = 1
    meta = {
        key: _json_safe(value)
        for key, value in raw.items()
        if key not in SKIP_CALL_FIELDS
    }
    segments = _sort_segments(_load_collection(call_ref.collection("segments")))
    question_snapshot = _sort_questions(
        _load_collection(call_ref.collection("questionSnapshot"))
    )
    evaluation = _evaluation_for_call(call_ref, role_revision)
    knockout_ids = {
        str(item.get("questionId"))
        for item in question_snapshot
        if item.get("knockout") is True and isinstance(item.get("questionId"), str)
    }
    item_stats = _item_stats(evaluation, knockout_ids)
    return {
        "callId": call_id,
        "meta": meta,
        "segments": segments,
        "questionSnapshot": question_snapshot,
        "evaluation": evaluation,
        "itemStats": item_stats,
    }


def _item_stats(evaluation: dict | None, knockout_ids: set[str]) -> dict:
    if not evaluation:
        return {
            "itemCount": 0,
            "unresolvedCount": 0,
            "uncertaintyCount": 0,
            "knockoutNoCount": 0,
        }
    items = evaluation.get("items") or []
    unresolved = 0
    uncertainty = 0
    knockout_no = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        ai = item.get("aiAnswer")
        qid = item.get("questionId")
        if ai == "Unresolved":
            unresolved += 1
        if item.get("uncertaintyFlag") is True:
            uncertainty += 1
        if qid in knockout_ids and ai == "No" and not item.get("reviewerDecision"):
            knockout_no += 1
    return {
        "itemCount": len(items),
        "unresolvedCount": unresolved,
        "uncertaintyCount": uncertainty,
        "knockoutNoCount": knockout_no,
    }


def _aggregate(calls: list[dict], focus_ids: tuple[str, ...]) -> dict:
    status = Counter()
    eval_failed = 0
    knockout_failed = 0
    provisional = 0
    unresolved_items = 0
    uncertainty_items = 0
    durations: list[float] = []
    focus_set = set(focus_ids)

    for entry in calls:
        meta = entry.get("meta") or {}
        call_id = entry.get("callId")
        proc = meta.get("processingStatus")
        if isinstance(proc, str):
            status[proc] += 1
        if proc == "Failed" and meta.get("errorCategory") == "evaluation_failed":
            eval_failed += 1
        if meta.get("knockoutFailed") is True:
            knockout_failed += 1
        if meta.get("evaluationStatus") == "Provisional":
            provisional += 1
        stats = entry.get("itemStats") or {}
        unresolved_items += int(stats.get("unresolvedCount") or 0)
        uncertainty_items += int(stats.get("uncertaintyCount") or 0)
        for field in ("activeSeconds", "endToEndSeconds", "queueWaitSeconds"):
            value = meta.get(field)
            if isinstance(value, (int, float)) and call_id in focus_set:
                durations.append(float(value))

    return {
        "callCount": len(calls),
        "processingStatus": dict(status),
        "evaluationFailedCalls": eval_failed,
        "knockoutFailedCalls": knockout_failed,
        "provisionalCalls": provisional,
        "totalUnresolvedItems": unresolved_items,
        "totalUncertaintyItems": uncertainty_items,
        "focusCallIds": list(focus_ids),
        "focusDurationsSeconds": {
            "samples": len(durations),
            "activeSecondsList": durations,
        },
    }


def _list_call_ids(company_id: str) -> list[str]:
    database = get_firestore()
    ref = database.collection("companies").document(company_id).collection("calls")
    ids: list[str] = []
    for doc in ref.stream():
        data = doc.to_dict() or {}
        if data.get("processingStatus") == "Deleting":
            continue
        ids.append(doc.id)
    ids.sort()
    return ids


def _parse_call_ids(raw: str | None, include_all: bool, company_id: str) -> list[str]:
    if include_all:
        return _list_call_ids(company_id)
    if raw:
        parts = [item.strip() for item in raw.split(",") if item.strip()]
        return parts
    combined = list(dict.fromkeys([*DEFAULT_FOCUS, *_list_call_ids(company_id)]))
    return combined


def main() -> int:
    parser = argparse.ArgumentParser(description="Faz 19 baseline (salt okunur)")
    parser.add_argument("--company-id", default=DEFAULT_COMPANY)
    parser.add_argument(
        "--focus",
        default=",".join(DEFAULT_FOCUS),
        help="Özet tablosunda süre için izlenen çağrılar",
    )
    parser.add_argument(
        "--call-ids",
        default=None,
        help="Yedeklenecek çağrılar (virgül). Boş ve --include-all yoksa: focus + tüm çağrılar",
    )
    parser.add_argument(
        "--include-all",
        action="store_true",
        help="Şirketteki tüm çağrıları yedekle",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="JSON yolu (varsayılan: backend/benchmark/phase19-baseline-<utc>.json)",
    )
    args = parser.parse_args()

    focus_ids = tuple(
        item.strip() for item in args.focus.split(",") if item.strip()
    ) or DEFAULT_FOCUS

    call_ids = _parse_call_ids(args.call_ids, args.include_all, args.company_id)
    if not call_ids:
        print("Çağrı bulunamadı.", file=sys.stderr)
        return 1

    calls: list[dict] = []
    missing: list[str] = []
    for call_id in call_ids:
        record = _call_record(args.company_id, call_id)
        if record is None:
            missing.append(call_id)
            continue
        calls.append(record)

    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or (BENCHMARK_DIR / f"phase19-baseline-{stamp}.json")

    payload = {
        "schema": "calllens-phase19-baseline-v1",
        "capturedAtUtc": stamp,
        "companyId": args.company_id,
        "addressQuestionIdsNote": (
            "19a için .env: ADDRESS_QUESTION_IDS. Şu an öneri: S-003 "
            "(canlı metinleri questionSnapshot altında doğrulayın)."
        ),
        "summary": _aggregate(calls, focus_ids),
        "missingCallIds": missing,
        "calls": calls,
    }

    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = payload["summary"]
    print(f"Yedek: {output}")
    print(f"Şirket: {args.company_id} | çağrı: {summary['callCount']} | eksik: {len(missing)}")
    print(
        "evaluation_failed çağrı: {ef} | Kritik İhlal: {ko} | Geçici: {pr}".format(
            ef=summary["evaluationFailedCalls"],
            ko=summary["knockoutFailedCalls"],
            pr=summary["provisionalCalls"],
        )
    )
    print(
        "Unresolved madde (toplam): {u} | uncertaintyFlag (toplam): {c}".format(
            u=summary["totalUnresolvedItems"],
            c=summary["totalUncertaintyItems"],
        )
    )
    if missing:
        print("Bulunamayan callId:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())