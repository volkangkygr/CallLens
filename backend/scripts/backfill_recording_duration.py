"""Çağrı belgelerine recordingDurationSeconds yazar (segment son bitiş süresi)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from google.api_core import exceptions as google_exceptions
from google.api_core import retry as google_retry

from core.firebase import get_firestore  # noqa: E402
from services.talk_metrics import recording_duration_seconds  # noqa: E402

_FIRESTORE_RETRY = google_retry.Retry(
    predicate=google_retry.if_exception_type(google_exceptions.ResourceExhausted),
    initial=2.0,
    maximum=120.0,
    multiplier=2.0,
    deadline=900.0,
)


@_FIRESTORE_RETRY
def _list_call_snapshots(calls_ref):
    return list(calls_ref.stream())


@_FIRESTORE_RETRY
def _segments_from_call(call_ref) -> list[dict]:
    segments: list[dict] = []
    for document in call_ref.collection("segments").order_by("startTime").stream():
        data = document.to_dict() or {}
        label = data.get("speakerLabel")
        if not isinstance(label, str) or not label.strip():
            label = "SPEAKER_00"
        segments.append(
            {
                "speakerLabel": label.strip(),
                "startTime": data.get("startTime"),
                "endTime": data.get("endTime"),
            }
        )
    return segments


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--company-id", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--sleep-ms", type=int, default=150, help="Çağrılar arası bekleme")
    parser.add_argument("--call-id", help="Yalnızca bu çağrı")
    args = parser.parse_args()

    database = get_firestore()
    calls_ref = database.collection("companies").document(args.company_id).collection("calls")

    updated = 0
    skipped = 0
    missing = 0

    if args.call_id:
        stream = [_FIRESTORE_RETRY(calls_ref.document(args.call_id).get)()]
    else:
        stream = _list_call_snapshots(calls_ref)
    for snapshot in stream:
        if not snapshot.exists:
            print("Çağrı bulunamadı.", file=sys.stderr)
            return 1
        call_id = snapshot.id
        data = snapshot.to_dict() or {}
        if data.get("processingStatus") == "Deleting":
            skipped += 1
            continue
        existing = data.get("recordingDurationSeconds")
        if isinstance(existing, (int, float)) and not isinstance(existing, bool) and existing >= 0:
            skipped += 1
            continue

        call_ref = calls_ref.document(call_id)
        duration = recording_duration_seconds(_segments_from_call(call_ref))
        if duration is None:
            missing += 1
            print(f"Atlandı (segment yok): {call_id}")
            continue

        print(f"{'[dry-run] ' if args.dry_run else ''}{call_id} → {duration:.3f}s")
        if not args.dry_run:
            _FIRESTORE_RETRY(call_ref.update)({"recordingDurationSeconds": float(duration)})
            updated += 1
            if args.sleep_ms > 0:
                time.sleep(args.sleep_ms / 1000.0)
        else:
            updated += 1

    print(f"Bitti: yazılan={updated}, zaten dolu/silinen={skipped}, süre yok={missing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())