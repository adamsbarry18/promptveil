#!/usr/bin/env python3
"""Validate PrivaPrompt declarative provider & policy preset JSON catalogs."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES_DIR = ROOT / "packages" / "provider-rules"

VALID_ACTIONS = {"block", "sanitize", "alert"}
VALID_SEVERITIES = {"low", "medium", "high"}
VALID_CATEGORIES = {
    "pii",
    "pci",
    "phi",
    "secret",
    "financial_information",
    "network_information",
    "business_information",
    "ip",
    "other",
}
VALID_LANGUAGES = {"en", "fr"}


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def validate_providers(path: Path) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        fail("providers.json must be a non-empty array")

    seen_ids: set[str] = set()
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            fail(f"providers[{i}] must be an object")
        for key in ("id", "name", "vendor", "domains", "enabled", "promptProtection", "fileProtection", "requestConfigs"):
            if key not in item:
                fail(f"providers[{i}] missing required key '{key}'")
        pid = item["id"]
        if not isinstance(pid, str) or not pid or pid in seen_ids:
            fail(f"providers[{i}] has invalid or duplicate id: {pid!r}")
        seen_ids.add(pid)
        if not isinstance(item["domains"], list) or not item["domains"] or not all(isinstance(d, str) and d for d in item["domains"]):
            fail(f"providers[{i}] ({pid}) domains must be a non-empty string list")
        if not isinstance(item["requestConfigs"], list):
            fail(f"providers[{i}] ({pid}) requestConfigs must be a list")
        for j, cfg in enumerate(item["requestConfigs"]):
            for key in ("name", "urlPattern", "promptPath"):
                if not isinstance(cfg.get(key), str) or not cfg[key]:
                    fail(f"providers[{i}].requestConfigs[{j}] missing/invalid '{key}'")
            selectors = cfg.get("fileUploadSelectors", [])
            if not isinstance(selectors, list) or not all(isinstance(s, str) and s for s in selectors):
                fail(f"providers[{i}].requestConfigs[{j}] fileUploadSelectors must be string list")
            body_format = cfg.get("bodyFormat")
            if body_format is not None and body_format not in {"json", "form_json"}:
                fail(f"providers[{i}].requestConfigs[{j}] invalid bodyFormat: {body_format!r}")
            if body_format == "form_json":
                form_field = cfg.get("formField")
                if not isinstance(form_field, str) or not form_field:
                    fail(f"providers[{i}].requestConfigs[{j}] missing/invalid 'formField' for bodyFormat='form_json'")
    return len(data)


def validate_policies(path: Path) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        fail("policy-presets.json must be a non-empty array")

    seen_ids: set[str] = set()
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            fail(f"policies[{i}] must be an object")
        for key in ("id", "name", "description", "dataCategory", "severity", "action", "enabled", "entities", "bannedWords", "regexPatterns"):
            if key not in item:
                fail(f"policies[{i}] missing required key '{key}'")
        rid = item["id"]
        if not isinstance(rid, str) or not rid or rid in seen_ids:
            fail(f"policies[{i}] has invalid or duplicate id: {rid!r}")
        seen_ids.add(rid)
        if item["action"] not in VALID_ACTIONS:
            fail(f"policies[{i}] ({rid}) invalid action: {item['action']!r}")
        if item["severity"] not in VALID_SEVERITIES:
            fail(f"policies[{i}] ({rid}) invalid severity: {item['severity']!r}")
        if item["dataCategory"] not in VALID_CATEGORIES:
            fail(f"policies[{i}] ({rid}) invalid dataCategory: {item['dataCategory']!r}")
        langs = item.get("appliedLanguages")
        if langs is not None and (not isinstance(langs, list) or not all(lang in VALID_LANGUAGES for lang in langs)):
            fail(f"policies[{i}] ({rid}) invalid appliedLanguages: {langs!r}")
        for pattern in item["regexPatterns"]:
            try:
                re.compile(pattern)
            except re.error as exc:
                fail(f"policies[{i}] ({rid}) invalid regex {pattern!r}: {exc}")
    return len(data)


def main() -> None:
    providers_path = RULES_DIR / "providers.json"
    policies_path = RULES_DIR / "policy-presets.json"
    p_count = validate_providers(providers_path)
    r_count = validate_policies(policies_path)
    # Also ensure schema JSON files parse cleanly
    for schema_file in (RULES_DIR / "schema").glob("*.json"):
        json.loads(schema_file.read_text(encoding="utf-8"))
    print(f"OK: validated {p_count} providers, {r_count} policy presets, and JSON schemas.")


if __name__ == "__main__":
    main()
