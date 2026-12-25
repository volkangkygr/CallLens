import ctypes
import ctypes.util
from concurrent.futures import Future, ThreadPoolExecutor
import gc
import json
import logging
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave
import urllib.error
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

from core.config import (
    AUDIO_FILTER,
    AUDIO_SAMPLE_RATE,
    GROQ_DIRECT_UPLOAD_SUFFIXES,
    GROQ_MAX_UPLOAD_BYTES,
    GROQ_UPLOAD_BITRATE,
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
from services.transcript_refinement import refine_transcript

logger = logging.getLogger("uvicorn.error")

_WORD_SNAP_SECONDS = 0.4
DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"
DIARIZATION_MIN_SPEAKERS = 2
DIARIZATION_MAX_SPEAKERS = 4
_PROC_PIDTASKINFO = 4
GROQ_ASR_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# Groq ön ucu varsayılan urllib User-Agent'ta Cloudflare 1010 döner.
GROQ_HTTP_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_ASR_PROVIDERS = frozenset({"groq", "mlx", "groq_with_mlx_fallback"})
_SINGLE_PASS_ORPHAN_MAX_S = 0.5
_CROSSING_TURN_OVERLAP_S = 1.25
_CROSSING_TURN_FRACTION = 0.32
_TURN_MAJORITY_OVERLAP = 0.55
_GARBLED_SHORT_TOKEN_RATIO = 0.42
_GARBLED_MIN_TOKENS = 10
_GROQ_CLIP_MARGIN_S = 0.35
_GROQ_CLIP_MIN_INSIDE_RATIO = 0.72


class SpeechFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class _GroqPrefetch(NamedTuple):
    status: str
    elapsed_s: float
    segments: list[dict]
    groq_429: int
    category: str | None


def _groq_full_file_timed(upload: Path, call_id: str) -> _GroqPrefetch:
    started = time.perf_counter()
    try:
        segments, groq_429 = _transcribe_full_groq(upload, call_id=call_id)
        return _GroqPrefetch(
            "ok",
            time.perf_counter() - started,
            segments,
            groq_429,
            None,
        )
    except SpeechFailed as error:
        return _GroqPrefetch(
            "failed",
            time.perf_counter() - started,
            [],
            0,
            error.category,
        )


def _drain_parallel_groq(
    groq_future: Future[_GroqPrefetch] | None,
    groq_executor: ThreadPoolExecutor | None,
) -> None:
    if groq_future is None:
        return
    try:
        groq_future.result()
    except Exception:
        pass
    finally:
        if groq_executor is not None:
            groq_executor.shutdown(wait=True)


def exactly_two_speakers(segments: list[dict]) -> bool:
    return len(_speaker_labels(segments)) == 2


def speaker_count_allowed(segments: list[dict]) -> bool:
    count = len(_speaker_labels(segments))
    return DIARIZATION_MIN_SPEAKERS <= count <= DIARIZATION_MAX_SPEAKERS


def align_asr_segments_to_turns(
    asr_segments: list[dict],
    turns: list[dict],
    *,
    orphan_max_s: float = _SINGLE_PASS_ORPHAN_MAX_S,
) -> list[dict]:
    prepared = _prepared_turns(turns)
    if not prepared or not asr_segments:
        return []
    ordered = sorted(
        asr_segments,
        key=lambda item: (_seconds(item.get("start")), _seconds(item.get("end"))),
    )
    pieces: list[dict] = []
    for turn in prepared:
        texts: list[str] = []
        window_starts: list[float] = []
        window_ends: list[float] = []
        metas: list[dict] = []
        force_mlx = False
        turn_index = prepared.index(turn)
        last_index = len(prepared) - 1
        for segment in ordered:
            text = str(segment.get("text", "")).strip()
            if not text:
                continue
            meta = segment.get("asr_meta")
            if meta is None:
                meta = {
                    "avg_logprob": segment.get("avg_logprob"),
                    "no_speech_prob": segment.get("no_speech_prob"),
                }
            meta_list = [meta] if isinstance(meta, dict) else None
            if _is_rejected_text(text, meta_list):
                force_mlx = True
                continue
            start = _seconds(segment.get("start"))
            end = _seconds(segment.get("end"))
            if end <= start:
                continue
            if not _segment_belongs_to_turn(
                start, end, turn, turn_index, last_index, prepared, orphan_max_s
            ):
                continue
            duration = end - start
            t_mid = (start + end) / 2.0
            mid_in_turn = _midpoint_in_turn(t_mid, turn, turn_index, last_index)
            if _asr_crosses_turns(start, end, prepared):
                force_mlx = True
                if not mid_in_turn:
                    continue
                if duration >= _CROSSING_TURN_OVERLAP_S:
                    continue
            texts.append(text)
            window_starts.append(max(start, turn["start"]))
            window_ends.append(min(end, turn["end"]))
            metas.append(meta if isinstance(meta, dict) else {})
        if not texts:
            if force_mlx:
                pieces.append(
                    {
                        "speaker": turn["speaker"],
                        "start": turn["start"],
                        "end": turn["end"],
                        "text": "",
                        "force_mlx_patch": True,
                    }
                )
            continue
        joined = " ".join(texts).strip()
        if _is_garbled_text(joined):
            force_mlx = True
        piece = {
            "speaker": turn["speaker"],
            "start": min(window_starts) if window_starts else turn["start"],
            "end": max(window_ends) if window_ends else turn["end"],
            "text": joined,
            "asr_meta": metas[0] if metas else None,
        }
        if force_mlx:
            piece["force_mlx_patch"] = True
        pieces.append(piece)
    pieces.sort(key=lambda item: (item["start"], item["end"], item["speaker"]))
    return pieces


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
        "groq_transcribe_s": 0.0,
        "total_s": 0.0,
    }
    speech_obs = {
        "asr_provider": "",
        "asr_mode": "",
        "groq_429": 0,
        "fallback_mlx": "absent",
        "mlx_patch_count": 0,
    }
    segments: list[dict] = []
    samples = None
    normalized: Path | None = None
    groq_upload: Path | None = None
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
        use_single_pass = not settings.speech_legacy_clip_mode
        parallel_provider = _resolve_asr_provider() if use_single_pass else "mlx"
        groq_executor: ThreadPoolExecutor | None = None
        groq_future: Future[_GroqPrefetch] | None = None
        if use_single_pass and parallel_provider != "mlx":
            if normalized is None:
                raise SpeechFailed("speech_processing")
            upload, groq_upload = _select_groq_media(path, normalized)
            groq_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="groq-asr")
            groq_future = groq_executor.submit(_groq_full_file_timed, upload, call_id)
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
            _drain_parallel_groq(groq_future, groq_executor)
            raise
        except Exception:
            log_stage(
                call_id,
                "diarization",
                event="end",
                duration_ms=_duration_ms(diarize_started),
                error_category="speech_processing",
            )
            _drain_parallel_groq(groq_future, groq_executor)
            raise SpeechFailed("speech_processing") from None
        groq_prefetch: _GroqPrefetch | None = None
        if groq_future is not None:
            try:
                groq_prefetch = groq_future.result()
            finally:
                if groq_executor is not None:
                    groq_executor.shutdown(wait=True)
        prompt = whisper_prompt(company_name, rubric_texts)
        if settings.speech_legacy_clip_mode:
            smooth_started = time.perf_counter()
            duration = len(samples) / AUDIO_SAMPLE_RATE
            clips = clip_turns(turns, duration, samples)
            smooth_s = time.perf_counter() - smooth_started
            try:
                pieces, load_s, run_s, peak = _transcribe_clips(samples, clips, prompt)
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
            speech_obs["asr_mode"] = "legacy_clips"
        else:
            speech_obs["asr_mode"] = "single_pass"
            provider = parallel_provider
            speech_obs["asr_provider"] = provider
            duration = len(samples) / AUDIO_SAMPLE_RATE
            asr_segments: list[dict] = []
            groq_429 = 0
            groq_segment_count = 0
            mlx_patch_count = 0
            use_mlx_clips = provider == "mlx"
            try:
                if provider != "mlx":
                    if groq_prefetch is None:
                        raise SpeechFailed("speech_processing")
                    metrics["groq_transcribe_s"] = groq_prefetch.elapsed_s
                    try:
                        if groq_prefetch.status != "ok":
                            raise SpeechFailed(groq_prefetch.category or "speech_processing")
                        asr_segments = groq_prefetch.segments
                        groq_429 = groq_prefetch.groq_429
                        speech_obs["groq_429"] = groq_429
                        groq_segment_count = len(asr_segments)
                    except SpeechFailed:
                        if provider == "groq":
                            raise
                        logger.warning(
                            "callId=%s groq tam dosya başarısız; mlx kesit modu",
                            call_id,
                        )
                        speech_obs["fallback_mlx"] = "present"
                        use_mlx_clips = True
            except SpeechFailed:
                if provider == "groq_with_mlx_fallback" and speech_obs["fallback_mlx"] == "absent":
                    speech_obs["fallback_mlx"] = "present"
                    use_mlx_clips = True
                else:
                    raise
            except Exception:
                if provider == "groq_with_mlx_fallback":
                    speech_obs["fallback_mlx"] = "present"
                    use_mlx_clips = True
                else:
                    raise SpeechFailed("speech_processing") from None
            align_prep_s = 0.0
            mlx_asr_s = 0.0
            pieces: list[dict] = []
            try:
                if use_mlx_clips:
                    speech_obs["asr_mode"] = "single_pass_mlx_clips"
                    clip_plan_started = time.perf_counter()
                    clips = clip_turns(turns, duration, samples)
                    align_prep_s += time.perf_counter() - clip_plan_started
                    pieces, load_s, run_s, peak = _transcribe_clips(samples, clips, prompt)
                    mlx_asr_s = run_s
                    metrics["whisper_load_s"] = load_s
                    metrics["whisper_peak_rss_mb"] = peak
                    mlx_patch_count = len(clips)
                else:
                    speech_obs["asr_mode"] = "single_pass_groq"
                    groq_align_started = time.perf_counter()
                    turns_align = _turns_for_groq_alignment(turns)
                    align_turns = _turns_with_speech_energy(turns_align, samples)
                    pieces, groq_stats = _pieces_from_groq_segments(asr_segments, turns_align)
                    align_prep_s += time.perf_counter() - groq_align_started
                    patch_started = time.perf_counter()
                    pieces, mlx_patch_count = _mlx_patch_turn_gaps(
                        samples,
                        align_turns,
                        pieces,
                        prompt,
                    )
                    mlx_asr_s = time.perf_counter() - patch_started
                    logger.info(
                        "callId=%s groq_stats in=%d out=%d orphans=%d "
                        "word_groups=%d groq_words_returned=%d "
                        "groq_speaker_split_segments=%d rejected=%d",
                        call_id,
                        groq_stats["groq_segments_in"],
                        groq_stats["groq_segments_out"],
                        groq_stats["groq_orphan_assigned"],
                        groq_stats["groq_word_groups"],
                        groq_stats["groq_words_returned"],
                        groq_stats["groq_speaker_split_segments"],
                        groq_stats["groq_rejected"],
                    )
            except SpeechFailed:
                raise
            except Exception:
                raise SpeechFailed("speech_processing") from None
            speech_obs["mlx_patch_count"] = mlx_patch_count
            metrics["transcribe_s"] = metrics["groq_transcribe_s"] + mlx_asr_s
            pack_started = time.perf_counter()
            kept = _drop_bleed_copies(pieces)
            for item in kept:
                item.pop("score", None)
            segments = _segments_from_clips(kept)
            if not use_mlx_clips and settings.enable_llm_transcript_refinement:
                refined = refine_transcript(call_id, segments)
                if refined is not None and speaker_count_allowed(refined):
                    speech_obs["asr_mode"] = "single_pass_groq_refined"
                    segments = refined
            align_prep_s += time.perf_counter() - pack_started
            metrics["align_s"] = align_prep_s
            logger.info(
                "callId=%s groq_segment_count=%d mlx_turn_patch=%d",
                call_id,
                groq_segment_count,
                mlx_patch_count,
            )
        if not speaker_count_allowed(segments):
            raise SpeechFailed("speaker_count")
        return sanitize_segments_for_storage(segments)
    except SpeechFailed as error:
        failure = error.category
        raise
    finally:
        if normalized is not None:
            normalized.unlink(missing_ok=True)
        if groq_upload is not None:
            groq_upload.unlink(missing_ok=True)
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
            asr_provider=speech_obs["asr_provider"] or None,
            asr_mode=speech_obs["asr_mode"] or None,
            groq_429=speech_obs["groq_429"] if speech_obs["asr_mode"] == "single_pass" else None,
            fallback_mlx=speech_obs["fallback_mlx"] if speech_obs["asr_mode"] == "single_pass" else None,
            mlx_patch_count=(
                speech_obs["mlx_patch_count"] if speech_obs["asr_mode"] == "single_pass" else None
            ),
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


