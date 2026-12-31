<template>
  <div class="space-y-3">
    <!-- Sub-view switch -->
    <div class="grid grid-cols-2 gap-1 rounded-xl bg-[var(--pv-surface-elevated)] p-1">
      <button
        type="button"
        class="rounded-lg py-1 text-xs font-semibold transition-colors"
        :class="
          subTab === 'activity'
            ? 'bg-[var(--pv-surface)] text-[var(--pv-text-strong)] shadow-sm'
            : 'text-[var(--pv-text-muted)] hover:text-[var(--pv-text-strong)]'
        "
        @click="subTab = 'activity'"
      >
        {{ t('activity.subActivity') }}
      </button>
      <button
        type="button"
        class="rounded-lg py-1 text-xs font-semibold transition-colors"
        :class="
          subTab === 'settings'
            ? 'bg-[var(--pv-surface)] text-[var(--pv-text-strong)] shadow-sm'
            : 'text-[var(--pv-text-muted)] hover:text-[var(--pv-text-strong)]'
        "
        @click="subTab = 'settings'"
      >
        {{ t('activity.subSettings') }}
      </button>
    </div>

    <!-- ACTIVITY SUB-VIEW -->
    <div v-if="subTab === 'activity'" class="space-y-2">
      <div class="flex items-center justify-between gap-2">
        <p class="text-[10px] text-[var(--pv-text-muted)]">{{ t('activity.privacyNote') }}</p>
        <PvButton v-if="history.length > 0" variant="ghost" size="xs" @click="emit('clearHistory')">
          {{ t('activity.clear') }}
        </PvButton>
      </div>

      <div v-if="history.length === 0" class="py-8 text-center text-xs text-[var(--pv-text-muted)]">
        {{ t('activity.empty') }}
      </div>

      <div v-else class="space-y-1.5">
        <PvCard v-for="item in history" :key="item.id" class="!p-2.5">
          <div class="flex items-center justify-between gap-2">
            <div class="min-w-0">
              <div class="flex items-center gap-1.5">
                <span class="truncate text-xs font-semibold text-[var(--pv-text-strong)]">
                  {{ item.providerName }}
                </span>
                <span class="text-[10px] text-[var(--pv-text-dim)]">
                  · {{ item.sourceType === 'file' ? t('activity.file') : t('activity.prompt') }}
                </span>
              </div>
              <p class="mt-0.5 text-[10px] text-[var(--pv-text-muted)] font-mono">
                {{ formatTime(item.timestamp) }} · {{ item.engineUsed }}
                <span v-if="item.matchCount > 0">
                  · {{ item.matchCount }}× {{ item.categories.slice(0, 2).join(', ') }}
                </span>
              </p>
            </div>
            <PvBadge :tone="item.action">{{ item.action }}</PvBadge>
          </div>
        </PvCard>
      </div>
    </div>

    <!-- SETTINGS SUB-VIEW -->
    <div v-else class="space-y-2.5">
      <PvCard class="space-y-2.5">
        <div>
          <label class="mb-1 block text-[11px] font-semibold text-[var(--pv-text-strong)]">
            {{ t('settings.engineMode') }}
          </label>
          <select
            :value="settings.engineMode"
            class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
            @change="(e) => updateSetting({ engineMode: (e.target as HTMLSelectElement).value as EngineMode })"
          >
            <option value="hybrid">{{ t('settings.engineHybrid') }}</option>
            <option value="local">{{ t('settings.engineLocal') }}</option>
            <option value="backend">{{ t('settings.engineBackend') }}</option>
          </select>
        </div>

        <div>
          <label class="mb-1 block text-[11px] font-semibold text-[var(--pv-text-strong)]">
            {{ t('settings.backendUrl') }}
          </label>
          <div class="flex gap-1.5">
            <input
              v-model="urlDraft"
              type="url"
              placeholder="http://localhost:8000"
              class="flex-1 rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
              @blur="commitUrl"
              @keyup.enter="commitUrl"
            />
            <PvButton variant="secondary" size="xs" @click="testUrl">
              {{ t('settings.testConnection') }}
            </PvButton>
          </div>
          <p
            v-if="health"
            class="mt-1 text-[10px] font-mono"
            :class="health.reachable ? 'text-[var(--pv-allow)]' : 'text-[var(--pv-block)]'"
          >
            {{
              health.reachable
                ? `${t('status.connected')} (${health.latencyMs ?? 0}ms)`
                : `${t('status.unreachable')}${health.error ? `: ${health.error}` : ''}`
            }}
          </p>
        </div>

        <div>
          <label class="mb-1 block text-[11px] font-semibold text-[var(--pv-text-strong)]">
            {{ t('settings.failMode') }}
          </label>
          <select
            :value="settings.failMode"
            class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
            @change="(e) => updateSetting({ failMode: (e.target as HTMLSelectElement).value as FailMode })"
          >
            <option value="fallback_local">{{ t('settings.failFallbackLocal') }}</option>
            <option value="fail_closed">{{ t('settings.failClosed') }}</option>
            <option value="fail_open">{{ t('settings.failOpen') }}</option>
          </select>
        </div>
      </PvCard>

      <PvCard class="space-y-2.5">
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="mb-1 block text-[11px] font-semibold text-[var(--pv-text-strong)]">
              {{ t('settings.theme') }}
            </label>
            <select
              :value="settings.theme"
              class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
              @change="(e) => updateSetting({ theme: (e.target as HTMLSelectElement).value as ThemePreference })"
            >
              <option value="system">{{ t('settings.themeSystem') }}</option>
              <option value="dark">{{ t('settings.themeDark') }}</option>
              <option value="light">{{ t('settings.themeLight') }}</option>
            </select>
          </div>
          <div>
            <label class="mb-1 block text-[11px] font-semibold text-[var(--pv-text-strong)]">
              {{ t('settings.language') }}
            </label>
            <select
              :value="settings.locale"
              class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
              @change="(e) => updateSetting({ locale: (e.target as HTMLSelectElement).value as LocalePreference })"
            >
              <option value="auto">{{ t('settings.langAuto') }}</option>
              <option value="en">{{ t('settings.langEn') }}</option>
              <option value="fr">{{ t('settings.langFr') }}</option>
            </select>
          </div>
        </div>
      </PvCard>

      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex gap-1.5">
          <PvButton variant="secondary" size="xs" @click="emit('exportConfig')">
            {{ t('settings.exportConfig') }}
          </PvButton>
          <PvButton variant="secondary" size="xs" @click="triggerImport">
            {{ t('settings.importConfig') }}
          </PvButton>
          <input ref="fileInput" type="file" accept="application/json" class="hidden" @change="onFileImport" />
        </div>

        <PvButton variant="danger" size="xs" @click="emit('resetAll')">
          {{ t('settings.resetAll') }}
        </PvButton>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue';
