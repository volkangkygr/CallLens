from pydantic import BaseModel


class CsatPublicResponse(BaseModel):
    callId: str
    callDate: str | None = None


class CsatVoteWrite(BaseModel):
    score: int | None = None
    comment: str | None = None


class CsatLinkResponse(BaseModel):
    csatToken: str
