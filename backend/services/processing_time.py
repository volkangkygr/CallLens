from datetime import datetime, timezone


def processing_durations(
    accepted_at: datetime | None,
    speech_started_at: datetime | None,
    finished_at: datetime,
) -> dict[str, float]:
    queue_wait = _seconds_between(accepted_at, speech_started_at)
    active = _seconds_between(speech_started_at, finished_at)
    end_to_end = _seconds_between(accepted_at, finished_at)
    durations: dict[str, float] = {}
    if queue_wait is not None:
        durations["queueWaitSeconds"] = queue_wait
    if active is not None:
        durations["activeSeconds"] = active
    if end_to_end is not None:
        durations["endToEndSeconds"] = end_to_end
    return durations


DURATION_FIELDS = ("queueWaitSeconds", "activeSeconds", "endToEndSeconds")
NFR10_ACTIVE_SECONDS = 900


def call_duration_update(durations: dict | None) -> dict[str, float | None]:
    source = durations if isinstance(durations, dict) else {}
    update: dict[str, float | None] = {field: None for field in DURATION_FIELDS}
    for field in DURATION_FIELDS:
        value = source.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            continue
        update[field] = float(value)
    return update


def cleared_duration_update() -> dict[str, None]:
    return {field: None for field in DURATION_FIELDS}


def _seconds_between(start: datetime | None, end: datetime | None) -> float | None:
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return None
    start_utc = _aware(start)
    end_utc = _aware(end)
    elapsed = (end_utc - start_utc).total_seconds()
    if elapsed < 0:
        return None
    return elapsed


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
