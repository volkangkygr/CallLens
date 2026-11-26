import json
import re
import time

from core.config import TRANSCRIPT_REFINEMENT_MODELS, settings
from core.pipeline_log import log_stage
from schemas.transcript import RefinedLine, RefinedTranscript
from workers.evaluation import EvaluationRejected, generate_json

ZERO_HALLUCINATION_RULE = (
    "Kaynakta geçmeyen cümle, selamlama veya yorum ekleme."
)
PHONETIC_REPAIR_RULE = (
    "Yerel ağız, hızlı konuşma veya kötü telefon hattı kaynaklı fonetik ASR hatalarını "
    "konuşmanın anlamını değiştirmeden doğal Türkçeye düzelt. Noktalama ekle."
)
TRUNCATION_RULE = (
    "Kesik veya yarım kelimeyi yalnızca bağlam tek bir tamamlamayı gösteriyorsa tamamla. "
    "Belirsizse olduğu gibi bırak."
)
PROFANITY_RULE = (
    "Küfür, hakaret ve argo ifadeleri sansürleme veya yumuşatma."
)
NAME_RULE = (
    "Kişi, kurum ve e-posta gibi özel isimleri tahminle değiştirme. "
    "Belirsizse kaynak hâli kalsın."
)
SPEAKER_TIME_RULE = (
    "Konuşmacı etiketini ve zaman damgasını değiştirme. Her kaynak id için tek satır döndür."
)

_WORD = re.compile(r"\w+", flags=re.UNICODE)
_WORD_GROWTH = 1.35
_WORD_GROWTH_SLACK = 8


def prepare_source_segments(segments: list[dict]) -> list[dict]:
    prepared: list[dict] = []
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            continue
        text = str(segment.get("text", "")).strip()
        speaker = str(segment.get("speakerLabel", "")).strip()
        if not text or not speaker:
            continue
        start = _seconds(segment.get("startTime"))
        end = _seconds(segment.get("endTime"))
        if end <= start:
            end = start + 0.001
        prepared.append(
            {
                "id": index,
                "speakerLabel": speaker,
                "startTime": round(start, 3),
                "endTime": round(end, 3),
                "text": text,
            }
        )
    return prepared


def build_refinement_prompt(segments: list[dict]) -> str:
    payload = [
        {
            "id": item["id"],
            "speakerLabel": item["speakerLabel"],
            "startTime": item["startTime"],
            "endTime": item["endTime"],
            "text": item["text"],
        }
        for item in segments
    ]
    return "\n".join(
        [
            "Türkçe müşteri hizmetleri çağrısı.",
            PHONETIC_REPAIR_RULE,
            TRUNCATION_RULE,
            ZERO_HALLUCINATION_RULE,
            PROFANITY_RULE,
            NAME_RULE,
            SPEAKER_TIME_RULE,
            "Yalnızca id ve düzeltilmiş text döndür.",
            "",
            "SEGMENTS_JSON:",
            json.dumps(payload, ensure_ascii=False),
        ]
    )


def stored_segments_from_refinement(
    refined: RefinedTranscript,
    source: list[dict],
) -> list[dict] | None:
    by_id = {item["id"]: item for item in source}
    if not by_id or not refined.lines:
        return None
    covered: set[int] = set()
    texts: dict[int, str] = {}
    for line in refined.lines:
        gid = line.id
        if isinstance(gid, bool) or not isinstance(gid, int) or gid not in by_id or gid in covered:
            return None
        text = line.text.strip()
        if not text:
            return None
        covered.add(gid)
        texts[gid] = text
    if covered != set(by_id):
        return None
    lines = [RefinedLine(id=gid, text=texts[gid]) for gid in by_id]
    if not _within_source_words(lines, source):
        return None
    segments: list[dict] = []
    for order, item in enumerate(source, start=1):
        segments.append(
            {
                "segmentId": f"SEG-{order:03d}",
                "order": order,
                "speakerLabel": item["speakerLabel"],
                "startTime": item["startTime"],
                "endTime": item["endTime"],
                "text": texts[item["id"]],
            }
        )
    return segments


def refine_transcript(call_id: str, segments: list[dict]) -> list[dict] | None:
    if not settings.enable_llm_transcript_refinement:
        return None
    source = prepare_source_segments(segments)
    if len(source) < 2 or not settings.gemini_api_key.strip():
        _log_refinement(call_id, 0, failed=True)
        return None
    prompt = build_refinement_prompt(source)
    primary, *fallbacks = TRANSCRIPT_REFINEMENT_MODELS
    started = time.perf_counter()
    log_stage(call_id, "transcript_refinement", event="start")
    try:
        parsed = generate_json(
            prompt,
            RefinedTranscript,
            settings.gemini_api_key.strip(),
            primary,
            call_id=call_id,
            disable_thinking=True,
            fallback_models=tuple(fallbacks),
            budget_seconds=settings.transcript_refinement_budget_seconds,
            budget_error_category="refinement_timeout",
            timeout_seconds=settings.transcript_refinement_timeout_seconds,
            retry_attempts=1,
        )
    except EvaluationRejected as error:
        category = (
            "refinement_timeout"
            if error.category == "refinement_timeout"
            else "refinement_failed"
        )
        _log_refinement(
            call_id,
            _elapsed_ms(started),
            failed=True,
            error_category=category,
        )
        return None
    except Exception:
        _log_refinement(call_id, _elapsed_ms(started), failed=True)
        return None
    ref = parsed.value
    if not isinstance(ref, RefinedTranscript):
        _log_refinement(call_id, _elapsed_ms(started), failed=True)
        return None
    stored = stored_segments_from_refinement(ref, source)
    _log_refinement(call_id, _elapsed_ms(started), failed=stored is None)
    return stored


def _within_source_words(lines: list[RefinedLine], source: list[dict]) -> bool:
    original = sum(len(_WORD.findall(item["text"])) for item in source)
    written = sum(len(_WORD.findall(line.text)) for line in lines)
    return written <= int(original * _WORD_GROWTH) + _WORD_GROWTH_SLACK


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _log_refinement(
    call_id: str,
    duration_ms: int,
    *,
    failed: bool,
    error_category: str | None = None,
) -> None:
    if failed and error_category is None:
        error_category = "refinement_failed"
    log_stage(
        call_id,
        "transcript_refinement",
        event="end",
        duration_ms=duration_ms,
        error_category=error_category,
    )
