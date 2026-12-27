"""Son çağrı sesi üzerinde pyannote diyarizasyon: MPS vs CPU süre ve speaker_count.

  cd backend
  ./venv/bin/python scripts/pyannote_device_compare.py
  ./venv/bin/python scripts/pyannote_device_compare.py --call-id C-037
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import AUDIO_SAMPLE_RATE, settings  # noqa: E402
from services.audio_files import absolute_audio_path  # noqa: E402
from workers import speech  # noqa: E402
from workers.speech import DIARIZATION_MODEL  # noqa: E402

DEFAULT_COMPANY = "sirket-a"


def _unique_speakers(turns: list[dict]) -> list[str]:
    seen: list[str] = []
    for turn in turns:
        label = str(turn.get("speaker", "")).strip()
        if label and label not in seen:
            seen.append(label)
    return seen


def _turns_from_output(output) -> list[dict]:
    annotation = output.speaker_diarization if hasattr(output, "speaker_diarization") else output
    turns: list[dict] = []
    for turn, _track, speaker in annotation.itertracks(yield_label=True):
        label = str(speaker).strip()
        if not label:
            continue
        turns.append({"start": float(turn.start), "end": float(turn.end), "speaker": label})
    return turns


def _load_pipeline(token: str):
    import torch
    from pyannote.audio import Pipeline

    os.environ["HF_TOKEN"] = token
    os.environ["HUGGING_FACE_HUB_TOKEN"] = token
    original_load = torch.load

    def _load_trusted_checkpoint(*args, **kwargs):
        kwargs["weights_only"] = False
        return original_load(*args, **kwargs)

    torch.load = _load_trusted_checkpoint
    load_started = time.perf_counter()
    try:
        try:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, use_auth_token=token)
        except TypeError:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, token=token)
    finally:
        torch.load = original_load
    load_s = time.perf_counter() - load_started
    if pipeline is None:
        raise RuntimeError("pyannote pipeline yüklenemedi")
    return pipeline, load_s, torch


def _run_device(samples, pipeline, torch, device: str) -> dict:
    speech._move_pipeline(pipeline, torch, device)
    waveform = torch.from_numpy(samples).unsqueeze(0)
    audio = {"waveform": waveform, "sample_rate": 16000}
    run_started = time.perf_counter()
    output = speech._run_diarization(pipeline, audio)
    run_s = time.perf_counter() - run_started
    turns = _turns_from_output(output)
    labels = _unique_speakers(turns)
    del waveform
    if device == "mps" and torch.backends.mps.is_available():
        torch.mps.empty_cache()
    gc.collect()
    return {
        "device": device,
        "diarize_s": round(run_s, 3),
        "speaker_count": len(labels),
        "speaker_labels": labels,
        "turn_count": len(turns),
    }


def _latest_call_id(company_id: str) -> str:
    root = BACKEND_DIR / "storage" / "audio" / company_id
    if not root.is_dir():
        raise SystemExit(f"Ses dizini yok: {root}")
    candidates = sorted(root.glob("C-*.*"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not candidates:
        raise SystemExit(f"Şirkette ses yok: {company_id}")
    stem = candidates[0].stem
    if not stem.startswith("C-"):
        raise SystemExit("Çağrı kimliği çözülemedi")
    return stem


def _audio_path(company_id: str, call_id: str) -> Path:
    for ext in ("mp3", "wav"):
        path = absolute_audio_path(company_id, call_id, ext)
        if path.is_file():
            return path
    raise SystemExit(f"Ses bulunamadı: {company_id}/{call_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pyannote MPS vs CPU kıyası.")
    parser.add_argument("--company-id", default=DEFAULT_COMPANY)
    parser.add_argument("--call-id", default="")
    args = parser.parse_args()

    call_id = args.call_id.strip() or _latest_call_id(args.company_id)
    path = _audio_path(args.company_id, call_id)
    token = settings.hf_token.strip()
    if not token:
        raise SystemExit("HF_TOKEN gerekli")

    normalized = speech._normalize_audio(path)
    samples = speech._load_wav(normalized)
    duration_s = round(len(samples) / float(AUDIO_SAMPLE_RATE), 2)

    pipeline, load_s, torch = _load_pipeline(token)
    devices = ["cpu"]
    if torch.backends.mps.is_available():
        devices.insert(0, "mps")

    runs: list[dict] = []
    try:
        for device in devices:
            runs.append(_run_device(samples, pipeline, torch, device))
    finally:
        del pipeline
        gc.collect()
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
    normalized.unlink(missing_ok=True)

    payload = {
        "callId": call_id,
        "audioPath": str(path),
        "duration_s": duration_s,
        "pyannote_load_s": round(load_s, 3),
        "min_speakers": speech.DIARIZATION_MIN_SPEAKERS,
        "max_speakers": speech.DIARIZATION_MAX_SPEAKERS,
        "runs": runs,
        "speaker_count_match": len({r["speaker_count"] for r in runs}) == 1,
        "labels_match": len({tuple(r["speaker_labels"]) for r in runs}) == 1,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()