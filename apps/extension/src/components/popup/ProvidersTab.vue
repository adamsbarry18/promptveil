<template>
  <div class="space-y-2.5">
    <div class="flex justify-end">
      <PvButton variant="primary" size="xs" @click="showAdd = !showAdd">
        <PlusIcon class="h-3.5 w-3.5" />
        <span>{{ t('providers.addProvider') }}</span>
      </PvButton>
    </div>

    <PvCard v-if="showAdd" class="space-y-2 !border-[var(--pv-primary)]/40">
      <input
        v-model="draftName"
        type="text"
        :placeholder="t('providers.namePlaceholder')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <input
        v-model="draftDomain"
        type="text"
        :placeholder="t('providers.domainPlaceholder')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <input
        v-model="draftUrlPattern"
        type="text"
        :placeholder="t('providers.urlPatternPlaceholder')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <input
        v-model="draftPromptPath"
        type="text"
        :placeholder="t('providers.promptPathPlaceholder')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <div class="flex justify-end gap-1.5">
        <PvButton variant="ghost" size="xs" @click="showAdd = false">{{ t('rules.cancel') }}</PvButton>
        <PvButton
          variant="primary"
          size="xs"
          :disabled="!draftName.trim() || !draftDomain.trim()"
          @click="addProvider"
        >
          {{ t('providers.save') }}
        </PvButton>
      </div>
    </PvCard>

    <div class="space-y-2">
      <PvCard v-for="provider in providers" :key="provider.id" class="!p-3">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <div class="flex items-center gap-1.5">
              <span class="text-xs font-bold text-[var(--pv-text-strong)]">{{ provider.name }}</span>
              <PvBadge v-if="provider.isCustom" tone="accent">{{ t('providers.custom') }}</PvBadge>
              <span v-else class="text-[10px] text-[var(--pv-text-dim)]">{{ provider.vendor }}</span>
            </div>
            <div class="mt-1 flex flex-wrap gap-1">
              <span
                v-for="domain in provider.domains"
                :key="domain"
                class="rounded bg-[var(--pv-surface-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--pv-text-muted)]"
              >
                {{ domain }}
              </span>
            </div>
          </div>

          <PvSwitch
            :model-value="provider.enabled"
            size="sm"
            @update:model-value="(val) => patchProvider(provider.id, { enabled: val })"
          />
        </div>

        <div class="mt-2.5 flex items-center justify-between border-t border-[var(--pv-border)] pt-2">
          <div class="flex items-center gap-4">
            <label class="flex items-center gap-1.5 text-[11px] text-[var(--pv-text)]">
              <PvSwitch
                :model-value="provider.promptProtection"
                :disabled="!provider.enabled"
                size="xs"
                @update:model-value="(val) => patchProvider(provider.id, { promptProtection: val })"
              />
              <span>{{ t('providers.prompts') }}</span>
            </label>
            <label class="flex items-center gap-1.5 text-[11px] text-[var(--pv-text)]">
              <PvSwitch
                :model-value="provider.fileProtection"
                :disabled="!provider.enabled"
                size="xs"
                @update:model-value="(val) => patchProvider(provider.id, { fileProtection: val })"
              />
              <span>{{ t('providers.files') }}</span>
            </label>
          </div>

          <PvButton
            v-if="provider.isCustom"
            variant="danger"
            size="xs"
            @click="removeProvider(provider.id)"
          >
            {{ t('providers.remove') }}
          </PvButton>
        </div>
      </PvCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { PlusIcon } from 'lucide-vue-next';
import { t } from '@/locales';
import type { AIProvider } from '@/types/provider';
import { normalizeDomain } from '@/utils/domains';
import PvBadge from '@/components/ui/PvBadge.vue';
import PvButton from '@/components/ui/PvButton.vue';
import PvCard from '@/components/ui/PvCard.vue';
import PvSwitch from '@/components/ui/PvSwitch.vue';

const props = defineProps<{
  providers: AIProvider[];
}>();

const emit = defineEmits<{
  update: [providers: AIProvider[]];
}>();

const showAdd = ref(false);
const draftName = ref('');
const draftDomain = ref('');
const draftUrlPattern = ref('/api/chat');
const draftPromptPath = ref('prompt');

function patchProvider(id: string, patch: Partial<AIProvider>): void {
  emit(
    'update',
    props.providers.map((p) => (p.id === id ? { ...p, ...patch } : p)),
  );
}

function removeProvider(id: string): void {
  emit(
    'update',
    props.providers.filter((p) => p.id !== id),
  );
}

function addProvider(): void {
  const name = draftName.value.trim();
  const domain = normalizeDomain(draftDomain.value);
  if (!name || !domain) return;

  const created: AIProvider = {
    id: `custom-${Date.now()}`,
    name,
    vendor: 'Custom',
    domains: [domain],
    enabled: true,
    promptProtection: true,
    fileProtection: true,
    isCustom: true,
    requestConfigs: [
      {
        name: 'default',
        urlPattern: draftUrlPattern.value.trim() || '/api/chat',
        promptPath: draftPromptPath.value.trim() || 'prompt',
        fileUploadSelectors: ['input[type="file"]'],
      },
    ],
  };

  emit('update', [...props.providers, created]);
  draftName.value = '';
  draftDomain.value = '';
  showAdd.value = false;
}
</script>
