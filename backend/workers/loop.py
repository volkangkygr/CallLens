import asyncio
import contextlib
import logging
import threading
from uuid import uuid4

from core.config import settings
from repositories.tasks import claim_speech_task, touch_task
from services.processing import process_claimed
from workers.wake import clear_worker_wake, consume_worker_wake, worker_idle_seconds, worker_wake_event

logger = logging.getLogger(__name__)

_HEARTBEAT_SECONDS = 30


async def run_worker(stop: asyncio.Event) -> None:
    owner_id = uuid4().hex
    claim_failed = False
    while not stop.is_set():
        try:
            work = await asyncio.to_thread(claim_speech_task, owner_id)
        except Exception:
            if not claim_failed:
                logger.error("stage=claim errorCategory=task_claim_failed")
                claim_failed = True
            await _wait(stop, settings.worker_claim_backoff_seconds)
            continue
        claim_failed = False
        if work is None:
            if consume_worker_wake():
                continue
            await _wait(stop, worker_idle_seconds())
            continue
        clear_worker_wake()
        await _run_speech(stop, work)


async def _run_speech(stop: asyncio.Event, work) -> None:
    heartbeat = asyncio.create_task(_heartbeat(stop, work))
    thread = threading.Thread(
        target=process_claimed,
        args=(work,),
        name="calllens-speech",
        daemon=True,
    )
    thread.start()
    try:
        while thread.is_alive():
            if stop.is_set():
                return
            await asyncio.sleep(0.5)
    finally:
        heartbeat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat


async def _heartbeat(stop: asyncio.Event, work) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=_HEARTBEAT_SECONDS)
            return
        except TimeoutError:
            pass
        try:
            await asyncio.to_thread(touch_task, work.task_id, work.owner_id)
        except Exception:
            logger.error(
                "callId=%s taskId=%s stage=%s errorCategory=%s",
                work.call_id,
                work.task_id,
                work.stage,
                "task_heartbeat_failed",
            )


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    sleep_task = asyncio.create_task(asyncio.sleep(seconds))
    stop_task = asyncio.create_task(stop.wait())
    wake_task = asyncio.create_task(worker_wake_event().wait())
    try:
        await asyncio.wait(
            {sleep_task, stop_task, wake_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
    finally:
        sleep_task.cancel()
        stop_task.cancel()
        wake_task.cancel()
        clear_worker_wake()
