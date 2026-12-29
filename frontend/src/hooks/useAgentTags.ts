import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import type { AgentTagCreate, AgentTagUpdate } from '../types/api';
import { queryKeys } from './useWebSocket';

/** The global agent tag catalog, alphabetical, with the usage counts (epic b88e5fc2, D3). */
export function useAgentTags() {
  return useQuery({ queryKey: queryKeys.agentTags, queryFn: api.listAgentTags });
}

/** Every write refreshes the catalog: the counts of the other tags may have changed too. */
function invalidateAgentTags(client: QueryClient): void {
  void client.invalidateQueries({ queryKey: queryKeys.agentTags });
}

export function useCreateAgentTag() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentTagCreate) => api.createAgentTag(body),
    onSuccess: () => invalidateAgentTags(client),
  });
}

export function useUpdateAgentTag() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: AgentTagUpdate }) => api.updateAgentTag(id, body),
    onSuccess: () => invalidateAgentTags(client),
  });
}

/** `confirm` unlinks the agents of a tag in use; without it the API answers 409 `tag_in_use` with the impact. */
export function useDeleteAgentTag() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, confirm }: { id: string; confirm: boolean }) => api.deleteAgentTag(id, confirm),
    onSuccess: () => invalidateAgentTags(client),
  });
}
