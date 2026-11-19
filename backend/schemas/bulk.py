from pydantic import BaseModel


class BulkFileResult(BaseModel):
    filename: str
    accepted: bool
    detail: str | None = None
    callId: str | None = None


class BulkUploadResponse(BaseModel):
    queued: list[BulkFileResult]
    rejected: list[BulkFileResult]
