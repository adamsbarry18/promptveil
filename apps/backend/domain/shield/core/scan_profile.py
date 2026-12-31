"""Helpers to build ScanProfile for offline / allowlist use."""

from __future__ import annotations

from collections.abc import Iterable

from domain.shield.core.models import ScanProfile


def scan_profile_for_entities(entities: Iterable[str], *, redact: bool = True) -> ScanProfile:
    """Build a ScanProfile that scans (and optionally redacts) the given entities.

    Entity ids are engine/catalog labels (1:1 with scanner emissions).
    """
    entity_list = [str(entity).strip() for entity in entities if str(entity or "").strip()]
    return ScanProfile(
        entities=entity_list,
        redact_entities=list(entity_list) if redact else [],
    )
