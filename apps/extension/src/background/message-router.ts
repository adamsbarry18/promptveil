import { getProviders } from '@/storage/providers';
import { getSettings } from '@/storage/settings';
import type { AnalyzeFilePayload, AnalyzePromptPayload } from '@/types/shield';
import { hostnameMatchesDomain } from '@/utils/domains';
import {
  handleAnalyzeFile,
  handleAnalyzePrompt,
  resetBackendCircuitBreaker,
} from './hybrid-orchestrator';
import { checkBackendHealth } from './streaming-client';

export function registerMessageRouter(): void {
  browser.runtime.onMessage.addListener((rawMessage, sender, sendResponse) => {
    const message = rawMessage as { action?: string; payload?: unknown };
    if (!message?.action) return undefined;

    const tabId = sender.tab?.id;

    if (message.action === 'getProvidersForHost') {
      const hostname = String((message.payload as { hostname?: string })?.hostname || '');
      void getProviders().then((providers) => {
        const matched = hostname
          ? providers.filter((p) => p.enabled && p.domains.some((d) => hostnameMatchesDomain(hostname, d)))
          : providers;
        sendResponse({ providers: matched, allProviders: providers });
      });
      return true;
    }

    if (message.action === 'analyzePrompt') {
      void handleAnalyzePrompt(message.payload as AnalyzePromptPayload, tabId)
        .then((res) => sendResponse(res))
        .catch((err) => sendResponse({ error: err instanceof Error ? err.message : String(err) }));
      return true;
    }

    if (message.action === 'analyzeFile') {
      void handleAnalyzeFile(message.payload as AnalyzeFilePayload, tabId)
        .then((res) => sendResponse(res))
        .catch((err) => sendResponse({ error: err instanceof Error ? err.message : String(err) }));
      return true;
    }

    if (message.action === 'checkHealth') {
      const customUrl = (message.payload as { backendUrl?: string })?.backendUrl;
      void getSettings()
        .then((settings) => checkBackendHealth(customUrl || settings.backendUrl))
        .then((health) => {
          if (health.reachable) resetBackendCircuitBreaker();
          sendResponse(health);
        });
      return true;
    }

    return undefined;
  });
}
