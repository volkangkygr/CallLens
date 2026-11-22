import logging
import time

from repositories.csat import (
    CsatStoreError,
    issue_csat_token,
    public_call_brief,
    reset_call_csat,
    submit_csat_vote,
)
from schemas.csat import CsatLinkResponse, CsatPublicResponse, CsatVoteWrite
from schemas.review import CallDetailResponse
from services.calls import CallNotFoundError
from services.review import get_call_detail
from services.csat_rules import (
    CsatRuleError,
    allow_vote_attempt,
    clean_comment,
    clean_stars,
    csat_log_fields,
)

logger = logging.getLogger(__name__)

MSG_MISSING = "Değerlendirme bağlantısı bulunamadı."
MSG_SCORE = "Puan 1 ile 5 arasında olmalıdır."
MSG_COMMENT = "Yorum en fazla 200 karakter olabilir."
MSG_CAP = "Bu çağrı için müşteri değerlendirme sınırı doldu."
MSG_RATE = "Çok fazla deneme yapıldı. Bir süre sonra tekrar deneyin."

_attempts: dict[str, list[float]] = {}


class CsatRejected(Exception):
    def __init__(self, detail: str, status_code: int) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


def create_csat_link(company_id: str, call_id: str) -> CsatLinkResponse:
    try:
        token = issue_csat_token(company_id, call_id)
    except CsatStoreError as error:
        if error.reason == "missing":
            raise CallNotFoundError from None
        raise
    return CsatLinkResponse(csatToken=token)


def reset_csat(company_id: str, call_id: str) -> CallDetailResponse:
    try:
        reset_call_csat(company_id, call_id)
    except CsatStoreError as error:
        if error.reason == "missing":
            raise CallNotFoundError from None
        raise
    _log(call_id, "votes_reset", None)
    return get_call_detail(company_id, call_id)


def read_public_csat(token: str) -> CsatPublicResponse:
    brief = public_call_brief(token)
    if brief is None:
        _log(None, "vote_rejected", "not_found")
        raise CsatRejected(MSG_MISSING, 404)
    return CsatPublicResponse(callId=brief["callId"], callDate=brief["callDate"])


def submit_public_csat(token: str, body: CsatVoteWrite) -> CsatPublicResponse:
    if not allow_vote_attempt(token, time.monotonic(), _attempts):
        _log(None, "vote_rejected", "rate_limited")
        raise CsatRejected(MSG_RATE, 429)
    try:
        stars = clean_stars(body.score)
        comment = clean_comment(body.comment)
    except CsatRuleError as error:
        _log(None, "vote_rejected", error.reason)
        if error.reason == "comment":
            raise CsatRejected(MSG_COMMENT, 422) from None
        raise CsatRejected(MSG_SCORE, 422) from None
    try:
        call_id = submit_csat_vote(token, stars, comment)
    except CsatStoreError as error:
        if error.reason == "cap":
            _log(None, "vote_rejected", "cap")
            raise CsatRejected(MSG_CAP, 422) from None
        _log(None, "vote_rejected", "not_found")
        raise CsatRejected(MSG_MISSING, 404) from None
    _log(call_id, "vote_accepted", None)
    return CsatPublicResponse(callId=call_id)


def _log(call_id: str | None, event: str, error_category: str | None) -> None:
    fields = csat_log_fields(call_id, event, error_category)
    parts = [f"{key}={value}" for key, value in fields.items()]
    logger.info(" ".join(parts))
