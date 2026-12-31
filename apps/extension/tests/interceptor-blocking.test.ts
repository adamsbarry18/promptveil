import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MSG } from '@/interceptor/messages';
import { RequestInterceptor } from '@/interceptor/RequestInterceptor';
import { getDefaultProviders, mergeStoredWithDefaults } from '@/storage/providers';
import type { AIProvider } from '@/types/provider';

const TEST_NONCE = 'test-nonce-1234';

function setupFakeDom() {
  const listeners = new Map<string, Array<(event: MessageEvent) => void>>();
  const posted: Array<Record<string, unknown>> = [];
  const originalFetch = vi.fn<typeof fetch>(async () => new Response('{"ok":true}', { status: 200 }));

  const fakeWindow = {
    location: { hostname: 'chatgpt.com', origin: 'https://chatgpt.com' },
    fetch: originalFetch,
    setTimeout: globalThis.setTimeout.bind(globalThis),
    clearTimeout: globalThis.clearTimeout.bind(globalThis),
    addEventListener(type: string, fn: (event: MessageEvent) => void) {
      const list = listeners.get(type) ?? [];
      list.push(fn);
      listeners.set(type, list);
    },
    postMessage(data: Record<string, unknown>) {
      posted.push(data);
    },
    dispatch(data: Record<string, unknown>) {
      const event = { source: fakeWindow, data } as unknown as MessageEvent;
      for (const fn of listeners.get('message') ?? []) fn(event);
    },
  };

  const fakeDocument = {
    documentElement: {
      setAttribute: vi.fn(),
    },
  };

  vi.stubGlobal('window', fakeWindow);
  vi.stubGlobal('document', fakeDocument);

  return { fakeWindow, originalFetch, posted };
}

