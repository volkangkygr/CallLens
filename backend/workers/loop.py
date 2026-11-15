import asyncio
import contextlib
import logging
import threading
from uuid import uuid4

from repositories.tasks import claim_speech_task, touch_task
from services.processing import process_claimed

logger = logging.getLogger(__name__)

_POLL_SECONDS = 2
_HEARTBEAT_SECONDS = 30
_CLAIM_BACKOFF_SECONDS = 15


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
            await _wait(stop, _CLAIM_BACKOFF_SECONDS)
            continue
        claim_failed = False
        if work is None:
            await _wait(stop, _POLL_SECONDS)
            continue
        await _run_speech(stop, work)
        await _wait(stop, _POLL_SECONDS)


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
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        return
