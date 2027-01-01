import { INTERCEPTOR_NONCE_ATTR, INTERCEPTOR_READY_ATTR, MSG } from './messages';
import { extractPromptByPath, replacePromptByPath } from './prompt';
import type {
  InterceptorAnalysisResult,
  InterceptorProviderConfig,
  InterceptorRequestConfig,
} from './types';
import { normalizePath, selectBestConfig, selectProviderForHost } from './utils';

const ANALYSIS_TIMEOUT_MS = 35_000;

interface PendingEntry {
  resolve: (result: InterceptorAnalysisResult) => void;
  timer: number | null;
}

interface XhrMeta {
  method: string;
  url: string;
  async: boolean;
  aborted: boolean;
}

interface ParsedRequestPayload {
  prompt: string;
  rebuildBody: (sanitizedPrompt: string) => string | FormData | null;
}

type AnalysisOutcome =
  | { type: 'forward_modified'; body: string | FormData }
  | { type: 'forward_original' }
  | { type: 'block'; reason: string };

function parseFormDataPayload(
  formData: FormData,
  config: InterceptorRequestConfig,
): ParsedRequestPayload | null {
  if (config.bodyFormat !== 'form_json') return null;
  const formField = config.formField;
  if (!formField) return null;
  const raw = formData.get(formField);
  if (typeof raw !== 'string' || !raw) return null;

  let jsonBody: unknown;
  try {
    jsonBody = JSON.parse(raw);
  } catch {
    return null;
  }

  const prompt = extractPromptByPath(jsonBody, config.promptPath);
  if (!prompt || !prompt.trim()) return null;

  return {
    prompt,
    rebuildBody: (sanitizedPrompt: string) => {
      const cloned = structuredClone(jsonBody);
      if (!replacePromptByPath(cloned, config.promptPath, sanitizedPrompt)) return null;
      const nextFormData = new FormData();
      formData.forEach((value, key) => {
        if (key === formField) {
          nextFormData.append(key, JSON.stringify(cloned));
        } else {
          nextFormData.append(key, value);
        }
      });
      return nextFormData;
    },
  };
}

function decodeBodyToString(body: unknown): string | null {
  if (typeof body === 'string') return body;
  if (body instanceof URLSearchParams) return body.toString();
  if (body instanceof ArrayBuffer || ArrayBuffer.isView(body)) {
    return new TextDecoder().decode(body);
  }
  return null;
}

function parseRequestPayload(
  bodyText: string,
  config: InterceptorRequestConfig,
): ParsedRequestPayload | null {
  if (config.bodyFormat === 'form_json') {
    const formField = config.formField;
    if (!formField) return null;
    const params = new URLSearchParams(bodyText);
    const raw = params.get(formField);
    if (!raw) return null;
    let jsonBody: unknown;
    try {
      jsonBody = JSON.parse(raw);
    } catch {
      return null;
    }
    const prompt = extractPromptByPath(jsonBody, config.promptPath);
    if (!prompt || !prompt.trim()) return null;
    return {
      prompt,
      rebuildBody: (sanitizedPrompt: string) => {
        const cloned = structuredClone(jsonBody);
        if (!replacePromptByPath(cloned, config.promptPath, sanitizedPrompt)) return null;
        const nextParams = new URLSearchParams(bodyText);
        nextParams.set(formField, JSON.stringify(cloned));
        return nextParams.toString();
      },
    };
  }

  let jsonBody: unknown;
  try {
    jsonBody = JSON.parse(bodyText);
  } catch {
    return null;
  }

  const prompt = extractPromptByPath(jsonBody, config.promptPath);
  if (!prompt || !prompt.trim()) return null;
  return {
    prompt,
    rebuildBody: (sanitizedPrompt: string) => {
      const cloned = structuredClone(jsonBody);
      if (!replacePromptByPath(cloned, config.promptPath, sanitizedPrompt)) return null;
      return JSON.stringify(cloned);
    },
  };
}