def groq_upload_command(ffmpeg: str, source: str, dest: str) -> list[str]:
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        source,
        "-ac",
        "1",
        "-ar",
        str(AUDIO_SAMPLE_RATE),
        "-b:a",
        GROQ_UPLOAD_BITRATE,
        dest,
    ]


def _groq_source_size(source: Path) -> int:
    try:
        return source.stat().st_size
    except OSError:
        return 0


def _groq_uses_original_upload(source: Path) -> bool:
    if _groq_source_size(source) <= 0 or _groq_source_size(source) > GROQ_MAX_UPLOAD_BYTES:
        return False
    return source.suffix.lower() in GROQ_DIRECT_UPLOAD_SUFFIXES


def _select_groq_media(source: Path, normalized: Path) -> tuple[Path, Path | None]:
    size = _groq_source_size(normalized)
    if size <= 0:
        raise SpeechFailed("speech_processing")
    if size <= GROQ_MAX_UPLOAD_BYTES:
        return normalized, None
    try:
        encoded = _encode_groq_upload(source)
    except SpeechFailed:
        return normalized, None
    return encoded, encoded


def _encode_groq_upload(source: Path) -> Path:
    ffmpeg = _ffmpeg_bin()
    for suffix in (".mp3", ".ogg"):
        handle = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        handle.close()
        dest = Path(handle.name)
        command = groq_upload_command(ffmpeg, str(source), str(dest))
        try:
            completed = subprocess.run(command, capture_output=True, check=False)
        except OSError:
            dest.unlink(missing_ok=True)
            continue
        if completed.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            return dest
        dest.unlink(missing_ok=True)
    raise SpeechFailed("speech_processing")


