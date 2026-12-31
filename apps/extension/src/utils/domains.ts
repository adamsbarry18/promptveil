export function normalizeDomain(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, '')
    .replace(/\/.*$/, '')
    .replace(/:\d+$/, '')
    .replace(/^\*\./, '');
}

export function hostnameMatchesDomain(hostname: string, domain: string): boolean {
  const host = normalizeDomain(hostname);
  const target = normalizeDomain(domain);
  if (!host || !target) return false;
  return host === target || host.endsWith(`.${target}`);
}
