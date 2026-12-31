"""Online serve set = promoted ``policy_snapshot`` keys (fail-closed gate)."""

from __future__ import annotations

from collections.abc import Collection

from domain.shield.config.bundle import ShieldConfigBundle
from domain.shield.core.models import ScanProfile
from domain.shield.errors import ShieldRequestError

ENTITIES_NOT_SERVED_CODE = "entities_not_served"


def served_entities(bundle: ShieldConfigBundle) -> frozenset[str]:
    """Entity ids claimable online: keys of the packaged promote snapshot."""
    return frozenset(bundle.calibration.policy_snapshot)


def require_scan_profile_served(
    profile: ScanProfile,
    *,
    served: Collection[str],
) -> None:
    """Reject ScanProfile entity ids outside the promoted serve set.

    Empty ``entities`` / ``redact_entities`` is OK. ``banned_words`` /
    ``regex_patterns`` are out of scope for this gate.
    """
    requested = set(profile.entities) | set(profile.redact_entities)
    bad = sorted(requested - set(served))
    if not bad:
        return
    raise ShieldRequestError(
        "ScanProfile entities not in promoted policy_snapshot (served set): "
        + ", ".join(bad)
        + ". Online serve set is keys(calibration.policy_snapshot) from the "
        "last promote PASS; allowlisted-but-unpromoted entities are rejected.",
        code=ENTITIES_NOT_SERVED_CODE,
        status_code=400,
    )
