import { INTERCEPTOR_NONCE_ATTR, INTERCEPTOR_SCRIPT_ID, MSG } from '@/interceptor/messages';
import type { ShieldAnalysisResponse, ModalResolution } from '@/types/shield';
import type { AIProvider } from '@/types/provider';
import type { AnalysisMessageResponse } from '@/types/storage';
import { isExtensionContextInvalidatedError, sendRuntimeMessage } from '@/utils/messaging';
import type { ContentUIManager } from './ui-manager';

function generateNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export class NetworkAnalyzer {
  private readonly nonce = generateNonce();
  private isActive = false;
  private listener: ((event: MessageEvent) => void) | null = null;

  constructor(
    private readonly getCurrentProvider: () => AIProvider | null,
    private readonly ui: ContentUIManager,
  ) {}

  setup(): void {
    this.isActive = true;
    document.documentElement?.setAttribute(INTERCEPTOR_NONCE_ATTR, this.nonce);

    this.listener = (event: MessageEvent) => {
      if (!this.isActive || event.source !== window) return;
      const data = event.data as Record<string, unknown> | null;
      if (!data) return;

      if (data.type === MSG.INTERCEPTOR_BOOT) {
        this.sendHandshake();
        return;
      }

      if (data.__pvNonce !== this.nonce) return;

      if (data.type === MSG.REQUEST_CONFIGS) {
        this.pushProviderConfigs();
        return;
      }

      if (data.type === MSG.ANALYZE_REQUEST && typeof data.requestId === 'string') {
        void this.handleAnalyzeRequest(
          data.requestId,
          data.request as {
            url: string;
            method: string;
            prompt: string;
            providerId?: string;
            providerName?: string;
          },
        );
      }
    };
    window.addEventListener('message', this.listener);
    this.sendHandshake();
  }

  injectInterceptor(): void {
    if (!browser.runtime?.getURL) return;
    try {
      document.getElementById(INTERCEPTOR_SCRIPT_ID)?.remove();

      const script = document.createElement('script');
      script.id = INTERCEPTOR_SCRIPT_ID;
      script.src = browser.runtime.getURL('/request-interceptor.js');
      script.setAttribute(INTERCEPTOR_NONCE_ATTR, this.nonce);
      script.onload = () => script.remove();
      (document.head || document.documentElement).appendChild(script);
    } catch {
      // Blocked by strict CSP / Trusted Types; native world: "MAIN" content script handles interception.
    }
  }

  private buildProvidersPayload() {
    const provider = this.getCurrentProvider();
    return provider
      ? [
          {
            id: provider.id,
            name: provider.name,
            domains: provider.domains,
            enabled: provider.enabled,
            promptProtection: provider.promptProtection,
            fileProtection: provider.fileProtection,
            requestConfigs: provider.requestConfigs,
          },
        ]
      : [];
  }

  private sendHandshake(): void {
    window.postMessage(
      {
        type: MSG.HANDSHAKE,
        providers: this.buildProvidersPayload(),
        __pvNonce: this.nonce,
      },
      window.location.origin,
    );
  }

  pushProviderConfigs(): void {
    window.postMessage(
      {
        type: MSG.PROVIDER_CONFIGS,
        providers: this.buildProvidersPayload(),
        __pvNonce: this.nonce,
      },
      window.location.origin,
    );
  }

  approvePromptOnce(prompt: string): void {
    if (!prompt.trim()) return;
    window.postMessage(
      {
        type: MSG.APPROVE_PROMPT,
        prompt,
        __pvNonce: this.nonce,
      },
      window.location.origin,
    );
  }

  private async handleAnalyzeRequest(
    requestId: string,
    request: {
      url: string;
      method: string;
      prompt: string;
      providerId?: string;
      providerName?: string;
    },
  ): Promise<void> {
    let result: ShieldAnalysisResponse;
    try {
      const response = await sendRuntimeMessage<AnalysisMessageResponse & { error?: string }>({
        action: 'analyzePrompt',
        payload: {
          prompt: request.prompt,
          providerId: request.providerId,
          providerName: request.providerName,
          requestHost: window.location.hostname,
          requestUrl: request.url,
          sessionId: requestId,
        },
      });
      if (!response?.result) {
        throw new Error(response?.error || 'Missing analysis result');
      }
      result = response.result;
    } catch (error) {
      if (isExtensionContextInvalidatedError(error)) return;
      this.reply(requestId, { action: 'allow', resolution: 'proceed_original' });
      return;
    }

    if (result.action === 'allow') {
      this.reply(requestId, { action: 'allow', resolution: 'proceed_original' });
      return;
    }

    window.postMessage(
      {
        type: MSG.AWAITING_USER,
        requestId,
        __pvNonce: this.nonce,
      },
      window.location.origin,
    );

    const resolution: ModalResolution = await this.ui.showPolicyModal({
      result,
      sourceType: 'prompt',
      providerName: request.providerName || window.location.hostname,
    });

    this.reply(requestId, {
      action: result.action,
      resolution,
      sanitizedPrompt: result.sanitized_prompt,
    });
  }

  private reply(
    requestId: string,
    result: { action: string; resolution: ModalResolution; sanitizedPrompt?: string | null },
  ): void {
    window.postMessage(
      {
        type: MSG.ANALYSIS_RESULT,
        requestId,
        result,
        __pvNonce: this.nonce,
      },
      window.location.origin,
    );
  }

  teardown(): void {
    this.isActive = false;
    if (this.listener) {
      window.removeEventListener('message', this.listener);
      this.listener = null;
    }
  }
}
