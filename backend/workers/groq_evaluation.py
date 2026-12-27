import json
import re
import time
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

from core.config import settings
from core.pipeline_log import log_groq_attempt

GROQ_OPENAI_BASE = "https://api.groq.com/openai/v1"
GROQ_MODELS_URL = f"{GROQ_OPENAI_BASE}/models"
GROQ_CHAT_URL = f"{GROQ_OPENAI_BASE}/chat/completions"
_USER_AGENT = "CallLens-eval-groq/1.0"

_listed_cache: frozenset[str] | None = None


def _evaluation_rejected():
    from workers.evaluation import EvaluationRejected

    return EvaluationRejected


def groq_model_listed(api_key: str, model: str) -> bool:
    model = model.strip()
    if not model:
        return False
    ids = _groq_listed_model_ids(api_key)
    return model in ids


def request_groq_model_evaluation(
    prompt: str,
    schema: type,
    api_key: str,
    model: str,
    *,
    call_id: str | None = None,
) -> tuple[Any, str]:
    primary = model.strip()
    fallback = settings.groq_chat_fallback_model.strip()
    chain = [primary] if primary else []
    if fallback and fallback != primary:
        chain.append(fallback)
    if not chain:
        EvaluationRejected = _evaluation_rejected()
        raise EvaluationRejected("evaluation_failed", "GroqConfig", "missing")

    last_error: BaseException | None = None
    for attempt, candidate in enumerate(chain, start=1):
        try:
            if not groq_model_listed(api_key, candidate):
                EvaluationRejected = _evaluation_rejected()
                raise EvaluationRejected("evaluation_failed", "GroqModel", "not_listed")
            parsed = _complete_groq_chat(
                prompt,
                schema,
                api_key,
                candidate,
                call_id=call_id,
                attempt=attempt,
            )
            return parsed, candidate
        except Exception as error:
            last_error = error
            EvaluationRejected = _evaluation_rejected()
            if not isinstance(error, EvaluationRejected):
                raise
            if attempt >= len(chain) or not _groq_should_switch_model(error):
                raise
    if last_error is not None:
        raise last_error
    EvaluationRejected = _evaluation_rejected()
    raise EvaluationRejected("evaluation_failed", "GroqConfig", "missing")


def extract_last_json_object(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return cleaned
    try:
        json.loads(cleaned)
        return cleaned
    except json.JSONDecodeError:
        pass
    last_end = len(cleaned) - 1
    while last_end >= 0:
        if cleaned[last_end] != "}":
            last_end -= 1
            continue
        start = _matching_brace_start(cleaned, last_end)
        if start is None:
            last_end -= 1
            continue
        candidate = cleaned[start : last_end + 1]
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            last_end = start - 1
    return cleaned


def _matching_brace_start(text: str, end: int) -> int | None:
    depth = 0
    in_string = False
    escape = False
    for index in range(end, -1, -1):
        char = text[index]
        if in_string:
            if escape:
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "}":
            depth += 1
            continue
        if char == "{":
            depth -= 1
            if depth == 0:
                return index
    return None


def _groq_should_switch_model(error: BaseException) -> bool:
    from workers.evaluation import EvaluationRejected

    if not isinstance(error, EvaluationRejected):
        return False
    if error.error_type == "ValidationError":
        return True
    if error.error_detail == "schema":
        return True
    if error.error_type != "GroqHttp":
        return False
    detail = (error.error_detail or "").upper()
    if detail == "HTTP_429":
        return True
    return bool(re.match(r"HTTP_5\d\d", detail))


def _complete_groq_chat(
    prompt: str,
    schema: type,
    api_key: str,
    model: str,
    *,
    call_id: str | None = None,
    attempt: int = 1,
) -> Any:
    from workers.evaluation import EvaluationRejected, coerce_model_evaluation

    started = time.perf_counter()
    outcome = "reject"
    rate_headers: dict[str, str | None] = {}
    try:
        body = _chat_body(prompt, schema, model)
        payload, rate_headers = _groq_post_json(api_key, GROQ_CHAT_URL, body)
        text = extract_last_json_object(_message_content(payload))
        parsed = coerce_model_evaluation(None, text)
        outcome = "ok"
        return parsed
    except EvaluationRejected:
        outcome = "reject"
        raise
    except Exception as error:
        outcome = "reject"
        raise _groq_rejected(error) from None
    finally:
        duration_ms = int((time.perf_counter() - started) * 1000)
        if call_id:
            log_groq_attempt(
                call_id,
                model=model,
                attempt=attempt,
                duration_ms=duration_ms,
                outcome=outcome,
                ratelimit_remaining_tokens=rate_headers.get("remaining"),
                ratelimit_limit_tokens=rate_headers.get("limit"),
                retry_after=rate_headers.get("retry"),
            )


def _groq_listed_model_ids(api_key: str) -> frozenset[str]:
    EvaluationRejected = _evaluation_rejected()
    global _listed_cache
    if _listed_cache is not None:
        return _listed_cache
    payload = _groq_get_json(api_key, GROQ_MODELS_URL)
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise EvaluationRejected("evaluation_failed", "GroqModel", "list_invalid")
    ids: set[str] = set()
    for row in rows:
        if isinstance(row, dict):
            model_id = row.get("id")
            if isinstance(model_id, str) and model_id.strip():
                ids.add(model_id.strip())
    _listed_cache = frozenset(ids)
    return _listed_cache


def clear_groq_model_list_cache() -> None:
    global _listed_cache
    _listed_cache = None


def _chat_body(prompt: str, schema: type, model: str) -> dict:
    system = (
        "Yanıtın yalnızca tek bir JSON nesnesi olmalı; markdown veya açıklama ekleme. "
        f"JSON şeması:\n{json.dumps(schema.model_json_schema(), ensure_ascii=False)}"
    )
    return {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
    }


def _message_content(payload: dict) -> str:
    EvaluationRejected = _evaluation_rejected()
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "choices_missing")
    first = choices[0]
    if not isinstance(first, dict):
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "choice_invalid")
    message = first.get("message")
    if not isinstance(message, dict):
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "message_missing")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "content_empty")
    return content.strip()


