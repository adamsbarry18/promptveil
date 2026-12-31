from domain.shield.engines.privacy_filter.snapshot import (
    PRIVACY_FILTER_ONNX_FILENAME,
    snapshot_allow_patterns,
)


def test_default_graph_includes_sidecar() -> None:
    patterns = snapshot_allow_patterns(PRIVACY_FILTER_ONNX_FILENAME)
    assert PRIVACY_FILTER_ONNX_FILENAME in patterns
    assert "onnx/model_quantized.onnx_data" in patterns
    assert "config.json" in patterns
    assert "tokenizer.json" in patterns
    assert "tokenizer_config.json" in patterns
    assert "viterbi_calibration.json" in patterns


def test_allow_list_follows_onnx_filename() -> None:
    patterns = snapshot_allow_patterns("onnx/other.onnx")
    assert "onnx/other.onnx" in patterns
    assert "onnx/other.onnx_data" in patterns
    assert "onnx/model_quantized.onnx" not in patterns
    assert "onnx/model_quantized.onnx_data" not in patterns
