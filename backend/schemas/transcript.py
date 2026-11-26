from pydantic import BaseModel, Field


class RefinedLine(BaseModel):
    id: int = Field(description="Kaynak segment id. Her id tam bir kez döner.")
    text: str


class RefinedTranscript(BaseModel):
    lines: list[RefinedLine]
