<template>
  <div
    v-if="visible"
    class="fixed right-5 bottom-5 z-[2147483647] w-72 rounded-2xl border border-[var(--pv-border-strong)] bg-[var(--pv-surface)]/95 p-3 shadow-2xl backdrop-blur-md pointer-events-auto"
    role="status"
    aria-live="polite"
  >
    <div class="flex items-center justify-between gap-2 mb-2">
      <div class="flex items-center gap-2 min-w-0">
        <span class="relative flex h-2.5 w-2.5 shrink-0">
          <span class="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--pv-accent)] opacity-75" />
          <span class="relative inline-flex h-2.5 w-2.5 rounded-full bg-[var(--pv-primary)]" />
        </span>
        <span class="truncate text-xs font-semibold text-[var(--pv-text-strong)]">
          {{ label || t('progress.scanning') }}
        </span>
      </div>
      <span class="font-mono text-[11px] text-[var(--pv-text-muted)] tabular-nums">
        {{ clampedProgress }}%
      </span>
    </div>

    <div class="h-1.5 w-full overflow-hidden rounded-full bg-[var(--pv-surface-elevated)]">
      <div
        class="h-full rounded-full bg-gradient-to-r from-[var(--pv-primary)] to-[var(--pv-accent)] transition-all duration-300"
        :style="{ width: `${clampedProgress}%` }"
      />
    </div>

    <p v-if="detail" class="mt-1.5 truncate text-[11px] text-[var(--pv-text-muted)]">
      {{ detail }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { t } from '@/locales';

const props = withDefaults(
  defineProps<{
    visible: boolean;
    progress: number;
    label?: string;
    detail?: string;
  }>(),
  { label: '', detail: '' },
);

const clampedProgress = computed(() => Math.max(4, Math.min(100, Math.round(props.progress))));
</script>
