import { INTERCEPTOR_NONCE_ATTR, INTERCEPTOR_READY_ATTR, MSG } from './messages';
import { extractPromptByPath, replacePromptByPath } from './prompt';
import type { InterceptorAnalysisResult, InterceptorProviderConfig } from './types';
import { normalizePath, selectBestConfig, selectProviderForHost } from './utils';

const ANALYSIS_TIMEOUT_MS = 35_000;

export class RequestInterceptor {
  private providers: InterceptorProviderConfig[] = [];
  private readonly pending = new Map<string, (result: InterceptorAnalysisResult) => void>();
  private readonly originalFetch: typeof window.fetch;
  private isInstalled = false;

  constructor(private readonly nonce: string) {
    this.originalFetch = window.fetch.bind(window);
  }

  install(): void {
    if (this.isInstalled) return;
    this.isInstalled = true;

    window.addEventListener('message', (event) => this.handleMessage(event));
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => this.interceptFetch(input, init);

    document.documentElement.setAttribute(INTERCEPTOR_READY_ATTR, '1');
    this.post({ type: MSG.INTERCEPTOR_READY });
    this.post({ type: MSG.REQUEST_CONFIGS });
  }

  private post(payload: Record<string, unknown>): void {
    window.postMessage({ ...payload, __pvNonce: this.nonce }, window.location.origin);
  }

  private handleMessage(event: MessageEvent): void {
    if (event.source !== window) return;
    const data = event.data as Record<string, unknown> | null;
    if (!data || data.__pvNonce !== this.nonce) return;

    if (data.type === MSG.PROVIDER_CONFIGS && Array.isArray(data.providers)) {
      this.providers = data.providers as InterceptorProviderConfig[];
      return;
    }

    if (data.type === MSG.ANALYSIS_RESULT && typeof data.requestId === 'string') {
      const resolver = this.pending.get(data.requestId);
      if (resolver) {
        this.pending.delete(data.requestId);
        resolver(data.result as InterceptorAnalysisResult);
      }
    }
  }

  private async interceptFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    const method = (init?.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (method !== 'POST' && method !== 'PUT' && method !== 'PATCH') {
      return this.originalFetch(input, init);
    }

    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
    const provider = selectProviderForHost(this.providers, window.location.hostname);
    if (!provider || !provider.enabled || !provider.promptProtection) {
      return this.originalFetch(input, init);
    }

    const pathname = normalizePath(url);
    const config = selectBestConfig(provider.requestConfigs, pathname);
    if (!config) {
      return this.originalFetch(input, init);
    }

    const bodyText = await this.readBodyText(input, init);
    if (!bodyText) {
      return this.originalFetch(input, init);
    }

    let jsonBody: unknown;
    try {
      jsonBody = JSON.parse(bodyText);
    } catch {
      return this.originalFetch(input, init);
    }

    const prompt = extractPromptByPath(jsonBody, config.promptPath);
    if (!prompt || !prompt.trim()) {
      return this.originalFetch(input, init);
    }

    const result = await this.requestAnalysis({
      url,
      method,
      prompt,
      providerId: provider.id,
      providerName: provider.name,
    });

    if (result.resolution === 'block' || result.resolution === 'edit') {
      return this.createBlockedResponse(result.resolution);
    }

    if (
      (result.resolution === 'proceed_sanitized' || result.action === 'sanitize') &&
      typeof result.sanitizedPrompt === 'string' &&
      result.sanitizedPrompt.length > 0 &&
      result.resolution !== 'proceed_original'
    ) {
      const cloned = structuredClone(jsonBody);
      if (replacePromptByPath(cloned, config.promptPath, result.sanitizedPrompt)) {
        const nextBody = JSON.stringify(cloned);
        if (input instanceof Request) {
          const nextReq = new Request(input, { body: nextBody });
          return this.originalFetch(nextReq);
        }
        return this.originalFetch(input, { ...init, body: nextBody });
      }
    }

    return this.originalFetch(input, init);
  }

  private async readBodyText(input: RequestInfo | URL, init?: RequestInit): Promise<string | null> {
    if (typeof init?.body === 'string') return init.body;
    if (init?.body instanceof ArrayBuffer || ArrayBuffer.isView(init?.body)) {
      return new TextDecoder().decode(init.body);
    }
    if (input instanceof Request) {
      try {
        return await input.clone().text();
      } catch {
        return null;
      }
    }
    return null;
  }

  private requestAnalysis(request: {
    url: string;
    method: string;
    prompt: string;
    providerId: string;
    providerName: string;
  }): Promise<InterceptorAnalysisResult> {
    const requestId = `pv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    return new Promise((resolve) => {
      const timer = window.setTimeout(() => {
        if (this.pending.has(requestId)) {
          this.pending.delete(requestId);
          resolve({ action: 'allow', resolution: 'proceed_original' });
        }
      }, ANALYSIS_TIMEOUT_MS);

      this.pending.set(requestId, (result) => {
        window.clearTimeout(timer);
        resolve(result);
      });

      this.post({
        type: MSG.ANALYZE_REQUEST,
        requestId,
        request,
      });
    });
  }

  private createBlockedResponse(reason: string): Response {
    return new Response(
      JSON.stringify({
        error: 'Request stopped by PromptVeil',
        reason,
      }),
      {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      },
    );
  }
}

export function bootstrapInterceptor(): void {
  const scriptEl = document.currentScript as HTMLScriptElement | null;
  const nonce = scriptEl?.getAttribute(INTERCEPTOR_NONCE_ATTR) || '';
  if (scriptEl) {
    scriptEl.removeAttribute(INTERCEPTOR_NONCE_ATTR);
  }
  if (!nonce) return;

  const w = window as unknown as Record<string, unknown>;
  if (w.__promptVeilInterceptorInstalled) return;
  w.__promptVeilInterceptorInstalled = true;

  new RequestInterceptor(nonce).install();
}
