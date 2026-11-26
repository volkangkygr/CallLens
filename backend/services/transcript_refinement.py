import json
import re
import time

from core.config import settings
from core.pipeline_log import log_stage
from services.review_rules import speaker_count_allowed
from schemas.transcript import RefinedLine, RefinedTranscript
from workers.evaluation import EvaluationRejected, generate_json

ZERO_HALLUCINATION_RULE = (
    "Ham Groq metninde geçmeyen hiçbir cümle, selamlama veya yorum ekleme."
)
SENTENCE_INTEGRITY_RULE = (
    "Bir cümleyi asla kelimelerine ayırıp iki konuşmacı arasında bölme. "
    "Konuşmacı değişimi yalnızca tam cümle bitiminde veya soru-cevap geçişlerinde yapılabilir."
)
ROLE_ASSIGNMENT_RULES = (
    "Her satırın speaker alanı yalnızca Temsilci veya Müşteri 1, Müşteri 2 olabilir. "
    "SPEAKER_00/01 veya Pyannote etiketlerini çıktıya yazma; Pyannote yalnızca zaman rehberidir. "
    "Bağlamdan rol ata: kurum/banka adına arayan, karşılayan, kimlik doğrulayan, çözüm sunan, "
    "veda eden veya müşteri hizmetleri akışını yöneten konuşmacı Temsilcidir. "
    "Aranan kişi, hizmet alan, bilgi veren veya soru soran müşteri tarafı Müşteri 1 (gerekirse Müşteri 2) olur. "
    'Örnek: "Halk Bankası Genel Müdürlükten arıyorum" → Temsilci.'
)
REPRESENTATIVE_LABEL = "Temsilci"
_CUSTOMER_LABEL = re.compile(r"^Müşteri \d+$")

_WORD = re.compile(r"\w+", flags=re.UNICODE)
_WORD_GROWTH = 1.35
_WORD_GROWTH_SLACK = 8


def prepare_groq_segments(raw: list[dict]) -> list[dict]:
    prepared: list[dict] = []
    used: set[int] = set()
    for index, segment in enumerate(raw):
        if not isinstance(segment, dict):
            continue
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(segment.get("start"))
        end = _seconds(segment.get("end"))
        if end <= start:
            end = start + 0.001
        gid = segment.get("id", index)
        if isinstance(gid, bool) or not isinstance(gid, int) or gid in used:
            gid = index
            while gid in used:
                gid += 1
        used.add(gid)
        prepared.append(
            {
                "id": gid,
                "start": round(start, 3),
                "end": round(end, 3),
                "text": text,
            }
        )
    return prepared


def prepare_diarization_turns(turns: list[dict]) -> list[dict]:
    prepared: list[dict] = []
    for turn in turns:
        if not isinstance(turn, dict):
            continue
        speaker = str(turn.get("speaker", "")).strip()
        if not speaker:
            continue
        start = _seconds(turn.get("start"))
        end = _seconds(turn.get("end"))
        if end <= start:
            continue
        prepared.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                "speaker": speaker,
            }
        )
    prepared.sort(key=lambda item: (item["start"], item["end"], item["speaker"]))
    return prepared


def build_refinement_prompt(groq: list[dict], turns: list[dict]) -> str:
    return "\n".join(
        [
            "Türkçe müşteri hizmetleri çağrısı.",
            ROLE_ASSIGNMENT_RULES,
            "",
            ZERO_HALLUCINATION_RULE,
            "Sadece hece yutulan veya bozulan Türkçe kelimeleri bağlama göre onar, noktalama ekle "
            "ve aynı segment içinde birleşmiş soru-cevapları bağlam ve Pyannote konuşma aralıklarına göre "
            "ayrı satırlara böl.",
            SENTENCE_INTEGRITY_RULE,
            "Tüm Groq segment id değerleri eksiksiz kapsanmalı. Hiçbir id atlanamaz.",
            "Kaynakta olmayan selamlama, kapanış veya yorum ekleme.",
            "Zaman damgaları ilgili Groq segmentinin start ve end değerlerinin içinde kalsın.",
            "Bir id birden çok satıra bölünürse her satırın groq_ids listesinde o id bulunsun.",
            "",
            "GROQ_SEGMENTS_JSON:",
            json.dumps(groq, ensure_ascii=False),
            "",
            "PYANNOTE_TURNS_JSON:",
            json.dumps(turns, ensure_ascii=False),
        ]
    )


