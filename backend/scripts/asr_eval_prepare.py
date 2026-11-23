"""ASR referans seti hazırlığı — salt okuma, benchmark çıktısı.

Firestore yazmaz. Çıktı: backend/benchmark/asr_eval/ (Git dışı).

  cd backend
  ./venv/bin/python scripts/asr_eval_prepare.py --skip-groq --skip-gemini
  ./venv/bin/python scripts/asr_eval_prepare.py   # GROQ_API_KEY + GEMINI_API_KEY gerekir

Groq: yalnız whisper-large-v3. Gemini isteği öncesi transcribe dokümanı doğrulanır.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = BACKEND_DIR / "benchmark"
for path in (BACKEND_DIR, BENCHMARK_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from core.config import AUDIO_SAMPLE_RATE, settings  # noqa: E402
from workers import speech  # noqa: E402
from wer import normalize_token as _norm_token  # noqa: E402
from wer import normalize_text_for_align  # noqa: E402

BASELINE_PATH = BENCHMARK_DIR / "phase19-baseline-20261122T141945Z.json"
AUDIO_DIR = BACKEND_DIR / "storage" / "audio" / "sirket-a"
EVAL_ROOT = BACKEND_DIR / "benchmark" / "asr_eval"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"
GEMINI_DOC_URL = "https://ai.google.dev/gemini-api/docs/transcribe"
WINDOW_S = 60.0
ALIGN_MIN_RATIO = 0.55
CONTROL_PER_WINDOW = 3
CONTROL_LEN_S = 4.0
RNG = random.Random(4902)

SELECTED = (
    ("C-010", "ec240594"),
    ("C-014", "e5a9c961"),
    ("C-016", "78e7888e"),
    ("C-005", "1dffb3c9"),
    ("C-011", "75f49580"),
)


def _norm(text: str) -> str:
    return normalize_text_for_align(text)


def _load_baseline() -> dict[str, dict]:
    if not BASELINE_PATH.is_file():
        raise SystemExit(f"Baseline yok: {BASELINE_PATH}")
    data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    return {row["callId"]: row for row in data.get("calls") or []}


def _sha8(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


def _call_meta(call_id: str, baseline: dict[str, dict]) -> tuple[str, str]:
    row = baseline.get(call_id)
    if not row:
        return "?", "?"
    meta = row.get("meta") or {}
    rep = str(meta.get("representativeName") or meta.get("representativeId") or "?")
    roles = meta.get("speakerRoles") or {}
    direction = "?"
    if roles.get("SPEAKER_00") == "Customer":
        direction = "gelen"
    elif roles.get("SPEAKER_01") == "Customer":
        direction = "giden"
    return rep, direction


def _segments(call_id: str, baseline: dict[str, dict]) -> list[dict]:
    row = baseline.get(call_id)
    if not row:
        return []
    segs = list(row.get("segments") or [])
    segs.sort(key=lambda s: (s.get("order") or 0, str(s.get("segmentId") or "")))
    return [
        {
            "segmentId": str(s.get("segmentId") or ""),
            "speakerLabel": str(s.get("speakerLabel") or ""),
            "startTime": float(s.get("startTime") or 0.0),
            "endTime": float(s.get("endTime") or 0.0),
            "mlxText": str(s.get("text") or "").strip(),
        }
        for s in segs
    ]


def _duration_from_audio(path: Path) -> float:
    norm = speech._normalize_audio(path)
    try:
        with wave.open(str(norm), "rb") as handle:
            return handle.getnframes() / float(handle.getframerate())
    finally:
        norm.unlink(missing_ok=True)


def _turns_for_call(path: Path, duration: float) -> list[dict]:
    token = settings.hf_token.strip()
    if not token:
        return []
    norm = speech._normalize_audio(path)
    try:
        samples = speech._load_wav(norm)
        turns, *_rest = speech._diarize(samples, token)
        return speech.smooth_turns(speech.keep_two_dominant_speakers(turns))
    finally:
        norm.unlink(missing_ok=True)


def _transitions_in_window(turns: list[dict], start: float, end: float) -> int:
    labels: list[str] = []
    for turn in turns:
        mid = (turn["start"] + turn["end"]) / 2.0
        if start <= mid < end:
            labels.append(str(turn.get("speaker") or ""))
    if len(labels) < 2:
        return 0
    return sum(1 for i in range(1, len(labels)) if labels[i] != labels[i - 1])


def _pick_windows(
    call_id: str,
    duration: float,
    segments: list[dict],
    turns: list[dict],
) -> dict[str, tuple[float, float]]:
    tipik_start = max(0.0, duration / 2.0 - WINDOW_S / 2.0)
    tipik_end = min(duration, tipik_start + WINDOW_S)
    if tipik_end - tipik_start < WINDOW_S and duration >= WINDOW_S:
        tipik_start = max(0.0, tipik_end - WINDOW_S)

    step = 5.0
    best_start = 0.0
    best_score = -1
    max_start = max(0.0, duration - WINDOW_S)
    cursor = 0.0
    while cursor <= max_start + 1e-6:
        end = min(duration, cursor + WINDOW_S)
        if end - cursor < WINDOW_S * 0.95:
            cursor += step
            continue
        if turns:
            score = _transitions_in_window(turns, cursor, end)
        else:
            score = _segment_transitions(segments, cursor, end)
        if score > best_score:
            best_score = score
            best_start = cursor
        cursor += step
    zor_end = min(duration, best_start + WINDOW_S)
    return {"ZOR": (round(best_start, 3), round(zor_end, 3)), "TIPİK": (round(tipik_start, 3), round(tipik_end, 3))}


def _segment_transitions(segments: list[dict], start: float, end: float) -> int:
    labels: list[str] = []
    for seg in segments:
        mid = (seg["startTime"] + seg["endTime"]) / 2.0
        if start <= mid < end:
            labels.append(seg["speakerLabel"])
    return sum(1 for i in range(1, len(labels)) if labels[i] != labels[i - 1])


def _ffmpeg_cut(source: Path, dest: Path, start: float, length: float) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        speech._ffmpeg_bin(),
        "-y",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{length:.3f}",
        "-i",
        str(source),
        "-ac",
        "1",
        "-ar",
        str(AUDIO_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(dest),
    ]
    import subprocess

    completed = subprocess.run(cmd, capture_output=True, check=False)
    if completed.returncode != 0 or not dest.is_file():
        raise SystemExit(f"ffmpeg kesiti başarısız: {call_id_hint(dest)}")


def call_id_hint(dest: Path) -> str:
    return dest.name


def _rms_dbfs(wav_path: Path) -> float | None:
    try:
        samples = speech._load_wav(wav_path)
    except Exception:
        return None
    if len(samples) == 0:
        return None
    import numpy as np

    rms = float(np.sqrt(np.mean(np.square(samples.astype(np.float64)))))
    if rms <= 1e-12:
        return float("-inf")
    return round(20.0 * np.log10(rms), 2)


def _mlx_window_text(segments: list[dict], start: float, end: float) -> str:
    parts: list[str] = []
    for seg in segments:
        if seg["endTime"] <= start or seg["startTime"] >= end:
            continue
        if seg["mlxText"]:
            parts.append(seg["mlxText"])
    return " ".join(parts).strip()


def _mlx_transcribe_wav(wav_path: Path) -> str:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    samples = speech._load_wav(wav_path)
    duration = len(samples) / float(AUDIO_SAMPLE_RATE)
    ModelHolder.get_model(speech.WHISPER_MODEL, mx.float16)
    try:
        text, _score = speech._decode_slice(
            mlx_whisper,
            samples,
            len(samples),
            0.0,
            duration,
            speech.WHISPER_INITIAL_PROMPT,
        )
        return str(text or "").strip()
    finally:
        ModelHolder.model = None
        ModelHolder.model_path = None
        mx.clear_cache()


def _segment_timed_lines(segments: list[dict], start: float, end: float) -> list[dict]:
    rows: list[dict] = []
    for seg in segments:
        if seg["endTime"] <= start or seg["startTime"] >= end:
            continue
        if not seg["mlxText"]:
            continue
        rows.append(
            {
                "start": max(start, seg["startTime"]),
                "end": min(end, seg["endTime"]),
                "text": seg["mlxText"],
                "speaker": seg["speakerLabel"],
            }
        )
    return rows


def _gemini_transcribe(
    api_key: str,
    wav_path: Path,
    model: str,
    *,
    stats: dict[str, int | float] | None = None,
) -> tuple[str, dict]:
    from google import genai

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    started = time.perf_counter()
    safe_path = wav_path
    temp_copy: Path | None = None
    if not wav_path.name.isascii():
        handle = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        handle.close()
        temp_copy = Path(handle.name)
        shutil.copy2(wav_path, temp_copy)
        safe_path = temp_copy
    try:
        uploaded = client.files.upload(file=str(safe_path))
    finally:
        if temp_copy is not None:
            temp_copy.unlink(missing_ok=True)
    mime = str(getattr(uploaded, "mime_type", None) or "audio/x-wav")
    body = {
        "model": model,
        "input": [{"type": "audio", "uri": uploaded.uri, "mime_type": mime}],
        "generation_config": {
            "transcription_config": {
                "language_codes": ["tr-TR"],
                "mode": {"type": "verbatim"},
            }
        },
    }
    attempt = 0
    payload: dict = {}
    while True:
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/interactions?key={api_key}",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < 5:
                if stats is not None:
                    stats["gemini_429"] = int(stats.get("gemini_429", 0)) + 1
                retry_after = error.headers.get("Retry-After")
                wait_s = 30.0
                if retry_after:
                    try:
                        wait_s = float(retry_after)
                    except ValueError:
                        pass
                time.sleep(max(0.0, wait_s))
                attempt += 1
                continue
            raise
    elapsed = time.perf_counter() - started
    text = str(payload.get("output_text") or "").strip()
    if not text:
        for step in payload.get("steps") or []:
            for chunk in step.get("content") or []:
                if isinstance(chunk, dict) and chunk.get("text"):
                    text = str(chunk["text"]).strip()
                    break
            if text:
                break
    return text, {"durationS": round(elapsed, 3), "model": model}


def _fetch_gemini_transcribe_doc() -> str:
    request = urllib.request.Request(
        GEMINI_DOC_URL,
        headers={"User-Agent": "CallLens-asr-eval/1.0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", errors="replace")


def _gemini_model_from_doc(html: str) -> str | None:
    match = re.search(r"`(gemini-3\.5-transcribe)`", html)
    if match:
        return match.group(1)
    return "gemini-3.5-transcribe" if "gemini-3.5-transcribe" in html else None


def _multipart_body(file_path: Path, fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = f"----groq{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(f"{value}\r\n".encode())
    chunks.append(f"--{boundary}\r\n".encode())
    chunks.append(
        f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'.encode()
    )
    chunks.append(b"Content-Type: audio/wav\r\n\r\n")
    chunks.append(file_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _groq_transcribe(
    api_key: str, wav_path: Path, stats: dict[str, int | float]
) -> tuple[str, float]:
    fields = {
        "model": GROQ_MODEL,
        "language": "tr",
        "response_format": "text",
        "temperature": "0",
    }
    body, content_type = _multipart_body(wav_path, fields)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": content_type,
        "User-Agent": "CallLens-asr-eval/1.0",
    }
    attempt = 0
    while True:
        started = time.perf_counter()
        request = urllib.request.Request(GROQ_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                raw = response.read().decode("utf-8", errors="replace").strip()
            return raw, time.perf_counter() - started
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < 3:
                stats["groq_429"] = int(stats.get("groq_429", 0)) + 1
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
            raise SystemExit(f"Groq HTTP {error.code}") from error


def _consensus_line(mlx: str, v3: str, gem: str) -> str:
    n_m, n_v, n_g = _norm(mlx), _norm(v3), _norm(gem)
    if not n_m and not n_v and not n_g:
        return ""
    if n_m and (n_m == n_v or n_m == n_g):
        return mlx or v3 or gem
    if n_v and n_v == n_g:
        return v3 or gem
    if n_m == n_v and n_m and n_g and n_m != n_g:
        return f"[?: {mlx or '—'} | {v3 or '—'} | {gem or '—'}]"
    if n_m != n_v != n_g or (n_m and n_v and n_g):
        return f"[?: {mlx or '—'} | {v3 or '—'} | {gem or '—'}]"
    return mlx or v3 or gem


def _align_gemini_to_timed(
    timed: list[dict],
    gemini: str,
    window_start: float,
) -> tuple[list[dict], list[tuple[float, float, str]]]:
    ref_words: list[tuple[float, float, str]] = []
    for row in timed:
        words = row["text"].split()
        if not words:
            continue
        span = max(row["end"] - row["start"], 0.01)
        step = span / len(words)
        for i, word in enumerate(words):
            ws = row["start"] + i * step
            we = row["start"] + (i + 1) * step
            ref_words.append((ws, we, word))

    gem_words = gemini.split()
    if not ref_words or not gem_words:
        return timed, []

    ref_tokens = [_norm_token(w[2]) for w in ref_words]
    gem_tokens = [_norm_token(w) for w in gem_words]
    matcher = SequenceMatcher(None, ref_tokens, gem_tokens)
    ratio = matcher.ratio()
    aligned: list[tuple[float, float, str]] = []
    if ratio < ALIGN_MIN_RATIO:
        return timed, [(window_start, window_start + WINDOW_S, f"[?: gemini hizasız | {gemini}]")]

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                ws, we, _ = ref_words[i1 + k]
                aligned.append((ws, we, gem_words[j1 + k]))
        elif tag in ("replace", "insert"):
            if i1 < len(ref_words):
                ws = ref_words[i1][0]
                we = ref_words[min(i2, len(ref_words)) - 1][1]
            else:
                ws = window_start
                we = window_start + WINDOW_S
            chunk = " ".join(gem_words[j1:j2])
            aligned.append((ws, we, f"[?: {chunk}]"))
    return timed, aligned


def _key_names(baseline: dict[str, dict], call_ids: list[str]) -> list[str]:
    names: set[str] = set()
    for cid in call_ids:
        rep, _ = _call_meta(cid, baseline)
        if rep and rep != "?":
            names.add(rep.split()[0] if rep else rep)
        for seg in _segments(cid, baseline):
            for token in seg["mlxText"].split():
                if token[:1].isupper() and len(token) > 2:
                    names.add(token.strip(".,;:"))
    return sorted(names)[:12]


def _write_ref(path: Path, key_names: list[str], body_lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ["# DURUM: TASLAK", f"# ANAHTAR_ISIMLER: {', '.join(key_names) if key_names else '—'}", ""]
    path.write_text("\n".join(header + body_lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-groq", action="store_true")
    parser.add_argument("--skip-gemini", action="store_true")
    parser.add_argument("--run-mlx-clips", action="store_true", help="Baseline yoksa pencere wav üzerinde mlx çalıştır.")
    parser.add_argument(
        "--reuse-windows",
        action="store_true",
        help="Mevcut audio/*.wav ve raw/*.json pencerelerini yeniden kesmeden kullan.",
    )
    parser.add_argument("--gemini-model", default=os.environ.get("GEMINI_TRANSCRIBE_MODEL", "").strip())
    args = parser.parse_args()

    baseline = _load_baseline()
    audio_root = EVAL_ROOT / "audio"
    raw_root = EVAL_ROOT / "raw"
    ref_root = EVAL_ROOT / "ref"
    EVAL_ROOT.mkdir(parents=True, exist_ok=True)

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    gemini_key = (
        os.environ.get("GEMINI_API_KEY", "").strip() or settings.gemini_api_key.strip()
    )
    if not args.skip_groq and not groq_key:
        raise SystemExit("GROQ_API_KEY yok (--skip-groq ile yerel adım).")
    if not args.skip_gemini and not gemini_key:
        raise SystemExit("GEMINI_API_KEY yok (--skip-gemini ile yerel adım).")

    gemini_model = args.gemini_model
    if not args.skip_gemini:
        doc = _fetch_gemini_transcribe_doc()
        doc_model = _gemini_model_from_doc(doc)
        if not gemini_model:
            gemini_model = doc_model or ""
        if doc_model and gemini_model != doc_model:
            raise SystemExit(
                f"Gemini model uyuşmazlığı: CLI={gemini_model!r} doküman={doc_model!r}. Onay gerekir."
            )
        if not gemini_model:
            raise SystemExit("Gemini transcribe modeli belirlenemedi; --gemini-model verin.")

    stats = {"groq_requests": 0, "groq_429": 0, "gemini_requests": 0, "gemini_429": 0}
    windows_table: list[dict] = []
    listen_rows: list[str] = []
    control_rows: list[str] = []
    total_listen_s = 0.0
    total_control_s = 0.0

    call_ids = [c[0] for c in SELECTED]
    keys = _key_names(baseline, call_ids)

    for call_id, sha_prefix in SELECTED:
        audio_path = AUDIO_DIR / f"{call_id}.mp3"
        if not audio_path.is_file():
            raise SystemExit(f"Ses yok: {audio_path}")
        if _sha8(audio_path) != sha_prefix:
            print(f"Uyarı: {call_id} sha öneki beklenen {sha_prefix}, gerçek {_sha8(audio_path)}")

        segments = _segments(call_id, baseline)
        wins: dict[str, tuple[float, float]]
        if args.reuse_windows:
            wins = {}
            for kind in ("ZOR", "TIPİK"):
                raw_path = raw_root / f"{call_id}_{kind}.json"
                if raw_path.is_file():
                    meta = json.loads(raw_path.read_text(encoding="utf-8"))
                    wins[kind] = (float(meta["windowStart"]), float(meta["windowEnd"]))
            if len(wins) != 2:
                raise SystemExit(f"--reuse-windows: {call_id} için raw eksik.")
        else:
            duration = _duration_from_audio(audio_path)
            turns = _turns_for_call(audio_path, duration)
            wins = _pick_windows(call_id, duration, segments, turns)

        for kind, (w_start, w_end) in wins.items():
            rel = f"{call_id}_{kind}.wav"
            wav_out = audio_root / rel
            if not args.reuse_windows:
                _ffmpeg_cut(audio_path, wav_out, w_start, w_end - w_start)

            mlx_text = _mlx_window_text(segments, w_start, w_end)
            raw_existing = raw_root / f"{call_id}_{kind}.json"
            if not mlx_text and raw_existing.is_file():
                mlx_text = str(json.loads(raw_existing.read_text(encoding="utf-8")).get("mlx") or "")
            if not mlx_text and args.run_mlx_clips:
                mlx_text = _mlx_transcribe_wav(wav_out)

            v3_text = ""
            gem_text = ""
            prior: dict = {}
            if raw_existing.is_file():
                prior = json.loads(raw_existing.read_text(encoding="utf-8"))
            if not args.skip_groq:
                v3_text = str(prior.get("groq_v3") or "")
                if not v3_text:
                    v3_text, _t = _groq_transcribe(groq_key, wav_out, stats)
                    stats["groq_requests"] += 1

            if not args.skip_gemini:
                gem_text = str(prior.get("gemini") or "")
                if not gem_text:
                    gem_text, _meta = _gemini_transcribe(
                        gemini_key, wav_out, gemini_model, stats=stats
                    )
                    stats["gemini_requests"] += 1
                    time.sleep(2.0)

            raw_path = raw_root / f"{call_id}_{kind}.json"
            timed = _segment_timed_lines(segments, w_start, w_end)
            _, gem_aligned = _align_gemini_to_timed(timed, gem_text, w_start)

            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(
                json.dumps(
                    {
                        "callId": call_id,
                        "window": kind,
                        "windowStart": w_start,
                        "windowEnd": w_end,
                        "mlx": mlx_text,
                        "groq_v3": v3_text,
                        "gemini": gem_text,
                        "geminiAligned": [
                            {"start": a[0], "end": a[1], "text": a[2]} for a in gem_aligned
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            consensus = _consensus_line(mlx_text, v3_text, gem_text)
            ref_id = f"{call_id}_{kind}"
            body = [consensus] if consensus else ["(boş)"]
            if gem_aligned:
                body.append("")
                body.append("# gemini_hiza")
                for gs, ge, gt in gem_aligned:
                    body.append(f"[{gs:.1f}-{ge:.1f}] {gt}")
            _write_ref(ref_root / f"{ref_id}.txt", keys, body)

            if consensus.startswith("[?:"):
                listen_rows.append(
                    f"- **{ref_id}** | pencere içi ~tümü | mlx: `{_short(mlx_text)}` | v3: `{_short(v3_text)}` | gemini: `{_short(gem_text)}`"
                )
                total_listen_s += WINDOW_S

            if not args.skip_groq and not args.skip_gemini:
                if _norm(mlx_text) and _norm(mlx_text) == _norm(v3_text) == _norm(gem_text):
                    for _ in range(CONTROL_PER_WINDOW):
                        inner = RNG.uniform(5.0, max(6.0, WINDOW_S - CONTROL_LEN_S - 5.0))
                        c0 = round(inner, 1)
                        c1 = round(inner + CONTROL_LEN_S, 1)
                        control_rows.append(
                            f"- **KONTROL** | {ref_id} | {c0}–{c1} s (+±1 dinleme) | `{_short(mlx_text, 48)}`"
                        )
                        total_control_s += CONTROL_LEN_S + 2.0

            rms_dbfs = _rms_dbfs(wav_out)
            windows_table.append(
                {
                    "callId": call_id,
                    "sha8": sha_prefix,
                    "kind": kind,
                    "start": w_start,
                    "end": w_end,
                    "file": rel,
                    "rmsDbfs": rms_dbfs,
                    "transitions": _segment_transitions(segments, w_start, w_end)
                    if segments
                    else 0,
                }
            )

    selection_path = EVAL_ROOT / "secim.json"
    selection_path.write_text(
        json.dumps(
            [
                {
                    "callId": cid,
                    "sha8": sha,
                    "representative": _call_meta(cid, baseline)[0],
                    "directionGuess": _call_meta(cid, baseline)[1],
                }
                for cid, sha in SELECTED
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    dinle = EVAL_ROOT / "dinlenecek.md"
    lines = ["# Dinlenecek (belirsiz)", ""]
    if listen_rows:
        lines.extend(listen_rows)
    else:
        lines.append("- (Groq/Gemini sonrası [?] satırları buraya düşer.)")
    lines.extend(["", "## KONTROL (üç motor aynı)", ""])
    if control_rows:
        lines.extend(control_rows)
    else:
        lines.append("- (Üç motor tamamlandığında üretilir.)")
    dinle.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ozet = EVAL_ROOT / "ozet.md"
    ozet.write_text(
        _build_ozet(windows_table, total_listen_s, total_control_s, stats, args),
        encoding="utf-8",
    )
    print(f"Tamam: {EVAL_ROOT}")


def _short(text: str, width: int = 36) -> str:
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= width else text[: width - 3] + "..."


def _build_ozet(
    rows: list[dict],
    listen_s: float,
    control_s: float,
    stats: dict,
    args: argparse.Namespace,
) -> str:
    parts = ["# ASR eval özet", "", "## Pencere tablosu", ""]
    parts.append("| çağrı | sha8 | pencere | başlangıç | bitiş | geçiş | ort RMS dBFS | dosya |")
    parts.append("| --- | --- | --- | ---: | ---: | ---: | ---: | --- |")
    for row in rows:
        rms = row.get("rmsDbfs")
        rms_s = "—" if rms is None else (f"{rms}" if rms > float("-inf") else "−∞")
        parts.append(
            f"| {row['callId']} | {row['sha8']} | {row['kind']} | {row['start']} | {row['end']} | {row['transitions']} | {rms_s} | {row['file']} |"
        )
    parts.extend(
        [
            "",
            "## Süre",
            f"- Dinlenecek ([?]): **{listen_s:.0f} s**",
            f"- KONTROL: **{control_s:.0f} s** (±1 sn dinleme payı dahil)",
            "",
            "## API",
            f"- Groq istek: {stats['groq_requests']} | 429: {stats['groq_429']} | atlandı: {args.skip_groq}",
            f"- Gemini istek: {stats['gemini_requests']} | 429: {stats['gemini_429']} | atlandı: {args.skip_gemini}",
        ]
    )
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    main()