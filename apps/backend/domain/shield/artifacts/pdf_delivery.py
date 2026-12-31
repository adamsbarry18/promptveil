"""PDF delivery recommendation helper."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from domain.shield.config import get_shield_bundle


@dataclass(frozen=True)
class PdfDeliveryRecommendation:
    mode: str
    policy: str
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "policy": self.policy,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics),
        }

    def to_dict(self) -> dict[str, Any]:
        return self.to_metadata()


def recommend_pdf_delivery(
    *,
    file_size_bytes: int,
    page_count: int = 0,
    preflight_class: str = "text_native",
    scanned_candidate: bool = False,
    image_count: int = 0,
    estimated_output_bytes: int | None = None,
) -> PdfDeliveryRecommendation:
    cfg = get_shield_bundle().pdf_delivery
    policy = str(cfg.mode or "auto").strip().lower()
    if policy not in {"auto", "sync", "async"}:
        policy = "auto"

    output_bytes = file_size_bytes if estimated_output_bytes is None else max(0, int(estimated_output_bytes))
    estimated_base64 = ((output_bytes + 2) // 3) * 4 if output_bytes else 0
    metrics = {
        "file_size_bytes": file_size_bytes,
        "estimated_output_bytes": output_bytes,
        "page_count": page_count,
        "preflight_class": preflight_class,
        "scanned_candidate": scanned_candidate,
        "image_count": image_count,
        "estimated_base64_chars": estimated_base64,
    }

    if policy in {"sync", "async"}:
        return PdfDeliveryRecommendation(
            mode=policy,
            policy=policy,
            reasons=[f"forced_by_policy:{policy}"],
            metrics=metrics,
        )

    reasons: list[str] = []
    if file_size_bytes >= cfg.async_min_bytes:
        reasons.append(f"file_size>={cfg.async_min_bytes}")
    if page_count >= cfg.async_min_pages:
        reasons.append(f"page_count>={cfg.async_min_pages}")
    if scanned_candidate and page_count >= 5:
        reasons.append("scanned_multipage")
    if estimated_base64 >= cfg.sync_max_base64_chars:
        reasons.append(f"estimated_base64>={cfg.sync_max_base64_chars}")

    if reasons:
        return PdfDeliveryRecommendation(mode="async", policy="auto", reasons=reasons, metrics=metrics)

    sync_reasons: list[str] = []
    if file_size_bytes <= cfg.sync_max_bytes:
        sync_reasons.append(f"file_size<={cfg.sync_max_bytes}")
    if page_count <= cfg.sync_max_pages:
        sync_reasons.append(f"page_count<={cfg.sync_max_pages}")
    return PdfDeliveryRecommendation(
        mode="sync",
        policy="auto",
        reasons=sync_reasons or ["within_sync_thresholds"],
        metrics=metrics,
    )
