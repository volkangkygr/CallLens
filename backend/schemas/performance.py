from pydantic import BaseModel


class PerformanceRepresentative(BaseModel):
    representativeId: str
    name: str
    eligibleCallCount: int
    average: float | None = None


class PerformanceCallPoint(BaseModel):
    callId: str
    representativeId: str
    callDate: str
    currentScore: float


class PerformanceCriterion(BaseModel):
    questionId: str
    version: int
    label: str
    success: float | None = None


class PerformanceResponse(BaseModel):
    companyAverage: float | None = None
    companyEligibleCallCount: int
    selectedRepresentativeId: str | None = None
    representatives: list[PerformanceRepresentative]
    calls: list[PerformanceCallPoint]
    criteria: list[PerformanceCriterion]
