import ctypes
import ctypes.util
import gc
import logging
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from difflib import SequenceMatcher
from pathlib import Path

from core.config import (
    AUDIO_FILTER,
    AUDIO_SAMPLE_RATE,
    TURN_BLEED_SIMILARITY,
    TURN_CHUNK_MAX_S,
    TURN_CHUNK_MIN_S,
    TURN_MERGE_GAP_S,
    TURN_MICRO_S,
    TURN_NOISE_S,
    TURN_OPENING_S,
    TURN_PAD_S,
    TURN_SILENCE_RMS,
    WHISPER_COMPRESSION_RATIO_THRESHOLD,
    WHISPER_CONDITION_ON_PREVIOUS_TEXT,
    WHISPER_FOREIGN_STOPWORDS,
    WHISPER_HALLUCINATION_NO_SPEECH,
    WHISPER_HALLUCINATION_PHRASES,
    WHISPER_INITIAL_PROMPT,
    WHISPER_LANGUAGE,
    WHISPER_MODEL,
    WHISPER_MODEL_FALLBACK,
    WHISPER_NO_SPEECH_THRESHOLD,
    WHISPER_RETRY_LOGPROB,
    WHISPER_RSS_CEILING_MB,
    WHISPER_SILENCE_LOGPROB,
    WHISPER_SILENCE_NO_SPEECH,
    WHISPER_TEMPERATURE,
    WHISPER_WORD_TIMESTAMPS,
    settings,
)
from core.pipeline_log import log_stage
from services.audio_files import UploadRejected, resolve_stored_audio

logger = logging.getLogger("uvicorn.error")

_WORD_SNAP_SECONDS = 0.4
DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"
DIARIZATION_MIN_SPEAKERS = 2
DIARIZATION_MAX_SPEAKERS = 4
_PROC_PIDTASKINFO = 4


class SpeechFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


def exactly_two_speakers(segments: list[dict]) -> bool:
    return len(_speaker_labels(segments)) == 2


def speaker_count_allowed(segments: list[dict]) -> bool:
    count = len(_speaker_labels(segments))
    return DIARIZATION_MIN_SPEAKERS <= count <= DIARIZATION_MAX_SPEAKERS


def align_segments(pieces: list[dict], turns: list[dict]) -> list[dict]:
    labeled: list[dict] = []
    for piece in pieces:
        labeled.extend(_label_piece(piece, turns))
    labeled.sort(key=lambda item: (item["startTime"], item["endTime"], item["text"]))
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


def keep_two_dominant_speakers(turns: list[dict]) -> list[dict]:
    prepared = _prepared_turns(turns)
    durations: dict[str, float] = {}
    for turn in prepared:
        label = turn["speaker"]
        durations[label] = durations.get(label, 0.0) + (turn["end"] - turn["start"])
    if len(durations) <= 2:
        return prepared
    ranked = sorted(durations, key=lambda label: (-durations[label], label))
    dominant = set(ranked[:2])
    dominant_turns = [turn for turn in prepared if turn["speaker"] in dominant]
    folded: list[dict] = []
    for turn in prepared:
        speaker = turn["speaker"]
        if speaker not in dominant:
            speaker = _nearest_dominant_speaker(turn, dominant_turns, durations)
        folded.append({"start": turn["start"], "end": turn["end"], "speaker": speaker})
    return folded


_SHORT_CLIP_S = 1.0


def whisper_prompt(
    company_name: str | None = None,
    rubric_texts: list[str] | None = None,
) -> str:
    del company_name, rubric_texts
    return WHISPER_INITIAL_PROMPT


