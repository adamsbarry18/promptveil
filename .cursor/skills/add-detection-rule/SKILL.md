---
name: add-detection-rule
description: >-
  Adds, tunes, or fixes sensitive data, PII, or secret detection rules and
  false-positive guards across PrivaPrompt's backend and local extension engine.
  Use when adding an entity type, fixing a missed secret/PII match, or reducing
  false positives in EN or FR.
---

# Add or Tune a Detection Rule

Keep PrivaPrompt's backend scanner and local TypeScript engine aligned when adding or tuning pattern-based entities.

## Steps

1. **Resolve the canonical entity ID**
   - Check `apps/backend/domain/shield/contract/entity-catalog.yml`.
   - For a **new** entity, add it consistently to:
     - `apps/backend/domain/shield/contract/entity-catalog.yml`
     - `apps/backend/configs/runtime/base/shield.yml` (`entity_allowlist.entities`)
     - `apps/backend/configs/runtime/seeds/shield.calibration.yml` (`thresholds`)

2. **Update backend detection**
   - Pattern/span fallback (`ENABLE_ONNX=false`): `apps/backend/core/span_detector_client.py` (`BuiltinSpanDetector`).
   - Validators and false-positive guards: `apps/backend/domain/shield/validators.py` and `apps/backend/domain/shield/scanners/entity_guards.py`.
   - Presidio recognizers / blank-spaCy compatibility: `apps/backend/domain/shield/scanners/entity_resources.py`.
   - Keep regexes bounded and ReDoS-safe; handle sentence-final punctuation cleanly (e.g., `192.168.1.42.`).

3. **Update extension local engine** (when detectable without NLP/OCR)
   - `apps/extension/src/local-engine/detectors.ts`
   - `apps/extension/src/local-engine/validators.ts`
   - `apps/extension/src/local-engine/engine.ts`
   - Keep zero external runtime dependencies in `src/local-engine/`.

4. **Update policy presets if relevant**
   - Edit `packages/provider-rules/policy-presets.json` and run:
     ```bash
     make sync-rules && make validate-rules
     ```

5. **Add positive AND negative tests (EN + FR)**
   - Backend: `apps/backend/tests/test_detection_accuracy.py` (true positives + realistic false positives + punctuation/boundary cases).
   - Extension: `apps/extension/tests/local-engine.test.ts` (matching true/false-positive coverage).

6. **Verify**
   ```bash
   make test && make lint
   ```
   If API schemas or entity catalog responses changed, also regenerate OpenAPI:
   ```bash
   cd apps/backend && uv run python scripts/export_openapi.py
   ```
