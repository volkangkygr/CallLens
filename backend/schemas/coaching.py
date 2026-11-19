from pydantic import BaseModel, Field


class CoachingActions(BaseModel):
    actions: list[str] = Field(min_length=3, max_length=4)


class CoachingSummaryResponse(BaseModel):
    representativeId: str
    coachingSummary: str
    actions: list[str]
    coachingSourceCallIds: list[str]
    cached: bool