def build_transcript(
    company_id: str,
    call_id: str,
    audio_path: str,
    company_name: str | None = None,
    rubric_texts: list[str] | None = None,
) -> list[dict]:
    started = time.perf_counter()
    metrics = {
        "whisper_load_s": 0.0,
        "transcribe_s": 0.0,
        "whisper_peak_rss_mb": 0.0,
        "pyannote_load_s": 0.0,
        "diarize_s": 0.0,
        "diarize_device": "cpu",
        "pyannote_peak_rss_mb": 0.0,
        "align_s": 0.0,
        "total_s": 0.0,
    }
    segments: list[dict] = []
    samples = None
    normalized: Path | None = None
    failure: str | None = None
    log_stage(call_id, "speech", event="start")
    try:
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
            normalized = _normalize_audio(path)
            samples = _load_wav(normalized)
        except SpeechFailed:
            raise
        except Exception:
            raise SpeechFailed("speech_processing") from None
        diarize_started = time.perf_counter()
        try:
            log_stage(call_id, "diarization", event="start")
            turns, load_s, run_s, peak, device = _diarize(samples, token)
            log_stage(
                call_id,
                "diarization",
                event="end",
                duration_ms=_duration_ms(diarize_started),
            )
            metrics["pyannote_load_s"] = load_s
            metrics["diarize_s"] = run_s
            metrics["pyannote_peak_rss_mb"] = peak
            metrics["diarize_device"] = device
        except SpeechFailed as error:
            log_stage(
                call_id,
                "diarization",
                event="end",
                duration_ms=_duration_ms(diarize_started),
                error_category=error.category,
            )
            raise
        except Exception:
            log_stage(
                call_id,
                "diarization",
                event="end",
                duration_ms=_duration_ms(diarize_started),
                error_category="speech_processing",
            )
            raise SpeechFailed("speech_processing") from None
        smooth_started = time.perf_counter()
        duration = len(samples) / AUDIO_SAMPLE_RATE
        clips = clip_turns(turns, duration, samples)
        smooth_s = time.perf_counter() - smooth_started
        try:
            pieces, load_s, run_s, peak = _transcribe_clips(
                samples,
                clips,
                whisper_prompt(company_name, rubric_texts),
            )
            metrics["whisper_load_s"] = load_s
            metrics["transcribe_s"] = run_s
            metrics["whisper_peak_rss_mb"] = peak
        except SpeechFailed:
            raise
        except Exception:
            raise SpeechFailed("speech_processing") from None
        pack_started = time.perf_counter()
        segments = _segments_from_clips(pieces)
        metrics["align_s"] = smooth_s + (time.perf_counter() - pack_started)
        if not speaker_count_allowed(segments):
            raise SpeechFailed("speaker_count")
        return sanitize_segments_for_storage(segments)
    except SpeechFailed as error:
        failure = error.category
        raise
    finally:
        if normalized is not None:
            normalized.unlink(missing_ok=True)
        if samples is not None:
            del samples
            gc.collect()
        metrics["total_s"] = time.perf_counter() - started
        _log_speech_metrics(call_id, metrics, segments)
        log_stage(
            call_id,
            "speech",
            event="end",
            duration_ms=int(metrics["total_s"] * 1000),
            error_category=failure,
        )


def _duration_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def normalize_command(ffmpeg: str, source: str, dest: str) -> list[str]:
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        source,
        "-af",
        AUDIO_FILTER,
        "-ac",
        "1",
        "-ar",
        str(AUDIO_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        dest,
    ]


def smooth_turns(turns: list[dict]) -> list[dict]:
    merged = _merge_same_speaker(_prepared_turns(turns))
    absorbed = _merge_same_speaker(_absorb_micro_turns(merged))
    return _drop_isolated_noise(absorbed)


def clip_turns(turns: list[dict], duration: float, samples=None) -> list[dict]:
    bounded = duration if isinstance(duration, (int, float)) and duration > 0 else 0.0
    clips: list[dict] = []
    for turn in smooth_turns(turns):
        parts = _split_core(turn, bounded, samples)
        last = len(parts) - 1
        for index, (start, end) in enumerate(parts):
            core = _padded_clip(turn["speaker"], start, end, bounded, pad_start=False, pad_end=False)
            short = round(end - start, 3) < _SHORT_CLIP_S
            if len(parts) == 1 and short:
                primary = _padded_clip(
                    turn["speaker"],
                    start,
                    end,
                    bounded,
                    pad_start=True,
                    pad_end=True,
                )
                alternate = core
            elif len(parts) == 1:
                primary = core
                alternate = _padded_clip(
                    turn["speaker"],
                    start,
                    end,
                    bounded,
                    pad_start=True,
                    pad_end=True,
                )
            else:
                primary = _padded_clip(
                    turn["speaker"],
                    start,
                    end,
                    bounded,
                    pad_start=index > 0,
                    pad_end=index < last,
                )
                alternate = core
            if not _same_window(primary, alternate):
                primary["alt_start"] = alternate["slice_start"]
                primary["alt_end"] = alternate["slice_end"]
            clips.append(primary)
    return clips


