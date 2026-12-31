from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from domain.shield.config import get_shield_bundle

JsonPathPart = str | int
JsonPath = tuple[JsonPathPart, ...]

_JSON_START_CHARS = frozenset({"{", "["})
_JSON_PATH_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class JsonStringLeaf:
    path: JsonPath
    value: str


@dataclass(frozen=True)
class JsonStringExtraction:
    payload: Any
    leaves: list[JsonStringLeaf]


@dataclass(frozen=True)
class JsonPreprocessingLimits:
    max_block_bytes: int
    max_nodes: int
    max_depth: int
    max_value_chars: int
    max_values: int


@dataclass
class _TraversalState:
    nodes: int = 0
    values: int = 0


class _TraversalLimitExceededError(RuntimeError):
    pass


def try_extract_json_string_values(
    text: str,
    *,
    limits: JsonPreprocessingLimits | None = None,
) -> JsonStringExtraction | None:
    """
    Parse *text* as JSON and extract string leaves for per-value scanning.

    Returns ``None`` when preprocessing is disabled, when the payload does not
    look like JSON, when parsing fails, or when any safety guardrail is hit.
    """
    cfg = get_shield_bundle().json_preprocessing
    if not cfg.enabled:
        return None

    stripped = text.lstrip()
    if not stripped or stripped[0] not in _JSON_START_CHARS:
        return None

    effective_limits = limits or JsonPreprocessingLimits(
        max_block_bytes=cfg.max_block_bytes,
        max_nodes=cfg.max_nodes,
        max_depth=cfg.max_depth,
        max_value_chars=cfg.max_value_chars,
        max_values=cfg.max_values,
    )

    if len(text.encode("utf-8")) > effective_limits.max_block_bytes:
        return None

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None

    leaves: list[JsonStringLeaf] = []
    state = _TraversalState()
    try:
        _collect_string_leaves(
            payload,
            path=(),
            depth=0,
            leaves=leaves,
            state=state,
            limits=effective_limits,
        )
    except _TraversalLimitExceededError:
        return None

    return JsonStringExtraction(payload=payload, leaves=leaves)


def set_json_string_value_at_path(
    payload: Any,
    path: JsonPath,
    value: str,
) -> Any:
    """Set a leaf string value at a JSON path and return the updated payload."""
    if not path:
        return value

    cursor = payload
    for part in path[:-1]:
        if isinstance(part, int):
            cursor = cursor[part]
        else:
            cursor = cursor[part]

    final_part = path[-1]
    if isinstance(final_part, int):
        cursor[final_part] = value
    else:
        cursor[final_part] = value
    return payload


def format_json_path(path: JsonPath) -> str:
    """Format a JSON leaf path as a readable JSONPath-like string."""
    if not path:
        return "$"

    result = "$"
    for part in path:
        if isinstance(part, int):
            result += f"[{part}]"
            continue

        if _JSON_PATH_IDENTIFIER.match(part):
            result += f".{part}"
            continue

        quoted = json.dumps(part, ensure_ascii=False)
        result += f"[{quoted}]"
    return result


def serialize_json_payload(payload: Any) -> str:
    """Serialize JSON payload with unicode preserved."""
    return json.dumps(payload, ensure_ascii=False)


def _collect_string_leaves(
    value: Any,
    *,
    path: JsonPath,
    depth: int,
    leaves: list[JsonStringLeaf],
    state: _TraversalState,
    limits: JsonPreprocessingLimits,
) -> None:
    if depth > limits.max_depth:
        raise _TraversalLimitExceededError("max depth exceeded")

    state.nodes += 1
    if state.nodes > limits.max_nodes:
        raise _TraversalLimitExceededError("max nodes exceeded")

    if isinstance(value, dict):
        for key, child in value.items():
            _collect_string_leaves(
                child,
                path=(*path, str(key)),
                depth=depth + 1,
                leaves=leaves,
                state=state,
                limits=limits,
            )
        return

    if isinstance(value, list):
        for index, child in enumerate(value):
            _collect_string_leaves(
                child,
                path=(*path, index),
                depth=depth + 1,
                leaves=leaves,
                state=state,
                limits=limits,
            )
        return

    if isinstance(value, str):
        if len(value) > limits.max_value_chars:
            raise _TraversalLimitExceededError("max value chars exceeded")

        state.values += 1
        if state.values > limits.max_values:
            raise _TraversalLimitExceededError("max values exceeded")

        leaves.append(JsonStringLeaf(path=path, value=value))
