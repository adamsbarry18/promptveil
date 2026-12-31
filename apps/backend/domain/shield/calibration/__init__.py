"""Shield score calibration (raw recognizer score → P(TP))."""

# Register schema migrators on import (fail-closed load path).
from domain.shield.calibration import migrate as _migrate  # noqa: F401
from domain.shield.calibration.apply import (
    apply_calibrator,
    calibrate_score,
    threshold_for,
)
from domain.shield.calibration.snapshot import snapshot_shield_policy
from domain.shield.calibration.types import (
    SHIELD_CALIBRATION_CANDIDATE_ARTIFACT,
    SHIELD_CALIBRATION_REPORT_ARTIFACT,
    THRESHOLD_MAX,
    THRESHOLD_MIN,
    CalibrationArtifact,
    CalibrationReport,
    IdentityCalibrator,
    LookupCalibrator,
    PlattCalibrator,
    calibrator_key,
    coerce_calibration_artifact,
    resolve_calibrator,
)

__all__ = [
    "THRESHOLD_MAX",
    "THRESHOLD_MIN",
    "SHIELD_CALIBRATION_CANDIDATE_ARTIFACT",
    "SHIELD_CALIBRATION_REPORT_ARTIFACT",
    "CalibrationArtifact",
    "CalibrationReport",
    "IdentityCalibrator",
    "LookupCalibrator",
    "PlattCalibrator",
    "apply_calibrator",
    "calibrate_score",
    "calibrator_key",
    "coerce_calibration_artifact",
    "resolve_calibrator",
    "snapshot_shield_policy",
    "threshold_for",
]