def _normalize_audio(path: Path) -> Path:
    handle = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    handle.close()
    dest = Path(handle.name)
    command = normalize_command(_ffmpeg_bin(), str(path), str(dest))
    try:
        completed = subprocess.run(command, capture_output=True, check=False)
    except OSError:
        dest.unlink(missing_ok=True)
        raise SpeechFailed("speech_processing") from None
    if completed.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        dest.unlink(missing_ok=True)
        raise SpeechFailed("speech_processing")
    return dest


def _ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _load_wav(path: Path):
    import numpy as np

    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        rate = handle.getframerate()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if channels != 1 or rate != AUDIO_SAMPLE_RATE or width != 2:
        raise SpeechFailed("speech_processing")
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


def _transcribe_clips(
    samples,
    clips: list[dict],
    prompt: str | None = None,
) -> tuple[list[dict], float, float, float]:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    load_started = time.perf_counter()
    ModelHolder.get_model(WHISPER_MODEL, mx.float16)
    load_s = time.perf_counter() - load_started
    peak = _rss_mb()
    try:
        run_started = time.perf_counter()
        pieces: list[dict] = []
        total = len(samples)
        active_prompt = prompt if isinstance(prompt, str) and prompt.strip() else WHISPER_INITIAL_PROMPT
        for clip in clips:
            text, score = _decode_slice(
                mlx_whisper,
                samples,
                total,
                clip["slice_start"],
                clip["slice_end"],
                active_prompt,
            )
            peak = max(peak, _rss_mb())
            alternate = _better_alternate(
                mlx_whisper,
                samples,
                total,
                clip,
                text,
                score,
                active_prompt,
            )
            if alternate is not None:
                text, score = alternate
                peak = max(peak, _rss_mb())
            if not text:
                continue
            pieces.append(
                {
                    "speaker": clip["speaker"],
                    "start": clip["start"],
                    "end": clip["end"],
                    "text": text,
                    "score": score,
                }
            )
        kept = _drop_bleed_copies(pieces)
        for item in kept:
            item.pop("score", None)
        return kept, load_s, time.perf_counter() - run_started, peak
    finally:
        ModelHolder.model = None
        ModelHolder.model_path = None
        mx.clear_cache()
        gc.collect()


def _better_alternate(
    mlx_whisper,
    samples,
    total: int,
    clip: dict,
    text: str,
    score: float | None,
    prompt: str,
) -> tuple[str, float | None] | None:
    if "alt_start" not in clip or "alt_end" not in clip:
        return None
    if text and score is not None and score >= WHISPER_RETRY_LOGPROB:
        return None
    alt_text, alt_score = _decode_slice(
        mlx_whisper,
        samples,
        total,
        clip["alt_start"],
        clip["alt_end"],
        prompt,
    )
    if not alt_text:
        return None
    if not text or score is None or (alt_score is not None and alt_score > score):
        return alt_text, alt_score
    return None


def _decode_slice(
    mlx_whisper,
    samples,
    total: int,
    start_s: float,
    end_s: float,
    prompt: str,
) -> tuple[str, float | None]:
    start = int(start_s * AUDIO_SAMPLE_RATE)
    end = int(end_s * AUDIO_SAMPLE_RATE)
    if start < 0:
        start = 0
    if end > total:
        end = total
    if end <= start:
        return "", None
    window = samples[start:end]
    if _is_low_energy(window):
        return "", None
    result = mlx_whisper.transcribe(
        window,
        path_or_hf_repo=WHISPER_MODEL,
        language=WHISPER_LANGUAGE,
        temperature=WHISPER_TEMPERATURE,
        condition_on_previous_text=WHISPER_CONDITION_ON_PREVIOUS_TEXT,
        compression_ratio_threshold=WHISPER_COMPRESSION_RATIO_THRESHOLD,
        no_speech_threshold=WHISPER_NO_SPEECH_THRESHOLD,
        word_timestamps=WHISPER_WORD_TIMESTAMPS,
        initial_prompt=prompt,
        verbose=None,
    )
    if not isinstance(result, dict):
        return "", None
    segments = result.get("segments")
    text = str(result.get("text", "")).strip()
    if _is_rejected_text(text, segments):
        return "", None
    return text, _mean_logprob(segments)