describe('RequestInterceptor modal timeout suspension', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('suspends timeout on AWAITING_USER and blocks without calling originalFetch', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();

    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [
        {
          id: 'chatgpt',
          name: 'ChatGPT',
          domains: ['chatgpt.com'],
          enabled: true,
          promptProtection: true,
          fileProtection: true,
          requestConfigs: [
            {
              name: 'authenticated',
              urlPattern: '/backend-api/f/conversation',
              promptPath: 'messages[-1].content.parts',
            },
          ],
        },
      ],
    });

    const fetchPromise = fakeWindow.fetch('https://chatgpt.com/backend-api/f/conversation', {
      method: 'POST',
      body: JSON.stringify({
        messages: [{ content: { parts: ['My IBAN is FR7630006000011234567890189'] } }],
      }),
    });

    // Wait for async body read & postMessage
    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    const requestId = String(analyzeMsg?.requestId);

    // Notify modal is open awaiting user decision
    fakeWindow.dispatch({
      type: MSG.AWAITING_USER,
      requestId,
      __pvNonce: TEST_NONCE,
    });

    // Exceed the 35s analysis timeout while user reads the modal
    await vi.advanceTimersByTimeAsync(120_000);
    expect(originalFetch).not.toHaveBeenCalled();

    // User clicks "Fermer" (resolution: 'edit') on blocked modal
    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId,
      result: { action: 'block', resolution: 'edit' },
      __pvNonce: TEST_NONCE,
    });

    const response = await fetchPromise;
    expect(response.status).toBe(403);
    expect(originalFetch).not.toHaveBeenCalled();
  });

  it('replaces prompt and forwards after >35s when user chooses proceed_sanitized', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();

    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [
        {
          id: 'chatgpt',
          name: 'ChatGPT',
          domains: ['chatgpt.com'],
          enabled: true,
          promptProtection: true,
          fileProtection: true,
          requestConfigs: [
            {
              name: 'authenticated',
              urlPattern: '/backend-api/f/conversation',
              promptPath: 'messages[-1].content.parts',
            },
          ],
        },
      ],
    });

    const fetchPromise = fakeWindow.fetch('https://chatgpt.com/backend-api/f/conversation', {
      method: 'POST',
      body: JSON.stringify({
        messages: [{ content: { parts: ['Email: jean.dupont@acme.fr'] } }],
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    const requestId = String(analyzeMsg?.requestId);

    fakeWindow.dispatch({ type: MSG.AWAITING_USER, requestId, __pvNonce: TEST_NONCE });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(originalFetch).not.toHaveBeenCalled();

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId,
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'Email: <EMAIL_ADDRESS_1>',
      },
      __pvNonce: TEST_NONCE,
    });

    const response = await fetchPromise;
    expect(response.status).toBe(200);
    expect(originalFetch).toHaveBeenCalledTimes(1);
    const [, initArg] = originalFetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(initArg.body)).toContain('<EMAIL_ADDRESS_1>');
    expect(String(initArg.body)).not.toContain('jean.dupont@acme.fr');
  });

  it('sends only anonymized prompt when action is block and user chooses proceed_sanitized', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();

    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [
        {
          id: 'chatgpt',
          name: 'ChatGPT',
          domains: ['chatgpt.com'],
          enabled: true,
          promptProtection: true,
          fileProtection: true,
          requestConfigs: [
            {
              name: 'authenticated',
              urlPattern: '/backend-api/f/conversation',
              promptPath: 'messages[-1].content.parts',
            },
          ],
        },
      ],
    });

    const fetchPromise = fakeWindow.fetch('https://chatgpt.com/backend-api/f/conversation', {
      method: 'POST',
      body: JSON.stringify({
        messages: [{ content: { parts: ['My IBAN is FR7630006000011234567890189'] } }],
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    const requestId = String(analyzeMsg?.requestId);

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId,
      result: {
        action: 'block',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'My IBAN is <IBAN_CODE_1>',
      },
      __pvNonce: TEST_NONCE,
    });

    const response = await fetchPromise;
    expect(response.status).toBe(200);
    expect(originalFetch).toHaveBeenCalledTimes(1);
    const [, initArg] = originalFetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(initArg.body)).toContain('<IBAN_CODE_1>');
    expect(String(initArg.body)).not.toContain('FR7630006000011234567890189');
  });

  it('strictly blocks action=block with resolution=proceed_original', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();

    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [
        {
          id: 'chatgpt',
          name: 'ChatGPT',
          domains: ['chatgpt.com'],
          enabled: true,
          promptProtection: true,
          fileProtection: true,
          requestConfigs: [
            {
              name: 'authenticated',
              urlPattern: '/backend-api/f/conversation',
              promptPath: 'messages[-1].content.parts',
            },
          ],
        },
      ],
    });

    const fetchPromise = fakeWindow.fetch('https://chatgpt.com/backend-api/f/conversation', {
      method: 'POST',
      body: JSON.stringify({
        messages: [{ content: { parts: ['My IBAN is FR7630006000011234567890189'] } }],
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    const requestId = String(analyzeMsg?.requestId);

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId,
      result: {
        action: 'block',
        resolution: 'proceed_original',
      },
      __pvNonce: TEST_NONCE,
    });

    const response = await fetchPromise;
    expect(response.status).toBe(403);
    expect(originalFetch).not.toHaveBeenCalled();
  });
});

