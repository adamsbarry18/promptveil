"""Canonical AI app root resolution.

All packaged config paths resolve from ``AI_ROOT``. Prefer this over
``Path(__file__).resolve().parents[N]`` arithmetic.
"""

from __future__ import annotations

from pathlib import Path

# core/config/paths.py → core/config → core → apps/ai
AI_ROOT: Path = Path(__file__).resolve().parents[2]


def resolve_under_ai_root(*parts: str | Path) -> Path:
    """Join path parts under ``AI_ROOT`` and return an absolute path."""
    return AI_ROOT.joinpath(*parts)
