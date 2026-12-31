from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from core.json_types import JsonObject
from domain.shield.scanners.base import ScanDetection
from domain.shield.schemas import (
    AnalysisSourceOutput,
    ImageRedactionBox,
    OcrInput,
    ScanProfile,
    ShieldMatch,
    UnifiedAnalysisResponse,
)


class PolicyAction(StrEnum):
    ALLOW = "allow"
    ALERT = "alert"
    SANITIZE = "sanitize"
    BLOCK = "block"


class PolicyRule(BaseModel):
    """Client-provided shield rule evaluated by the stateless backend."""

    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    action: PolicyAction = PolicyAction.SANITIZE
    severity: str = "medium"
    data_category: str = "pii"
    enabled: bool = True
    entities: list[str] = Field(default_factory=list)
    banned_words: list[str] = Field(default_factory=list)
    regex_patterns: list[str] = Field(default_factory=list)
    applied_languages: list[str] | None = None


class ViolatedPolicySummary(BaseModel):
    id: str
    name: str
    action: PolicyAction
    severity: str
    data_category: str
    match_count: int = 0


class PromptShieldRequest(BaseModel):
    """Prompt evaluation request accepting either ``policies`` or raw ``scan_profile``."""

    model_config = ConfigDict(extra="ignore")

    prompt: str
    request_meta: JsonObject = Field(default_factory=dict)
    policies: list[PolicyRule] | None = None
    scan_profile: ScanProfile | None = None
    language: str | None = None


class ShieldAnalysisResponse(BaseModel):
    """Policy-aware shield decision response returned to the extension."""

    action: PolicyAction = PolicyAction.ALLOW
    violated_policies: list[ViolatedPolicySummary] = Field(default_factory=list)
    scan_detections: list[ScanDetection] = Field(default_factory=list)
    matches: list[ShieldMatch] = Field(default_factory=list)
    overall_risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    outputs: list[AnalysisSourceOutput] = Field(default_factory=list)
    sanitized_prompt: str | None = None
    redaction_boxes: list[ImageRedactionBox] = Field(default_factory=list)
    ocr_text: str | None = None
    metadata: JsonObject = Field(default_factory=dict)
    engine_mode: str = "presidio"


class EngineCapabilities(BaseModel):
    presidio: bool = True
    builtin_detector: bool = True
    spacy_models: bool = False
    onnx_inference: bool = False
    onnx_model: str | None = None
    ocr_available: bool = False


class HealthStatusResponse(BaseModel):
    status: str = "ok"
    version: str = "0.1.0"
    engine: EngineCapabilities


__all__ = [
    "AnalysisSourceOutput",
    "EngineCapabilities",
    "ShieldAnalysisResponse",
    "ShieldMatch",
    "HealthStatusResponse",
    "ImageRedactionBox",
    "OcrInput",
    "PolicyAction",
    "PolicyRule",
    "PromptShieldRequest",
    "ScanDetection",
    "ScanProfile",
    "UnifiedAnalysisResponse",
    "ViolatedPolicySummary",
]
