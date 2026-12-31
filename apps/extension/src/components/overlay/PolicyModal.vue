<template>
  <div
    v-if="visible && result"
    class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/65 p-4 backdrop-blur-sm pointer-events-auto"
    role="dialog"
    aria-modal="true"
  >
    <div
      class="w-full max-w-lg overflow-hidden rounded-2xl border border-[var(--pv-border-strong)] bg-[var(--pv-surface)] shadow-2xl"
    >
      <!-- Header -->
      <div class="flex items-start justify-between gap-3 border-b border-[var(--pv-border)] p-4">
        <div class="flex items-center gap-3">
          <div
            class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl"
            :class="iconWrapClass"
          >
            <ShieldBanIcon v-if="isBlock" class="h-5 w-5" />
            <ShieldCheckIcon v-else-if="isSanitize" class="h-5 w-5" />
            <TriangleAlertIcon v-else class="h-5 w-5" />
          </div>
          <div>
            <h2 class="text-sm font-bold text-[var(--pv-text-strong)]">{{ title }}</h2>
            <p class="mt-0.5 text-xs text-[var(--pv-text-muted)]">
              {{ providerName }}
              <span v-if="fileName"> · {{ fileName }}</span>
            </p>
          </div>
        </div>

        <PvBadge :tone="engineTone">{{ engineLabel(result.engine_mode) }}</PvBadge>
      </div>

      <!-- Body -->
      <div class="space-y-4 p-4 max-h-[60vh] overflow-y-auto pv-scroll">
        <PvAlert :tone="statusTone">{{ description }}</PvAlert>

        <div v-if="result.scan_detections.length > 0">
          <h3 class="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--pv-text-muted)]">
            {{ t('modal.detectedTitle') }} ({{ result.scan_detections.length }})
          </h3>
          <DetectionList :detections="result.scan_detections" />
        </div>

        <div v-if="showSanitizedPreview">
          <div class="mb-1.5 flex items-center justify-between">
            <h3 class="text-[11px] font-semibold uppercase tracking-wider text-[var(--pv-text-muted)]">
              {{ t('modal.sanitizedTitle') }}
            </h3>
            <PvButton variant="ghost" size="xs" @click="copySanitized">
              <CheckIcon v-if="copied" class="h-3.5 w-3.5 text-[var(--pv-allow)]" />
              <CopyIcon v-else class="h-3.5 w-3.5" />
              <span>{{ copied ? t('modal.copied') : t('modal.copy') }}</span>
            </PvButton>
          </div>
          <pre
            class="max-h-36 overflow-auto rounded-xl border border-[var(--pv-border)] bg-[var(--pv-bg)] p-3 text-xs leading-relaxed text-[var(--pv-text)] whitespace-pre-wrap break-words pv-scroll"
          >{{ result.sanitized_prompt }}</pre>
        </div>

        <div v-if="result.violated_policies.length > 0" class="space-y-1">
          <div
            v-for="pol in result.violated_policies"
            :key="pol.id"
            class="flex items-center justify-between rounded-lg bg-[var(--pv-surface-elevated)] px-2.5 py-1.5 text-xs"
          >
            <span class="font-medium text-[var(--pv-text-strong)]">{{ presetName(pol.id, pol.name) }}</span>
            <PvBadge :tone="pol.action">{{ actionLabel(pol.action) }}</PvBadge>
          </div>
        </div>
      </div>

      <!-- Footer -->
      <div class="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--pv-border)] bg-[var(--pv-bg)]/60 px-4 py-3">
        <span class="text-[11px] text-[var(--pv-text-dim)]">{{ t('modal.privacyFooter') }}</span>
        <div class="flex items-center gap-2">
          <PvButton variant="secondary" size="sm" @click="emit('resolve', 'edit')">
            {{ isBlock ? t('modal.close') : t('modal.editMessage') }}
          </PvButton>
          <PvButton
            v-if="isAlert && !isFileLocalNotice"
            variant="alert"
            size="sm"
            @click="emit('resolve', 'proceed_original')"
          >
            {{ t('modal.sendAnyway') }}
          </PvButton>
          <PvButton
            v-if="canSendSanitized"
            variant="sanitize"
            size="sm"
            @click="emit('resolve', 'proceed_sanitized')"
          >
            {{ t('modal.sendSanitized') }}
          </PvButton>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import {
  CheckIcon,
  CopyIcon,
  ShieldBanIcon,
  ShieldCheckIcon,
  TriangleAlertIcon,
} from 'lucide-vue-next';
import { actionLabel, engineLabel, presetName, t } from '@/locales';
import type { ShieldAnalysisResponse, ModalResolution } from '@/types/shield';
import PvAlert from '@/components/ui/PvAlert.vue';
import PvBadge from '@/components/ui/PvBadge.vue';
import PvButton from '@/components/ui/PvButton.vue';
import DetectionList from './DetectionList.vue';

const props = defineProps<{
  visible: boolean;
  result: ShieldAnalysisResponse | null;
  sourceType: 'prompt' | 'file';
  providerName: string;
  fileName?: string;
}>();

const emit = defineEmits<{
  resolve: [resolution: ModalResolution];
}>();

const copied = ref(false);

const isBlock = computed(() => props.result?.action === 'block');
const isSanitize = computed(() => props.result?.action === 'sanitize');
const isAlert = computed(() => props.result?.action === 'alert');
const isFileLocalNotice = computed(() => props.result?.error_code === 'server_required_for_files');

const statusTone = computed<'block' | 'sanitize' | 'alert'>(() => {
  if (isBlock.value) return 'block';
  if (isSanitize.value) return 'sanitize';
  return 'alert';
});

const engineTone = computed<'primary' | 'accent'>(() =>
  String(props.result?.engine_mode || '').includes('presidio') ? 'accent' : 'primary',
);

const iconWrapClass = computed(() => {
  if (isBlock.value) return 'bg-[var(--pv-block-soft)] text-[var(--pv-block)]';
  if (isSanitize.value) return 'bg-[var(--pv-sanitize-soft)] text-[var(--pv-sanitize)]';
  return 'bg-[var(--pv-alert-soft)] text-[var(--pv-alert)]';
});

const title = computed(() => {
  if (isFileLocalNotice.value) return t('modal.titleFileError');
  if (isBlock.value) return t('modal.titleBlock');
  if (isSanitize.value) return t('modal.titleSanitize');
  return t('modal.titleAlert');
});

const description = computed(() => {
  if (isFileLocalNotice.value) return t('modal.descFileLocal');
  if (props.result?.error_message && isBlock.value) return props.result.error_message;
  if (isBlock.value) return t('modal.descBlock');
  if (isSanitize.value) return t('modal.descSanitize');
  return t('modal.descAlert');
});

const showSanitizedPreview = computed(
  () => props.sourceType === 'prompt' && Boolean(props.result?.sanitized_prompt) && !isAlert.value,
);

const canSendSanitized = computed(() => {
  if (!props.result || isFileLocalNotice.value) return false;
  if (!isSanitize.value && !isBlock.value) return false;
  if (props.sourceType === 'prompt') {
    return Boolean(props.result.sanitized_prompt);
  }
  const hasArtifact = (props.result.outputs ?? []).some((o) =>
    (o.artifacts ?? []).some((a) => a.kind === 'inline_base64' && Boolean(a.inline_base64)),
  );
  return hasArtifact;
});

async function copySanitized(): Promise<void> {
  const text = props.result?.sanitized_prompt;
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    copied.value = true;
    window.setTimeout(() => {
      copied.value = false;
    }, 1800);
  } catch {
    copied.value = false;
  }
}
</script>
