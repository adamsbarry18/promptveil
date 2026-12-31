"""
Generic SSE helpers and dataclasses for AI pipelines.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum
from typing import Protocol, TypeGuard

from core.json_types import JsonObject


class SupportsModelDump(Protocol):
    def model_dump(self) -> object: ...


@dataclass(frozen=True)
class ProgressDisplay:
    """UI display payload for progress events."""

    progress: int
    label: str
    detail: str | None = None


@dataclass
class ProgressEvent:
    """
    Progress event for streaming pipeline updates over SSE.
    """

    step: str
    current: int
    total: int
    message: str
    display: ProgressDisplay | JsonObject | None = None
    metadata: JsonObject | None = None

    @property
    def progress_pct(self) -> int:
        if self.total <= 0:
            return 0
        return int((self.current / self.total) * 100)

    def to_event_dict(self) -> JsonObject:
        display = _coerce_progress_display(
            self.display,
            progress=self.progress_pct,
            fallback_label=self.message,
        )
        data: JsonObject = {
            "step": self.step,
            "current": self.current,
            "total": self.total,
            "progress": self.progress_pct,
            "message": self.message,
            "display": display,
        }
        if self.metadata:
            data["metadata"] = self.metadata
        return data

    def to_sse(self) -> str:
        return create_sse_event("progress", self.to_event_dict())


def create_sse_event(event_type: str, data: Mapping[str, object]) -> str:
    """
    Create a Server-Sent Event formatted string.
    """
    return f"event: {event_type}\ndata: {json.dumps(data, default=_json_default)}\n\n"


def create_keepalive_comment() -> str:
    """
    Create an SSE comment line as heartbeat.
    """
    return ": ping\n\n"


def _json_default(obj: object) -> object:
    """
    JSON serializer for objects not serializable by default json code:
    - Dataclasses → dict via asdict
    - Enums → their value
    - Pydantic models (v2) → model_dump()
    - Fallback → str(obj)
    """
    try:
        if is_dataclass(obj) and not isinstance(obj, type):
            return asdict(obj)
        if isinstance(obj, Enum):
            return obj.value
        # Pydantic v2 models
        if _has_model_dump(obj):
            return obj.model_dump()
    except Exception:
        pass # nosec B110

    return str(obj)


def _has_model_dump(obj: object) -> TypeGuard[SupportsModelDump]:
    return callable(getattr(obj, "model_dump", None))


def _coerce_progress_display(
    display: ProgressDisplay | JsonObject | None,
    *,
    progress: int,
    fallback_label: str,
) -> JsonObject:
    if isinstance(display, ProgressDisplay):
        detail = (
            display.detail.strip()
            if isinstance(display.detail, str) and display.detail.strip()
            else None
        )
        payload: JsonObject = {
            "progress": max(0, min(100, int(display.progress))),
            "label": str(display.label or fallback_label),
        }
        if detail is not None:
            payload["detail"] = detail
        return payload

    if isinstance(display, dict):
        raw_progress = display.get("progress", progress)
        if not isinstance(raw_progress, (str, int, float)):
            raw_progress = progress
        try:
            safe_progress = int(raw_progress)
        except (TypeError, ValueError):
            safe_progress = progress
        safe_progress = max(0, min(100, safe_progress))
        label = str(display.get("label") or fallback_label)
        detail_value = display.get("detail")
        detail = str(detail_value).strip() if detail_value is not None and str(detail_value).strip() else None

        payload = {
            "progress": safe_progress,
            "label": label,
        }
        if detail is not None:
            payload["detail"] = detail
        return payload

    return {
        "progress": max(0, min(100, int(progress))),
        "label": str(fallback_label),
    }


# Type alias for the inner callback signature used by steps
InnerProgressCallback = Callable[[int, int, str | None], None]


class ProgressThrottler:
    """
    Throttle progress emissions to avoid spamming downstream consumers.
    """

    def __init__(self, total: int, min_interval_s: float = 0.5) -> None:
        self.total = max(0, total)
        self.min_interval_s = min_interval_s
        self._last_emit_ts: float | None = None

    def tick(
        self,
        callback: InnerProgressCallback | None,
        current: int,
        detail: str | None = None,
        force: bool = False,
    ) -> None:
        """
        Emit progress when enough time has elapsed or when forced.
        """
        if not callback:
            return

        now = time.monotonic()
        should_emit = (
            force
            or current >= self.total
            or self._last_emit_ts is None
            or (now - self._last_emit_ts) >= self.min_interval_s
        )

        if should_emit:
            safe_current = min(current, self.total) if self.total > 0 else current
            callback(safe_current, self.total or 1, detail)
            self._last_emit_ts = now


def make_progress_callback(
    on_progress: Callable[[ProgressEvent], None] | None,
    step_name: str,
    start_pct: int,
    end_pct: int,
) -> InnerProgressCallback | None:
    """
    Create a progress callback that maps inner progress to a percentage range.

    This is useful for steps that have sub-phases and want to report progress
    within a portion of the overall pipeline progress.

    Args:
        on_progress: The outer progress callback (or None)
        step_name: Name of the step for the ProgressEvent
        start_pct: Starting percentage for this step's range
        end_pct: Ending percentage for this step's range

    Returns:
        A callback that accepts (current, total, detail) and emits ProgressEvents,
        or None if on_progress is None.

    Example:
        # In a step that handles 50-100% of pipeline progress:
        cb = make_progress_callback(on_progress, "extracting", 50, 100)
        if cb:
            cb(5, 10, "Processing item 5 of 10")  # Emits progress at 75%
    """
    if not on_progress:
        return None

    def callback(current: int, total: int, detail: str | None) -> None:
        pct = start_pct + int((current / max(1, total)) * (end_pct - start_pct))
        on_progress(
            ProgressEvent(
                step=step_name,
                current=pct,
                total=100,
                message=detail or step_name,
            )
        )

    return callback
