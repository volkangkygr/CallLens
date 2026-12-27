import logging
import re
import time
from typing import NamedTuple

logger = logging.getLogger("uvicorn.error")

from pydantic import Field, ValidationError

from schemas.evaluation import (
    ModelEvaluation,
    PreparedEvaluation,
    PreparedItem,
    PreparedTranscriptCorrection,
    QuestionResult,
    TranscriptCorrectionsOutput,
)
from core.config import GEMINI_MODEL_FALLBACKS, GEMINI_THINKING_LEVEL, settings
from core.pipeline_log import log_gemini_attempt, log_stage
from services.address_conflict import apply_address_conflicts
from services.review_rules import speaker_count_allowed, valid_role_map
from services.scoring import (
    KnockoutItem,
    ScoredItem,
    current_score,
    evaluation_status,
    knockout_failed,
    original_score,
)

_COMPACT_QUESTION_COUNT = 6
_MAX_TRANSCRIPT_CORRECTIONS = 15
_MAX_TRANSCRIPT_CORRECTION_REASON = 120
_MAX_TRANSCRIPT_CORRECTED_LEN = 80
_DEFAULT_TIMEOUT_SECONDS = 120
_RETRY_ATTEMPTS = 3
_RETRY_INITIAL_DELAY_SECONDS = 0.5
_RETRY_MAX_DELAY_SECONDS = 2.0
_RETRY_STATUS_CODES = (408, 500, 502, 503, 504)
_HALLUCINATION_MARKERS = (
    "altyazı",
    "izlediğiniz için teşekkür",
    "abone ol",
    "beğenmeyi unutmayın",
    "translated by",
    "subtitles by",
    "amara.org",
)
_DETAIL_SAFE = re.compile(r"[^0-9A-Za-z_.:|+-]+")
_API_KEY_SHAPE = re.compile(r"AIza[0-9A-Za-z\-_]{8,}")


class _CompactQuestionResult(QuestionResult):
    explanation: str = Field(
        description="Tek Türkçe cümle, en fazla 8 kelime, kanıta dayalı, alıntıyı tekrar etmez"
    )


class _CompactModelEvaluation(ModelEvaluation):
    items: list[_CompactQuestionResult]


class EvaluationRejected(Exception):
    def __init__(
        self,
        category: str,
        error_type: str | None = None,
        error_detail: str | None = None,
    ) -> None:
        self.category = category
        self.error_type = error_type
        self.error_detail = error_detail
        super().__init__(category)


class Assessment(NamedTuple):
    kind: str
    evaluation: PreparedEvaluation | None


class EvaluationResult(NamedTuple):
    output: ModelEvaluation
    model: str
    evaluation_fallback_used: bool = False


class GeminiJsonResult(NamedTuple):
    value: object
    model: str


def _budget_expired(budget_started: float | None, budget_seconds: int | None) -> bool:
    if budget_started is None or budget_seconds is None or budget_seconds <= 0:
        return False
    return (time.perf_counter() - budget_started) >= float(budget_seconds)


def _ensure_gemini_budget(
    budget_started: float | None,
    budget_seconds: int | None,
    *,
    budget_error_category: str,
) -> None:
    if _budget_expired(budget_started, budget_seconds):
        raise EvaluationRejected(budget_error_category, "GeminiBudget", "timeout")


