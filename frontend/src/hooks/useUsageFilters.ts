import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import type { UsageQuery, UsageRunStatus, UsageSource } from '../types/api';

export type UsagePeriod = '7d' | '30d' | 'month' | 'custom';

export interface UsageFilters {
  period: UsagePeriod;
  from: string;
  to: string;
  agent: string | null;
  source: UsageSource | null;
  status: UsageRunStatus[];
}

export const DEFAULT_PERIOD: UsagePeriod = '30d';
const PERIODS: UsagePeriod[] = ['7d', '30d', 'month', 'custom'];
const SOURCES: UsageSource[] = ['card', 'stage', 'discover'];
const STATUSES: UsageRunStatus[] = ['success', 'failed', 'cancelled'];
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** `YYYY-MM-DD` of a date in the browser's time zone. */
export function localDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** The days a period covers, ending today. */
export function periodRange(period: Exclude<UsagePeriod, 'custom'>, today = new Date()): { from: string; to: string } {
  const start = new Date(today);
  if (period === 'month') start.setDate(1);
  else start.setDate(start.getDate() - (period === '7d' ? 6 : 29));
  return { from: localDate(start), to: localDate(today) };
}

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** Filters of the project's usage tab, kept in the query string so a copied link shows the same view. */
export function useUsageFilters(projectId: string) {
  const [params, setParams] = useSearchParams();

  const filters = useMemo<UsageFilters>(() => {
    const raw = params.get('period') as UsagePeriod | null;
    const from = params.get('from') ?? '';
    const to = params.get('to') ?? '';
    const custom = raw === 'custom' && DATE.test(from) && DATE.test(to);
    const period: UsagePeriod = custom ? 'custom' : raw && PERIODS.includes(raw) && raw !== 'custom' ? raw : DEFAULT_PERIOD;
    const range = custom ? { from, to } : periodRange(period as Exclude<UsagePeriod, 'custom'>);
    const source = params.get('source') as UsageSource | null;
    return {
      period,
      ...range,
      agent: params.get('agent'),
      source: source && SOURCES.includes(source) ? source : null,
      status: (params.get('status') ?? '').split(',').filter((s): s is UsageRunStatus => STATUSES.includes(s as UsageRunStatus)),
    };
  }, [params]);

  const update = useCallback(
    (patch: Partial<UsageFilters>) => {
      const next = { ...filters, ...patch };
      const out = new URLSearchParams();
      if (next.period !== DEFAULT_PERIOD) out.set('period', next.period);
      if (next.period === 'custom') {
        out.set('from', next.from);
        out.set('to', next.to);
      }
      if (next.agent) out.set('agent', next.agent);
      if (next.source) out.set('source', next.source);
      if (next.status.length) out.set('status', next.status.join(','));
      setParams(out, { replace: true });
    },
    [filters, setParams],
  );

  const query = useMemo<UsageQuery>(
    () => ({
      from: filters.from,
      to: filters.to,
      tz: browserTimeZone(),
      project_id: projectId,
      ...(filters.agent ? { agent: filters.agent } : {}),
      ...(filters.source ? { source: filters.source } : {}),
      ...(filters.status.length ? { status: filters.status } : {}),
    }),
    [filters, projectId],
  );

  return { filters, query, update };
}
