"""Tamamlanmış bir çağrının evaluation kaydına transcriptCorrections yazar (yeniden değerlendirme yok)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from core.config import settings  # noqa: E402
from core.firebase import get_firestore  # noqa: E402
from repositories.evaluations import evaluation_id_for, load_call_inputs  # noqa: E402
from workers.evaluation import normalize_segments, request_transcript_corrections  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--company-id", required=True)
    parser.add_argument("--call-id", required=True)
    args = parser.parse_args()
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()
    if not api_key or not model:
        print("GEMINI yapılandırması eksik.", file=sys.stderr)
        return 1
    database = get_firestore()
    call_ref = (
        database.collection("companies")
        .document(args.company_id)
        .collection("calls")
        .document(args.call_id)
    )
    snapshot = call_ref.get()
    if not snapshot.exists:
        print("Çağrı bulunamadı.", file=sys.stderr)
        return 1
    call = snapshot.to_dict() or {}
    revision = call.get("roleRevision")
    if not isinstance(revision, int):
        print("Geçersiz roleRevision.", file=sys.stderr)
        return 1
    segments, _, _ = load_call_inputs(args.company_id, args.call_id, revision)
    normalized = normalize_segments(segments)
    if normalized is None:
        print("Segmentler uygun değil.", file=sys.stderr)
        return 1
    corrections = request_transcript_corrections(
        normalized,
        api_key,
        model,
        args.call_id,
    )
    evaluation_id = evaluation_id_for(revision)
    evaluation_ref = call_ref.collection("evaluations").document(evaluation_id)
    if not evaluation_ref.get().exists:
        print("Değerlendirme kaydı yok.", file=sys.stderr)
        return 1
    evaluation_ref.update(
        {
            "transcriptCorrections": [
                {
                    "segmentId": item.segment_id,
                    "original": item.original,
                    "corrected": item.corrected,
                    "reason": item.reason,
                }
                for item in corrections
            ]
        }
    )
    print(f"Yazıldı: {len(corrections)} düzeltme → {evaluation_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())