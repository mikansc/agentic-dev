import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import type { RepoTemplateCreate, RepoTemplateUpdate } from '../types/api';
import { queryKeys } from './useWebSocket';

/**
 * The global repository template catalog (RF-01, D5).
 *
 * Same policy as `RepoPicker`: no automatic retry, with a manual retry action
 * next to the error (D14).
 */
export function useRepoTemplates() {
  return useQuery({ queryKey: queryKeys.repoTemplates, queryFn: api.listRepoTemplates, retry: false });
}

/** Every write refreshes the catalog shared by the management and creation tabs (D16). */
function invalidateRepoTemplates(client: QueryClient): void {
  void client.invalidateQueries({ queryKey: queryKeys.repoTemplates });
}

/** Adds a template to the global catalog (RF-03, D16). */
export function useCreateRepoTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: RepoTemplateCreate) => api.createRepoTemplate(body),
    onSuccess: () => invalidateRepoTemplates(client),
  });
}

/** Updates an existing template; the caller omits `name` for the protected built-in (D12, D16). */
export function useUpdateRepoTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: RepoTemplateUpdate }) => api.updateRepoTemplate(id, body),
    onSuccess: () => invalidateRepoTemplates(client),
  });
}

/** Deletes a custom template; the built-in blank is protected by the API (D12, D16). */
export function useDeleteRepoTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteRepoTemplate(id),
    onSuccess: () => invalidateRepoTemplates(client),
  });
}