def build_prompt(
    segments: list[dict],
    questions: list[dict],
    confirmed_roles: dict[str, str] | None = None,
    corrective: bool = False,
) -> str:
    word_limit = 8 if len(questions) >= _COMPACT_QUESTION_COUNT else 15
    lines = ["Yalnızca aşağıdaki Türkçe çağrı dökümünü kullan."]
    if confirmed_roles:
        lines.append("Konuşmacı rolleri onaylanmıştır. Bu rolleri değiştirme.")
        lines.append("Değerlendirmeyi yalnızca aşağıdaki rollere göre yap.")
    else:
        lines.append("Her konuşmacı etiketine Customer veya Representative yaz.")
        lines.append(
            "Tam bir temsilci ve en az bir müşteri gerekir. Fazla konuşmacı Customer olur. "
            "Temsilci yoksa veya birden fazla temsilci varsa ilgili etikete Unresolved yaz."
        )
    lines.extend(
        [
            "Her soruyu temsilcinin davranışına göre Yes, No veya Unresolved yanıtla.",
            (
                "Yalnızca Representative etiketli segmentlerdeki davranışları puanla; "
                "Customer segmentlerindeki küfür, hakaret, öfke veya kaba ifadeleri "
                "asla temsilcinin aleyhine (No) sayma."
            ),
            (
                "Temsilcinin hemen fark edip düzelttiği veya özür dilediği basit dil sürçmelerini "
                "(yanlış kelime/ürün adı vb.) tek başına saygısızlık veya profesyonellik dışı sayma."
            ),
            (
                'Bir kriter "müşteriyi adıyla selamlama/hitap" istiyorsa, temsilcinin kendi adını '
                "söylemesi kanıt sayılmaz; müşterinin adının öğrenildikten sonra kullanıldığı segmenti "
                "veya yokluğunu esas al."
            ),
            (
                "explanation tek Türkçe cümle olsun, "
                f"en fazla {word_limit} kelime içersin, kanıta dayansın ve alıntıyı tekrar etmesin; "
                "alıntıda geçmeyen bilgiyi yazma (ör. müşteri numarası yerine kimlik numarası)."
            ),
            "reviewReason Türkçe olsun.",
            "evidence.quote, ilgili segment metninin birebir alt dizisi olsun.",
            (
                "Kriterdeki eylem ile seçtiğin evidence.quote birebir örtüşsün; sorunun kendisini değil, "
                "temsilcinin kriteri karşılayan veya ihlal eden somut ifadesini alıntıla."
            ),
            "Yes yanıtında en az bir gerçek segmentId zorunludur; geçerli kanıt olmadan Yes verme.",
            (
                "Yokluk kaynaklı No (yapmadı, sormadı, sunmadı) için görüşmenin ilgili kısmındaki "
                "(açılış, kapanış veya işlem anı) en yakın gerçek segmentId kullanılsın; "
                "uygun segment yoksa Unresolved ver, segment uydurma."
            ),
            "Dayanak yoksa Unresolved ver ve evidence boş bırak.",
            "Sayısal puan üretme.",
            "sentiment değerini positive, neutral, negative veya angry olarak yaz.",
            "escalationRisk hakaret, iptal tehdidi veya aşırı öfke varsa true, yoksa false olsun.",
            "Transkript ASR çıktısıdır; özel isim ve telaffuzlarda yazım kayması olabilir.",
            "Yalnızca yazım tutarsızlığından saygısızlık veya yanlış hitap çıkarma.",
            "Ton ve telaffuz için açık kanıt yoksa emin değilsen Unresolved ver.",
            "evidence.quote ve değerlendirme kanıtı ham segment metninden alınsın.",
            "segmentId yalnızca yukarıdaki segment kimliklerinden biri olsun.",
        ]
    )
    if len(questions) >= _COMPACT_QUESTION_COUNT:
        lines.append("Çok sorulu çağrı: her açıklama kısa kalsın.")
    if confirmed_roles:
        lines.append("")
        lines.append("Onaylı roller:")
        for label in sorted(confirmed_roles):
            lines.append(f"{label}|{confirmed_roles[label]}")
    lines.append("")
    lines.append("Segmentler:")
    for segment in collapse_repeated_hallucinations(segments):
        lines.append(
            f"{segment['segmentId']}|{segment['speakerLabel']}|{segment['text']}"
        )
    lines.append("")
    lines.append("Sorular:")
    for question in questions:
        lines.append(f"{question['questionId']}|{question['text']}")
    if corrective:
        lines.append("")
        lines.append("Düzeltme:")
        lines.append(
            "Konuşmacı rolleri katı olsun: tam bir Representative ve en az bir Customer. "
            "Fazla konuşmacı Customer olur."
        )
        if confirmed_roles:
            lines.append("Onaylı rol varsa onu değiştirme.")
        lines.append(
            "evidence.segmentId yalnızca yukarıdaki segment kimliklerinden biri olsun."
        )
        lines.append("evidence.quote ilgili segment metninin birebir alt dizisi olsun.")
    return "\n".join(lines)


def build_transcript_corrections_prompt(segments: list[dict]) -> str:
    lines = [
        "Görev: Türkçe müşteri hizmetleri ASR transkriptinde yalnızca bariz konuşma tanıma hatalarını transcriptCorrections listesine yaz.",
        "Neleri düzelt: Fonetik kaymalar (yanlış duyulan kelimeler), marka/kurum/kişi adı ve e-posta hataları, teknik terim veya referans kodu hataları, bağlamla açıkça çelişen olumlu/olumsuz (polarite) kaymaları.",
        "Neleri düzeltme: Doğru Türkçe kelimeleri, günlük konuşma dilini, iyelik/çekim eklerini, küfür/argoyu, gramer veya noktalama eksiklerini değiştirme. Emin değilsen düzeltme ekleme.",
        "original ilgili segment metninin birebir alt dizisi olmalı.",
        "segmentId aşağıdaki kimliklerden biri olmalı.",
        "Tüm segmentleri tara; yukarıdaki kriterlere uyan bariz hatalarda giriş ekle.",
        "En fazla 15 giriş döndür; gerçekten bariz hata yoksa boş dizi döndür.",
        "Örnek: SEG-012|faizsiz iyade|faizsiz iade|Finansal iade bağlamı",
        "",
        "Segmentler:",
    ]
    for segment in collapse_repeated_hallucinations(segments):
        lines.append(f"{segment['segmentId']}|{segment['text']}")
    return "\n".join(lines)


def request_transcript_corrections(
    segments: list[dict],
    api_key: str,
    model: str,
    call_id: str | None = None,
) -> tuple[PreparedTranscriptCorrection, ...]:
    prompt = build_transcript_corrections_prompt(segments)
    started = time.perf_counter()
    try:
        result = generate_json(
            prompt,
            TranscriptCorrectionsOutput,
            api_key,
            model,
            call_id=call_id,
            disable_thinking=True,
            budget_seconds=None,
            timeout_seconds=settings.evaluation_gemini_timeout_seconds,
            retry_attempts=2,
            budget_error_category="evaluation_failed",
        )
        if not isinstance(result.value, TranscriptCorrectionsOutput):
            payload = TranscriptCorrectionsOutput.model_validate(result.value)
        else:
            payload = result.value
        wrapper = ModelEvaluation(
            speakerRoles=[],
            items=[],
            transcriptCorrections=payload.transcriptCorrections,
        )
        corrections = sanitize_transcript_corrections(wrapper, segments)
        if call_id:
            log_stage(
                call_id,
                "transcript_corrections",
                event="end",
                duration_ms=_duration_ms_since(started),
                confirmed_role_map="present" if corrections else "absent",
            )
        return corrections
    except Exception:
        if call_id:
            log_stage(
                call_id,
                "transcript_corrections",
                event="end",
                duration_ms=_duration_ms_since(started),
                error_category="transcript_corrections_failed",
            )
        return ()


