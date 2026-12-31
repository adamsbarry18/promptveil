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

  it('handles Gemini f.req nested @json path preserving outer and inner metadata', () => {
    const inner = [['email: alice@acme.fr', 0, null, ['attachment-1']], ['fr'], ['c_1', 'r_1', 'rc_1']];
    const outer: unknown[] = [null, JSON.stringify(inner)];
    expect(extractPromptByPath(outer, '[1].@json[0][0]')).toBe('email: alice@acme.fr');
    expect(replacePromptByPath(outer, '[1].@json[0][0]', 'email: <EMAIL_ADDRESS_1>')).toBe(true);
    expect(outer[0]).toBeNull();
    const updatedInner = JSON.parse(outer[1] as string) as unknown[];
    expect(updatedInner).toEqual([
      ['email: <EMAIL_ADDRESS_1>', 0, null, ['attachment-1']],
      ['fr'],
      ['c_1', 'r_1', 'rc_1'],
    ]);
  });

  it('handles Grok message path preserving model and attachments', () => {
    const payload = {
      modelName: 'grok-3',
      message: 'Mon IBAN FR7630006000011234567890189',
      fileAttachments: ['f1'],
    };
    expect(extractPromptByPath(payload, 'message')).toBe('Mon IBAN FR7630006000011234567890189');
    expect(replacePromptByPath(payload, 'message', 'Mon IBAN <IBAN_CODE_1>')).toBe(true);
    expect(payload).toEqual({
      modelName: 'grok-3',
      message: 'Mon IBAN <IBAN_CODE_1>',
      fileAttachments: ['f1'],
    });
  });

  it('handles Perplexity query_str path preserving params', () => {
    const payload = {
      query_str: 'Email alice@acme.fr',
      params: { mode: 'concise', attachments: [] },
    };
    expect(extractPromptByPath(payload, 'query_str')).toBe('Email alice@acme.fr');
    expect(replacePromptByPath(payload, 'query_str', 'Email <EMAIL_ADDRESS_1>')).toBe(true);
    expect(payload).toEqual({
      query_str: 'Email <EMAIL_ADDRESS_1>',
      params: { mode: 'concise', attachments: [] },
    });
  });

  it('handles DeepSeek prompt path preserving session metadata and ref_file_ids', () => {
    const payload = {
      chat_session_id: 's1',
      prompt: 'Email alice@acme.fr',
      ref_file_ids: ['f1'],
      thinking_enabled: true,
    };
    expect(extractPromptByPath(payload, 'prompt')).toBe('Email alice@acme.fr');
    expect(replacePromptByPath(payload, 'prompt', 'Email <EMAIL_ADDRESS_1>')).toBe(true);
    expect(payload).toEqual({
      chat_session_id: 's1',
      prompt: 'Email <EMAIL_ADDRESS_1>',
      ref_file_ids: ['f1'],
      thinking_enabled: true,
    });
  });
});
