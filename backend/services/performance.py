from services.scoring import effective_answer

YES = "Yes"
NO = "No"


class RepresentativeNotFound(Exception):
    pass


def build_performance(
    company_id: str,
    calls: list[dict],
    representatives: list[dict],
    representative_id: str | None,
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
    eligible = [call for call in company_calls if _eligible(call)]
    selected = eligible
    if representative_id is not None:
        selected = [
            call for call in eligible if call.get("representativeId") == representative_id
        ]
    return {
        "companyAverage": _average([_score(call) for call in eligible]),
        "companyEligibleCallCount": len(eligible),
        "selectedRepresentativeId": representative_id,
        "representatives": _representative_rows(company_representatives, eligible),
        "calls": _call_points(selected),
        "criteria": _criteria(selected),
    }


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


def _average(scores: list[float]) -> float | None:
    if not scores:
        return None
    return sum(scores) / len(scores)


def _representative_rows(representatives: list[dict], eligible: list[dict]) -> list[dict]:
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
        rows.append(
            {
                "representativeId": representative_id,
                "name": name,
                "eligibleCallCount": len(owned),
                "average": _average([_score(call) for call in owned]),
            }
        )
    return rows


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
