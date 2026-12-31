from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from domain.shield.engines.privacy_filter.decode import (
    VITERBI_BIAS_KEYS,
    ViterbiDecoder,
    decode_spans,
    labels_to_token_spans,
    load_viterbi_biases,
    log_softmax,
)
from domain.shield.engines.privacy_filter.types import build_label_space

TINY_CLASSES = ["O", "B-private_person", "I-private_person", "E-private_person", "S-private_person"]
ZERO_BIASES = {key: 0.0 for key in VITERBI_BIAS_KEYS}


def test_build_label_space_requires_background() -> None:
    with pytest.raises(ValueError, match="background"):
        build_label_space(["B-private_person", "I-private_person", "E-private_person", "S-private_person"])


def test_viterbi_prefers_legal_single_span() -> None:
    space = build_label_space(TINY_CLASSES)
    decoder = ViterbiDecoder(space, ZERO_BIASES)
    logits = np.full((3, 5), -8.0, dtype=np.float32)
    logits[0, 0] = 4.0
    logits[1, 4] = 6.0  # S-private_person
    logits[2, 0] = 4.0
    path = decoder.decode(log_softmax(logits))
    assert space.class_names[path[1]] == "S-private_person"
    spans = labels_to_token_spans(path, space)
    assert spans == [(1, 1, 2)]


def test_viterbi_rejects_i_after_background() -> None:
    space = build_label_space(TINY_CLASSES)
    decoder = ViterbiDecoder(space, ZERO_BIASES)
    logits = np.full((2, 5), -8.0, dtype=np.float32)
    logits[0, 0] = 5.0
    logits[1, 2] = 8.0  # I-private_person is illegal after O
    path = decoder.decode(log_softmax(logits))
    assert space.token_boundary_tags[path[1]] != "I"


def test_decode_spans_applies_threshold_and_label_filter() -> None:
    space = build_label_space(TINY_CLASSES)
    decoder = ViterbiDecoder(space, ZERO_BIASES)
    text = "Hi Alice"
    offsets = [(0, 2), (3, 8)]
    logits = np.full((2, 5), -8.0, dtype=np.float32)
    logits[0, 0] = 4.0
    logits[1, 4] = 6.0
    kept = decode_spans(
        logits,
        text=text,
        offsets=offsets,
        decoder=decoder,
        label_space=space,
        labels=["private_person"],
        threshold=0.5,
    )
    assert len(kept) == 1
    assert kept[0].start == 3
    assert kept[0].end == 8
    assert kept[0].label == "private_person"

    dropped = decode_spans(
        logits,
        text=text,
        offsets=offsets,
        decoder=decoder,
        label_space=space,
        labels=["private_person"],
        threshold=1.0,
    )
    assert dropped == []


def test_load_viterbi_biases_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "viterbi_calibration.json"
    path.write_text(json.dumps({"operating_points": {"default": {"biases": {}}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="biases"):
        load_viterbi_biases(path)
