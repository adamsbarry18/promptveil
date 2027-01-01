import type { PrivaPromptSettings } from '@/types/storage';

export const SETTINGS_STORAGE_KEY = 'pv_settings';

const BUILD_DEFAULT_BACKEND_URL = (
  import.meta.env?.VITE_DEFAULT_BACKEND_URL as string | undefined
)?.trim();

export const DEFAULT_SETTINGS: PrivaPromptSettings = {
  engineMode: 'hybrid',
  backendUrl: BUILD_DEFAULT_BACKEND_URL || 'http://localhost:8000',
  globalPausedUntil: null,
  quickActionOverride: 'policy',
  theme: 'dark',
  locale: 'auto',
};

const LOCAL_HOST_RE = /^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::\d+)?(\/|$)/i;

export function normalizeBackendUrl(raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, '');
  if (!trimmed) return DEFAULT_SETTINGS.backendUrl;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  const scheme = LOCAL_HOST_RE.test(trimmed) ? 'http' : 'https';
  return `${scheme}://${trimmed}`;
}

export async function getSettings(): Promise<PrivaPromptSettings> {
  const res = await browser.storage.local.get(SETTINGS_STORAGE_KEY);
  const stored = (res[SETTINGS_STORAGE_KEY] ?? {}) as Partial<PrivaPromptSettings>;
  return {
    ...DEFAULT_SETTINGS,
    ...stored,
    backendUrl: normalizeBackendUrl(stored.backendUrl ?? DEFAULT_SETTINGS.backendUrl),
  };
}

export async function saveSettings(patch: Partial<PrivaPromptSettings>): Promise<PrivaPromptSettings> {
  const current = await getSettings();
  const next: PrivaPromptSettings = {
    ...current,
    ...patch,
    backendUrl: normalizeBackendUrl(patch.backendUrl ?? current.backendUrl),
  };
  await browser.storage.local.set({ [SETTINGS_STORAGE_KEY]: next });
  return next;
}

export async function resetSettings(): Promise<PrivaPromptSettings> {
  await browser.storage.local.set({ [SETTINGS_STORAGE_KEY]: { ...DEFAULT_SETTINGS } });
  return { ...DEFAULT_SETTINGS };
}

export function isPaused(settings: PrivaPromptSettings, now = Date.now()): boolean {
  return typeof settings.globalPausedUntil === 'number' && settings.globalPausedUntil > now;
}