describe('mergeStoredWithDefaults', () => {
  it('preserves user toggles and custom providers while refreshing built-in requestConfigs', () => {
    const defaults = getDefaultProviders();
    const staleChatGpt: AIProvider = {
      ...defaults[0]!,
      enabled: false,
      fileProtection: false,
      requestConfigs: [defaults[0]!.requestConfigs[0]!],
    };
    const custom: AIProvider = {
      id: 'custom-deepseek',
      name: 'DeepSeek',
      vendor: 'DeepSeek',
      category: 'chat_assistant',
      description: 'Custom',
      website: 'https://chat.deepseek.com',
      domains: ['chat.deepseek.com'],
      enabled: true,
      promptProtection: true,
      fileProtection: false,
      isCustom: true,
      requestConfigs: [
        { name: 'chat', urlPattern: '/api/v0/chat/completion', promptPath: 'prompt' },
      ],
    };

    const merged = mergeStoredWithDefaults([staleChatGpt, custom], defaults);
    const chatgpt = merged.find((p) => p.id === 'chatgpt');
    expect(chatgpt?.enabled).toBe(false);
    expect(chatgpt?.fileProtection).toBe(false);
    expect(chatgpt?.requestConfigs.some((c) => c.urlPattern === '/backend-api/conversation')).toBe(true);
    expect(chatgpt?.requestConfigs.some((c) => c.urlPattern === '/backend-anon/conversation')).toBe(true);
    expect(merged.some((p) => p.id === 'custom-deepseek')).toBe(true);
  });

  it('automatically adds built-in gemini provider when missing from stored list', () => {
    const defaults = getDefaultProviders();
    const storedWithoutGemini = defaults.filter((p) => p.id !== 'gemini');
    const merged = mergeStoredWithDefaults(storedWithoutGemini, defaults);
    const gemini = merged.find((p) => p.id === 'gemini');
    expect(gemini).toBeDefined();
    expect(gemini?.domains).toContain('gemini.google.com');
    expect(gemini?.enabled).toBe(true);
    expect(gemini?.requestConfigs.some((c) => c.bodyFormat === 'form_json' && c.formField === 'f.req')).toBe(true);
  });

  it('automatically adds built-in grok provider when missing from stored list', () => {
    const defaults = getDefaultProviders();
    const storedWithoutGrok = defaults.filter((p) => p.id !== 'grok');
    const merged = mergeStoredWithDefaults(storedWithoutGrok, defaults);
    const grok = merged.find((p) => p.id === 'grok');
    expect(grok).toBeDefined();
    expect(grok?.domains).toContain('grok.com');
    expect(grok?.enabled).toBe(true);
    expect(grok?.requestConfigs.some((c) => c.urlPattern === '/rest/app-chat/conversations/new')).toBe(true);
    expect(grok?.requestConfigs.some((c) => c.urlPattern === '/rest/app-chat/conversations/*/responses')).toBe(true);
  });

  it('automatically adds built-in perplexity provider when missing from stored list', () => {
    const defaults = getDefaultProviders();
    const storedWithoutPerplexity = defaults.filter((p) => p.id !== 'perplexity');
    const merged = mergeStoredWithDefaults(storedWithoutPerplexity, defaults);
    const perplexity = merged.find((p) => p.id === 'perplexity');
    expect(perplexity).toBeDefined();
    expect(perplexity?.domains).toContain('perplexity.ai');
    expect(perplexity?.enabled).toBe(true);
    expect(perplexity?.requestConfigs.some((c) => c.urlPattern === '/rest/sse/perplexity_ask')).toBe(true);
  });

  it('automatically adds built-in deepseek provider when missing from stored list', () => {
    const defaults = getDefaultProviders();
    const storedWithoutDeepSeek = defaults.filter((p) => p.id !== 'deepseek');
    const merged = mergeStoredWithDefaults(storedWithoutDeepSeek, defaults);
    const deepseek = merged.find((p) => p.id === 'deepseek');
    expect(deepseek).toBeDefined();
    expect(deepseek?.domains).toContain('chat.deepseek.com');
    expect(deepseek?.enabled).toBe(true);
    expect(deepseek?.requestConfigs.some((c) => c.urlPattern === '/api/v0/chat/completion')).toBe(true);
  });
});

function setupFakeXhr() {
  const sentBodies: Array<unknown> = [];
  const originalOpen = vi.fn();
  const originalAbort = vi.fn();
  const originalSend = vi.fn(function (this: FakeXMLHttpRequest, body?: unknown) {
    sentBodies.push(body);
  });

  class FakeXMLHttpRequest extends EventTarget {
    readyState = 0;
    status = 0;
    statusText = '';
    responseText = '';
    response: unknown = '';

    open(...args: unknown[]): void {
      originalOpen.apply(this, args);
    }

    abort(): void {
      originalAbort.call(this);
    }

    send(body?: unknown): void {
      originalSend.call(this, body);
    }
  }

  vi.stubGlobal('XMLHttpRequest', FakeXMLHttpRequest);
  return { FakeXMLHttpRequest, originalSend, sentBodies };
}

