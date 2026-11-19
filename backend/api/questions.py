import logging

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_current_reviewer
from schemas.auth import MeResponse
from schemas.questions import QuestionResponse, QuestionWrite
from services.questions import (
    BlankQuestionError,
    QuestionNotFoundError,
    create_question,
    list_questions,
    update_question,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/questions", tags=["questions"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."
_BLANK = "Soru metni boş olamaz."
_MISSING = "Soru bulunamadı."


@router.get("", response_model=list[QuestionResponse])
async def get_questions(
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> list[QuestionResponse]:
    try:
        return list_questions(reviewer.companyId)
    except Exception:
        logger.error("errorCategory=question_list_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("", response_model=QuestionResponse, status_code=201)
async def post_question(
    body: QuestionWrite,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> QuestionResponse:
    try:
        return create_question(reviewer.companyId, body.text, body.knockout)
    except BlankQuestionError:
        raise HTTPException(status_code=422, detail=_BLANK) from None
    except Exception:
        logger.error("errorCategory=question_create_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.put("/{question_id}", response_model=QuestionResponse)
async def put_question(
    question_id: str,
    body: QuestionWrite,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> QuestionResponse:
    try:
        return update_question(reviewer.companyId, question_id, body.text, body.knockout)
    except BlankQuestionError:
        raise HTTPException(status_code=422, detail=_BLANK) from None
    except QuestionNotFoundError:
        raise HTTPException(status_code=404, detail=_MISSING) from None
    except Exception:
        logger.error("errorCategory=question_update_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
