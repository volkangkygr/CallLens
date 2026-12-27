import asyncio
import unittest

from workers.loop import _wait
from workers.wake import clear_worker_wake, request_worker_wake


class WorkerIdleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        clear_worker_wake()

    async def test_idle_wait_wakes_on_upload_before_sleep_elapses(self):
        stop = asyncio.Event()
        started = asyncio.get_running_loop().time()

        async def wake_soon():
            await asyncio.sleep(0.05)
            request_worker_wake()

        await asyncio.gather(_wait(stop, 10), wake_soon())
        elapsed = asyncio.get_running_loop().time() - started
        self.assertLess(elapsed, 2)
