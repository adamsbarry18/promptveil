export interface InterceptorRequestConfig {
  name: string;
  urlPattern: string;
  promptPath: string;
  bodyFormat?: 'json' | 'form_json';
  formField?: string;
  optional?: boolean;
  fileUploadSelectors?: string[];
}

export interface InterceptorProviderConfig {
  id: string;
  name: string;
  domains: string[];
  enabled: boolean;
  promptProtection: boolean;
  fileProtection: boolean;
  requestConfigs: InterceptorRequestConfig[];
}

export interface InterceptorAnalysisResult {
  action: 'allow' | 'alert' | 'sanitize' | 'block';
  resolution?: 'proceed_sanitized' | 'proceed_original' | 'block' | 'edit';
  sanitizedPrompt?: string | null;
}