describe('RequestInterceptor Gemini XMLHttpRequest support', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('blocks Gemini StreamGenerate XHR cleanly without calling originalSend', async () => {
    const { fakeWindow, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'gemini.google.com', origin: 'https://gemini.google.com' };
    const { FakeXMLHttpRequest, originalSend } = setupFakeXhr();

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const gemini = getDefaultProviders().find((p) => p.id === 'gemini')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [gemini],
    });

    const inner = [['IBAN FR7630006000011234567890189'], ['fr'], ['c_1', 'r_1', 'rc_1']];
    const body = new URLSearchParams({
      'f.req': JSON.stringify([null, JSON.stringify(inner)]),
      at: 'secret-token',
    }).toString();

    const xhr = new FakeXMLHttpRequest();
    const events: string[] = [];
    xhr.addEventListener('readystatechange', () => events.push('readystatechange'));
    xhr.addEventListener('load', () => events.push('load'));
    xhr.addEventListener('loadend', () => events.push('loadend'));

    xhr.open('POST', '/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate?rt=c', true);
    xhr.send(body);

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    expect((analyzeMsg?.request as { prompt: string }).prompt).toBe('IBAN FR7630006000011234567890189');

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: { action: 'block', resolution: 'block' },
      __pvNonce: TEST_NONCE,
    });
    await vi.advanceTimersByTimeAsync(0);

    expect(originalSend).not.toHaveBeenCalled();
    expect(xhr.readyState).toBe(4);
    expect(xhr.status).toBe(403);
    expect(events).toEqual(['readystatechange', 'load', 'loadend']);
  });

  it('forwards sanitized Gemini f.req XHR while preserving at token and metadata', async () => {
    const { fakeWindow, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'gemini.google.com', origin: 'https://gemini.google.com' };
    const { FakeXMLHttpRequest, originalSend, sentBodies } = setupFakeXhr();

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const gemini = getDefaultProviders().find((p) => p.id === 'gemini')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [gemini],
    });

    const inner = [['email alice@acme.fr', 0, null, ['att-1']], ['fr'], ['c_1', 'r_1', 'rc_1']];
    const body = new URLSearchParams({
      'f.req': JSON.stringify([null, JSON.stringify(inner)]),
      at: 'secret-token',
    }).toString();

    const xhr = new FakeXMLHttpRequest();
    xhr.open('POST', '/u/0/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate?rt=c', true);
    xhr.send(body);

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'email <EMAIL_ADDRESS_1>',
      },
      __pvNonce: TEST_NONCE,
    });
    await vi.advanceTimersByTimeAsync(0);

    expect(originalSend).toHaveBeenCalledTimes(1);
    const sentParams = new URLSearchParams(String(sentBodies[0]));
    expect(sentParams.get('at')).toBe('secret-token');
    const sentOuter = JSON.parse(sentParams.get('f.req') || '[]') as unknown[];
    expect(sentOuter[0]).toBeNull();
    expect(JSON.parse(sentOuter[1] as string)).toEqual([
      ['email <EMAIL_ADDRESS_1>', 0, null, ['att-1']],
      ['fr'],
      ['c_1', 'r_1', 'rc_1'],
    ]);
  });
});

