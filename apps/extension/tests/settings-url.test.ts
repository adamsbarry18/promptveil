import { describe, expect, it } from 'vitest';
import { DEFAULT_SETTINGS, normalizeBackendUrl } from '@/storage/settings';

describe('normalizeBackendUrl', () => {
  it('returns default URL for empty input', () => {
    expect(normalizeBackendUrl('')).toBe(DEFAULT_SETTINGS.backendUrl);
    expect(normalizeBackendUrl('   ')).toBe(DEFAULT_SETTINGS.backendUrl);
  });

  it('uses http:// for bare local hosts', () => {
    expect(normalizeBackendUrl('localhost:8000')).toBe('http://localhost:8000');
    expect(normalizeBackendUrl('127.0.0.1:9000/')).toBe('http://127.0.0.1:9000');
    expect(normalizeBackendUrl('0.0.0.0:8000')).toBe('http://0.0.0.0:8000');
    expect(normalizeBackendUrl('[::1]:8000')).toBe('http://[::1]:8000');
  });

  it('uses https:// for bare remote hostnames', () => {
    expect(normalizeBackendUrl('shield.example.com')).toBe('https://shield.example.com');
    expect(normalizeBackendUrl('api.privaprompt.io/v1///')).toBe('https://api.privaprompt.io/v1');
  });

  it('preserves explicit http and https schemes and trims trailing slashes', () => {
    expect(normalizeBackendUrl('http://shield.internal:8080/')).toBe('http://shield.internal:8080');
    expect(normalizeBackendUrl('https://localhost:8443/')).toBe('https://localhost:8443');
  });
});
