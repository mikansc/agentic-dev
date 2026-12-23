import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useEffectEvent, useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode } from '../../services/api';
import type { Idea } from '../../types/api';

/** Codes that say the text can no longer be edited: the refinement started or the idea was discarded. */
const LOCKED_CODES = ['idea_already_started', 'idea_not_refining'];

type SaveResult = { kind: 'saved'; idea: Idea } | { kind: 'conflict'; latest: Idea } | { kind: 'moved'; latest: Idea };

/**
 * The inline edit of an `awaiting` idea's text (D6/D10). The draft is written over the revision and text read
 * when the edit began; a 409 `idea_changed` reads the idea again and either adopts the new revision without a
 * word (the text is still the one the draft started from) or keeps the draft and shows the text now stored.
 */
export function useIdeaTextEdit(ideaId: string, idea: Idea | undefined, apply: (next: Idea) => void) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [base, setBase] = useState({ revision: 0, text: '' });
  // The text stored by someone else, while the draft still carries the editor's own words.
  const [conflictText, setConflictText] = useState<string | null>(null);
  // The revision kept moving with the text untouched after the one silent resend: adopted, the editor saves again.
  const [moved, setMoved] = useState(false);
  // The draft of an edit cut short because the idea left `awaiting`: kept to read, never saved.
  const [lostDraft, setLostDraft] = useState<string | null>(null);

  const lose = (unsaved: string) => {
    setLostDraft(unsaved);
    setEditing(false);
    setConflictText(null);
    setMoved(false);
  };

  const save = useMutation({
    mutationFn: async (text: string): Promise<SaveResult> => {
      let revision = base.revision;
      for (let silent = 0; ; silent += 1) {
        try {
          return { kind: 'saved', idea: await api.updateIdeaText(ideaId, text, revision) };
        } catch (error) {
          if (errorCode(error) !== 'idea_changed') throw error;
          const latest = await api.getIdea(ideaId);
          // One silent resend when only the revision moved (the text is still the one the draft started from).
          if (latest.status !== 'awaiting' || latest.initial_text !== base.text) {
            return { kind: 'conflict', latest };
          }
          if (silent >= 1) return { kind: 'moved', latest };
          revision = latest.context_revision;
        }
      }
    },
    onSuccess: (result) => {
      apply(result.kind === 'saved' ? result.idea : result.latest);
      setMoved(result.kind === 'moved');
      if (result.kind === 'saved') {
        setEditing(false);
        setConflictText(null);
      } else if (result.latest.status !== 'awaiting') {
        lose(draft);
      } else {
        setBase({ revision: result.latest.context_revision, text: result.latest.initial_text });
        setConflictText(result.kind === 'conflict' ? result.latest.initial_text : null);
      }
    },
    onError: (error) => {
      const code = errorCode(error);
      if (code && LOCKED_CODES.includes(code)) {
        lose(draft);
        void queryClient.invalidateQueries({ queryKey: queryKeys.idea(ideaId) });
      }
    },
  });

  // Another participant started or discarded the idea while this one was typing: keep the draft to read.
  const leaveEditing = useEffectEvent(() => {
    if (editing) lose(draft);
  });
  const status = idea?.status;
  useEffect(() => {
    if (status && status !== 'awaiting') leaveEditing();
  }, [status]);

  return {
    editing,
    draft,
    setDraft,
    conflictText,
    moved,
    lostDraft,
    saving: save.isPending,
    error: editing ? save.error : null,
    start: () => {
      if (!idea) return;
      save.reset();
      setDraft(idea.initial_text);
      setBase({ revision: idea.context_revision, text: idea.initial_text });
      setConflictText(null);
      setMoved(false);
      setLostDraft(null);
      setEditing(true);
    },
    cancel: () => {
      save.reset();
      setEditing(false);
      setConflictText(null);
      setMoved(false);
    },
    save: () => save.mutate(draft.trim()),
    dismissLost: () => setLostDraft(null),
  };
}

export type IdeaTextEdit = ReturnType<typeof useIdeaTextEdit>;
