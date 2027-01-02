"""Stateless inline base64 PDF transport (PrivaPrompt has no external blob store)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PdfArtifactDelivery:
    annotated_pdf_base64: str | None = None
    annotated_pdf_ref: dict[str, Any] | None = None

    def apply_to_pdf_metadata(self, pdf_metadata: dict[str, Any]) -> dict[str, Any]:
        updated = dict(pdf_metadata)
        updated["delivery"] = {
            "transport": "inline_base64" if self.annotated_pdf_base64 is not None else "reference",
        }
        return updated


def deliver_annotated_pdf(*, pdf_bytes: bytes, source_id: str) -> PdfArtifactDelivery:
    _ = source_id
    return PdfArtifactDelivery(
        annotated_pdf_base64=base64.b64encode(pdf_bytes).decode("ascii"),
    )