function resolveAnalysisOutcome(
  result: InterceptorAnalysisResult,
  rebuildBody: (sanitizedPrompt: string) => string | FormData | null,
): AnalysisOutcome {
  if (result.resolution === 'proceed_sanitized') {
    if (typeof result.sanitizedPrompt === 'string' && result.sanitizedPrompt.length > 0) {
      const nextBody = rebuildBody(result.sanitizedPrompt);
      if (nextBody !== null) {
        return { type: 'forward_modified', body: nextBody };
      }
    }
    return { type: 'block', reason: 'sanitization_failed' };
  }

  if (result.resolution === 'block' || result.resolution === 'edit' || result.action === 'block') {
    return { type: 'block', reason: result.resolution || result.action };
  }

  if (
    result.action === 'sanitize' &&
    typeof result.sanitizedPrompt === 'string' &&
    result.sanitizedPrompt.length > 0 &&
    result.resolution !== 'proceed_original'
  ) {
    const nextBody = rebuildBody(result.sanitizedPrompt);
    if (nextBody !== null) {
      return { type: 'forward_modified', body: nextBody };
    }
  }

  return { type: 'forward_original' };
}

function blockedPayloadJson(reason: string): string {
  return JSON.stringify({
    error: 'Request stopped by PrivaPrompt',
    reason,
  });
}

function finishBlockedXhr(xhr: XMLHttpRequest, reason: string): void {
  const payload = blockedPayloadJson(reason);
  const defineReadonly = (prop: string, value: unknown) => {
    try {
      Object.defineProperty(xhr, prop, {
        configurable: true,
        get: () => value,
      });
    } catch {
      // Ignore if environment forbids overriding a property on this XHR mock/instance.
    }
  };
  defineReadonly('readyState', 4);
  defineReadonly('status', 403);
  defineReadonly('statusText', 'Forbidden');
  defineReadonly('responseText', payload);
  defineReadonly('response', payload);
  xhr.dispatchEvent(new Event('readystatechange'));
  xhr.dispatchEvent(new Event('load'));
  xhr.dispatchEvent(new Event('loadend'));
}

export class RequestInterceptor {
  private providers: InterceptorProviderConfig[] = [];
  private readonly pending = new Map<string, PendingEntry>();
  private readonly xhrMeta = new WeakMap<XMLHttpRequest, XhrMeta>();
  private approvedPrompts: Array<{ text: string; expiresAt: number }> = [];
  private readonly originalFetch: typeof window.fetch;
  private isInstalled = false;

  constructor(private nonce = '') {
    this.originalFetch = window.fetch.bind(window);
  }

  install(): void {
    if (this.isInstalled) return;
    this.isInstalled = true;

    window.addEventListener('message', (event) => this.handleMessage(event));
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => this.interceptFetch(input, init);
    this.patchXmlHttpRequest();
    this.patchDetachedFileInputClick();

    document.documentElement?.setAttribute(INTERCEPTOR_READY_ATTR, '1');
    if (this.nonce) {
      this.post({ type: MSG.INTERCEPTOR_READY });
      this.post({ type: MSG.REQUEST_CONFIGS });
    } else {
      window.postMessage({ type: MSG.INTERCEPTOR_BOOT }, window.location.origin);
    }
  }

  private patchDetachedFileInputClick(): void {
    if (typeof HTMLInputElement === 'undefined') return;
    const proto = HTMLInputElement.prototype;
    const originalClick = proto.click;
    const getProviders = () => this.providers;

    proto.click = function patchedFileInputClick(this: HTMLInputElement): void {
      if (this.type === 'file' && !this.isConnected) {
        const provider = selectProviderForHost(getProviders(), window.location.hostname);
        if (provider?.enabled && provider.fileProtection) {
          this.style.display = 'none';
          const container = document.body || document.documentElement;
          container?.appendChild(this);
        }
      }
      originalClick.call(this);
    };
  }

