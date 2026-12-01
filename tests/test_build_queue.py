"""Unit test untuk antrean build asyncio, concurrency multi-user, dan rate limiting."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from database import Database
from services.build_queue import BuildQueueError, BuildQueueManager


class TestBuildQueue(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "queue.db")
        self.queue = BuildQueueManager(
            db=self.db,
            max_concurrent_builds=2,
            max_user_concurrent_builds=1,
            rate_limit_max=2,
            rate_limit_window_seconds=3600,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    async def test_multi_user_concurrent_builds_respected(self) -> None:
        active_peaks = []

        async def worker(uid: int) -> None:
            async with self.queue.acquire(uid):
                active_peaks.append(self.queue.total_active)
                await asyncio.sleep(0.05)

        await asyncio.gather(worker(101), worker(102), worker(103))
        self.assertLessEqual(max(active_peaks), 2)
        self.assertEqual(self.queue.total_active, 0)

    async def test_same_user_cannot_exceed_per_user_concurrency(self) -> None:
        async def hold_slot() -> None:
            async with self.queue.acquire(501):
                await asyncio.sleep(0.1)

        task = asyncio.create_task(hold_slot())
        await asyncio.sleep(0.02)
        with self.assertRaises(BuildQueueError):
            async with self.queue.acquire(501):
                pass
        await task

    async def test_rate_limiting_blocks_excess_requests(self) -> None:
        async with self.queue.acquire(701):
            pass
        async with self.queue.acquire(701):
            pass
        with self.assertRaises(BuildQueueError):
            async with self.queue.acquire(701):
                pass


if __name__ == "__main__":
    unittest.main()
