<template>
  <button
    :type="type"
    :disabled="disabled"
    class="inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--pv-primary)]"
    :class="[sizeClass, variantClass]"
  >
    <slot />
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = withDefaults(
  defineProps<{
    variant?: 'primary' | 'secondary' | 'ghost' | 'danger' | 'sanitize' | 'alert';
    size?: 'xs' | 'sm' | 'md';
    type?: 'button' | 'submit' | 'reset';
    disabled?: boolean;
  }>(),
  {
    variant: 'primary',
    size: 'sm',
    type: 'button',
    disabled: false,
  },
);

const sizeClass = computed(() => {
  if (props.size === 'xs') return 'px-2.5 py-1 text-xs';
  if (props.size === 'md') return 'px-4 py-2 text-sm';
  return 'px-3 py-1.5 text-xs';
});

const variantClass = computed(() => {
  switch (props.variant) {
    case 'primary':
      return 'bg-[var(--pv-primary)] text-white hover:bg-[var(--pv-primary-hover)] shadow-sm';
    case 'sanitize':
      return 'bg-[var(--pv-sanitize)] text-white hover:opacity-90 shadow-sm';
    case 'alert':
      return 'bg-[var(--pv-alert-soft)] text-[var(--pv-alert)] hover:opacity-90 border border-[var(--pv-alert)]/30';
    case 'danger':
      return 'bg-[var(--pv-block-soft)] text-[var(--pv-block)] hover:opacity-90 border border-[var(--pv-block)]/30';
    case 'ghost':
      return 'bg-transparent text-[var(--pv-text-muted)] hover:bg-[var(--pv-surface-elevated)] hover:text-[var(--pv-text-strong)]';
    default:
      return 'bg-[var(--pv-surface-elevated)] text-[var(--pv-text-strong)] border border-[var(--pv-border)] hover:bg-[var(--pv-surface-hover)]';
  }
});
</script>
