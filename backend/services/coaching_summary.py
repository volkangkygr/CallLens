from core.config import settings
from repositories.coaching import load_answer_rows, load_coaching_header, save_coaching_summary
from schemas.coaching import CoachingActions, CoachingSummaryResponse
from services.coaching import (
    cached_coaching_summary,
    canonical_source_ids,
    clean_model_actions,
    plan_coaching,
    select_source_calls,
    split_actions,
)
from services.representatives import MSG_MISSING, RepresentativeRejected
from workers.evaluation import EvaluationRejected, generate_json

MSG_UNAVAILABLE = "Koçluk özeti oluşturulamadı. Lütfen tekrar deneyin."


class CoachingUnavailable(Exception):
    def __init__(self) -> None:
        super().__init__(MSG_UNAVAILABLE)


def create_coaching_summary(company_id: str, representative_id: str) -> CoachingSummaryResponse:
    header = load_coaching_header(company_id, representative_id)
    if header is None:
        raise RepresentativeRejected(MSG_MISSING, 404)
    source = select_source_calls(header["calls"])
    source_ids = canonical_source_ids(source)
    cached = cached_coaching_summary(header["summary"], header["sourceIds"], source_ids)
    if cached is not None:
        return _response(representative_id, cached, source_ids, True)
    rows: list[dict] = []
    for call in source:
        rows.extend(load_answer_rows(company_id, call["callId"], call.get("roleRevision")))
    plan = plan_coaching(header["summary"], header["sourceIds"], header["calls"], rows)
    if plan.cached:
        text = "\n".join(plan.actions)
        return _response(representative_id, text, list(plan.source_ids), True)
    if plan.prompt is None:
        text = "\n".join(plan.actions)
        save_coaching_summary(company_id, representative_id, text, list(plan.source_ids))
        return _response(representative_id, text, list(plan.source_ids), False)
    actions = _request_actions(plan.prompt)
    text = "\n".join(actions)
    save_coaching_summary(company_id, representative_id, text, list(plan.source_ids))
    return _response(representative_id, text, list(plan.source_ids), False)


def _request_actions(prompt: str) -> list[str]:
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()
    if not api_key or not model:
        raise CoachingUnavailable
    try:
        parsed = generate_json(prompt, CoachingActions, api_key, model)
    except EvaluationRejected:
        raise CoachingUnavailable from None
    except Exception:
        raise CoachingUnavailable from None
    try:
        return clean_model_actions(parsed.value.actions)
    except ValueError:
        raise CoachingUnavailable from None


def _response(
    representative_id: str,
    summary: str,
    source_ids: list[str],
    cached: bool,
) -> CoachingSummaryResponse:
    return CoachingSummaryResponse(
        representativeId=representative_id,
        coachingSummary=summary,
        actions=split_actions(summary),
        coachingSourceCallIds=source_ids,
        cached=cached,
    )
