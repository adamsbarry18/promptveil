"""Executable PolicyEnforcement checks (not documentation-only flags)."""

from __future__ import annotations

from typing import Any

from core.config.spec import TaskSpec
from core.config.types import PolicyEnforcement


def enforce_online_snapshot(
    spec: TaskSpec[Any],
    *,
    policy_snapshot: object,
) -> None:
    """Online compose for SNAPSHOT tasks must use embedded policy, never live YAML.

    ``policy_snapshot`` must be a non-empty mapping when SNAPSHOT is declared.
    """
    if PolicyEnforcement.SNAPSHOT not in spec.policy_enforcement:
        return
    if not isinstance(policy_snapshot, dict) or not policy_snapshot:
        raise ValueError(
            f"{spec.key}: PolicyEnforcement.SNAPSHOT requires a non-empty "
            f"embedded policy_snapshot on the promoted artifact; online boot "
            f"must not load the live offline policy YAML"
        )
