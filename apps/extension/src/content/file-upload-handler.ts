import { extractReplacementFile } from '@/background/artifact-resolver';
import type { ShieldAnalysisResponse, ModalResolution } from '@/types/shield';
import type { AnalysisMessageResponse } from '@/types/storage';
import { bytesToBase64 } from '@/utils/base64';
import { sendRuntimeMessage } from '@/utils/messaging';
import type { ProviderMatcher } from './provider-matcher';
import type { ContentUIManager } from './ui-manager';

export class FileUploadHandler {
  private readonly replayAllowed = new WeakSet<EventTarget>();

  constructor(
    private readonly matcher: ProviderMatcher,
    private readonly ui: ContentUIManager,
  ) {}

  setup(signal: AbortSignal): void {
    document.addEventListener('change', (e) => void this.onInputChange(e), { capture: true, signal });
    document.addEventListener('drop', (e) => void this.onDrop(e), { capture: true, signal });
    window.addEventListener('paste', (e) => void this.onPaste(e), { capture: true, signal });
  }

  private resolveFileInputFromEvent(event: Event): HTMLInputElement | null {
    const directTarget = event.target;
    if (directTarget instanceof HTMLInputElement && directTarget.type === 'file') {
      return directTarget;
    }

    const path = typeof event.composedPath === 'function' ? event.composedPath() : [];
    for (const node of path) {
      if (node instanceof HTMLInputElement && node.type === 'file') {
        return node;
      }
    }

    return null;
  }

  private findPageFileInput(): HTMLInputElement | null {
    for (const selector of this.matcher.getFileUploadSelectors()) {
      try {
        const candidate = document.querySelector(selector);
        if (candidate instanceof HTMLInputElement && candidate.type === 'file') {
          return candidate;
        }
      } catch {
        continue;
      }
    }

    const fallback = document.querySelector('input[type="file"]');
    return fallback instanceof HTMLInputElement ? fallback : null;
  }

  private extractPastedFiles(event: ClipboardEvent): File[] {
    const items = Array.from(event.clipboardData?.items ?? []);
    const fromItems = items
      .filter((item) => item.kind === 'file')
      .map((item) => item.getAsFile())
      .filter((file): file is File => file instanceof File);
    if (fromItems.length > 0) return fromItems;
    return Array.from(event.clipboardData?.files ?? []);
  }

  private async onInputChange(event: Event): Promise<void> {
    if (!this.matcher.hasFileProtection()) return;
    const input = this.resolveFileInputFromEvent(event);
    if (!input) return;
    if (this.replayAllowed.has(input)) {
      this.replayAllowed.delete(input);
      return;
    }
    if (!input.files || input.files.length === 0) return;

    event.stopImmediatePropagation();
    event.stopPropagation();
    event.preventDefault();

    const files = Array.from(input.files);
    const approved = await this.scanFiles(files);
    if (!approved) {
      input.value = '';
      return;
    }

    const dt = new DataTransfer();
    for (const file of approved) dt.items.add(file);
    input.files = dt.files;
    this.replayAllowed.add(input);
    input.dispatchEvent(new Event('change', { bubbles: true, cancelable: true }));
  }

  private async onDrop(event: DragEvent): Promise<void> {
    if (!event.isTrusted || !this.matcher.hasFileProtection()) return;
    const files = Array.from(event.dataTransfer?.files ?? []);
    if (files.length === 0) return;
    const target = event.target;
    if (target && this.replayAllowed.has(target)) {
      this.replayAllowed.delete(target);
      return;
    }

    event.stopImmediatePropagation();
    event.stopPropagation();
    event.preventDefault();

    const approved = await this.scanFiles(files);
    if (!approved) return;

    const dt = new DataTransfer();
    for (const file of approved) dt.items.add(file);

    const fileInput = this.findPageFileInput();
    if (fileInput) {
      fileInput.files = dt.files;
      this.replayAllowed.add(fileInput);
      fileInput.dispatchEvent(new Event('change', { bubbles: true, cancelable: true }));
      return;
    }

    if (!target) return;
    const synthetic = new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt });
    this.replayAllowed.add(target);
    target.dispatchEvent(synthetic);
  }

  private async onPaste(event: ClipboardEvent): Promise<void> {
    if (!event.isTrusted || !this.matcher.hasFileProtection()) return;
    const files = this.extractPastedFiles(event);
    if (files.length === 0) return;
    const target = event.target;
    if (target && this.replayAllowed.has(target)) {
      this.replayAllowed.delete(target);
      return;
    }

    event.stopImmediatePropagation();
    event.stopPropagation();
    event.preventDefault();

    const normalized = files.map((file, idx) => {
      if (file.name) return file;
      const ext = file.type.split('/')[1] || 'bin';
      return new File([file], `pasted_${Date.now()}_${idx + 1}.${ext}`, {
        type: file.type || 'application/octet-stream',
      });
    });

    const approved = await this.scanFiles(normalized);
    if (!approved) return;

    const dt = new DataTransfer();
    for (const file of approved) dt.items.add(file);

    const fileInput = this.findPageFileInput();
    if (fileInput) {
      fileInput.files = dt.files;
      this.replayAllowed.add(fileInput);
      fileInput.dispatchEvent(new Event('change', { bubbles: true, cancelable: true }));
      return;
    }

    if (!target) return;
    const synthetic = new ClipboardEvent('paste', {
      bubbles: true,
      cancelable: true,
      clipboardData: dt,
    });
    this.replayAllowed.add(target);
    target.dispatchEvent(synthetic);
  }

  private async scanFiles(files: File[]): Promise<File[] | null> {
    const providerName = this.matcher.currentProvider?.name ?? window.location.hostname;
    const outputFiles: File[] = [];

    for (const file of files) {
      const buffer = await file.arrayBuffer();
      const fileBase64 = bytesToBase64(new Uint8Array(buffer));

      await this.ui.updateProgress({
        progress: 10,
        label: `Scanning ${file.name}...`,
      });

      let result: ShieldAnalysisResponse;
      try {
        const res = await sendRuntimeMessage<AnalysisMessageResponse & { error?: string }>({
          action: 'analyzeFile',
          payload: {
            fileName: file.name,
            fileType: file.type || 'application/octet-stream',
            fileBase64,
            providerId: this.matcher.currentProvider?.id,
            providerName,
            requestHost: window.location.hostname,
          },
        });
        if (!res?.result) throw new Error(res?.error || 'File scan failed');
        result = res.result;
      } catch {
        this.ui.hideProgress();
        return files;
      }

      this.ui.hideProgress();

      if (result.action === 'allow') {
        outputFiles.push(file);
        continue;
      }

      const replacement = extractReplacementFile(result, file.name, file.type || 'application/octet-stream');
      const resolution: ModalResolution = await this.ui.showPolicyModal({
        result,
        sourceType: 'file',
        providerName,
        fileName: file.name,
      });

      if (resolution === 'block' || resolution === 'edit') {
        return null;
      }

      if (resolution === 'proceed_sanitized' && replacement) {
        const redactedFile = new File([new Uint8Array(replacement.bytes)], replacement.fileName, {
          type: replacement.mediaType,
        });
        outputFiles.push(redactedFile);
      } else if (resolution === 'proceed_original') {
        outputFiles.push(file);
      } else {
        return null;
      }
    }

    return outputFiles;
  }
}
