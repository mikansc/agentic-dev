import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** The global repository template catalog (RF-01, D5). */
export function useRepoTemplates() {
  return useQuery({ queryKey: queryKeys.repoTemplates, queryFn: api.listRepoTemplates });
}