def smooth_turns(turns: list[dict]) -> list[dict]:
    merged = _merge_same_speaker(_prepared_turns(turns))
    absorbed = _merge_same_speaker(_absorb_micro_turns(merged))
    return _drop_isolated_noise(absorbed)


def _merge_intervals(blocks: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not blocks:
        return []
    ordered = sorted(blocks, key=lambda item: item[0])
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for start, end in ordered[1:]:
        previous = merged[-1]
        if start <= previous[1] + 1e-6:
            previous[1] = max(previous[1], end)
            continue
        merged.append([start, end])
    return [(item[0], item[1]) for item in merged]


def _subtract_intervals(
    start: float,
    end: float,
    blocks: list[tuple[float, float]],
    *,
    min_s: float,
) -> list[tuple[float, float]]:
    if end <= start:
        return []
    clipped = [
        (max(start, block_start), min(end, block_end))
        for block_start, block_end in blocks
        if block_end > block_start and block_start < end and block_end > start
    ]
    merged = _merge_intervals(clipped)
    if not merged:
        return [(start, end)] if end - start >= min_s else []
    kept: list[tuple[float, float]] = []
    cursor = start
    for block_start, block_end in merged:
        if block_start > cursor and block_start - cursor >= min_s:
            kept.append((cursor, block_start))
        cursor = max(cursor, block_end)
    if end > cursor and end - cursor >= min_s:
        kept.append((cursor, end))
    return kept


def _cross_speaker_blocks(
    turn: dict,
    all_turns: list[dict],
    window_start: float,
    window_end: float,
) -> list[tuple[float, float]]:
    blocks: list[tuple[float, float]] = []
    speaker = turn["speaker"]
    for other in all_turns:
        if other["speaker"] == speaker:
            continue
        overlap = _overlap(window_start, window_end, other["start"], other["end"])
        if overlap <= 0:
            continue
        blocks.append(
            (
                max(window_start, other["start"]),
                min(window_end, other["end"]),
            )
        )
    return blocks


def _clamp_clip_slice_from_cross_speaker(clip: dict, all_turns: list[dict]) -> None:
    speaker = clip["speaker"]
    slice_start = float(clip["slice_start"])
    slice_end = float(clip["slice_end"])
    for other in all_turns:
        if other["speaker"] == speaker:
            continue
        if slice_end > other["start"] and slice_start < other["start"] < slice_end:
            slice_end = min(slice_end, other["start"])
        if slice_start < other["end"] and slice_end > other["end"] > slice_start:
            slice_start = max(slice_start, other["end"])
    clip["slice_start"] = max(0.0, slice_start)
    clip["slice_end"] = max(clip["slice_start"], slice_end)


def clip_turns(turns: list[dict], duration: float, samples=None) -> list[dict]:
    bounded = duration if isinstance(duration, (int, float)) and duration > 0 else 0.0
    smoothed = smooth_turns(turns)
    clips: list[dict] = []
    for turn in smoothed:
        parts = _split_core(turn, bounded, samples)
        for index, (start, end) in enumerate(parts):
            cross_blocks = _cross_speaker_blocks(turn, smoothed, start, end)
            if cross_blocks:
                owned = _subtract_intervals(
                    start,
                    end,
                    cross_blocks,
                    min_s=TURN_NOISE_S,
                )
            else:
                owned = [(start, end)] if end > start else []
            if not owned:
                continue
            part_last = len(parts) - 1
            owned_last = len(owned) - 1
            for sub_index, (sub_start, sub_end) in enumerate(owned):
                core = _padded_clip(
                    turn["speaker"],
                    sub_start,
                    sub_end,
                    bounded,
                    pad_start=False,
                    pad_end=False,
                )
                short = round(sub_end - sub_start, 3) < _SHORT_CLIP_S
                pad_start = index > 0 or sub_index > 0
                pad_end = index < part_last or sub_index < owned_last
                single_window = len(parts) == 1 and len(owned) == 1
                if single_window and short:
                    primary = _padded_clip(
                        turn["speaker"],
                        sub_start,
                        sub_end,
                        bounded,
                        pad_start=True,
                        pad_end=True,
                    )
                    alternate = core
                elif single_window:
                    primary = core
                    alternate = _padded_clip(
                        turn["speaker"],
                        sub_start,
                        sub_end,
                        bounded,
                        pad_start=True,
                        pad_end=True,
                    )
                else:
                    primary = _padded_clip(
                        turn["speaker"],
                        sub_start,
                        sub_end,
                        bounded,
                        pad_start=pad_start,
                        pad_end=pad_end,
                    )
                    alternate = core
                if not _same_window(primary, alternate):
                    primary["alt_start"] = alternate["slice_start"]
                    primary["alt_end"] = alternate["slice_end"]
                _clamp_clip_slice_from_cross_speaker(primary, smoothed)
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


def _resolve_asr_provider() -> str:
    configured = settings.asr_provider.strip().lower()
    if configured not in _ASR_PROVIDERS:
        configured = "groq_with_mlx_fallback"
    if configured in {"groq", "groq_with_mlx_fallback"} and not settings.groq_api_key.strip():
        logger.warning("GROQ_API_KEY tanımlı değil; mlx ASR kullanılacak")
        return "mlx"
    return configured


def _midpoint_in_turn(
    moment: float,
    turn: dict,
    turn_index: int,
    last_index: int,
) -> bool:
    if turn_index < last_index:
        return turn["start"] <= moment < turn["end"]
    return turn["start"] <= moment <= turn["end"]


def _segment_belongs_to_turn(
    start: float,
    end: float,
    turn: dict,
    turn_index: int,
    last_index: int,
    turns: list[dict],
    orphan_max_s: float,
) -> bool:
    overlap = _overlap(start, end, turn["start"], turn["end"])
    if overlap <= 0:
        return False
    duration = end - start
    if duration <= 0:
        return False
    t_mid = (start + end) / 2.0
    mid_in_turn = _midpoint_in_turn(t_mid, turn, turn_index, last_index)
    majority = overlap / duration >= _TURN_MAJORITY_OVERLAP
    if not mid_in_turn and not majority:
        return False
    best_overlap = max(_overlap(start, end, item["start"], item["end"]) for item in turns)
    if overlap + 1e-6 < best_overlap:
        return False
    if overlap + 1e-6 == best_overlap and mid_in_turn:
        for index, item in enumerate(turns):
            if index == turn_index:
                continue
            other = _overlap(start, end, item["start"], item["end"])
            if other + 1e-6 < best_overlap:
                continue
            if _midpoint_in_turn(t_mid, item, index, last_index):
                if index > turn_index:
                    return False
    if not mid_in_turn and not majority and end - start < orphan_max_s:
        return False
    return True


def _asr_crosses_turns(start: float, end: float, turns: list[dict]) -> bool:
    duration = end - start
    if duration <= 0:
        return False
    threshold = min(_CROSSING_TURN_OVERLAP_S, duration * _CROSSING_TURN_FRACTION)
    hits = 0
    for turn in turns:
        if _overlap(start, end, turn["start"], turn["end"]) >= threshold:
            hits += 1
            if hits > 1:
                return True
    return False


def _is_garbled_text(text: str) -> bool:
    tokens = _normalize_text(text).split()
    if len(tokens) < _GARBLED_MIN_TOKENS:
        return False
    short = sum(1 for token in tokens if len(token) <= 2)
    if short / len(tokens) >= _GARBLED_SHORT_TOKEN_RATIO:
        return True
    avg_len = sum(len(token) for token in tokens) / len(tokens)
    return avg_len < 3.6


def _turn_index_for_time(moment: float, turns: list[dict]) -> int | None:
    for index, turn in enumerate(turns):
        if turn["start"] <= moment < turn["end"]:
            return index
    if turns:
        last = turns[-1]
        if moment == last["end"]:
            return len(turns) - 1
    return None


def _nearest_turn_index(moment: float, turns: list[dict]) -> int | None:
    best_index: int | None = None
    best_distance: float | None = None
    for index, turn in enumerate(turns):
        if turn["start"] <= moment <= turn["end"]:
            return index
        if moment < turn["start"]:
            distance = turn["start"] - moment
        else:
            distance = moment - turn["end"]
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_index = index
    return best_index


def _turns_with_speech_energy(turns: list[dict], samples) -> list[dict]:
    kept: list[dict] = []
    total = len(samples)
    for turn in _prepared_turns(turns):
        start = int(turn["start"] * AUDIO_SAMPLE_RATE)
        end = int(turn["end"] * AUDIO_SAMPLE_RATE)
        if start < 0:
            start = 0
        if end > total:
            end = total
        if end <= start:
            continue
        window = samples[start:end]
        if _is_low_energy(window):
            continue
        kept.append(dict(turn))
    return kept


def _audio_media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".mp3":
        return "audio/mpeg"
    if suffix == ".ogg":
        return "audio/ogg"
    if suffix == ".m4a":
        return "audio/mp4"
    if suffix == ".flac":
        return "audio/flac"
    if suffix == ".webm":
        return "audio/webm"
    return "audio/wav"


def _groq_multipart_body(
    file_path: Path,
    fields: dict[str, str],
    *,
    array_fields: dict[str, list[str]] | None = None,
    media_type: str = "audio/wav",
) -> tuple[bytes, str]:
    boundary = f"----groq{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(f"{value}\r\n".encode())
    for name, values in (array_fields or {}).items():
        for value in values:
            chunks.append(f"--{boundary}\r\n".encode())
            chunks.append(
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
            )
            chunks.append(f"{value}\r\n".encode())
    chunks.append(f"--{boundary}\r\n".encode())
    filename = file_path.name
    chunks.append(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
    )
    chunks.append(f"Content-Type: {media_type}\r\n\r\n".encode())
    chunks.append(file_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _parse_groq_verbose_segments(payload: dict) -> list[dict]:
    raw = payload.get("segments")
    if not isinstance(raw, list):
        text = str(payload.get("text", "")).strip()
        if not text:
            return []
        duration = _seconds(payload.get("duration"))
        return [
            {
                "start": 0.0,
                "end": duration if duration > 0 else 0.001,
                "text": text,
                "asr_meta": {"avg_logprob": None, "no_speech_prob": None},
            }
        ]
    segments: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(item.get("start"))
        end = _seconds(item.get("end"))
        if end <= start:
            end = start + 0.001
        words = _groq_words_from_segment(item)
        segments.append(
            {
                "start": start,
                "end": end,
                "text": text,
                "words": words,
                "avg_logprob": item.get("avg_logprob"),
                "no_speech_prob": item.get("no_speech_prob"),
                "asr_meta": {
                    "avg_logprob": item.get("avg_logprob"),
                    "no_speech_prob": item.get("no_speech_prob"),
                },
            }
        )
    return segments


def _groq_words_from_segment(item: dict) -> list[dict]:
    raw = item.get("words")
    if not isinstance(raw, list):
        return []
    words: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("word", entry.get("text", ""))).strip()
        if not text:
            continue
        start = _seconds(entry.get("start"))
        end = _seconds(entry.get("end"))
        if end < start:
            end = start
        words.append({"start": start, "end": end, "text": text})
    words.sort(key=lambda word: (word["start"], word["end"], word["text"]))
    return words


def _groq_asr_form_fields() -> tuple[dict[str, str], dict[str, list[str]] | None]:
    fields = {
        "model": settings.groq_asr_model.strip() or "whisper-large-v3",
        "language": WHISPER_LANGUAGE,
        "response_format": "verbose_json",
        "temperature": "0",
    }
    # Groq transcription ucu `timestamp_granularities` kabul etmez (400 unknown_param).
    # `groq_use_word_timestamps` yanıttaki `words` alanını işlemek içindir; multipart'a eklenmez.
    return fields, None


def _transcribe_full_groq(
    wav_path: Path,
    *,
    call_id: str | None = None,
) -> tuple[list[dict], int]:
    api_key = settings.groq_api_key.strip()
    if not api_key:
        raise SpeechFailed("speech_processing")
    logged_call = call_id or "-"
    category = "speech_processing"
    fields, array_fields = _groq_asr_form_fields()
    body, content_type = _groq_multipart_body(
        wav_path,
        fields,
        array_fields=array_fields,
        media_type=_audio_media_type(wav_path),
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": content_type,
        "Accept": "application/json",
        "User-Agent": GROQ_HTTP_USER_AGENT,
    }
    max_retries = max(0, int(settings.groq_max_429_retries))
    timeout = max(30, int(settings.groq_asr_timeout))
    attempt = 0
    groq_429 = 0
    started = time.perf_counter()
    while True:
        request = urllib.request.Request(GROQ_ASR_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < max_retries:
                groq_429 += 1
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
            duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "callId=%s stage=groq_asr outcome=http_%s errorCategory=%s "
                "durationMs=%d groq_429=%d",
                logged_call,
                error.code,
                category,
                duration_ms,
                groq_429,
            )
            raise SpeechFailed(category) from error
        except urllib.error.URLError as error:
            duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "callId=%s stage=groq_asr outcome=url_error errorCategory=%s "
                "durationMs=%d groq_429=%d",
                logged_call,
                category,
                duration_ms,
                groq_429,
            )
            raise SpeechFailed(category) from error
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "callId=%s stage=groq_asr outcome=invalid_json errorCategory=%s "
                "durationMs=%d groq_429=%d",
                logged_call,
                category,
                duration_ms,
                groq_429,
            )
            raise SpeechFailed(category) from error
        if not isinstance(payload, dict):
            duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "callId=%s stage=groq_asr outcome=invalid_payload errorCategory=%s "
                "durationMs=%d groq_429=%d",
                logged_call,
                category,
                duration_ms,
                groq_429,
            )
            raise SpeechFailed(category)
        segments = _parse_groq_verbose_segments(payload)
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "callId=%s stage=groq_asr outcome=ok durationMs=%d segment_count=%d "
            "groq_429=%d",
            logged_call,
            duration_ms,
            len(segments),
            groq_429,
        )
        return segments, groq_429


