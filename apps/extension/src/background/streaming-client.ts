import type {
  AnalyzeFilePayload,
  AnalyzePromptPayload,
  BackendHealthStatus,
  ShieldAnalysisResponse,
} from '@/types/shield';
import type { BackendPolicyRule } from '@/types/policy';
import type { SSECallbacks, SSEDoneEvent, SSEErrorEvent, SSEProgressEvent } from '@/types/sse';
import { base64ToUint8Array } from '@/utils/base64';
import { SSELineParser, parseSSEJson } from './sse-parser';

const CONNECT_TIMEOUT_MS = 12_000;
const IDLE_TIMEOUT_MS = 90_000;

export async function checkBackendHealth(backendUrl: string): Promise<BackendHealthStatus> {
  const url = `${backendUrl.replace(/\/+$/, '')}/health`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5_000);
  const startedAt = Date.now();
  try {
    const response = await fetch(url, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    const latencyMs = Date.now() - startedAt;
    if (!response.ok) {
      return { reachable: false, latencyMs, error: `HTTP ${response.status}` };
    }
    const body = (await response.json()) as {
      status?: string;
      version?: string;
      engine?: BackendHealthStatus['engine'];
    };
    const isPrivaPromptHealth =
      body.status === 'ok' &&
      Boolean(body.engine) &&
      typeof body.engine?.presidio === 'boolean';
    return {
      reachable: isPrivaPromptHealth,
      status: body.status,
      version: body.version,
      engine: body.engine,
      latencyMs,
      ...(!isPrivaPromptHealth && { error: 'Not a PrivaPrompt server' }),
    };
  } catch (err) {
    return {
      reachable: false,
      error: err instanceof Error ? err.message : String(err),
    };
  } finally {
    clearTimeout(timer);
  }
}

async function consumeSSEStream(
  response: Response,
  callbacks: SSECallbacks,
  abortController: AbortController,
): Promise<ShieldAnalysisResponse> {
  if (!response.body) {
    throw new Error('SSE response has no body');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSELineParser();
  let buffer = '';
  let result: ShieldAnalysisResponse | null = null;
  let streamError: string | null = null;

  let idleTimer: ReturnType<typeof setTimeout> | null = null;
  const resetIdle = () => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => abortController.abort(), IDLE_TIMEOUT_MS);
  };

  const dispatch = (event: string, data: string) => {
    if (event === 'progress') {
      callbacks.onProgress?.(parseSSEJson<SSEProgressEvent>(data));
    } else if (event === 'result') {
      result = parseSSEJson<ShieldAnalysisResponse>(data);
      callbacks.onResult?.(result);
    } else if (event === 'error') {
      const errEvt = parseSSEJson<SSEErrorEvent>(data);
      streamError = errEvt.error || errEvt.message || 'Analysis error';
      callbacks.onError?.(errEvt);
    } else if (event === 'done') {
      callbacks.onDone?.(parseSSEJson<SSEDoneEvent>(data));
    }
  };

  resetIdle();
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      resetIdle();
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const line of lines) {
        const msg = parser.feedLine(line);
        if (msg) dispatch(msg.event, msg.data);
      }
    }
    if (buffer) {
      const msg = parser.feedLine(buffer);
      if (msg) dispatch(msg.event, msg.data);
    }
    const trailing = parser.flush();
    if (trailing) dispatch(trailing.event, trailing.data);
  } finally {
    if (idleTimer) clearTimeout(idleTimer);
    reader.releaseLock();
  }

  if (streamError) {
    throw new Error(streamError);
  }
  if (!result) {
    throw new Error('SSE stream ended without a result event');
  }
  return result;
}

export async function analyzePromptStream(
  backendUrl: string,
  payload: AnalyzePromptPayload,
  policies: BackendPolicyRule[],
  callbacks: SSECallbacks = {},
): Promise<ShieldAnalysisResponse> {
  const url = `${backendUrl.replace(/\/+$/, '')}/api/v1/shield/analyze-prompt/stream`;
  const abortController = new AbortController();
  const connectTimer = setTimeout(() => abortController.abort(), CONNECT_TIMEOUT_MS);

  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        'Cache-Control': 'no-cache',
      },
      body: JSON.stringify({
        prompt: payload.prompt,
        request_meta: {
          host: payload.requestHost,
          provider: payload.providerId ?? payload.providerName ?? 'unknown',
        },
        policies,
      }),
      signal: abortController.signal,
    });
    clearTimeout(connectTimer);

    if (!response.ok) {
      throw new Error(`Backend HTTP ${response.status}`);
    }
    return await consumeSSEStream(response, callbacks, abortController);
  } finally {
    clearTimeout(connectTimer);
  }
}

export async function analyzeFilesStream(
  backendUrl: string,
  payload: AnalyzeFilePayload,
  policies: BackendPolicyRule[],
  callbacks: SSECallbacks = {},
): Promise<ShieldAnalysisResponse> {
  const url = `${backendUrl.replace(/\/+$/, '')}/api/v1/shield/analyze-files/stream`;
  const formData = new FormData();
  formData.append('policies_json', JSON.stringify(policies));
  formData.append(
    'request_meta_json',
    JSON.stringify({
      host: payload.requestHost,
      provider: payload.providerId ?? payload.providerName ?? 'unknown',
    }),
  );
  const rawBytes = payload.fileBase64
    ? base64ToUint8Array(payload.fileBase64)
    : new Uint8Array(payload.fileBytes ?? []);
  formData.append(
    'files',
    new Blob([new Uint8Array(rawBytes)], {
      type: payload.fileType || 'application/octet-stream',
    }),
    payload.fileName || 'upload.bin',
  );

  const abortController = new AbortController();
  const connectTimer = setTimeout(() => abortController.abort(), CONNECT_TIMEOUT_MS);

  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        Accept: 'text/event-stream',
        'Cache-Control': 'no-cache',
      },
      body: formData,
      signal: abortController.signal,
    });
    clearTimeout(connectTimer);

    if (!response.ok) {
      throw new Error(`Backend HTTP ${response.status}`);
    }
    return await consumeSSEStream(response, callbacks, abortController);
  } finally {
    clearTimeout(connectTimer);
  }
}
