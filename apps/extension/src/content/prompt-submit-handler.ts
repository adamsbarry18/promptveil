import type { ModalResolution, ShieldAnalysisResponse } from '@/types/shield';
import type { AnalysisMessageResponse } from '@/types/storage';
import { isExtensionContextInvalidatedError, sendRuntimeMessage } from '@/utils/messaging';
import type { ProviderMatcher } from './provider-matcher';
import type { ContentUIManager } from './ui-manager';

const SHADOW_HOST_ID = 'privaprompt-shadow-host';
const STOP_BUTTON_RE = /\b(stop|arr[êe]ter|cancel|annuler|pause)\b/i;
const SEND_LABEL_RE = /\b(send|envoyer|submit|soumettre|ask|demander)\b/i;
const SEND_TESTID_RE = /send|submit/i;

function isInsideShadowHost(node: EventTarget | null): boolean {
  if (!node || typeof Element === 'undefined') return false;
  if (!(node instanceof Element)) return false;
  return node.id === SHADOW_HOST_ID || Boolean(node.closest(`#${SHADOW_HOST_ID}`));
}

function isComposerElement(el: Element | null): el is HTMLElement {
  if (!el || isInsideShadowHost(el)) return false;
  if (typeof HTMLTextAreaElement !== 'undefined' && el instanceof HTMLTextAreaElement) {
    return !el.readOnly && !el.disabled;
  }
  if (el instanceof HTMLElement && el.isContentEditable) {
    return true;
  }
  return el.getAttribute?.('contenteditable') === 'true';
}

function findEnclosingComposer(target: EventTarget | null): HTMLElement | null {
  if (!target || typeof Element === 'undefined' || !(target instanceof Element)) return null;
  if (isInsideShadowHost(target)) return null;
  if (isComposerElement(target)) {
    return target.getAttribute('aria-expanded') === 'true' ? null : target;
  }
  const closest = target.closest('textarea, [contenteditable="true"]');
  if (closest && isComposerElement(closest)) {
    return closest.getAttribute('aria-expanded') === 'true' ? null : closest;
  }
  return null;
}

export function getComposerText(el: HTMLElement): string {
  const raw =
    typeof HTMLTextAreaElement !== 'undefined' && el instanceof HTMLTextAreaElement
      ? el.value
      : (el.innerText ?? el.textContent ?? '');
  return raw.replace(/\u200B/g, '').trim();
}

export function setComposerText(el: HTMLElement, nextText: string): void {
  el.focus?.();

  if (typeof HTMLTextAreaElement !== 'undefined' && el instanceof HTMLTextAreaElement) {
    const descriptor = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');
    if (descriptor?.set) {
      descriptor.set.call(el, nextText);
    } else {
      el.value = nextText;
    }
    dispatchInputEvents(el, nextText);
    return;
  }

  let execSucceeded = false;
  if (typeof window !== 'undefined' && typeof document.execCommand === 'function') {
    try {
      const range = document.createRange();
      range.selectNodeContents(el);
      const selection = window.getSelection();
      if (selection) {
        selection.removeAllRanges();
        selection.addRange(range);
      }
      execSucceeded = document.execCommand('insertText', false, nextText);
    } catch {
      execSucceeded = false;
    }
  }

  if (!execSucceeded || getComposerText(el) !== nextText.trim()) {
    el.textContent = nextText;
    dispatchInputEvents(el, nextText);
  }
}

