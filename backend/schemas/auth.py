from pydantic import BaseModel


class MeResponse(BaseModel):
    uid: str
    email: str
    companyId: str
    companyName: str