def _mean_logprob(segments: object) -> float | None:
    if not isinstance(segments, list) or not segments:
        return None
    scores: list[float] = []
    for item in segments:
        if not isinstance(item, dict):
            continue
        value = item.get("avg_logprob")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        scores.append(float(value))
    if not scores:
        return None
    return sum(scores) / len(scores)


_TEXT_MARKS = re.compile(r"[^\w\s]", re.UNICODE)


def _slice_rms(samples) -> float:
    import numpy as np

    window = np.asarray(samples, dtype=np.float64)
    if window.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(window))))


def _is_low_energy(samples) -> bool:
    return _slice_rms(samples) < TURN_SILENCE_RMS


def _normalize_text(text: str) -> str:
    folded = text.replace("İ", "i").replace("I", "ı").casefold()
    return " ".join(_TEXT_MARKS.sub("", folded).split())


def _max_no_speech_prob(segments: object) -> float | None:
    if not isinstance(segments, list):
        return None
    scores: list[float] = []
    for item in segments:
        if not isinstance(item, dict) or "no_speech_prob" not in item:
            continue
        value = item.get("no_speech_prob")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        scores.append(float(value))
    if not scores:
        return None
    return max(scores)


def _is_silence_hallucination(segments: object) -> bool:
    if not isinstance(segments, list):
        return False
    for item in segments:
        if not isinstance(item, dict):
            continue
        no_speech = item.get("no_speech_prob")
        logprob = item.get("avg_logprob")
        if isinstance(no_speech, bool) or not isinstance(no_speech, (int, float)):
            continue
        if isinstance(logprob, bool) or not isinstance(logprob, (int, float)):
            continue
        if float(no_speech) > WHISPER_SILENCE_NO_SPEECH and float(logprob) < WHISPER_SILENCE_LOGPROB:
            return True
    return False


def _is_rejected_text(text: str, segments: object) -> bool:
    if _is_silence_hallucination(segments):
        return True
    no_speech = _max_no_speech_prob(segments)
    if no_speech is not None and no_speech > WHISPER_HALLUCINATION_NO_SPEECH:
        return True
    normalized = _normalize_text(text)
    if not normalized:
        return False
    for phrase in WHISPER_HALLUCINATION_PHRASES:
        if phrase in normalized:
            return True
    tokens = normalized.split()
    if len(tokens) > 2:
        return False
    allowed = {_normalize_text(word) for word in WHISPER_FOREIGN_STOPWORDS}
    return all(token in allowed for token in tokens)


def _text_similarity(left: str, right: str) -> float:
    first = _normalize_text(left)
    second = _normalize_text(right)
    if not first or not second:
        return 0.0
    return SequenceMatcher(None, first, second).ratio()


def _keep_previous_copy(previous: dict, current: dict) -> bool:
    prev_score = previous.get("score")
    next_score = current.get("score")
    prev_known = isinstance(prev_score, (int, float)) and not isinstance(prev_score, bool)
    next_known = isinstance(next_score, (int, float)) and not isinstance(next_score, bool)
    if prev_known and next_known and prev_score != next_score:
        return float(prev_score) > float(next_score)
    prev_len = len(_normalize_text(str(previous.get("text", ""))))
    next_len = len(_normalize_text(str(current.get("text", ""))))
    if prev_len != next_len:
        return prev_len > next_len
    return True


def _drop_bleed_copies(pieces: list[dict]) -> list[dict]:
    ordered = sorted(pieces, key=lambda item: (item["start"], item["end"], item["speaker"]))
    kept: list[dict] = []
    for piece in ordered:
        if not kept:
            kept.append(piece)
            continue
        previous = kept[-1]
        if previous["speaker"] == piece["speaker"]:
            kept.append(piece)
            continue
        if _text_similarity(str(previous["text"]), str(piece["text"])) < TURN_BLEED_SIMILARITY:
            kept.append(piece)
            continue
        if _keep_previous_copy(previous, piece):
            continue
        kept[-1] = piece
    return kept


def _same_window(left: dict, right: dict) -> bool:
    return (
        round(left["slice_start"], 3) == round(right["slice_start"], 3)
        and round(left["slice_end"], 3) == round(right["slice_end"], 3)
    )


