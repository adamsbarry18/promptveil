import { FileUploadHandler } from '@/content/file-upload-handler';
import { NetworkAnalyzer } from '@/content/network-analyzer';
import { ProviderMatcher } from '@/content/provider-matcher';
import { ContentUIManager } from '@/content/ui-manager';
import type { ProgressDisplay } from '@/types/shield';

const PING_TYPE = 'promptveil:content:ping';
const PONG_TYPE = 'promptveil:content:pong';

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

    analyzer.setup();
    analyzer.injectInterceptor();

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
      analyzer.teardown();
      ui.teardown();
    });

    const boot = async () => {
      const matched = await matcher.matchHost(window.location.hostname);
      if (!matched) return;
      analyzer.pushProviderConfigs();
      if (matcher.hasFileProtection()) {
        fileHandler.setup(ctx.signal);
      }
    };

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', () => void boot(), { once: true });
    } else {
      void boot();
    }
  },
});
