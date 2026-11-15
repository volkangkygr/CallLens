import gc
import os
from pathlib import Path

from core.config import settings
from services.audio_files import UploadRejected, resolve_stored_audio

WHISPER_MODEL = "small"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = "int8"
DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"
_CPU_THREADS = 4


class SpeechFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


def exactly_two_speakers(segments: list[dict]) -> bool:
    labels = {
        segment.get("speakerLabel")
        for segment in segments
        if isinstance(segment.get("speakerLabel"), str) and segment.get("speakerLabel")
    }
    return len(labels) == 2


def align_segments(pieces: list[dict], turns: list[dict]) -> list[dict]:
    labeled: list[dict] = []
    for piece in pieces:
        text = str(piece.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(piece.get("start"))
        end = _seconds(piece.get("end"))
        if end < start:
            end = start
        speaker = _speaker_for_interval(start, end, turns)
        if speaker is None:
            continue
        labeled.append(
            {
                "speakerLabel": speaker,
                "startTime": round(start, 3),
                "endTime": round(end, 3),
                "text": text,
            }
        )
    labeled.sort(key=lambda item: (item["startTime"], item["endTime"]))
    segments: list[dict] = []
    for index, item in enumerate(labeled, start=1):
        segments.append(
            {
                "segmentId": f"SEG-{index:03d}",
                "order": index,
                "speakerLabel": item["speakerLabel"],
                "startTime": item["startTime"],
                "endTime": item["endTime"],
                "text": item["text"],
            }
        )
    return segments


def build_transcript(company_id: str, call_id: str, audio_path: str) -> list[dict]:
    token = settings.hf_token.strip()
    if not token:
        raise SpeechFailed("diarization_config")
    try:
        path = resolve_stored_audio(company_id, call_id, audio_path)
    except (FileNotFoundError, UploadRejected):
        raise SpeechFailed("audio_missing") from None
    if not path.is_file():
        raise SpeechFailed("audio_missing")
    try:
        samples = _load_audio(path)
        pieces = _transcribe(samples)
    except SpeechFailed:
        raise
    except Exception:
        raise SpeechFailed("speech_processing") from None
    retained = samples.copy()
    del samples
    gc.collect()
    try:
        try:
            turns = _diarize(retained, token)
        except SpeechFailed:
            raise
        except Exception:
            raise SpeechFailed("speech_processing") from None
    finally:
        del retained
        gc.collect()
    segments = align_segments(pieces, turns)
    if not exactly_two_speakers(segments):
        raise SpeechFailed("speaker_count")
    return segments


def _load_audio(path: Path):
    from faster_whisper.audio import decode_audio

    return decode_audio(str(path), sampling_rate=16000)


def _transcribe(samples) -> list[dict]:
    from faster_whisper import WhisperModel

    model = WhisperModel(
        WHISPER_MODEL,
        device=WHISPER_DEVICE,
        compute_type=WHISPER_COMPUTE_TYPE,
        cpu_threads=_CPU_THREADS,
        num_workers=1,
    )
    try:
        segments, _info = model.transcribe(samples, language="tr", vad_filter=False)
        pieces: list[dict] = []
        for segment in segments:
            text = (segment.text or "").strip()
            if not text:
                continue
            pieces.append(
                {
                    "start": float(segment.start),
                    "end": float(segment.end),
                    "text": text,
                }
            )
        return pieces
    finally:
        del model
        gc.collect()


def _diarize(samples, token: str) -> list[dict]:
    os.environ["HF_TOKEN"] = token
    os.environ["HUGGING_FACE_HUB_TOKEN"] = token
    import torch
    from pyannote.audio import Pipeline

    # pyannote 3.1 kontrol noktaları TorchVersion ve Lightning nesneleri taşır.
    # torch 2.6+ bunları weights_only=True ile açmaz. Model Hugging Face'teki
    # sabit pyannote kaydıdır.
    original_load = torch.load

    def _load_trusted_checkpoint(*args, **kwargs):
        kwargs["weights_only"] = False
        return original_load(*args, **kwargs)

    torch.load = _load_trusted_checkpoint
    pipeline = None
    waveform = None
    try:
        try:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, use_auth_token=token)
        except TypeError:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, token=token)
        if pipeline is None:
            raise SpeechFailed("diarization_config")
        waveform = torch.from_numpy(samples).unsqueeze(0)
        output = pipeline({"waveform": waveform, "sample_rate": 16000})
        annotation = (
            output.speaker_diarization if hasattr(output, "speaker_diarization") else output
        )
        turns: list[dict] = []
        for turn, _track, speaker in annotation.itertracks(yield_label=True):
            label = str(speaker).strip()
            if not label:
                continue
            turns.append(
                {
                    "start": float(turn.start),
                    "end": float(turn.end),
                    "speaker": label,
                }
            )
        return turns
    except SpeechFailed:
        raise
    except Exception:
        if pipeline is None:
            raise SpeechFailed("diarization_config") from None
        raise SpeechFailed("speech_processing") from None
    finally:
        torch.load = original_load
        del waveform
        del pipeline
        gc.collect()


def _speaker_for_interval(start: float, end: float, turns: list[dict]) -> str | None:
    best_label: str | None = None
    best_overlap = 0.0
    for turn in turns:
        label = turn.get("speaker")
        if not isinstance(label, str) or not label.strip():
            continue
        overlap = _overlap(start, end, _seconds(turn.get("start")), _seconds(turn.get("end")))
        if overlap > best_overlap:
            best_overlap = overlap
            best_label = label.strip()
    if best_label is None or best_overlap <= 0:
        return None
    return best_label


def _overlap(start: float, end: float, turn_start: float, turn_end: float) -> float:
    return max(0.0, min(end, turn_end) - max(start, turn_start))


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    seconds = float(value)
    if seconds < 0:
        return 0.0
    return seconds
