"""Pinned Privacy Filter snapshot on Hugging Face."""

from __future__ import annotations

from pathlib import Path

PRIVACY_FILTER_REPO = "openai/privacy-filter"
PRIVACY_FILTER_REVISION = "7ffa9a043d54d1be65afb281eddf0ffbe629385b"
PRIVACY_FILTER_ONNX_FILENAME = "onnx/model_quantized.onnx"

_SNAPSHOT_METADATA_PATTERNS = (
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "viterbi_calibration.json",
)


def snapshot_allow_patterns(onnx_filename: str) -> tuple[str, ...]:
    """Hugging Face allow-list for the graph named by ``onnx_filename``.

    The INT8 graph ships a sibling ``*.onnx_data`` weight file; include it
    whenever the selected filename is an ``.onnx`` graph.
    """
    filename = onnx_filename.strip()
    patterns = (*_SNAPSHOT_METADATA_PATTERNS, filename)
    if filename.endswith(".onnx"):
        return (*patterns, f"{filename}_data")
    return patterns


def download_privacy_filter_snapshot(*, force_refresh: bool = False) -> Path:
    """Download the pinned ONNX INT8 Privacy Filter snapshot into ``HF_HOME``."""
    from huggingface_hub import snapshot_download

    allow_patterns = list(snapshot_allow_patterns(PRIVACY_FILTER_ONNX_FILENAME))
    path = snapshot_download(  # nosec B615 -- revision pinned
        repo_id=PRIVACY_FILTER_REPO,
        revision=PRIVACY_FILTER_REVISION,
        allow_patterns=allow_patterns,
        force_download=force_refresh,
    )
    return Path(path)
