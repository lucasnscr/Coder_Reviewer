from __future__ import annotations

import queue
from typing import ClassVar

from patchpilot_core.config import get_config


class RedisQueueDispatcher:
    _memory_queues: ClassVar[dict[str, queue.Queue[str]]] = {}

    def __init__(self, redis_url: str | None = None) -> None:
        self.redis_url = redis_url or get_config().REDIS_URL
        self._memory_queue = self._memory_queues.setdefault(self.redis_url, queue.Queue())

    def enqueue(self, run_id: str) -> None:
        if self.redis_url.startswith("memory://"):
            self._memory_queue.put(run_id)
            return

        import redis

        client = redis.from_url(self.redis_url, decode_responses=True)
        client.rpush("patchpilot:runs", run_id)

    def pop(self, timeout_seconds: int = 1) -> str | None:
        if self.redis_url.startswith("memory://"):
            try:
                return self._memory_queue.get(timeout=timeout_seconds)
            except queue.Empty:
                return None

        import redis

        client = redis.from_url(self.redis_url, decode_responses=True)
        item = client.blpop("patchpilot:runs", timeout=timeout_seconds)
        if not item:
            return None
        _, run_id = item
        return run_id
