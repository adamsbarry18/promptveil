import { describe, expect, it } from 'vitest';
import en from '@/locales/app/en.json';
import fr from '@/locales/app/fr.json';

function collectKeys(obj: Record<string, unknown>, prefix = ''): string[] {
  const keys: string[] = [];
  for (const [key, value] of Object.entries(obj)) {
    const full = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      keys.push(...collectKeys(value as Record<string, unknown>, full));
    } else {
      keys.push(full);
    }
  }
  return keys.sort();
}

describe('i18n locale parity', () => {
  it('has identical keys between en.json and fr.json', () => {
    expect(collectKeys(en)).toEqual(collectKeys(fr));
  });
});
