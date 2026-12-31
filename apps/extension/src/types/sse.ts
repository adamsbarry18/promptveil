import type { ShieldAnalysisResponse, ProgressDisplay } from './shield';

export interface SSEProgressEvent {
  step: string;
  current: number;
  total: number;
  message: string;
  display?: ProgressDisplay;
  metadata?: Record<string, unknown>;
}

export interface SSEErrorEvent {
  error?: string;
  message?: string;
  code?: string;
}

export interface SSEDoneEvent {
  message?: string;
}

export interface SSECallbacks {
  onProgress?: (event: SSEProgressEvent) => void;
  onResult?: (result: ShieldAnalysisResponse) => void;
  onError?: (event: SSEErrorEvent) => void;
  onDone?: (event: SSEDoneEvent) => void;
}
