"""Load YAML/JSON config mappings from disk."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


def load_mapping(path: Path) -> dict[str, Any]:
    """Load a YAML or JSON file into a non-empty dict.

    Empty files and null / empty mappings are rejected (fail-closed).
    """
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Config file is empty: {path}")
    suffix = path.suffix.lower()
    if suffix in {".yaml", ".yml"}:
        raw = yaml.safe_load(text)
    elif suffix == ".json":
        raw = json.loads(text)
    else:
        raise ValueError(f"unsupported config suffix {suffix!r} for {path}")
    if raw is None:
        raise ValueError(f"Config file is empty/null: {path}")
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must be a mapping: {path}")
    if not raw:
        raise ValueError(f"Config file mapping is empty: {path}")
    return dict(raw)


def dump_yaml(data: dict[str, Any], path: Path) -> None:
    """Write a mapping as YAML (readable, aligned with defaults)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