def request_model_evaluation(
    segments: list[dict],
    questions: list[dict],
    api_key: str,
    model: str,
    confirmed_roles: dict[str, str] | None = None,
    corrective: bool = False,
    call_id: str | None = None,
) -> EvaluationResult:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=_timeout_ms(settings.evaluation_gemini_timeout_seconds),
            retry_options=types.HttpRetryOptions(
                attempts=1,
                initial_delay=_RETRY_INITIAL_DELAY_SECONDS,
                max_delay=_RETRY_MAX_DELAY_SECONDS,
                exp_base=2,
                jitter=0,
                http_status_codes=list(_RETRY_STATUS_CODES),
            ),
        ),
    )
    prompt = build_prompt(segments, questions, confirmed_roles, corrective)
    schema = _response_model(len(questions))
    budget_started = time.perf_counter()
    budget_seconds = settings.evaluation_gemini_budget_seconds
    try:
        output = _complete_model_evaluation(
            client,
            model,
            prompt,
            schema,
            call_id=call_id,
            attempt=1,
            budget_started=budget_started,
            budget_seconds=budget_seconds,
            budget_error_category="evaluation_failed",
        )
        return EvaluationResult(output, model)
    except EvaluationRejected:
        raise
    except Exception as error:
        return _try_fallback_models(
            client,
            model,
            prompt,
            schema,
            error,
            call_id=call_id,
            attempt=2,
            budget_started=budget_started,
            budget_seconds=budget_seconds,
            budget_error_category="evaluation_failed",
        )


def _complete_model_evaluation(
    client,
    model: str,
    prompt: str,
    schema,
    *,
    call_id: str | None = None,
    attempt: int = 1,
    budget_started: float | None = None,
    budget_seconds: int | None = None,
    budget_error_category: str = "evaluation_failed",
) -> ModelEvaluation:
    started = time.perf_counter()
    outcome = "reject"
    api_status: str | None = None
    api_message: str | None = None
    try:
        _ensure_gemini_budget(
            budget_started,
            budget_seconds,
            budget_error_category=budget_error_category,
        )
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=_generation_config(model, schema),
            )
        except Exception as error:
            outcome = _gemini_outcome(error)
            api_status, api_message = _gemini_http_log_fields(error)
            raise error
        try:
            parsed = coerce_model_evaluation(
                getattr(response, "parsed", None),
                getattr(response, "text", None),
            )
            outcome = "ok"
            return parsed
        except EvaluationRejected:
            outcome = "reject"
            raise
        except Exception as error:
            outcome = "reject"
            raise _rejected(error) from None
    finally:
        if call_id:
            if outcome == "http_404":
                _warn_dead_gemini_model(call_id, model)
            log_gemini_attempt(
                call_id,
                model=model,
                attempt=attempt,
                duration_ms=_duration_ms_since(started),
                outcome=outcome,
                api_status=api_status,
                api_message=api_message,
            )


def _duration_ms_since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _gemini_outcome(error: BaseException) -> str:
    if _is_timeout(error):
        return "timeout"
    code = getattr(error, "code", None)
    if isinstance(code, int) and not isinstance(code, bool) and 100 <= code <= 599:
        return f"http_{code}"
    return "reject"


def _warn_dead_gemini_model(call_id: str | None, model: str) -> None:
    if not call_id or not model.strip():
        return
    token = re.sub(r"[^0-9A-Za-z_.-]+", "_", model.strip())
    token = re.sub(r"_+", "_", token).strip("_") or "unknown"
    logger.warning("callId=%s stage=gemini event=dead_model model=%s", call_id, token[:80])


def _gemini_http_log_fields(error: BaseException) -> tuple[str | None, str | None]:
    code = getattr(error, "code", None)
    if not isinstance(code, int) or isinstance(code, bool) or not 400 <= code <= 599:
        return None, None
    status = getattr(error, "status", None)
    status_token = _status_token(status) if isinstance(status, str) else None
    raw = getattr(error, "message", None)
    if not isinstance(raw, str) or not raw.strip():
        raw = str(error)
    message = _log_token(raw)
    if not message:
        return status_token, None
    if len(message) > 200:
        message = message[:200]
    return status_token, message


def _thinking_config(model: str, *, disable_thinking: bool = False):
    from google.genai import types

    if disable_thinking and "flash-lite" in model:
        return None
    if model.startswith("gemini-2.5"):
        return types.ThinkingConfig(thinking_budget=0)
    if disable_thinking:
        return types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.MINIMAL,
        )
    return types.ThinkingConfig(
        thinking_level=types.ThinkingLevel[GEMINI_THINKING_LEVEL],
    )


