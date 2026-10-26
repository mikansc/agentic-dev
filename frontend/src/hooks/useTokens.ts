import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import type { PersonalTokenCreate } from '../types/api';
import { queryKeys } from './useWebSocket';

/** The current user's personal access tokens (every state), newest first. */
export function useTokens() {
  return useQuery({ queryKey: queryKeys.tokens, queryFn: api.listTokens });
}

export function useCreateToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PersonalTokenCreate) => api.createToken(body),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.tokens }),
  });
}

export function useRevokeToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.revokeToken(id),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.tokens }),
  });
}
