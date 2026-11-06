import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** Total consumption of one epic (tokens and US$), over its whole history; `enabled` is off for archived epics. */
export function useEpicUsage(projectId: string, epicId: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.epicUsage(projectId, epicId),
    queryFn: () => api.getEpicUsage(projectId, epicId),
    enabled,
  });
}
