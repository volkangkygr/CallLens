from services.audio_files import (
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    MSG_DURATION,
    MSG_FILE,
    MSG_SIZE,
    UploadRejected,
    extension_from_filename,
)


def metadata_rejection(
    filename: str | None,
    size_bytes: int | None,
    duration_seconds: float | None = None,
) -> str | None:
    try:
        extension_from_filename(filename)
    except UploadRejected as error:
        return error.detail
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes <= 0:
        return MSG_FILE
    if size_bytes > MAX_AUDIO_BYTES:
        return MSG_SIZE
    if duration_seconds is None:
        return None
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)):
        return MSG_FILE
    if float(duration_seconds) > MAX_AUDIO_SECONDS:
        return MSG_DURATION
    return None


def partition_upload_metadata(items: list[dict]) -> tuple[list[dict], list[dict]]:
    queued: list[dict] = []
    rejected: list[dict] = []
    for item in items:
        filename = item.get("filename")
        label = filename.strip() if isinstance(filename, str) and filename.strip() else "dosya"
        detail = metadata_rejection(
            filename if isinstance(filename, str) else None,
            item.get("sizeBytes"),
            item.get("durationSeconds"),
        )
        if detail is None:
            queued.append({"filename": label, "accepted": True, "detail": None})
        else:
            rejected.append({"filename": label, "accepted": False, "detail": detail})
    return queued, rejected
