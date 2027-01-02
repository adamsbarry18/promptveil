import { createApp, h, reactive, type App } from 'vue';
import { i18n, setActiveLocale } from '@/locales';
import { getSettings } from '@/storage/settings';
import type { ShieldAnalysisResponse, ModalResolution, ProgressDisplay } from '@/types/shield';
import PolicyModal from '@/components/overlay/PolicyModal.vue';
import ProgressPill from '@/components/overlay/ProgressPill.vue';

const SHADOW_ROOT_ID = 'privaprompt-shadow-host';

interface OverlayState {
  progressVisible: boolean;
  progress: ProgressDisplay;
  modalVisible: boolean;
  modalResult: ShieldAnalysisResponse | null;
  modalSourceType: 'prompt' | 'file';
  modalProviderName: string;
  modalFileName?: string;
}

export class ContentUIManager {
  private host: HTMLElement | null = null;
  private shadowRoot: ShadowRoot | null = null;
  private app: App | null = null;
  private modalResolver: ((resolution: ModalResolution) => void) | null = null;

  private readonly state = reactive<OverlayState>({
    progressVisible: false,
    progress: { progress: 0, label: '' },
    modalVisible: false,
    modalResult: null,
    modalSourceType: 'prompt',
    modalProviderName: '',
    modalFileName: undefined,
  });

  async ensureMounted(): Promise<void> {
    if (this.host && this.app) return;

    const settings = await getSettings();
    setActiveLocale(settings.locale);

    const existing = document.getElementById(SHADOW_ROOT_ID);
    if (existing) existing.remove();

    const host = document.createElement('div');
    host.id = SHADOW_ROOT_ID;
    host.style.position = 'fixed';
    host.style.zIndex = '2147483647';
    host.style.top = '0';
    host.style.left = '0';
    host.style.pointerEvents = 'none';
    if (settings.theme !== 'system') {
      host.setAttribute('data-theme', settings.theme);
    }

    const shadow = host.attachShadow({ mode: 'open' });

    const cssLink = document.createElement('link');
    cssLink.rel = 'stylesheet';
    cssLink.href = browser.runtime.getURL('/shadow-dom.css');
    shadow.appendChild(cssLink);

    const mountPoint = document.createElement('div');
    mountPoint.id = 'pv-overlay-app';
    shadow.appendChild(mountPoint);

    (document.body || document.documentElement).appendChild(host);

    const state = this.state;
    const resolveModal = (resolution: ModalResolution) => {
      state.modalVisible = false;
      const fn = this.modalResolver;
      this.modalResolver = null;
      fn?.(resolution);
    };

    const app = createApp({
      render: () =>
        h('div', { style: 'pointer-events:none' }, [
          h(ProgressPill, {
            visible: state.progressVisible,
            progress: state.progress.progress,
            label: state.progress.label,
            detail: state.progress.detail ?? undefined,
          }),
          h(PolicyModal, {
            visible: state.modalVisible,
            result: state.modalResult,
            sourceType: state.modalSourceType,
            providerName: state.modalProviderName,
            fileName: state.modalFileName,
            onResolve: resolveModal,
          }),
        ]),
    });
    app.use(i18n);
    app.mount(mountPoint);

    this.host = host;
    this.shadowRoot = shadow;
    this.app = app;
  }

  async updateProgress(display: ProgressDisplay): Promise<void> {
    await this.ensureMounted();
    this.state.progress = display;
    this.state.progressVisible = true;
    if (display.progress >= 100) {
      window.setTimeout(() => {
        this.state.progressVisible = false;
      }, 600);
    }
  }

  hideProgress(): void {
    this.state.progressVisible = false;
  }

  async showPolicyModal(options: {
    result: ShieldAnalysisResponse;
    sourceType: 'prompt' | 'file';
    providerName: string;
    fileName?: string;
  }): Promise<ModalResolution> {
    await this.ensureMounted();
    this.state.progressVisible = false;
    this.state.modalResult = options.result;
    this.state.modalSourceType = options.sourceType;
    this.state.modalProviderName = options.providerName;
    this.state.modalFileName = options.fileName;
    this.state.modalVisible = true;

    return new Promise((resolve) => {
      this.modalResolver = resolve;
    });
  }

  teardown(): void {
    this.modalResolver?.('edit');
    this.modalResolver = null;
    if (this.app) {
      this.app.unmount();
      this.app = null;
    }
    this.host?.remove();
    this.host = null;
    this.shadowRoot = null;
  }
}