def _generation_config(model: str, schema, *, disable_thinking: bool = False):
    from google.genai import types

    thinking = _thinking_config(model, disable_thinking=disable_thinking)
    fields: dict = {
        "temperature": 0,
        "response_mime_type": "application/json",
        "response_schema": schema,
    }
    if thinking is not None:
        fields["thinking_config"] = thinking
    return types.GenerateContentConfig(**fields)


def generate_json(
    prompt: str,
    schema: type,
    api_key: str,
    model: str,
    call_id: str | None = None,
    *,
    disable_thinking: bool = False,
    fallback_models: tuple[str, ...] | None = None,
    budget_seconds: int | None = None,
    budget_error_category: str = "evaluation_failed",
    timeout_seconds: int | None = None,
    retry_attempts: int | None = None,
) -> GeminiJsonResult:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=_timeout_ms(timeout_seconds),
            retry_options=types.HttpRetryOptions(
                attempts=_retry_attempts(retry_attempts),
                initial_delay=_RETRY_INITIAL_DELAY_SECONDS,
                max_delay=_RETRY_MAX_DELAY_SECONDS,
                exp_base=2,
                jitter=0,
                http_status_codes=list(_RETRY_STATUS_CODES),
            ),
        ),
    )
    budget_started = time.perf_counter()
    try:
        value = _complete_schema(
            client,
            model,
            prompt,
            schema,
            call_id=call_id,
            attempt=1,
            disable_thinking=disable_thinking,
            budget_started=budget_started,
            budget_seconds=budget_seconds,
            budget_error_category=budget_error_category,
        )
        return GeminiJsonResult(value, model)
    except EvaluationRejected:
        raise
    except Exception as error:
        value, used_model = _try_fallback_schema(
            client,
            model,
            prompt,
            schema,
            error,
            call_id=call_id,
            attempt=2,
            disable_thinking=disable_thinking,
            fallback_models=fallback_models,
            budget_started=budget_started,
            budget_seconds=budget_seconds,
            budget_error_category=budget_error_category,
        )
        return GeminiJsonResult(value, used_model)


def _complete_schema(
    client,
    model: str,
    prompt: str,
    schema,
    *,
    call_id: str | None = None,
    attempt: int = 1,
    disable_thinking: bool = False,
    budget_started: float | None = None,
    budget_seconds: int | None = None,
    budget_error_category: str = "evaluation_failed",
):
    started = time.perf_counter()
    outcome = "reject"
    api_status: str | None = None
    api_message: str | None = None
    try:
        _ensure_gemini_budget(
            budget_started,
            budget_seconds,
            budget_error_category=budget_error_category,
        )
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=_generation_config(
                    model,
                    schema,
                    disable_thinking=disable_thinking,
                ),
            )
        except Exception as error:
            outcome = _gemini_outcome(error)
            api_status, api_message = _gemini_http_log_fields(error)
            raise error
        parsed = getattr(response, "parsed", None)
        text = getattr(response, "text", None)
        try:
            if isinstance(parsed, schema):
                outcome = "ok"
                return parsed
            if isinstance(parsed, dict):
                outcome = "ok"
                return schema.model_validate(parsed)
            if isinstance(text, str) and text.strip():
                outcome = "ok"
                return schema.model_validate_json(text)
        except ValidationError as error:
            outcome = "reject"
            raise _rejected(error) from None
        outcome = "reject"
        raise EvaluationRejected("evaluation_failed", "ModelOutput", "schema_missing")
    finally:
        if call_id:
            if outcome == "http_404":
                _warn_dead_gemini_model(call_id, model)
            log_gemini_attempt(
                call_id,
                model=model,
                attempt=attempt,
                duration_ms=_duration_ms_since(started),
                outcome=outcome,
                api_status=api_status,
                api_message=api_message,
            )


def _try_fallback_schema(
    client,
    model: str,
    prompt: str,
    schema,
    error: Exception,
    *,
    call_id: str | None = None,
    attempt: int = 2,
    disable_thinking: bool = False,
    fallback_models: tuple[str, ...] | None = None,
    budget_started: float | None = None,
    budget_seconds: int | None = None,
    budget_error_category: str = "evaluation_failed",
) -> tuple[object, str]:
    if not _should_switch_model(error):
        raise _rejected(error) from None
    last_error: Exception = error
    next_attempt = attempt
    chain = fallback_models if fallback_models is not None else _fallback_models(model)
    for candidate in chain:
        _ensure_gemini_budget(
            budget_started,
            budget_seconds,
            budget_error_category=budget_error_category,
        )
        try:
            value = _complete_schema(
                client,
                candidate,
                prompt,
                schema,
                call_id=call_id,
                attempt=next_attempt,
                disable_thinking=disable_thinking,
                budget_started=budget_started,
                budget_seconds=budget_seconds,
                budget_error_category=budget_error_category,
            )
            return value, candidate
        except EvaluationRejected:
            raise
        except Exception as fallback_error:
            last_error = fallback_error
            if not _should_switch_model(fallback_error):
                raise _rejected(fallback_error) from None
        next_attempt += 1
    raise _rejected(last_error) from None


