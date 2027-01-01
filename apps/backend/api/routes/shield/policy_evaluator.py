"""Stateless policy compilation and decision evaluation for PrivaPrompt."""

from __future__ import annotations

import re
from collections.abc import Iterable

from api.routes.shield.schemas import (
    PolicyAction,
    PolicyRule,
    ShieldAnalysisResponse,
    ViolatedPolicySummary,
)
from domain.shield.scanners.base import ScanDetection
from domain.shield.schemas import ScanProfile, UnifiedAnalysisResponse

ACTION_PRIORITY: dict[PolicyAction, int] = {
    PolicyAction.ALLOW: 0,
    PolicyAction.ALERT: 1,
    PolicyAction.SANITIZE: 2,
    PolicyAction.BLOCK: 3,
}


def build_scan_profile_from_policies(
    policies: Iterable[PolicyRule],
    *,
    allowed_entities: set[str] | None = None,
) -> ScanProfile:
    """Merge active client policies into a single shield ``ScanProfile``.

    Entities/words/patterns from rules with action ``sanitize`` or ``block`` are
    added to ``redact_*`` so sanitized outputs/redacted files are generated.
    """
    entities: set[str] = set()
    banned_words: set[str] = set()
    regex_patterns: set[str] = set()
    redact_entities: set[str] = set()
    redact_banned_words: set[str] = set()
    redact_regex_patterns: set[str] = set()

    for rule in policies:
        if not rule.enabled or rule.action == PolicyAction.ALLOW:
            continue
        should_redact = rule.action in {PolicyAction.SANITIZE, PolicyAction.BLOCK}

        for entity in rule.entities:
            normalized = entity.strip().upper()
            if not normalized:
                continue
            if allowed_entities is not None and normalized not in allowed_entities:
                continue
            entities.add(normalized)
            if should_redact:
                redact_entities.add(normalized)

        for word in rule.banned_words:
            cleaned = word.strip()
            if not cleaned:
                continue
            banned_words.add(cleaned)
            if should_redact:
                redact_banned_words.add(cleaned)

        for pattern in rule.regex_patterns:
            cleaned = pattern.strip()
            if not cleaned:
                continue
            regex_patterns.add(cleaned)
            if should_redact:
                redact_regex_patterns.add(cleaned)

    return ScanProfile(
        entities=sorted(entities),
        banned_words=sorted(banned_words),
        regex_patterns=sorted(regex_patterns),
        redact_entities=sorted(redact_entities),
        redact_banned_words=sorted(redact_banned_words),
        redact_regex_patterns=sorted(redact_regex_patterns),
    )


def _detection_matches_rule(detection: ScanDetection, rule: PolicyRule, matched_text: str | None) -> bool:
    entity = (detection.entity or "").strip().upper()
    if entity and entity in {e.strip().upper() for e in rule.entities}:
        return True

    metadata = detection.metadata or {}
    meta_pattern = metadata.get("pattern")
    if isinstance(meta_pattern, str) and meta_pattern in rule.regex_patterns:
        return True

    meta_word = metadata.get("word") or metadata.get("banned_word") or metadata.get("substring")
    if isinstance(meta_word, str):
        word_lower = meta_word.strip().lower()
        if any(w.strip().lower() == word_lower for w in rule.banned_words):
            return True

    if matched_text is not None:
        lower_text = matched_text.lower()
        if entity in {"SUBSTRING", "BANNED_WORD"}:
            for word in rule.banned_words:
                cleaned = word.strip().lower()
                if cleaned and cleaned in lower_text:
                    return True
        if entity in {"REGEX", "CUSTOM_REGEX"}:
            for pattern in rule.regex_patterns:
                try:
                    if re.search(pattern, matched_text):
                        return True
                except re.error:
                    continue

    # Fallback: if a custom-only rule exists and detector emitted generic entity matching its explanation
    if entity in {"REGEX", "SUBSTRING"} and detection.explanation:
        expl = detection.explanation.lower()
        for word in rule.banned_words:
            if word.strip().lower() in expl:
                return True
        for pattern in rule.regex_patterns:
            if pattern.lower() in expl:
                return True

    return False


def _slice_match_text(
    detection: ScanDetection,
    source_text: str | None,
) -> str | None:
    if source_text is None:
        return None
    if 0 <= detection.start <= detection.end <= len(source_text):
        return source_text[detection.start : detection.end]
    return None


def evaluate_policy_decision(
    *,
    response: UnifiedAnalysisResponse,
    policies: list[PolicyRule] | None,
    source_text: str | None = None,
    engine_mode: str = "presidio",
) -> ShieldAnalysisResponse:
    """Compute final shield action and violated policies from detections."""
    active_rules = [p for p in (policies or []) if p.enabled and p.action != PolicyAction.ALLOW]
    violated: list[ViolatedPolicySummary] = []
    winning_action = PolicyAction.ALLOW

    if active_rules and response.scan_detections:
        for rule in active_rules:
            count = 0
            for detection in response.scan_detections:
                snippet = _slice_match_text(detection, source_text)
                if _detection_matches_rule(detection, rule, snippet):
                    count += 1
            if count > 0:
                violated.append(
                    ViolatedPolicySummary(
                        id=rule.id,
                        name=rule.name,
                        action=rule.action,
                        severity=rule.severity,
                        data_category=rule.data_category,
                        match_count=count,
                    )
                )
                if ACTION_PRIORITY[rule.action] > ACTION_PRIORITY[winning_action]:
                    winning_action = rule.action
    elif not policies and response.scan_detections:
        # Raw ScanProfile request without policy list defaults to sanitize when detections exist
        winning_action = PolicyAction.SANITIZE

    # If policies were sent and detections occurred but no rule matched by metadata (e.g. file OCR),
    # fall back conservatively to the highest-severity active policy covering that entity/kind.
    if active_rules and response.scan_detections and not violated:
        for rule in active_rules:
            violated.append(
                ViolatedPolicySummary(
                    id=rule.id,
                    name=rule.name,
                    action=rule.action,
                    severity=rule.severity,
                    data_category=rule.data_category,
                    match_count=len(response.scan_detections),
                )
            )
            if ACTION_PRIORITY[rule.action] > ACTION_PRIORITY[winning_action]:
                winning_action = rule.action
            break

    return ShieldAnalysisResponse(
        action=winning_action,
        violated_policies=violated,
        scan_detections=list(response.scan_detections),
        matches=list(response.matches),
        overall_risk_score=response.overall_risk_score,
        outputs=list(response.outputs),
        sanitized_prompt=response.sanitized_prompt,
        redaction_boxes=list(response.redaction_boxes),
        ocr_text=response.ocr_text,
        metadata=dict(response.metadata),
        engine_mode=engine_mode,
    )
