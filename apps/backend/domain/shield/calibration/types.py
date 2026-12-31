"""Shield score-calibration artifact contracts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from domain.shield.policy.schemas import EntityPolicy

_FROZEN = ConfigDict(frozen=True, extra="forbid")

CalibrationKind = Literal["none", "platt", "lookup"]
SHIELD_CALIBRATION_CANDIDATE_ARTIFACT = "shield_calibration_candidate"
SHIELD_CALIBRATION_REPORT_ARTIFACT = "shield_calibration_report"

# Inclusive band for operational thresholds (rejects accept-all / reject-all).
THRESHOLD_MIN = 0.05
THRESHOLD_MAX = 0.95


def calibrator_key(recognizer: str, language: str | None = None) -> str:
    """Canonical calibrator lookup key: ``recognizer`` or ``recognizer:language``."""
    recognizer_key = str(recognizer or "unknown").strip() or "unknown"
    language_key = str(language or "").strip()
    if language_key:
        return f"{recognizer_key}:{language_key}"
    return recognizer_key


def lookup_table_key(score: float) -> str:
    """Stable string key for discrete score → P(TP) tables."""
    return format(round(float(score), 6), "f").rstrip("0").rstrip(".") or "0"


class PlattCalibrator(BaseModel):
    model_config = _FROZEN

    kind: Literal["platt"] = "platt"
    platt_a: float
    platt_b: float


class LookupCalibrator(BaseModel):
    """Discrete score → P(TP) table (pattern / regex recognizers)."""

    model_config = _FROZEN

    kind: Literal["lookup"] = "lookup"
    # string keys so YAML stays stable ("0.4" → 0.88)
    table: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _non_empty_table(self) -> Self:
        if not self.table:
            raise ValueError("lookup calibrator table must be non-empty")
        return self


class IdentityCalibrator(BaseModel):
    model_config = _FROZEN

    kind: Literal["none"] = "none"


Calibrator = Annotated[
    PlattCalibrator | LookupCalibrator | IdentityCalibrator,
    Field(discriminator="kind"),
]


def resolve_calibrator(
    calibrators: Mapping[str, Calibrator],
    recognizer: str,
    language: str | None = None,
) -> Calibrator | None:
    """Look up a calibrator by ``recognizer:language``, then ``recognizer``."""
    if language:
        keyed = calibrators.get(calibrator_key(recognizer, language))
        if keyed is not None:
            return keyed
    return calibrators.get(calibrator_key(recognizer))


class CalibratorReport(BaseModel):
    model_config = _FROZEN

    key: str
    kind: CalibrationKind
    n: int
    n_positive: int
    n_negative: int
    ece: float | None = None


class CalibrationReport(BaseModel):
    """Sidecar metrics for a calibration artifact."""

    model_config = _FROZEN

    model_version: str = ""
    calibrators: list[CalibratorReport] = Field(default_factory=list)
    coverage: dict[str, dict[str, int]] = Field(default_factory=dict)


class CalibrationArtifact(BaseModel):
    """Machine-produced mapping from raw scores to P(TP), plus entity cutoffs.

    Keys in ``calibrators`` are ``recognizer`` or ``recognizer:language``.
    ``thresholds`` are language-agnostic cutoffs on the calibrated scale.
    ``policy_snapshot`` embeds offline :class:`~domain.shield.policy.schemas.EntityPolicy`
    intentions at fit/promote time (online boot never loads live policy YAML).
    """

    model_config = _FROZEN

    schema_version: int
    version: str
    model_pins: dict[str, str] = Field(default_factory=dict)
    calibrators: dict[str, Calibrator] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)
    policy_snapshot: dict[str, EntityPolicy] = Field(default_factory=dict)

    @field_validator("version")
    @classmethod
    def _version_non_empty(cls, value: str) -> str:
        if not str(value or "").strip():
            raise ValueError("version must be non-empty")
        return value

    @field_validator("thresholds")
    @classmethod
    def _threshold_band(cls, value: dict[str, float]) -> dict[str, float]:
        for entity, threshold in value.items():
            score = float(threshold)
            if not THRESHOLD_MIN <= score <= THRESHOLD_MAX:
                raise ValueError(
                    f"thresholds.{entity}={score} outside "
                    f"[{THRESHOLD_MIN}, {THRESHOLD_MAX}]"
                )
        return value

    def calibrator_for(self, recognizer: str, language: str | None = None) -> Calibrator | None:
        return resolve_calibrator(self.calibrators, recognizer, language)

    def has_active_calibrators(self) -> bool:
        """True when any non-identity calibrator is present."""
        return any(calibrator.kind != "none" for calibrator in self.calibrators.values())


def coerce_calibration_artifact(value: Any) -> CalibrationArtifact:
    """Accept a typed artifact or a validated mapping payload."""
    if isinstance(value, CalibrationArtifact):
        return value
    return CalibrationArtifact.model_validate(value)
