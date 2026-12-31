"""Config document provenance."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class ConfigLayer(StrEnum):
    """Which document class supplied a resolved value."""

    CONTRACT = "contract"
    DEFAULTS = "base"  # configs/runtime/base/ (enum member kept for API stability)
    MODEL = "model"
    POLICY = "policy"


class ServedFrom(StrEnum):
    """Whether the effective artifact is the packaged seed or an env override."""

    PACKAGED = "packaged"
    OVERRIDE = "override"


@dataclass(frozen=True)
class ProvenanceRecord:
    """Provenance for one document (applied to all of its leaf keys)."""

    layer: ConfigLayer
    source_uri: str
    served_from: ServedFrom | None = None
    content_hash: str | None = None
    promoted_at: str | None = None
    run_id: str | None = None

    def to_public(self) -> dict[str, str | None]:
        return {
            "layer": self.layer.value,
            "source_uri": self.source_uri,
            "served_from": self.served_from.value if self.served_from else None,
            "content_hash": self.content_hash,
            "promoted_at": self.promoted_at,
            "run_id": self.run_id,
        }


ProvenanceMap = dict[str, ProvenanceRecord]


def record_for_document(
    *,
    layer: ConfigLayer,
    path: Path,
    served_from: ServedFrom | None = None,
    content_hash: str | None = None,
    promoted_at: str | None = None,
    run_id: str | None = None,
) -> ProvenanceRecord:
    return ProvenanceRecord(
        layer=layer,
        source_uri=str(path),
        served_from=served_from,
        content_hash=content_hash,
        promoted_at=promoted_at,
        run_id=run_id,
    )


def stamp_document(
    document_key: str,
    record: ProvenanceRecord,
) -> ProvenanceMap:
    """Stamp one provenance record for an entire document (preferred)."""
    return {document_key: record}


def format_provenance(provenance: Mapping[str, ProvenanceRecord]) -> str:
    """Render a compact provenance listing for logs / debug endpoints."""
    lines: list[str] = []
    for key, record in sorted(provenance.items()):
        served = f"/{record.served_from.value}" if record.served_from else ""
        lines.append(f"  {key}: {record.layer.value}{served} ← {record.source_uri}")
    return "\n".join(lines) if lines else "  (empty)"