_REPETITION_RUN_MIN = 5
_REPETITION_RUN_KEEP = 3
_REPETITION_PHRASE_MAX_TOKENS = 8


def sanitize_segment_text(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return stripped
    tokens = stripped.split()
    if len(tokens) < _REPETITION_RUN_MIN:
        return stripped
    tokens = _limit_identical_token_runs(tokens)
    tokens = _limit_tiled_phrase_runs(tokens)
    return " ".join(tokens)


def sanitize_segments_for_storage(segments: list[dict]) -> list[dict]:
    stored: list[dict] = []
    for segment in segments:
        raw = segment.get("text")
        if not isinstance(raw, str):
            stored.append(segment)
            continue
        cleaned = sanitize_segment_text(raw)
        if cleaned == raw:
            stored.append(segment)
            continue
        stored.append({**segment, "text": cleaned})
    return stored


def _repetition_token_key(token: str) -> str:
    folded = token.replace("İ", "i").replace("I", "ı").casefold()
    return _TEXT_MARKS.sub("", folded)


def _limit_identical_token_runs(tokens: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(tokens):
        end = index + 1
        key = _repetition_token_key(tokens[index])
        while end < len(tokens) and _repetition_token_key(tokens[end]) == key:
            end += 1
        run = end - index
        if run >= _REPETITION_RUN_MIN:
            out.extend(tokens[index : index + _REPETITION_RUN_KEEP])
        else:
            out.extend(tokens[index:end])
        index = end
    return out


def _limit_tiled_phrase_runs(tokens: list[str]) -> list[str]:
    if len(tokens) < _REPETITION_RUN_MIN:
        return tokens
    out: list[str] = []
    index = 0
    while index < len(tokens):
        collapsed = False
        max_size = min(_REPETITION_PHRASE_MAX_TOKENS, len(tokens) - index)
        for size in range(max_size, 1, -1):
            piece = tokens[index : index + size]
            keys = [_repetition_token_key(token) for token in piece]
            repeats = 0
            cursor = index
            while cursor + size <= len(tokens):
                chunk = [_repetition_token_key(token) for token in tokens[cursor : cursor + size]]
                if chunk != keys:
                    break
                repeats += 1
                cursor += size
            if repeats >= _REPETITION_RUN_MIN:
                for _ in range(_REPETITION_RUN_KEEP):
                    out.extend(piece)
                index = cursor
                collapsed = True
                break
        if not collapsed:
            out.append(tokens[index])
            index += 1
    return out


def _segments_from_clips(pieces: list[dict]) -> list[dict]:
    segments: list[dict] = []
    for index, item in enumerate(pieces, start=1):
        segments.append(
            {
                "segmentId": f"SEG-{index:03d}",
                "order": index,
                "speakerLabel": item["speaker"],
                "startTime": round(float(item["start"]), 3),
                "endTime": round(float(item["end"]), 3),
                "text": item["text"],
            }
        )
    return segments


def _merge_same_speaker(turns: list[dict]) -> list[dict]:
    if not turns:
        return []
    ordered = sorted(turns, key=lambda turn: (turn["start"], turn["end"], turn["speaker"]))
    merged = [dict(ordered[0])]
    for turn in ordered[1:]:
        previous = merged[-1]
        gap = round(turn["start"] - previous["end"], 3)
        opening = round(previous["end"] - previous["start"], 3)
        if turn["speaker"] == previous["speaker"] and gap <= TURN_MERGE_GAP_S:
            if opening < TURN_OPENING_S:
                merged.append(dict(turn))
                continue
            previous["end"] = max(previous["end"], turn["end"])
            previous["start"] = min(previous["start"], turn["start"])
            continue
        merged.append(dict(turn))
    return merged


def _drop_isolated_noise(turns: list[dict]) -> list[dict]:
    kept: list[dict] = []
    for index, turn in enumerate(turns):
        duration = round(turn["end"] - turn["start"], 3)
        if duration < TURN_NOISE_S and not _same_speaker_continues(turns, index):
            continue
        kept.append(dict(turn))
    return kept


def _same_speaker_continues(turns: list[dict], index: int) -> bool:
    turn = turns[index]
    for later in turns[index + 1 :]:
        if later["speaker"] != turn["speaker"]:
            continue
        gap = round(later["start"] - turn["end"], 3)
        return gap <= TURN_MERGE_GAP_S
    return False


def _absorb_micro_turns(turns: list[dict]) -> list[dict]:
    absorbed = [dict(turn) for turn in turns]
    if len(absorbed) < 3:
        return absorbed
    limit = len(absorbed)
    for _pass in range(limit):
        changed = False
        for index in range(1, len(absorbed) - 1):
            middle = absorbed[index]
            left = absorbed[index - 1]
            right = absorbed[index + 1]
            duration = round(middle["end"] - middle["start"], 3)
            if (
                duration < TURN_MICRO_S
                and left["speaker"] == right["speaker"]
                and middle["speaker"] != left["speaker"]
            ):
                middle["speaker"] = left["speaker"]
                changed = True
        if not changed:
            break
    return absorbed


def _split_core(turn: dict, duration: float, samples) -> list[tuple[float, float]]:
    start = turn["start"]
    end = turn["end"] if duration <= 0 else min(turn["end"], duration)
    if end <= start:
        return []
    pieces: list[tuple[float, float]] = []
    cursor = start
    while end - cursor > TURN_CHUNK_MAX_S:
        window_end = min(cursor + TURN_CHUNK_MAX_S, end)
        search_start = cursor + TURN_CHUNK_MIN_S
        cut = window_end
        if samples is not None and search_start < window_end:
            quiet = _quietest_time(samples, search_start, window_end)
            if quiet is not None and cursor < quiet < end:
                cut = quiet
        pieces.append((cursor, cut))
        cursor = cut
    pieces.append((cursor, end))
    return pieces


def _quietest_time(samples, start: float, end: float) -> float | None:
    import numpy as np

    frame = int(0.02 * AUDIO_SAMPLE_RATE)
    if frame <= 0:
        return None
    first = int(start * AUDIO_SAMPLE_RATE)
    last = int(end * AUDIO_SAMPLE_RATE)
    if last - first < frame:
        return None
    region = np.asarray(samples[first:last])
    count = len(region) // frame
    if count <= 0:
        return None
    frames = region[: count * frame].reshape(count, frame)
    energy = np.sqrt(np.mean(np.square(frames.astype(np.float64)), axis=1))
    index = int(np.argmin(energy))
    return start + (index * frame) / AUDIO_SAMPLE_RATE


def _padded_clip(
    speaker: str,
    start: float,
    end: float,
    duration: float,
    *,
    pad_start: bool,
    pad_end: bool,
) -> dict:
    # Pyannote sınırı olduğu gibi kalır. Komşu ses açılış cümlesini kesiyordu.
    # Tampon yalnızca 22 s kesitinin yapay kesimine uygulanır.
    slice_start = start - TURN_PAD_S if pad_start else start
    slice_end = end + TURN_PAD_S if pad_end else end
    if slice_start < 0:
        slice_start = 0.0
    if duration > 0:
        slice_end = min(duration, slice_end)
    if slice_end < slice_start:
        slice_end = slice_start
    return {
        "speaker": speaker,
        "start": start,
        "end": end,
        "slice_start": slice_start,
        "slice_end": slice_end,
    }


def _diarize(samples, token: str) -> tuple[list[dict], float, float, float, str]:
    os.environ["HF_TOKEN"] = token
    os.environ["HUGGING_FACE_HUB_TOKEN"] = token
    import torch
    from pyannote.audio import Pipeline

    torch_module = torch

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
    load_s = 0.0
    try:
        load_started = time.perf_counter()
        try:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, use_auth_token=token)
        except TypeError:
            pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL, token=token)
        load_s = time.perf_counter() - load_started
        if pipeline is None:
            raise SpeechFailed("diarization_config")
        device = _place_diarization(pipeline, torch)
        waveform = torch.from_numpy(samples).unsqueeze(0)
        run_started = time.perf_counter()
        audio = {"waveform": waveform, "sample_rate": 16000}
        try:
            output = _run_diarization(pipeline, audio)
        except Exception:
            if device != "mps":
                raise
            _move_pipeline(pipeline, torch, "cpu")
            device = "cpu"
            output = _run_diarization(pipeline, audio)
        run_s = time.perf_counter() - run_started
        peak = _rss_mb()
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
        return turns, load_s, run_s, peak, device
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
        if torch_module.backends.mps.is_available():
            torch_module.mps.empty_cache()


