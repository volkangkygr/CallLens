from typing import Literal

from pydantic import BaseModel


class RepresentativeResponse(BaseModel):
    representativeId: str
    name: str


class CallSummaryResponse(BaseModel):
    callId: str
    processingStatus: str
    processingStage: str | None = None
    evaluationStatus: str | None = None
    currentScore: float | None = None
    csatScore: float | None = None
    csatCount: int = 0
    csatMismatchFlag: bool = False
    manualOverrideCount: int | None = None
    knockoutFailed: bool = False
    sentiment: Literal["positive", "neutral", "negative", "angry"] | None = None
    escalationRisk: bool = False


class CallResponse(BaseModel):
    callId: str
    representativeId: str
    representativeName: str
    callDate: str
    processingStatus: str
    processingStage: str | None = None
    errorMessage: str | None = None
    evaluationStatus: str | None = None
    currentScore: float | None = None
    originalScore: float | None = None
    aiScore: float | None = None
    finalScore: float | None = None
    isManuallyOverridden: bool = False
    manualOverrideCount: int | None = None
    csatScore: float | None = None
    csatCount: int = 0
    csatLastScore: int | None = None
    csatLastComment: str | None = None
    csatUpdatedAt: str | None = None
    csatMismatchFlag: bool = False
    knockoutFailed: bool = False
    sentiment: Literal["positive", "neutral", "negative", "angry"] | None = None
    escalationRisk: bool = False
