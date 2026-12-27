from core.config import settings
from repositories.coaching import load_answer_rows, load_coaching_header, save_coaching_summary
from schemas.coaching import CoachingCriterionStat, CoachingModelOutput, CoachingSummaryResponse
from services.coaching import (
    NO_SIGNAL,
    PLAN_VERSION,
    cached_coaching_plan,
    canonical_source_ids,
    clean_model_output,
    criterion_stats,
    notice_kind_for_summary,
    plan_coaching,
    plan_payload_from_storage,
    select_source_calls,
    summary_text_from_plan,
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
    rows: list[dict] = []
    for call in source:
        rows.extend(load_answer_rows(company_id, call["callId"], call.get("roleRevision")))
    stats = _stats(rows, source_ids)
    rep_name = header.get("representativeName") or representative_id
    cached_plan = cached_coaching_plan(header.get("plan"), header["sourceIds"], source_ids)
    if cached_plan is not None:
        if cached_plan.get("noticeOnly"):
            summary = header.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                summary = NO_SIGNAL
            return _notice_response(
                representative_id,
                summary.strip(),
                source_ids,
                stats,
                cached=True,
                notice_kind=notice_kind_for_summary(summary.strip()),
            )
        payload = plan_payload_from_storage(cached_plan)
        if payload is not None:
            return _response(
                representative_id,
                payload,
                source_ids,
                True,
                stats,
            )
    plan = plan_coaching(
        header.get("plan"),
        header["sourceIds"],
        header["calls"],
        rows,
        representative_name=rep_name,
    )
    if plan.cached:
        payload = plan_payload_from_storage(header.get("plan") or {})
        if payload is None:
            raise CoachingUnavailable
        return _response(representative_id, payload, list(plan.source_ids), True, stats)
    if plan.notice:
        notice_plan = {"planVersion": PLAN_VERSION, "noticeOnly": True}
        save_coaching_summary(
            company_id,
            representative_id,
            plan.notice,
            list(plan.source_ids),
            plan=notice_plan,
        )
        return _notice_response(
            representative_id,
            plan.notice,
            list(plan.source_ids),
            stats,
            cached=False,
            notice_kind=notice_kind_for_summary(plan.notice),
        )
    if plan.prompt is None:
        raise CoachingUnavailable
    model = _request_coaching(plan.prompt, set(source_ids), stats)
    payload = {
        "diagnosis": model.diagnosis,
        "weeklyGoal": model.weeklyGoal,
        "actions": [item.model_dump() for item in model.actions],
        "planVersion": PLAN_VERSION,
    }
    text = summary_text_from_plan(model.diagnosis, model.weeklyGoal, model.actions)
    save_coaching_summary(company_id, representative_id, text, source_ids, plan=payload)
    return _response(representative_id, payload, source_ids, False, stats)


def _stats(rows: list[dict], source_ids: list[str]) -> list[CoachingCriterionStat]:
    canonical = sorted(source_ids)
    return criterion_stats(rows, canonical)


def _request_coaching(
    prompt: str,
    allowed_ids: set[str],
    stats: list[CoachingCriterionStat],
) -> CoachingModelOutput:
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip()
    if not api_key or not model:
        raise CoachingUnavailable
    try:
        parsed = generate_json(prompt, CoachingModelOutput, api_key, model)
    except EvaluationRejected:
        raise CoachingUnavailable from None
    except Exception:
        raise CoachingUnavailable from None
    try:
        return clean_model_output(parsed.value, allowed_ids, stats)
    except ValueError:
        raise CoachingUnavailable from None


def _notice_response(
    representative_id: str,
    notice: str,
    source_ids: list[str],
    stats: list[CoachingCriterionStat],
    *,
    cached: bool = False,
    notice_kind: str = "no_signal",
) -> CoachingSummaryResponse:
    kind = notice_kind
    if kind not in {"no_finals", "no_signal", "strong_performance"}:
        kind = notice_kind_for_summary(notice)
    return CoachingSummaryResponse(
        representativeId=representative_id,
        coachingSummary=notice,
        coachingSourceCallIds=source_ids,
        cached=cached,
        noticeKind=kind,
        diagnosis=None,
        weeklyGoal=None,
        actions=[],
        stats=stats,
        planVersion=PLAN_VERSION,
    )


def _response(
    representative_id: str,
    payload: dict,
    source_ids: list[str],
    cached: bool,
    stats: list[CoachingCriterionStat],
) -> CoachingSummaryResponse:
    actions = CoachingModelOutput.model_validate(
        {
            "diagnosis": payload.get("diagnosis") or "Geçici özet",
            "weeklyGoal": payload.get("weeklyGoal") or "Hedef belirtilmedi",
            "actions": payload.get("actions") or [],
        }
    )
    text = summary_text_from_plan(actions.diagnosis, actions.weeklyGoal, actions.actions)
    return CoachingSummaryResponse(
        representativeId=representative_id,
        coachingSummary=text,
        coachingSourceCallIds=source_ids,
        cached=cached,
        noticeKind="none",
        diagnosis=actions.diagnosis,
        weeklyGoal=actions.weeklyGoal,
        actions=actions.actions,
        stats=stats,
        planVersion=PLAN_VERSION,
    )