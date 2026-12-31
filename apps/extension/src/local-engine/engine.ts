import type { ShieldAnalysisResponse, ShieldMatch, ScanDetection } from '@/types/shield';
import type { ShieldAction, PolicyAction, PolicyRule, ViolatedPolicySummary } from '@/types/policy';
import {
  runBannedWordDetector,
  runBuiltinDetectors,
  runCustomRegexDetector,
  type RawDetection,
} from './detectors';

const ACTION_PRIORITY: Record<ShieldAction, number> = {
  allow: 0,
  alert: 1,
  sanitize: 2,
  block: 3,
};

function deduplicateOverlaps(detections: RawDetection[]): RawDetection[] {
  const sorted = [...detections].sort((a, b) => {
    if (a.start !== b.start) return a.start - b.start;
    if (b.score !== a.score) return b.score - a.score;
    return b.end - b.start - (a.end - a.start);
  });

  const kept: RawDetection[] = [];
  for (const candidate of sorted) {
    const prev = kept[kept.length - 1];
    if (!prev || candidate.start >= prev.end) {
      kept.push(candidate);
      continue;
    }
    const prevLen = prev.end - prev.start;
    const candLen = candidate.end - candidate.start;
    if (candidate.score > prev.score || (candidate.score === prev.score && candLen > prevLen)) {
      kept[kept.length - 1] = candidate;
    }
  }
  return kept;
}

export function anonymizeWithPlaceholders(text: string, detections: RawDetection[]): string {
  if (detections.length === 0) return text;
  const counters = new Map<string, number>();
  const valueToPlaceholder = new Map<string, string>();
  const sorted = [...detections].sort((a, b) => a.start - b.start);

  let out = '';
  let cursor = 0;
  for (const det of sorted) {
    if (det.start < cursor) continue;
    out += text.slice(cursor, det.start);
    const cacheKey = `${det.entity}:${det.text.toLowerCase()}`;
    let placeholder = valueToPlaceholder.get(cacheKey);
    if (!placeholder) {
      const nextIndex = (counters.get(det.entity) ?? 0) + 1;
      counters.set(det.entity, nextIndex);
      placeholder = `<${det.entity}_${nextIndex}>`;
      valueToPlaceholder.set(cacheKey, placeholder);
    }
    out += placeholder;
    cursor = det.end;
  }
  out += text.slice(cursor);
  return out;
}

function detectionMatchesRule(det: RawDetection, rule: PolicyRule): boolean {
  if (rule.entities.some((e) => e.toUpperCase() === det.entity.toUpperCase())) return true;
  if (det.word && rule.bannedWords.some((w) => w.trim().toLowerCase() === det.word?.toLowerCase())) {
    return true;
  }
  if (det.pattern && rule.regexPatterns.some((p) => p.trim() === det.pattern)) return true;
  return false;
}

export function analyzePromptLocally(
  prompt: string,
  policies: PolicyRule[],
  engineLabel: 'local' | 'local_fallback' = 'local',
): ShieldAnalysisResponse {
  const activeRules = policies.filter((r) => r.enabled);
  const enabledEntities = new Set<string>();
  const bannedWords: string[] = [];
  const regexPatterns: string[] = [];

  for (const rule of activeRules) {
    for (const e of rule.entities) enabledEntities.add(e.trim().toUpperCase());
    bannedWords.push(...rule.bannedWords);
    regexPatterns.push(...rule.regexPatterns);
  }

  const raw: RawDetection[] = [
    ...runBuiltinDetectors(prompt, enabledEntities),
    ...runBannedWordDetector(prompt, bannedWords),
    ...runCustomRegexDetector(prompt, regexPatterns),
  ];

  const detections = deduplicateOverlaps(raw);
  const violated: ViolatedPolicySummary[] = [];
  let winningAction: ShieldAction = 'allow';

  for (const rule of activeRules) {
    const count = detections.filter((det) => detectionMatchesRule(det, rule)).length;
    if (count > 0) {
      violated.push({
        id: rule.id,
        name: rule.name,
        action: rule.action,
        severity: rule.severity,
        data_category: rule.dataCategory,
        match_count: count,
      });
      if (ACTION_PRIORITY[rule.action] > ACTION_PRIORITY[winningAction]) {
        winningAction = rule.action;
      }
    }
  }

  const toRedact = detections.filter((det) =>
    activeRules.some(
      (rule) =>
        (rule.action === 'sanitize' || rule.action === 'block') && detectionMatchesRule(det, rule),
    ),
  );
  const sanitizedPrompt = toRedact.length > 0 ? anonymizeWithPlaceholders(prompt, toRedact) : prompt;

  const scanDetections: ScanDetection[] = detections.map((det) => ({
    start: det.start,
    end: det.end,
    entity: det.entity,
    score: det.score,
    explanation: det.recognizer,
    metadata: {
      ...(det.word ? { word: det.word } : {}),
      ...(det.pattern ? { pattern: det.pattern } : {}),
    },
  }));

  const matches: ShieldMatch[] = detections.map((det) => ({
    entity_type: det.entity,
    text: det.text,
    score: det.score,
    start: det.start,
    end: det.end,
    source_id: 'prompt',
    recognizer: det.recognizer,
  }));

  const overallRisk = detections.reduce((max, det) => Math.max(max, det.score), 0);

  return {
    action: winningAction,
    violated_policies: violated,
    scan_detections: scanDetections,
    matches,
    overall_risk_score: overallRisk,
    sanitized_prompt: sanitizedPrompt,
    engine_mode: engineLabel,
  };
}

export function applyActionOverride(
  action: ShieldAction,
  override: 'policy' | PolicyAction,
): ShieldAction {
  if (override === 'policy' || action === 'allow') return action;
  return override;
}
