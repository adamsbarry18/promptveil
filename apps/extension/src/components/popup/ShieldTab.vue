<template>
  <div class="space-y-3">
    <!-- Current Tab AI Site Card -->
    <PvCard>
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-center gap-2.5 min-w-0">
          <div
            class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl"
            :class="matchedProvider?.enabled ? 'bg-[var(--pv-allow-soft)] text-[var(--pv-allow)]' : 'bg-[var(--pv-surface-elevated)] text-[var(--pv-text-dim)]'"
          >
            <ShieldCheckIcon v-if="matchedProvider?.enabled" class="h-5 w-5" />
            <GlobeIcon v-else class="h-5 w-5" />
          </div>
          <div class="min-w-0">
            <p class="truncate text-sm font-semibold text-[var(--pv-text-strong)]">
              {{ matchedProvider ? matchedProvider.name : currentHost || t('shield.currentSite') }}
            </p>
            <p class="truncate text-[11px] text-[var(--pv-text-muted)]">
              {{ matchedProvider ? currentHost : t('status.notAiSite') }}
            </p>
          </div>
        </div>

        <PvBadge :tone="siteBadgeTone">
          {{ siteBadgeLabel }}
        </PvBadge>
      </div>

      <p v-if="!matchedProvider" class="mt-2.5 text-[11px] leading-relaxed text-[var(--pv-text-muted)]">
        {{ t('shield.notAiDescription') }}
      </p>

      <div v-else class="mt-2.5 flex items-center gap-2 border-t border-[var(--pv-border)] pt-2.5 text-[11px]">
        <span
          class="inline-flex items-center gap-1"
          :class="matchedProvider.promptProtection ? 'text-[var(--pv-allow)]' : 'text-[var(--pv-text-dim)]'"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-current" />
          {{ t('shield.promptsActive') }}
        </span>
        <span class="text-[var(--pv-border-strong)]">·</span>
        <span
          class="inline-flex items-center gap-1"
          :class="matchedProvider.fileProtection ? 'text-[var(--pv-allow)]' : 'text-[var(--pv-text-dim)]'"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-current" />
          {{ t('shield.filesActive') }}
        </span>
      </div>
    </PvCard>

    <!-- Quick Protection Mode -->
    <div>
      <p class="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--pv-text-muted)]">
        {{ t('shield.quickMode') }}
      </p>
      <div class="grid grid-cols-2 gap-1.5">
        <button
          v-for="opt in modeOptions"
          :key="opt.value"
          type="button"
          class="flex items-center justify-center gap-1.5 rounded-xl border px-2.5 py-2 text-xs font-medium transition-all"
          :class="
            !paused && settings.quickActionOverride === opt.value
              ? 'border-[var(--pv-primary)] bg-[var(--pv-primary-soft)] text-[var(--pv-primary)]'
              : 'border-[var(--pv-border)] bg-[var(--pv-surface)] text-[var(--pv-text)] hover:bg-[var(--pv-surface-elevated)]'
          "
          @click="emit('setOverride', opt.value)"
        >
          <component :is="opt.icon" class="h-3.5 w-3.5" />
          <span>{{ opt.label }}</span>
        </button>

        <button
          type="button"
          class="flex items-center justify-center gap-1.5 rounded-xl border px-2.5 py-2 text-xs font-medium transition-all"
          :class="
            paused
              ? 'border-[var(--pv-alert)] bg-[var(--pv-alert-soft)] text-[var(--pv-alert)]'
              : 'border-[var(--pv-border)] bg-[var(--pv-surface)] text-[var(--pv-text)] hover:bg-[var(--pv-surface-elevated)]'
          "
          @click="emit('togglePause')"
        >
          <PlayIcon v-if="paused" class="h-3.5 w-3.5" />
          <PauseIcon v-else class="h-3.5 w-3.5" />
          <span>{{ paused ? t('shield.resume') : t('shield.pause15') }}</span>
        </button>
      </div>
    </div>

    <!-- Today Counters -->
    <div>
      <p class="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--pv-text-muted)]">
        {{ t('shield.today') }}
      </p>
      <div class="grid grid-cols-3 gap-2">
        <PvCard class="text-center !p-2.5">
          <p class="font-mono text-lg font-bold text-[var(--pv-text-strong)] tabular-nums">{{ stats.scanned }}</p>
          <p class="text-[10px] font-medium text-[var(--pv-text-muted)]">{{ t('shield.scanned') }}</p>
        </PvCard>
        <PvCard class="text-center !p-2.5">
          <p class="font-mono text-lg font-bold text-[var(--pv-sanitize)] tabular-nums">{{ stats.sanitized }}</p>
          <p class="text-[10px] font-medium text-[var(--pv-text-muted)]">{{ t('shield.sanitized') }}</p>
        </PvCard>
        <PvCard class="text-center !p-2.5">
          <p class="font-mono text-lg font-bold text-[var(--pv-block)] tabular-nums">{{ stats.blocked }}</p>
          <p class="text-[10px] font-medium text-[var(--pv-text-muted)]">{{ t('shield.blocked') }}</p>
        </PvCard>
      </div>
    </div>

    <!-- FastAPI Engine Status -->
    <PvCard class="!p-2.5">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 min-w-0">
          <ServerIcon
            class="h-4 w-4 shrink-0"
            :class="health?.reachable ? 'text-[var(--pv-allow)]' : 'text-[var(--pv-text-dim)]'"
          />
          <div class="min-w-0">
            <p class="text-xs font-semibold text-[var(--pv-text-strong)]">{{ t('shield.engineStatus') }}</p>
            <p class="truncate text-[10px] text-[var(--pv-text-muted)] font-mono">{{ settings.backendUrl }}</p>
          </div>
        </div>

        <PvButton variant="secondary" size="xs" :disabled="checkingHealth" @click="emit('refreshHealth')">
          <RefreshCwIcon class="h-3 w-3" :class="checkingHealth ? 'animate-spin' : ''" />
          <span>{{ t('shield.checkNow') }}</span>
        </PvButton>
      </div>

      <div v-if="health?.reachable && health.engine" class="mt-2 flex flex-wrap gap-1.5 border-t border-[var(--pv-border)] pt-2">
        <PvBadge tone="allow">Presidio</PvBadge>
        <PvBadge :tone="health.engine.onnx_inference ? 'accent' : 'neutral'">
          ONNX {{ health.engine.onnx_inference ? 'ON' : 'OFF' }}
        </PvBadge>
        <PvBadge :tone="health.engine.ocr_available ? 'primary' : 'neutral'">
          OCR {{ health.engine.ocr_available ? 'ON' : 'OFF' }}
        </PvBadge>
        <PvBadge v-if="health.latencyMs !== undefined" tone="neutral">{{ health.latencyMs }}ms</PvBadge>
      </div>
      <p v-else class="mt-1.5 text-[10px] text-[var(--pv-text-muted)]">
        {{ t('shield.filesBackendNote') }}
      </p>
    </PvCard>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import {
  GlobeIcon,
  PauseIcon,
  PlayIcon,
  RefreshCwIcon,
  ServerIcon,
  ShieldBanIcon,
  ShieldCheckIcon,
  SlidersHorizontalIcon,
  SparklesIcon,
} from 'lucide-vue-next';
import { t } from '@/locales';
import { isPaused } from '@/storage/settings';
import type { BackendHealthStatus } from '@/types/shield';
import type { AIProvider } from '@/types/provider';
import type { DailyStats, PromptVeilSettings, QuickActionOverride } from '@/types/storage';
import PvBadge from '@/components/ui/PvBadge.vue';
import PvButton from '@/components/ui/PvButton.vue';
import PvCard from '@/components/ui/PvCard.vue';