def _transcribe_full_mlx(samples, prompt: str) -> tuple[list[dict], float, float, float]:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    load_started = time.perf_counter()
    ModelHolder.get_model(WHISPER_MODEL, mx.float16)
    load_s = time.perf_counter() - load_started
    peak = _rss_mb()
    active_prompt = prompt if isinstance(prompt, str) and prompt.strip() else WHISPER_INITIAL_PROMPT
    try:
        run_started = time.perf_counter()
        result = mlx_whisper.transcribe(
            samples,
            path_or_hf_repo=WHISPER_MODEL,
            language=WHISPER_LANGUAGE,
            temperature=WHISPER_TEMPERATURE,
            condition_on_previous_text=WHISPER_CONDITION_ON_PREVIOUS_TEXT,
            compression_ratio_threshold=WHISPER_COMPRESSION_RATIO_THRESHOLD,
            no_speech_threshold=WHISPER_NO_SPEECH_THRESHOLD,
            word_timestamps=WHISPER_WORD_TIMESTAMPS,
            initial_prompt=active_prompt,
            verbose=None,
        )
        peak = max(peak, _rss_mb())
        segments = _mlx_result_segments(result)
        run_s = time.perf_counter() - run_started
        return segments, load_s, run_s, peak
    finally:
        ModelHolder.model = None
        ModelHolder.model_path = None
        mx.clear_cache()
        gc.collect()


