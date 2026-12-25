from typing import Literal

from pydantic import BaseModel


class EvidenceResponse(BaseModel):
    segmentId: str
    quote: str


class TranscriptCorrectionResponse(BaseModel):
    segmentId: str
    original: str
    corrected: str
    reason: str = ""


class SegmentResponse(BaseModel):
    segmentId: str
    order: int
    speakerLabel: str
    startTime: float
    endTime: float
    text: str


class QuestionSnapshotResponse(BaseModel):
    questionId: str
    text: str
    version: int
    knockout: bool = False


class EvaluationItemResponse(BaseModel):
    questionId: str
    questionVersion: int
    questionText: str
    aiAnswer: Literal["Yes", "No", "Unresolved"]
    explanation: str
    evidence: list[EvidenceResponse]
    uncertaintyFlag: bool
    uncertaintyCode: str | None = None
    reviewReason: str | None = None
    reviewerDecision: Literal["Yes", "No"] | None = None
    decidedBy: str | None = None
    decidedAt: str | None = None
    overrideReason: str | None = None


class SpeakerShareResponse(BaseModel):
    speakerLabel: str
    seconds: float
    share: float


class NoteResponse(BaseModel):
    noteId: str
    content: str
    authorId: str
    authorEmail: str
    createdAt: str | None = None


class CallDetailResponse(BaseModel):
    callId: str
    representativeId: str
    representativeName: str
    callDate: str
    processingStatus: str
    processingStage: str | None = None
    errorMessage: str | None = None
    roleRevision: int
    speakerRoles: dict[str, str]
    evaluationStatus: str | None = None
    currentScore: float | None = None
    originalScore: float | None = None
    aiScore: float | None = None
    finalScore: float | None = None
    isManuallyOverridden: bool = False
    lastOverriddenBy: str | None = None
    lastOverriddenAt: str | None = None
    csatToken: str | None = None
    csatScore: float | None = None
    csatCount: int = 0
    csatLastScore: int | None = None
    csatLastComment: str | None = None
    csatUpdatedAt: str | None = None
    csatMismatchFlag: bool = False
    knockoutFailed: bool = False
    sentiment: Literal["positive", "neutral", "negative", "angry"] | None = None
    escalationRisk: bool = False
    representativeTalkSeconds: float | None = None
    customerTalkSeconds: float | None = None
    overlapSeconds: float | None = None
    silenceSeconds: float | None = None
    longestSilenceSeconds: float | None = None
    firstResponseSeconds: float | None = None
    turnCount: int | None = None
    speakerShares: list[SpeakerShareResponse] | None = None
    csatComments: list[str] = []
    segments: list[SegmentResponse]
    transcriptCorrections: list[TranscriptCorrectionResponse] = []
    questions: list[QuestionSnapshotResponse]
    items: list[EvaluationItemResponse]
    notes: list[NoteResponse]
    hasEvaluation: bool


class DecisionWrite(BaseModel):
    reviewerDecision: Literal["Yes", "No"]
    overrideReason: str | None = None


class RevertWrite(BaseModel):
    questionId: str | None = None


class SpeakerRoleWrite(BaseModel):
    speakerLabel: str
    role: Literal["Customer", "Representative"]


class RolesWrite(BaseModel):
    assignments: list[SpeakerRoleWrite]


class NoteWrite(BaseModel):
    content: str
