import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** One epic, kept fresh by EPIC_UPDATED and CARD_UPDATED (useWebSocket). */
export function useEpic(projectId: string, epicId: string) {
  return useQuery({ queryKey: queryKeys.epic(projectId, epicId), queryFn: () => api.getEpic(projectId, epicId) });
}