describe('RequestInterceptor Grok fetch support', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('forwards sanitized Grok conversation reply preserving modelName and fileAttachments', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'grok.com', origin: 'https://grok.com' };

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const grok = getDefaultProviders().find((p) => p.id === 'grok')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [grok],
    });

    const fetchPromise = fakeWindow.fetch('https://grok.com/rest/app-chat/conversations/conv-123/responses', {
      method: 'POST',
      body: JSON.stringify({
        modelName: 'grok-3',
        message: 'Mon email est alice@acme.fr',
        fileAttachments: ['f1'],
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    expect((analyzeMsg?.request as { prompt: string }).prompt).toBe('Mon email est alice@acme.fr');

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'Mon email est <EMAIL_ADDRESS_1>',
      },
      __pvNonce: TEST_NONCE,
    });

    await fetchPromise;
    expect(originalFetch).toHaveBeenCalledTimes(1);
    const callInit = originalFetch.mock.calls[0]?.[1];
    expect(JSON.parse(String(callInit?.body))).toEqual({
      modelName: 'grok-3',
      message: 'Mon email est <EMAIL_ADDRESS_1>',
      fileAttachments: ['f1'],
    });
  });
});

describe('RequestInterceptor MAIN-world handshake and FormData', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('locks nonce once on HANDSHAKE and intercepts Gemini FormData XHR', async () => {
    const { fakeWindow, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'gemini.google.com', origin: 'https://gemini.google.com' };
    const { FakeXMLHttpRequest, originalSend, sentBodies } = setupFakeXhr();

    const interceptor = new RequestInterceptor('');
    interceptor.install();

    expect(posted.some((m) => m.type === MSG.INTERCEPTOR_BOOT)).toBe(true);

    const gemini = getDefaultProviders().find((p) => p.id === 'gemini')!;
    const realNonce = 'locked-nonce-xyz';
    fakeWindow.dispatch({
      type: MSG.HANDSHAKE,
      __pvNonce: realNonce,
      providers: [gemini],
    });

    // Attacker attempts a second handshake with a different nonce — must be ignored
    fakeWindow.dispatch({
      type: MSG.HANDSHAKE,
      __pvNonce: 'evil-nonce',
      providers: [],
    });

    const inner = [['email alice@acme.fr'], ['fr'], ['c_1', 'r_1', 'rc_1']];
    const fd = new FormData();
    fd.append('f.req', JSON.stringify([null, JSON.stringify(inner)]));
    fd.append('at', 'secret-token');

    const xhr = new FakeXMLHttpRequest();
    xhr.open('POST', '/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate?rt=c', true);
    xhr.send(fd);

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    expect(analyzeMsg?.__pvNonce).toBe(realNonce);

    // Reply with wrong nonce must be ignored
    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: { action: 'allow', resolution: 'proceed_original' },
      __pvNonce: 'evil-nonce',
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(originalSend).not.toHaveBeenCalled();

    // Reply with locked nonce forwards rebuilt FormData
    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'email <EMAIL_ADDRESS_1>',
      },
      __pvNonce: realNonce,
    });
    await vi.advanceTimersByTimeAsync(0);

    expect(originalSend).toHaveBeenCalledTimes(1);
    const sentForm = sentBodies[0] as FormData;
    expect(sentForm).toBeInstanceOf(FormData);
    expect(sentForm.get('at')).toBe('secret-token');
    const sentOuter = JSON.parse(String(sentForm.get('f.req'))) as unknown[];
    expect(JSON.parse(sentOuter[1] as string)).toEqual([
      ['email <EMAIL_ADDRESS_1>'],
      ['fr'],
      ['c_1', 'r_1', 'rc_1'],
    ]);
  });

  it('skips duplicate analysis once for MSG.APPROVE_PROMPT and analyzes the second send', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'grok.com', origin: 'https://grok.com' };

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const grok = getDefaultProviders().find((p) => p.id === 'grok')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [grok],
    });

    const promptText = 'Email: <EMAIL_ADDRESS_1>';
    fakeWindow.dispatch({
      type: MSG.APPROVE_PROMPT,
      __pvNonce: TEST_NONCE,
      prompt: promptText,
    });

    // First send matches one-time approval → forwarded immediately without ANALYZE_REQUEST
    await fakeWindow.fetch('https://grok.com/rest/app-chat/conversations/new', {
      method: 'POST',
      body: JSON.stringify({ message: promptText }),
    });
    expect(originalFetch).toHaveBeenCalledTimes(1);
    expect(posted.some((m) => m.type === MSG.ANALYZE_REQUEST)).toBe(false);

    // Second send has no approval left → triggers ANALYZE_REQUEST
    const secondFetch = fakeWindow.fetch('https://grok.com/rest/app-chat/conversations/new', {
      method: 'POST',
      body: JSON.stringify({ message: promptText }),
    });
    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: { action: 'allow', resolution: 'proceed_original' },
      __pvNonce: TEST_NONCE,
    });
    await secondFetch;
    expect(originalFetch).toHaveBeenCalledTimes(2);
  });
});

