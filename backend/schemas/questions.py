from pydantic import BaseModel, ConfigDict


class QuestionWrite(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""
    knockout: bool = False


class QuestionResponse(BaseModel):
    questionId: str
    text: str
    currentVersion: int
    knockout: bool = False
