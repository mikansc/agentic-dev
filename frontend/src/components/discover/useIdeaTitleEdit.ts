import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorField, errorMessage } from '../../services/api';
import type { Idea } from '../../types/api';
import { MAX_IDEA_TITLE_LENGTH, normalizeIdeaTitle, titleLength } from './ideaState';

/** Whether the title can still be renamed: only while the idea is `awaiting` or `refining`. */
export const canEditTitle = (idea: Idea | undefined): boolean =>
  idea?.status === 'awaiting' || idea?.status === 'refining';

/** Why the title can be saved or not, from the draft as typed. */
export type TitleProblem = 'empty' | 'too_long' | null;

export function titleProblem(draft: string): TitleProblem {
  const length = titleLength(normalizeIdeaTitle(draft));
  if (length === 0) return 'empty';
  return length > MAX_IDEA_TITLE_LENGTH ? 'too_long' : null;
}

/**
 * The inline edit of the idea's title (D5). The title the editor read is pinned when the edit begins and goes
 * with the save as `expected_title`; a 409 `idea_title_changed` keeps the draft, shows the title now stored and
 * adopts it as the new base, so saving again replaces it. An idea that is no longer open (`closed`, `discarded`,
 * or a 409 `idea_not_refining`) ends the edit and keeps the draft to read; `awaiting` → `refining` does not.
 */
export function useIdeaTitleEdit(ideaId: string, idea: Idea | undefined, apply: (next: Idea) => void) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [base, setBase] = useState('');
  // The title stored by someone else, while the draft still carries the editor's own words.
  const [conflictTitle, setConflictTitle] = useState<string | null>(null);
  // The draft of an edit cut short because the idea is over: kept to read, never saved.
  const [lostDraft, setLostDraft] = useState<string | null>(null);
  // Held from the click until the answer: `disabled` only lands after the next render, a double click is faster.
  const sending = useRef(false);

  const lose = (unsaved: string) => {
    setLostDraft(unsaved);
    setEditing(false);
    setConflictTitle(null);
  };

  const save = useMutation({
    mutationFn: (title: string) => api.updateIdeaTitle(ideaId, title, base),
    onSuccess: (saved) => {
      apply(saved);
      setEditing(false);
      setConflictTitle(null);
    },
    onError: (error) => {
      const code = errorCode(error);
      if (code === 'idea_title_changed') {
        const current = errorField<string>(error, 'current_title');
        if (typeof current === 'string') {
          setBase(current);
          setConflictTitle(current);
        } else {
          void queryClient.invalidateQueries({ queryKey: queryKeys.idea(ideaId) });
        }
      } else if (code === 'idea_not_refining') {
        lose(draft);
        void queryClient.invalidateQueries({ queryKey: queryKeys.idea(ideaId) });
      }
    },
    onSettled: () => {
      sending.current = false;
    },
  });

  // Another participant closed or discarded the idea while this one was typing: keep the draft to read.
  const leaveEditing = useEffectEvent(() => {
    if (editing) lose(draft);
  });
  const status = idea?.status;
  useEffect(() => {
    if (status === 'closed' || status === 'discarded') leaveEditing();
  }, [status]);

  const failure = save.error;
  const conflict = failure && errorCode(failure) === 'idea_title_changed' && conflictTitle !== null;

  return {
    editing,
    draft,
    setDraft,
    conflictTitle,
    lostDraft,
    saving: save.isPending,
    problem: titleProblem(draft),
    /** The message of the last failed save, unless it was the conflict (shown as its own notice). */
    error: editing && failure && !conflict && errorCode(failure) !== 'idea_not_refining' ? errorMessage(failure) : null,
    start: () => {
      if (!idea || !canEditTitle(idea)) return;
      save.reset();
      sending.current = false;
      setDraft(idea.title);
      setBase(idea.title);
      setConflictTitle(null);
      setLostDraft(null);
      setEditing(true);
    },
    cancel: () => {
      save.reset();
      setEditing(false);
      setConflictTitle(null);
    },
    save: () => {
      if (sending.current || titleProblem(draft)) return;
      sending.current = true;
      save.mutate(normalizeIdeaTitle(draft));
    },
    dismissLost: () => setLostDraft(null),
  };
}

export type IdeaTitleEdit = ReturnType<typeof useIdeaTitleEdit>;
