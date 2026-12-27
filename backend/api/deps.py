import logging

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth
from google.api_core.exceptions import ResourceExhausted

from core.firebase import init_firebase
from repositories.reviewers import find_reviewer_by_uid
from schemas.auth import MeResponse

logger = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)
_UNAUTHENTICATED = "Oturum doğrulanamadı. Lütfen tekrar giriş yapın."


async def get_current_reviewer(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> MeResponse:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail=_UNAUTHENTICATED)
    init_firebase()
    try:
        decoded = auth.verify_id_token(credentials.credentials)
    except Exception:
        logger.error("errorCategory=auth_failed")
        raise HTTPException(status_code=401, detail=_UNAUTHENTICATED) from None
    uid = decoded.get("uid")
    if not isinstance(uid, str) or not uid:
        logger.error("errorCategory=auth_failed")
        raise HTTPException(status_code=401, detail=_UNAUTHENTICATED)
    try:
        reviewer = find_reviewer_by_uid(uid)
    except ResourceExhausted:
        logger.error("errorCategory=reviewer_lookup_failed firestore=quota_exceeded")
        raise HTTPException(
            status_code=503,
            detail="Veritabanı kotası doldu. Lütfen bir süre sonra tekrar deneyin.",
        ) from None
    except Exception as exc:
        logger.error(
            "errorCategory=reviewer_lookup_failed exc=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="İşlem tamamlanamadı. Lütfen tekrar deneyin.",
        ) from None
    if reviewer is None:
        logger.error("errorCategory=reviewer_not_found")
        raise HTTPException(status_code=403, detail="Bu hesap bir şirkete bağlı değil.")
    email = decoded.get("email")
    if isinstance(email, str) and email:
        reviewer["email"] = email
    return MeResponse.model_validate(reviewer)
