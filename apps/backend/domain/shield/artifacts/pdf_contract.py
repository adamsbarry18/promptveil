"""Annotated-PDF metadata helpers over ``outputs[].artifacts[]``."""

from __future__ import annotations

from typing import Any


def _first_annotated_pdf_dict(outputs: list[dict[str, Any]]) -> dict[str, Any] | None:
    for output in outputs:
        artifacts = output.get("artifacts") or []
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            if artifact.get("role") != "annotated":
                continue
            media_type = str(artifact.get("media_type") or "")
            filename = str(artifact.get("filename") or "")
            if media_type == "application/pdf" or filename.endswith(".pdf"):
                return artifact
    return None


def _build_descriptor(artifact: dict[str, Any] | None) -> dict[str, Any]:
    if artifact is None:
        return {"kind": "none", "content_type": "application/pdf"}
    descriptor: dict[str, Any] = {
        "artifact_id": artifact.get("artifact_id"),
        "role": artifact.get("role"),
        "kind": artifact.get("kind"),
        "content_type": artifact.get("media_type", "application/pdf"),
        "size_bytes": artifact.get("size_bytes", 0),
    }
    if artifact.get("filename"):
        descriptor["filename"] = artifact["filename"]
    if artifact.get("encoding"):
        descriptor["encoding"] = artifact["encoding"]
    inline_data = artifact.get("inline_base64")
    if isinstance(inline_data, str):
        descriptor["inline_base64_chars"] = len(inline_data)
    ref = artifact.get("ref")
    if isinstance(ref, dict):
        descriptor["ref"] = dict(ref)
    return descriptor


def compact_pdf_artifact_transport(payload: dict[str, Any]) -> dict[str, Any]:
    """Stamp ``metadata.pdf.artifact`` descriptor from the first annotated PDF artifact."""
    outputs = payload.get("outputs")
    artifact = _first_annotated_pdf_dict(outputs if isinstance(outputs, list) else [])
    metadata = dict(payload.get("metadata") or {})
    pdf_meta = dict(metadata.get("pdf") or {}) if isinstance(metadata.get("pdf"), dict) else {}
    pdf_meta["artifact"] = _build_descriptor(artifact)
    metadata["pdf"] = pdf_meta
    return {**payload, "metadata": metadata}
