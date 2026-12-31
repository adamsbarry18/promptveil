import defaultProviders from '@/data/providers.json';
import type { AIProvider } from '@/types/provider';

export const PROVIDERS_STORAGE_KEY = 'pv_providers';

export function getDefaultProviders(): AIProvider[] {
  return (defaultProviders as AIProvider[]).map((p) => ({
    ...p,
    domains: [...p.domains],
    requestConfigs: p.requestConfigs.map((cfg) => ({
      ...cfg,
      fileUploadSelectors: cfg.fileUploadSelectors ? [...cfg.fileUploadSelectors] : [],
    })),
  }));
}

export function mergeStoredWithDefaults(stored: AIProvider[], defaults: AIProvider[]): AIProvider[] {
  const storedById = new Map(stored.map((p) => [p.id, p]));
  const defaultIds = new Set(defaults.map((d) => d.id));

  const mergedBuiltIns = defaults.map((def) => {
    const existing = storedById.get(def.id);
    if (!existing) return def;
    return {
      ...def,
      enabled: existing.enabled,
      promptProtection: existing.promptProtection,
      fileProtection: existing.fileProtection,
    };
  });

  const customProviders = stored.filter((p) => !defaultIds.has(p.id));
  return [...mergedBuiltIns, ...customProviders];
}

export async function getProviders(): Promise<AIProvider[]> {
  const res = await browser.storage.local.get(PROVIDERS_STORAGE_KEY);
  const stored = res[PROVIDERS_STORAGE_KEY];
  const defaults = getDefaultProviders();
  if (Array.isArray(stored) && stored.length > 0) {
    return mergeStoredWithDefaults(stored as AIProvider[], defaults);
  }
  await browser.storage.local.set({ [PROVIDERS_STORAGE_KEY]: defaults });
  return defaults;
}

export async function saveProviders(providers: AIProvider[]): Promise<AIProvider[]> {
  await browser.storage.local.set({ [PROVIDERS_STORAGE_KEY]: providers });
  return providers;
}

export async function resetProviders(): Promise<AIProvider[]> {
  const defaults = getDefaultProviders();
  await browser.storage.local.set({ [PROVIDERS_STORAGE_KEY]: defaults });
  return defaults;
}
