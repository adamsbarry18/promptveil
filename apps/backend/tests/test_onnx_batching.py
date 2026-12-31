from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from domain.shield.engines.privacy_filter.batching import DynamicBatcher
from domain.shield.engines.privacy_filter.errors import QueueFullError
from domain.shield.engines.privacy_filter.types import TokenizedInput


def _item(n: int) -> TokenizedInput:
    return TokenizedInput(text=str(n), token_ids=[n], offsets=[(0, 1)])


def test_batcher_combines_requests_inside_the_window() -> None:
    seen: list[int] = []
    started = threading.Event()

    def infer(items: list[TokenizedInput]) -> list[np.ndarray]:
        seen.append(len(items))
        return [np.zeros((1, 2), dtype=np.float32) for _ in items]

    batcher = DynamicBatcher(
        infer,
        max_batch_size=8,
        batch_window_ms=50,
        queue_size=8,
        infer_timeout_s=2.0,
    )
    try:
        results: list[list[np.ndarray]] = [[] for _ in range(3)]

        def submit(index: int) -> None:
            started.wait(timeout=1.0)
            results[index] = batcher.submit([_item(index)])

        threads = [threading.Thread(target=submit, args=(index,)) for index in range(3)]
        for thread in threads:
            thread.start()
        started.set()
        for thread in threads:
            thread.join(timeout=2.0)
        assert all(len(item) == 1 for item in results)
        assert seen
        assert max(seen) >= 2
    finally:
        batcher.close()


def test_batcher_fails_closed_when_queue_is_full() -> None:
    release = threading.Event()
    in_flight = threading.Event()

    def infer(items: list[TokenizedInput]) -> list[np.ndarray]:
        in_flight.set()
        release.wait(timeout=2.0)
        return [np.zeros((1, 2), dtype=np.float32) for _ in items]

    batcher = DynamicBatcher(
        infer,
        max_batch_size=1,
        batch_window_ms=0,
        queue_size=1,
        infer_timeout_s=2.0,
    )
    try:
        first = threading.Thread(target=lambda: batcher.submit([_item(1)]))
        first.start()
        assert in_flight.wait(timeout=1.0)
        queued = threading.Thread(target=lambda: batcher.submit([_item(2)]))
        queued.start()
        time.sleep(0.05)
        with pytest.raises(QueueFullError):
            batcher.submit([_item(3)])
        release.set()
        first.join(timeout=2.0)
        queued.join(timeout=2.0)
    finally:
        release.set()
        batcher.close()
