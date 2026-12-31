"""Shield offline detection policy (intentions, not operational scores)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.config.validators import validate_unit_interval

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class EntityPolicy(BaseModel):
    """Per-entity intention override (also embedded in ``policy_snapshot``).

    Adding a required field requires bumping
    ``CURRENT_SCHEMA_VERSION["shield_calibration"]`` — boot fails closed
    if an old seed cannot load.
    """

    model_config = _FROZEN

    target_recall: float | None = Field(
        default=None,
        description="Override of default_target_recall (tune entity recall, not holdout anon).",
    )
    max_fpr_clean: float | None = Field(
        default=None,
        description="Override of default_max_fpr_clean (tune + promote).",
    )
    max_fpr_hardneg: float | None = Field(
        default=None,
        description="Override of default_max_fpr_hardneg (tune + promote).",
    )
    min_holdout_recall: float | None = Field(
        default=None,
        description=(
            "Holdout promote/compare floor on the Wilson lower bound of "
            "per-entity detection recall (tp / (tp + fn)). Absent is a "
            "contract failure; there is no global default."
        ),
    )

    @field_validator("target_recall", "min_holdout_recall")
    @classmethod
    def _recall_range(cls, value: float | None) -> float | None:
        if value is None:
            return None
        return validate_unit_interval(value, label="recall")

    @field_validator("max_fpr_clean", "max_fpr_hardneg")
    @classmethod
    def _fpr_range(cls, value: float | None) -> float | None:
        if value is None:
            return None
        return validate_unit_interval(value, label="max_fpr")


class DetectionIntentions(BaseModel):
    """Offline tune/promote intentions. Online boot uses ``policy_snapshot`` only.

    Gate scalars are required YAML keys. FPR floors are shared by tune Wilson
    claims and holdout promote. Field descriptions are the semantic SSOT;
    YAML holds values; ops docs hold the layer map.
    """

    model_config = _FROZEN

    schema_version: int = Field(
        default=3,
        description="Policy document schema version (not calibration seed schema_version).",
    )
    default_target_recall: float = Field(
        description=(
            "Min per-entity detection recall on the select fold (tune cutoffs). "
            "Not holdout anonymization recall."
        ),
    )
    default_max_fpr_clean: float = Field(
        description="Max clean FPR (select-fold Wilson + holdout promote). Not ECE.",
    )
    default_max_fpr_hardneg: float = Field(
        description="Max hardneg FPR (select-fold Wilson + holdout promote). Not ECE.",
    )
    min_positive_samples: int = Field(
        description="Min positive texts per required entity (tune eligibility).",
    )
    min_language_positive_samples: int = Field(
        description="Min positives per language × entity when language coverage is required.",
    )
    min_clean_samples: int = Field(
        description="Min clean texts for fit+select eligibility (also raised for Wilson).",
    )
    min_hardneg_samples: int = Field(
        description="Min hardneg texts for fit+select eligibility (also raised for Wilson).",
    )
    max_ece: float = Field(
        description="Max fit-fold ECE (calibrator quality gate, not operating-point FPR).",
    )
    max_ece_relative_regression: float | None = Field(
        description="Max relative ECE regression vs baseline; null disables.",
    )
    require_holdout_eval: bool = Field(
        default=True,
        description="Promote requires a pinned holdout eval_report.",
    )
    min_holdout_cases: int = Field(
        default=200,
        ge=0,
        description="Min holdout cases for promote/compare (not eval min_case_count).",
    )
    min_holdout_anonymization_recall: float = Field(
        default=0.90,
        description=(
            "Holdout promote floor: fraction of positive cases redacted (anonymization-first). "
            "Distinct from default_target_recall."
        ),
    )
    slack_recall_epsilon: float = Field(
        default=0.02,
        description="Slack ε for slack_recall strategy (recall ≥ r* − ε).",
    )
    select_fold_ratio: float = Field(
        default=0.30,
        description="Select-fold text fraction (fit uses 1 − ratio). Not prepare holdout_ratio.",
    )
    fit_select_split_seed: int = Field(
        default=17,
        description="RNG seed for fit/select partition (not prepare split_seed).",
    )
    train_case_eval_sample_size: int = Field(
        default=80,
        ge=1,
        description="Stratified train-case replay budget for shippable evidence.",
    )
    train_anonymization_delta: float = Field(
        default=0.02,
        description="Require train_anon ≥ min_holdout_anonymization_recall + δ.",
    )
    require_train_anonymization_gate: bool = Field(
        default=True,
        description="Fail default-strategy publish when train anonymization gate misses.",
    )
    entities: dict[str, EntityPolicy] = Field(
        default_factory=dict,
        description="Per-entity overrides (recall / FPR ceilings / holdout recall floors).",
    )

    @field_validator(
        "default_target_recall",
        "default_max_fpr_clean",
        "default_max_fpr_hardneg",
        "max_ece",
        "min_holdout_anonymization_recall",
        "slack_recall_epsilon",
        "train_anonymization_delta",
    )
    @classmethod
    def _default_rates(cls, value: float) -> float:
        return validate_unit_interval(value, label="policy rate")

    @field_validator("select_fold_ratio")
    @classmethod
    def _select_fold_ratio(cls, value: float) -> float:
        ratio = validate_unit_interval(value, label="select_fold_ratio")
        if not 0.0 < ratio < 1.0:
            raise ValueError(f"select_fold_ratio must be in (0, 1); got {ratio}")
        return ratio

    @field_validator("max_ece_relative_regression")
    @classmethod
    def _ece_regression(cls, value: float | None) -> float | None:
        if value is None:
            return None
        return validate_unit_interval(value, label="max_ece_relative_regression")

    def target_recall_for(self, entity: str) -> float:
        entry = self.entities.get(entity)
        if entry is not None and entry.target_recall is not None:
            return entry.target_recall
        return self.default_target_recall

    def max_fpr_clean_for(self, entity: str) -> float:
        entry = self.entities.get(entity)
        if entry is not None and entry.max_fpr_clean is not None:
            return entry.max_fpr_clean
        return self.default_max_fpr_clean

    def max_fpr_hardneg_for(self, entity: str) -> float:
        entry = self.entities.get(entity)
        if entry is not None and entry.max_fpr_hardneg is not None:
            return entry.max_fpr_hardneg
        return self.default_max_fpr_hardneg

    def min_holdout_recall_for(self, entity: str) -> float | None:
        """Return the per-entity holdout recall floor, or ``None`` if absent."""
        entry = self.entities.get(entity)
        if entry is None:
            return None
        return entry.min_holdout_recall

    def recall_targets(self) -> dict[str, float]:
        return {entity: self.target_recall_for(entity) for entity in self.entities}

    def max_fpr_clean_targets(self) -> dict[str, float]:
        return {entity: self.max_fpr_clean_for(entity) for entity in self.entities}

    def max_fpr_hardneg_targets(self) -> dict[str, float]:
        return {entity: self.max_fpr_hardneg_for(entity) for entity in self.entities}
