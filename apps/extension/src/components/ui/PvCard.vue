<template>
  <div
    class="rounded-xl border border-[var(--pv-border)] bg-[var(--pv-surface)] p-3"
    :class="elevated ? 'shadow-md' : ''"
  >
    <slot />
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    elevated?: boolean;
  }>(),
  { elevated: false },
);
</script>
