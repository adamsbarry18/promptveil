import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  isSendButtonElement,
  PromptSubmitHandler,
} from '@/content/prompt-submit-handler';
import type { ProviderMatcher } from '@/content/provider-matcher';
import type { ContentUIManager } from '@/content/ui-manager';
import type { ShieldAnalysisResponse } from '@/types/shield';

class FakeElement {
  id = '';
  tagName = 'DIV';
  isConnected = true;
  parentElement: FakeElement | null = null;
  classList = {
    items: new Set<string>(),
    contains(name: string) {
      return this.items.has(name);
    },
  };
  attrs = new Map<string, string>();
  children: FakeElement[] = [];
  isContentEditable = false;
  innerText = '';
  textContent = '';
  disabled = false;
  readOnly = false;
  type = '';
  value = '';
  focused = false;
  clicked = 0;
  dispatched: Event[] = [];
  selectorMatches = new Set<string>();

  getAttribute(name: string): string | null {
    return this.attrs.get(name) ?? null;
  }
  setAttribute(name: string, value: string): void {
    this.attrs.set(name, value);
  }
  closest(selector: string): FakeElement | null {
    const start = () => this;
    let curr: FakeElement | null = start();
    while (curr) {
      if (selector === '#privaprompt-shadow-host' && curr.id === 'privaprompt-shadow-host') return curr;
      if (selector === 'form' && curr.tagName === 'FORM') return curr;
      if (selector.includes('contenteditable') && curr.isContentEditable) return curr;
      if (selector.includes('textarea') && curr.tagName === 'TEXTAREA') return curr;
      curr = curr.parentElement;
    }
    return null;
  }
  querySelector(selector: string): FakeElement | null {
    if (selector.includes('data-mat-icon-name') && this.selectorMatches.has('mat-send-icon')) {
      return this;
    }
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector: string): FakeElement[] {
    const out: FakeElement[] = [];
    const walk = (el: FakeElement) => {
      for (const child of el.children) {
        if (
          (selector.includes('textarea') && child.tagName === 'TEXTAREA') ||
          (selector.includes('contenteditable') && child.isContentEditable) ||
          (selector.includes('button') && (child.tagName === 'BUTTON' || child.getAttribute('role') === 'button'))
        ) {
          out.push(child);
        }
        walk(child);
      }
    };
    walk(this);
    return out;
  }
  getBoundingClientRect() {
    return { width: 100, height: 40 };
  }
  focus() {
    this.focused = true;
  }
  click() {
    this.clicked += 1;
  }
  dispatchEvent(evt: Event) {
    this.dispatched.push(evt);
    return true;
  }
}

class FakeHTMLElement extends FakeElement {}
class FakeHTMLTextAreaElement extends FakeHTMLElement {
  override tagName = 'TEXTAREA';
}
class FakeHTMLButtonElement extends FakeHTMLElement {
  override tagName = 'BUTTON';
}

function setupSubmitEnv() {
  const listeners = new Map<string, Array<(e: Event) => void>>();
  vi.stubGlobal('Element', FakeElement);
  vi.stubGlobal('HTMLElement', FakeHTMLElement);
  vi.stubGlobal('HTMLTextAreaElement', FakeHTMLTextAreaElement);
  vi.stubGlobal('HTMLButtonElement', FakeHTMLButtonElement);
  vi.stubGlobal('window', {
    location: { hostname: 'gemini.google.com', href: 'https://gemini.google.com/app' },
    setTimeout: globalThis.setTimeout.bind(globalThis),
    clearTimeout: globalThis.clearTimeout.bind(globalThis),
    getSelection: () => null,
  });
  vi.stubGlobal('document', {
    addEventListener: vi.fn((type: string, fn: (e: Event) => void) => {
      const list = listeners.get(type) ?? [];
      list.push(fn);
      listeners.set(type, list);
    }),
  });

  const dispatchDoc = (type: string, event: Event) => {
    for (const fn of listeners.get(type) ?? []) {
      fn(event);
    }
  };

  return { dispatchDoc };
}

