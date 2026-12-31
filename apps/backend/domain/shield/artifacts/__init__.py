"""Artifact wire contracts and PDF delivery helpers (stateless inline-first)."""

from domain.shield.artifacts.models import (
    ArtifactKind,
    ArtifactRole,
    SourceArtifact,
    build_inline_artifact,
    build_reference_artifact,
)

__all__ = [
    "ArtifactKind",
    "ArtifactRole",
    "SourceArtifact",
    "build_inline_artifact",
    "build_reference_artifact",
]