def _mlx_result_segments(result: object) -> list[dict]:
    if not isinstance(result, dict):
        return []
    raw = result.get("segments")
    if not isinstance(raw, list):
        text = str(result.get("text", "")).strip()
        if not text or _is_rejected_text(text, None):
            return []
        return [{"start": 0.0, "end": 0.001, "text": text, "asr_meta": None}]
    segments: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(item.get("start"))
        end = _seconds(item.get("end"))
        if end <= start:
            end = start + 0.001
        meta = [{"avg_logprob": item.get("avg_logprob"), "no_speech_prob": item.get("no_speech_prob")}]
        if _is_rejected_text(text, meta):
            continue
        segments.append(
            {
                "start": start,
                "end": end,
                "text": text,
                "asr_meta": {
                    "avg_logprob": item.get("avg_logprob"),
                    "no_speech_prob": item.get("no_speech_prob"),
                },
            }
        )
    return segments


_GROQ_NEAREST_TURN_S = 1.5
_GROQ_ORPHAN_MAX_GAP_S = 120.0


def _turns_for_groq_alignment(turns: list[dict]) -> list[dict]:
    smooth = smooth_turns(turns)
    speakers = {turn["speaker"] for turn in _prepared_turns(smooth)}
    if len(speakers) > DIARIZATION_MAX_SPEAKERS:
        return smooth_turns(keep_two_dominant_speakers(turns))
    return smooth


