from pydantic import BaseModel


class PerformanceRepresentative(BaseModel):
    representativeId: str
    name: str
    eligibleCallCount: int
    average: float | None = None
    csatAverage: float | None = None
    csatVoteCount: int = 0
    csatRatedCallCount: int = 0
    csatMismatchCount: int = 0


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
    companyCsatAverage: float | None = None
    companyCsatVoteCount: int = 0
    companyCsatRatedCallCount: int = 0
    companyCsatMismatchCount: int = 0
    calibrationCallCount: int = 0
    decisionAgreementRate: float | None = None
    changedItemCount: int = 0
    averageScoreDeviation: float | None = None
    measuredCallCount: int = 0
    averageActiveSeconds: float | None = None
    recordingMeasuredCallCount: int = 0
    averageRecordingDurationSeconds: float | None = None
    nfr10ThresholdSeconds: int = 900
    nfr10ExceededCount: int = 0
    selectedRepresentativeId: str | None = None
    representatives: list[PerformanceRepresentative]
    calls: list[PerformanceCallPoint]
    criteria: list[PerformanceCriterion]
    criteriaIncluded: bool = True
