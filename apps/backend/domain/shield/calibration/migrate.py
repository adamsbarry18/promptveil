"""Schema migrators for ``shield_calibration`` documents."""

from __future__ import annotations

from typing import Any

from core.config.lifecycle import register_migrator
from core.config.types import DocumentType


def migrate_shield_calibration(
    payload: dict[str, Any],
    from_version: int,
    to_version: int,
) -> dict[str, Any]:
    """Migrate calibration YAML between schema versions.

    v2 → v3: drop ``critical`` from ``policy_snapshot`` entries (coverage SSOT
    is CorpusBudgets; EntityPolicy no longer carries the flag).
    """
    _ = to_version
    data = dict(payload)
    if from_version < 3:
        snapshot = data.get("policy_snapshot")
        if isinstance(snapshot, dict):
            cleaned: dict[str, Any] = {}
            for entity, entry in snapshot.items():
                if isinstance(entry, dict):
                    cleaned[entity] = {
                        key: value for key, value in entry.items() if key != "critical"
                    }
                else:
                    cleaned[entity] = entry
            data["policy_snapshot"] = cleaned
    return data


register_migrator(
    DocumentType.SHIELD_CALIBRATION.value,
    migrate_shield_calibration,
)
