<template>
  <button
    type="button"
    role="switch"
    :aria-checked="modelValue"
    :disabled="disabled"
    class="relative inline-flex shrink-0 items-center rounded-full transition-colors duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--pv-primary)]"
    :class="[
      size === 'xs' ? 'h-4 w-7' : 'h-5 w-9',
      modelValue ? 'bg-[var(--pv-primary)]' : 'bg-[var(--pv-border-strong)]',
    ]"
    @click="!disabled && emit('update:modelValue', !modelValue)"
  >
    <span
      class="inline-block rounded-full bg-white shadow transition-transform duration-200"
      :class="[
        size === 'xs' ? 'h-3 w-3' : 'h-3.5 w-3.5',
        modelValue
          ? size === 'xs'
            ? 'translate-x-3.5'
            : 'translate-x-4.5'
          : 'translate-x-0.5',
      ]"
    />
  </button>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    modelValue: boolean;
    disabled?: boolean;
    size?: 'xs' | 'sm';
  }>(),
  { disabled: false, size: 'sm' },
);

const emit = defineEmits<{
  'update:modelValue': [value: boolean];
}>();
</script>
