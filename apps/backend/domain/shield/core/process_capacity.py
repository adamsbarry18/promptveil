"""Small file-backed lease pool shared by Gunicorn workers in one container."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO, TypedDict

_CAPACITY_PROBE_POOL = "__capacity_coordination_probe__"
_CAPACITY_VALIDATION_LOCK = ".capacity_validation.lock"


class InterProcessCapacityMisconfiguredError(RuntimeError):
    """Raised when inter-process lease coordination cannot be trusted."""


class LeaseRecord(TypedDict):
    token: str
    pid: int
    expires_at: float


def resolve_capacity_dir(capacity_dir: str | None = None) -> Path:
    if capacity_dir:
        return Path(capacity_dir)
    return Path(tempfile.gettempdir()) / "privaprompt_shield_capacity"


def validate_inter_process_capacity_dir(
    *,
    configured_dir: str | None,
    logger: logging.Logger | None = None,
) -> Path:
    """Verify the lease directory is writable and enforces a shared limit."""
    from core.logger import get_logger

    log = logger or get_logger("shield.process_capacity")
    resolved = resolve_capacity_dir(configured_dir)
    resolved.mkdir(parents=True, exist_ok=True)

    try:
        with (resolved / _CAPACITY_VALIDATION_LOCK).open("a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            _validate_inter_process_capacity_dir_locked(resolved)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
    except OSError as exc:
        raise InterProcessCapacityMisconfiguredError(
            f"Shield capacity directory is not writable: {resolved}",
        ) from exc

    if configured_dir is None:
        log.warning(
            "concurrency.capacity_dir is unset; using %s. "
            "Set configs/runtime/base/shield.yml concurrency.capacity_dir to a shared volume when running "
            "multiple AI replicas or workers that must share one global OCR/CPU budget.",
            resolved,
        )
    else:
        log.info("Shield inter-process capacity directory validated: %s", resolved)
    return resolved


def _validate_inter_process_capacity_dir_locked(resolved: Path) -> None:
    probe_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=resolved,
            prefix=".write_probe.",
            delete=False,
        ) as probe_file:
            probe_path = Path(probe_file.name)
            probe_file.write("ok")
    finally:
        if probe_path is not None:
            probe_path.unlink(missing_ok=True)

    first_pool = InterProcessLeasePool(
        name=_CAPACITY_PROBE_POOL,
        limit=1,
        capacity_dir=str(resolved),
    )
    second_pool = InterProcessLeasePool(
        name=_CAPACITY_PROBE_POOL,
        limit=1,
        capacity_dir=str(resolved),
    )
    tokens = first_pool.acquire(requested=1, wait_seconds=0)
    if not tokens:
        raise InterProcessCapacityMisconfiguredError(
            f"Shield capacity probe could not acquire a lease in {resolved}",
        )
    try:
        overflow = second_pool.acquire(requested=1, wait_seconds=0)
        if overflow:
            second_pool.release(overflow)
            raise InterProcessCapacityMisconfiguredError(
                "Shield inter-process lease pool did not enforce a shared capacity limit; "
                f"check that concurrency.capacity_dir ({resolved}) is on a shared filesystem "
                "for all Gunicorn workers.",
            )
    finally:
        first_pool.release(tokens)


class InterProcessLeasePool:
    def __init__(
        self,
        *,
        name: str,
        limit: int,
        lease_seconds: int = 3600,
        capacity_dir: str | None = None,
    ) -> None:
        resolved_dir = resolve_capacity_dir(capacity_dir)
        resolved_dir.mkdir(parents=True, exist_ok=True)
        self.path = resolved_dir / f"{name}.json"
        self.limit = max(1, limit)
        self.lease_seconds = max(60, lease_seconds)
        self._thread_lock = threading.Lock()

    def acquire(self, *, requested: int = 1, wait_seconds: float = 0.0) -> list[str]:
        requested = max(1, requested)
        deadline = time.monotonic() + max(0.0, wait_seconds)
        while True:
            tokens = self._try_acquire(requested=requested)
            if tokens:
                return tokens
            if wait_seconds <= 0 or time.monotonic() >= deadline:
                return []
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))

    def release(self, tokens: list[str]) -> None:
        if not tokens:
            return
        token_set = set(tokens)
        with self._thread_lock, self.path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            leases = self._read_leases(handle)
            leases = [lease for lease in leases if lease["token"] not in token_set]
            self._write_leases(handle, leases)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def renew(self, tokens: list[str]) -> int:
        if not tokens:
            return 0
        token_set = set(tokens)
        renewed = 0
        with self._thread_lock, self.path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            leases = self._prune_leases(self._read_leases(handle))
            expires_at = time.time() + self.lease_seconds
            for lease in leases:
                if lease["token"] in token_set:
                    lease["expires_at"] = expires_at
                    renewed += 1
            self._write_leases(handle, leases)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return renewed

    @contextmanager
    def keepalive(self, tokens: list[str]) -> Iterator[None]:
        if not tokens:
            yield
            return

        stop_event = threading.Event()
        interval = max(1.0, min(30.0, self.lease_seconds / 3))

        def renew_loop() -> None:
            while not stop_event.wait(interval):
                if self.renew(tokens) != len(tokens):
                    return

        thread = threading.Thread(
            target=renew_loop,
            name=f"shield-{self.path.stem}-lease-renewal",
            daemon=True,
        )
        thread.start()
        try:
            yield
        finally:
            stop_event.set()
            thread.join(timeout=1)

    def _try_acquire(self, *, requested: int) -> list[str]:
        with self._thread_lock, self.path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            leases = self._prune_leases(self._read_leases(handle))
            available = max(0, self.limit - len(leases))
            reserved = min(requested, available)
            tokens = [uuid.uuid4().hex for _ in range(reserved)]
            expires_at = time.time() + self.lease_seconds
            leases.extend(
                {"token": token, "pid": os.getpid(), "expires_at": expires_at}
                for token in tokens
            )
            self._write_leases(handle, leases)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return tokens

    @staticmethod
    def _read_leases(handle: TextIO) -> list[LeaseRecord]:
        handle.seek(0)
        raw = handle.read().strip()
        if not raw:
            return []
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(value, list):
            return []

        leases: list[LeaseRecord] = []
        for item in value:
            if not isinstance(item, dict):
                continue
            token = item.get("token")
            if not isinstance(token, str):
                continue
            try:
                pid = int(item.get("pid") or 0)
                expires_at = float(item.get("expires_at") or 0)
            except (TypeError, ValueError):
                continue
            leases.append({"token": token, "pid": pid, "expires_at": expires_at})
        return leases

    @staticmethod
    def _write_leases(handle: TextIO, leases: list[LeaseRecord]) -> None:
        handle.seek(0)
        handle.truncate()
        json.dump(leases, handle, separators=(",", ":"))
        handle.flush()

    @staticmethod
    def _prune_leases(leases: list[LeaseRecord]) -> list[LeaseRecord]:
        now = time.time()
        active: list[LeaseRecord] = []
        for lease in leases:
            if lease["expires_at"] <= now or not _pid_is_alive(lease["pid"]):
                continue
            active.append(lease)
        return active


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
