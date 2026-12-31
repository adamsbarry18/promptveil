"""Constrained BIOES Viterbi decoding and span reconstruction."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from domain.shield.engines.privacy_filter.types import LabelSpace, RawDetectedSpan

_NEG_INF = -1e9

VITERBI_BIAS_KEYS: tuple[str, ...] = (
    "transition_bias_background_stay",
    "transition_bias_background_to_start",
    "transition_bias_inside_to_continue",
    "transition_bias_inside_to_end",
    "transition_bias_end_to_background",
    "transition_bias_end_to_start",
)


def load_viterbi_biases(path: Path) -> dict[str, float]:
    """Load the default operating-point biases, failing closed on a bad artifact."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"operating_points"}:
        raise ValueError(f"Calibration artifact at {path} must contain only operating_points")
    operating_points = payload["operating_points"]
    if not isinstance(operating_points, dict) or set(operating_points) != {"default"}:
        raise ValueError("operating_points must contain only 'default'")
    default_entry = operating_points["default"]
    if not isinstance(default_entry, dict) or set(default_entry) != {"biases"}:
        raise ValueError("operating_points.default must contain only 'biases'")
    raw_biases = default_entry["biases"]
    if not isinstance(raw_biases, dict) or set(raw_biases) != set(VITERBI_BIAS_KEYS):
        raise ValueError("operating_points.default.biases keys do not match the expected set")
    return {key: float(raw_biases[key]) for key in VITERBI_BIAS_KEYS}


def log_softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    return shifted - np.log(np.sum(np.exp(shifted), axis=-1, keepdims=True))


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class ViterbiDecoder:
    """Linear-chain Viterbi over the BIOES token-class space."""

    def __init__(self, label_space: LabelSpace, biases: dict[str, float]) -> None:
        self._labels = label_space
        num_classes = len(label_space.class_names)
        start = np.full((num_classes,), _NEG_INF, dtype=np.float64)
        end = np.full((num_classes,), _NEG_INF, dtype=np.float64)
        transitions = np.full((num_classes, num_classes), _NEG_INF, dtype=np.float64)

        background_token = label_space.background_token_label
        background_span = label_space.background_span_label

        for idx in range(num_classes):
            tag = label_space.token_boundary_tags[idx]
            if tag in {"B", "S"} or idx == background_token:
                start[idx] = 0.0
            if tag in {"E", "S"} or idx == background_token:
                end[idx] = 0.0
            for next_idx in range(num_classes):
                next_tag = label_space.token_boundary_tags[next_idx]
                if _is_valid_transition(
                    prev_tag=tag,
                    prev_span=label_space.token_to_span_label[idx],
                    next_tag=next_tag,
                    next_span=label_space.token_to_span_label[next_idx],
                    prev_is_background=idx == background_token
                    or label_space.token_to_span_label[idx] == background_span,
                    next_is_background=next_idx == background_token
                    or label_space.token_to_span_label[next_idx] == background_span,
                ):
                    transitions[idx, next_idx] = _transition_bias(
                        biases,
                        prev_tag=tag,
                        next_tag=next_tag,
                        prev_is_background=idx == background_token
                        or label_space.token_to_span_label[idx] == background_span,
                        next_is_background=next_idx == background_token
                        or label_space.token_to_span_label[next_idx] == background_span,
                        same_span=label_space.token_to_span_label[idx]
                        == label_space.token_to_span_label[next_idx],
                    )

        self._start = start
        self._end = end
        self._transitions = transitions

    def decode(self, token_logprobs: np.ndarray) -> list[int]:
        if token_logprobs.ndim != 2:
            raise ValueError("token_logprobs must have shape [seq_len, num_classes]")
        seq_len, num_classes = token_logprobs.shape
        if seq_len == 0:
            return []

        scores = token_logprobs[0].astype(np.float64) + self._start
        backpointers = np.empty((max(seq_len - 1, 0), num_classes), dtype=np.int64)
        for idx in range(1, seq_len):
            transitions = scores[:, None] + self._transitions
            best_paths = np.argmax(transitions, axis=0)
            best_scores = transitions[best_paths, np.arange(num_classes)]
            scores = best_scores + token_logprobs[idx].astype(np.float64)
            backpointers[idx - 1] = best_paths

        scores = scores + self._end
        last_label = int(np.argmax(scores))
        path = [0] * seq_len
        path[-1] = last_label
        for idx in range(seq_len - 2, -1, -1):
            last_label = int(backpointers[idx, last_label])
            path[idx] = last_label
        return path


