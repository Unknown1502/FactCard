"""Background execution for long-running research (keeps the API event loop free)."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

from app.core.logging import get_logger

log = get_logger("jobs")


class JobRunner:
    def __init__(self, workers: int = 2, inline: bool = False):
        self.inline = inline  # tests run jobs synchronously for determinism
        self._pool = None if inline else ThreadPoolExecutor(max_workers=workers, thread_name_prefix="factcard-job")
        self._active: set[str] = set()

    def submit(self, key: str, fn: Callable, *args) -> bool:
        """Returns False when a job with the same key (research id) is already running."""
        if key in self._active:
            return False
        self._active.add(key)

        def wrapper():
            try:
                fn(*args)
            finally:
                self._active.discard(key)
        if self.inline:
            wrapper()
            return True
        assert self._pool is not None
        fut: Future = self._pool.submit(wrapper)
        fut.add_done_callback(lambda f: f.exception() and log.error("job_error", extra={"key": key, "err": repr(f.exception())}))
        return True

    def is_running(self, key: str) -> bool:
        return key in self._active

    def shutdown(self) -> None:
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)
