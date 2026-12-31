"""Shared config vocabulary: document types, reload policy, task identity."""

from __future__ import annotations

from enum import StrEnum


class DocumentType(StrEnum):
    """Canonical schema_version keys - must match CURRENT_SCHEMA_VERSION."""

    SHIELD_DEFAULTS = "shield_defaults"
    SHIELD_CALIBRATION = "shield_calibration"
    SHIELD_POLICY = "shield_policy"
    SHIELD_ENGINE = "shield_engine"
    SHIELD_ENTITY_CATALOG = "shield_entity_catalog"


class ReloadPolicy(StrEnum):
    """Whether a config change can take effect without process restart."""

    HOT = "hot"
    RESTART_REQUIRED = "restart_required"


class PolicyEnforcement(StrEnum):
    """Where offline policy intentions are applied at runtime."""

    SNAPSHOT = "snapshot"


class TaskName(StrEnum):
    """Registry keys for promoted artifacts."""

    SHIELD_CALIBRATION = "shield_calibration"
