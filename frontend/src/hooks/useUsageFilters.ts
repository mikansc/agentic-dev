import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import type { AgentCallQuery, AgentCallSort, SortOrder, UsageQuery, UsageRunStatus, UsageSource, UsageState } from '../types/api';

export type UsagePeriod = '7d' | '30d' | 'month' | 'custom';

export interface UsageFilters {
  period: UsagePeriod;
  from: string;
  to: string;
  agent: string | null;
  source: UsageSource | null;
  status: UsageRunStatus[];
  /** Stage of the call list, `kind:key` (e.g. `column:doing`). */
  stage: string | null;
  /** Consumption state of the call list. */
  state: UsageState[];
  sort: AgentCallSort;
  order: SortOrder;
  /** Zero-based page of the call list. */
  page: number;
  /** An epic id, `none` for usage without an epic, or null for all. */
  epic: string | null;
  /** A repository link id, `none` for project-level planning usage, or null for all. */
  repository: string | null;
}

export const CALLS_PAGE_SIZE = 50;
export const DEFAULT_SORT: AgentCallSort = 'cost';
export const DEFAULT_ORDER: SortOrder = 'desc';
const SORTS: AgentCallSort[] = ['cost', 'tokens', 'steps', 'date'];
const STATES: UsageState[] = ['complete', 'partial', 'none'];

export const DEFAULT_PERIOD: UsagePeriod = '30d';
const PERIODS: UsagePeriod[] = ['7d', '30d', 'month', 'custom'];
const SOURCES: UsageSource[] = ['card', 'epic', 'discover', 'backend'];
const STATUSES: UsageRunStatus[] = ['success', 'failed', 'cancelled'];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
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
    const sort = params.get('sort') as AgentCallSort | null;
    const page = Number(params.get('page'));
    const epic = params.get('epic');
    const repository = params.get('repository');
    return {
      period,
      ...range,
      agent: params.get('agent'),
      source: source && SOURCES.includes(source) ? source : null,
      epic: epic && (epic === 'none' || UUID.test(epic)) ? epic : null,
      repository: repository && (repository === 'none' || UUID.test(repository)) ? repository : null,
      status: (params.get('status') ?? '').split(',').filter((s): s is UsageRunStatus => STATUSES.includes(s as UsageRunStatus)),
      stage: params.get('stage'),
      state: (params.get('state') ?? '').split(',').filter((s): s is UsageState => STATES.includes(s as UsageState)),
      sort: sort && SORTS.includes(sort) ? sort : DEFAULT_SORT,
      order: params.get('order') === 'asc' ? 'asc' : DEFAULT_ORDER,
      page: Number.isInteger(page) && page > 0 ? page : 0,
    };
  }, [params]);

  const update = useCallback(
    (patch: Partial<UsageFilters>) => {
      // Any change other than the page itself goes back to the first page.
      const next = { ...filters, page: 0, ...patch };
      const out = new URLSearchParams();
      if (next.period !== DEFAULT_PERIOD) out.set('period', next.period);
      if (next.period === 'custom') {
        out.set('from', next.from);
        out.set('to', next.to);
      }
      if (next.agent) out.set('agent', next.agent);
      if (next.source) out.set('source', next.source);
      if (next.status.length) out.set('status', next.status.join(','));
      if (next.stage) out.set('stage', next.stage);
      if (next.state.length) out.set('state', next.state.join(','));
      if (next.sort !== DEFAULT_SORT) out.set('sort', next.sort);
      if (next.order !== DEFAULT_ORDER) out.set('order', next.order);
      if (next.page > 0) out.set('page', String(next.page));
      if (next.epic) out.set('epic', next.epic);
      if (next.repository) out.set('repository', next.repository);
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
      ...(filters.epic ? { epic_id: filters.epic } : {}),
      ...(filters.repository ? { repository_id: filters.repository } : {}),
    }),
    [filters, projectId],
  );

  const callQuery = useMemo<AgentCallQuery>(() => {
    const [stageKind, ...stageKey] = (filters.stage ?? '').split(':');
    return {
      from: filters.from,
      to: filters.to,
      tz: browserTimeZone(),
      ...(filters.agent ? { agent: filters.agent } : {}),
      ...(stageKind && stageKey.length ? { stage_kind: stageKind, stage_key: stageKey.join(':') } : {}),
      ...(filters.status.length ? { status: filters.status } : {}),
      ...(filters.state.length ? { state: filters.state } : {}),
      ...(filters.repository ? { repository_id: filters.repository } : {}),
      sort: filters.sort,
      order: filters.order,
      limit: CALLS_PAGE_SIZE,
      offset: filters.page * CALLS_PAGE_SIZE,
    };
  }, [filters]);

  return { filters, query, callQuery, update };
}
