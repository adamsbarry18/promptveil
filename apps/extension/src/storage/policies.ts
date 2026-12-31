import defaultPresets from '@/data/policy-presets.json';
import type { BackendPolicyRule, PolicyRule } from '@/types/policy';

export const POLICIES_STORAGE_KEY = 'pv_policies';

export function getDefaultPolicies(): PolicyRule[] {
  return (defaultPresets as PolicyRule[]).map((rule) => ({
    ...rule,
    entities: [...rule.entities],
    bannedWords: [...rule.bannedWords],
    regexPatterns: [...rule.regexPatterns],
  }));
}

export async function getPolicies(): Promise<PolicyRule[]> {
  const res = await browser.storage.local.get(POLICIES_STORAGE_KEY);
  const stored = res[POLICIES_STORAGE_KEY];
  if (Array.isArray(stored) && stored.length > 0) {
    return stored as PolicyRule[];
  }
  const defaults = getDefaultPolicies();
  await browser.storage.local.set({ [POLICIES_STORAGE_KEY]: defaults });
  return defaults;
}

export async function savePolicies(policies: PolicyRule[]): Promise<PolicyRule[]> {
  await browser.storage.local.set({ [POLICIES_STORAGE_KEY]: policies });
  return policies;
}

export async function resetPolicies(): Promise<PolicyRule[]> {
  const defaults = getDefaultPolicies();
  await browser.storage.local.set({ [POLICIES_STORAGE_KEY]: defaults });
  return defaults;
}

export function toBackendPolicies(policies: PolicyRule[]): BackendPolicyRule[] {
  return policies
    .filter((p) => p.enabled)
    .map((p) => ({
      id: p.id,
      name: p.name,
      action: p.action,
      severity: p.severity,
      data_category: p.dataCategory,
      enabled: p.enabled,
      entities: p.entities,
      banned_words: p.bannedWords,
      regex_patterns: p.regexPatterns,
      applied_languages: p.appliedLanguages ?? null,
    }));
}