def _groq_headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": _USER_AGENT,
    }


def _groq_timeout() -> int:
    seconds = settings.gemini_timeout_seconds
    if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds <= 0:
        seconds = 120
    return max(30, seconds)


def _collect_rate_headers(headers: Message | None) -> dict[str, str | None]:
    if headers is None:
        return {"remaining": None, "limit": None, "retry": None}
    return {
        "remaining": _header_text(headers, "x-ratelimit-remaining-tokens"),
        "limit": _header_text(headers, "x-ratelimit-limit-tokens"),
        "retry": _header_text(headers, "retry-after"),
    }


def _header_text(headers: Message, name: str) -> str | None:
    value = headers.get(name)
    if value is None:
        return None
    token = str(value).strip()
    return token or None


def _groq_get_json(api_key: str, url: str) -> dict:
    EvaluationRejected = _evaluation_rejected()
    request = urllib.request.Request(url, headers=_groq_headers(api_key), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=_groq_timeout()) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raise _groq_http_error(error) from error
    except urllib.error.URLError as error:
        raise EvaluationRejected("evaluation_failed", "GroqTransport", "unavailable") from error
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise EvaluationRejected("evaluation_failed", "GroqModel", "list_decode") from error
    if not isinstance(payload, dict):
        raise EvaluationRejected("evaluation_failed", "GroqModel", "list_shape")
    return payload


def _groq_post_json(api_key: str, url: str, body: dict) -> tuple[dict, dict[str, str | None]]:
    EvaluationRejected = _evaluation_rejected()
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers=_groq_headers(api_key),
        method="POST",
    )
    rate_headers = {"remaining": None, "limit": None, "retry": None}
    try:
        with urllib.request.urlopen(request, timeout=_groq_timeout()) as response:
            rate_headers = _collect_rate_headers(response.headers)
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        rate_headers = _collect_rate_headers(error.headers)
        raise _groq_http_error(error) from error
    except urllib.error.URLError as error:
        raise EvaluationRejected("evaluation_failed", "GroqTransport", "unavailable") from error
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "decode") from error
    if not isinstance(payload, dict):
        raise EvaluationRejected("evaluation_failed", "GroqResponse", "shape")
    return payload, rate_headers


def _groq_http_error(error: urllib.error.HTTPError):
    EvaluationRejected = _evaluation_rejected()
    detail = f"HTTP_{error.code}"
    if error.code == 429:
        detail = "HTTP_429"
    return EvaluationRejected("evaluation_failed", "GroqHttp", detail)


def _groq_rejected(error: BaseException):
    EvaluationRejected = _evaluation_rejected()
    if isinstance(error, EvaluationRejected):
        return error
    if isinstance(error, urllib.error.HTTPError):
        return _groq_http_error(error)
    return EvaluationRejected("evaluation_failed", type(error).__name__, "groq_failed")