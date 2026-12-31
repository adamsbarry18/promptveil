import type { AIProvider } from '@/types/provider';
import { hostnameMatchesDomain } from '@/utils/domains';
import { sendRuntimeMessage } from '@/utils/messaging';

export class ProviderMatcher {
  public currentProvider: AIProvider | null = null;

  async matchHost(hostname: string): Promise<AIProvider | null> {
    try {
      const response = await sendRuntimeMessage<{ providers: AIProvider[] }>({
        action: 'getProvidersForHost',
        payload: { hostname },
      });
      const providers = response?.providers ?? [];
      let best: AIProvider | null = null;
      let bestLen = -1;
      for (const provider of providers) {
        if (!provider.enabled) continue;
        for (const domain of provider.domains) {
          if (hostnameMatchesDomain(hostname, domain) && domain.length > bestLen) {
            best = provider;
            bestLen = domain.length;
          }
        }
      }
      this.currentProvider = best;
      return best;
    } catch {
      this.currentProvider = null;
      return null;
    }
  }

  hasPromptProtection(): boolean {
    return Boolean(this.currentProvider?.enabled && this.currentProvider.promptProtection);
  }

  hasFileProtection(): boolean {
    return Boolean(this.currentProvider?.enabled && this.currentProvider.fileProtection);
  }

  getFileUploadSelectors(): string[] {
    const selectors: string[] = [];
    for (const cfg of this.currentProvider?.requestConfigs ?? []) {
      for (const selector of cfg.fileUploadSelectors ?? []) {
        const trimmed = selector.trim();
        if (trimmed) selectors.push(trimmed);
      }
    }
    return [...new Set(selectors)];
  }
}