function dispatchInputEvents(el: HTMLElement, data: string): void {
  if (typeof InputEvent !== 'undefined') {
    el.dispatchEvent(
      new InputEvent('input', {
        bubbles: true,
        cancelable: true,
        inputType: 'insertReplacementText',
        data,
      }),
    );
  } else {
    el.dispatchEvent(new Event('input', { bubbles: true, cancelable: true }));
  }
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

function isButtonDisabled(btn: HTMLElement): boolean {
  if (typeof HTMLButtonElement !== 'undefined' && btn instanceof HTMLButtonElement && btn.disabled) {
    return true;
  }
  return btn.getAttribute('aria-disabled') === 'true';
}

export function isSendButtonElement(btn: HTMLElement): boolean {
  if (isInsideShadowHost(btn)) return false;

  const ariaLabel = btn.getAttribute('aria-label') || '';
  const title = btn.getAttribute('title') || '';
  const testId = btn.getAttribute('data-testid') || '';
  const matTooltip = btn.getAttribute('mattooltip') || '';
  const combinedLabels = `${ariaLabel} ${title} ${testId} ${matTooltip}`;

  if (STOP_BUTTON_RE.test(combinedLabels)) return false;

  if (SEND_TESTID_RE.test(testId)) return true;
  if (SEND_LABEL_RE.test(ariaLabel) || SEND_LABEL_RE.test(title) || SEND_LABEL_RE.test(matTooltip)) {
    return true;
  }
  if (btn.classList?.contains('send-button')) return true;
  if (btn.querySelector?.('[data-mat-icon-name="send"], [fonticon="send"]')) return true;

  if (typeof HTMLButtonElement !== 'undefined' && btn instanceof HTMLButtonElement && btn.type === 'submit') {
    const form = btn.closest('form');
    if (form?.querySelector('textarea, [contenteditable="true"]')) return true;
  }

  return false;
}

function resolveButtonFromPath(path: EventTarget[]): HTMLElement | null {
  for (const node of path) {
    if (typeof Element === 'undefined' || !(node instanceof Element)) continue;
    if (isInsideShadowHost(node)) return null;
    if (node.tagName === 'BUTTON' || node.getAttribute('role') === 'button') {
      return node as HTMLElement;
    }
  }
  return null;
}

function isElementVisible(el: HTMLElement): boolean {
  const rect = el.getBoundingClientRect?.();
  if (!rect) return true;
  return rect.width > 0 || rect.height > 0;
}

export class PromptSubmitHandler {
  private readonly replayAllowed = new WeakSet<HTMLElement>();
  private lastFocusedComposer: HTMLElement | null = null;
  private isAnalyzing = false;
  private isSetup = false;

  constructor(
    private readonly matcher: ProviderMatcher,
    private readonly ui: ContentUIManager,
    private readonly approvePromptOnce: (prompt: string) => void,
  ) {}

  setup(signal: AbortSignal): void {
    if (this.isSetup) return;
    this.isSetup = true;

    document.addEventListener('focusin', (e) => this.onFocusIn(e), { capture: true, signal });
    document.addEventListener('keydown', (e) => void this.onKeydown(e), { capture: true, signal });
    document.addEventListener('click', (e) => void this.onClick(e), { capture: true, signal });
  }

  private onFocusIn(event: FocusEvent): void {
    const composer = findEnclosingComposer(event.target);
    if (composer) {
      this.lastFocusedComposer = composer;
    }
  }

  private async onKeydown(event: KeyboardEvent): Promise<void> {
    if (!this.matcher.hasPromptProtection()) return;
    if (!event.isTrusted) return;
    if (event.key !== 'Enter') return;
    if (event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
    if (event.isComposing || event.keyCode === 229) return;

    const path = typeof event.composedPath === 'function' ? event.composedPath() : [];
    const target = path[0] ?? event.target;
    const composer = findEnclosingComposer(target);
    if (!composer) return;

    const prompt = getComposerText(composer);
    if (!prompt) return;

    event.preventDefault();
    event.stopImmediatePropagation();
    event.stopPropagation();

    if (this.isAnalyzing) return;
    await this.handleSubmit(composer, null, prompt);
  }

  private async onClick(event: MouseEvent): Promise<void> {
    if (!this.matcher.hasPromptProtection()) return;
    if (!event.isTrusted) return;

    const path = typeof event.composedPath === 'function' ? event.composedPath() : [];
    const btn = resolveButtonFromPath(path.length > 0 ? path : event.target ? [event.target] : []);
    if (!btn) return;

    if (this.replayAllowed.has(btn)) {
      this.replayAllowed.delete(btn);
      return;
    }

    if (isButtonDisabled(btn) || !isSendButtonElement(btn)) return;

    const composer = this.findComposerForButton(btn);
    if (!composer) return;

    const prompt = getComposerText(composer);
    if (!prompt) return;

    event.preventDefault();
    event.stopImmediatePropagation();
    event.stopPropagation();

    if (this.isAnalyzing) return;
    await this.handleSubmit(composer, btn, prompt);
  }

  private findComposerForButton(btn: HTMLElement): HTMLElement | null {
    const form = btn.closest('form');
    if (form) {
      const fromForm = this.findNonEmptyComposerIn(form);
      if (fromForm) return fromForm;
    }

    let current: Element | null = btn.parentElement;
    for (let depth = 0; depth < 6 && current; depth += 1) {
      const found = this.findNonEmptyComposerIn(current);
      if (found) return found;
      current = current.parentElement;
    }

    if (
      this.lastFocusedComposer &&
      this.lastFocusedComposer.isConnected &&
      getComposerText(this.lastFocusedComposer)
    ) {
      return this.lastFocusedComposer;
    }

    return null;
  }

  private findNonEmptyComposerIn(root: Element): HTMLElement | null {
    const candidates = root.querySelectorAll('textarea, [contenteditable="true"]');
    for (const candidate of candidates) {
      if (isComposerElement(candidate) && isElementVisible(candidate) && getComposerText(candidate)) {
        return candidate;
      }
    }
    return null;
  }

  private findSendButtonForComposer(composer: HTMLElement): HTMLElement | null {
    const form = composer.closest('form');
    if (form) {
      const fromForm = this.findSendButtonIn(form);
      if (fromForm) return fromForm;
    }

    let current: Element | null = composer.parentElement;
    for (let depth = 0; depth < 6 && current; depth += 1) {
      const found = this.findSendButtonIn(current);
      if (found) return found;
      current = current.parentElement;
    }

    return null;
  }

  private findSendButtonIn(root: Element): HTMLElement | null {
    const buttons = root.querySelectorAll('button, [role="button"]');
    for (const node of buttons) {
      if (!(node instanceof HTMLElement)) continue;
      if (!isButtonDisabled(node) && isSendButtonElement(node)) {
        return node;
      }
    }
    return null;
  }

  private async handleSubmit(
    composer: HTMLElement,
    clickedBtn: HTMLElement | null,
    prompt: string,
  ): Promise<void> {
    this.isAnalyzing = true;
    try {
      const provider = this.matcher.currentProvider;
      const providerName = provider?.name || window.location.hostname;
      const sessionId = `pv-dom-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

      let result: ShieldAnalysisResponse;
      try {
        const response = await sendRuntimeMessage<AnalysisMessageResponse & { error?: string }>({
          action: 'analyzePrompt',
          payload: {
            prompt,
            providerId: provider?.id,
            providerName,
            requestHost: window.location.hostname,
            requestUrl: window.location.href,
            sessionId,
          },
        });
        if (!response?.result) {
          throw new Error(response?.error || 'Missing analysis result');
        }
        result = response.result;
      } catch (error) {
        if (isExtensionContextInvalidatedError(error)) return;
        this.approvePromptOnce(prompt);
        this.replaySubmit(composer, clickedBtn);
        return;
      }

      if (result.action === 'allow') {
        this.approvePromptOnce(prompt);
        this.replaySubmit(composer, clickedBtn);
        return;
      }

      const resolution: ModalResolution = await this.ui.showPolicyModal({
        result,
        sourceType: 'prompt',
        providerName,
      });

      if (resolution === 'proceed_sanitized') {
        if (typeof result.sanitized_prompt === 'string' && result.sanitized_prompt.trim().length > 0) {
          setComposerText(composer, result.sanitized_prompt);
          this.approvePromptOnce(result.sanitized_prompt);
          await new Promise<void>((resolve) => window.setTimeout(resolve, 30));
          this.replaySubmit(composer, clickedBtn);
        }
        return;
      }

      if (resolution === 'proceed_original' && result.action !== 'block') {
        this.approvePromptOnce(prompt);
        this.replaySubmit(composer, clickedBtn);
      }
      // 'block' or 'edit': leave prompt in composer without sending.
    } finally {
      this.isAnalyzing = false;
    }
  }

  private replaySubmit(composer: HTMLElement, clickedBtn: HTMLElement | null): void {
    const btn =
      clickedBtn && clickedBtn.isConnected && !isButtonDisabled(clickedBtn)
        ? clickedBtn
        : this.findSendButtonForComposer(composer);

    if (btn) {
      this.replayAllowed.add(btn);
      btn.click();
      return;
    }

    const form = composer.closest('form');
    if (form && typeof form.requestSubmit === 'function') {
      form.requestSubmit();
      return;
    }

    composer.focus?.();
    composer.dispatchEvent(
      new KeyboardEvent('keydown', {
        key: 'Enter',
        code: 'Enter',
        keyCode: 13,
        which: 13,
        bubbles: true,
        cancelable: true,
      }),
    );
  }
}
