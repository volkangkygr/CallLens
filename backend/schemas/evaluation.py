from typing import Literal, NamedTuple

from pydantic import BaseModel, Field, field_validator

SENTIMENTS = {"positive", "neutral", "negative", "angry"}


class EvidenceQuote(BaseModel):
    segmentId: str
    quote: str


class SpeakerRoleAssignment(BaseModel):
    speakerLabel: str
    role: Literal["Customer", "Representative", "Unresolved"]


class TranscriptCorrection(BaseModel):
    segmentId: str
    original: str = Field(description="segment metninde birebir alt dize")
    corrected: str = Field(description="bağlama göre düzeltilmiş ifade")
    reason: str = Field(default="", description="Kısa Türkçe gerekçe")


class TranscriptCorrectionsOutput(BaseModel):
    transcriptCorrections: list[TranscriptCorrection] = Field(default_factory=list)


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
    transcriptCorrections: list[TranscriptCorrection] = Field(default_factory=list)
    items: list[QuestionResult]
    sentiment: Literal["positive", "neutral", "negative", "angry"] | None = None
    escalationRisk: bool = False

    @field_validator("sentiment", mode="before")
    @classmethod
    def _optional_sentiment(cls, value: object) -> object:
        if value is None or value == "":
            return None
        if isinstance(value, str) and value in SENTIMENTS:
            return value
        return None

    @field_validator("escalationRisk", mode="before")
    @classmethod
    def _optional_escalation(cls, value: object) -> bool:
        return value is True


class PreparedTranscriptCorrection(NamedTuple):
    segment_id: str
    original: str
    corrected: str
    reason: str


class PreparedItem(NamedTuple):
    question_id: str
    question_version: int
    ai_answer: str
    explanation: str
    evidence: tuple[tuple[str, str], ...]
    uncertainty_flag: bool
    review_reason: str | None
    uncertainty_code: str | None = None


class PreparedEvaluation(NamedTuple):
    speaker_roles: dict[str, str]
    items: tuple[PreparedItem, ...]
    original_score: float | None
    current_score: float | None
    status: str
    sentiment: str | None = None
    escalation_risk: bool = False
    knockout_failed: bool = False
    evaluation_model: str = ""
    evaluation_fallback_used: bool = False
    transcript_corrections: tuple[PreparedTranscriptCorrection, ...] = ()