function makeFormWithComposerAndButton(kind: 'textarea' | 'contenteditable') {
  const form = new FakeElement();
  form.tagName = 'FORM';

  const composer =
    kind === 'textarea' ? new FakeHTMLTextAreaElement() : new FakeHTMLElement();
  if (kind === 'contenteditable') {
    composer.isContentEditable = true;
    composer.setAttribute('contenteditable', 'true');
  }
  composer.parentElement = form;

  const sendBtn = new FakeHTMLButtonElement();
  sendBtn.setAttribute('aria-label', 'Envoyer');
  sendBtn.classList.items.add('send-button');
  sendBtn.parentElement = form;

  form.children = [composer, sendBtn];
  return { form, composer, sendBtn };
}

describe('PromptSubmitHandler', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('recognizes send buttons and rejects stop/cancel buttons', () => {
    setupSubmitEnv();

    const sendBtn = new FakeHTMLButtonElement();
    sendBtn.setAttribute('aria-label', 'Envoyer le message');
    expect(isSendButtonElement(sendBtn as unknown as HTMLElement)).toBe(true);

    const matSend = new FakeHTMLButtonElement();
    matSend.selectorMatches.add('mat-send-icon');
    expect(isSendButtonElement(matSend as unknown as HTMLElement)).toBe(true);

    const stopBtn = new FakeHTMLButtonElement();
    stopBtn.setAttribute('aria-label', 'Stop generating');
    stopBtn.classList.items.add('send-button');
    expect(isSendButtonElement(stopBtn as unknown as HTMLElement)).toBe(false);
  });

  it('blocks Enter submission on contenteditable (Gemini/Claude style) when user cancels', async () => {
    const { dispatchDoc } = setupSubmitEnv();
    const { composer, sendBtn } = makeFormWithComposerAndButton('contenteditable');
    composer.innerText = 'Mon IBAN FR7630006000011234567890189';

    const blockedResult: ShieldAnalysisResponse = {
      action: 'block',
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: 0.9,
      sanitized_prompt: 'Mon IBAN <IBAN_CODE_1>',
      engine_mode: 'local',
    };
    const sendMessage = vi.fn(async () => ({ result: blockedResult, engineUsed: 'local' }));
    vi.stubGlobal('browser', { runtime: { sendMessage } });

    const approve = vi.fn();
    const showPolicyModal = vi.fn(async () => 'edit' as const);
    const handler = new PromptSubmitHandler(
      { currentProvider: { id: 'gemini', name: 'Gemini' }, hasPromptProtection: () => true } as unknown as ProviderMatcher,
      { showPolicyModal } as unknown as ContentUIManager,
      approve,
    );
    handler.setup(new AbortController().signal);

    const keyEvent = {
      key: 'Enter',
      isTrusted: true,
      shiftKey: false,
      ctrlKey: false,
      altKey: false,
      metaKey: false,
      isComposing: false,
      keyCode: 13,
      target: composer,
      composedPath: () => [composer],
      preventDefault: vi.fn(),
      stopImmediatePropagation: vi.fn(),
      stopPropagation: vi.fn(),
    } as unknown as Event;

    dispatchDoc('keydown', keyEvent);
    await new Promise((r) => setTimeout(r, 20));

    expect(keyEvent.preventDefault).toHaveBeenCalledTimes(1);
    expect(sendMessage).toHaveBeenCalledTimes(1);
    expect(showPolicyModal).toHaveBeenCalledTimes(1);
    expect(approve).not.toHaveBeenCalled();
    expect(sendBtn.clicked).toBe(0);
    expect(composer.innerText).toBe('Mon IBAN FR7630006000011234567890189');
  });

  it('replaces textarea text and replays submit when user picks proceed_sanitized (Grok style)', async () => {
    const { dispatchDoc } = setupSubmitEnv();
    const { composer, sendBtn } = makeFormWithComposerAndButton('textarea');
    composer.value = 'Email: alice@acme.fr';

    const sanitizeResult: ShieldAnalysisResponse = {
      action: 'sanitize',
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: 0.7,
      sanitized_prompt: 'Email: <EMAIL_ADDRESS_1>',
      engine_mode: 'local',
    };
    const sendMessage = vi.fn(async () => ({ result: sanitizeResult, engineUsed: 'local' }));
    vi.stubGlobal('browser', { runtime: { sendMessage } });

    const approve = vi.fn();
    const showPolicyModal = vi.fn(async () => 'proceed_sanitized' as const);
    const handler = new PromptSubmitHandler(
      { currentProvider: { id: 'grok', name: 'Grok' }, hasPromptProtection: () => true } as unknown as ProviderMatcher,
      { showPolicyModal } as unknown as ContentUIManager,
      approve,
    );
    handler.setup(new AbortController().signal);

    const keyEvent = {
      key: 'Enter',
      isTrusted: true,
      shiftKey: false,
      ctrlKey: false,
      altKey: false,
      metaKey: false,
      isComposing: false,
      keyCode: 13,
      target: composer,
      composedPath: () => [composer],
      preventDefault: vi.fn(),
      stopImmediatePropagation: vi.fn(),
      stopPropagation: vi.fn(),
    } as unknown as Event;

    dispatchDoc('keydown', keyEvent);
    await new Promise((r) => setTimeout(r, 60));

    expect(composer.value).toBe('Email: <EMAIL_ADDRESS_1>');
    expect(approve).toHaveBeenCalledWith('Email: <EMAIL_ADDRESS_1>');
    expect(sendBtn.clicked).toBe(1);
  });

  it('intercepts Send button click and replays when prompt is allowed', async () => {
    const { dispatchDoc } = setupSubmitEnv();
    const { composer, sendBtn } = makeFormWithComposerAndButton('textarea');
    composer.value = 'Bonjour, explique HTTP/3';

    const allowResult: ShieldAnalysisResponse = {
      action: 'allow',
      violated_policies: [],
      scan_detections: [],
      matches: [],
      overall_risk_score: 0,
      sanitized_prompt: 'Bonjour, explique HTTP/3',
      engine_mode: 'local',
    };
    const sendMessage = vi.fn(async () => ({ result: allowResult, engineUsed: 'local' }));
    vi.stubGlobal('browser', { runtime: { sendMessage } });

    const approve = vi.fn();
    const handler = new PromptSubmitHandler(
      { currentProvider: { id: 'claude', name: 'Claude' }, hasPromptProtection: () => true } as unknown as ProviderMatcher,
      { showPolicyModal: vi.fn() } as unknown as ContentUIManager,
      approve,
    );
    handler.setup(new AbortController().signal);

    const clickEvent = {
      isTrusted: true,
      target: sendBtn,
      composedPath: () => [sendBtn],
      preventDefault: vi.fn(),
      stopImmediatePropagation: vi.fn(),
      stopPropagation: vi.fn(),
    } as unknown as Event;

    dispatchDoc('click', clickEvent);
    await new Promise((r) => setTimeout(r, 20));

    expect(clickEvent.preventDefault).toHaveBeenCalledTimes(1);
    expect(sendMessage).toHaveBeenCalledTimes(1);
    expect(approve).toHaveBeenCalledWith('Bonjour, explique HTTP/3');
    expect(sendBtn.clicked).toBe(1);
  });

  it('ignores Shift+Enter newline key presses', async () => {
    const { dispatchDoc } = setupSubmitEnv();
    const { composer } = makeFormWithComposerAndButton('textarea');
    composer.value = 'ligne 1';

    const sendMessage = vi.fn();
    vi.stubGlobal('browser', { runtime: { sendMessage } });

    const handler = new PromptSubmitHandler(
      { currentProvider: { id: 'grok', name: 'Grok' }, hasPromptProtection: () => true } as unknown as ProviderMatcher,
      { showPolicyModal: vi.fn() } as unknown as ContentUIManager,
      vi.fn(),
    );
    handler.setup(new AbortController().signal);

    const shiftEnter = {
      key: 'Enter',
      isTrusted: true,
      shiftKey: true,
      ctrlKey: false,
      altKey: false,
      metaKey: false,
      isComposing: false,
      keyCode: 13,
      target: composer,
      composedPath: () => [composer],
      preventDefault: vi.fn(),
      stopImmediatePropagation: vi.fn(),
      stopPropagation: vi.fn(),
    } as unknown as Event;

    dispatchDoc('keydown', shiftEnter);
    await new Promise((r) => setTimeout(r, 10));

    expect(shiftEnter.preventDefault).not.toHaveBeenCalled();
    expect(sendMessage).not.toHaveBeenCalled();
  });
});
