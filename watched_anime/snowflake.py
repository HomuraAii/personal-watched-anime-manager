from __future__ import annotations

import threading
import time


class SnowflakeGenerator:
    """Small thread-safe Snowflake ID generator."""

    EPOCH_MS = 1704067200000  # 2024-01-01 00:00:00 UTC
    WORKER_BITS = 10
    SEQUENCE_BITS = 12
    MAX_SEQUENCE = (1 << SEQUENCE_BITS) - 1

    def __init__(self, worker_id: int = 1) -> None:
        if not 0 <= worker_id < (1 << self.WORKER_BITS):
            raise ValueError("worker_id is out of range")
        self.worker_id = worker_id
        self._sequence = 0
        self._last_timestamp = -1
        self._lock = threading.Lock()

    def next_id(self) -> int:
        with self._lock:
            timestamp = int(time.time() * 1000)
            if timestamp < self._last_timestamp:
                timestamp = self._last_timestamp

            if timestamp == self._last_timestamp:
                self._sequence = (self._sequence + 1) & self.MAX_SEQUENCE
                if self._sequence == 0:
                    while timestamp <= self._last_timestamp:
                        timestamp = int(time.time() * 1000)
            else:
                self._sequence = 0

            self._last_timestamp = timestamp
            return (
                ((timestamp - self.EPOCH_MS) << (self.WORKER_BITS + self.SEQUENCE_BITS))
                | (self.worker_id << self.SEQUENCE_BITS)
                | self._sequence
            )


id_generator = SnowflakeGenerator()


def next_id() -> int:
    return id_generator.next_id()
