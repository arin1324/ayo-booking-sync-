"""Batas laju sederhana dalam memori (satu proses, satu worker).

Dipakai oleh API baca (per kunci API) dan webhook (global). Lihat SPECS §8.
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """Batas laju jendela tetap per kunci, disimpan di memori.

    Layanan berjalan sebagai satu proses/worker, jadi penghitung dalam memori
    sudah cukup. ``now`` dapat diberikan pada test.
    """

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = max(1, limit)
        self._window = max(1, window_seconds)
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[float, int]] = {}

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Kembalikan ``(diizinkan, retry_after_detik)``."""
        current = time.monotonic() if now is None else now
        with self._lock:
            start, count = self._windows.get(key, (current, 0))
            if current - start >= self._window:
                start, count = current, 0
            count += 1
            self._windows[key] = (start, count)
            if count > self._limit:
                retry_after = int(self._window - (current - start)) + 1
                return False, max(1, retry_after)
            return True, 0
