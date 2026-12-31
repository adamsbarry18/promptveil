import { describe, expect, it } from 'vitest';
import { extractPromptByPath, replacePromptByPath } from '@/interceptor/prompt';

describe('interceptor prompt extraction and replacement', () => {
  it('handles ChatGPT messages[-1].content.parts preserving non-string parts', () => {
    const payload = {
      messages: [
        { content: { parts: ['older'] } },
        { content: { parts: [{ asset_pointer: 'img://1' }, 'secret prompt'] } },
      ],
    };
    expect(extractPromptByPath(payload, 'messages[-1].content.parts')).toBe('secret prompt');
    expect(replacePromptByPath(payload, 'messages[-1].content.parts', 'safe prompt')).toBe(true);
    expect(payload.messages[1]?.content.parts).toEqual([{ asset_pointer: 'img://1' }, 'safe prompt']);
  });

  it('handles Claude prompt path', () => {
    const payload = { prompt: 'my email is a@b.com' };
    expect(extractPromptByPath(payload, 'prompt')).toBe('my email is a@b.com');
    expect(replacePromptByPath(payload, 'prompt', 'my email is <EMAIL_ADDRESS_1>')).toBe(true);
    expect(payload.prompt).toBe('my email is <EMAIL_ADDRESS_1>');
  });

  it('handles Mistral Le Chat newChat path', () => {
    const payload = { 0: { json: { content: [{ text: 'bonjour alice' }] } } };
    expect(extractPromptByPath(payload, '0.json.content[0].text')).toBe('bonjour alice');
    expect(replacePromptByPath(payload, '0.json.content[0].text', 'bonjour <PERSON_1>')).toBe(true);
    expect(payload[0].json.content[0]?.text).toBe('bonjour <PERSON_1>');
  });
});
