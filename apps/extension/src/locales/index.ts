import { createI18n } from 'vue-i18n';
import en from './app/en.json';
import fr from './app/fr.json';
import type { LocalePreference } from '@/types/storage';

export type SupportedLocale = 'en' | 'fr';

export function resolveLocale(preference: LocalePreference = 'auto'): SupportedLocale {
  if (preference === 'en' || preference === 'fr') return preference;
  const navLang = typeof navigator !== 'undefined' ? navigator.language.toLowerCase() : 'en';
  return navLang.startsWith('fr') ? 'fr' : 'en';
}

export const i18n = createI18n({
  legacy: false,
  locale: resolveLocale('auto'),
  fallbackLocale: 'en',
  messages: { en, fr },
});

export function setActiveLocale(preference: LocalePreference): SupportedLocale {
  const resolved = resolveLocale(preference);
  i18n.global.locale.value = resolved;
  return resolved;
}

export function t(key: string, params?: Record<string, unknown> | number): string {
  if (typeof params === 'number') {
    return String(i18n.global.t(key, params));
  }
  return params ? String(i18n.global.t(key, params)) : String(i18n.global.t(key));
}
