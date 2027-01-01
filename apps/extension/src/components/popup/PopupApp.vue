<template>
  <div class="flex h-[560px] w-[390px] flex-col bg-[var(--pv-bg)] text-[var(--pv-text)]">
    <!-- Top Brand Header -->
    <header class="flex items-center justify-between border-b border-[var(--pv-border)] bg-[var(--pv-surface)] px-4 py-3">
      <div class="flex items-center gap-2.5">
        <img src="/icon/32.png" alt="PrivaPrompt" class="h-7 w-7 rounded-lg" />
        <div>
          <h1 class="text-sm font-bold tracking-tight text-[var(--pv-text-strong)] leading-none">
            {{ t('brand.name') }}
          </h1>
          <p class="mt-0.5 text-[10px] text-[var(--pv-text-muted)] leading-none">
            {{ t('brand.tagline') }}
          </p>
        </div>
      </div>

      <PvBadge :tone="headerBadgeTone">
        <span class="h-1.5 w-1.5 rounded-full bg-current" />
        <span>{{ headerBadgeText }}</span>
      </PvBadge>
    </header>

    <!-- Scrollable Active Tab Content -->
    <main class="flex-1 overflow-y-auto p-3.5 pv-scroll">
      <ShieldTab
        v-if="activeTab === 'shield'"
        :settings="settings"
        :stats="stats"
        :current-host="currentHost"
        :matched-provider="matchedProvider"
        :health="health"
        :checking-health="checkingHealth"
        @set-override="handleSetOverride"
        @toggle-pause="handleTogglePause"
        @refresh-health="refreshHealth"
      />
      <RulesTab
        v-else-if="activeTab === 'rules'"
        :policies="policies"
        @update="handleUpdatePolicies"
        @reset="handleResetPolicies"
      />
      <ProvidersTab
        v-else-if="activeTab === 'providers'"
        :providers="providers"
        @update="handleUpdateProviders"
      />
      <ActivitySettingsTab
        v-else
        :settings="settings"
        :history="history"
        :health="health"
        @update-settings="handleUpdateSettings"
        @clear-history="handleClearHistory"
        @refresh-health="refreshHealth"
        @export-config="handleExportConfig"
        @import-config="handleImportConfig"
        @reset-all="handleResetAll"
      />
    </main>

    <!-- Bottom 4-Tab Navigation -->
    <nav class="grid grid-cols-4 border-t border-[var(--pv-border)] bg-[var(--pv-surface)] px-2 py-1.5">
      <button
        v-for="tab in navTabs"
        :key="tab.id"
        type="button"
        class="flex flex-col items-center gap-0.5 rounded-xl py-1.5 text-[10px] font-semibold transition-colors"
        :class="
          activeTab === tab.id
            ? 'bg-[var(--pv-primary-soft)] text-[var(--pv-primary)]'
            : 'text-[var(--pv-text-muted)] hover:text-[var(--pv-text-strong)]'
        "
        @click="activeTab = tab.id"
      >
        <component :is="tab.icon" class="h-4 w-4" />
        <span>{{ tab.label }}</span>
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import {
  ActivityIcon,
  BotIcon,
  ListChecksIcon,
  ShieldCheckIcon,
} from 'lucide-vue-next';
import { setActiveLocale, t } from '@/locales';
import { clearHistory, getDailyStats, getHistory } from '@/storage/history';
import { getPolicies, resetPolicies, savePolicies } from '@/storage/policies';
import { getProviders, resetProviders, saveProviders } from '@/storage/providers';
import {
  DEFAULT_SETTINGS,
  getSettings,
  isPaused,
  resetSettings,
  saveSettings,
} from '@/storage/settings';
import type { BackendHealthStatus } from '@/types/shield';
import type { PolicyRule } from '@/types/policy';
import type { AIProvider } from '@/types/provider';
import type {
  ActivityEntry,
  DailyStats,
  PrivaPromptSettings,
  QuickActionOverride,
} from '@/types/storage';
import { hostnameMatchesDomain } from '@/utils/domains';
import { sendRuntimeMessage } from '@/utils/messaging';
import PvBadge from '@/components/ui/PvBadge.vue';
import ActivitySettingsTab from './ActivitySettingsTab.vue';
import ProvidersTab from './ProvidersTab.vue';
import RulesTab from './RulesTab.vue';
import ShieldTab from './ShieldTab.vue';

type TabId = 'shield' | 'rules' | 'providers' | 'activity';

const activeTab = ref<TabId>('shield');
const settings = ref<PrivaPromptSettings>({ ...DEFAULT_SETTINGS });
const policies = ref<PolicyRule[]>([]);
const providers = ref<AIProvider[]>([]);
const history = ref<ActivityEntry[]>([]);
const stats = ref<DailyStats>({
  date: new Date().toISOString().slice(0, 10),
  scanned: 0,
  sanitized: 0,
  blocked: 0,
  alerted: 0,
});
const currentHost = ref('');
const health = ref<BackendHealthStatus | null>(null);
const checkingHealth = ref(false);

const navTabs = computed(() => [
  { id: 'shield' as TabId, label: t('tabs.shield'), icon: ShieldCheckIcon },
  { id: 'rules' as TabId, label: t('tabs.rules'), icon: ListChecksIcon },
  { id: 'providers' as TabId, label: t('tabs.providers'), icon: BotIcon },
  { id: 'activity' as TabId, label: t('tabs.activity'), icon: ActivityIcon },
]);

