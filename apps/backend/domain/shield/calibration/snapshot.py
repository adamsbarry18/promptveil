"""Build calibration policy_snapshot entries from offline DetectionIntentions."""

from __future__ import annotations

from collections.abc import Iterable

from domain.shield.policy.schemas import DetectionIntentions, EntityPolicy


def snapshot_shield_policy(
    policy: DetectionIntentions,
    *,
    extra_entities: Iterable[str] = (),
) -> dict[str, EntityPolicy]:
    """Embed offline policy intentions into a calibration artifact snapshot."""
    entities = set(policy.entities) | {
        str(entity).strip() for entity in extra_entities if str(entity).strip()
    }
    return {
        entity: EntityPolicy(
            target_recall=policy.target_recall_for(entity),
            max_fpr_clean=policy.max_fpr_clean_for(entity),
            max_fpr_hardneg=policy.max_fpr_hardneg_for(entity),
            min_holdout_recall=policy.min_holdout_recall_for(entity),
        )
        for entity in sorted(entities)
    }
