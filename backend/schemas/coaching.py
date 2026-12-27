from typing import Literal

from pydantic import BaseModel, Field


class CoachingCriterionStat(BaseModel):
    shortLabel: str
    yesCount: int
    noCount: int
    callCount: int
    tone: Literal["growth", "strength", "neutral"]
    sampleCallIds: list[str] = Field(default_factory=list)
    fullTitle: str | None = None


class CoachingActionItem(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    detail: str = Field(min_length=20, max_length=400)
    examplePhrase: str = Field(min_length=15, max_length=320)
    relatedCallIds: list[str] = Field(default_factory=list, max_length=4)
    failCount: int | None = None


class CoachingModelOutput(BaseModel):
    diagnosis: str = Field(min_length=20, max_length=420)
    weeklyGoal: str = Field(min_length=15, max_length=280)
    actions: list[CoachingActionItem] = Field(min_length=2, max_length=3)


class CoachingSummaryResponse(BaseModel):
    representativeId: str
    coachingSummary: str
    coachingSourceCallIds: list[str]
    cached: bool
    noticeKind: Literal["none", "no_finals", "no_signal", "strong_performance"] = "none"
    diagnosis: str | None = None
    weeklyGoal: str | None = None
    actions: list[CoachingActionItem] = Field(default_factory=list)
    stats: list[CoachingCriterionStat] = Field(default_factory=list)
    planVersion: int = 4