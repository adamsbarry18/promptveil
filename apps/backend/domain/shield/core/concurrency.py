"""
Process-wide concurrency guards for shield analysis.

Pools (analysis / CPU / OCR / regex inflight) are sized from
``ShieldConfigBundle`` via ``init_concurrency`` (called from
``init_shield_runtime`` / lazy first use). Changing limits requires a
process restart — ``clear_shield_runtime`` does not resize semaphores.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from domain.shield.core.process_capacity import InterProcessLeasePool

if TYPE_CHECKING:
    from domain.shield.config import ShieldConfigBundle

_init_lock = threading.Lock()
_initialized = False
_max_inflight_analyses = 0
_max_cpu_parallel_slots = 0
_max_concurrent_ocr = 0
_max_inflight_regex_tasks = 0
_capacity_lease_wait_seconds = 0.0
_analysis_semaphore: threading.BoundedSemaphore | None = None
_cpu_semaphore: threading.BoundedSemaphore | None = None
_ocr_semaphore: threading.BoundedSemaphore | None = None
_regex_semaphore: threading.BoundedSemaphore | None = None
_analysis_process_pool: InterProcessLeasePool | None = None
_cpu_process_pool: InterProcessLeasePool | None = None
_ocr_process_pool: InterProcessLeasePool | None = None
_counters_lock = threading.Lock()
_analysis_in_use = 0
_cpu_in_use = 0
_ocr_in_use = 0


def init_concurrency(bundle: ShieldConfigBundle) -> None:
    """Size in-process and inter-process pools from ``bundle`` (first call wins)."""
    global _initialized
    global _max_inflight_analyses, _max_cpu_parallel_slots, _max_concurrent_ocr
    global _max_inflight_regex_tasks, _capacity_lease_wait_seconds
    global _analysis_semaphore, _cpu_semaphore, _ocr_semaphore, _regex_semaphore
    global _analysis_process_pool, _cpu_process_pool, _ocr_process_pool

    concurrency = bundle.concurrency
    with _init_lock:
        if _initialized:
            return
        _max_inflight_analyses = concurrency.max_inflight_analyses
        _max_cpu_parallel_slots = concurrency.max_cpu_parallel_slots
        _max_concurrent_ocr = concurrency.max_concurrent_ocr
        _max_inflight_regex_tasks = max(1, bundle.regex.max_inflight_regex_tasks)
        _capacity_lease_wait_seconds = concurrency.capacity_lease_wait_seconds
        capacity_dir = concurrency.capacity_dir
        _analysis_semaphore = threading.BoundedSemaphore(_max_inflight_analyses)
        _cpu_semaphore = threading.BoundedSemaphore(_max_cpu_parallel_slots)
        _ocr_semaphore = threading.BoundedSemaphore(_max_concurrent_ocr)
        _regex_semaphore = threading.BoundedSemaphore(_max_inflight_regex_tasks)
        _analysis_process_pool = InterProcessLeasePool(
            name="analysis",
            limit=_max_inflight_analyses,
            capacity_dir=capacity_dir,
        )
        _cpu_process_pool = InterProcessLeasePool(
            name="cpu",
            limit=_max_cpu_parallel_slots,
            capacity_dir=capacity_dir,
        )
        _ocr_process_pool = InterProcessLeasePool(
            name="ocr",
            limit=_max_concurrent_ocr,
            capacity_dir=capacity_dir,
        )
        _initialized = True


def _ensure_initialized() -> None:
    if _initialized:
        return
    from domain.shield.config import get_shield_bundle

    init_concurrency(get_shield_bundle())


def regex_inflight_semaphore() -> threading.BoundedSemaphore:
    """Process-wide regex inflight guard (sized with concurrency pools)."""
    _ensure_initialized()
    assert _regex_semaphore is not None
    return _regex_semaphore


def concurrency_snapshot() -> dict[str, int]:
    _ensure_initialized()
    with _counters_lock:
        return {
            "inflight_analyses": _analysis_in_use,
            "max_inflight_analyses": _max_inflight_analyses,
            "cpu_slots_in_use": _cpu_in_use,
            "max_cpu_slots": _max_cpu_parallel_slots,
            "ocr_slots_in_use": _ocr_in_use,
            "max_ocr_slots": _max_concurrent_ocr,
            "max_inflight_regex_tasks": _max_inflight_regex_tasks,
        }


@contextmanager
def analysis_slot(*, wait_seconds: float | None = None) -> Iterator[None]:
    """Hold one global analysis slot for the full shield request pipeline."""
    _ensure_initialized()
    assert _analysis_semaphore is not None and _analysis_process_pool is not None
    from domain.shield.config import get_shield_bundle

    timeout = (
        get_shield_bundle().concurrency.analysis_slot_wait_seconds
        if wait_seconds is None
        else max(0.0, wait_seconds)
    )
    acquired = (
        _analysis_semaphore.acquire(blocking=True, timeout=timeout)
        if timeout > 0
        else _analysis_semaphore.acquire(blocking=False)
    )
    if not acquired:
        raise AnalysisCapacityExhaustedError(
            f"Shield analysis capacity exhausted (limit={_max_inflight_analyses}).",
        )

    process_tokens = _analysis_process_pool.acquire(requested=1, wait_seconds=timeout)
    if not process_tokens:
        _analysis_semaphore.release()
        raise AnalysisCapacityExhaustedError(
            f"Shield analysis capacity exhausted (limit={_max_inflight_analyses}).",
        )

    _increment_analysis_in_use()
    try:
        with _analysis_process_pool.keepalive(process_tokens):
            yield
    finally:
        _decrement_analysis_in_use()
        _analysis_process_pool.release(process_tokens)
        _analysis_semaphore.release()


@contextmanager
def ocr_slot() -> Iterator[None]:
    """Hold one OCR subprocess slot (Tesseract) for the duration of OCR."""
    _ensure_initialized()
    assert _ocr_semaphore is not None and _ocr_process_pool is not None
    _ocr_semaphore.acquire()
    process_tokens = _ocr_process_pool.acquire(
        requested=1, wait_seconds=_capacity_lease_wait_seconds
    )
    if not process_tokens:
        _ocr_semaphore.release()
        raise AnalysisCapacityExhaustedError("Shield OCR capacity exhausted.")
    _increment_ocr_in_use()
    try:
        with _ocr_process_pool.keepalive(process_tokens):
            yield
    finally:
        _decrement_ocr_in_use()
        _ocr_process_pool.release(process_tokens)
        _ocr_semaphore.release()


def reserve_cpu_workers(requested: int) -> tuple[int, Callable[[], None]]:
    """Reserve up to ``requested`` CPU parallel slots; returns actual workers + release."""
    _ensure_initialized()
    assert _cpu_semaphore is not None and _cpu_process_pool is not None
    requested = max(1, requested)
    _cpu_semaphore.acquire()
    acquired = 1
    _increment_cpu_in_use()
    for _ in range(requested - 1):
        if not _cpu_semaphore.acquire(blocking=False):
            break
        acquired += 1
        _increment_cpu_in_use()

    process_tokens = _cpu_process_pool.acquire(
        requested=acquired, wait_seconds=_capacity_lease_wait_seconds
    )
    process_workers = len(process_tokens)
    for _ in range(acquired - process_workers):
        _decrement_cpu_in_use()
        _cpu_semaphore.release()
    acquired = process_workers
    if acquired <= 0:
        raise AnalysisCapacityExhaustedError("Shield CPU capacity exhausted.")

    keepalive_context = _cpu_process_pool.keepalive(process_tokens)
    try:
        keepalive_context.__enter__()
    except BaseException:
        _cpu_process_pool.release(process_tokens)
        for _ in range(acquired):
            _decrement_cpu_in_use()
            _cpu_semaphore.release()
        raise

    release_lock = threading.Lock()
    released = False

    def release() -> None:
        nonlocal released
        with release_lock:
            if released:
                return
            released = True
        keepalive_context.__exit__(None, None, None)
        _cpu_process_pool.release(process_tokens)
        for _ in range(acquired):
            _decrement_cpu_in_use()
            _cpu_semaphore.release()

    return acquired, release


def cap_parallel_workers(requested: int) -> tuple[int, Callable[[], None]]:
    """Alias for reserving CPU workers used by scan/OCR thread pools."""
    return reserve_cpu_workers(requested)


class AnalysisCapacityExhaustedError(Exception):
    """Raised when no global analysis slot is available."""


def _increment_analysis_in_use() -> None:
    global _analysis_in_use
    with _counters_lock:
        _analysis_in_use += 1


def _decrement_analysis_in_use() -> None:
    global _analysis_in_use
    with _counters_lock:
        _analysis_in_use = max(0, _analysis_in_use - 1)


def _increment_cpu_in_use() -> None:
    global _cpu_in_use
    with _counters_lock:
        _cpu_in_use += 1


def _decrement_cpu_in_use() -> None:
    global _cpu_in_use
    with _counters_lock:
        _cpu_in_use = max(0, _cpu_in_use - 1)


def _increment_ocr_in_use() -> None:
    global _ocr_in_use
    with _counters_lock:
        _ocr_in_use += 1


def _decrement_ocr_in_use() -> None:
    global _ocr_in_use
    with _counters_lock:
        _ocr_in_use = max(0, _ocr_in_use - 1)


def merge_concurrency_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    merged = dict(metadata)
    merged["concurrency"] = concurrency_snapshot()
    return merged
