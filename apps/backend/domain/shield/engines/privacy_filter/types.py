from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RawDetectedSpan:
    """Character span returned by the in-process ONNX engine before wire-ID typing."""

    start: int
    end: int
    label: str
    score: float


@dataclass(frozen=True)
class PrivacyFilterSettings:
    """Tuning parameters for the in-process Privacy Filter ONNX engine."""

    max_batch_size: int = 8
    batch_window_ms: int = 16
    queue_size: int = 80
    infer_timeout_s: float = 30.0
    max_sequence_length: int = 16384
    onnx_intra_op_threads: int = 2


@dataclass(frozen=True)
class TokenizedInput:
    text: str
    token_ids: list[int]
    offsets: list[tuple[int, int]]


@dataclass(frozen=True)
class LabelSpace:
    """BIOES label tables derived from the checkpoint ``id2label`` map."""

    class_names: tuple[str, ...]
    token_to_span_label: tuple[int, ...]
    token_boundary_tags: tuple[str | None, ...]
    span_class_names: tuple[str, ...]
    background_token_label: int
    background_span_label: int


def build_label_space(class_names: list[str]) -> LabelSpace:
    """Build span/token lookup tables from checkpoint class names."""
    span_class_names: list[str] = ["O"]
    span_label_lookup: dict[str, int] = {"O": 0}
    token_to_span: list[int] = []
    token_tags: list[str | None] = []
    background_idx: int | None = None

    for idx, name in enumerate(class_names):
        if name == "O":
            background_idx = idx
            token_to_span.append(0)
            token_tags.append(None)
            continue
        if "-" not in name:
            raise ValueError(f"Unsupported token class name {name!r}")
        boundary, base_label = name.split("-", 1)
        if boundary not in {"B", "I", "E", "S"}:
            raise ValueError(f"Unsupported BIOES boundary in {name!r}")
        span_idx = span_label_lookup.get(base_label)
        if span_idx is None:
            span_idx = len(span_class_names)
            span_class_names.append(base_label)
            span_label_lookup[base_label] = span_idx
        token_to_span.append(span_idx)
        token_tags.append(boundary)

    if background_idx is None:
        raise ValueError("Class names must include background label 'O'")

    return LabelSpace(
        class_names=tuple(class_names),
        token_to_span_label=tuple(token_to_span),
        token_boundary_tags=tuple(token_tags),
        span_class_names=tuple(span_class_names),
        background_token_label=background_idx,
        background_span_label=0,
    )
