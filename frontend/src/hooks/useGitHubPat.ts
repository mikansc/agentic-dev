import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** The user's personal GitHub token metadata; never the stored value (D2). */
export function useGitHubPat() {
  return useQuery({ queryKey: queryKeys.githubPat, queryFn: api.getGitHubPat });
}

export function useSaveGitHubPat() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => api.saveGitHubPat({ token }),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.githubPat }),
  });
}

export function useDeleteGitHubPat() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.deleteGitHubPat(),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.githubPat }),
  });
}
