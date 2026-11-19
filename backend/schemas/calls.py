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
    csatScore: float | None = None
    csatCount: int = 0
    csatLastScore: int | None = None
    csatLastComment: str | None = None
    csatUpdatedAt: str | None = None
    csatMismatchFlag: bool = False
