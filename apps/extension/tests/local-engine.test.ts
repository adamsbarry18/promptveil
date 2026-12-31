import { describe, expect, it } from 'vitest';
import presets from '@/data/policy-presets.json';
import { analyzePromptLocally } from '@/local-engine/engine';
import { isValidFrenchNir, isValidIban, isValidLuhn } from '@/local-engine/validators';
import type { PolicyRule } from '@/types/policy';

const rules = (presets as PolicyRule[]).map((p) => ({ ...p, enabled: true }));

describe('local-engine validators', () => {
  it('validates credit cards via Luhn', () => {
    expect(isValidLuhn('4532015112830366')).toBe(true);
    expect(isValidLuhn('4532015112830367')).toBe(false);
  });

  it('validates IBAN via ISO-7064 mod-97', () => {
    expect(isValidIban('FR14 2004 1010 0505 0001 3M02 606')).toBe(true);
    expect(isValidIban('FR76 3000 6000 0112 3456 7890 189')).toBe(true);
    expect(isValidIban('FR14 2004 1010 0505 0001 3M02 607')).toBe(false);
  });

  it('validates French NIR checksum', () => {
    expect(isValidFrenchNir('185017512345609')).toBe(true);
    expect(isValidFrenchNir('185017512345699')).toBe(false);
  });
});

