import type { InterceptorProviderConfig, InterceptorRequestConfig } from './types';

export function normalizeHost(raw: string): string {
  return raw.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/.*$/, '').replace(/:\d+$/, '');
}

export function normalizePath(urlOrPath: string): string {
  try {
    return new URL(urlOrPath, window.location.origin).pathname;
  } catch {
    return urlOrPath.split('?')[0] || '/';
  }
}

export function matchesUrlPattern(pathname: string, pattern: string): boolean {
  const escaped = pattern.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '[^/]+');
  const regex = new RegExp(`(?:^|)${escaped}(?:$|\\?)`);
  return regex.test(pathname);
}

export function selectProviderForHost(
  providers: InterceptorProviderConfig[],
  hostname: string,
): InterceptorProviderConfig | null {
  const host = normalizeHost(hostname);
  let best: InterceptorProviderConfig | null = null;
  let bestLen = -1;
  for (const provider of providers) {
    if (!provider.enabled) continue;
    for (const domain of provider.domains) {
      const normalized = normalizeHost(domain);
      if (host === normalized || host.endsWith(`.${normalized}`)) {
        if (normalized.length > bestLen) {
          best = provider;
          bestLen = normalized.length;
        }
      }
    }
  }
  return best;
}

export function selectBestConfig(
  configs: InterceptorRequestConfig[],
  pathname: string,
): InterceptorRequestConfig | null {
  let best: InterceptorRequestConfig | null = null;
  let bestLen = -1;
  for (const cfg of configs) {
    if (matchesUrlPattern(pathname, cfg.urlPattern) && cfg.urlPattern.length > bestLen) {
      best = cfg;
      bestLen = cfg.urlPattern.length;
    }
  }
  return best;
}
