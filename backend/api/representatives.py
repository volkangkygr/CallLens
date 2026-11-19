import logging

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_current_reviewer
from schemas.auth import MeResponse
from schemas.coaching import CoachingSummaryResponse
from schemas.representative import RepresentativeCreate, RepresentativeResponse, RepresentativeUpdate
from services.coaching_summary import CoachingUnavailable, create_coaching_summary
from services.representatives import (
    RepresentativeRejected,
    create_representative,
    list_managed_representatives,
    update_representative,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/representatives", tags=["representatives"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."


@router.get("", response_model=list[RepresentativeResponse])
async def get_representatives(
    active_only: bool = False,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> list[RepresentativeResponse]:
    try:
        return list_managed_representatives(reviewer.companyId, active_only)
    except Exception:
        logger.error("errorCategory=representative_list_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("", response_model=RepresentativeResponse, status_code=201)
async def post_representative(
    body: RepresentativeCreate,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> RepresentativeResponse:
    try:
        return create_representative(reviewer.companyId, body.fullName, body.employeeCode)
    except RepresentativeRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("errorCategory=representative_create_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("/{rep_id}/coaching-summary", response_model=CoachingSummaryResponse)
async def post_coaching_summary(
    rep_id: str,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> CoachingSummaryResponse:
    try:
        return create_coaching_summary(reviewer.companyId, rep_id)
    except RepresentativeRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except CoachingUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except Exception:
        logger.error("errorCategory=coaching_summary_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.patch("/{rep_id}", response_model=RepresentativeResponse)
async def patch_representative(
    rep_id: str,
    body: RepresentativeUpdate,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> RepresentativeResponse:
    fields = body.model_fields_set
    try:
        return update_representative(
            reviewer.companyId,
            rep_id,
            body.fullName if "fullName" in fields else None,
            body.employeeCode,
            "employeeCode" in fields,
            body.isActive if "isActive" in fields else None,
        )
    except RepresentativeRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("errorCategory=representative_update_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