describe('analyzePromptLocally - FR/EN detection matrix', () => {
  const positives: Array<[string, string, string, string, 'block' | 'sanitize' | 'alert']> = [
    [
      'email',
      'Contactez moi sur jean.dupont@entreprise.fr pour le devis.',
      'EMAIL_ADDRESS',
      'jean.dupont@entreprise.fr',
      'sanitize',
    ],
    ['phone_fr', 'Appelle-moi au 06 12 34 56 78 demain.', 'PHONE_NUMBER', '06 12 34 56 78', 'sanitize'],
    [
      'phone_intl',
      'Call our desk at +33 1 42 86 82 00 anytime.',
      'PHONE_NUMBER',
      '+33 1 42 86 82 00',
      'sanitize',
    ],
    [
      'phone_fr_intl_leading_zero',
      'Téléphone : +330605999257',
      'PHONE_NUMBER',
      '+330605999257',
      'sanitize',
    ],
    [
      'phone_fr_intl_paren_zero',
      'Téléphone : +33 (0)6 05 99 92 57',
      'PHONE_NUMBER',
      '+33 (0)6 05 99 92 57',
      'sanitize',
    ],
    [
      'iban_fr',
      'Voici mon IBAN: FR76 3000 6000 0112 3456 7890 189 merci.',
      'IBAN_CODE',
      'FR76 3000 6000 0112 3456 7890 189',
      'block',
    ],
    [
      'credit_card',
      'Ma carte Visa est 4532 0151 1283 0366 expire 12/28.',
      'CREDIT_CARD',
      '4532 0151 1283 0366',
      'block',
    ],
    ['fr_nir', 'Numéro de sécu: 1 85 01 75 123 456 09', 'FR_NIR', '1 85 01 75 123 456 09', 'block'],
    ['fr_passport', 'Mon passeport français est 12AB34567.', 'FR_PASSPORT', '12AB34567', 'block'],
    ['aws_key', 'AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE', 'SECRET', 'AKIAIOSFODNN7EXAMPLE', 'block'],
    [
      'openai_key',
      'Ma clé OpenAI est sk-proj-abc1234567890XYZabcdef123456',
      'SECRET',
      'sk-proj-abc1234567890XYZabcdef123456',
      'block',
    ],
    [
      'github_token',
      'Token GitHub: ghp_1234567890abcdefghijklmnopqrstuvwxyz',
      'SECRET',
      'ghp_1234567890abcdefghijklmnopqrstuvwxyz',
      'block',
    ],
    [
      'gitlab_token',
      'GitLab: glpat-1234567890abcdef123456',
      'SECRET',
      'glpat-1234567890abcdef123456',
      'block',
    ],
    [
      'slack_token',
      'Slack bot: xoxb-1234567890-abcdef-secret',
      'SECRET',
      'xoxb-1234567890-abcdef-secret',
      'block',
    ],
    [
      'password_kv',
      'Mon mot de passe: password="Sup3rS3cret!2026"',
      'SECRET',
      'Sup3rS3cret!2026',
      'block',
    ],
    ['ip_v4', 'Le serveur interne tourne sur 192.168.1.42.', 'IP_ADDRESS', '192.168.1.42', 'sanitize'],
    [
      'private_url',
      'Admin panel: https://admin:s3cr3t@intranet.local/panel',
      'URL',
      'intranet.local',
      'alert',
    ],
    ['account_num', 'Compte client: ACC-987654321', 'ACCOUNT_NUMBER', 'ACC-987654321', 'sanitize'],
    ['dob_fr', 'Date de naissance: 14/07/1990', 'DATE_TIME', '14/07/1990', 'alert'],
    [
      'person_fr',
      "Je m'appelle Jean Dupont et je travaille à Lyon.",
      'PERSON',
      'Jean Dupont',
      'sanitize',
    ],
    [
      'location_fr',
      "J'habite au 14 Rue de la Paix, Paris.",
      'LOCATION',
      '14 Rue de la Paix',
      'sanitize',
    ],
  ];

  for (const [id, prompt, entity, secret, action] of positives) {
    it(`detects ${id} (${entity})`, () => {
      const res = analyzePromptLocally(prompt, rules);
      expect(res.scan_detections.map((d) => d.entity)).toContain(entity);
      expect(res.action).toBe(action);
      if (action === 'sanitize' || action === 'block') {
        expect(res.sanitized_prompt).not.toContain(secret);
      }
    });
  }

  it('keeps placeholder numbering consistent across repeated emails', () => {
    const res = analyzePromptLocally('Email alice@example.com twice: alice@example.com', rules);
    expect(res.sanitized_prompt).toBe('Email <EMAIL_ADDRESS_1> twice: <EMAIL_ADDRESS_1>');
  });

  const negatives: Array<[string, string]> = [
    ['clean_fr', "Peux-tu m'expliquer la différence entre HTTP/2 et HTTP/3 ?"],
    ['clean_en', 'Write a Python function to reverse a linked list in O(n) time.'],
    ['version_nums', 'Release v1.2.3 deployed with 4096 tokens on port 8000.'],
    ['invalid_luhn', 'Test invalid card 4532 0151 1283 0367 should not trigger.'],
    ['invalid_iban', 'Bad IBAN FR76 3000 6000 0112 3456 7890 180 should not trigger.'],
    ['invalid_nir', 'Bad NIR 1 85 01 75 123 456 99 should not trigger.'],
  ];

  for (const [id, prompt] of negatives) {
    it(`avoids false positive on ${id}`, () => {
      const res = analyzePromptLocally(prompt, rules);
      expect(res.action).toBe('allow');
      expect(res.scan_detections).toEqual([]);
    });
  }

  it('supports custom banned words and regex patterns', () => {
    const custom: PolicyRule[] = [
      {
        id: 'c1',
        name: 'Internal Codes',
        description: '',
        dataCategory: 'business_information',
        severity: 'high',
        action: 'sanitize',
        enabled: true,
        entities: [],
        bannedWords: ['ProjectOrion'],
        regexPatterns: ['TCK-\\d{4}'],
      },
    ];
    const res = analyzePromptLocally('Check ProjectOrion for ticket TCK-9042.', custom);
    expect(res.action).toBe('sanitize');
    expect(res.sanitized_prompt).toBe('Check <SUBSTRING_1> for ticket <REGEX_1>.');
  });

  it('detects French street addresses with comma after street number', () => {
    const res = analyzePromptLocally("Adresse : 11, rue de l'académie\n67000 STRASBOURG", rules);
    expect(res.scan_detections.some((d) => d.entity === 'LOCATION')).toBe(true);
    expect(res.sanitized_prompt).not.toContain("11, rue de l'académie");
  });
});
