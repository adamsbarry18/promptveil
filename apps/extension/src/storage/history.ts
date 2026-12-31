import type { ActivityEntry, DailyStats } from '@/types/storage';

export const HISTORY_STORAGE_KEY = 'pv_history';
export const STATS_STORAGE_KEY = 'pv_daily_stats';
const MAX_HISTORY_ITEMS = 200;

function todayKey(now = new Date()): string {
  return now.toISOString().slice(0, 10);
}

export async function getHistory(): Promise<ActivityEntry[]> {
  const res = await browser.storage.local.get(HISTORY_STORAGE_KEY);
  return Array.isArray(res[HISTORY_STORAGE_KEY]) ? (res[HISTORY_STORAGE_KEY] as ActivityEntry[]) : [];
}

export async function getDailyStats(): Promise<DailyStats> {
  const res = await browser.storage.local.get(STATS_STORAGE_KEY);
  const stored = res[STATS_STORAGE_KEY] as DailyStats | undefined;
  const today = todayKey();
  if (!stored || stored.date !== today) {
    return { date: today, scanned: 0, sanitized: 0, blocked: 0, alerted: 0 };
  }
  return stored;
}

/**
 * Record metadata-only shield decision (NEVER raw prompts, filenames, or secret values).
 */
export async function recordActivity(entry: Omit<ActivityEntry, 'id' | 'timestamp'>): Promise<void> {
  const [history, stats] = await Promise.all([getHistory(), getDailyStats()]);
  const nextEntry: ActivityEntry = {
    ...entry,
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    timestamp: Date.now(),
  };

  const nextHistory = [nextEntry, ...history].slice(0, MAX_HISTORY_ITEMS);
  const nextStats: DailyStats = {
    ...stats,
    scanned: stats.scanned + 1,
    sanitized: stats.sanitized + (entry.action === 'sanitize' ? 1 : 0),
    blocked: stats.blocked + (entry.action === 'block' ? 1 : 0),
    alerted: stats.alerted + (entry.action === 'alert' ? 1 : 0),
  };

  await browser.storage.local.set({
    [HISTORY_STORAGE_KEY]: nextHistory,
    [STATS_STORAGE_KEY]: nextStats,
  });
}

export async function clearHistory(): Promise<void> {
  const today = todayKey();
  await browser.storage.local.set({
    [HISTORY_STORAGE_KEY]: [],
    [STATS_STORAGE_KEY]: { date: today, scanned: 0, sanitized: 0, blocked: 0, alerted: 0 },
  });
}
