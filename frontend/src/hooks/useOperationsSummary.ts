import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** How often the shell's operating picture refreshes; aligned with the runners poll (feature 037). */
export const OPERATIONS_REFETCH_MS = 10_000;

/** The local timezone, so "tokens today" means the user's today, not UTC's. */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
}

/** The shell operating picture: jobs running/queued/failed, tokens today and recent activity (feature 037). */
export function useOperationsSummary(projectId?: string) {
  return useQuery({
    queryKey: queryKeys.operationsSummary(projectId),
    queryFn: () => api.getOperationsSummary(projectId, browserTimeZone()),
    refetchInterval: OPERATIONS_REFETCH_MS,
  });
}