def _place_diarization(pipeline, torch) -> str:
    if not torch.backends.mps.is_available():
        return "cpu"
    try:
        _move_pipeline(pipeline, torch, "mps")
    except Exception:
        _move_pipeline(pipeline, torch, "cpu")
        return "cpu"
    return "mps"


def _move_pipeline(pipeline, torch, device: str) -> None:
    pipeline.to(torch.device(device))


def _run_diarization(pipeline, audio):
    return pipeline(
        audio,
        min_speakers=DIARIZATION_MIN_SPEAKERS,
        max_speakers=DIARIZATION_MAX_SPEAKERS,
    )


def _log_speech_metrics(call_id: str, metrics: dict, segments: list[dict]) -> None:
    device = metrics.get("diarize_device")
    if device not in {"cpu", "mps"}:
        device = "cpu"
    logger.info(
        "callId=%s whisper_load_s=%.3f transcribe_s=%.3f whisper_peak_rss_mb=%.1f "
        "pyannote_load_s=%.3f diarize_s=%.3f diarize_device=%s pyannote_peak_rss_mb=%.1f "
        "align_s=%.3f total_s=%.3f speaker_count=%d segment_count=%d",
        call_id,
        metrics["whisper_load_s"],
        metrics["transcribe_s"],
        metrics["whisper_peak_rss_mb"],
        metrics["pyannote_load_s"],
        metrics["diarize_s"],
        device,
        metrics["pyannote_peak_rss_mb"],
        metrics["align_s"],
        metrics["total_s"],
        len(_speaker_labels(segments)),
        len(segments),
    )


