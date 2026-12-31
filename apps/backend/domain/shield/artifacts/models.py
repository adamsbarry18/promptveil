from __future__ import annotations

import base64
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ArtifactKind(StrEnum):
    INLINE_BASE64 = "inline_base64"
    REFERENCE = "reference"


class ArtifactRole(StrEnum):
    SANITIZED = "sanitized"
    ANNOTATED = "annotated"


class SourceArtifact(BaseModel):
    """Shield artifact wire contract (enums + XOR transport)."""

    model_config = ConfigDict(extra="forbid")

    artifact_id: str
    role: ArtifactRole
    kind: ArtifactKind
    media_type: str
    filename: str | None = None
    size_bytes: int = Field(ge=0)
    encoding: str | None = None
    inline_base64: str | None = None
    ref: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transport(self) -> SourceArtifact:
        if self.kind == ArtifactKind.INLINE_BASE64:
            if not self.inline_base64:
                raise ValueError("inline_base64 artifacts require inline_base64 data")
            if self.ref is not None:
                raise ValueError("inline_base64 artifacts cannot include a reference")
        elif self.kind == ArtifactKind.REFERENCE:
            if not self.ref:
                raise ValueError("reference artifacts require ref data")
            if self.inline_base64 is not None:
                raise ValueError("reference artifacts cannot include inline_base64 data")
        return self

    def descriptor(self) -> dict[str, Any]:
        desc: dict[str, Any] = {
            "artifact_id": self.artifact_id,
            "role": self.role.value,
            "kind": self.kind.value,
            "content_type": self.media_type,
            "size_bytes": self.size_bytes,
        }
        if self.filename:
            desc["filename"] = self.filename
        if self.encoding:
            desc["encoding"] = self.encoding
        if self.inline_base64 is not None:
            desc["inline_base64_chars"] = len(self.inline_base64)
        if self.ref is not None:
            desc["ref"] = dict(self.ref)
            if self.ref.get("storage") is not None:
                desc["storage"] = self.ref["storage"]
            if self.ref.get("artifact_id") is not None:
                desc["reference_artifact_id"] = self.ref["artifact_id"]
        if self.metadata:
            desc["metadata"] = dict(self.metadata)
        return desc


def build_inline_artifact(
    *,
    artifact_id: str,
    role: ArtifactRole,
    media_type: str,
    data: bytes,
    filename: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> SourceArtifact:
    encoded = base64.b64encode(data).decode("ascii")
    return SourceArtifact(
        artifact_id=artifact_id,
        role=role,
        kind=ArtifactKind.INLINE_BASE64,
        media_type=media_type,
        filename=filename,
        size_bytes=len(data),
        encoding="base64",
        inline_base64=encoded,
        metadata=dict(metadata or {}),
    )


def build_reference_artifact(
    *,
    artifact_id: str,
    role: ArtifactRole,
    media_type: str,
    ref: dict[str, Any],
    filename: str | None = None,
    size_bytes: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> SourceArtifact:
    resolved_size = int(size_bytes if size_bytes is not None else ref.get("size_bytes", 0) or 0)
    return SourceArtifact(
        artifact_id=artifact_id,
        role=role,
        kind=ArtifactKind.REFERENCE,
        media_type=media_type,
        filename=filename,
        size_bytes=max(0, resolved_size),
        ref=dict(ref),
        metadata=dict(metadata or {}),
    )
