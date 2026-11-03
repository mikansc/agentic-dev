import { useCallback, useEffect, useState } from 'react';

export type DecisionChoice = 'approved' | 'review';

export interface DecisionDraft {
  state: DecisionChoice;
  comment: string;
}

/** The user's choices per decision key; a key that is absent is Aprovado (FR-013). */
export type ApprovalDraft = Record<string, DecisionDraft>;

const PREFIX = (epicId: string) => `epic:${epicId}:rev:`;
export const draftKey = (epicId: string, revision: number) => `${PREFIX(epicId)}${revision}`;

function read(key: string): ApprovalDraft {
  try {
    const raw = window.localStorage.getItem(key);
    const parsed: unknown = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? (parsed as ApprovalDraft) : {};
  } catch {
    return {};
  }
}

function write(key: string, draft: ApprovalDraft) {
  try {
    if (Object.keys(draft).length === 0) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, JSON.stringify(draft));
  } catch {
    // Storage unavailable (private mode, quota): the draft lives only in memory.
  }
}

/** Drafts of other revisions of the epic: the list they were made for is gone. */
function dropStale(epicId: string, keep: string) {
  try {
    const stale: string[] = [];
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i);
      if (key && key.startsWith(PREFIX(epicId)) && key !== keep) stale.push(key);
    }
    stale.forEach((key) => window.localStorage.removeItem(key));
  } catch {
    // Ignored: see write.
  }
}

/**
 * The Aprovado / Revisar choices for the decisions of one technical revision, kept in localStorage
 * (`epic:<id>:rev:<n>`) so a reload does not lose them. A new revision starts empty and discards the
 * old drafts; `clear` discards the current one after sending.
 */
export function useApprovalDraft(epicId: string, revision: number) {
  const key = draftKey(epicId, revision);
  const [state, setState] = useState<{ key: string; draft: ApprovalDraft }>(() => ({ key, draft: read(key) }));
  const draft = state.key === key ? state.draft : read(key);

  useEffect(() => {
    dropStale(epicId, key);
    if (state.key !== key) setState({ key, draft: read(key) });
  }, [epicId, key, state.key]);

  const update = useCallback(
    (decision: string, change: Partial<DecisionDraft>) => {
      setState((prev) => {
        const base = prev.key === key ? prev.draft : read(key);
        const entry = { state: 'approved' as DecisionChoice, comment: '', ...base[decision], ...change };
        const next = { ...base };
        if (entry.state === 'approved' && !entry.comment) delete next[decision];
        else next[decision] = entry;
        write(key, next);
        return { key, draft: next };
      });
    },
    [key],
  );

  const clear = useCallback(() => {
    write(key, {});
    setState({ key, draft: {} });
  }, [key]);

  const choiceOf = (decision: string): DecisionDraft => ({ state: 'approved', comment: '', ...draft[decision] });
  const inReview = Object.entries(draft)
    .filter(([, d]) => d.state === 'review')
    .map(([k, d]) => ({ key: k, comment: d.comment.trim() || null }));

  return { draft, choiceOf, update, clear, inReview };
}