def _speaker_labels(segments: list[dict]) -> set[str]:
    return {
        segment.get("speakerLabel")
        for segment in segments
        if isinstance(segment.get("speakerLabel"), str) and segment.get("speakerLabel")
    }


def _label_piece(piece: dict, turns: list[dict]) -> list[dict]:
    words = _prepared_words(piece.get("words"))
    if words:
        return _label_words(words, turns)
    text = str(piece.get("text", "")).strip()
    if not text:
        return []
    start = _seconds(piece.get("start"))
    end = _seconds(piece.get("end"))
    if end < start:
        end = start
    speaker = _speaker_for_interval(start, end, turns)
    if speaker is None:
        return []
    return [_labeled(speaker, start, end, text)]


def _label_words(words: list[dict], turns: list[dict]) -> list[dict]:
    groups: list[dict] = []
    for word in words:
        speaker = _speaker_for_word(word["start"], word["end"], turns)
        if speaker is None:
            continue
        if groups and groups[-1]["speaker"] == speaker:
            groups[-1]["end"] = word["end"]
            groups[-1]["texts"].append(word["text"])
            continue
        groups.append(
            {
                "speaker": speaker,
                "start": word["start"],
                "end": word["end"],
                "texts": [word["text"]],
            }
        )
    labeled: list[dict] = []
    for group in groups:
        text = " ".join(group["texts"]).strip()
        if not text:
            continue
        labeled.append(_labeled(group["speaker"], group["start"], group["end"], text))
    return labeled


def _labeled(speaker: str, start: float, end: float, text: str) -> dict:
    return {
        "speakerLabel": speaker,
        "startTime": round(start, 3),
        "endTime": round(end, 3),
        "text": text,
    }


