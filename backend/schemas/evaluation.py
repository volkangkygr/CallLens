from typing import Literal, NamedTuple

from pydantic import BaseModel, Field


class EvidenceQuote(BaseModel):
    segmentId: str
    quote: str


class SpeakerRoleAssignment(BaseModel):
    speakerLabel: str
    role: Literal["Customer", "Representative", "Unresolved"]


class QuestionResult(BaseModel):
    questionId: str
    aiAnswer: Literal["Yes", "No", "Unresolved"]
    explanation: str = Field(
        description="Tek Türkçe cümle, en fazla 15 kelime, kanıta dayalı, alıntıyı tekrar etmez"
    )
    evidence: list[EvidenceQuote] = Field(default_factory=list)
    uncertaintyFlag: bool
    reviewReason: str = ""


class ModelEvaluation(BaseModel):
    speakerRoles: list[SpeakerRoleAssignment]
    items: list[QuestionResult]


class PreparedItem(NamedTuple):
    question_id: str
    question_version: int
    ai_answer: str
    explanation: str
    evidence: tuple[tuple[str, str], ...]
    uncertainty_flag: bool
    review_reason: str | None


class PreparedEvaluation(NamedTuple):
    speaker_roles: dict[str, str]
    items: tuple[PreparedItem, ...]
    original_score: float | None
    current_score: float | None
    status: str
