export interface ProviderRequestConfig {
  name: string;
  urlPattern: string;
  promptPath: string;
  bodyFormat?: 'json' | 'form_json';
  formField?: string;
  optional?: boolean;
  fileUploadSelectors?: string[];
}

export interface AIProvider {
  id: string;
  name: string;
  vendor: string;
  category?: string;
  description?: string;
  website?: string;
  domains: string[];
  enabled: boolean;
  promptProtection: boolean;
  fileProtection: boolean;
  isCustom?: boolean;
  requestConfigs: ProviderRequestConfig[];
}
