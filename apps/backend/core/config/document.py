"""Declarative DocumentSpec for defaults and offline policy documents."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from core.config.provenance import ConfigLayer
from core.config.types import DocumentType


@dataclass(frozen=True)
class DocumentSpec[T: BaseModel]:
    """Load contract for defaults, offline policy, and contract documents.

    Use :func:`core.config.store.load_document` - do not reimplement
    resolve + cache per domain. Promoted artifacts use :class:`TaskSpec`.
    """

    document_type: DocumentType
    model: type[T]
    layer: ConfigLayer
    default_path: Path
    label: str
    provenance_key: str

    @property
    def key(self) -> str:
        return self.document_type.value
