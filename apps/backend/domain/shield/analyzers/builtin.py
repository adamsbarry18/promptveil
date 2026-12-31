from __future__ import annotations

import inspect
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.shield.analyzers.base import FileAnalysisResult
from domain.shield.analyzers.output import build_source_output_payload
from domain.shield.artifacts import (
    ArtifactKind,
    ArtifactRole,
    SourceArtifact,
    build_inline_artifact,
    build_reference_artifact,
)
from domain.shield.artifacts.pdf_transport import deliver_annotated_pdf
from domain.shield.core.models import ScanProfile
from domain.shield.sources.docx_file_source import analyze_docx_with_shield
from domain.shield.sources.image_file_source import analyze_image_file_with_shield
from domain.shield.sources.pdf_file_source import analyze_pdf_with_shield
from domain.shield.sources.text_file_source import analyze_text_file_with_shield
from domain.shield.sources.xlsx_file_source import analyze_xlsx_with_shield

if TYPE_CHECKING:
    from domain.shield.analyzers.registry import AnalyzerRegistry
    from domain.shield.processing.analysis import TextUnitProgressUpdate


def _call_with_optional_text_unit_progress_callback(
    func: Any,
    *,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    **kwargs: Any,
) -> Any:
    if text_unit_progress_callback is None:
        return func(**kwargs)

    try:
        accepts_callback = "text_unit_progress_callback" in inspect.signature(func).parameters
    except (TypeError, ValueError):
        accepts_callback = False

    if not accepts_callback:
        return func(**kwargs)

    return func(
        **kwargs,
        text_unit_progress_callback=text_unit_progress_callback,
    )


@dataclass(frozen=True)
class PdfFileAnalyzer:
    file_kind: str = "pdf"

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    ) -> FileAnalysisResult:
        _ = source_id
        return _call_with_optional_text_unit_progress_callback(
            analyze_pdf_with_shield,
            profile=profile,
            pdf_bytes=file_bytes,
            text_unit_progress_callback=text_unit_progress_callback,
        )

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: Any,
        profile: ScanProfile,
    ) -> dict[str, object]:
        metadata = dict(getattr(analysis_result, "metadata", None) or {})
        pdf_metadata = dict(metadata.get("pdf") or {})
        timings_ms = dict(metadata.get("timings_ms") or {})
        encode_started_at = time.perf_counter()
        artifact_delivery = deliver_annotated_pdf(
            pdf_bytes=analysis_result.annotated_pdf_bytes,
            source_id=source_id,
        )
        timings_ms["base64_encode"] = max(0, int((time.perf_counter() - encode_started_at) * 1000))
        pdf_metadata = artifact_delivery.apply_to_pdf_metadata(pdf_metadata)
        metadata["pdf"] = pdf_metadata
        metadata["timings_ms"] = timings_ms

        artifact: SourceArtifact
        if artifact_delivery.annotated_pdf_base64 is not None:
            artifact = SourceArtifact(
                artifact_id=f"{source_id}:annotated",
                role=ArtifactRole.ANNOTATED,
                kind=ArtifactKind.INLINE_BASE64,
                media_type="application/pdf",
                filename=source_id,
                size_bytes=len(analysis_result.annotated_pdf_bytes),
                encoding="base64",
                inline_base64=artifact_delivery.annotated_pdf_base64,
            )
        elif artifact_delivery.annotated_pdf_ref is not None:
            artifact = build_reference_artifact(
                artifact_id=f"{source_id}:annotated",
                role=ArtifactRole.ANNOTATED,
                media_type="application/pdf",
                filename=source_id,
                ref=artifact_delivery.annotated_pdf_ref,
                size_bytes=len(analysis_result.annotated_pdf_bytes),
            )
        else:  # pragma: no cover - delivery contract always returns one transport
            raise ValueError("Annotated PDF delivery did not provide an artifact transport")

        return build_source_output_payload(
            source_id=source_id,
            source_type=self.file_kind,
            analysis_result=analysis_result,
            profile=profile,
            artifacts=[artifact],
            extra={"metadata": metadata},
        )


@dataclass(frozen=True)
class XlsxFileAnalyzer:
    file_kind: str = "xlsx"

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    ) -> FileAnalysisResult:
        _ = source_id
        return _call_with_optional_text_unit_progress_callback(
            analyze_xlsx_with_shield,
            profile=profile,
            xlsx_bytes=file_bytes,
            text_unit_progress_callback=text_unit_progress_callback,
        )

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: Any,
        profile: ScanProfile,
    ) -> dict[str, object]:
        artifact = build_inline_artifact(
            artifact_id=f"{source_id}:sanitized",
            role=ArtifactRole.SANITIZED,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=source_id,
            data=analysis_result.sanitized_xlsx_bytes,
        )
        source_text_by_id = getattr(analysis_result, "source_text_by_id", None) or {}
        document_char_count = sum(len(text or "") for text in source_text_by_id.values())
        return build_source_output_payload(
            source_id=source_id,
            source_type=self.file_kind,
            analysis_result=analysis_result,
            profile=profile,
            artifacts=[artifact],
            extra={"metadata": {"document_char_count": document_char_count}},
        )


