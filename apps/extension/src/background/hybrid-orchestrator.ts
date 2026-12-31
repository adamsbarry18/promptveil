import { analyzePromptLocally, applyActionOverride } from '@/local-engine/engine';
import { recordActivity } from '@/storage/history';
import { getPolicies, toBackendPolicies } from '@/storage/policies';
import { getSettings, isPaused } from '@/storage/settings';
import type {
  AnalyzeFilePayload,
  AnalyzePromptPayload,
  ShieldAnalysisResponse,
  ProgressDisplay,
} from '@/types/shield';
import type { AnalysisMessageResponse } from '@/types/storage';
import { CircuitBreaker } from '@/utils/circuit-breaker';
import { analyzeFilesStream, analyzePromptStream } from './streaming-client';

const breaker = new CircuitBreaker(3, 30_000);

function emitTabProgress(tabId: number | undefined, sessionId: string | undefined, display: ProgressDisplay): void {
  if (typeof tabId !== 'number') return;
  void browser.tabs
    .sendMessage(tabId, {
      type: 'shieldProgress',
      sessionId,
      display,
    })
    .catch(() => undefined);
}

function uniqueCategories(result: ShieldAnalysisResponse): string[] {
  const set = new Set<string>();
  for (const det of result.scan_detections) {
    if (det.entity) set.add(det.entity);
  }
  return Array.from(set);
}

async function finalizeAndRecord(
  result: ShieldAnalysisResponse,
  sourceType: 'prompt' | 'file',
  providerName: string,
  requestHost: string,
): Promise<AnalysisMessageResponse> {
  const settings = await getSettings();
  const adjustedAction = applyActionOverride(result.action, settings.quickActionOverride);
  const finalResult: ShieldAnalysisResponse = {
    ...result,
    action: adjustedAction,
  };

  await recordActivity({
    providerName,
    requestHost,
    sourceType,
    action: finalResult.action,
    engineUsed: finalResult.engine_mode,
    categories: uniqueCategories(finalResult),
    matchCount: finalResult.scan_detections.length,
  });

  return {
    result: finalResult,
    engineUsed: finalResult.engine_mode,
  };
}

export function resetBackendCircuitBreaker(): void {
  breaker.reset();
}

export async function handleAnalyzePrompt(
  payload: AnalyzePromptPayload,
  tabId?: number,
): Promise<AnalysisMessageResponse> {
  const [settings, policies] = await Promise.all([getSettings(), getPolicies()]);
  const providerName = payload.providerName || payload.requestHost;

  if (isPaused(settings)) {
    return {
      result: {
        action: 'allow',
        violated_policies: [],
        scan_detections: [],
        matches: [],
        overall_risk_score: 0,
        sanitized_prompt: payload.prompt,
        engine_mode: 'local',
      },
      engineUsed: 'local',
    };
  }

  if (settings.engineMode === 'local') {
    const localResult = analyzePromptLocally(payload.prompt, policies, 'local');
    return finalizeAndRecord(localResult, 'prompt', providerName, payload.requestHost);
  }

  const shouldTryBackend = !breaker.isOpen();
  if (shouldTryBackend) {
    try {
      const backendResult = await analyzePromptStream(
        settings.backendUrl,
        payload,
        toBackendPolicies(policies),
        {
          onProgress: (evt) => {
            if (evt.display) {
              emitTabProgress(tabId, payload.sessionId, evt.display);
            }
          },
        },
      );
      breaker.recordSuccess();
      return finalizeAndRecord(backendResult, 'prompt', providerName, payload.requestHost);
    } catch {
      breaker.recordFailure();
    }
  }

  // Fallback handling when backend is unavailable
  if (settings.engineMode === 'hybrid' || settings.failMode === 'fallback_local') {
    const fallbackResult = analyzePromptLocally(payload.prompt, policies, 'local_fallback');
    return finalizeAndRecord(fallbackResult, 'prompt', providerName, payload.requestHost);
  }

  if (settings.failMode === 'fail_closed') {
    const blocked: ShieldAnalysisResponse = {
      action: 'block',
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: 1,
      engine_mode: 'fail_closed',
      analysis_failed: true,
      error_code: 'backend_unreachable',
      error_message: 'FastAPI backend unreachable (fail-closed policy active).',
    };
    return finalizeAndRecord(blocked, 'prompt', providerName, payload.requestHost);
  }

  const allowed: ShieldAnalysisResponse = {
    action: 'allow',
    violated_policies: [],
    scan_detections: [],
    matches: [],
    overall_risk_score: 0,
    sanitized_prompt: payload.prompt,
    engine_mode: 'fail_open',
    analysis_failed: true,
    error_code: 'backend_unreachable',
  };
  return finalizeAndRecord(allowed, 'prompt', providerName, payload.requestHost);
}

export async function handleAnalyzeFile(
  payload: AnalyzeFilePayload,
  tabId?: number,
): Promise<AnalysisMessageResponse> {
  const [settings, policies] = await Promise.all([getSettings(), getPolicies()]);
  const providerName = payload.providerName || payload.requestHost;

  if (isPaused(settings)) {
    return {
      result: {
        action: 'allow',
        violated_policies: [],
        scan_detections: [],
        matches: [],
        overall_risk_score: 0,
        engine_mode: 'local',
      },
      engineUsed: 'local',
    };
  }

  if (settings.engineMode === 'local') {
    const localFileNotice: ShieldAnalysisResponse = {
      action: settings.failMode === 'fail_closed' ? 'block' : 'alert',
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: 0,
      engine_mode: 'local',
      analysis_failed: true,
      error_code: 'backend_required_for_files',
      error_message: 'File scanning requires the FastAPI backend.',
    };
    return finalizeAndRecord(localFileNotice, 'file', providerName, payload.requestHost);
  }

  try {
    emitTabProgress(tabId, payload.sessionId, {
      progress: 5,
      label: 'Uploading file for local scan...',
    });
    const backendResult = await analyzeFilesStream(
      settings.backendUrl,
      payload,
      toBackendPolicies(policies),
      {
        onProgress: (evt) => {
          if (evt.display) {
            emitTabProgress(tabId, payload.sessionId, evt.display);
          }
        },
      },
    );
    breaker.recordSuccess();
    return finalizeAndRecord(backendResult, 'file', providerName, payload.requestHost);
  } catch (err) {
    breaker.recordFailure();
    const fallbackAction = settings.failMode === 'fail_open' ? 'allow' : 'block';
    const failedResult: ShieldAnalysisResponse = {
      action: fallbackAction,
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: fallbackAction === 'block' ? 1 : 0,
      engine_mode: settings.failMode === 'fail_open' ? 'fail_open' : 'fail_closed',
      analysis_failed: true,
      error_code: 'backend_unreachable',
      error_message: err instanceof Error ? err.message : String(err),
    };
    return finalizeAndRecord(failedResult, 'file', providerName, payload.requestHost);
  }
}
