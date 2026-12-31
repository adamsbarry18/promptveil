"""Pydantic schemas for shield runtime defaults (extra=forbid)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

_FROZEN = ConfigDict(frozen=True, extra="forbid")

PdfOcrHybridMode = Literal["auto", "always", "never"]
PdfScanParallelismMode = Literal["auto", "unit", "chunk", "off"]
PdfDeliveryMode = Literal["auto", "sync", "async"]
PdfArtifactMode = Literal["inline", "external", "auto"]


class EntityAllowlist(BaseModel):
    """Entity allowlist for shield detection (schema identity only).

    Cutoffs live in the calibration artifact ``thresholds`` — never here.
    """

    model_config = _FROZEN

    entities: list[str]

    @field_validator("entities")
    @classmethod
    def _normalize_entities(cls, value: list[str]) -> list[str]:
        cleaned = [str(entity).strip() for entity in value if str(entity).strip()]
        if not cleaned:
            raise ValueError("entity_allowlist must declare entities")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("entity_allowlist.entities must not contain duplicates")
        return cleaned

    def known_entity_names(self) -> frozenset[str]:
        return frozenset(self.entities)


class SpanConfig(BaseModel):
    model_config = _FROZEN

    entities: frozenset[str]

    @field_validator("entities", mode="before")
    @classmethod
    def _entities_set(cls, value: object) -> frozenset[str]:
        if isinstance(value, (set, frozenset, list, tuple)):
            cleaned = frozenset(str(item).strip().upper() for item in value if str(item).strip())
            if not cleaned:
                raise ValueError("entity.span.entities must declare at least one entity")
            return cleaned
        raise ValueError("entity.span.entities must be a list of entity names")


class EntityDebugConfig(BaseModel):
    model_config = _FROZEN

    detailed: bool
    max_detailed_debug_logs: int


class EntityConfig(BaseModel):
    model_config = _FROZEN

    span: SpanConfig
    debug: EntityDebugConfig


class ChunkingConfig(BaseModel):
    model_config = _FROZEN

    default_chunk_size: int
    default_chunk_overlap: int
    min_chunk_size: int
    language_detection_sample_size: int


class RegexConfig(BaseModel):
    model_config = _FROZEN

    max_pattern_length: int
    max_matches_per_pattern: int
    match_timeout_seconds: float
    max_inflight_regex_tasks: int


class JsonPreprocessingConfig(BaseModel):
    model_config = _FROZEN

    enabled: bool
    max_block_bytes: int
    max_nodes: int
    max_depth: int
    max_value_chars: int
    max_values: int


class ParallelismConfig(BaseModel):
    model_config = _FROZEN

    chunk_scan_workers: int
    unit_scan_workers: int
    chunk_scan_parallel_min_unique_chunks: int
    unit_scan_parallel_min_prepared_units: int


class PdfOcrConfig(BaseModel):
    model_config = _FROZEN

    image_ocr_min_bytes: int
    image_ocr_min_pixels: int
    ocr_max_workers: int
    ocr_parallel_min_jobs: int
    ocr_batch_size: int
    hybrid_image_ocr_mode: PdfOcrHybridMode
    hybrid_image_ocr_min_text_chars: int
    hybrid_image_ocr_min_text_page_ratio: float
    hybrid_image_ocr_min_chars_per_text_page: int
    scan_parallelism_mode: PdfScanParallelismMode


class ConcurrencyConfig(BaseModel):
    model_config = _FROZEN

    max_inflight_analyses: int
    max_cpu_parallel_slots: int
    max_concurrent_ocr: int
    analysis_slot_wait_seconds: float
    capacity_lease_wait_seconds: float
    capacity_dir: str | None = None


class PdfDeliveryConfig(BaseModel):
    model_config = _FROZEN

    mode: PdfDeliveryMode
    sync_max_bytes: int
    sync_max_pages: int
    sync_max_base64_chars: int
    async_min_bytes: int
    async_min_pages: int


class PdfArtifactConfig(BaseModel):
    model_config = _FROZEN

    mode: PdfArtifactMode
    inline_max_base64: int


class ResourceLimitsConfig(BaseModel):
    model_config = _FROZEN

    max_upload_bytes: int
    max_pdf_pages: int
    max_pdf_text_chars: int
    max_pdf_image_bytes: int
    max_image_pixels: int
    max_xlsx_entries: int
    max_xlsx_uncompressed_bytes: int
    max_xlsx_compression_ratio: float
    tesseract_timeout_seconds: float
    pdf_render_timeout_seconds: float


class ShieldDefaults(BaseModel):
    """Full shield runtime defaults document (PR + deploy)."""

    model_config = _FROZEN

    schema_version: int
    entity_allowlist: EntityAllowlist
    entity: EntityConfig
    chunking: ChunkingConfig
    regex: RegexConfig
    json_preprocessing: JsonPreprocessingConfig
    parallelism: ParallelismConfig
    pdf_ocr: PdfOcrConfig
    concurrency: ConcurrencyConfig
    pdf_delivery: PdfDeliveryConfig
    pdf_artifact: PdfArtifactConfig
    resource_limits: ResourceLimitsConfig
