import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import type { EpicSummary } from '../types/api';
import { queryKeys } from './useWebSocket';

export interface UsageEpicOption {
  id: string;
  title: string;
  archived: boolean;
}

/** Epics of the project for the usage filter: the active ones, then the archived (feature: consumo por épico). */
export function useUsageEpics(projectId: string): UsageEpicOption[] {
  const active = useQuery({ queryKey: queryKeys.epics(projectId), queryFn: () => api.listEpics(projectId) });
  const archived = useQuery({
    queryKey: queryKeys.archivedEpics(projectId),
    queryFn: () => api.listArchivedEpics(projectId),
  });
  const option = (epic: EpicSummary, isArchived: boolean): UsageEpicOption => ({
    id: epic.id,
    title: epic.title,
    archived: isArchived,
  });
  return [...(active.data ?? []).map((e) => option(e, false)), ...(archived.data ?? []).map((e) => option(e, true))];
}
