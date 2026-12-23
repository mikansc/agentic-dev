import { useMutation, useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { Idea, IdeaFile } from '../../types/api';
import { LOCKED_TEXT } from './useIdeaFileUpload';

const GONE_TEXT = 'Este arquivo já tinha sido excluído por outra pessoa. A ideia foi atualizada.';

/** Why a file can no longer be deleted from an idea that is not `awaiting`; null while it still can. */
export function deleteUnavailableText(status: Idea['status']): string | null {
  if (status === 'awaiting') return null;
  return LOCKED_TEXT[status === 'discarded' ? 'idea_not_refining' : 'idea_already_started'] ?? null;
}

/**
 * Takes a file out of the context of an `awaiting` idea (D3). The idea the backend answers with goes to the cache
 * (`apply`), which frees the room the file took in the limits. A file already gone (404) or an idea that started
 * meanwhile (409) is not a failure to retry: the idea is read again so the screen follows, and the reason is told.
 */
export function useIdeaFileDelete(idea: Idea, apply: (next: Idea) => void) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: (file: IdeaFile) => api.deleteIdeaFile(idea.id, file.id),
    onSuccess: (next, file) => {
      queryClient.removeQueries({ queryKey: queryKeys.ideaFile(idea.id, file.id), exact: true });
      apply(next);
    },
    onError: (error) => {
      if (isStale(error)) void queryClient.invalidateQueries({ queryKey: queryKeys.idea(idea.id) });
    },
  });

  const failure = remove.error;
  const code = errorCode(failure);
  return {
    /** Runs the delete; `settled` is called when there is nothing left to confirm: it worked, or the screen is stale. */
    remove: (file: IdeaFile, settled: () => void) =>
      remove.mutate(file, {
        onSuccess: settled,
        onError: (error) => {
          if (isStale(error)) settled();
        },
      }),
    removing: remove.isPending,
    error: failure ? (code === 'not_found' ? GONE_TEXT : (LOCKED_TEXT[code ?? ''] ?? errorMessage(failure))) : null,
    clearError: remove.reset,
  };
}

/** The file is gone or the idea started: what the person saw is out of date. */
function isStale(error: unknown): boolean {
  const code = errorCode(error);
  return code === 'not_found' || (code !== undefined && code in LOCKED_TEXT);
}
