from pydantic import BaseModel, ConfigDict


class RepresentativeCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fullName: str = ""
    employeeCode: str | None = None


class RepresentativeUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fullName: str | None = None
    employeeCode: str | None = None
    isActive: bool | None = None


class RepresentativeResponse(BaseModel):
    id: str
    representativeId: str
    companyId: str
    name: str
    fullName: str
    employeeCode: str | None = None
    isActive: bool = True
    createdAt: str | None = None
    callCount: int = 0
    averageScore: float | None = None
