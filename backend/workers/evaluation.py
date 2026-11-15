from typing import NamedTuple

from pydantic import ValidationError

from schemas.evaluation import ModelEvaluation, PreparedEvaluation, PreparedItem
from services.scoring import ScoredItem, current_score, evaluation_status, original_score


class EvaluationRejected(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class Assessment(NamedTuple):
    kind: str
    evaluation: PreparedEvaluation | None


def build_prompt(segments: list[dict], questions: list[dict]) -> str:
    lines = [
        "Yalnızca aşağıdaki Türkçe çağrı dökümünü kullan.",
        "Her konuşmacı etiketine Customer veya Representative yaz.",
        "Tam bir müşteri ve tam bir temsilci kurulamıyorsa ilgili etikete Unresolved yaz.",
        "Her soruyu temsilcinin davranışına göre Yes, No veya Unresolved yanıtla.",
        "explanation ve reviewReason Türkçe olsun.",
        "evidence.quote, ilgili segment metninin birebir alt dizisi olsun.",
        "Dayanak yoksa Unresolved ver ve evidence boş bırak.",
        "Sayısal puan üretme.",
        "",
        "Segmentler:",
    ]
    for segment in segments:
        lines.append(
            f"{segment['segmentId']}|{segment['speakerLabel']}|{segment['text']}"
        )
    lines.append("")
    lines.append("Sorular:")
    for question in questions:
        lines.append(f"{question['questionId']}|{question['text']}")
    return "\n".join(lines)


def request_model_evaluation(
    segments: list[dict],
    questions: list[dict],
    api_key: str,
    model: str,
) -> ModelEvaluation:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=60_000,
            retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1, max_delay=4),
        ),
    )
    try:
        response = client.models.generate_content(
            model=model,
            contents=build_prompt(segments, questions),
            config=types.GenerateContentConfig(
                temperature=0,
                response_mime_type="application/json",
                response_schema=ModelEvaluation,
            ),
        )
    except Exception:
        raise EvaluationRejected("evaluation_failed") from None
    try:
        return coerce_model_evaluation(
            getattr(response, "parsed", None),
            getattr(response, "text", None),
        )
    except EvaluationRejected:
        raise
    except Exception:
        raise EvaluationRejected("evaluation_failed") from None


def coerce_model_evaluation(parsed: object, text: object) -> ModelEvaluation:
    try:
        if isinstance(parsed, ModelEvaluation):
            return parsed
        if isinstance(parsed, dict):
            return ModelEvaluation.model_validate(parsed)
        if isinstance(text, str) and text.strip():
            return ModelEvaluation.model_validate_json(text)
    except ValidationError:
        raise EvaluationRejected("evaluation_failed") from None
    raise EvaluationRejected("evaluation_failed")


def assess_model_output(
    model: ModelEvaluation,
    segments: list[dict],
    questions: list[dict],
) -> Assessment:
    roles = _roles_or_none(model, segments)
    if roles is None:
        return Assessment("role_review", None)
    items = _items(model, segments, questions)
    scored = tuple(
        ScoredItem(item.ai_answer, None, item.uncertainty_flag) for item in items
    )
    prepared = PreparedEvaluation(
        speaker_roles=roles,
        items=items,
        original_score=original_score(list(scored)),
        current_score=current_score(list(scored)),
        status=evaluation_status(list(scored)),
    )
    return Assessment("ready", prepared)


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
    if len(cleaned) == 0 or len(labels) != 2:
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
        cleaned.append(
            {
                "questionId": question_id,
                "text": text,
                "version": version,
            }
        )
    cleaned.sort(key=lambda item: item["questionId"])
    return cleaned


def _roles_or_none(model: ModelEvaluation, segments: list[dict]) -> dict[str, str] | None:
    expected = {segment["speakerLabel"] for segment in segments}
    assigned: dict[str, str] = {}
    for role in model.speakerRoles:
        label = role.speakerLabel.strip()
        if not label or label in assigned:
            return None
        assigned[label] = role.role
    if set(assigned) != expected:
        return None
    if any(role not in {"Customer", "Representative"} for role in assigned.values()):
        return None
    if set(assigned.values()) != {"Customer", "Representative"}:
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
            raise EvaluationRejected("evaluation_failed")
        seen.add(question_id)
        explanation = item.explanation.strip()
        if not explanation:
            raise EvaluationRejected("evaluation_failed")
        flagged = item.uncertaintyFlag or item.aiAnswer == "Unresolved"
        reason = item.reviewReason.strip()
        if flagged and not reason:
            raise EvaluationRejected("evaluation_failed")
        evidence = _evidence(item.evidence, texts)
        if item.aiAnswer in {"Yes", "No"} and not evidence:
            raise EvaluationRejected("evaluation_failed")
        question = expected[question_id]
        prepared.append(
            PreparedItem(
                question_id=question_id,
                question_version=question["version"],
                ai_answer=item.aiAnswer,
                explanation=explanation,
                evidence=tuple(evidence),
                uncertainty_flag=flagged,
                review_reason=reason if flagged else None,
            )
        )
    if seen != set(expected):
        raise EvaluationRejected("evaluation_failed")
    prepared.sort(key=lambda item: item.question_id)
    return tuple(prepared)


def _evidence(quotes, texts: dict[str, str]) -> list[tuple[str, str]]:
    evidence: list[tuple[str, str]] = []
    for quote in quotes:
        segment_id = quote.segmentId.strip()
        text = texts.get(segment_id)
        copied = quote.quote
        if text is None or not copied or copied not in text:
            raise EvaluationRejected("evaluation_failed")
        evidence.append((segment_id, copied))
    return evidence
