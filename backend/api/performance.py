import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_current_reviewer
from repositories.performance import load_company_performance
from schemas.auth import MeResponse
from schemas.performance import PerformanceResponse
from services.performance import (
    InvalidPerformanceDate,
    RepresentativeNotFound,
    build_performance,
    parse_performance_dates,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/performance", tags=["performance"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."
_MISSING = "Temsilci bulunamadı."
_BAD_DATE = "Tarih YYYY-MM-DD biçiminde olmalıdır."


@router.get("", response_model=PerformanceResponse)
async def get_performance(
    representativeId: str | None = None,
    includeCriteria: bool = True,
    date_from: Annotated[str | None, Query(alias="from")] = None,
    date_to: Annotated[str | None, Query(alias="to")] = None,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> PerformanceResponse:
    selected = representativeId.strip() if isinstance(representativeId, str) else ""
    try:
        start, end = parse_performance_dates(date_from, date_to)
        loaded = load_company_performance(
            reviewer.companyId,
            include_criteria=includeCriteria,
        )
        payload = build_performance(
            reviewer.companyId,
            loaded["calls"],
            loaded["representatives"],
            selected or None,
            date_from=start,
            date_to=end,
        )
        payload["criteriaIncluded"] = loaded.get("criteriaIncluded", True)
    except RepresentativeNotFound:
        raise HTTPException(status_code=404, detail=_MISSING) from None
    except InvalidPerformanceDate:
        raise HTTPException(status_code=422, detail=_BAD_DATE) from None
    except Exception:
        logger.error("errorCategory=performance_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
    return PerformanceResponse.model_validate(payload)
