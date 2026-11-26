import asyncio

from core.config import settings

_wake = asyncio.Event()


def worker_idle_seconds() -> float:
    return max(1.0, float(settings.worker_idle_seconds))


def request_worker_wake() -> None:
    _wake.set()


def consume_worker_wake() -> bool:
    if not _wake.is_set():
        return False
    _wake.clear()
    return True


def worker_wake_event() -> asyncio.Event:
    return _wake


def clear_worker_wake() -> None:
    _wake.clear()
