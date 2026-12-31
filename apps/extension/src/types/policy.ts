export type PolicyAction = 'block' | 'sanitize' | 'alert';
export type ShieldAction = 'allow' | PolicyAction;
export type PolicySeverity = 'low' | 'medium' | 'high';

export type DataCategory =
  | 'pii'
  | 'pci'
  | 'phi'
  | 'secret'
  | 'financial_information'
  | 'network_information'
  | 'business_information'
  | 'ip'
  | 'other';

export interface PolicyRule {
  id: string;
  name: string;
  description: string;
  dataCategory: DataCategory;
  severity: PolicySeverity;
  action: PolicyAction;
  enabled: boolean;
  entities: string[];
  bannedWords: string[];
  regexPatterns: string[];
  appliedLanguages?: ('en' | 'fr')[] | null;
  isCustom?: boolean;
}

export interface BackendPolicyRule {
  id: string;
  name: string;
  action: PolicyAction;
  severity: PolicySeverity;
  data_category: DataCategory;
  enabled: boolean;
  entities: string[];
  banned_words: string[];
  regex_patterns: string[];
  applied_languages?: ('en' | 'fr')[] | null;
}

export interface ViolatedPolicySummary {
  id: string;
  name: string;
  action: PolicyAction;
  severity: string;
  data_category: string;
  match_count: number;
}
