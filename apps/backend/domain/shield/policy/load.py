"""Load shield detection intentions from the offline config document."""

from __future__ import annotations

from pathlib import Path

from core.config.document import DocumentSpec
from core.config.paths import AI_ROOT
from core.config.provenance import ConfigLayer
from core.config.store import load_document
from core.config.types import DocumentType
from domain.shield.policy.schemas import DetectionIntentions

SHIELD_POLICY_PATH = (
    AI_ROOT / "configs" / "offline" / "policy" / "shield.policy.yml"
)

SHIELD_POLICY_SPEC = DocumentSpec(
    document_type=DocumentType.SHIELD_POLICY,
    model=DetectionIntentions,
    layer=ConfigLayer.POLICY,
    default_path=SHIELD_POLICY_PATH,
    label="shield detection intentions",
    provenance_key="shield_policy",
)


def load_detection_intentions(
    policy_path: Path = SHIELD_POLICY_PATH,
) -> DetectionIntentions:
    """Load offline detection intentions. Online boot uses artifact policy_snapshot instead."""
    return load_document(SHIELD_POLICY_SPEC, policy_path).config
