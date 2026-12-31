"""Paths and resolution for shield runtime defaults."""

from __future__ import annotations

from pathlib import Path

from core.config.document import DocumentSpec
from core.config.paths import AI_ROOT
from core.config.provenance import ConfigLayer, ProvenanceMap
from core.config.store import load_document
from core.config.types import DocumentType
from domain.shield.config.schemas import ShieldDefaults

SHIELD_DEFAULTS_PATH = AI_ROOT / "configs" / "runtime" / "base" / "shield.yml"

SHIELD_DEFAULTS_SPEC = DocumentSpec(
    document_type=DocumentType.SHIELD_DEFAULTS,
    model=ShieldDefaults,
    layer=ConfigLayer.DEFAULTS,
    default_path=SHIELD_DEFAULTS_PATH,
    label="shield base config",
    provenance_key="base",
)


def resolve_shield_defaults(
    defaults_path: Path = SHIELD_DEFAULTS_PATH,
) -> tuple[ShieldDefaults, ProvenanceMap]:
    """Load and validate the defaults document via the shared DocumentStore."""
    loaded = load_document(SHIELD_DEFAULTS_SPEC, defaults_path)
    return loaded.config, loaded.provenance