  private patchXmlHttpRequest(): void {
    if (typeof XMLHttpRequest === 'undefined') return;
    const proto = XMLHttpRequest.prototype;
    const originalOpen = proto.open;
    const originalAbort = proto.abort;
    const originalSend = proto.send;

    const recordOpen = (
      xhr: XMLHttpRequest,
      method: string,
      url: string | URL,
      asyncFlag?: boolean,
    ) => {
      this.xhrMeta.set(xhr, {
        method: String(method).toUpperCase(),
        url: String(url),
        async: asyncFlag !== false,
        aborted: false,
      });
    };

    const recordAbort = (xhr: XMLHttpRequest) => {
      const meta = this.xhrMeta.get(xhr);
      if (meta) meta.aborted = true;
    };

    const handleSend = (
      xhr: XMLHttpRequest,
      body?: Document | XMLHttpRequestBodyInit | null,
    ) => {
      const meta = this.xhrMeta.get(xhr);
      if (!meta || !meta.async) {
        originalSend.call(xhr, body);
        return;
      }
      if (meta.method !== 'POST' && meta.method !== 'PUT' && meta.method !== 'PATCH') {
        originalSend.call(xhr, body);
        return;
      }

      const provider = selectProviderForHost(this.providers, window.location.hostname);
      if (!provider || !provider.enabled || !provider.promptProtection) {
        originalSend.call(xhr, body);
        return;
      }

      const pathname = normalizePath(meta.url);
      const config = selectBestConfig(provider.requestConfigs, pathname);
      if (!config) {
        originalSend.call(xhr, body);
        return;
      }

      let parsed: ParsedRequestPayload | null = null;
      if (body instanceof FormData) {
        parsed = parseFormDataPayload(body, config);
      } else {
        const bodyText = decodeBodyToString(body);
        if (bodyText) {
          parsed = parseRequestPayload(bodyText, config);
        }
      }
      if (!parsed) {
        originalSend.call(xhr, body);
        return;
      }

      if (this.consumeApprovedPrompt(parsed.prompt)) {
        originalSend.call(xhr, body);
        return;
      }

      void this.requestAnalysis({
        url: meta.url,
        method: meta.method,
        prompt: parsed.prompt,
        providerId: provider.id,
        providerName: provider.name,
      }).then((result) => {
        if (meta.aborted) return;
        const outcome = resolveAnalysisOutcome(result, parsed.rebuildBody);
        if (outcome.type === 'forward_modified') {
          originalSend.call(xhr, outcome.body);
          return;
        }
        if (outcome.type === 'block') {
          finishBlockedXhr(xhr, outcome.reason);
          return;
        }
        originalSend.call(xhr, body);
      });
    };

    proto.open = function patchedXhrOpen(
      this: XMLHttpRequest,
      method: string,
      url: string | URL,
      asyncFlag?: boolean,
      username?: string | null,
      password?: string | null,
    ): void {
      recordOpen(this, method, url, asyncFlag);
      const args: unknown[] =
        arguments.length <= 2 ? [method, url] : [method, url, asyncFlag, username, password].slice(0, arguments.length);
      originalOpen.apply(this, args as Parameters<typeof originalOpen>);
    } as typeof originalOpen;

    proto.abort = function patchedXhrAbort(this: XMLHttpRequest): void {
      recordAbort(this);
      originalAbort.call(this);
    };

    proto.send = function patchedXhrSend(
      this: XMLHttpRequest,
      body?: Document | XMLHttpRequestBodyInit | null,
    ): void {
      handleSend(this, body);
    };
  }

  private consumeApprovedPrompt(prompt: string): boolean {
    const now = Date.now();
    const target = prompt.trim();
    this.approvedPrompts = this.approvedPrompts.filter((entry) => entry.expiresAt > now);
    const idx = this.approvedPrompts.findIndex((entry) => entry.text === target);
    if (idx === -1) return false;
    this.approvedPrompts.splice(idx, 1);
    return true;
  }

  private post(payload: Record<string, unknown>): void {
    window.postMessage({ ...payload, __pvNonce: this.nonce }, window.location.origin);
  }

