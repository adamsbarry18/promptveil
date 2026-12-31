from pydantic import BaseModel, ConfigDict, Field


class ScanProfile(BaseModel):
    """AI-native scan request: what to detect and what to redact.

    Catalog entity ids are engine labels (same on the wire in and out).
    Non-catalog scanner labels (`BANNED_WORD`, `REGEX_MATCH`) are driven by
    `banned_words` / `regex_patterns`, not by `entities`.
    No business policy fields (action, severity, policy id). Cutoffs come from
    the packaged calibration seed; threshold_overrides are internal-only.
    """

    model_config = ConfigDict(extra="forbid")

    entities: list[str] = Field(default_factory=list)
    banned_words: list[str] = Field(default_factory=list)
    regex_patterns: list[str] = Field(default_factory=list)
    redact_entities: list[str] = Field(default_factory=list)
    redact_banned_words: list[str] = Field(default_factory=list)
    redact_regex_patterns: list[str] = Field(default_factory=list)


class ShieldMatch(BaseModel):
    """One concrete entity detection with span context for clients."""

    entity_type: str
    text: str
    score: float = Field(ge=0.0, le=1.0)
    start: int | None = None
    end: int | None = None
    source_id: str | None = None
    recognizer: str | None = None
    language: str | None = None
    detection_pass: str | None = None
