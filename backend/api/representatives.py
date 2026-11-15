import logging

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_current_reviewer
from schemas.auth import MeResponse
from schemas.calls import RepresentativeResponse
from services.calls import list_representatives

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/representatives", tags=["representatives"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."


@router.get("", response_model=list[RepresentativeResponse])
async def get_representatives(
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> list[RepresentativeResponse]:
    try:
        return list_representatives(reviewer.companyId)
    except Exception:
        logger.error("errorCategory=representative_list_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
