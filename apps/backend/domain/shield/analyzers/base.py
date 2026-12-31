from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from domain.shield.core.models import ScanProfile
from domain.shield.scanners.base import ScanDetection


class FileAnalysisResult(Protocol):
    """Minimal result shape expected from a file analyzer plugin."""

    @property
    def scan_detections(self) -> list[ScanDetection]: ...

    @property
    def overall_risk_score(self) -> float: ...


@runtime_checkable
class HasSourceText(Protocol):
    """Optional capability: result objects whose ``scan_detections`` offsets
    refer to a single canonical string accessible as ``source_text``.

    When present, callers can slice the original span out of ``source_text``
    using ``ScanDetection.start``/``end`` to populate ``ShieldMatch.text``.
    Result types whose offsets are page-local (PDF) or cell-local (XLSX)
    must NOT implement this protocol — their offsets are not addressable via
    a single string.
    """

    @property
    def source_text(self) -> str | None: ...


@runtime_checkable
class HasSourceTextById(Protocol):
    """Optional capability for multi-source results.

    Keys should match the ``source_id`` placed in each detection's metadata.
    Values are transient original texts used only to build requester-facing
    match evidence; they should not be copied into detection metadata.
    """

    @property
    def source_text_by_id(self) -> dict[str, str]: ...


class FileAnalyzer(Protocol):
    """Protocol implemented by file analyzer plugins."""

    @property
    def file_kind(self) -> str: ...

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[..., None] | None = None,
    ) -> FileAnalysisResult: ...

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: FileAnalysisResult,
        profile: ScanProfile,
    ) -> dict[str, object]:
        """Build API payload fields for this source kind.

        Plugins receive ``profile`` so they can produce ``matches`` without
        leaking per-source assumptions (e.g. how to recover ``source_text``)
        back into the route layer.
        """
        ...
