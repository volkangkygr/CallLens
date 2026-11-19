import logging

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_current_reviewer
from repositories.performance import load_company_performance
from schemas.auth import MeResponse
from schemas.performance import PerformanceResponse
from services.performance import RepresentativeNotFound, build_performance

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/performance", tags=["performance"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."
_MISSING = "Temsilci bulunamadı."


@router.get("", response_model=PerformanceResponse)
async def get_performance(
    representativeId: str | None = None,
    includeCriteria: bool = True,
    reviewer: MeResponse = Depends(get_current_reviewer),
) -> PerformanceResponse:
    selected = representativeId.strip() if isinstance(representativeId, str) else ""
    try:
        loaded = load_company_performance(
            reviewer.companyId,
            include_criteria=includeCriteria,
        )
        payload = build_performance(
            reviewer.companyId,
            loaded["calls"],
            loaded["representatives"],
            selected or None,
        )
        payload["criteriaIncluded"] = loaded.get("criteriaIncluded", True)
    except RepresentativeNotFound:
        raise HTTPException(status_code=404, detail=_MISSING) from None
    except Exception:
        logger.error("errorCategory=performance_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
    return PerformanceResponse.model_validate(payload)