def _try_fallback_models(
    client,
    model: str,
    prompt: str,
    schema,
    error: Exception,
    *,
    call_id: str | None = None,
    attempt: int = 2,
    budget_started: float | None = None,
    budget_seconds: int | None = None,
    budget_error_category: str = "evaluation_failed",
) -> EvaluationResult:
    if not _should_switch_model(error):
        raise _rejected(error) from None
    last_error: Exception = error
    next_attempt = attempt
    for candidate in _fallback_models(model):
        _ensure_gemini_budget(
            budget_started,
            budget_seconds,
            budget_error_category=budget_error_category,
        )
        try:
            output = _complete_model_evaluation(
                client,
                candidate,
                prompt,
                schema,
                call_id=call_id,
                attempt=next_attempt,
                budget_started=budget_started,
                budget_seconds=budget_seconds,
                budget_error_category=budget_error_category,
            )
            return EvaluationResult(output, candidate)
        except EvaluationRejected:
            raise
        except Exception as fallback_error:
            last_error = fallback_error
            if not _should_switch_model(fallback_error):
                raise _rejected(fallback_error) from None
        next_attempt += 1
    if _gemini_chain_exhausted_for_groq(last_error):
        return _try_groq_evaluation_ring(
            prompt,
            schema,
            last_error,
            call_id=call_id,
            budget_started=budget_started,
            budget_seconds=budget_seconds,
        )
    raise _rejected(last_error) from None


def _gemini_chain_exhausted_for_groq(error: BaseException) -> bool:
    return (
        _is_resource_exhausted(error)
        or _is_not_found(error)
        or _is_server_error(error)
    )


def _try_groq_evaluation_ring(
    prompt: str,
    schema,
    last_error: BaseException,
    *,
    call_id: str | None = None,
    budget_started: float | None = None,
    budget_seconds: int | None = None,
) -> EvaluationResult:
    api_key = settings.groq_api_key.strip()
    model = settings.groq_chat_model.strip()
    if not api_key or not model:
        raise _rejected(last_error) from None
    _ensure_gemini_budget(
        budget_started,
        budget_seconds,
        budget_error_category="evaluation_failed",
    )
    from workers.groq_evaluation import groq_model_listed, request_groq_model_evaluation

    if not groq_model_listed(api_key, model):
        raise EvaluationRejected("evaluation_failed", "GroqModel", "not_listed")
    output, used_model = request_groq_model_evaluation(
        prompt,
        schema,
        api_key,
        model,
        call_id=call_id,
    )
    return EvaluationResult(output, used_model, True)


def _fallback_models(model: str) -> tuple[str, ...]:
    sequence: list[str] = []
    for candidate in GEMINI_MODEL_FALLBACKS:
        if candidate != model and candidate not in sequence:
            sequence.append(candidate)
    return tuple(sequence)


def _should_switch_model(error: BaseException) -> bool:
    return (
        _is_resource_exhausted(error)
        or _is_not_found(error)
        or _is_server_error(error)
        or _is_timeout(error)
    )


def _is_server_error(error: BaseException) -> bool:
    code = getattr(error, "code", None)
    if code in {500, 503, 504}:
        return True
    status = getattr(error, "status", None)
    if isinstance(status, str):
        folded = status.upper()
        if "UNAVAILABLE" in folded or "DEADLINE_EXCEEDED" in folded or "INTERNAL" in folded:
            return True
    if type(error).__name__ == "ServerError":
        return True
    folded = str(error).upper()
    return "UNAVAILABLE" in folded or "DEADLINE_EXCEEDED" in folded


def _is_resource_exhausted(error: BaseException) -> bool:
    code = getattr(error, "code", None)
    if code == 429:
        return True
    status = getattr(error, "status", None)
    if isinstance(status, str) and "RESOURCE_EXHAUSTED" in status.upper():
        return True
    return "RESOURCE_EXHAUSTED" in str(error).upper()


def _is_not_found(error: BaseException) -> bool:
    code = getattr(error, "code", None)
    if code == 404:
        return True
    status = getattr(error, "status", None)
    if isinstance(status, str) and "NOT_FOUND" in status.upper():
        return True
    return "NOT_FOUND" in str(error).upper()


def coerce_model_evaluation(parsed: object, text: object) -> ModelEvaluation:
    try:
        if isinstance(parsed, ModelEvaluation):
            return parsed
        if isinstance(parsed, dict):
            return ModelEvaluation.model_validate(parsed)
        if isinstance(text, str) and text.strip():
            return ModelEvaluation.model_validate_json(text)
    except ValidationError as error:
        raise _rejected(error) from None
    raise EvaluationRejected("evaluation_failed", "ModelOutput", "schema_missing")


def describe_failure(error: BaseException) -> tuple[str, str]:
    error_type = type(error).__name__
    if isinstance(error, ValidationError):
        return error_type, _validation_detail(error)
    code = getattr(error, "code", None)
    if isinstance(code, int) and not isinstance(code, bool) and 100 <= code <= 599:
        return error_type, _http_detail(error, code)
    if _is_timeout(error):
        return error_type, "timeout"
    if _is_network(error):
        return error_type, "network"
    if _mentions_schema(error):
        return error_type, "schema"
    return error_type, "unexpected"


