"""Document store: single load path for DocumentSpec-backed configs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any

from pydantic import BaseModel

from core.config.document import DocumentSpec
from core.config.provenance import ProvenanceMap, record_for_document, stamp_document
from core.config.resolve import content_hash_of, resolve_document

_LOCK = RLock()
_CACHE: dict[tuple[str, str], LoadedDocument[Any]] = {}


@dataclass(frozen=True)
class LoadedDocument[T: BaseModel]:
    """Validated document + provenance from :func:`load_document`."""

    config: T
    path: Path
    provenance: ProvenanceMap
    content_hash: str | None = None


def load_document[T: BaseModel](
    spec: DocumentSpec[T],
    path: Path | None = None,
) -> LoadedDocument[T]:
    """Load and validate a DocumentSpec document (the real DocumentSpec API).

    Caches by ``(spec.key, resolved_path)``. Call :func:`invalidate_documents`
    after writes or in domain clear/recompose paths.
    """
    resolved = (path if path is not None else spec.default_path).expanduser().resolve()
    cache_key = (spec.key, str(resolved))
    with _LOCK:
        cached = _CACHE.get(cache_key)
        if cached is not None:
            return cached

    config = resolve_document(
        resolved,
        spec.model,
        label=spec.label,
        document_type=spec.document_type.value,
    )
    digest = content_hash_of(resolved) if resolved.is_file() else None
    record = record_for_document(
        layer=spec.layer,
        path=resolved,
        content_hash=digest,
    )
    loaded = LoadedDocument(
        config=config,
        path=resolved,
        provenance=stamp_document(spec.provenance_key, record),
        content_hash=digest,
    )
    with _LOCK:
        _CACHE[cache_key] = loaded
    return loaded


def invalidate_documents(*keys: str) -> None:
    """Drop cached documents. Empty ``keys`` clears the entire store."""
    with _LOCK:
        if not keys:
            _CACHE.clear()
            return
        wanted = set(keys)
        for cache_key in list(_CACHE):
            if cache_key[0] in wanted:
                del _CACHE[cache_key]
