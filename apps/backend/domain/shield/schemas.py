from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, Field

from core.json_types import JsonObject
from domain.shield.artifacts.models import SourceArtifact
from domain.shield.core.models import ShieldMatch, ScanProfile
from domain.shield.scanners.base import ScanDetection

__all__ = [
    "ScanProfile",
    "ShieldMatch",
    "PromptAnalysisRequest",
    "ImageRedactionBox",
    "OcrInput",
    "AnalysisSourceOutput",
    "UnifiedAnalysisResponse",
    "SourceArtifact",
    "ReadableUploadedFile",
    "AnalyzePayload",
]

# ------------ Prompt Analysis ------------


class PromptAnalysisRequest(BaseModel):
    """Request for chat analysis"""

    prompt: str
    request_meta: JsonObject = Field(default_factory=dict)
    scan_profile: ScanProfile


class ImageRedactionBox(BaseModel):
    """Bounding box in image OCR coordinates."""

    left: int
    top: int
    width: int
    height: int
    entity: str
    score: float
    text: str


class OcrInput(BaseModel):
    """One OCR payload to analyze."""

    ocr_result: dict[str, list[object]]
    source_id: str = "image"


class ReadableUploadedFile(Protocol):
    """Minimal async upload-file interface consumed by shield analysis."""

    filename: str | None
    size: int | None

    def read(self, size: int = -1) -> Awaitable[bytes]: ...


@dataclass
class AnalyzePayload:
    """Normalized request payload for file analysis."""

    scan_profile: ScanProfile
    request_meta: JsonObject = field(default_factory=dict)
    ocr_inputs: list[OcrInput] = field(default_factory=list)
    files: list[ReadableUploadedFile] = field(default_factory=list)


class AnalysisSourceOutput(BaseModel):
    """Normalized output for one analyzed source."""

    source_id: str
    source_type: str
    scan_detections: list[ScanDetection]
    matches: list[ShieldMatch] = Field(default_factory=list)
    overall_risk_score: float = Field(ge=0.0, le=1.0)
    artifacts: list[SourceArtifact] = Field(default_factory=list)
    sanitized_prompt: str | None = None
    redaction_boxes: list[ImageRedactionBox] = Field(default_factory=list)
    ocr_text: str | None = None
    metadata: JsonObject = Field(default_factory=dict)


class UnifiedAnalysisResponse(BaseModel):
    """Unified response with normalized outputs across all inputs."""

    scan_detections: list[ScanDetection]
    matches: list[ShieldMatch] = Field(default_factory=list)
    overall_risk_score: float = Field(ge=0.0, le=1.0)
    outputs: list[AnalysisSourceOutput] = Field(default_factory=list)
    sanitized_prompt: str | None = None
    redaction_boxes: list[ImageRedactionBox] = Field(default_factory=list)
    ocr_text: str | None = None
    metadata: JsonObject = Field(default_factory=dict)