def stored_segments_from_refinement(
    refined: RefinedTranscript,
    groq: list[dict],
    turns: list[dict],
) -> list[dict] | None:
    by_id = {item["id"]: item for item in groq}
    if not by_id or not refined.lines:
        return None
    covered: set[int] = set()
    rows: list[tuple[int, dict]] = []
    for index, line in enumerate(refined.lines):
        ids = _line_ids(line, by_id)
        if not ids:
            return None
        speaker = line.speaker.strip()
        text = line.text.strip()
        if not _refinement_speaker_label(speaker) or not text:
            return None
        covered.update(ids)
        start, end = _line_times(line, ids, by_id)
        rows.append(
            (
                index,
                {
                    "speakerLabel": speaker,
                    "startTime": start,
                    "endTime": end,
                    "text": text,
                },
            )
        )
    if covered != set(by_id):
        return None
    if not _within_source_words(refined.lines, groq):
        return None
    if not _refinement_role_map_ok({row["speakerLabel"] for _index, row in rows}):
        return None
    rows.sort(key=lambda item: (item[1]["startTime"], item[1]["endTime"], item[0]))
    segments: list[dict] = []
    for order, (_index, row) in enumerate(rows, start=1):
        segments.append(
            {
                "segmentId": f"SEG-{order:03d}",
                "order": order,
                "speakerLabel": row["speakerLabel"],
                "startTime": row["startTime"],
                "endTime": row["endTime"],
                "text": row["text"],
            }
        )
    return segments


def refine_transcript(
    call_id: str,
    asr_segments: list[dict],
    turns: list[dict],
) -> list[dict] | None:
    if not settings.enable_llm_transcript_refinement:
        return None
    groq = prepare_groq_segments(asr_segments)
    diarization = prepare_diarization_turns(turns)
    if not groq or not diarization or not settings.gemini_api_key.strip():
        _log_refinement(call_id, 0, failed=True)
        return None
    prompt = build_refinement_prompt(groq, diarization)
    model = settings.gemini_model.strip() or "gemini-3.5-flash"
    started = time.perf_counter()
    log_stage(call_id, "transcript_refinement", event="start")
    try:
        parsed = generate_json(
            prompt,
            RefinedTranscript,
            settings.gemini_api_key.strip(),
            model,
            call_id=call_id,
            disable_thinking=True,
            budget_seconds=settings.transcript_refinement_budget_seconds,
            budget_error_category="refinement_timeout",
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
    segments = stored_segments_from_refinement(ref, groq, diarization)
    _log_refinement(call_id, _elapsed_ms(started), failed=segments is None)
    return segments


def _refinement_speaker_label(label: str) -> bool:
    cleaned = label.strip()
    if cleaned == REPRESENTATIVE_LABEL:
        return True
    return bool(_CUSTOMER_LABEL.match(cleaned))


def _refinement_role_map_ok(labels: set[str]) -> bool:
    if not speaker_count_allowed(len(labels)):
        return False
    rep = sum(1 for label in labels if label == REPRESENTATIVE_LABEL)
    customer = sum(1 for label in labels if _CUSTOMER_LABEL.match(label))
    return rep == 1 and customer == len(labels) - 1 and customer >= 1


def _line_ids(line: RefinedLine, by_id: dict[int, dict]) -> list[int] | None:
    if not line.groq_ids:
        return None
    ids: list[int] = []
    for gid in line.groq_ids:
        if isinstance(gid, bool) or not isinstance(gid, int) or gid not in by_id:
            return None
        if gid not in ids:
            ids.append(gid)
    return ids or None


def _line_times(line: RefinedLine, ids: list[int], by_id: dict[int, dict]) -> tuple[float, float]:
    span_start = min(by_id[gid]["start"] for gid in ids)
    span_end = max(by_id[gid]["end"] for gid in ids)
    if span_end <= span_start:
        span_end = span_start + 0.001
    start = float(line.start)
    end = float(line.end)
    inside = span_start - 0.05 <= start < end <= span_end + 0.05
    if not inside:
        start, end = span_start, span_end
    start = min(max(start, span_start), span_end)
    end = min(max(end, start + 0.001), max(span_end, start + 0.001))
    return round(start, 3), round(end, 3)


def _within_source_words(lines: list[RefinedLine], groq: list[dict]) -> bool:
    source = sum(len(_WORD.findall(item["text"])) for item in groq)
    written = sum(len(_WORD.findall(line.text)) for line in lines)
    return written <= int(source * _WORD_GROWTH) + _WORD_GROWTH_SLACK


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
