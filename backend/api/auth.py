from fastapi import APIRouter, Depends

from api.deps import get_current_reviewer
from schemas.auth import MeResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/me", response_model=MeResponse)
async def me(reviewer: MeResponse = Depends(get_current_reviewer)) -> MeResponse:
    return reviewer
