#!/usr/bin/env python3
"""Adım A: Groq ham segmentleri + pyannote turn'leri → Gemini ile konuşmacı/segment denemesi."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from core.config import settings  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402


class AlignedLine(BaseModel):
    start: float
    end: float
    speaker: str = Field(description="SPEAKER_00 veya SPEAKER_01")
    text: str
    groq_ids: list[int] = Field(default_factory=list)


class AlignResponse(BaseModel):
    lines: list[AlignedLine]
    dropped_groq_ids: list[int] = Field(default_factory=list)
    notes: str = ""


def _slim_groq(raw: list[dict]) -> list[dict]:
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        out.append(
            {
                "id": item.get("id"),
                "start": round(float(item.get("start", 0)), 2),
                "end": round(float(item.get("end", 0)), 2),
                "text": text,
            }
        )
    return out


def _slim_pyannote(raw: list[dict]) -> list[dict]:
    out: list[dict] = []
    for turn in raw:
        out.append(
            {
                "start": round(float(turn["start"]), 2),
                "end": round(float(turn["end"]), 2),
                "speaker": turn["speaker"],
            }
        )
    return sorted(out, key=lambda row: (row["start"], row["end"]))


def _build_prompt(groq: list[dict], pyannote: list[dict]) -> str:
    return "\n".join(
        [
            "Türkçe çağrı merkezi banka kaydı. SPEAKER_00 genelde temsilci, SPEAKER_01 müşteri.",
            "Girdi 1 — Groq/Whisper segmentleri (id, start, end, text). Hiçbir id'yi atlama.",
            "Girdi 2 — Pyannote konuşmacı zaman aralıkları (kaba rehber; çelişkide diyalog akışı ve hitap öncelikli).",
            "",
            "Görev:",
            "- Her Groq id en az bir çıktı satırında groq_ids içinde yer alsın.",
            "- Tek Groq segmentinde soru+cevap varsa (ör. Size mi ait? / Hayır bana ait değil) satırlara böl.",
            "- Birleşik uzun segmentleri anlamlı cümle sınırlarından böl; zaman damgalarını groq start/end ile tutarlı tut.",
            "- Metni hafifçe düzeltebilirsin (telefon ASR bozukluğu) ama anlamı ve kanıt cümlesini koru.",
            "- Kısa müşteri yanıtları (Evet, Hayır, Tamam) müşteriye (SPEAKER_01) ait olmalı.",
            "",
            "Yanıt: JSON şemasına uygun AlignResponse (lines, dropped_groq_ids boş olmalı, notes kısa).",
            "",
            "GROQ_SEGMENTS_JSON:",
            json.dumps(groq, ensure_ascii=False),
            "",
            "PYANNOTE_TURNS_JSON:",
            json.dumps(pyannote, ensure_ascii=False),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--groq-json", type=Path, required=True)
    parser.add_argument("--pyannote-json", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=BACKEND / "benchmark" / "gemini-align-probe.json")
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--export-prompt",
        type=Path,
        default=None,
        help="Prompt dosyası yaz (AI Studio için).",
    )
    parser.add_argument(
        "--prompt-only",
        action="store_true",
        help="Yalnızca --export-prompt; API çağrısı yok.",
    )
    args = parser.parse_args()

    key = settings.gemini_api_key.strip()
    if not key:
        raise SystemExit("GEMINI_API_KEY yok")
    model = (args.model or settings.gemini_model).strip()

    groq_raw = json.loads(args.groq_json.read_text(encoding="utf-8"))
    if isinstance(groq_raw, dict) and "segments" in groq_raw:
        groq_raw = groq_raw["segments"]
    py_raw = json.loads(args.pyannote_json.read_text(encoding="utf-8"))
    groq = _slim_groq(groq_raw)
    pyannote = _slim_pyannote(py_raw)
    prompt = _build_prompt(groq, pyannote)
    if args.export_prompt is not None:
        args.export_prompt.parent.mkdir(parents=True, exist_ok=True)
        args.export_prompt.write_text(prompt, encoding="utf-8")
        print(f"prompt -> {args.export_prompt} ({len(prompt)} chars)")
    if args.prompt_only:
        return

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    started = time.perf_counter()
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=AlignResponse,
            temperature=0.2,
        ),
    )
    duration_ms = int((time.perf_counter() - started) * 1000)

    parsed = getattr(response, "parsed", None)
    if parsed is None:
        text = getattr(response, "text", "") or ""
        payload = json.loads(text) if text else {}
    elif hasattr(parsed, "model_dump"):
        payload = parsed.model_dump()
    else:
        payload = parsed

    groq_ids = {item["id"] for item in groq if item.get("id") is not None}
    covered: set[int] = set()
    for line in payload.get("lines", []):
        for gid in line.get("groq_ids", []):
            covered.add(int(gid))

    report = {
        "model": model,
        "durationMs": duration_ms,
        "groqSegmentCount": len(groq),
        "pyannoteTurnCount": len(pyannote),
        "outputLineCount": len(payload.get("lines", [])),
        "groqIdsCovered": len(covered),
        "groqIdsMissing": sorted(groq_ids - covered),
        "droppedReported": payload.get("dropped_groq_ids", []),
        "notes": payload.get("notes", ""),
        "linesPreview": [
            {
                "start": line.get("start"),
                "end": line.get("end"),
                "speaker": line.get("speaker"),
                "groq_ids": line.get("groq_ids"),
                "text_preview": (line.get("text") or "")[:100],
            }
            for line in payload.get("lines", [])[:120]
        ],
        "linesFull": payload.get("lines", []),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("linesFull", "linesPreview")}, indent=2))
    print(f"lines={report['outputLineCount']} covered_ids={report['groqIdsCovered']}/{len(groq)}")
    if report["groqIdsMissing"]:
        print("missing ids:", report["groqIdsMissing"][:20], "..." if len(report["groqIdsMissing"]) > 20 else "")


if __name__ == "__main__":
    main()