/**
 * Path-based prompt extractor & replacer supporting:
 * - ChatGPT: `messages[-1].content.parts`
 * - Claude: `prompt`
 * - Mistral Le Chat: `0.json.content[0].text` (object key `"0"` OR array index `0`) and `messageInput[0].text`
 * - Gemini: `[1].@json[0][0]` (parses stringified nested JSON at `@json` and re-stringifies on replace)
 * - Grok: `message`
 * - Perplexity: `query_str`
 * - DeepSeek: `prompt`
 */

interface PathToken {
  key?: string;
  index?: number;
  parseJson?: boolean;
}

export function parsePath(path: string): PathToken[] {
  const tokens: PathToken[] = [];
  const regex = /([^.[\]]+)|\[(-?\d+)\]/g;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(path)) !== null) {
    if (match[1] !== undefined) {
      if (match[1] === '@json') {
        tokens.push({ parseJson: true });
      } else if (/^-?\d+$/.test(match[1])) {
        tokens.push({ key: match[1], index: Number.parseInt(match[1], 10) });
      } else {
        tokens.push({ key: match[1] });
      }
    } else if (match[2] !== undefined) {
      tokens.push({ index: Number.parseInt(match[2], 10) });
    }
  }
  return tokens;
}

function resolveIndex(arr: unknown[], index: number): number {
  return index < 0 ? arr.length + index : index;
}

function readAt(root: unknown, tokens: PathToken[]): { value: unknown; found: boolean } {
  let current: unknown = root;
  for (const token of tokens) {
    if (current === null || current === undefined) return { value: undefined, found: false };
    if (token.parseJson) {
      if (typeof current !== 'string') return { value: undefined, found: false };
      try {
        current = JSON.parse(current);
      } catch {
        return { value: undefined, found: false };
      }
      continue;
    }
    if (Array.isArray(current)) {
      if (token.index === undefined) return { value: undefined, found: false };
      const idx = resolveIndex(current, token.index);
      if (idx < 0 || idx >= current.length) return { value: undefined, found: false };
      current = current[idx];
    } else if (typeof current === 'object' && token.key !== undefined) {
      const rec = current as Record<string, unknown>;
      if (!(token.key in rec)) return { value: undefined, found: false };
      current = rec[token.key];
    } else {
      return { value: undefined, found: false };
    }
  }
  return { value: current, found: true };
}

export function extractPromptByPath(payload: unknown, promptPath: string): string | null {
  const tokens = parsePath(promptPath);
  const { value, found } = readAt(payload, tokens);
  if (!found || value === null || value === undefined) return null;

  if (typeof value === 'string') return value;
  if (Array.isArray(value)) {
    const texts = value.filter((item): item is string => typeof item === 'string');
    return texts.length > 0 ? texts.join('\n') : null;
  }
  return null;
}

export function replacePromptByPath(payload: unknown, promptPath: string, nextPrompt: string): boolean {
  const tokens = parsePath(promptPath);
  return replaceByTokens(payload, tokens, nextPrompt);
}

function replaceByTokens(payload: unknown, tokens: PathToken[], nextPrompt: string): boolean {
  if (tokens.length === 0) return false;
  const jsonIdx = tokens.findIndex((token) => token.parseJson);
  if (jsonIdx !== -1) {
    const prefix = tokens.slice(0, jsonIdx);
    const suffix = tokens.slice(jsonIdx + 1);
    const { value, found } = readAt(payload, prefix);
    if (!found || typeof value !== 'string') return false;
    let inner: unknown;
    try {
      inner = JSON.parse(value);
    } catch {
      return false;
    }
    if (!replaceByTokens(inner, suffix, nextPrompt)) return false;
    return replaceByTokens(payload, prefix, JSON.stringify(inner));
  }

  const parentTokens = tokens.slice(0, -1);
  const leaf = tokens[tokens.length - 1];
  if (!leaf) return false;

  const { value: parent, found } = readAt(payload, parentTokens);
  if (!found || parent === null || typeof parent !== 'object') return false;

  if (Array.isArray(parent)) {
    if (leaf.index === undefined) return false;
    const idx = resolveIndex(parent, leaf.index);
    if (idx < 0 || idx >= parent.length) return false;
    const current = parent[idx];
    if (typeof current === 'string') {
      parent[idx] = nextPrompt;
      return true;
    }
    if (Array.isArray(current)) {
      return replaceStringInArray(current, nextPrompt);
    }
    return false;
  }

  if (leaf.key !== undefined) {
    const rec = parent as Record<string, unknown>;
    const current = rec[leaf.key];
    if (typeof current === 'string') {
      rec[leaf.key] = nextPrompt;
      return true;
    }
    if (Array.isArray(current)) {
      return replaceStringInArray(current, nextPrompt);
    }
  }
  return false;
}

function replaceStringInArray(arr: unknown[], nextPrompt: string): boolean {
  const firstStringIdx = arr.findIndex((item) => typeof item === 'string');
  if (firstStringIdx === -1) return false;
  let replaced = false;
  for (let i = 0; i < arr.length; i += 1) {
    if (typeof arr[i] === 'string') {
      if (!replaced) {
        arr[i] = nextPrompt;
        replaced = true;
      } else {
        arr[i] = '';
      }
    }
  }
  return true;
}