  private handleMessage(event: MessageEvent): void {
    if (event.source !== window) return;
    const data = event.data as Record<string, unknown> | null;
    if (!data) return;

    if (
      !this.nonce &&
      data.type === MSG.HANDSHAKE &&
      typeof data.__pvNonce === 'string' &&
      data.__pvNonce.length > 0
    ) {
      this.nonce = data.__pvNonce;
      if (Array.isArray(data.providers)) {
        this.providers = data.providers as InterceptorProviderConfig[];
      }
      this.post({ type: MSG.INTERCEPTOR_READY });
      this.post({ type: MSG.REQUEST_CONFIGS });
      return;
    }

    if (!this.nonce || data.__pvNonce !== this.nonce) return;

    if (data.type === MSG.PROVIDER_CONFIGS && Array.isArray(data.providers)) {
      this.providers = data.providers as InterceptorProviderConfig[];
      return;
    }

    if (data.type === MSG.APPROVE_PROMPT && typeof data.prompt === 'string' && data.prompt.trim()) {
      const now = Date.now();
      this.approvedPrompts = this.approvedPrompts.filter((entry) => entry.expiresAt > now);
      this.approvedPrompts.push({
        text: data.prompt.trim(),
        expiresAt: now + 8_000,
      });
      return;
    }

    if (data.type === MSG.AWAITING_USER && typeof data.requestId === 'string') {
      const entry = this.pending.get(data.requestId);
      if (entry && entry.timer !== null) {
        window.clearTimeout(entry.timer);
        entry.timer = null;
      }
      return;
    }

    if (data.type === MSG.ANALYSIS_RESULT && typeof data.requestId === 'string') {
      const entry = this.pending.get(data.requestId);
      if (entry) {
        if (entry.timer !== null) {
          window.clearTimeout(entry.timer);
        }
        this.pending.delete(data.requestId);
        entry.resolve(data.result as InterceptorAnalysisResult);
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

    let parsed: ParsedRequestPayload | null = null;
    if (init?.body instanceof FormData) {
      parsed = parseFormDataPayload(init.body, config);
    } else {
      const bodyText = await this.readBodyText(input, init);
      if (bodyText) {
        parsed = parseRequestPayload(bodyText, config);
      }
    }
    if (!parsed) {
      return this.originalFetch(input, init);
    }

    if (this.consumeApprovedPrompt(parsed.prompt)) {
      return this.originalFetch(input, init);
    }

    const result = await this.requestAnalysis({
      url,
      method,
      prompt: parsed.prompt,
      providerId: provider.id,
      providerName: provider.name,
    });

    const outcome = resolveAnalysisOutcome(result, parsed.rebuildBody);
    if (outcome.type === 'forward_modified') {
      if (input instanceof Request) {
        const nextReq = new Request(input, { body: outcome.body });
        return this.originalFetch(nextReq);
      }
      return this.originalFetch(input, { ...init, body: outcome.body });
    }
    if (outcome.type === 'block') {
      return this.createBlockedResponse(outcome.reason);
    }
    return this.originalFetch(input, init);
  }

  private async readBodyText(input: RequestInfo | URL, init?: RequestInit): Promise<string | null> {
    const decoded = decodeBodyToString(init?.body);
    if (decoded !== null) return decoded;
    if (init?.body instanceof Blob) {
      try {
        return await init.body.text();
      } catch {
        return null;
      }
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

      this.pending.set(requestId, { resolve, timer });

      this.post({
        type: MSG.ANALYZE_REQUEST,
        requestId,
        request,
      });
    });
  }

  private createBlockedResponse(reason: string): Response {
    return new Response(blockedPayloadJson(reason), {
      status: 403,
      headers: { 'Content-Type': 'application/json' },
    });
  }
}

export function bootstrapMainWorldInterceptor(): void {
  const w = window as unknown as Record<string, unknown>;
  if (w.__privaPromptInterceptorInstalled) return;
  w.__privaPromptInterceptorInstalled = true;

  const initialNonce = document.documentElement?.getAttribute(INTERCEPTOR_NONCE_ATTR) || '';
  if (initialNonce) {
    document.documentElement?.removeAttribute(INTERCEPTOR_NONCE_ATTR);
  }
  new RequestInterceptor(initialNonce).install();
}

export function bootstrapInterceptor(): void {
  const scriptEl = document.currentScript as HTMLScriptElement | null;
  const nonce = scriptEl?.getAttribute(INTERCEPTOR_NONCE_ATTR) || '';
  if (scriptEl) {
    scriptEl.removeAttribute(INTERCEPTOR_NONCE_ATTR);
  }
  if (!nonce) return;

  const w = window as unknown as Record<string, unknown>;
  if (w.__privaPromptInterceptorInstalled) return;
  w.__privaPromptInterceptorInstalled = true;

  new RequestInterceptor(nonce).install();
}
