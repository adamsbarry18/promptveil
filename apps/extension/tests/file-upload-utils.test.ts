import { afterEach, describe, expect, it, vi } from 'vitest';
import { FileUploadHandler } from '@/content/file-upload-handler';
import type { ProviderMatcher } from '@/content/provider-matcher';
import type { ContentUIManager } from '@/content/ui-manager';
import { base64ToUint8Array, bytesToBase64 } from '@/utils/base64';

describe('base64 binary helpers', () => {
  it('round-trips empty buffers', () => {
    expect(bytesToBase64(new Uint8Array(0))).toBe('');
    expect(base64ToUint8Array('')).toEqual(new Uint8Array(0));
  });

  it('round-trips small PDF headers', () => {
    const sample = new TextEncoder().encode('%PDF-1.4\n%PrivaPrompt Test');
    const encoded = bytesToBase64(sample);
    expect(base64ToUint8Array(encoded)).toEqual(sample);
  });

  it('round-trips binary payloads larger than 32 KB without stack overflow', () => {
    const size = 65_537;
    const large = new Uint8Array(size);
    for (let i = 0; i < size; i += 1) {
      large[i] = i % 256;
    }
    const encoded = bytesToBase64(large);
    const decoded = base64ToUint8Array(encoded);
    expect(decoded.byteLength).toBe(size);
    expect(decoded).toEqual(large);
  });
});

describe('FileUploadHandler input interception', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('intercepts file inputs regardless of accept attribute and sends fileBase64', async () => {
    const sendMessage = vi.fn(async () => ({
      result: {
        action: 'allow',
        violated_policies: [],
        scan_detections: [],
        matches: [],
        overall_risk_score: 0,
        engine_mode: 'presidio',
      },
      engineUsed: 'presidio',
    }));

    vi.stubGlobal('browser', { runtime: { sendMessage } });
    vi.stubGlobal('window', {
      location: { hostname: 'chatgpt.com' },
      addEventListener: vi.fn(),
    });

    const changeListeners: Array<(event: Event) => void> = [];
    vi.stubGlobal('document', {
      addEventListener: vi.fn((type: string, fn: (event: Event) => void) => {
        if (type === 'change') changeListeners.push(fn);
      }),
      querySelector: vi.fn(() => null),
    });

    class FakeHTMLInputElement {
      type = 'file';
      accept = 'application/pdf';
      files: File[] = [];
      value = 'doc.pdf';
      dispatchEvent = vi.fn();
    }
    vi.stubGlobal('HTMLInputElement', FakeHTMLInputElement);
    vi.stubGlobal(
      'DataTransfer',
      class {
        items = {
          list: [] as File[],
          add(file: File) {
            this.list.push(file);
          },
        };
        get files() {
          return this.items.list;
        }
      },
    );

    const matcher = {
      currentProvider: { id: 'chatgpt', name: 'ChatGPT' },
      hasFileProtection: () => true,
      getFileUploadSelectors: () => ['input[type="file"]:not([accept])'],
    } as unknown as ProviderMatcher;

    const ui = {
      updateProgress: vi.fn(async () => undefined),
      hideProgress: vi.fn(),
      showPolicyModal: vi.fn(async () => 'block' as const),
    } as unknown as ContentUIManager;

    const handler = new FileUploadHandler(matcher, ui);
    handler.setup(new AbortController().signal);

    const input = new FakeHTMLInputElement();
    const pdfBytes = new TextEncoder().encode('%PDF-1.4\nclient@acme.fr');
    input.files = [new File([pdfBytes], 'sample.pdf', { type: 'application/pdf' })];

    const event = {
      target: input,
      composedPath: () => [input],
      stopImmediatePropagation: vi.fn(),
      stopPropagation: vi.fn(),
      preventDefault: vi.fn(),
    } as unknown as Event;

    changeListeners[0]!(event);
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(event.preventDefault).toHaveBeenCalledTimes(1);
    expect(sendMessage).toHaveBeenCalledTimes(1);
    const firstCall = sendMessage.mock.calls[0] as unknown as [
      { action: string; payload: { fileName: string; fileBase64?: string; fileBytes?: number[] } },
    ];
    expect(firstCall[0].action).toBe('analyzeFile');
    expect(firstCall[0].payload.fileName).toBe('sample.pdf');
    expect(firstCall[0].payload.fileBase64).toBe(bytesToBase64(pdfBytes));
    expect(firstCall[0].payload.fileBytes).toBeUndefined();
  });
});
