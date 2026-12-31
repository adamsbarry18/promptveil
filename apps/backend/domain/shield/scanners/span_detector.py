"""Contextual span-detection port. Implementations live outside ``domain/``."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict


class SpanDetectorError(RuntimeError):
    """Raised when the detector cannot produce a result.

    Callers must propagate this. Returning an empty span list would read as
    "no PII" and leak.
    """


class DetectedSpan(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: int
    end: int
    label: str
    score: float


class DetectorHealth(BaseModel):
    model_config = ConfigDict(frozen=True)

    model_name: str
    model_revision: str


class SpanDetector(Protocol):
    def detect(
        self,
        texts: list[str],
        threshold: float,
    ) -> list[list[DetectedSpan]]: ...

    def health(self) -> DetectorHealth: ...

    def close(self) -> None: ...