def collapse_repeated_hallucinations(segments: list[dict]) -> list[dict]:
    collapsed: list[dict] = []
    index = 0
    while index < len(segments):
        folded = _fold(str(segments[index].get("text", "")))
        end = index + 1
        while end < len(segments) and _fold(str(segments[end].get("text", ""))) == folded:
            end += 1
        run = end - index
        if run >= 3 or (run >= 2 and _known_hallucination(folded)):
            seen_labels: set[str] = set()
            for segment in segments[index:end]:
                label = segment.get("speakerLabel")
                if label in seen_labels:
                    continue
                seen_labels.add(label)
                collapsed.append(_prompt_segment(segment))
        else:
            collapsed.extend(_prompt_segment(segment) for segment in segments[index:end])
        index = end
    return collapsed


def _response_model(question_count: int):
    if question_count >= _COMPACT_QUESTION_COUNT:
        return _CompactModelEvaluation
    return ModelEvaluation


def _gemini_timeout_ms() -> int:
    return _timeout_ms(None)


def _timeout_ms(seconds: int | None) -> int:
    chosen = settings.gemini_timeout_seconds if seconds is None else seconds
    if isinstance(chosen, bool) or not isinstance(chosen, int) or chosen <= 0:
        chosen = _DEFAULT_TIMEOUT_SECONDS
    return chosen * 1000


def _retry_attempts(attempts: int | None) -> int:
    chosen = _RETRY_ATTEMPTS if attempts is None else attempts
    if isinstance(chosen, bool) or not isinstance(chosen, int) or chosen <= 0:
        return _RETRY_ATTEMPTS
    return chosen


def _rejected(error: BaseException) -> EvaluationRejected:
    error_type, error_detail = describe_failure(error)
    return EvaluationRejected("evaluation_failed", error_type, error_detail)


def _http_detail(error: BaseException, code: int) -> str:
    status = _status_token(getattr(error, "status", None))
    detail = f"HTTP_{code}_{status}" if status else f"HTTP_{code}"
    if _mentions_schema(error):
        detail = f"{detail}_schema"
    return _log_token(detail)


def _validation_detail(error: ValidationError) -> str:
    parts: list[str] = []
    for item in error.errors()[:3]:
        location = item.get("loc", ())
        loc = ".".join(str(part) for part in location if isinstance(part, (str, int)))
        kind = str(item.get("type") or "schema")
        parts.append(f"{loc}:{kind}" if loc else kind)
    return _log_token("schema_" + "|".join(parts) if parts else "schema")


def _is_timeout(error: BaseException) -> bool:
    name = type(error).__name__.casefold()
    if "timeout" in name:
        return True
    return any(token in _message_probe(error) for token in ("timed out", "timeout"))


def _is_network(error: BaseException) -> bool:
    name = type(error).__name__.casefold()
    return any(token in name for token in ("connect", "connection", "protocol", "network", "transport"))


def _mentions_schema(error: BaseException) -> bool:
    name = type(error).__name__.casefold()
    if any(token in name for token in ("validation", "schema", "json", "parse")):
        return True
    return any(token in _message_probe(error) for token in ("schema", "pydantic", "validation"))


def _message_probe(error: BaseException) -> str:
    text = _redact(str(error)[:300]).casefold()
    return text


def _status_token(value: object) -> str:
    if not isinstance(value, str):
        return ""
    token = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_")
    if not token or len(token) > 40:
        return ""
    return token.upper()


def _log_token(value: str) -> str:
    token = _DETAIL_SAFE.sub("_", _redact(value))
    token = re.sub(r"_+", "_", token).strip("_.")
    return token[:120] or "unexpected"


def _redact(value: str) -> str:
    key = settings.gemini_api_key.strip()
    if key:
        value = value.replace(key, "redacted")
    return _API_KEY_SHAPE.sub("redacted", value)


def _prompt_segment(segment: dict) -> dict:
    text = segment.get("text")
    if not isinstance(text, str):
        return segment
    shortened = _shorten_repeated_text(text)
    if shortened != text and shortened in text:
        return {**segment, "text": shortened}
    return segment


def _shorten_repeated_text(text: str) -> str:
    shortened = text
    clauses = _collapse_clauses(shortened)
    if clauses != shortened and clauses and clauses in shortened:
        shortened = clauses
    tiled = _collapse_tiled_tokens(shortened)
    if tiled != shortened and tiled and tiled in shortened:
        return tiled
    return shortened


def _collapse_clauses(text: str) -> str:
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    if len(parts) < 2:
        return text
    kept: list[str] = []
    for part in parts:
        if kept and _fold(part) == _fold(kept[-1]):
            continue
        kept.append(part)
    if len(kept) == len(parts):
        return text
    return " ".join(kept)


