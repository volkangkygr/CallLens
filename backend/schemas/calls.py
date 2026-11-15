from pydantic import BaseModel


class RepresentativeResponse(BaseModel):
    representativeId: str
    name: str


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
