import { useMutation, useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { Idea, IdeaLinkInput } from '../../types/api';
import { LOCKED_TEXT } from './useIdeaFileUpload';

/**
 * Adds and removes the reference links of an `awaiting` idea (D5). The backend is the authority of the rules
 * (address, title, description, duplicates, limit): its reason reaches the person as it came. The idea it answers
 * with goes to `apply`; when the idea moved on (started, discarded) or the link is already gone, the idea is read
 * again so the section follows.
 */
export function useIdeaLinks(idea: Idea, apply: (next: Idea) => void) {
  const queryClient = useQueryClient();
  const refreshWhenStale = (error: unknown) => {
    const code = errorCode(error) ?? '';
    if (LOCKED_TEXT[code] || code === 'not_found') {
      void queryClient.invalidateQueries({ queryKey: queryKeys.idea(idea.id) });
    }
  };
  const reason = (error: unknown) => (error ? (LOCKED_TEXT[errorCode(error) ?? ''] ?? errorMessage(error)) : null);

  const add = useMutation({
    mutationFn: (input: IdeaLinkInput) => api.addIdeaLink(idea.id, input),
    onSuccess: apply,
    onError: refreshWhenStale,
  });
  const remove = useMutation({
    mutationFn: (linkId: string) => api.removeIdeaLink(idea.id, linkId),
    onSuccess: apply,
    onError: refreshWhenStale,
  });

  return {
    add: add.mutate,
    adding: add.isPending,
    addError: reason(add.error),
    resetAdd: add.reset,
    remove: remove.mutate,
    removing: remove.isPending,
    removeError: reason(remove.error),
    resetRemove: remove.reset,
  };
}
