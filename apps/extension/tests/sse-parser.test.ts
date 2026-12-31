import { describe, expect, it } from 'vitest';
import { SSELineParser } from '@/background/sse-parser';

describe('SSELineParser', () => {
  it('parses event + data frames and ignores keepalive comments', () => {
    const parser = new SSELineParser();
    expect(parser.feedLine(': ping')).toBeNull();
    expect(parser.feedLine('event: progress')).toBeNull();
    expect(parser.feedLine('data: {"current":42}')).toBeNull();
    expect(parser.feedLine('')).toEqual({
      event: 'progress',
      data: '{"current":42}',
    });
  });

  it('flushes trailing frame without blank line', () => {
    const parser = new SSELineParser();
    parser.feedLine('event: done');
    parser.feedLine('data: {"message":"ok"}');
    expect(parser.flush()).toEqual({
      event: 'done',
      data: '{"message":"ok"}',
    });
  });
});