def labels_to_token_spans(path: list[int], label_space: LabelSpace) -> list[tuple[int, int, int]]:
    spans: list[tuple[int, int, int]] = []
    current_label: int | None = None
    start_idx: int | None = None
    background = label_space.background_span_label

    def close(end: int) -> None:
        nonlocal current_label, start_idx
        if current_label is not None and start_idx is not None:
            spans.append((current_label, start_idx, end))
        current_label = None
        start_idx = None

    for token_idx, label_id in enumerate(path):
        span_label = label_space.token_to_span_label[label_id]
        boundary = label_space.token_boundary_tags[label_id]
        if span_label == background:
            close(token_idx)
            continue
        if boundary == "S":
            close(token_idx)
            spans.append((span_label, token_idx, token_idx + 1))
        elif boundary == "B":
            close(token_idx)
            current_label = span_label
            start_idx = token_idx
        elif boundary == "I":
            if current_label != span_label:
                close(token_idx)
                current_label = span_label
                start_idx = token_idx
        elif boundary == "E":
            if current_label == span_label and start_idx is not None:
                spans.append((current_label, start_idx, token_idx + 1))
                current_label = None
                start_idx = None
            else:
                close(token_idx)
                spans.append((span_label, token_idx, token_idx + 1))

    close(len(path))
    return spans


def token_spans_to_detected(
    spans: list[tuple[int, int, int]],
    *,
    text: str,
    path: list[int],
    probabilities: np.ndarray,
    offsets: list[tuple[int, int]],
    label_space: LabelSpace,
    labels: list[str],
    threshold: float,
) -> list[RawDetectedSpan]:
    wanted = set(labels)
    detected: list[RawDetectedSpan] = []
    for span_label, token_start, token_end in spans:
        name = label_space.span_class_names[span_label]
        if wanted and name not in wanted:
            continue
        if not (0 <= token_start < token_end <= len(offsets)):
            continue
        char_start = offsets[token_start][0]
        char_end = offsets[token_end - 1][1]
        if char_end <= char_start:
            continue
        while char_start < char_end and text[char_start].isspace():
            char_start += 1
        while char_end > char_start and text[char_end - 1].isspace():
            char_end -= 1
        if char_end <= char_start:
            continue
        token_scores = [float(probabilities[idx, path[idx]]) for idx in range(token_start, token_end)]
        score = sum(token_scores) / len(token_scores)
        if score < threshold:
            continue
        detected.append(RawDetectedSpan(start=char_start, end=char_end, label=name, score=score))
    return detected


def decode_spans(
    logits: np.ndarray,
    *,
    text: str,
    offsets: list[tuple[int, int]],
    decoder: ViterbiDecoder,
    label_space: LabelSpace,
    labels: list[str],
    threshold: float,
) -> list[RawDetectedSpan]:
    if logits.size == 0:
        return []
    logprobs = log_softmax(logits)
    path = decoder.decode(logprobs)
    token_spans = labels_to_token_spans(path, label_space)
    return token_spans_to_detected(
        token_spans,
        text=text,
        path=path,
        probabilities=softmax(logits),
        offsets=offsets,
        label_space=label_space,
        labels=labels,
        threshold=threshold,
    )


def _is_valid_transition(
    *,
    prev_tag: str | None,
    prev_span: int,
    next_tag: str | None,
    next_span: int,
    prev_is_background: bool,
    next_is_background: bool,
) -> bool:
    if prev_is_background:
        return next_is_background or next_tag in {"B", "S"}
    if prev_tag in {"E", "S"}:
        return next_is_background or next_tag in {"B", "S"}
    if prev_tag in {"B", "I"}:
        return (not next_is_background) and prev_span == next_span and next_tag in {"I", "E"}
    return False


def _transition_bias(
    biases: dict[str, float],
    *,
    prev_tag: str | None,
    next_tag: str | None,
    prev_is_background: bool,
    next_is_background: bool,
    same_span: bool,
) -> float:
    if prev_is_background:
        if next_is_background:
            return biases["transition_bias_background_stay"]
        if next_tag in {"B", "S"}:
            return biases["transition_bias_background_to_start"]
        return 0.0
    if prev_tag in {"B", "I"}:
        if next_tag == "I" and same_span:
            return biases["transition_bias_inside_to_continue"]
        if next_tag == "E" and same_span:
            return biases["transition_bias_inside_to_end"]
        return 0.0
    if prev_tag in {"E", "S"}:
        if next_is_background:
            return biases["transition_bias_end_to_background"]
        if next_tag in {"B", "S"}:
            return biases["transition_bias_end_to_start"]
        return 0.0
    return 0.0
