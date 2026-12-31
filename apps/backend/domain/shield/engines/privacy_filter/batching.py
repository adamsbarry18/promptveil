"""In-process dynamic batching: bounded queue + batch window, one worker thread."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from domain.shield.engines.privacy_filter.errors import InferenceTimeoutError, QueueFullError
from domain.shield.engines.privacy_filter.types import TokenizedInput

InferFn = Callable[[list[TokenizedInput]], list[np.ndarray]]


@dataclass
class _BatchRequest:
    items: list[TokenizedInput]
    event: threading.Event = field(default_factory=threading.Event)
    logits: list[np.ndarray] = field(default_factory=list)
    error: BaseException | None = None


class DynamicBatcher:
    """Collect concurrent tokenize-ready inputs into ONNX batches."""

    def __init__(
        self,
        infer: InferFn,
        *,
        max_batch_size: int,
        batch_window_ms: int,
        queue_size: int,
        infer_timeout_s: float,
    ) -> None:
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be >= 1")
        if queue_size < 1:
            raise ValueError("queue_size must be >= 1")
        self._infer = infer
        self._max_batch_size = max_batch_size
        self._window_s = max(batch_window_ms, 0) / 1000.0
        self._infer_timeout_s = infer_timeout_s
        self._queue: list[_BatchRequest] = []
        self._not_empty = threading.Condition()
        self._depth = 0
        self._queue_size = queue_size
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name="privacy-filter-batcher", daemon=True)
        self._thread.start()

    def submit(self, items: list[TokenizedInput]) -> list[np.ndarray]:
        """Enqueue ``items`` and block until logits are ready."""
        if not items:
            return []
        request = _BatchRequest(items=items)
        with self._not_empty:
            if self._stopped:
                raise RuntimeError("Batcher is closed")
            if self._depth >= self._queue_size:
                raise QueueFullError("Inference queue is full")
            self._queue.append(request)
            self._depth += 1
            self._not_empty.notify()
        if not request.event.wait(timeout=self._infer_timeout_s):
            raise InferenceTimeoutError("Inference timed out")
        if request.error is not None:
            raise request.error
        return request.logits

    def close(self) -> None:
        with self._not_empty:
            self._stopped = True
            self._not_empty.notify_all()
        self._thread.join(timeout=5.0)

    def _run(self) -> None:
        while True:
            with self._not_empty:
                while not self._queue and not self._stopped:
                    self._not_empty.wait()
                if not self._queue and self._stopped:
                    return
                batch = self._collect_locked()
            self._process(batch)

    def _collect_locked(self) -> list[_BatchRequest]:
        first = self._queue.pop(0)
        self._depth -= 1
        collected = [first]
        text_count = len(first.items)
        deadline = time.monotonic() + self._window_s
        while text_count < self._max_batch_size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._not_empty.wait(timeout=remaining)
            if not self._queue:
                if self._stopped:
                    break
                continue
            nxt = self._queue[0]
            if text_count + len(nxt.items) > self._max_batch_size:
                break
            self._queue.pop(0)
            self._depth -= 1
            collected.append(nxt)
            text_count += len(nxt.items)
        return collected

    def _process(self, batch: list[_BatchRequest]) -> None:
        flat: list[TokenizedInput] = []
        sizes: list[int] = []
        for request in batch:
            flat.extend(request.items)
            sizes.append(len(request.items))
        try:
            logits = self._infer_chunked(flat)
        except BaseException as exc:
            for request in batch:
                request.error = exc
                request.event.set()
            return
        cursor = 0
        for request, size in zip(batch, sizes, strict=True):
            request.logits = logits[cursor : cursor + size]
            cursor += size
            request.event.set()

    def _infer_chunked(self, items: list[TokenizedInput]) -> list[np.ndarray]:
        out: list[np.ndarray] = []
        for start in range(0, len(items), self._max_batch_size):
            chunk = items[start : start + self._max_batch_size]
            out.extend(self._infer(chunk))
        return out
