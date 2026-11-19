import asyncio

_wake = asyncio.Event()
IDLE_SECONDS = 10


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
