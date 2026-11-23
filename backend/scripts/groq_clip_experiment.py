"""Groq whisper vs yerel MLX — kesit karşılaştırması (C-010 deneyi).

Salt okuma: Firestore segmentleri; ses yerel disk. Firestore'a yazmaz, çağrıyı yeniden
işlemez.

  export GROQ_API_KEY='…'
  cd backend && ./venv/bin/python scripts/groq_clip_experiment.py

  # Tek model:
  ... --model whisper-large-v3-turbo

  # Üçlü rapor (mlx + iki Groq): her iki modeli verin veya hiç vermeyin (varsayılan ikisi).
  ... --model whisper-large-v3 --model whisper-large-v3-turbo
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import AUDIO_SAMPLE_RATE, settings  # noqa: E402
from core.firebase import get_firestore  # noqa: E402
from services.audio_files import resolve_stored_audio  # noqa: E402
from workers import speech  # noqa: E402

BENCHMARK_DIR = BACKEND_DIR / "benchmark"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL_V3 = "whisper-large-v3"
GROQ_MODEL_TURBO = "whisper-large-v3-turbo"
GROQ_MODEL_CHOICES = (GROQ_MODEL_V3, GROQ_MODEL_TURBO)
DEFAULT_COMPANY = "sirket-a"
DEFAULT_CALL = "C-010"
MAX_429_RETRIES = 2
HIGHLIGHT_SEGMENTS = ("SEG-001", "SEG-002", "SEG-007")
_TEXT_MARKS = re.compile(r"[^\w\s]", re.UNICODE)


def _norm_text(text: str) -> str:
    folded = text.replace("İ", "i").replace("I", "ı").casefold()
    return " ".join(_TEXT_MARKS.sub("", folded).split())


def _load_segments(company_id: str, call_id: str) -> list[dict]:
    database = get_firestore()
    call_ref = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
    )
    snap = call_ref.get()
    if not snap.exists:
        raise SystemExit(f"Çağrı bulunamadı: {call_id}")
    rows: list[dict] = []
    for doc in call_ref.collection("segments").stream():
        data = doc.to_dict() or {}
        sid = data.get("segmentId") or doc.id
        rows.append(
            {
                "segmentId": str(sid),
                "order": data.get("order"),
                "speakerLabel": str(data.get("speakerLabel") or ""),
                "startTime": float(data.get("startTime") or 0.0),
                "endTime": float(data.get("endTime") or 0.0),
                "mlxText": str(data.get("text") or "").strip(),
            }
        )
    rows.sort(
        key=lambda item: (
            item["order"] if isinstance(item["order"], int) else 0,
            item["segmentId"],
        )
    )
    if not rows:
        raise SystemExit(f"Segment yok: {call_id}")
    return rows


def _audio_path(company_id: str, call_id: str) -> Path:
    database = get_firestore()
    snap = (
        database.collection("companies")
        .document(company_id)
        .collection("calls")
        .document(call_id)
        .get()
    )
    if not snap.exists:
        raise SystemExit(f"Çağrı meta yok: {call_id}")
    audio_path = (snap.to_dict() or {}).get("audioPath")
    if not isinstance(audio_path, str):
        raise SystemExit("audioPath eksik")
    return resolve_stored_audio(company_id, call_id, audio_path)


def _clip_index_from_diarization(samples, duration: float) -> dict[tuple, dict]:
    token = settings.hf_token.strip()
    if not token:
        raise SystemExit("--exact-slices için HF_TOKEN gerekir (.env)")
    turns, _load_s, _run_s, _peak, _device = speech._diarize(samples, token)
    clips = speech.clip_turns(turns, duration, samples)
    index: dict[tuple, dict] = {}
    for clip in clips:
        key = (
            str(clip.get("speaker") or ""),
            round(float(clip["start"]), 3),
            round(float(clip["end"]), 3),
        )
        index[key] = clip
    return index


def _window_for_segment(
    segment: dict,
    clip_index: dict[tuple, dict] | None,
    duration: float,
) -> tuple[float, float, str]:
    if clip_index is not None:
        key = (
            segment["speakerLabel"],
            round(segment["startTime"], 3),
            round(segment["endTime"], 3),
        )
        clip = clip_index.get(key)
        if clip is not None:
            return (
                float(clip["slice_start"]),
                float(clip["slice_end"]),
                "clip-slice",
            )
    start = max(0.0, segment["startTime"])
    end = min(duration, segment["endTime"]) if duration > 0 else segment["endTime"]
    if end < start:
        end = start
    return start, end, "segment-core"


def _extract_pcm16(samples, start_s: float, end_s: float) -> bytes:
    import numpy as np

    total = len(samples)
    start = int(start_s * AUDIO_SAMPLE_RATE)
    end = int(end_s * AUDIO_SAMPLE_RATE)
    if start < 0:
        start = 0
    if end > total:
        end = total
    if end <= start:
        return b""
    window = np.asarray(samples[start:end], dtype=np.float64)
    ints = (np.clip(window, -1.0, 1.0) * 32767.0).astype("<i2")
    return ints.tobytes()


def _write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(AUDIO_SAMPLE_RATE)
        handle.writeframes(pcm)


def _multipart_body(file_path: Path, fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = f"----groq{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(f"{value}\r\n".encode())
    chunks.append(f"--{boundary}\r\n".encode())
    filename = file_path.name
    chunks.append(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
    )
    chunks.append(b"Content-Type: audio/wav\r\n\r\n")
    chunks.append(file_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    body = b"".join(chunks)
    content_type = f"multipart/form-data; boundary={boundary}"
    return body, content_type


def _groq_transcribe(
    api_key: str,
    wav_path: Path,
    model: str,
    *,
    stats: dict[str, int | float],
) -> tuple[str, float]:
    fields = {
        "model": model,
        "language": "tr",
        "response_format": "text",
        "temperature": "0",
    }
    body, content_type = _multipart_body(wav_path, fields)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": content_type,
        "User-Agent": "CallLens-groq-clip-experiment/1.0",
        "Accept": "application/json, text/plain, */*",
    }
    attempt = 0
    while True:
        started = time.perf_counter()
        request = urllib.request.Request(GROQ_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                raw = response.read().decode("utf-8", errors="replace").strip()
            elapsed = time.perf_counter() - started
            return raw, elapsed
        except urllib.error.HTTPError as error:
            elapsed = time.perf_counter() - started
            if error.code == 429 and attempt < MAX_429_RETRIES:
                stats["http429"] = int(stats.get("http429", 0)) + 1
                retry_after = error.headers.get("Retry-After")
                wait_s = 60.0
                if retry_after:
                    try:
                        wait_s = float(retry_after)
                    except ValueError:
                        pass
                time.sleep(max(0.0, wait_s))
                attempt += 1
                continue
            detail = ""
            try:
                detail = error.read().decode("utf-8", errors="replace")[:200]
            except Exception:
                pass
            raise SystemExit(
                f"Groq HTTP {error.code} model={model} ({elapsed:.1f}s): {detail}"
            ) from error
        except urllib.error.URLError as error:
            raise SystemExit(f"Groq ağ hatası: {error.reason}") from error


def _short(text: str, width: int = 36) -> str:
    text = text.replace("\n", " ").strip()
    if len(text) <= width:
        return text
    return text[: width - 3] + "..."


def _groq_text(row: dict, model: str) -> str:
    by_model = row.get("groqByModel") or {}
    entry = by_model.get(model) or {}
    if isinstance(entry, dict):
        return str(entry.get("text") or "")
    return str(row.get("groqText") or "")


def _triple_differs(row: dict, models: list[str]) -> bool:
    mlx = _norm_text(row.get("mlxText") or "")
    texts = [_norm_text(_groq_text(row, model)) for model in models]
    if len(models) >= 2:
        return mlx != texts[0] or mlx != texts[1] or texts[0] != texts[1]
    return mlx != texts[0]


def _print_dual_summary(
    rows: list[dict],
    models: list[str],
    model_stats: dict[str, dict[str, float | int]],
    wall_s: float,
    call_id: str,
) -> None:
    total = len(rows)
    v3 = models[0] if models else GROQ_MODEL_V3
    turbo = models[1] if len(models) > 1 else None

    groq_pair_diff = 0
    if turbo:
        for row in rows:
            if _norm_text(_groq_text(row, v3)) != _norm_text(_groq_text(row, turbo)):
                groq_pair_diff += 1

    print()
    print(f"callId={call_id}  kesit={total}  duvar_s={wall_s:.1f}s")
    for model in models:
        st = model_stats[model]
        print(
            f"  {model}: istek={st['requests']} 429={st['http429']} "
            f"groq_s={float(st['groq_s']):.1f}"
        )
    if turbo:
        print(f"  groq_v3_vs_turbo_farklı(normalize)={groq_pair_diff}/{total}")
    print()

    col_w = 36
    header = f"{'ID':<10} {'MLX':<{col_w}} "
    if turbo:
        header += f"{'Groq-v3':<{col_w}} {'Groq-turbo':<{col_w}}"
    else:
        header += f"{'Groq':<{col_w}}"
    print(header)
    print("-" * len(header.encode("utf-8")))

    by_id = {row["segmentId"]: row for row in rows}

    def _print_row(row: dict) -> None:
        sid = row["segmentId"]
        mlx = _short(row.get("mlxText") or "", col_w)
        if turbo:
            g3 = _short(_groq_text(row, v3), col_w)
            gt = _short(_groq_text(row, turbo), col_w)
            print(f"{sid:<10} {mlx:<{col_w}} {g3:<{col_w}} {gt:<{col_w}}")
        else:
            g = _short(_groq_text(row, models[0]), col_w)
            print(f"{sid:<10} {mlx:<{col_w}} {g:<{col_w}}")

    if turbo:
        print("Öne çıkan:")
        for sid in HIGHLIGHT_SEGMENTS:
            row = by_id.get(sid)
            if row:
                _print_row(row)
        print()
        print("İlk 15 farklı (normalize, mlx/v3/turbo):")
        shown = 0
        printed_ids: set[str] = set()
        for row in rows:
            if not _triple_differs(row, [v3, turbo]):
                continue
            if row["segmentId"] in HIGHLIGHT_SEGMENTS:
                continue
            _print_row(row)
            printed_ids.add(row["segmentId"])
            shown += 1
            if shown >= 15:
                break
        if shown == 0:
            print("(mlx, v3 ve turbo normalize eşit — öne çıkanlar dışında fark yok)")
    else:
        same = sum(
            1
            for row in rows
            if _norm_text(row.get("mlxText") or "") == _norm_text(_groq_text(row, models[0]))
        )
        print(f"mlx_vs_groq_aynı(normalize)={same}/{total}")
        print("İlk 10 farklı:")
        shown = 0
        for row in rows:
            if _norm_text(row.get("mlxText") or "") == _norm_text(_groq_text(row, models[0])):
                continue
            _print_row(row)
            shown += 1
            if shown >= 10:
                break


def _resolve_models(args_models: list[str] | None) -> list[str]:
    if not args_models:
        return [GROQ_MODEL_V3, GROQ_MODEL_TURBO]
    seen: list[str] = []
    for name in args_models:
        if name not in seen:
            seen.append(name)
    return seen


def main() -> None:
    parser = argparse.ArgumentParser(description="Groq kesit deneyi (salt okuma).")
    parser.add_argument("--company-id", default=DEFAULT_COMPANY)
    parser.add_argument("--call-id", default=DEFAULT_CALL)
    parser.add_argument(
        "--model",
        action="append",
        choices=GROQ_MODEL_CHOICES,
        dest="models",
        metavar="MODEL",
        help=(
            "whisper-large-v3 ve/veya whisper-large-v3-turbo. "
            "Verilmezse ikisi birden (üçlü rapor)."
        ),
    )
    parser.add_argument(
        "--exact-slices",
        action="store_true",
        help="Pyannote+clip_turns ile slice_start/end (onaylı; HF_TOKEN gerekir).",
    )
    args = parser.parse_args()
    call_id = args.call_id
    if call_id != "C-010":
        raise SystemExit("Bu deney yalnızca C-010 ile çalıştırılmalıdır.")

    models = _resolve_models(args.models)
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GROQ_API_KEY ortam değişkeni tanımlı değil.")

    segments = _load_segments(args.company_id, call_id)
    source = _audio_path(args.company_id, call_id)
    normalized: Path | None = None
    model_stats: dict[str, dict[str, float | int]] = {
        model: {"requests": 0, "http429": 0, "groq_s": 0.0} for model in models
    }
    wall_started = time.perf_counter()
    results: list[dict] = []
    slice_mode_note = "segment-core"

    try:
        normalized = speech._normalize_audio(source)
        samples = speech._load_wav(normalized)
        duration = len(samples) / AUDIO_SAMPLE_RATE
        clip_index: dict[tuple, dict] | None = None
        if args.exact_slices:
            clip_index = _clip_index_from_diarization(samples, duration)
            slice_mode_note = "clip-slice"
            unmatched = 0
            for seg in segments:
                key = (
                    seg["speakerLabel"],
                    round(seg["startTime"], 3),
                    round(seg["endTime"], 3),
                )
                if key not in clip_index:
                    unmatched += 1
            if unmatched:
                print(
                    f"Uyarı: {unmatched} segment clip eşleşmedi; "
                    "segment-core penceresi kullanılacak."
                )

        with tempfile.TemporaryDirectory(prefix="groq_clip_") as tmp:
            tmp_path = Path(tmp)
            total_segs = len(segments)
            for idx, seg in enumerate(segments, start=1):
                start_s, end_s, mode = _window_for_segment(seg, clip_index, duration)
                pcm = _extract_pcm16(samples, start_s, end_s)
                groq_by: dict[str, dict[str, object]] = {}
                if not pcm:
                    results.append(
                        {
                            "segmentId": seg["segmentId"],
                            "speakerLabel": seg["speakerLabel"],
                            "start": seg["startTime"],
                            "sliceStart": round(start_s, 3),
                            "sliceEnd": round(end_s, 3),
                            "sliceMode": mode,
                            "mlxText": seg["mlxText"],
                            "groqByModel": groq_by,
                            "skipped": "empty_audio",
                        }
                    )
                    continue
                wav_file = tmp_path / f"{seg['segmentId']}.wav"
                _write_wav(wav_file, pcm)
                for model in models:
                    st = model_stats[model]
                    print(f"  [{idx}/{total_segs}] {seg['segmentId']} → {model}", flush=True)
                    groq_text, groq_s = _groq_transcribe(api_key, wav_file, model, stats=st)
                    st["requests"] = int(st["requests"]) + 1
                    st["groq_s"] = float(st["groq_s"]) + groq_s
                    groq_by[model] = {
                        "text": groq_text.strip(),
                        "durationS": round(groq_s, 3),
                    }
                row = {
                    "segmentId": seg["segmentId"],
                    "speakerLabel": seg["speakerLabel"],
                    "start": seg["startTime"],
                    "sliceStart": round(start_s, 3),
                    "sliceEnd": round(end_s, 3),
                    "sliceMode": mode,
                    "mlxText": seg["mlxText"],
                    "groqByModel": groq_by,
                }
                if len(models) == 1:
                    only = models[0]
                    row["groqText"] = _groq_text(row, only)
                    row["groqDurationS"] = groq_by[only]["durationS"]
                    row["textMatch"] = _norm_text(seg["mlxText"]) == _norm_text(row["groqText"])
                results.append(row)
    finally:
        if normalized is not None:
            normalized.unlink(missing_ok=True)

    wall_s = time.perf_counter() - wall_started
    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    out_path = BENCHMARK_DIR / f"groq-experiment-{call_id}.json"
    payload = {
        "callId": call_id,
        "companyId": args.company_id,
        "models": models,
        "defaultSliceMode": slice_mode_note,
        "exactSlicesFlag": args.exact_slices,
        "compareNormalize": "tr_casefold_strip_punct",
        "modelStats": model_stats,
        "wallS": round(wall_s, 3),
        "segments": results,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Yazıldı: {out_path}")
    _print_dual_summary(results, models, model_stats, wall_s, call_id)


if __name__ == "__main__":
    main()