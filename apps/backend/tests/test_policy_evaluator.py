from __future__ import annotations

from api.routes.shield.policy_evaluator import (
    build_scan_profile_from_policies,
    evaluate_policy_decision,
)
from api.routes.shield.schemas import PolicyAction, PolicyRule
from domain.shield.scanners.base import ScanDetection
from domain.shield.schemas import UnifiedAnalysisResponse


def test_build_scan_profile_merges_active_policies_only() -> None:
    policies = [
        PolicyRule(
            id="p1",
            name="Secrets",
            action=PolicyAction.BLOCK,
            enabled=True,
            entities=["SECRET"],
            banned_words=["topsecret"],
        ),
        PolicyRule(
            id="p2",
            name="Emails",
            action=PolicyAction.SANITIZE,
            enabled=True,
            entities=["EMAIL_ADDRESS"],
        ),
        PolicyRule(
            id="p3",
            name="Dates",
            action=PolicyAction.ALERT,
            enabled=True,
            entities=["DATE_TIME"],
        ),
        PolicyRule(
            id="p4",
            name="Disabled",
            action=PolicyAction.BLOCK,
            enabled=False,
            entities=["PHONE_NUMBER"],
        ),
    ]

    allowed = {"SECRET", "EMAIL_ADDRESS", "DATE_TIME", "PHONE_NUMBER"}
    profile = build_scan_profile_from_policies(policies, allowed_entities=allowed)
    assert profile.entities == ["DATE_TIME", "EMAIL_ADDRESS", "SECRET"]
    assert profile.redact_entities == ["EMAIL_ADDRESS", "SECRET"]
    assert profile.banned_words == ["topsecret"]
    assert profile.redact_banned_words == ["topsecret"]


def test_evaluate_policy_decision_precedence_block_over_sanitize() -> None:
    policies = [
        PolicyRule(
            id="p_email",
            name="Emails",
            action=PolicyAction.SANITIZE,
            severity="low",
            data_category="pii",
            entities=["EMAIL_ADDRESS"],
        ),
        PolicyRule(
            id="p_secret",
            name="Secrets",
            action=PolicyAction.BLOCK,
            severity="high",
            data_category="secret",
            entities=["SECRET"],
        ),
    ]
    response = UnifiedAnalysisResponse(
        scan_detections=[
            ScanDetection(start=0, end=15, entity="EMAIL_ADDRESS", score=0.95),
            ScanDetection(start=16, end=30, entity="SECRET", score=0.99),
        ],
        overall_risk_score=0.99,
        sanitized_prompt="<EMAIL_ADDRESS> <SECRET>",
    )

    decision = evaluate_policy_decision(response=response, policies=policies, engine_mode="presidio")
    assert decision.action == PolicyAction.BLOCK
    assert {p.id for p in decision.violated_policies} == {"p_email", "p_secret"}
    assert decision.sanitized_prompt == "<EMAIL_ADDRESS> <SECRET>"


def test_evaluate_policy_decision_allow_when_no_detections() -> None:
    policies = [
        PolicyRule(id="p1", name="Emails", action=PolicyAction.BLOCK, entities=["EMAIL_ADDRESS"]),
    ]
    response = UnifiedAnalysisResponse(scan_detections=[], overall_risk_score=0.0, sanitized_prompt="hello")
    decision = evaluate_policy_decision(response=response, policies=policies)
    assert decision.action == PolicyAction.ALLOW
    assert decision.violated_policies == []
