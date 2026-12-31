"""Typed run knobs for offline shield ZenML pipelines.

Semantic SSOT for pipeline YAML parameters (Field descriptions). Values live
in ``configs/offline/examples/*.yaml``. Policy gates live in
``DetectionIntentions`` / ``shield.policy.yml`` — never here.

Pipelines keep flat kwargs for ZenML YAML binding and validate through these
models at entry.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from domain.shield.evaluation.corpus.budgets import (
    CorpusBudgets,
    default_corpus_budgets,
)
from domain.shield.evaluation.corpus.paths import (
    DEFAULT_DATA_DIR_REL,
    DEFAULT_DATASET_LABEL,
)
from domain.shield.evaluation.split import DEFAULT_HOLDOUT_RATIO, DEFAULT_SPLIT_SEED

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class ShieldPrepareParams(BaseModel):
    """Run knobs for ``shield_corpus_prepare`` — corpus/compute only."""

    model_config = _FROZEN

    dataset_label: str = Field(
        default=DEFAULT_DATASET_LABEL,
        description=(
            "Label stamped on the emitted corpus split. "
            "Grain: artifact metadata. When: prepare. Not a promote gate."
        ),
    )
    data_dir: str = Field(
        default=DEFAULT_DATA_DIR_REL,
        description=(
            "Banks root (carriers/ + fillers/), relative to apps/ai or absolute. "
            "Grain: filesystem. When: prepare. Not policy floors."
        ),
    )
    seed: int = Field(
        default=42,
        description=(
            "RNG seed for synthetic case generation. "
            "Grain: generation. When: prepare. Not fit_select_split_seed."
        ),
    )
    budgets: CorpusBudgets = Field(
        default_factory=default_corpus_budgets,
        description=(
            "Typed injection density per (slot_family, entity): "
            "carriers_per_filler + ocr_fraction. "
            "Grain: generation. When: prepare. Sole density knob."
        ),
    )
    include_ocr_text: bool = Field(
        default=True,
        description=(
            "Include image_ocr source cases in the split. "
            "Grain: generation. When: prepare. Not eval required_source_types."
        ),
    )
    holdout_ratio: float = Field(
        default=DEFAULT_HOLDOUT_RATIO,
        description=(
            "Fraction of cases reserved for holdout. "
            "Grain: case partition. When: prepare. "
            "Not select_fold_ratio (tune text folds)."
        ),
    )
    split_seed: int = Field(
        default=DEFAULT_SPLIT_SEED,
        description=(
            "RNG seed for train/holdout case partition. "
            "Grain: case partition. When: prepare. "
            "Not fit_select_split_seed."
        ),
    )

    @field_validator("holdout_ratio")
    @classmethod
    def _holdout_ratio(cls, value: float) -> float:
        if not 0.0 < value < 1.0:
            raise ValueError(f"holdout_ratio must be in (0, 1); got {value}")
        return value


class ShieldTuneParams(BaseModel):
    """Run knobs for ``shield_threshold_tuning`` — corpus/compute only.

    Never put promote gates here (``min_holdout_*``, ``default_target_recall``, …).
    """

    model_config = _FROZEN

    max_rows: int = Field(
        default=0,
        ge=0,
        description=(
            "Cap scored train texts (0 = all). "
            "Grain: text. When: tune corpus extract. Not a promote gate."
        ),
    )
    threshold_step: float = Field(
        default=0.05,
        description=(
            "Grid step for threshold sweep on the select fold. "
            "Grain: score grid only. When: tune strategies. "
            "Not policy recall/FPR floors."
        ),
    )
    required_entities: list[str] | None = Field(
        default=None,
        description=(
            "Entities that must appear with enough positives; None → "
            "budgeted entities from the corpus split. Grain: corpus filter. "
            "When: tune extract. Not promote holdout floors."
        ),
    )
    required_tags: list[str] | None = Field(
        default=None,
        description=(
            "Corpus tags that must be present. Grain: corpus filter. "
            "When: tune extract. Not policy sample floors."
        ),
    )
    required_source_types: list[str] | None = Field(
        default=None,
        description=(
            "Source types that must be present (prompt, image_ocr, …). "
            "Grain: corpus filter. When: tune extract. Not prepare include_ocr_text."
        ),
    )
    workers: int = Field(
        default=1,
        ge=1,
        description=(
            "Parallel workers for corpus scoring. "
            "Grain: compute. When: tune score step. Not a quality gate."
        ),
    )
    require_language_coverage: bool = Field(
        default=False,
        description=(
            "Enforce min_language_positive_samples on publish evidence. "
            "Grain: coverage check. When: tune publish. "
            "Floor values still come from policy."
        ),
    )

    @field_validator("threshold_step")
    @classmethod
    def _threshold_step(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("threshold_step must be greater than 0")
        return value


class ShieldEvalParams(BaseModel):
    """Run knobs for ``shield_evaluation`` / ``shield_evaluation_compare``.

    Case filters and compute only — never ``min_holdout_*`` promote floors.
    """

    model_config = _FROZEN

    filter_tag: str | None = Field(
        default=None,
        description=(
            "Keep holdout cases with this tag only. "
            "Grain: case filter. When: eval/compare extract. "
            "Not a promote floor."
        ),
    )
    filter_id: str | None = Field(
        default=None,
        description=(
            "Keep a single holdout case by id. "
            "Grain: case filter. When: eval/compare extract. Not min_holdout_cases."
        ),
    )
    sample_size: int | None = Field(
        default=None,
        description=(
            "Optional subsample of holdout cases after filters. "
            "Grain: case sample. When: eval/compare extract. "
            "Not min_holdout_cases (policy promote floor)."
        ),
    )
    min_case_count: int = Field(
        default=0,
        ge=0,
        description=(
            "Fail the run if filtered holdout size is below this "
            "(pipeline filter, not promote). Grain: case count. "
            "When: eval/compare extract. Confused with min_holdout_cases."
        ),
    )
    required_tags: list[str] | None = Field(
        default=None,
        description=(
            "Tags that must appear in the filtered holdout set. "
            "Grain: case filter. When: eval/compare extract. Not policy gates."
        ),
    )
    required_source_types: list[str] | None = Field(
        default=None,
        description=(
            "Source types that must appear in the filtered holdout set. "
            "Grain: case filter. When: eval/compare extract. Not policy gates."
        ),
    )
    workers: int = Field(
        default=1,
        ge=1,
        description=(
            "Parallel workers for holdout case execution. "
            "Grain: compute. When: eval/compare case run. Not a quality gate."
        ),
    )
