from repositories.questions import (
    create_question_record,
    list_question_records,
    update_question_record,
)
from schemas.questions import QuestionResponse


class BlankQuestionError(Exception):
    pass


class QuestionNotFoundError(Exception):
    pass


def _clean_text(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise BlankQuestionError
    return cleaned


def list_questions(company_id: str) -> list[QuestionResponse]:
    return [
        QuestionResponse.model_validate(item)
        for item in list_question_records(company_id)
    ]


def create_question(company_id: str, text: str, knockout: bool = False) -> QuestionResponse:
    cleaned = _clean_text(text)
    return QuestionResponse.model_validate(
        create_question_record(company_id, cleaned, knockout is True)
    )


def update_question(
    company_id: str,
    question_id: str,
    text: str,
    knockout: bool = False,
) -> QuestionResponse:
    cleaned = _clean_text(text)
    updated = update_question_record(company_id, question_id, cleaned, knockout is True)
    if updated is None:
        raise QuestionNotFoundError
    return QuestionResponse.model_validate(updated)