def _assign_speaker_or_orphan(start: float, end: float, turns: list[dict]) -> tuple[str | None, bool]:
    prepared = _prepared_turns(turns)
    if not prepared:
        return None, False
    speaker = _speaker_for_interval(start, end, prepared)
    if speaker is not None:
        return speaker, False
    speaker = _nearest_speaker(start, end, prepared, _GROQ_NEAREST_TURN_S)
    if speaker is not None:
        return speaker, False
    speaker = _nearest_speaker(start, end, prepared, _GROQ_ORPHAN_MAX_GAP_S)
    if speaker is not None:
        return speaker, True
    moment = (start + end) / 2.0
    speaker = _dominant_speaker_near(moment, prepared)
    if speaker is not None:
        return speaker, True
    return prepared[0]["speaker"], True


def _dominant_speaker_near(moment: float, turns: list[dict]) -> str | None:
    if not turns:
        return None
    best_label: str | None = None
    best_key: tuple | None = None
    for turn in turns:
        if turn["start"] <= moment <= turn["end"]:
            return turn["speaker"]
        center = (turn["start"] + turn["end"]) / 2.0
        distance = abs(moment - center)
        duration = max(turn["end"] - turn["start"], 0.001)
        key = (distance, -duration, turn["start"], turn["speaker"])
        if best_key is None or key < best_key:
            best_key = key
            best_label = turn["speaker"]
    return best_label


def _labeled_groq_groups(groups: list[dict]) -> list[dict]:
    pieces: list[dict] = []
    for group in groups:
        text = " ".join(group["texts"]).strip()
        if not text:
            continue
        pieces.append(
            {
                "speaker": group["speaker"],
                "start": group["start"],
                "end": group["end"],
                "text": text,
            }
        )
    return pieces


def _label_words_groq(words: list[dict], turns: list[dict]) -> tuple[list[dict], int]:
    orphans = 0
    groups: list[dict] = []
    prepared = _prepared_turns(turns)
    for word in words:
        speaker = _speaker_for_word(word["start"], word["end"], prepared)
        orphan = False
        if speaker is None:
            speaker, orphan = _assign_speaker_or_orphan(word["start"], word["end"], prepared)
            if speaker is None:
                continue
            if orphan:
                orphans += 1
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
    return _labeled_groq_groups(groups), orphans


