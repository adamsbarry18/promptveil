"""EntityRegistry — SSOT loaded from the contract entity catalog."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.config.document import DocumentSpec
from core.config.paths import AI_ROOT
from core.config.provenance import ConfigLayer
from core.config.store import load_document
from core.config.types import DocumentType
from domain.shield.config.schemas import EntityAllowlist

_FROZEN = ConfigDict(frozen=True, extra="forbid")

ENTITY_CATALOG_PATH = (
    AI_ROOT / "domain" / "shield" / "contract" / "entity-catalog.yml"
)


class EntityCatalogEntry(BaseModel):
    model_config = _FROZEN

    eval_group: str

    @field_validator("eval_group")
    @classmethod
    def _eval_group(cls, value: str) -> str:
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("eval_group must be non-empty")
        return cleaned


class EntityCatalog(BaseModel):
    """Contract-layer catalog of known shield entities (engine label = catalog id)."""

    model_config = _FROZEN

    schema_version: int = 1
    entities: dict[str, EntityCatalogEntry] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _require_entities(self) -> EntityCatalog:
        if not self.entities:
            raise ValueError("entity catalog must declare entities")
        return self

    def require_known(self, entity: str) -> EntityCatalogEntry:
        entry = self.entities.get(entity)
        if entry is None:
            known = ", ".join(sorted(self.entities)) or "(none)"
            raise ValueError(f"unknown catalog entity {entity!r}. Known: {known}")
        return entry


ENTITY_CATALOG_SPEC = DocumentSpec(
    document_type=DocumentType.SHIELD_ENTITY_CATALOG,
    model=EntityCatalog,
    layer=ConfigLayer.CONTRACT,
    default_path=ENTITY_CATALOG_PATH,
    label="shield entity catalog",
    provenance_key="entity_catalog",
)


def load_entity_catalog(path: Path = ENTITY_CATALOG_PATH) -> EntityCatalog:
    return load_document(ENTITY_CATALOG_SPEC, path).config


@dataclass(frozen=True)
class EntityRegistry:
    """Enabled entities from defaults allowlist, resolved against the catalog."""

    entities: frozenset[str]
    _catalog: EntityCatalog

    @classmethod
    def from_allowlist(
        cls,
        allowlist: EntityAllowlist,
        *,
        catalog: EntityCatalog | None = None,
    ) -> EntityRegistry:
        resolved = catalog if catalog is not None else load_entity_catalog()
        unknown = sorted(
            entity for entity in allowlist.entities if entity not in resolved.entities
        )
        if unknown:
            known = ", ".join(sorted(resolved.entities))
            raise ValueError(
                f"entity_allowlist references unknown catalog entities: "
                f"{', '.join(unknown)}. Known: {known}"
            )
        return cls(entities=allowlist.known_entity_names(), _catalog=resolved)

    def __contains__(self, entity: str) -> bool:
        return str(entity) in self.entities

    def require_subset(self, keys: set[str] | frozenset[str], *, label: str) -> None:
        from core.config.validators import enforce_entity_keys_known

        enforce_entity_keys_known(
            {key: True for key in keys},
            known_entities=set(self.entities),
            label=label,
        )

    def eval_group(self, entity: str) -> str:
        return self._catalog.require_known(entity).eval_group


def eval_group(entity: str, *, catalog: EntityCatalog | None = None) -> str:
    resolved = catalog if catalog is not None else load_entity_catalog()
    return resolved.require_known(entity).eval_group
