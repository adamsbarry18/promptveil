import { FileUploadHandler } from '@/content/file-upload-handler';
import { NetworkAnalyzer } from '@/content/network-analyzer';
import { PromptSubmitHandler } from '@/content/prompt-submit-handler';
import { ProviderMatcher } from '@/content/provider-matcher';
import { ContentUIManager } from '@/content/ui-manager';
import { PROVIDERS_STORAGE_KEY } from '@/storage/providers';
import type { ProgressDisplay } from '@/types/shield';

const PING_TYPE = 'privaprompt:content:ping';
const PONG_TYPE = 'privaprompt:content:pong';

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_start',
  async main(ctx) {
    const version = browser.runtime.getManifest().version;

    // Register handshake synchronously before async setup to avoid races with background pings.
    const handshakeHandler = (
      message: unknown,
      _sender: Browser.runtime.MessageSender,
      sendResponse: (response?: unknown) => void,
    ): boolean | undefined => {
      if ((message as { type?: string })?.type !== PING_TYPE) return undefined;
      sendResponse({ type: PONG_TYPE, version });
      return false;
    };
    browser.runtime.onMessage.addListener(handshakeHandler);

    const ui = new ContentUIManager();
    const matcher = new ProviderMatcher();
    const fileHandler = new FileUploadHandler(matcher, ui);
    const analyzer = new NetworkAnalyzer(() => matcher.currentProvider, ui);
    const promptHandler = new PromptSubmitHandler(matcher, ui, (text) =>
      analyzer.approvePromptOnce(text),
    );

    analyzer.setup();

    let handlersSetup = false;
    const ensureHandlersSetup = () => {
      if (handlersSetup) return;
      handlersSetup = true;
      fileHandler.setup(ctx.signal);
      promptHandler.setup(ctx.signal);
    };

    const syncHostProvider = async () => {
      const matched = await matcher.matchHost(window.location.hostname);
      analyzer.pushProviderConfigs();
      if (matched) ensureHandlersSetup();
    };

    const storageHandler = (
      changes: Record<string, Browser.storage.StorageChange>,
      areaName: string,
    ): void => {
      if (areaName !== 'local' || !changes[PROVIDERS_STORAGE_KEY]) return;
      void syncHostProvider();
    };
    browser.storage.onChanged.addListener(storageHandler);

    const progressHandler = (message: unknown): void => {
      const msg = message as { type?: string; display?: ProgressDisplay };
      if (msg?.type === 'shieldProgress' && msg.display) {
        void ui.updateProgress(msg.display);
      }
    };
    browser.runtime.onMessage.addListener(progressHandler);

    ctx.onInvalidated(() => {
      browser.runtime.onMessage.removeListener(handshakeHandler);
      browser.runtime.onMessage.removeListener(progressHandler);
      browser.storage.onChanged.removeListener(storageHandler);
      analyzer.teardown();
      ui.teardown();
    });

    void syncHostProvider();
  },
});
