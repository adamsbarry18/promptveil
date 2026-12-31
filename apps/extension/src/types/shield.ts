import type { ShieldAction, ViolatedPolicySummary } from './policy';

export interface ScanDetection {
  start: number;
  end: number;
  entity: string;
  score: number;
  explanation?: string | null;
  metadata?: Record<string, unknown> | null;
}

export interface ShieldMatch {
  entity_type: string;
  text: string;
  score: number;
  start?: number | null;
  end?: number | null;
  source_id?: string | null;
  recognizer?: string | null;
  language?: string | null;
  detection_pass?: string | null;
}

export interface SourceArtifact {
  artifact_id: string;
  role: 'sanitized' | 'annotated';
  kind: 'inline_base64' | 'reference';
  media_type: string;
  filename?: string | null;
  size_bytes: number;
  encoding?: string | null;
  inline_base64?: string | null;
  ref?: Record<string, unknown> | null;
  metadata?: Record<string, unknown>;
}

export interface AnalysisSourceOutput {
  source_id: string;
  source_type: string;
  scan_detections: ScanDetection[];
  matches: ShieldMatch[];
  overall_risk_score: number;
  artifacts: SourceArtifact[];
  sanitized_prompt?: string | null;
  ocr_text?: string | null;
  metadata?: Record<string, unknown>;
}

export type EngineUsed = 'local' | 'local_fallback' | 'presidio' | 'presidio+onnx' | 'fail_closed' | 'fail_open';

export interface ShieldAnalysisResponse {
  action: ShieldAction;
  violated_policies: ViolatedPolicySummary[];
  scan_detections: ScanDetection[];
  matches: ShieldMatch[];
  overall_risk_score: number;
  outputs?: AnalysisSourceOutput[];
  sanitized_prompt?: string | null;
  ocr_text?: string | null;
  metadata?: Record<string, unknown>;
  engine_mode: EngineUsed | string;
  analysis_failed?: boolean;
  error_code?: string;
  error_message?: string;
}

export interface ReplacementFile {
  fileName: string;
  mediaType: string;
  bytes: number[];
}

export interface BackendHealthStatus {
  reachable: boolean;
  status?: string;
  version?: string;
  latencyMs?: number;
  engine?: {
    presidio: boolean;
    onnx_inference: boolean;
    onnx_model: string | null;
    ocr_available: boolean;
  };
  error?: string;
}

export interface ProgressDisplay {
  progress: number;
  label: string;
  detail?: string | null;
}

export interface AnalyzePromptPayload {
  prompt: string;
  providerId?: string;
  providerName?: string;
  requestHost: string;
  requestUrl?: string;
  sessionId?: string;
}

export interface AnalyzeFilePayload {
  fileName: string;
  fileType: string;
  fileBytes?: number[];
  fileBase64?: string;
  providerId?: string;
  providerName?: string;
  requestHost: string;
  sessionId?: string;
}

export type ModalResolution = 'proceed_sanitized' | 'proceed_original' | 'block' | 'edit';