def _prepared_words(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        return []
    words: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(item.get("start"))
        end = _seconds(item.get("end"))
        if end < start:
            end = start
        words.append({"start": start, "end": end, "text": text})
    words.sort(key=lambda word: (word["start"], word["end"], word["text"]))
    return words


def _segment_words(segment) -> list[dict]:
    raw = getattr(segment, "words", None)
    if not raw:
        return []
    words: list[dict] = []
    for word in raw:
        text = str(getattr(word, "word", "") or "").strip()
        if not text:
            continue
        words.append(
            {
                "start": float(getattr(word, "start", 0.0) or 0.0),
                "end": float(getattr(word, "end", 0.0) or 0.0),
                "text": text,
            }
        )
    return words


def _speaker_for_word(start: float, end: float, turns: list[dict]) -> str | None:
    speaker = _speaker_for_interval(start, end, turns)
    if speaker is not None:
        return speaker
    return _nearest_speaker(start, end, turns, _WORD_SNAP_SECONDS)


def _nearest_speaker(start: float, end: float, turns: list[dict], max_gap: float) -> str | None:
    best_label: str | None = None
    best_key: tuple | None = None
    for turn in _prepared_turns(turns):
        gap = _gap(start, end, turn["start"], turn["end"])
        if gap > max_gap:
            continue
        key = (gap, turn["start"], turn["speaker"])
        if best_key is None or key < best_key:
            best_key = key
            best_label = turn["speaker"]
    return best_label


def _speaker_for_interval(start: float, end: float, turns: list[dict]) -> str | None:
    best_label: str | None = None
    best_key: tuple | None = None
    for turn in _prepared_turns(turns):
        overlap = _overlap(start, end, turn["start"], turn["end"])
        if overlap <= 0:
            continue
        key = (overlap, -turn["start"], turn["speaker"])
        if best_key is None or key > best_key:
            best_key = key
            best_label = turn["speaker"]
    return best_label


def _nearest_dominant_speaker(
    turn: dict,
    dominant_turns: list[dict],
    durations: dict[str, float],
) -> str:
    def rank(other: dict) -> tuple:
        gap = _gap(turn["start"], turn["end"], other["start"], other["end"])
        overlap = _overlap(turn["start"], turn["end"], other["start"], other["end"])
        return (
            gap,
            -overlap,
            -durations[other["speaker"]],
            other["start"],
            other["speaker"],
        )

    return min(dominant_turns, key=rank)["speaker"]


def _prepared_turns(turns: list[dict]) -> list[dict]:
    prepared: list[dict] = []
    for turn in turns:
        label = turn.get("speaker")
        if not isinstance(label, str) or not label.strip():
            continue
        start = _seconds(turn.get("start"))
        end = _seconds(turn.get("end"))
        if end <= start:
            continue
        prepared.append({"start": start, "end": end, "speaker": label.strip()})
    return prepared


def _overlap(start: float, end: float, turn_start: float, turn_end: float) -> float:
    return max(0.0, min(end, turn_end) - max(start, turn_start))


def _gap(start: float, end: float, turn_start: float, turn_end: float) -> float:
    if end <= turn_start:
        return turn_start - end
    if start >= turn_end:
        return start - turn_end
    return 0.0


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    seconds = float(value)
    if seconds < 0:
        return 0.0
    return seconds


def _rss_mb() -> float:
    if sys.platform == "darwin":
        resident = _darwin_resident_bytes()
        if resident > 0:
            return resident / (1024 * 1024)
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            pages = int(handle.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except (OSError, IndexError, ValueError):
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _darwin_resident_bytes() -> int:
    class _ProcTaskInfo(ctypes.Structure):
        _fields_ = [
            ("pti_virtual_size", ctypes.c_uint64),
            ("pti_resident_size", ctypes.c_uint64),
            ("pti_total_user", ctypes.c_uint64),
            ("pti_total_system", ctypes.c_uint64),
            ("pti_threads_user", ctypes.c_uint64),
            ("pti_threads_system", ctypes.c_uint64),
            ("pti_policy", ctypes.c_int32),
            ("pti_faults", ctypes.c_int32),
            ("pti_pageins", ctypes.c_int32),
            ("pti_cow_faults", ctypes.c_int32),
            ("pti_messages_sent", ctypes.c_int32),
            ("pti_messages_received", ctypes.c_int32),
            ("pti_syscalls_mach", ctypes.c_int32),
            ("pti_syscalls_unix", ctypes.c_int32),
            ("pti_csw", ctypes.c_int32),
            ("pti_threadnum", ctypes.c_int32),
            ("pti_numrunning", ctypes.c_int32),
            ("pti_priority", ctypes.c_int32),
        ]

    libc_name = ctypes.util.find_library("c")
    if not libc_name:
        return 0
    libc = ctypes.CDLL(libc_name, use_errno=True)
    info = _ProcTaskInfo()
    size = ctypes.sizeof(info)
    written = libc.proc_pidinfo(os.getpid(), _PROC_PIDTASKINFO, 0, ctypes.byref(info), size)
    if written != size:
        return 0
    return int(info.pti_resident_size)
