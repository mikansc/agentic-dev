import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** Instance-wide settings in effect. Only this tab changes them, by writing the response to the cache. */
export function useAppSettings() {
  return useQuery({ queryKey: queryKeys.appSettings, queryFn: api.getSettings, staleTime: Infinity });
}
