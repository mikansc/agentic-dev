import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { Idea, IdeaFileInput, IdeaFileRejection } from '../../types/api';
import { checkFileName, checkFileSize, decodeUtf8, unreadableRejection, usageOf, validateContextFiles } from './ideaContextFiles';

/** Codes that say the context can no longer change: the refinement started or the idea was discarded. */
export const LOCKED_TEXT: Record<string, string> = {
  idea_already_started: 'O refinamento já começou: o contexto da ideia não pode mais ser alterado.',
  idea_not_refining: 'Esta ideia não está mais aguardando o refinamento: o contexto não pode ser alterado.',
};

interface UploadResult {
  /** The idea with the files taken, or null when nothing was sent (every file was refused here). */
  idea: Idea | null;
  rejected: IdeaFileRejection[];
}

/**
 * Attaches the Markdown files a person picked to an `awaiting` idea (D4/D5). Each file is read as strict UTF-8,
 * checked with the backend's rules (the files it refuses never leave the browser), and the ones that pass go in a
 * single POST; the refusals of both sides are gathered in `rejected`, each with its reason.
 */
export function useIdeaFileUpload(idea: Idea, apply: (next: Idea) => void) {
  const queryClient = useQueryClient();
  const [rejected, setRejected] = useState<IdeaFileRejection[]>([]);

  const upload = useMutation({
    mutationFn: async (files: File[]): Promise<UploadResult> => {
      const refused: IdeaFileRejection[] = [];
      const read: IdeaFileInput[] = [];
      for (const file of files) {
        // A name that is not Markdown is refused before its bytes are read.
        // Neither is one too big to fit in any context: its size alone tells, so it never fills the tab's memory.
        const refusedUnread = checkFileName(file.name) ?? checkFileSize(file.name, file.size);
        if (refusedUnread) {
          refused.push(refusedUnread);
          continue;
        }
        const text = decodeUtf8(await file.arrayBuffer());
        if (text === null) refused.push(unreadableRejection(file.name));
        else read.push({ name: file.name, content: text });
      }
      const { accepted, rejected: invalid } = validateContextFiles(read, usageOf(idea.context));
      refused.push(...invalid);
      if (accepted.length === 0) return { idea: null, rejected: refused };
      const added = await api.addIdeaFiles(
        idea.id,
        accepted.map(({ name, content }) => ({ name, content })),
      );
      return { idea: added.idea, rejected: [...refused, ...added.rejected] };
    },
    onMutate: () => setRejected([]),
    onSuccess: (result) => {
      if (result.idea) apply(result.idea);
      setRejected(result.rejected);
    },
    onError: (error) => {
      // The idea moved on while the files were being read: read it again so the section follows.
      if (LOCKED_TEXT[errorCode(error) ?? '']) void queryClient.invalidateQueries({ queryKey: queryKeys.idea(idea.id) });
    },
  });

  const error = upload.error ? (LOCKED_TEXT[errorCode(upload.error) ?? ''] ?? errorMessage(upload.error)) : null;
  return {
    attach: (files: File[]) => upload.mutate(files),
    attaching: upload.isPending,
    error,
    rejected,
    dismissRejected: () => setRejected([]),
  };
}

export type IdeaFileUpload = ReturnType<typeof useIdeaFileUpload>;
