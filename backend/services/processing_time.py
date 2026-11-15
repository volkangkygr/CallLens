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
