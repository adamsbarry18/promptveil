<template>
  <div class="space-y-2.5">
    <!-- Search + New Rule Bar -->
    <div class="flex items-center gap-2">
      <input
        v-model="query"
        type="search"
        :placeholder="t('rules.searchPlaceholder')"
        class="flex-1 rounded-lg border border-[var(--pv-border)] bg-[var(--pv-surface)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] placeholder:text-[var(--pv-text-dim)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <PvButton variant="primary" size="xs" @click="showCreate = !showCreate">
        <PlusIcon class="h-3.5 w-3.5" />
        <span>{{ t('rules.newRule') }}</span>
      </PvButton>
    </div>

    <!-- Create Custom Rule Form -->
    <PvCard v-if="showCreate" class="space-y-2 !border-[var(--pv-primary)]/40">
      <input
        v-model="newName"
        type="text"
        :placeholder="t('rules.namePlaceholder')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <input
        v-model="newWords"
        type="text"
        :placeholder="t('rules.bannedWordsHint')"
        class="w-full rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2.5 py-1.5 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
      />
      <div class="flex items-center gap-2">
        <select
          v-model="newAction"
          class="rounded-lg border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2 py-1 text-xs text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
        >
          <option value="block">{{ t('rules.actionBlock') }}</option>
          <option value="sanitize">{{ t('rules.actionSanitize') }}</option>
          <option value="alert">{{ t('rules.actionAlert') }}</option>
        </select>
        <div class="ml-auto flex gap-1.5">
          <PvButton variant="ghost" size="xs" @click="showCreate = false">{{ t('rules.cancel') }}</PvButton>
          <PvButton variant="primary" size="xs" :disabled="!newName.trim()" @click="createCustomRule">
            {{ t('rules.addRule') }}
          </PvButton>
        </div>
      </div>
    </PvCard>

    <!-- Rules List -->
    <div v-if="filteredPolicies.length === 0" class="py-6 text-center text-xs text-[var(--pv-text-muted)]">
      {{ t('rules.empty') }}
    </div>

    <div v-else class="space-y-1.5">
      <PvCard v-for="rule in filteredPolicies" :key="rule.id" class="!p-2.5">
        <div class="flex items-center justify-between gap-2">
          <button
            type="button"
            class="flex-1 min-w-0 text-left"
            @click="expandedId = expandedId === rule.id ? null : rule.id"
          >
            <div class="flex items-center gap-1.5">
              <span class="truncate text-xs font-semibold text-[var(--pv-text-strong)]">
                {{ presetName(rule.id, rule.name) }}
              </span>
              <ChevronDownIcon
                class="h-3.5 w-3.5 shrink-0 text-[var(--pv-text-dim)] transition-transform"
                :class="expandedId === rule.id ? 'rotate-180' : ''"
              />
            </div>
            <p class="truncate text-[10px] text-[var(--pv-text-muted)]">
              {{
                rule.entities.length > 0
                  ? rule.entities.map(entityLabel).join(', ')
                  : rule.description || t('rules.bannedWords')
              }}
            </p>
          </button>

          <button type="button" class="shrink-0" @click="cycleAction(rule)">
            <PvBadge :tone="rule.action">{{ actionLabel(rule.action) }}</PvBadge>
          </button>

          <PvSwitch
            :model-value="rule.enabled"
            size="xs"
            @update:model-value="(val) => toggleEnabled(rule, val)"
          />
        </div>

        <!-- Expanded Detail Editor -->
        <div v-if="expandedId === rule.id" class="mt-2.5 space-y-2 border-t border-[var(--pv-border)] pt-2.5">
          <!-- Banned words -->
          <div>
            <p class="mb-1 text-[10px] font-semibold uppercase tracking-wide text-[var(--pv-text-muted)]">
              {{ t('rules.bannedWords') }}
            </p>
            <div v-if="rule.bannedWords.length > 0" class="mb-1.5 flex flex-wrap gap-1">
              <span
                v-for="word in rule.bannedWords"
                :key="word"
                class="inline-flex items-center gap-1 rounded-md bg-[var(--pv-surface-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--pv-text)]"
              >
                {{ word }}
                <button type="button" class="hover:text-[var(--pv-block)]" @click="removeWord(rule, word)">×</button>
              </span>
            </div>
            <div class="flex gap-1.5">
              <input
                v-model="wordDraft"
                type="text"
                placeholder="ex: ProjectApollo"
                class="flex-1 rounded-md border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2 py-1 font-mono text-[11px] text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
                @keyup.enter="addWord(rule)"
              />
              <PvButton variant="secondary" size="xs" @click="addWord(rule)">{{ t('rules.add') }}</PvButton>
            </div>
          </div>

          <!-- Regex patterns -->
          <div>
            <p class="mb-1 text-[10px] font-semibold uppercase tracking-wide text-[var(--pv-text-muted)]">
              {{ t('rules.regexPatterns') }}
            </p>
            <div v-if="rule.regexPatterns.length > 0" class="mb-1.5 flex flex-wrap gap-1">
              <span
                v-for="pat in rule.regexPatterns"
                :key="pat"
                class="inline-flex items-center gap-1 rounded-md bg-[var(--pv-surface-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--pv-accent)]"
              >
                {{ pat }}
                <button type="button" class="hover:text-[var(--pv-block)]" @click="removeRegex(rule, pat)">×</button>
              </span>
            </div>
            <div class="flex gap-1.5">
              <input
                v-model="regexDraft"
                type="text"
                placeholder="ex: PRV-\d{5}"
                class="flex-1 rounded-md border border-[var(--pv-border)] bg-[var(--pv-bg)] px-2 py-1 font-mono text-[11px] text-[var(--pv-text-strong)] focus:border-[var(--pv-primary)] focus:outline-none"
                @keyup.enter="addRegex(rule)"
              />
              <PvButton variant="secondary" size="xs" @click="addRegex(rule)">{{ t('rules.add') }}</PvButton>
            </div>
            <p v-if="regexError" class="mt-1 text-[10px] text-[var(--pv-block)]">{{ regexError }}</p>
          </div>

          <div v-if="rule.isCustom" class="flex justify-end pt-1">
            <PvButton variant="danger" size="xs" @click="deleteRule(rule.id)">
              <Trash2Icon class="h-3 w-3" />
              <span>{{ t('rules.delete') }}</span>
            </PvButton>
          </div>
        </div>
      </PvCard>
    </div>

    <div class="flex justify-end pt-1">
      <PvButton variant="ghost" size="xs" @click="emit('reset')">
        {{ t('rules.reset') }}
      </PvButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { ChevronDownIcon, PlusIcon, Trash2Icon } from 'lucide-vue-next';