const props = defineProps<{
  settings: PromptVeilSettings;
  stats: DailyStats;
  currentHost: string;
  matchedProvider: AIProvider | null;
  health: BackendHealthStatus | null;
  checkingHealth: boolean;
}>();

const emit = defineEmits<{
  setOverride: [value: QuickActionOverride];
  togglePause: [];
  refreshHealth: [];
}>();

const paused = computed(() => isPaused(props.settings));

const siteBadgeTone = computed<'allow' | 'alert' | 'neutral'>(() => {
  if (paused.value) return 'alert';
  if (props.matchedProvider?.enabled) return 'allow';
  return 'neutral';
});

const siteBadgeLabel = computed(() => {
  if (paused.value) return t('status.paused');
  if (props.matchedProvider?.enabled) return t('status.protected');
  if (props.matchedProvider && !props.matchedProvider.enabled) return t('status.disabled');
  return '—';
});

const modeOptions = computed(() => [
  { value: 'policy' as QuickActionOverride, label: t('shield.modePolicy'), icon: SlidersHorizontalIcon },
  { value: 'sanitize' as QuickActionOverride, label: t('shield.modeSanitize'), icon: SparklesIcon },
  { value: 'block' as QuickActionOverride, label: t('shield.modeBlock'), icon: ShieldBanIcon },
]);
</script>