import { t } from '@/locales';
import type { BackendHealthStatus } from '@/types/shield';
import type {
  ActivityEntry,
  EngineMode,
  FailMode,
  LocalePreference,
  PromptVeilSettings,
  ThemePreference,
} from '@/types/storage';
import PvBadge from '@/components/ui/PvBadge.vue';
import PvButton from '@/components/ui/PvButton.vue';
import PvCard from '@/components/ui/PvCard.vue';

const props = defineProps<{
  settings: PromptVeilSettings;
  history: ActivityEntry[];
  health: BackendHealthStatus | null;
}>();

const emit = defineEmits<{
  updateSettings: [patch: Partial<PromptVeilSettings>];
  clearHistory: [];
  refreshHealth: [url?: string];
  exportConfig: [];
  importConfig: [jsonText: string];
  resetAll: [];
}>();

const subTab = ref<'activity' | 'settings'>('activity');
const urlDraft = ref(props.settings.backendUrl);
const fileInput = ref<HTMLInputElement | null>(null);

watch(
  () => props.settings.backendUrl,
  (next) => {
    urlDraft.value = next;
  },
);

function updateSetting(patch: Partial<PromptVeilSettings>): void {
  emit('updateSettings', patch);
}

function commitUrl(): void {
  emit('updateSettings', { backendUrl: urlDraft.value });
}

function testUrl(): void {
  commitUrl();
  emit('refreshHealth', urlDraft.value);
}

function triggerImport(): void {
  fileInput.value?.click();
}

async function onFileImport(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  const text = await file.text();
  emit('importConfig', text);
  input.value = '';
}

function formatTime(ts: number): string {
  return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}
</script>
