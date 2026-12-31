"""Promote bookkeeping keys shared by resolve and lifecycle."""

from __future__ import annotations

from typing import Any

# Promote-time bookkeeping, not part of any task model.
_META_KEYS = frozenset({"promoted_at", "model_version", "run_id", "content_hash"})


def strip_promote_meta(raw: dict[str, Any]) -> dict[str, Any]:
    """Drop promote bookkeeping keys before model validation."""
    return {key: value for key, value in raw.items() if key not in _META_KEYS}
