"""Antrean build berbasis asyncio dengan batas concurrency global, per-user, dan rate limiting."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Dict, Tuple

from database import Database


class BuildQueueError(Exception):
    """Error khusus untuk penolakan antrean atau rate limit."""


class BuildQueueManager:
    """Mengontrol concurrency global, concurrency per-user, dan rate limit."""

    def __init__(
        self,
        db: Database,
        max_concurrent_builds: int = 2,
        max_user_concurrent_builds: int = 1,
        rate_limit_max: int = 5,
        rate_limit_window_seconds: int = 3600,
    ) -> None:
        self.db = db
        self._max_concurrent = max(1, max_concurrent_builds)
        self._max_user_concurrent = max(1, max_user_concurrent_builds)
        self._rate_limit_max = max(1, rate_limit_max)
        self._rate_limit_window = max(60, rate_limit_window_seconds)

        self._semaphore = asyncio.Semaphore(self._max_concurrent)
        self._active_per_user: Dict[int, int] = {}
        self._total_active = 0
        self._lock = asyncio.Lock()

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @property
    def total_active(self) -> int:
        return self._total_active

    def update_limits(
        self,
        max_concurrent: int | None = None,
        rate_limit_max: int | None = None,
    ) -> None:
        """Memperbarui batas concurrency dan rate limit secara dinamis dari panel admin."""
        if max_concurrent is not None and max_concurrent >= 1:
            self._max_concurrent = max_concurrent
            self._semaphore = asyncio.Semaphore(self._max_concurrent)
        if rate_limit_max is not None and rate_limit_max >= 1:
            self._rate_limit_max = rate_limit_max

    def check_rate_limit(self, telegram_id: int, is_admin: bool = False) -> Tuple[bool, int]:
        """Memeriksa apakah pengguna masih dalam kuota rate limit."""
        if is_admin:
            return True, 0
        now = int(time.time())
        since = now - self._rate_limit_window
        used = self.db.count_recent_requests(telegram_id, since)
        remaining = max(0, self._rate_limit_max - used)
        return used < self._rate_limit_max, remaining

    @asynccontextmanager
    async def acquire(
        self,
        telegram_id: int,
        is_admin: bool = False,
    ) -> AsyncIterator[None]:
        """Mengambil slot build untuk pengguna dengan validasi rate limit & concurrency."""
        allowed, _ = self.check_rate_limit(telegram_id, is_admin=is_admin)
        if not allowed:
            raise BuildQueueError(
                f"Batas permintaan tercapai ({self._rate_limit_max} build per "
                f"{self._rate_limit_window // 60} menit). Silakan coba lagi nanti."
            )

        async with self._lock:
            current_user_jobs = self._active_per_user.get(telegram_id, 0)
            if not is_admin and current_user_jobs >= self._max_user_concurrent:
                raise BuildQueueError(
                    "Kamu masih memiliki proses build yang sedang berjalan. "
                    "Tunggu hingga selesai sebelum memulai build baru."
                )
            self._active_per_user[telegram_id] = current_user_jobs + 1

        if not is_admin:
            self.db.record_rate_limit_hit(telegram_id, int(time.time()))

        acquired_sem = False
        try:
            await self._semaphore.acquire()
            acquired_sem = True
            async with self._lock:
                self._total_active += 1
            yield
        finally:
            async with self._lock:
                if acquired_sem:
                    self._total_active = max(0, self._total_active - 1)
                remaining_jobs = self._active_per_user.get(telegram_id, 1) - 1
                if remaining_jobs <= 0:
                    self._active_per_user.pop(telegram_id, None)
                else:
                    self._active_per_user[telegram_id] = remaining_jobs
            if acquired_sem:
                self._semaphore.release()
