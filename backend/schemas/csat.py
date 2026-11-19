from pydantic import BaseModel


class CsatPublicResponse(BaseModel):
    callId: str


class CsatVoteWrite(BaseModel):
    score: int | None = None
    comment: str | None = None


class CsatLinkResponse(BaseModel):
    csatToken: str
