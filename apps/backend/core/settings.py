"""Core settings for the unified PrivaPrompt FastAPI shield backend."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class CoreSettings(BaseSettings):
    """Environment-driven settings (stateless, no auth, optional in-process ONNX)."""

    debug: bool = False
    log_level: str = "INFO"
    host: str = "127.0.0.1"
    port: int = 8000

    # Optional in-process ONNX Runtime INT8 Privacy Filter (contextual NER).
    # When false (default) or if weights/deps are unavailable, falls back cleanly
    # to BuiltinSpanDetector + Presidio + Regex + Substring.
    enable_onnx: bool = False
    onnx_max_batch_size: int = 8
    onnx_batch_window_ms: int = 16
    onnx_queue_size: int = 80
    onnx_infer_timeout_s: float = 30.0
    onnx_intra_op_threads: int = 2
    onnx_max_sequence_length: int = 16384
    onnx_force_refresh: bool = False

    # CORS origins (comma-separated string or "*"). Credentials stay disabled (no auth/cookies).
    cors_origins: str = "*"

    # Max upload size (bytes) for file analysis requests.
    max_upload_bytes: int = 33_554_432

    @property
    def parsed_cors_origins(self) -> list[str]:
        raw = self.cors_origins.strip()
        if not raw or raw == "*":
            return ["*"]
        return [item.strip() for item in raw.split(",") if item.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = CoreSettings()