import { actionLabel, entityLabel, presetName, t } from '@/locales';
import type { PolicyAction, PolicyRule } from '@/types/policy';
import PvBadge from '@/components/ui/PvBadge.vue';
import PvButton from '@/components/ui/PvButton.vue';
import PvCard from '@/components/ui/PvCard.vue';
import PvSwitch from '@/components/ui/PvSwitch.vue';

const props = defineProps<{
  policies: PolicyRule[];
}>();

const emit = defineEmits<{
  update: [policies: PolicyRule[]];
  reset: [];
}>();

const query = ref('');
const expandedId = ref<string | null>(null);
const showCreate = ref(false);
const newName = ref('');
const newWords = ref('');
const newAction = ref<PolicyAction>('sanitize');
const wordDraft = ref('');
const regexDraft = ref('');
const regexError = ref('');

const filteredPolicies = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return props.policies;
  return props.policies.filter(
    (p) =>
      p.name.toLowerCase().includes(q) ||
      presetName(p.id, p.name).toLowerCase().includes(q) ||
      p.description.toLowerCase().includes(q) ||
      p.entities.some(
        (e) => e.toLowerCase().includes(q) || entityLabel(e).toLowerCase().includes(q),
      ),
  );
});

const ACTION_ORDER: PolicyAction[] = ['block', 'sanitize', 'alert'];

function patchRule(id: string, updater: (rule: PolicyRule) => PolicyRule): void {
  emit(
    'update',
    props.policies.map((r) => (r.id === id ? updater(r) : r)),
  );
}

function toggleEnabled(rule: PolicyRule, enabled: boolean): void {
  patchRule(rule.id, (r) => ({ ...r, enabled }));
}

function cycleAction(rule: PolicyRule): void {
  const next = ACTION_ORDER[(ACTION_ORDER.indexOf(rule.action) + 1) % ACTION_ORDER.length] ?? 'sanitize';
  patchRule(rule.id, (r) => ({ ...r, action: next }));
}

function addWord(rule: PolicyRule): void {
  const word = wordDraft.value.trim();
  if (!word || rule.bannedWords.includes(word)) return;
  patchRule(rule.id, (r) => ({ ...r, bannedWords: [...r.bannedWords, word] }));
  wordDraft.value = '';
}

function removeWord(rule: PolicyRule, word: string): void {
  patchRule(rule.id, (r) => ({ ...r, bannedWords: r.bannedWords.filter((w) => w !== word) }));
}

function addRegex(rule: PolicyRule): void {
  const pattern = regexDraft.value.trim();
  if (!pattern) return;
  try {
    new RegExp(pattern);
  } catch {
    regexError.value = t('rules.invalidRegex');
    return;
  }
  regexError.value = '';
  if (rule.regexPatterns.includes(pattern)) return;
  patchRule(rule.id, (r) => ({ ...r, regexPatterns: [...r.regexPatterns, pattern] }));
  regexDraft.value = '';
}

function removeRegex(rule: PolicyRule, pattern: string): void {
  patchRule(rule.id, (r) => ({ ...r, regexPatterns: r.regexPatterns.filter((p) => p !== pattern) }));
}

function deleteRule(id: string): void {
  emit(
    'update',
    props.policies.filter((r) => r.id !== id),
  );
  if (expandedId.value === id) expandedId.value = null;
}

function createCustomRule(): void {
  const name = newName.value.trim();
  if (!name) return;
  const words = newWords.value
    .split(',')
    .map((w) => w.trim())
    .filter(Boolean);
  const created: PolicyRule = {
    id: `custom-${Date.now()}`,
    name,
    description: 'Custom local rule',
    dataCategory: 'business_information',
    severity: 'high',
    action: newAction.value,
    enabled: true,
    entities: [],
    bannedWords: words,
    regexPatterns: [],
    appliedLanguages: null,
    isCustom: true,
  };
  emit('update', [created, ...props.policies]);
  newName.value = '';
  newWords.value = '';
  showCreate.value = false;
  expandedId.value = created.id;
}
</script>