describe('RequestInterceptor Perplexity fetch support', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('matches www.perplexity.ai and forwards sanitized query_str preserving params', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'www.perplexity.ai', origin: 'https://www.perplexity.ai' };

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const perplexity = getDefaultProviders().find((p) => p.id === 'perplexity')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [perplexity],
    });

    const fetchPromise = fakeWindow.fetch('https://www.perplexity.ai/rest/sse/perplexity_ask', {
      method: 'POST',
      body: JSON.stringify({
        query_str: 'Email alice@acme.fr',
        params: { mode: 'concise', attachments: [] },
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    expect((analyzeMsg?.request as { prompt: string }).prompt).toBe('Email alice@acme.fr');

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'Email <EMAIL_ADDRESS_1>',
      },
      __pvNonce: TEST_NONCE,
    });

    await fetchPromise;
    expect(originalFetch).toHaveBeenCalledTimes(1);
    const callInit = originalFetch.mock.calls[0]?.[1];
    expect(JSON.parse(String(callInit?.body))).toEqual({
      query_str: 'Email <EMAIL_ADDRESS_1>',
      params: { mode: 'concise', attachments: [] },
    });
  });
});

describe('RequestInterceptor DeepSeek fetch support', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('matches chat.deepseek.com and forwards sanitized prompt preserving session metadata', async () => {
    const { fakeWindow, originalFetch, posted } = setupFakeDom();
    fakeWindow.location = { hostname: 'chat.deepseek.com', origin: 'https://chat.deepseek.com' };

    const interceptor = new RequestInterceptor(TEST_NONCE);
    interceptor.install();
    const deepseek = getDefaultProviders().find((p) => p.id === 'deepseek')!;
    fakeWindow.dispatch({
      type: MSG.PROVIDER_CONFIGS,
      __pvNonce: TEST_NONCE,
      providers: [deepseek],
    });

    const fetchPromise = fakeWindow.fetch('https://chat.deepseek.com/api/v0/chat/completion', {
      method: 'POST',
      body: JSON.stringify({
        chat_session_id: 's1',
        prompt: 'Email alice@acme.fr',
        ref_file_ids: ['f1'],
        thinking_enabled: true,
      }),
    });

    await vi.advanceTimersByTimeAsync(10);
    const analyzeMsg = posted.find((m) => m.type === MSG.ANALYZE_REQUEST);
    expect(analyzeMsg).toBeDefined();
    expect((analyzeMsg?.request as { prompt: string }).prompt).toBe('Email alice@acme.fr');

    fakeWindow.dispatch({
      type: MSG.ANALYSIS_RESULT,
      requestId: String(analyzeMsg?.requestId),
      result: {
        action: 'sanitize',
        resolution: 'proceed_sanitized',
        sanitizedPrompt: 'Email <EMAIL_ADDRESS_1>',
      },
      __pvNonce: TEST_NONCE,
    });

    await fetchPromise;
    expect(originalFetch).toHaveBeenCalledTimes(1);
    const callInit = originalFetch.mock.calls[0]?.[1];
    expect(JSON.parse(String(callInit?.body))).toEqual({
      chat_session_id: 's1',
      prompt: 'Email <EMAIL_ADDRESS_1>',
      ref_file_ids: ['f1'],
      thinking_enabled: true,
    });
  });
});
