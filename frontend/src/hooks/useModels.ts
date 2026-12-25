import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** Registered execution harnesses from GET /harnesses (metadata & validation rules). */
export function useHarnesses() {
  return useQuery({ queryKey: queryKeys.harnesses, queryFn: api.listHarnesses, staleTime: Infinity });
}

/** The instance's model catalog, by title. */
export function useModels() {
  return useQuery({ queryKey: queryKeys.models, queryFn: api.listModels });
}

/** Provider profiles for the model form. They need `settings.manage`, so the query stays off for everyone else. */
export function useProviderProfiles(enabled: boolean) {
  return useQuery({ queryKey: queryKeys.providerProfiles, queryFn: api.listProviderProfiles, enabled });
}

/** After a catalog write. The settings area has no project socket, so AGENTS_CHANGED does not refresh these here. */
export function invalidateModelQueries(client: QueryClient): void {
  for (const queryKey of [queryKeys.models, ['agents'], ['pipeline'], ['boardPipeline'], ['cardChain']]) {
    void client.invalidateQueries({ queryKey });
  }
}

/** MCP operations an agent can select, by group, and the always-blocked ones (GET /agent-actions). */
export function useAgentActions() {
  return useQuery({ queryKey: queryKeys.agentActions, queryFn: api.getAgentActions, staleTime: Infinity });
}
