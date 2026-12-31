import { isValidFrenchNir, isValidIban, isValidLuhn } from './validators';

export interface RawDetection {
  start: number;
  end: number;
  entity: string;
  score: number;
  text: string;
  recognizer: string;
  pattern?: string;
  word?: string;
}

interface PatternSpec {
  entity: string;
  regex: RegExp;
  score: number;
  recognizer: string;
  group?: number;
  validate?: (match: string) => boolean;
}

const BUILTIN_PATTERNS: PatternSpec[] = [
  // Secrets & API keys (high precision)
  {
    entity: 'SECRET',
    regex: /\bAKIA[0-9A-Z]{16}\b/g,
    score: 0.99,
    recognizer: 'local_aws_key',
  },
  {
    entity: 'SECRET',
    regex: /\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{20,}\b/g,
    score: 0.98,
    recognizer: 'local_api_key',
  },
  {
    entity: 'SECRET',
    regex: /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b/g,
    score: 0.99,
    recognizer: 'local_github_token',
  },
  {
    entity: 'SECRET',
    regex: /\bglpat-[A-Za-z0-9_-]{20,}\b/g,
    score: 0.98,
    recognizer: 'local_gitlab_token',
  },
  {
    entity: 'SECRET',
    regex: /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/g,
    score: 0.98,
    recognizer: 'local_slack_token',
  },
  {
    entity: 'SECRET',
    regex: /\bAIza[0-9A-Za-z_-]{35}\b/g,
    score: 0.98,
    recognizer: 'local_google_key',
  },
  {
    entity: 'SECRET',
    regex: /\bhf_[A-Za-z0-9]{20,}\b/g,
    score: 0.97,
    recognizer: 'local_hf_token',
  },
  {
    entity: 'SECRET',
    regex: /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g,
    score: 0.96,
    recognizer: 'local_jwt',
  },
  {
    entity: 'SECRET',
    regex: /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----/g,
    score: 1.0,
    recognizer: 'local_private_key',
  },
  {
    entity: 'SECRET',
    regex: /\bBearer\s+([A-Za-z0-9._~+/=-]{20,})\b/g,
    score: 0.94,
    recognizer: 'local_bearer_token',
    group: 1,
  },
  {
    entity: 'SECRET',
    regex: /\b(?:api[_-]?key|secret|token|password|passwd|pwd|mot de passe)\s*[:=]\s*(?!(?:api[_-]?key|secret|token|password|passwd|pwd)\s*[:=])["']?([^\s"';,=]{6,})["']?/gi,
    score: 0.92,
    recognizer: 'local_kv_secret',
    group: 1,
  },

  // Financial
  {
    entity: 'IBAN_CODE',
    regex: /\b[A-Z]{2}\d{2}(?:[\s-]?[A-Z0-9]{4}){2,7}(?:[\s-]?[A-Z0-9]{1,4})?\b/gi,
    score: 0.97,
    recognizer: 'local_iban',
    validate: isValidIban,
  },
  {
    entity: 'CREDIT_CARD',
    regex: /\b(?:\d[ -]?){13,18}\d\b/g,
    score: 0.96,
    recognizer: 'local_credit_card',
    validate: isValidLuhn,
  },

  // Government IDs (FR)
  {
    entity: 'FR_NIR',
    regex: /\b[12]\s?\d{2}\s?(?:0[1-9]|1[0-2]|20)\s?(?:\d{2}|2[AB])\s?\d{3}\s?\d{3}\s?\d{2}\b/gi,
    score: 0.98,
    recognizer: 'local_fr_nir',
    validate: isValidFrenchNir,
  },
  {
    entity: 'FR_PASSPORT',
    regex: /\b\d{2}[A-Z]{2}\d{5}\b/g,
    score: 0.9,
    recognizer: 'local_fr_passport',
  },

  // Contact / PII
  {
    entity: 'EMAIL_ADDRESS',
    regex: /(?<![:/@])\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g,
    score: 0.96,
    recognizer: 'local_email',
  },
  {
    entity: 'PHONE_NUMBER',
    regex: /(?:\+33|0033)[\s.-]?(?:\(0\)|0)?[\s.-]?[1-9](?:[\s.-]?\d{2}){4}\b|\b0[1-9](?:[\s.-]?\d{2}){4}\b|\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}\b/g,
    score: 0.88,
    recognizer: 'local_phone',
  },

  // Network
  {
    entity: 'IP_ADDRESS',
    regex: /\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b/g,
    score: 0.9,
    recognizer: 'local_ipv4',
  },
  {
    entity: 'URL',
    regex: /\bhttps?:\/\/(?:[^\s:@/]+:[^\s@/]+@[^\s]+|(?:localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|[A-Za-z0-9.-]+\.(?:local|internal))(?::\d+)?[^\s]*)/gi,
    score: 0.98,
    recognizer: 'local_private_url',
  },

  // Labeled account numbers & birth dates
  {
    entity: 'ACCOUNT_NUMBER',
    regex: /\b(?:account|compte|rib)(?:\s+client)?\s*(?:n[°o]?|#|number|num[eé]ro)?\s*[:#]?\s*((?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{5,24})\b/gi,
    score: 0.85,
    recognizer: 'local_account_number',
    group: 1,
  },
  {
    entity: 'DATE_TIME',
    regex: /\b(?:n[eé](?:e)?\s+le|date\s+de\s+naissance|born\s+on|dob|birth\s*date)\s*[:-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b/gi,
    score: 0.85,
    recognizer: 'local_birth_date',
    group: 1,
  },

  // Contextual PERSON & LOCATION (FR/EN)
  {
    entity: 'PERSON',
    regex: /\b(?:je m'appelle|mon nom est|my name is|i am|i'm|contact(?:ez)?|signed by)\s+([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,2})\b/gi,
    score: 0.85,
    recognizer: 'local_person_intro',
    group: 1,
    validate: (val) => /^[A-ZÀ-ÖØ-Þ]/.test(val),
  },
  {
    entity: 'PERSON',
    regex: /\b(?:M\.|Mme|Mr\.|Mrs\.|Ms\.|Dr\.)\s+([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+)?)\b/g,
    score: 0.85,
    recognizer: 'local_person_honorific',
    group: 1,
  },
  {
    entity: 'LOCATION',
    regex: /\b\d{1,4}(?:\s?(?:bis|ter|[A-Z]))?,?\s+(?:rue|avenue|av\.|boulevard|bd\.|all[eé]e|impasse|place|quai|chemin|route|street|st\.|ave\.|road|rd\.|lane|ln\.|drive|dr\.|blvd\.)\s+[A-Za-zÀ-ÖØ-öø-ÿ0-9' -]{2,50}(?:,\s*(?:\d{5}\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]+)?/gi,
    score: 0.88,
    recognizer: 'local_street_address',
  },
];

const MAX_REGEX_PATTERN_LENGTH = 500;
const MAX_MATCHES_PER_PATTERN = 200;

export function runBuiltinDetectors(text: string, enabledEntities: Set<string>): RawDetection[] {
  const results: RawDetection[] = [];

  for (const spec of BUILTIN_PATTERNS) {
    if (!enabledEntities.has(spec.entity)) continue;
    const regex = new RegExp(spec.regex.source, spec.regex.flags);
    let count = 0;
    let match: RegExpExecArray | null;
    while ((match = regex.exec(text)) !== null) {
      if (++count > MAX_MATCHES_PER_PATTERN) break;
      const groupIdx = spec.group ?? 0;
      const fullMatch = match[0];
      const value = match[groupIdx];
      if (!fullMatch || !value) {
        regex.lastIndex += 1;
        continue;
      }
      const relativeOffset = groupIdx === 0 ? 0 : fullMatch.lastIndexOf(value);
      const start = match.index + Math.max(0, relativeOffset);
      if (spec.validate && !spec.validate(value)) continue;
      results.push({
        start,
        end: start + value.length,
        entity: spec.entity,
        score: spec.score,
        text: value,
        recognizer: spec.recognizer,
      });
    }
  }

  return results;
}

export function runBannedWordDetector(text: string, bannedWords: string[]): RawDetection[] {
  const results: RawDetection[] = [];
  const lower = text.toLowerCase();

  for (const rawWord of bannedWords) {
    const word = rawWord.trim();
    if (!word) continue;
    const needle = word.toLowerCase();
    let offset = 0;
    let count = 0;
    while (offset <= lower.length - needle.length) {
      const idx = lower.indexOf(needle, offset);
      if (idx === -1) break;
      if (++count > MAX_MATCHES_PER_PATTERN) break;
      results.push({
        start: idx,
        end: idx + word.length,
        entity: 'SUBSTRING',
        score: 1.0,
        text: text.slice(idx, idx + word.length),
        recognizer: 'local_banned_word',
        word,
      });
      offset = idx + Math.max(1, needle.length);
    }
  }

  return results;
}

export function runCustomRegexDetector(text: string, patterns: string[]): RawDetection[] {
  const results: RawDetection[] = [];

  for (const rawPattern of patterns) {
    const pattern = rawPattern.trim();
    if (!pattern || pattern.length > MAX_REGEX_PATTERN_LENGTH) continue;
    let regex: RegExp;
    try {
      regex = new RegExp(pattern, 'g');
    } catch {
      continue;
    }

    let count = 0;
    let match: RegExpExecArray | null;
    while ((match = regex.exec(text)) !== null) {
      if (++count > MAX_MATCHES_PER_PATTERN) break;
      const value = match[0];
      if (!value) {
        regex.lastIndex += 1;
        continue;
      }
      results.push({
        start: match.index,
        end: match.index + value.length,
        entity: 'REGEX',
        score: 0.95,
        text: value,
        recognizer: 'local_custom_regex',
        pattern,
      });
    }
  }

  return results;
}
