<template>
  <div
    class="rounded-lg border px-3 py-2 text-xs leading-relaxed"
    :class="toneClass"
  >
    <slot />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = withDefaults(
  defineProps<{
    tone?: 'primary' | 'allow' | 'sanitize' | 'alert' | 'block' | 'neutral';
  }>(),
  { tone: 'neutral' },
);

const toneClass = computed(() => {
  switch (props.tone) {
    case 'allow':
      return 'border-[var(--pv-allow)]/30 bg-[var(--pv-allow-soft)] text-[var(--pv-allow)]';
    case 'sanitize':
      return 'border-[var(--pv-sanitize)]/30 bg-[var(--pv-sanitize-soft)] text-[var(--pv-sanitize)]';
    case 'alert':
      return 'border-[var(--pv-alert)]/30 bg-[var(--pv-alert-soft)] text-[var(--pv-alert)]';
    case 'block':
      return 'border-[var(--pv-block)]/30 bg-[var(--pv-block-soft)] text-[var(--pv-block)]';
    case 'primary':
      return 'border-[var(--pv-primary)]/30 bg-[var(--pv-primary-soft)] text-[var(--pv-primary)]';
    default:
      return 'border-[var(--pv-border)] bg-[var(--pv-surface-elevated)] text-[var(--pv-text)]';
  }
});
</script>