def _pieces_from_groq_segments(
    asr_segments: list[dict],
    turns: list[dict],
) -> tuple[list[dict], dict[str, int]]:
    prepared = _prepared_turns(turns)
    stats = {
        "groq_segments_in": 0,
        "groq_segments_out": 0,
        "groq_orphan_assigned": 0,
        "groq_word_groups": 0,
        "groq_words_returned": 0,
        "groq_speaker_split_segments": 0,
        "groq_rejected": 0,
    }
    if not prepared or not asr_segments:
        return [], stats
    ordered = sorted(
        asr_segments,
        key=lambda item: (_seconds(item.get("start")), _seconds(item.get("end"))),
    )
    pieces: list[dict] = []
    for segment in ordered:
        stats["groq_segments_in"] += 1
        text = str(segment.get("text", "")).strip()
        meta = segment.get("asr_meta")
        if meta is None:
            meta = {
                "avg_logprob": segment.get("avg_logprob"),
                "no_speech_prob": segment.get("no_speech_prob"),
            }
        meta_list = [meta] if isinstance(meta, dict) else None
        if text and _is_rejected_text(text, meta_list):
            stats["groq_rejected"] += 1
            continue
        raw_words = segment.get("words")
        if isinstance(raw_words, list) and raw_words:
            words = _groq_words_from_segment({"words": raw_words})
            if not words:
                words = _prepared_words(raw_words)
            if not words:
                pass
            else:
                stats["groq_words_returned"] += len(words)
                labeled, orphans = _label_words_groq(words, prepared)
                stats["groq_orphan_assigned"] += orphans
                stats["groq_word_groups"] += len(labeled)
                if len(labeled) > 1:
                    stats["groq_speaker_split_segments"] += 1
                pieces.extend(labeled)
                continue
        if not text:
            continue
        start = _seconds(segment.get("start"))
        end = _seconds(segment.get("end"))
        if end <= start:
            end = start + 0.001
        speaker, orphan = _assign_speaker_or_orphan(start, end, prepared)
        if speaker is None:
            continue
        if orphan:
            stats["groq_orphan_assigned"] += 1
        pieces.append(
            {
                "speaker": speaker,
                "start": start,
                "end": end,
                "text": text,
                "asr_meta": meta if isinstance(meta, dict) else None,
            }
        )
    stats["groq_segments_out"] = len(pieces)
    pieces.sort(key=lambda item: (item["start"], item["end"], item["speaker"]))
    return pieces, stats


def _count_groq_eligible_clips(clips: list[dict], asr_segments: list[dict]) -> int:
    eligible = 0
    for clip in clips:
        _, confident = _groq_text_for_window(
            asr_segments,
            float(clip["slice_start"]),
            float(clip["slice_end"]),
        )
        if confident:
            eligible += 1
    return eligible


def _groq_text_for_window(
    asr_segments: list[dict],
    window_start: float,
    window_end: float,
) -> tuple[str, bool]:
    if window_end <= window_start:
        return "", False
    selected: list[dict] = []
    for segment in asr_segments:
        start = _seconds(segment.get("start"))
        end = _seconds(segment.get("end"))
        if end <= start:
            continue
        inside_start = max(start, window_start)
        inside_end = min(end, window_end)
        inside = inside_end - inside_start
        if inside <= 0:
            continue
        duration = end - start
        margin_out = max(0.0, window_start - start) + max(0.0, end - window_end)
        if margin_out > _GROQ_CLIP_MARGIN_S:
            return "", False
        if inside / duration < _GROQ_CLIP_MIN_INSIDE_RATIO:
            return "", False
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        meta = segment.get("asr_meta")
        if meta is None:
            meta = {
                "avg_logprob": segment.get("avg_logprob"),
                "no_speech_prob": segment.get("no_speech_prob"),
            }
        meta_list = [meta] if isinstance(meta, dict) else None
        if _is_rejected_text(text, meta_list):
            return "", False
        selected.append({"start": start, "text": text})
    if not selected:
        return "", False
    selected.sort(key=lambda item: item["start"])
    joined = " ".join(item["text"] for item in selected).strip()
    if not joined:
        return "", False
    return joined, True


def _transcribe_groq_hybrid_clips(
    samples,
    clips: list[dict],
    asr_segments: list[dict],
    prompt: str | None = None,
) -> tuple[list[dict], float, float, float, int, int]:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    load_s = 0.0
    peak = _rss_mb()
    groq_hits = 0
    mlx_hits = 0
    mlx_active = False
    run_started = time.perf_counter()
    pieces: list[dict] = []
    total = len(samples)
    active_prompt = prompt if isinstance(prompt, str) and prompt.strip() else WHISPER_INITIAL_PROMPT
    try:
        for clip in clips:
            groq_text, confident = _groq_text_for_window(
                asr_segments,
                float(clip["slice_start"]),
                float(clip["slice_end"]),
            )
            if confident:
                text, score = groq_text, None
                groq_hits += 1
            else:
                if not mlx_active:
                    load_started = time.perf_counter()
                    ModelHolder.get_model(WHISPER_MODEL, mx.float16)
                    load_s = time.perf_counter() - load_started
                    peak = max(peak, _rss_mb())
                    mlx_active = True
                mlx_hits += 1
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
        run_s = time.perf_counter() - run_started
        return pieces, load_s, run_s, peak, groq_hits, mlx_hits
    finally:
        if mlx_active:
            ModelHolder.model = None
            ModelHolder.model_path = None
            mx.clear_cache()
            gc.collect()


def _piece_overlap(piece: dict, turn: dict) -> float:
    return _overlap(piece["start"], piece["end"], turn["start"], turn["end"])


_PATCH_TIME_OVERLAP_RATIO = 0.5
_PATCH_TOKEN_CONTAINMENT = 0.75


def _is_accepted_groq_piece(piece: dict) -> bool:
    if piece.get("force_mlx_patch"):
        return False
    return bool(str(piece.get("text", "")).strip())


