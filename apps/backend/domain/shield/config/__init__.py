"""Shield online config package: schemas, registry, composer, defaults resolve."""

from domain.shield.config.bundle import (
    ShieldConfigBundle,
    clear_shield_runtime,
    compose_shield_config,
    ensure_shield_runtime,
    get_shield_bundle,
    init_shield_runtime,
    recompose_shield_runtime,
)
from domain.shield.config.catalog import (
    ENTITY_CATALOG_PATH,
    ENTITY_CATALOG_SPEC,
    EntityCatalog,
    EntityRegistry,
    eval_group,
    load_entity_catalog,
)
from domain.shield.config.defaults import (
    SHIELD_DEFAULTS_PATH,
    SHIELD_DEFAULTS_SPEC,
    resolve_shield_defaults,
)
from domain.shield.config.schemas import (
    ChunkingConfig,
    ConcurrencyConfig,
    EntityAllowlist,
    EntityConfig,
    ShieldDefaults,
    JsonPreprocessingConfig,
    ParallelismConfig,
    PdfArtifactConfig,
    PdfDeliveryConfig,
    PdfOcrConfig,
    RegexConfig,
    ResourceLimitsConfig,
    SpanConfig,
)
from domain.shield.config.served import (
    ENTITIES_NOT_SERVED_CODE,
    require_scan_profile_served,
    served_entities,
)

__all__ = [
    "ChunkingConfig",
    "ConcurrencyConfig",
    "ENTITIES_NOT_SERVED_CODE",
    "ENTITY_CATALOG_PATH",
    "ENTITY_CATALOG_SPEC",
    "EntityAllowlist",
    "EntityCatalog",
    "EntityConfig",
    "EntityRegistry",
    "SHIELD_DEFAULTS_PATH",
    "SHIELD_DEFAULTS_SPEC",
    "ShieldConfigBundle",
    "ShieldDefaults",
    "JsonPreprocessingConfig",
    "SpanConfig",
    "ParallelismConfig",
    "PdfArtifactConfig",
    "PdfDeliveryConfig",
    "PdfOcrConfig",
    "RegexConfig",
    "ResourceLimitsConfig",
    "clear_shield_runtime",
    "compose_shield_config",
    "ensure_shield_runtime",
    "eval_group",
    "get_shield_bundle",
    "init_shield_runtime",
    "load_entity_catalog",
    "recompose_shield_runtime",
    "require_scan_profile_served",
    "resolve_shield_defaults",
    "served_entities",
]
