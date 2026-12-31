"""Shield contract-layer configuration (engine NLP / recognizers)."""

from domain.shield.contract.engine import (
    ENGINE_CONFIG_PATH,
    ENTITY_VALID_LANGUAGES,
    SHIELD_ENGINE_SPEC,
    ShieldEngineConfig,
    get_shield_nlp_configuration,
    get_shield_recognizer_registry_configuration,
    load_shield_engine_config,
)

__all__ = [
    "ENGINE_CONFIG_PATH",
    "ENTITY_VALID_LANGUAGES",
    "SHIELD_ENGINE_SPEC",
    "ShieldEngineConfig",
    "get_shield_nlp_configuration",
    "get_shield_recognizer_registry_configuration",
    "load_shield_engine_config",
]
