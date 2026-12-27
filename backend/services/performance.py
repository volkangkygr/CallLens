import re
from datetime import datetime

from services.processing_time import NFR10_ACTIVE_SECONDS
from services.scoring import effective_answer

_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

YES = "Yes"
NO = "No"
_CALIBRATION_FIELDS = (
    "aiYesNoCount",
    "reviewerOverrideCount",
    "uncertaintyCount",
    "humanResolvedCount",
)


class RepresentativeNotFound(Exception):
    pass


class InvalidPerformanceDate(Exception):
    pass


def parse_performance_dates(
    date_from: str | None,
    date_to: str | None,
) -> tuple[str | None, str | None]:
    return _date_bound(date_from), _date_bound(date_to)


def build_performance(
    company_id: str,
    calls: list[dict],
    representatives: list[dict],
    representative_id: str | None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    company_calls = [call for call in calls if call.get("companyId") == company_id]
    company_representatives = [
        representative
        for representative in representatives
        if representative.get("companyId") == company_id
    ]
    if representative_id is not None and not any(
        representative.get("representativeId") == representative_id
        for representative in company_representatives
    ):
        raise RepresentativeNotFound
    start, end = parse_performance_dates(date_from, date_to)
    eligible = [call for call in company_calls if _eligible(call)]
    eligible = [call for call in eligible if _in_window(call, start, end)]
    windowed_calls = [call for call in company_calls if _in_window(call, start, end)]
    selected = eligible
    if representative_id is not None:
        selected = [
            call for call in eligible if call.get("representativeId") == representative_id
        ]
    company_csat = _csat_metrics(windowed_calls)
    calibration = _calibration(eligible)
    observatory = _processing_observatory(windowed_calls)
    return {
        "companyAverage": _average([_score(call) for call in eligible]),
        "companyEligibleCallCount": len(eligible),
        "companyCsatAverage": company_csat["csatAverage"],
        "companyCsatVoteCount": company_csat["csatVoteCount"],
        "companyCsatRatedCallCount": company_csat["csatRatedCallCount"],
        "companyCsatMismatchCount": company_csat["csatMismatchCount"],
        **calibration,
        **observatory,
        "selectedRepresentativeId": representative_id,
        "representatives": _representative_rows(
            company_representatives, eligible, windowed_calls
        ),
        "calls": _call_points(selected),
        "criteria": _criteria(selected),
    }


def _date_bound(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidPerformanceDate
    text = value.strip()
    if text == "":
        return None
    match = _DATE.fullmatch(text)
    if match is None:
        raise InvalidPerformanceDate
    year, month, day = (int(part) for part in match.groups())
    try:
        datetime(year, month, day)
    except ValueError:
        raise InvalidPerformanceDate from None
    return text


def call_in_performance_window(call: dict, start: str | None, end: str | None) -> bool:
    return _in_window(call, start, end)


def _in_window(call: dict, start: str | None, end: str | None) -> bool:
    if start is None and end is None:
        return True
    call_date = call.get("callDate")
    if not isinstance(call_date, str) or _DATE.fullmatch(call_date) is None:
        return False
    if start is not None and call_date < start:
        return False
    if end is not None and call_date > end:
        return False
    return True


def _eligible(call: dict) -> bool:
    if call.get("processingStatus") != "Completed":
        return False
    evaluation = call.get("evaluation")
    if not isinstance(evaluation, dict):
        return False
    if evaluation.get("status") != "Final":
        return False
    if evaluation.get("roleRevision") != call.get("roleRevision"):
        return False
    return _score(call) is not None


def _score(call: dict) -> float | None:
    evaluation = call.get("evaluation")
    if not isinstance(evaluation, dict):
        return None
    value = evaluation.get("currentScore")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _calibration(calls: list[dict]) -> dict:
    ai_yes_no = 0
    overrides = 0
    measured = 0
    deltas: list[float] = []
    for call in calls:
        counts = _calibration_counts(call)
        if counts is None:
            continue
        measured += 1
        ai_yes_no += counts["aiYesNoCount"]
        overrides += counts["reviewerOverrideCount"]
        current = _score(call)
        original = _plain_number(call.get("originalScore"))
        if current is not None and original is not None:
            deltas.append(current - original)
    agreement = None
    if ai_yes_no > 0:
        agreement = ((ai_yes_no - overrides) / ai_yes_no) * 100
    return {
        "calibrationCallCount": measured,
        "decisionAgreementRate": agreement,
        "changedItemCount": overrides,
        "averageScoreDeviation": _average(deltas),
    }


def _calibration_counts(call: dict) -> dict[str, int] | None:
    counts: dict[str, int] = {}
    for field in _CALIBRATION_FIELDS:
        value = call.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        counts[field] = value
    return counts


def _processing_observatory(calls: list[dict]) -> dict:
    active: list[float] = []
    recordings: list[float] = []
    for call in calls:
        if call.get("processingStatus") == "Deleting":
            continue
        seconds = _plain_number(call.get("activeSeconds"))
        if seconds is not None and seconds >= 0:
            active.append(seconds)
        duration = _plain_number(call.get("recordingDurationSeconds"))
        if duration is not None and duration >= 0:
            recordings.append(duration)
    return {
        "measuredCallCount": len(active),
        "averageActiveSeconds": _average(active),
        "recordingMeasuredCallCount": len(recordings),
        "averageRecordingDurationSeconds": _average(recordings),
        "nfr10ThresholdSeconds": NFR10_ACTIVE_SECONDS,
        "nfr10ExceededCount": sum(1 for seconds in active if seconds > NFR10_ACTIVE_SECONDS),
    }


def _plain_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _average(scores: list[float]) -> float | None:
    if not scores:
        return None
    return sum(scores) / len(scores)


def _representative_rows(
    representatives: list[dict],
    eligible: list[dict],
    company_calls: list[dict],
) -> list[dict]:
    rows: list[dict] = []
    ordered = sorted(
        representatives,
        key=lambda item: item.get("representativeId") or "",
    )
    for representative in ordered:
        representative_id = representative.get("representativeId")
        name = representative.get("name")
        if not isinstance(representative_id, str) or not isinstance(name, str):
            continue
        owned = [
            call for call in eligible if call.get("representativeId") == representative_id
        ]
        csat_calls = [
            call
            for call in company_calls
            if call.get("representativeId") == representative_id
        ]
        rows.append(
            {
                "representativeId": representative_id,
                "name": name,
                "eligibleCallCount": len(owned),
                "average": _average([_score(call) for call in owned]),
                **_csat_metrics(csat_calls),
            }
        )
    return rows


def _csat_metrics(calls: list[dict]) -> dict:
    weighted = 0.0
    votes = 0
    rated = 0
    mismatches = 0
    for call in calls:
        if call.get("processingStatus") == "Deleting":
            continue
        contribution = _csat_contribution(call)
        if contribution is None:
            continue
        score, count, mismatch = contribution
        weighted += score * count
        votes += count
        rated += 1
        if mismatch:
            mismatches += 1
    return {
        "csatAverage": None if votes == 0 else weighted / votes,
        "csatVoteCount": votes,
        "csatRatedCallCount": rated,
        "csatMismatchCount": mismatches,
    }


def _csat_contribution(call: dict) -> tuple[float, int, bool] | None:
    count = call.get("csatCount")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        return None
    score = call.get("csatScore")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    return (float(score), count, call.get("csatMismatchFlag") is True)


def _call_points(calls: list[dict]) -> list[dict]:
    points: list[dict] = []
    for call in calls:
        call_id = call.get("callId")
        call_date = call.get("callDate")
        representative_id = call.get("representativeId")
        score = _score(call)
        if (
            not isinstance(call_id, str)
            or not isinstance(call_date, str)
            or not isinstance(representative_id, str)
            or score is None
        ):
            continue
        points.append(
            {
                "callId": call_id,
                "representativeId": representative_id,
                "callDate": call_date,
                "currentScore": score,
            }
        )
    points.sort(key=lambda item: (item["callDate"], item["callId"]))
    return points


def _criteria(calls: list[dict]) -> list[dict]:
    grouped: dict[tuple[str, int], list[str]] = {}
    for call in calls:
        evaluation = call.get("evaluation")
        if not isinstance(evaluation, dict):
            continue
        items = evaluation.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            question_id = item.get("questionId")
            version = item.get("questionVersion")
            if not isinstance(question_id, str) or not question_id:
                continue
            if isinstance(version, bool) or not isinstance(version, int):
                continue
            answer = effective_answer(
                item.get("aiAnswer") if isinstance(item.get("aiAnswer"), str) else "",
                item.get("reviewerDecision")
                if item.get("reviewerDecision") in {YES, NO}
                else None,
            )
            if answer not in {YES, NO}:
                continue
            grouped.setdefault((question_id, version), []).append(answer)
    criteria: list[dict] = []
    for question_id, version in sorted(grouped):
        answers = grouped[(question_id, version)]
        yes_count = sum(answer == YES for answer in answers)
        criteria.append(
            {
                "questionId": question_id,
                "version": version,
                "label": f"{question_id} / v{version}",
                "success": (yes_count / len(answers)) * 100,
            }
        )
    return criteria
