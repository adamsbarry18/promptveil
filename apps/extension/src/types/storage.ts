import type { EngineUsed, ShieldAnalysisResponse } from './shield';
import type { ShieldAction } from './policy';

export type EngineMode = 'hybrid' | 'local' | 'backend';
export type FailMode = 'fallback_local' | 'fail_closed' | 'fail_open';
export type QuickActionOverride = 'policy' | 'sanitize' | 'block' | 'alert';
export type ThemePreference = 'system' | 'dark' | 'light';
export type LocalePreference = 'auto' | 'en' | 'fr';

export interface PromptVeilSettings {
  engineMode: EngineMode;
  backendUrl: string;
  failMode: FailMode;
  globalPausedUntil: number | null;
  quickActionOverride: QuickActionOverride;
  theme: ThemePreference;
  locale: LocalePreference;
}

export interface ActivityEntry {
  id: string;
  timestamp: number;
  providerName: string;
  requestHost: string;
  sourceType: 'prompt' | 'file';
  action: ShieldAction;
  engineUsed: EngineUsed | string;
  categories: string[];
  matchCount: number;
}

export interface DailyStats {
  date: string;
  scanned: number;
  sanitized: number;
  blocked: number;
  alerted: number;
}

export interface AnalysisMessageResponse {
  result: ShieldAnalysisResponse;
  engineUsed: EngineUsed | string;
}
