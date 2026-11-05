import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** The instance's model catalog, by title. */
export function useModels() {
  return useQuery({ queryKey: queryKeys.models, queryFn: api.listModels });
}
