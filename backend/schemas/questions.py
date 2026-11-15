from pydantic import BaseModel, ConfigDict


class QuestionWrite(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""


class QuestionResponse(BaseModel):
    questionId: str
    text: str
    currentVersion: int
