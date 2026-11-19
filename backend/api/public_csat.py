import logging

from fastapi import APIRouter, Header, HTTPException

from schemas.csat import CsatPublicResponse, CsatVoteWrite
from services.csat import CsatRejected, read_public_csat, submit_public_csat

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/public/csat", tags=["public-csat"])
_UNAVAILABLE = "İşlem tamamlanamadı. Lütfen tekrar deneyin."


@router.get("", response_model=CsatPublicResponse)
async def get_public_csat(x_csat_token: str = Header(default="")) -> CsatPublicResponse:
    try:
        return read_public_csat(x_csat_token)
    except CsatRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("stage=csat event=vote_rejected errorCategory=public_read_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None


@router.post("", response_model=CsatPublicResponse)
async def post_public_csat(
    body: CsatVoteWrite,
    x_csat_token: str = Header(default=""),
) -> CsatPublicResponse:
    try:
        return submit_public_csat(x_csat_token, body)
    except CsatRejected as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from None
    except Exception:
        logger.error("stage=csat event=vote_rejected errorCategory=public_vote_failed")
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from None
