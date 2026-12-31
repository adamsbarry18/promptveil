"""Typed Presidio engine contract (NLP + recognizer registry)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from core.config.document import DocumentSpec
from core.config.paths import AI_ROOT
from core.config.provenance import ConfigLayer
from core.config.store import load_document
from core.config.types import DocumentType

_FROZEN = ConfigDict(frozen=True, extra="forbid")

ENTITY_VALID_LANGUAGES: list[str] = ["en", "fr"]

ENGINE_CONFIG_PATH = (
    AI_ROOT / "domain" / "shield" / "scanners" / "engine-config.yml"
)


class NlpModelEntry(BaseModel):
    model_config = _FROZEN

    lang_code: str
    model_name: str


class NlpConfig(BaseModel):
    model_config = _FROZEN

    nlp_engine_name: str
    models: list[NlpModelEntry] = Field(default_factory=list)


class ShieldEngineConfig(BaseModel):
    """Contract-layer engine document — never ops-overridable."""

    model_config = _FROZEN

    schema_version: int = 1
    nlp: NlpConfig
    recognizers: dict[str, Any] = Field(default_factory=dict)


SHIELD_ENGINE_SPEC = DocumentSpec(
    document_type=DocumentType.SHIELD_ENGINE,
    model=ShieldEngineConfig,
    layer=ConfigLayer.CONTRACT,
    default_path=ENGINE_CONFIG_PATH,
    label="shield engine",
    provenance_key="shield_engine",
)


def load_shield_engine_config(
    path: str | Path = ENGINE_CONFIG_PATH,
) -> ShieldEngineConfig:
    config_path = Path(path)
    raw_path = config_path if config_path.is_absolute() else AI_ROOT / config_path
    return load_document(SHIELD_ENGINE_SPEC, raw_path).config


def get_shield_nlp_configuration() -> dict[str, Any]:
    return copy.deepcopy(
        load_shield_engine_config().nlp.model_dump(mode="python", exclude_none=True)
    )


def get_shield_recognizer_registry_configuration() -> dict[str, Any]:
    return copy.deepcopy(dict(load_shield_engine_config().recognizers))
