"""Typed error hierarchy for the in-process Privacy Filter ONNX engine."""


class ModelLoadError(RuntimeError):
    """Raised when the local Privacy Filter snapshot or ONNX runtime fails to load."""


class QueueFullError(RuntimeError):
    """Raised when the dynamic batcher queue is full."""


class InferenceTimeoutError(TimeoutError):
    """Raised when an inference request exceeds the batcher timeout."""


class SequenceTooLongError(ValueError):
    """Raised when an input exceeds the configured token limit."""
