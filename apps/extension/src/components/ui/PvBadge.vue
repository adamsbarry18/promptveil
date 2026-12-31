<template>
  <span
    class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-wide uppercase whitespace-nowrap"
    :class="toneClass"
  >
    <slot />
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = withDefaults(
  defineProps<{
    tone?: 'primary' | 'accent' | 'allow' | 'sanitize' | 'alert' | 'block' | 'neutral';
  }>(),
  { tone: 'neutral' },
);

const toneClass = computed(() => {
  switch (props.tone) {
    case 'primary':
      return 'bg-[var(--pv-primary-soft)] text-[var(--pv-primary)]';
    case 'accent':
      return 'bg-[var(--pv-accent-soft)] text-[var(--pv-accent)]';
    case 'allow':
      return 'bg-[var(--pv-allow-soft)] text-[var(--pv-allow)]';
    case 'sanitize':
      return 'bg-[var(--pv-sanitize-soft)] text-[var(--pv-sanitize)]';
    case 'alert':
      return 'bg-[var(--pv-alert-soft)] text-[var(--pv-alert)]';
    case 'block':
      return 'bg-[var(--pv-block-soft)] text-[var(--pv-block)]';
    default:
      return 'bg-[var(--pv-surface-elevated)] text-[var(--pv-text-muted)] border border-[var(--pv-border)]';
  }
});
</script>