def _shorter_overlap_ratio(
    start: float,
    end: float,
    other_start: float,
    other_end: float,
) -> float:
    overlap = _overlap(start, end, other_start, other_end)
    shorter = min(end - start, other_end - other_start)
    if overlap <= 0 or shorter <= 0:
        return 0.0
    return overlap / shorter


def _token_containment(left: str, right: str) -> float:
    first = _normalize_text(left).split()
    second = _normalize_text(right).split()
    if not first or not second:
        return 0.0
    short, long = (first, second) if len(first) <= len(second) else (second, first)
    pool = list(long)
    hits = 0
    for token in short:
        if token in pool:
            pool.remove(token)
            hits += 1
    return hits / len(short)


def _utterance_repeats(text: str, start: float, end: float, piece: dict) -> bool:
    other = str(piece.get("text", "")).strip()
    if not text.strip() or not other:
        return False
    other_start = float(piece.get("start", start))
    other_end = float(piece.get("end", end))
    if _overlap(start, end, other_start, other_end) <= 0:
        return False
    if _text_similarity(text, other) >= TURN_BLEED_SIMILARITY:
        return True
    ratio = _shorter_overlap_ratio(start, end, other_start, other_end)
    return (
        ratio >= _PATCH_TIME_OVERLAP_RATIO
        and _token_containment(text, other) >= _PATCH_TOKEN_CONTAINMENT
    )


def _prefer_repeat_piece(candidate: dict, current: dict) -> bool:
    candidate_len = len(_normalize_text(str(candidate.get("text", ""))))
    current_len = len(_normalize_text(str(current.get("text", ""))))
    if candidate_len != current_len:
        return candidate_len > current_len
    return not _keep_previous_copy(current, candidate)


def _collapse_overlapping_repeats(pieces: list[dict]) -> list[dict]:
    ordered = sorted(pieces, key=lambda item: (item["start"], item["end"], item["speaker"]))
    kept: list[dict] = []
    for piece in ordered:
        text = str(piece.get("text", ""))
        start = float(piece["start"])
        end = float(piece["end"])
        replaced = False
        for index, previous in enumerate(kept):
            if not _utterance_repeats(text, start, end, previous):
                continue
            if _prefer_repeat_piece(piece, previous):
                kept[index] = piece
            replaced = True
            break
        if not replaced:
            kept.append(piece)
    return kept


def _mlx_patch_turn_gaps(
    samples,
    turns: list[dict],
    pieces: list[dict],
    prompt: str,
) -> tuple[list[dict], int]:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    prepared = _prepared_turns(turns)
    if not prepared:
        return pieces, 0
    total = len(samples)
    patched = [dict(item) for item in pieces]
    patch_count = 0
    ModelHolder.get_model(WHISPER_MODEL, mx.float16)
    try:
        for turn in prepared:
            start = int(turn["start"] * AUDIO_SAMPLE_RATE)
            end = int(turn["end"] * AUDIO_SAMPLE_RATE)
            if start < 0:
                start = 0
            if end > total:
                end = total
            if end <= start or _is_low_energy(samples[start:end]):
                continue
            covering = [piece for piece in patched if _piece_overlap(piece, turn) > 0]
            needs_patch = not covering
            if not needs_patch:
                for piece in covering:
                    if piece.get("force_mlx_patch"):
                        needs_patch = True
                        break
                    meta = piece.get("asr_meta")
                    meta_list = [meta] if isinstance(meta, dict) else None
                    raw_text = str(piece.get("text", ""))
                    if _is_rejected_text(raw_text, meta_list):
                        needs_patch = True
                        break
                    if not raw_text.strip():
                        needs_patch = True
                        break
                    if _is_garbled_text(raw_text):
                        needs_patch = True
                        break
            if not needs_patch:
                continue
            text, score = _decode_slice(
                mlx_whisper,
                samples,
                total,
                turn["start"],
                turn["end"],
                prompt,
            )
            if not text:
                continue
            start_t = float(turn["start"])
            end_t = float(turn["end"])
            overlap_indexes = [
                index
                for index, piece in enumerate(patched)
                if _piece_overlap(piece, turn) > 0
            ]
            accepted = [
                patched[index]
                for index in overlap_indexes
                if _is_accepted_groq_piece(patched[index])
            ]
            if any(_utterance_repeats(text, start_t, end_t, piece) for piece in accepted):
                for index in reversed(overlap_indexes):
                    if not _is_accepted_groq_piece(patched[index]):
                        patched.pop(index)
                continue
            patch_count += 1
            remove = [
                index
                for index in overlap_indexes
                if (
                    not _is_accepted_groq_piece(patched[index])
                    or _utterance_repeats(text, start_t, end_t, patched[index])
                )
            ]
            written = {
                "speaker": turn["speaker"],
                "start": start_t,
                "end": end_t,
                "text": text,
                "score": score,
            }
            if remove:
                patched[remove[0]] = written
                for index in reversed(remove[1:]):
                    patched.pop(index)
            else:
                patched.append(written)
        patched = _collapse_overlapping_repeats(patched)
        for item in patched:
            item.pop("force_mlx_patch", None)
            item.pop("asr_meta", None)
        patched.sort(key=lambda item: (item["start"], item["end"], item["speaker"]))
        return patched, patch_count
    finally:
        ModelHolder.model = None
        ModelHolder.model_path = None
        mx.clear_cache()
        gc.collect()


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


_CREDITS_MARKERS = ("altyazı", "abone")
_CREDITS_COMPANIONS = ("teşekkür", "yorum", "izlediğiniz")


def _is_credits_hallucination(normalized: str) -> bool:
    has_marker = any(marker in normalized for marker in _CREDITS_MARKERS)
    if not has_marker:
        return False
    return any(companion in normalized for companion in _CREDITS_COMPANIONS)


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
    if _is_credits_hallucination(normalized):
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
