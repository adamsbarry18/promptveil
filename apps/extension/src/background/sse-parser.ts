export interface ParsedSSEMessage {
  event: string;
  data: string;
}

/**
 * Stateful SSE line parser supporting multi-line `data:` blocks and `: ping` keepalives.
 */
export class SSELineParser {
  private currentEvent = 'message';
  private dataLines: string[] = [];

  feedLine(rawLine: string): ParsedSSEMessage | null {
    const line = rawLine.replace(/\r$/, '');

    if (line === '') {
      if (this.dataLines.length === 0) {
        this.currentEvent = 'message';
        return null;
      }
      const message: ParsedSSEMessage = {
        event: this.currentEvent,
        data: this.dataLines.join('\n'),
      };
      this.currentEvent = 'message';
      this.dataLines = [];
      return message;
    }

    if (line.startsWith(':')) {
      return null;
    }

    const colonIndex = line.indexOf(':');
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex);
    let value = colonIndex === -1 ? '' : line.slice(colonIndex + 1);
    if (value.startsWith(' ')) value = value.slice(1);

    if (field === 'event') {
      this.currentEvent = value || 'message';
    } else if (field === 'data') {
      this.dataLines.push(value);
    }

    return null;
  }

  flush(): ParsedSSEMessage | null {
    if (this.dataLines.length === 0) return null;
    const message: ParsedSSEMessage = {
      event: this.currentEvent,
      data: this.dataLines.join('\n'),
    };
    this.currentEvent = 'message';
    this.dataLines = [];
    return message;
  }
}

export function parseSSEJson<T>(data: string): T {
  return JSON.parse(data) as T;
}
