<template>
  <div class="flex flex-wrap gap-1.5">
    <PvBadge
      v-for="group in groups"
      :key="group.entity"
      :tone="badgeTone(group.entity)"
    >
      <span>{{ group.label }}</span>
      <span class="font-mono opacity-80">×{{ group.count }}</span>
    </PvBadge>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { entityLabel } from '@/locales';
import type { ScanDetection } from '@/types/shield';
import PvBadge from '@/components/ui/PvBadge.vue';

const props = defineProps<{
  detections: ScanDetection[];
}>();

const groups = computed(() => {
  const counts = new Map<string, number>();
  for (const det of props.detections) {
    const key = (det.entity || 'UNKNOWN').toUpperCase();
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return Array.from(counts.entries()).map(([entity, count]) => ({
    entity,
    label: entityLabel(entity),
    count,
  }));
});

function badgeTone(entity: string): 'block' | 'sanitize' | 'alert' | 'primary' {
  if (['SECRET', 'CREDIT_CARD', 'IBAN_CODE', 'FR_NIR', 'FR_PASSPORT', 'FR_ID_CARD'].includes(entity)) {
    return 'block';
  }
  if (['EMAIL_ADDRESS', 'PHONE_NUMBER', 'PERSON', 'LOCATION', 'IP_ADDRESS', 'ACCOUNT_NUMBER'].includes(entity)) {
    return 'sanitize';
  }
  if (['DATE_TIME', 'URL'].includes(entity)) return 'alert';
  return 'primary';
}
</script>
