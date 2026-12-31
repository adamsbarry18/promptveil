"""Apply a shield calibration artifact to raw recognizer scores."""

from __future__ import annotations

import math

from domain.shield.calibration.types import (
    CalibrationArtifact,
    Calibrator,
    LookupCalibrator,
    PlattCalibrator,
    lookup_table_key,
)
from domain.shield.calibration.math_utils import sigmoid


def _logit(probability: float) -> float:
    clipped = min(1.0 - 1e-6, max(1e-6, float(probability)))
    return math.log(clipped / (1.0 - clipped))


def apply_calibrator(raw_score: float, calibrator: Calibrator | None) -> float:
    """Map a raw recognizer score to an approximate P(TP)."""
    score = min(1.0, max(0.0, float(raw_score)))
    if calibrator is None:
        return score
    match calibrator.kind:
        case "none":
            return score
        case "platt":
            assert isinstance(calibrator, PlattCalibrator)
            return sigmoid(calibrator.platt_a * _logit(score) + calibrator.platt_b)
        case "lookup":
            assert isinstance(calibrator, LookupCalibrator)
            key = lookup_table_key(score)
            if key not in calibrator.table:
                raise KeyError(
                    f"lookup calibrator has no entry for score key {key!r} "
                    f"(raw_score={raw_score})"
                )
            return float(calibrator.table[key])
    raise TypeError(f"unsupported calibrator kind: {calibrator.kind!r}")


def calibrate_score(
    artifact: CalibrationArtifact,
    *,
    raw_score: float,
    recognizer: str,
    language: str | None = None,
) -> float:
    return apply_calibrator(
        raw_score,
        artifact.calibrator_for(recognizer, language),
    )


def threshold_for(artifact: CalibrationArtifact, entity: str) -> float:
    """Return the calibrated cutoff for ``entity`` (fail-closed if missing)."""
    try:
        return float(artifact.thresholds[entity])
    except KeyError as error:
        raise KeyError(
            f"calibration thresholds missing entity {entity!r}; "
            "every allowlisted entity must have an explicit cutoff"
        ) from error