def _collapse_tiled_tokens(text: str) -> str:
    tokens = text.split()
    if len(tokens) < 4:
        return text
    for size in range(1, len(tokens) // 3 + 1):
        if len(tokens) % size != 0:
            continue
        repeats = len(tokens) // size
        if repeats < 3:
            continue
        piece = tokens[:size]
        if tokens == piece * repeats:
            return " ".join(piece)
    return text


def _known_hallucination(folded: str) -> bool:
    return any(_fold(marker) in folded for marker in _HALLUCINATION_MARKERS)


def _fold(text: str) -> str:
    return " ".join(text.casefold().split()).replace("i̇", "i")


def sanitize_transcript_corrections(
    model: ModelEvaluation,
    segments: list[dict],
) -> tuple[PreparedTranscriptCorrection, ...]:
    texts = {
        segment["segmentId"]: segment["text"]
        for segment in segments
        if isinstance(segment.get("segmentId"), str) and isinstance(segment.get("text"), str)
    }
    kept: list[PreparedTranscriptCorrection] = []
    spans_by_segment: dict[str, list[tuple[int, int]]] = {}
    for entry in model.transcriptCorrections:
        if len(kept) >= _MAX_TRANSCRIPT_CORRECTIONS:
            break
        segment_id = entry.segmentId.strip()
        text = texts.get(segment_id)
        if text is None:
            continue
        original_raw = entry.original.strip()
        corrected_raw = entry.corrected.strip()
        if not original_raw or not corrected_raw or original_raw == corrected_raw:
            continue
        if len(corrected_raw) > _MAX_TRANSCRIPT_CORRECTED_LEN:
            corrected_raw = corrected_raw[:_MAX_TRANSCRIPT_CORRECTED_LEN].rstrip()
        matched = _verbatim_quote(original_raw, text)
        if matched is None:
            continue
        start = text.find(matched)
        if start < 0:
            continue
        end = start + len(matched)
        existing = spans_by_segment.setdefault(segment_id, [])
        if any(not (end <= span_start or start >= span_end) for span_start, span_end in existing):
            continue
        existing.append((start, end))
        reason = entry.reason.strip()
        if len(reason) > _MAX_TRANSCRIPT_CORRECTION_REASON:
            reason = reason[:_MAX_TRANSCRIPT_CORRECTION_REASON].rstrip()
        kept.append(
            PreparedTranscriptCorrection(
                segment_id=segment_id,
                original=matched,
                corrected=corrected_raw,
                reason=reason,
            )
        )
    return tuple(kept)


def assess_model_output(
    model: ModelEvaluation,
    segments: list[dict],
    questions: list[dict],
    confirmed_roles: dict[str, str] | None = None,
    *,
    evaluation_model: str = "",
    evaluation_fallback_used: bool = False,
) -> Assessment:
    if _confirmed_map_supplied(confirmed_roles):
        roles = _confirmed_roles_or_none(confirmed_roles, segments)
    else:
        roles = _roles_or_none(model, segments)
    if roles is None:
        return Assessment("role_review", None)
    items = _items(model, segments, questions)
    items = apply_address_conflicts(items, segments, roles)
    scored = tuple(
        ScoredItem(item.ai_answer, None, item.uncertainty_flag) for item in items
    )
    flags = {
        question["questionId"]: question.get("knockout") is True for question in questions
    }
    failed = knockout_failed(
        [
            KnockoutItem(flags.get(item.question_id, False), item.ai_answer, None)
            for item in items
        ]
    )
    prepared = PreparedEvaluation(
        speaker_roles=roles,
        items=items,
        original_score=original_score(list(scored)),
        current_score=current_score(list(scored)),
        status=evaluation_status(list(scored)),
        sentiment=model.sentiment,
        escalation_risk=model.escalationRisk is True,
        knockout_failed=failed,
        evaluation_model=evaluation_model.strip(),
        evaluation_fallback_used=evaluation_fallback_used,
        transcript_corrections=sanitize_transcript_corrections(model, segments),
    )
    return Assessment("ready", prepared)


def log_role_resolution(
    call_id: str,
    task_id: str,
    confirmed_roles: dict[str, str] | None,
    unresolved: bool,
    duration_ms: int,
) -> None:
    log_stage(
        call_id,
        "role_resolution",
        event="end",
        task_id=task_id,
        duration_ms=duration_ms,
        confirmed_role_map="present" if _confirmed_map_supplied(confirmed_roles) else "absent",
        error_category="role_unresolved" if unresolved else None,
    )


def normalize_segments(raw: list[dict]) -> list[dict] | None:
    cleaned: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        segment_id = item.get("segmentId")
        label = item.get("speakerLabel")
        text = item.get("text")
        order = item.get("order")
        if not isinstance(segment_id, str) or not segment_id or segment_id in seen:
            return None
        if not isinstance(label, str) or not label.strip():
            return None
        if not isinstance(text, str) or not text.strip():
            return None
        if isinstance(order, bool) or not isinstance(order, int):
            return None
        seen.add(segment_id)
        cleaned.append(
            {
                "segmentId": segment_id,
                "speakerLabel": label.strip(),
                "text": text,
                "order": order,
            }
        )
    cleaned.sort(key=lambda item: (item["order"], item["segmentId"]))
    labels = {item["speakerLabel"] for item in cleaned}
    if len(cleaned) == 0 or not speaker_count_allowed(len(labels)):
        return None
    return cleaned


def normalize_questions(raw: list[dict]) -> list[dict] | None:
    cleaned: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        question_id = item.get("questionId")
        text = item.get("text")
        version = item.get("version")
        if not isinstance(question_id, str) or not question_id or question_id in seen:
            return None
        if not isinstance(text, str) or not text.strip():
            return None
        if isinstance(version, bool) or not isinstance(version, int):
            return None
        seen.add(question_id)
        cleaned_item = {
            "questionId": question_id,
            "text": text,
            "version": version,
        }
        if item.get("knockout") is True:
            cleaned_item["knockout"] = True
        cleaned.append(cleaned_item)
    cleaned.sort(key=lambda item: item["questionId"])
    return cleaned


def confirmed_role_assignment(
    raw: dict[str, str] | None,
    segments: list[dict],
) -> tuple[bool, dict[str, str] | None]:
    if not _confirmed_map_supplied(raw):
        return False, None
    return True, _confirmed_roles_or_none(raw, segments)


def _confirmed_map_supplied(raw: dict[str, str] | None) -> bool:
    return isinstance(raw, dict) and len(raw) > 0


def _confirmed_roles_or_none(
    raw: dict[str, str] | None,
    segments: list[dict],
) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    expected = {segment["speakerLabel"] for segment in segments}
    assigned: dict[str, str] = {}
    for label, role in raw.items():
        if not isinstance(label, str) or not isinstance(role, str):
            return None
        cleaned = label.strip()
        if not cleaned or cleaned in assigned:
            return None
        assigned[cleaned] = role.strip()
    if set(assigned) != expected or not valid_role_map(assigned):
        return None
    return {label: assigned[label] for label in sorted(assigned)}


def _roles_or_none(model: ModelEvaluation, segments: list[dict]) -> dict[str, str] | None:
    expected = {segment["speakerLabel"] for segment in segments}
    assigned: dict[str, str] = {}
    for role in model.speakerRoles:
        label = role.speakerLabel.strip()
        if not label or label in assigned:
            return None
        assigned[label] = role.role
    if set(assigned) != expected or not valid_role_map(assigned):
        return None
    return {label: assigned[label] for label in sorted(assigned)}


def _items(
    model: ModelEvaluation,
    segments: list[dict],
    questions: list[dict],
) -> tuple[PreparedItem, ...]:
    texts = {segment["segmentId"]: segment["text"] for segment in segments}
    expected = {question["questionId"]: question for question in questions}
    if not expected:
        raise EvaluationRejected("evaluation_failed")
    seen: set[str] = set()
    prepared: list[PreparedItem] = []
    for item in model.items:
        question_id = item.questionId.strip()
        if question_id not in expected or question_id in seen:
            raise EvaluationRejected("evaluation_failed", "ModelOutput", "question")
        seen.add(question_id)
        explanation = item.explanation.strip()
        if not explanation:
            raise EvaluationRejected("evaluation_failed", "ModelOutput", "explanation")
        flagged = item.uncertaintyFlag or item.aiAnswer == "Unresolved"
        reason = item.reviewReason.strip()
        if flagged and not reason:
            reason = "İnceleme gerekli."
        ai_answer = item.aiAnswer
        uncertainty_code: str | None = None
        evidence: tuple[tuple[str, str], ...]
        if ai_answer in {"Yes", "No"}:
            pairs, evidence_code = _evidence_pairs(item.evidence, texts)
            if evidence_code is not None:
                ai_answer = "Unresolved"
                flagged = True
                uncertainty_code = evidence_code
                reason = _EVIDENCE_REASONS[evidence_code]
                evidence = ()
            else:
                evidence = tuple(pairs)
        else:
            evidence = _optional_evidence(item.evidence, texts)
        question = expected[question_id]
        prepared.append(
            PreparedItem(
                question_id=question_id,
                question_version=question["version"],
                ai_answer=ai_answer,
                explanation=explanation,
                evidence=evidence,
                uncertainty_flag=flagged,
                review_reason=reason if flagged else None,
                uncertainty_code=uncertainty_code,
            )
        )
    if seen != set(expected):
        raise EvaluationRejected("evaluation_failed", "ModelOutput", "question")
    prepared.sort(key=lambda item: item.question_id)
    return tuple(prepared)


def _verbatim_quote(quote: str, text: str) -> str | None:
    if quote in text:
        return quote
    wanted = quote.split()
    spans = list(re.finditer(r"\S+", text))
    tokens = [match.group() for match in spans]
    width = len(wanted)
    if width == 0 or width > len(tokens):
        return None
    for start in range(len(tokens) - width + 1):
        if tokens[start : start + width] != wanted:
            continue
        return text[spans[start].start() : spans[start + width - 1].end()]
    return None


_EVIDENCE_REASONS = {
    "evidence_missing": "Geçerli kanıt bulunamadı.",
    "evidence_invalid": "Kanıt segment kimliği geçersiz.",
}


def _evidence_pairs(
    quotes,
    texts: dict[str, str],
) -> tuple[list[tuple[str, str]], str | None]:
    if not quotes:
        return [], "evidence_missing"
    evidence: list[tuple[str, str]] = []
    for quote in quotes:
        segment_id = quote.segmentId.strip()
        text = texts.get(segment_id)
        if text is None:
            return [], "evidence_invalid"
        copied = " ".join(quote.quote.split())
        matched = _verbatim_quote(copied, text) if copied else None
        if matched is None:
            matched = text[:240]
        if not matched.strip():
            return [], "evidence_invalid"
        evidence.append((segment_id, matched))
    return evidence, None


def _optional_evidence(quotes, texts: dict[str, str]) -> tuple[tuple[str, str], ...]:
    if not quotes:
        return ()
    pairs, code = _evidence_pairs(quotes, texts)
    if code is not None:
        return ()
    return tuple(pairs)
