from typing import NamedTuple

YES = "Yes"
NO = "No"
ANSWERED = {YES, NO}


class ScoredItem(NamedTuple):
    ai_answer: str
    reviewer_decision: str | None
    uncertainty_flag: bool


class KnockoutItem(NamedTuple):
    knockout: bool
    ai_answer: str
    reviewer_decision: str | None


def effective_answer(ai_answer: str, reviewer_decision: str | None) -> str | None:
    if reviewer_decision in ANSWERED:
        return reviewer_decision
    if ai_answer in ANSWERED:
        return ai_answer
    return None


def score_answers(answers: list[str]) -> float | None:
    answered = [answer for answer in answers if answer in ANSWERED]
    if not answered:
        return None
    yes_count = sum(answer == YES for answer in answered)
    return (yes_count / len(answered)) * 100


def original_score(items: list[ScoredItem]) -> float | None:
    return score_answers([item.ai_answer for item in items])


def current_score(items: list[ScoredItem]) -> float | None:
    effective = [
        answer
        for answer in (
            effective_answer(item.ai_answer, item.reviewer_decision) for item in items
        )
        if answer is not None
    ]
    return score_answers(effective)


def knockout_failed(items: list[KnockoutItem]) -> bool:
    for item in items:
        if item.knockout is not True:
            continue
        if effective_answer(item.ai_answer, item.reviewer_decision) == NO:
            return True
    return False


def calibration_counts(items: list[ScoredItem]) -> dict[str, int]:
    ai_yes_no = 0
    overrides = 0
    uncertainty = 0
    human_resolved = 0
    for item in items:
        if item.ai_answer in ANSWERED:
            ai_yes_no += 1
            if item.reviewer_decision in ANSWERED and item.reviewer_decision != item.ai_answer:
                overrides += 1
        elif item.reviewer_decision in ANSWERED:
            human_resolved += 1
        if item.uncertainty_flag:
            uncertainty += 1
    return {
        "aiYesNoCount": ai_yes_no,
        "reviewerOverrideCount": overrides,
        "uncertaintyCount": uncertainty,
        "humanResolvedCount": human_resolved,
    }


def cleared_calibration() -> dict[str, None]:
    return {
        "aiYesNoCount": None,
        "reviewerOverrideCount": None,
        "uncertaintyCount": None,
        "humanResolvedCount": None,
    }


def evaluation_status(items: list[ScoredItem]) -> str:
    if not items:
        return "Provisional"
    for item in items:
        answer = effective_answer(item.ai_answer, item.reviewer_decision)
        review_open = item.uncertainty_flag and item.reviewer_decision not in ANSWERED
        if answer not in ANSWERED or review_open:
            return "Provisional"
    return "Final"