@dataclass(frozen=True)
class ImageFileAnalyzer:
    file_kind: str = "image"

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    ) -> FileAnalysisResult:
        return _call_with_optional_text_unit_progress_callback(
            analyze_image_file_with_shield,
            profile=profile,
            image_bytes=file_bytes,
            source_id=source_id,
            text_unit_progress_callback=text_unit_progress_callback,
        )

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: Any,
        profile: ScanProfile,
    ) -> dict[str, object]:
        image_format = str(getattr(analysis_result, "sanitized_image_format", None) or "png").lower()
        media_type = "image/jpeg" if image_format in {"jpg", "jpeg"} else f"image/{image_format}"
        artifact = build_inline_artifact(
            artifact_id=f"{source_id}:sanitized",
            role=ArtifactRole.SANITIZED,
            media_type=media_type,
            filename=source_id,
            data=analysis_result.sanitized_image_bytes,
        )
        return build_source_output_payload(
            source_id=source_id,
            source_type=self.file_kind,
            analysis_result=analysis_result,
            profile=profile,
            artifacts=[artifact],
            extra={
                "redaction_boxes": [box.__dict__ for box in analysis_result.redaction_boxes],
                "ocr_text": analysis_result.ocr_text,
                "metadata": {
                    "ocr": dict(getattr(analysis_result, "ocr_metadata", None) or {}),
                    "document_char_count": len(analysis_result.ocr_text or ""),
                },
            },
        )


@dataclass(frozen=True)
class TextFileAnalyzer:
    file_kind: str = "text"

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    ) -> FileAnalysisResult:
        return _call_with_optional_text_unit_progress_callback(
            analyze_text_file_with_shield,
            profile=profile,
            file_bytes=file_bytes,
            source_id=source_id,
            text_unit_progress_callback=text_unit_progress_callback,
        )

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: Any,
        profile: ScanProfile,
    ) -> dict[str, object]:
        artifact = build_inline_artifact(
            artifact_id=f"{source_id}:sanitized",
            role=ArtifactRole.SANITIZED,
            media_type="text/plain",
            filename=source_id,
            data=analysis_result.sanitized_text_bytes,
            metadata={"encoding": analysis_result.encoding},
        )
        source_text = getattr(analysis_result, "source_text", None) or ""
        return build_source_output_payload(
            source_id=source_id,
            source_type=self.file_kind,
            analysis_result=analysis_result,
            profile=profile,
            artifacts=[artifact],
            extra={"metadata": {"document_char_count": len(source_text)}},
        )


@dataclass(frozen=True)
class DocxFileAnalyzer:
    file_kind: str = "docx"

    def analyze(
        self,
        *,
        file_bytes: bytes,
        profile: ScanProfile,
        source_id: str,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    ) -> FileAnalysisResult:
        _ = source_id
        return _call_with_optional_text_unit_progress_callback(
            analyze_docx_with_shield,
            profile=profile,
            docx_bytes=file_bytes,
            text_unit_progress_callback=text_unit_progress_callback,
        )

    def to_output_payload(
        self,
        *,
        source_id: str,
        analysis_result: Any,
        profile: ScanProfile,
    ) -> dict[str, object]:
        artifact = build_inline_artifact(
            artifact_id=f"{source_id}:sanitized",
            role=ArtifactRole.SANITIZED,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=source_id,
            data=analysis_result.sanitized_docx_bytes,
        )
        source_text_by_id = getattr(analysis_result, "source_text_by_id", None) or {}
        document_char_count = sum(len(text or "") for text in source_text_by_id.values())
        return build_source_output_payload(
            source_id=source_id,
            source_type=self.file_kind,
            analysis_result=analysis_result,
            profile=profile,
            artifacts=[artifact],
            extra={"metadata": {"document_char_count": document_char_count}},
        )


def register_builtin_analyzers(registry: AnalyzerRegistry) -> None:
    registry.register(file_kind="pdf", analyzer=PdfFileAnalyzer(), replace=True)
    registry.register(file_kind="xlsx", analyzer=XlsxFileAnalyzer(), replace=True)
    registry.register(file_kind="docx", analyzer=DocxFileAnalyzer(), replace=True)
    registry.register(file_kind="image", analyzer=ImageFileAnalyzer(), replace=True)
    registry.register(file_kind="text", analyzer=TextFileAnalyzer(), replace=True)
