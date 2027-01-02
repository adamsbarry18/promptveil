"""In-process Privacy Filter ONNX INT8 engine for contextual span detection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from core.logger import get_logger
from domain.shield.engines.privacy_filter.batching import DynamicBatcher
from domain.shield.engines.privacy_filter.decode import (
    ViterbiDecoder,
    decode_spans,
    load_viterbi_biases,
)
from domain.shield.engines.privacy_filter.errors import ModelLoadError, SequenceTooLongError
from domain.shield.engines.privacy_filter.snapshot import (
    PRIVACY_FILTER_ONNX_FILENAME,
    PRIVACY_FILTER_REPO,
    PRIVACY_FILTER_REVISION,
    snapshot_allow_patterns,
)
from domain.shield.engines.privacy_filter.types import (
    LabelSpace,
    PrivacyFilterSettings,
    RawDetectedSpan,
    TokenizedInput,
    build_label_space,
)

logger = get_logger("privaprompt.onnx")
_PAD_TOKEN = "<|endoftext|>"


class PrivacyFilterEngine:
    """Load the pinned ONNX graph once and serve ``detect`` through DynamicBatcher."""

    model_name = PRIVACY_FILTER_REPO
    model_revision = PRIVACY_FILTER_REVISION

    def __init__(
        self,
        *,
        tokenizer: Any,
        decoder: ViterbiDecoder,
        label_space: LabelSpace,
        max_sequence_length: int,
        batcher: DynamicBatcher,
    ) -> None:
        self._tokenizer = tokenizer
        self._decoder = decoder
        self._label_space = label_space
        self._max_sequence_length = max_sequence_length
        self._batcher = batcher

    @classmethod
    def from_settings(cls, settings: PrivacyFilterSettings) -> PrivacyFilterEngine:
        """Lazy-import optional ONNX dependencies and load the cached snapshot."""
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ModelLoadError(
                "Optional ONNX dependencies are not installed. "
                "Install them with `uv sync --extra onnx`."
            ) from exc

        snapshot = _resolve_snapshot()
        try:
            config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
            id2label = {int(key): value for key, value in config["id2label"].items()}
            class_names = [id2label[idx] for idx in range(len(id2label))]
            label_space = build_label_space(class_names)
            biases = load_viterbi_biases(snapshot / "viterbi_calibration.json")
            tokenizer = Tokenizer.from_file(str(snapshot / "tokenizer.json"))
            pad_token_id = tokenizer.token_to_id(_PAD_TOKEN)
            if pad_token_id is None:
                raise ModelLoadError(f"Tokenizer is missing pad token {_PAD_TOKEN}")
            onnx_path = snapshot / PRIVACY_FILTER_ONNX_FILENAME
            if not onnx_path.is_file():
                raise ModelLoadError(f"ONNX graph not found at {onnx_path}")
            session_options = ort.SessionOptions()
            session_options.intra_op_num_threads = settings.onnx_intra_op_threads
            session_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session = ort.InferenceSession(
                str(onnx_path),
                sess_options=session_options,
                providers=["CPUExecutionProvider"],
            )
        except ModelLoadError:
            raise
        except Exception as exc:
            raise ModelLoadError(f"Failed to load Privacy Filter snapshot: {exc}") from exc

        pad_id = int(pad_token_id)
        num_classes = len(label_space.class_names)
        batcher = DynamicBatcher(
            infer=lambda items: _run_onnx(session, pad_id, num_classes, items),
            max_batch_size=settings.max_batch_size,
            batch_window_ms=settings.batch_window_ms,
            queue_size=settings.queue_size,
            infer_timeout_s=settings.infer_timeout_s,
        )
        engine = cls(
            tokenizer=tokenizer,
            decoder=ViterbiDecoder(label_space, biases),
            label_space=label_space,
            max_sequence_length=settings.max_sequence_length,
            batcher=batcher,
        )
        logger.info(
            "Loaded in-process %s@%s (%s)",
            cls.model_name,
            cls.model_revision[:8],
            PRIVACY_FILTER_ONNX_FILENAME,
        )
        return engine

    def detect(
        self,
        texts: list[str],
        labels: list[str],
        threshold: float,
    ) -> list[list[RawDetectedSpan]]:
        tokenized = [self._tokenize(text) for text in texts]
        logits = self._batcher.submit(tokenized)
        return [
            decode_spans(
                item_logits,
                text=item.text,
                offsets=item.offsets,
                decoder=self._decoder,
                label_space=self._label_space,
                labels=labels,
                threshold=threshold,
            )
            for item, item_logits in zip(tokenized, logits, strict=True)
        ]

    def close(self) -> None:
        self._batcher.close()

    def _tokenize(self, text: str) -> TokenizedInput:
        encoding = self._tokenizer.encode(text)
        token_ids = list(encoding.ids)
        if len(token_ids) > self._max_sequence_length:
            raise SequenceTooLongError(
                f"Input tokenizes to {len(token_ids)} tokens; limit is {self._max_sequence_length}"
            )
        return TokenizedInput(text=text, token_ids=token_ids, offsets=list(encoding.offsets))


def _run_onnx(
    session: Any,
    pad_token_id: int,
    num_classes: int,
    items: list[TokenizedInput],
) -> list[np.ndarray]:
    if not items:
        return []
    max_len = max(len(item.token_ids) for item in items)
    if max_len == 0:
        return [np.empty((0, num_classes), dtype=np.float32) for _ in items]
    batch_size = len(items)
    input_ids = np.full((batch_size, max_len), pad_token_id, dtype=np.int64)
    attention_mask = np.zeros((batch_size, max_len), dtype=np.int64)
    for row, item in enumerate(items):
        length = len(item.token_ids)
        if length == 0:
            continue
        input_ids[row, :length] = item.token_ids
        attention_mask[row, :length] = 1
    outputs = session.run(None, {"input_ids": input_ids, "attention_mask": attention_mask})
    logits = np.asarray(outputs[0])
    return [logits[row, : len(items[row].token_ids)] for row in range(batch_size)]


def _resolve_snapshot() -> Path:
    try:
        from huggingface_hub import snapshot_download

        cached = snapshot_download(  # nosec B615 -- revision pinned
            repo_id=PRIVACY_FILTER_REPO,
            revision=PRIVACY_FILTER_REVISION,
            allow_patterns=list(snapshot_allow_patterns(PRIVACY_FILTER_ONNX_FILENAME)),
            local_files_only=True,
        )
    except Exception as exc:
        raise ModelLoadError(
            f"Privacy Filter snapshot {PRIVACY_FILTER_REPO}@{PRIVACY_FILTER_REVISION} "
            "is not in the local cache. Run scripts/download_models.py with ENABLE_ONNX=true."
        ) from exc
    return Path(cached)
