import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** The instance's provider profiles, by name; `enabled` is off for who cannot manage settings (the API refuses them). */
export function useProviderProfiles(enabled = true) {
  return useQuery({ queryKey: queryKeys.providerProfiles, queryFn: api.listProviderProfiles, enabled });
}

export function invalidateProviderProfiles(client: QueryClient): void {
  void client.invalidateQueries({ queryKey: queryKeys.providerProfiles });
}
