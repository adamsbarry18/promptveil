import type { PromptVeilSettings } from '@/types/storage';

export const SETTINGS_STORAGE_KEY = 'pv_settings';

export const DEFAULT_SETTINGS: PromptVeilSettings = {
  engineMode: 'hybrid',
  backendUrl: 'http://localhost:8000',
  failMode: 'fallback_local',
  globalPausedUntil: null,
  quickActionOverride: 'policy',
  theme: 'dark',
  locale: 'auto',
};

export function normalizeBackendUrl(raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, '');
  if (!trimmed) return DEFAULT_SETTINGS.backendUrl;
  if (!/^https?:\/\//i.test(trimmed)) return `http://${trimmed}`;
  return trimmed;
}

export async function getSettings(): Promise<PromptVeilSettings> {
  const res = await browser.storage.local.get(SETTINGS_STORAGE_KEY);
  const stored = (res[SETTINGS_STORAGE_KEY] ?? {}) as Partial<PromptVeilSettings>;
  return {
    ...DEFAULT_SETTINGS,
    ...stored,
    backendUrl: normalizeBackendUrl(stored.backendUrl ?? DEFAULT_SETTINGS.backendUrl),
  };
}

export async function saveSettings(patch: Partial<PromptVeilSettings>): Promise<PromptVeilSettings> {
  const current = await getSettings();
  const next: PromptVeilSettings = {
    ...current,
    ...patch,
    backendUrl: normalizeBackendUrl(patch.backendUrl ?? current.backendUrl),
  };
  await browser.storage.local.set({ [SETTINGS_STORAGE_KEY]: next });
  return next;
}

export async function resetSettings(): Promise<PromptVeilSettings> {
  await browser.storage.local.set({ [SETTINGS_STORAGE_KEY]: { ...DEFAULT_SETTINGS } });
  return { ...DEFAULT_SETTINGS };
}

export function isPaused(settings: PromptVeilSettings, now = Date.now()): boolean {
  return typeof settings.globalPausedUntil === 'number' && settings.globalPausedUntil > now;
}
