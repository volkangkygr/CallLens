#!/usr/bin/env python3
"""Groq zaman kapsamı vs kayıtlı segmentler. Ham transkript loglanmaz."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from core.firebase import get_firestore  # noqa: E402
from services.audio_files import resolve_stored_audio  # noqa: E402
from workers.speech import (  # noqa: E402
    SpeechFailed,
    _normalize_audio,
    _transcribe_full_groq,
)


def _intervals(items: list[dict], start_key: str, end_key: str) -> list[tuple[float, float]]:
    spans: list[tuple[float, float]] = []
    for item in items:
        start = float(item.get(start_key, 0.0) or 0.0)
        end = float(item.get(end_key, 0.0) or 0.0)
        if end > start:
            spans.append((start, end))
    if not spans:
        return []
    spans.sort(key=lambda span: span[0])
    merged = [spans[0]]
    for start, end in spans[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _missing_gaps(
    groq_spans: list[tuple[float, float]],
    stored_spans: list[tuple[float, float]],
    *,
    min_gap_s: float,
) -> list[tuple[float, float]]:
    if not groq_spans:
        return []
    missing: list[tuple[float, float]] = []
    cursor = groq_spans[0][0]
    end_limit = groq_spans[-1][1]
    for g_start, g_end in groq_spans:
        covered_until = cursor
        for s_start, s_end in stored_spans:
            if s_end <= g_start or s_start >= g_end:
                continue
            if s_start > covered_until and s_start - covered_until >= min_gap_s:
                missing.append((covered_until, s_start))
            covered_until = max(covered_until, s_end)
        if g_end - covered_until >= min_gap_s:
            missing.append((covered_until, g_end))
        cursor = max(cursor, g_end)
    if end_limit - cursor >= min_gap_s:
        missing.append((cursor, end_limit))
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description="Groq vs Firestore segment zaman kapsamı")
    parser.add_argument("--company-id", default="sirket-a")
    parser.add_argument("--call-id", required=True)
    parser.add_argument("--min-gap-s", type=float, default=3.0)
    args = parser.parse_args()

    db = get_firestore()
    call_ref = db.collection("companies").document(args.company_id).collection("calls").document(
        args.call_id
    )
    call = call_ref.get()
    if not call.exists:
        raise SystemExit("Çağrı bulunamadı")
    data = call.to_dict() or {}
    audio_path = str(data.get("audioPath") or "")
    path = resolve_stored_audio(args.company_id, args.call_id, audio_path)
    normalized = _normalize_audio(path)
    try:
        asr_segments, groq_429 = _transcribe_full_groq(normalized)
    except SpeechFailed as error:
        raise SystemExit(f"Groq başarısız: {error.category}") from error
    finally:
        normalized.unlink(missing_ok=True)

    groq_spans = _intervals(
        [{"start": s.get("start"), "end": s.get("end")} for s in asr_segments],
        "start",
        "end",
    )
    stored: list[dict] = []
    for doc in call_ref.collection("segments").stream():
        row = doc.to_dict() or {}
        stored.append(
            {
                "start": row.get("startTime"),
                "end": row.get("endTime"),
            }
        )
    stored_spans = _intervals(stored, "start", "end")
    gaps = _missing_gaps(groq_spans, stored_spans, min_gap_s=args.min_gap_s)
    groq_covered = sum(end - start for start, end in groq_spans)
    stored_covered = sum(end - start for start, end in stored_spans)
    report = {
        "callId": args.call_id,
        "groq429": groq_429,
        "groqSegmentCount": len(asr_segments),
        "storedSegmentCount": len(stored),
        "groqCoveredSeconds": round(groq_covered, 2),
        "storedCoveredSeconds": round(stored_covered, 2),
        "missingGapsOverMinGapS": [
            {"start": a, "end": b, "duration": round(b - a, 2)} for a, b in gaps
        ],
    }
    out = BACKEND / "benchmark" / f"asr-coverage-{args.call_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()