const matchedProvider = computed<AIProvider | null>(() => {
  if (!currentHost.value) return null;
  for (const provider of providers.value) {
    if (provider.domains.some((d) => hostnameMatchesDomain(currentHost.value, d))) {
      return provider;
    }
  }
  return null;
});

const headerBadgeTone = computed<'allow' | 'accent' | 'alert' | 'primary'>(() => {
  if (isPaused(settings.value)) return 'alert';
  if (settings.value.engineMode === 'local') return 'primary';
  if (health.value?.reachable) return 'allow';
  return settings.value.engineMode === 'hybrid' ? 'primary' : 'alert';
});

const headerBadgeText = computed(() => {
  if (isPaused(settings.value)) return t('status.paused');
  if (settings.value.engineMode === 'local') return t('status.local');
  if (health.value?.reachable) {
    return settings.value.engineMode === 'hybrid' ? t('status.hybrid') : t('status.backend');
  }
  return settings.value.engineMode === 'hybrid' ? t('status.local') : t('status.offline');
});

function applyTheme(theme: PrivaPromptSettings['theme']): void {
  const root = document.documentElement;
  if (theme === 'system') {
    root.removeAttribute('data-theme');
  } else {
    root.setAttribute('data-theme', theme);
  }
}

async function refreshHealth(customUrl?: string): Promise<void> {
  checkingHealth.value = true;
  try {
    const res = await sendRuntimeMessage<BackendHealthStatus>({
      action: 'checkHealth',
      payload: customUrl ? { backendUrl: customUrl } : undefined,
    });
    health.value = res ?? { reachable: false };
  } catch {
    health.value = { reachable: false };
  } finally {
    checkingHealth.value = false;
  }
}

async function loadCurrentTabHost(): Promise<void> {
  try {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    if (tab?.url) {
      currentHost.value = new URL(tab.url).hostname;
    }
  } catch {
    currentHost.value = '';
  }
}

async function hydrate(): Promise<void> {
  const [s, p, prov, hist, st] = await Promise.all([
    getSettings(),
    getPolicies(),
    getProviders(),
    getHistory(),
    getDailyStats(),
  ]);
  settings.value = s;
  policies.value = p;
  providers.value = prov;
  history.value = hist;
  stats.value = st;
  applyTheme(s.theme);
  setActiveLocale(s.locale);
}

async function handleSetOverride(value: QuickActionOverride): Promise<void> {
  settings.value = await saveSettings({ quickActionOverride: value, globalPausedUntil: null });
}

async function handleTogglePause(): Promise<void> {
  if (isPaused(settings.value)) {
    settings.value = await saveSettings({ globalPausedUntil: null });
  } else {
    settings.value = await saveSettings({ globalPausedUntil: Date.now() + 15 * 60 * 1000 });
  }
}

async function handleUpdatePolicies(next: PolicyRule[]): Promise<void> {
  policies.value = await savePolicies(next);
}

async function handleResetPolicies(): Promise<void> {
  policies.value = await resetPolicies();
}

async function handleUpdateProviders(next: AIProvider[]): Promise<void> {
  providers.value = await saveProviders(next);
}

async function handleUpdateSettings(patch: Partial<PrivaPromptSettings>): Promise<void> {
  const prevMode = settings.value.engineMode;
  const prevUrl = settings.value.backendUrl;
  settings.value = await saveSettings(patch);
  if (patch.theme) applyTheme(settings.value.theme);
  if (patch.locale) setActiveLocale(settings.value.locale);

  if (settings.value.engineMode === 'local') {
    health.value = null;
  } else if (
    (patch.engineMode && patch.engineMode !== prevMode) ||
    (patch.backendUrl !== undefined && settings.value.backendUrl !== prevUrl)
  ) {
    void refreshHealth(settings.value.backendUrl);
  }
}

async function handleClearHistory(): Promise<void> {
  await clearHistory();
  history.value = [];
  stats.value = await getDailyStats();
}

function handleExportConfig(): void {
  const payload = JSON.stringify(
    {
      version: 1,
      settings: settings.value,
      policies: policies.value,
      providers: providers.value,
    },
    null,
    2,
  );
  const blob = new Blob([payload], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'privaprompt-config.json';
  a.click();
  URL.revokeObjectURL(url);
}

async function handleImportConfig(jsonText: string): Promise<void> {
  try {
    const parsed = JSON.parse(jsonText) as {
      settings?: Partial<PrivaPromptSettings>;
      policies?: PolicyRule[];
      providers?: AIProvider[];
    };
    if (parsed.settings) {
      const { ...cleanSettings } = parsed.settings as Record<string, unknown>;
      delete cleanSettings.failMode;
      await handleUpdateSettings(cleanSettings as Partial<PrivaPromptSettings>);
    }
    if (Array.isArray(parsed.policies)) {
      policies.value = await savePolicies(parsed.policies);
    }
    if (Array.isArray(parsed.providers)) {
      providers.value = await saveProviders(parsed.providers);
    }
  } catch {
    // Ignore malformed JSON imports silently
  }
}

async function handleResetAll(): Promise<void> {
  settings.value = await resetSettings();
  policies.value = await resetPolicies();
  providers.value = await resetProviders();
  await handleClearHistory();
  applyTheme(settings.value.theme);
  setActiveLocale(settings.value.locale);
}

onMounted(async () => {
  await Promise.all([hydrate(), loadCurrentTabHost()]);
  if (settings.value.engineMode !== 'local') {
    void refreshHealth();
  }
});
</script>
