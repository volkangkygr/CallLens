"""Üretim yolu: pyannote → clip_turns → kesit başına mlx / Groq v3.

Günlük kota tahmini (Groq free-tier varsayılanları) + hız karşılaştırması.
Firestore yazmaz. Çıktı: benchmark/groq-capacity-<callId>.json

  cd backend
  ./venv/bin/python scripts/groq_capacity_probe.py --call-id C-010
  ./venv/bin/python scripts/groq_capacity_probe.py --call-id C-010 --groq-only   # mlx atla
  ./venv/bin/python scripts/groq_capacity_probe.py --call-id C-010 --pace-s 3.0
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import AUDIO_SAMPLE_RATE, settings  # noqa: E402
from services.audio_files import absolute_audio_path  # noqa: E402
from workers import speech  # noqa: E402

BENCHMARK_DIR = BACKEND_DIR / "benchmark"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"
DEFAULT_COMPANY = "sirket-a"
DEFAULT_CALL = "C-010"
GROQ_MIN_BILLED_S = 10.0
GROQ_FREE = {
    "rpm": 20,
    "rpd": 2_000,
    "ash": 7_200,
    "asd": 28_800,
}


def _groq_transcribe(api_key: str, wav_path: Path) -> tuple[str, float, int | None]:
    import urllib.error
    import urllib.request

    boundary = f"----groq{uuid.uuid4().hex}"
    fields = {"model": GROQ_MODEL, "language": "tr", "response_format": "text", "temperature": "0"}
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(f"{value}\r\n".encode())
    chunks.append(f"--{boundary}\r\n".encode())
    chunks.append(
        f'Content-Disposition: form-data; name="file"; filename="{wav_path.name}"\r\n'.encode()
    )
    chunks.append(b"Content-Type: audio/wav\r\n\r\n")
    chunks.append(wav_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    body = b"".join(chunks)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    started = time.perf_counter()
    attempt = 0
    code = None
    while True:
        request = urllib.request.Request(GROQ_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                raw = response.read().decode("utf-8", errors="replace").strip()
            return raw, time.perf_counter() - started, code
        except urllib.error.HTTPError as error:
            code = error.code
            if error.code == 429 and attempt < 5:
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
            raise


def _write_clip_wav(samples, clip: dict, dest: Path) -> float:
    start = float(clip["slice_start"])
    end = float(clip["slice_end"])
    duration = max(0.0, end - start)
    import numpy as np

    s = int(start * AUDIO_SAMPLE_RATE)
    e = int(end * AUDIO_SAMPLE_RATE)
    window = np.asarray(samples[s:e], dtype=np.float64)
    ints = (np.clip(window, -1.0, 1.0) * 32767.0).astype("<i2")
    pcm = ints.tobytes()
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(AUDIO_SAMPLE_RATE)
        handle.writeframes(pcm)
    return duration


def main() -> None:
    parser = argparse.ArgumentParser(description="Groq kapasite + mlx hız probu.")
    parser.add_argument("--company-id", default=DEFAULT_COMPANY)
    parser.add_argument("--call-id", default=DEFAULT_CALL)
    parser.add_argument("--pace-s", type=float, default=3.0, help="Groq istekleri arası bekleme (RPM≤20).")
    parser.add_argument("--skip-groq", action="store_true")
    parser.add_argument("--skip-mlx", action="store_true")
    parser.add_argument("--groq-only", action="store_true", help="mlx atla.")
    args = parser.parse_args()
    if args.groq_only:
        args.skip_mlx = True

    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not args.skip_groq and not api_key:
        raise SystemExit("GROQ_API_KEY yok (--skip-groq ile yalnızca mlx).")

    path = absolute_audio_path(args.company_id, args.call_id, "mp3")
    if not path.is_file():
        raise SystemExit(f"Ses yok: {path}")
    token = settings.hf_token.strip()
    if not token:
        raise SystemExit("HF_TOKEN gerekli (diyarizasyon).")

    wall0 = time.perf_counter()
    normalized = speech._normalize_audio(path)
    samples = speech._load_wav(normalized)
    duration = len(samples) / float(AUDIO_SAMPLE_RATE)
    diarize_started = time.perf_counter()
    turns, py_load, py_run, _peak, device = speech._diarize(samples, token)
    diarize_s = time.perf_counter() - diarize_started
    clips = speech.clip_turns(turns, duration, samples)

    clip_meta: list[dict] = []
    groq_stats = {"requests": 0, "http429": 0, "groq_s": 0.0, "paced_wait_s": 0.0}
    mlx_stats = {"clips": 0, "mlx_s": 0.0, "empty": 0}

    with tempfile.TemporaryDirectory(prefix="cap_probe_") as tmp:
        tmp_path = Path(tmp)
        groq_started = time.perf_counter()
        mlx_started = time.perf_counter()

        import mlx.core as mx
        import mlx_whisper
        from mlx_whisper.transcribe import ModelHolder

        if not args.skip_mlx:
            ModelHolder.get_model(speech.WHISPER_MODEL, mx.float16)
        prompt = speech.whisper_prompt()

        for idx, clip in enumerate(clips):
            wav = tmp_path / f"clip_{idx:03d}.wav"
            clip_dur = _write_clip_wav(samples, clip, wav)
            billed = max(clip_dur, GROQ_MIN_BILLED_S)
            row: dict = {
                "index": idx,
                "speaker": clip.get("speaker"),
                "sliceStart": round(float(clip["slice_start"]), 3),
                "sliceEnd": round(float(clip["slice_end"]), 3),
                "audioSeconds": round(clip_dur, 3),
                "billedSecondsGroqEst": round(billed, 3),
            }

            if not args.skip_mlx:
                t0 = time.perf_counter()
                text, _score = speech._decode_slice(
                    mlx_whisper,
                    samples,
                    len(samples),
                    float(clip["slice_start"]),
                    float(clip["slice_end"]),
                    prompt,
                )
                mlx_stats["mlx_s"] += time.perf_counter() - t0
                mlx_stats["clips"] += 1
                if not text:
                    mlx_stats["empty"] += 1
                row["mlxChars"] = len(text)

            if not args.skip_groq:
                if idx > 0 and args.pace_s > 0:
                    time.sleep(args.pace_s)
                    groq_stats["paced_wait_s"] += args.pace_s
                try:
                    text, elapsed, http = _groq_transcribe(api_key, wav)
                    if http == 429:
                        groq_stats["http429"] += 1
                    row["groqChars"] = len(text.strip())
                except Exception as exc:
                    row["groqError"] = type(exc).__name__
                    groq_stats["http429"] += 1
                else:
                    groq_stats["groq_s"] += elapsed
                    groq_stats["requests"] += 1

            clip_meta.append(row)

        if not args.skip_mlx:
            ModelHolder.model = None
            mlx_stats["wall_s"] = round(time.perf_counter() - mlx_started, 3)
        if not args.skip_groq:
            groq_stats["wall_s"] = round(time.perf_counter() - groq_started, 3)

    normalized.unlink(missing_ok=True)
    actual_audio = sum(r["audioSeconds"] for r in clip_meta)
    billed_audio = sum(r["billedSecondsGroqEst"] for r in clip_meta)
    n_clips = len(clips)

    by_rpd = GROQ_FREE["rpd"] // max(n_clips, 1)
    by_asd_actual = GROQ_FREE["asd"] / max(actual_audio, 1.0)
    by_asd_billed = GROQ_FREE["asd"] / max(billed_audio, 1.0)
    by_ash = GROQ_FREE["ash"] / max(actual_audio, 1.0)

    paced_wall = groq_stats.get("wall_s", 0) + groq_stats.get("paced_wait_s", 0)
    min_paced_wall_per_call = n_clips * max(args.pace_s, 60.0 / GROQ_FREE["rpm"])

    payload = {
        "callId": args.call_id,
        "companyId": args.company_id,
        "callDurationS": round(duration, 2),
        "diarizeS": round(diarize_s, 3),
        "pyannoteLoadS": round(py_load, 3),
        "pyannoteRunS": round(py_run, 3),
        "diarizeDevice": device,
        "clipCount": n_clips,
        "clipAudioSecondsSum": round(actual_audio, 2),
        "groqBilledSecondsEstSum": round(billed_audio, 2),
        "groqMinBilledPerRequestS": GROQ_MIN_BILLED_S,
        "mlx": mlx_stats,
        "groq": groq_stats,
        "groqPaceS": args.pace_s,
        "groqFreeTierAssumed": GROQ_FREE,
        "dailyCapacityEstCalls": {
            "byRequestsPerDay": by_rpd,
            "byAudioSecondsDay_actualAudio": int(by_asd_actual),
            "byAudioSecondsDay_billedMin10s": int(by_asd_billed),
            "byAudioSecondsHour_actualAudio": int(by_ash),
            "limitingFactorNote": (
                "Üretimde darboğaz çoğunlukla RPM (kesit sayısı) ve 10 sn min fatura; "
                "ASD genelde ikinci planda."
            ),
        },
        "dailyMinutesEst": {
            "callAudioMinutesPerDay_capByBilled": round(GROQ_FREE["asd"] / 60.0, 1),
            "callsPerDay_ifOnlyBilledMinutes": round(by_asd_billed, 1),
            "callMinutes_thisCall": round(duration / 60.0, 2),
        },
        "speedCompare": {
            "mlxWallS_includingModelLoadInLoop": mlx_stats.get("wall_s"),
            "groqWallS_includingPace": round(paced_wall, 3) if not args.skip_groq else None,
            "groqTheoreticalMinWallS_at20RPM": round(min_paced_wall_per_call, 1),
            "diarizeS": round(diarize_s, 3),
        },
        "clipsSample": clip_meta[:5],
        "totalWallS": round(time.perf_counter() - wall0, 3),
    }

    out = BENCHMARK_DIR / f"groq-capacity-{args.call_id}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Yazıldı: {out}")
    print(
        f"clips={n_clips} call={duration/60:.1f}dk | "
        f"groq istek={groq_stats.get('requests')} 429={groq_stats.get('http429')} | "
        f"mlx wall={mlx_stats.get('wall_s')}s groq wall(+pace)={round(paced_wall,1)}s | "
        f"gün tahmini ~{int(by_asd_billed)} çağrı/@{duration/60:.1f}dk (10sn/kesit fatura vars.)"
    )


if __name__ == "__main__":
    main()