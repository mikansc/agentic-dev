import { useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { queryKeyPrefixes } from '../../hooks/useWebSocket';
import { api, errorCode } from '../../services/api';
import type { ColumnKey, TaskCard } from '../../types/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { upsertBoardCard } from './CardFormDialog';

interface MoveVars {
  card: TaskCard;
  column: ColumnKey;
  force: boolean;
}

/** A move refused because the card is running, waiting for the user to confirm the interruption. */
export interface PendingInterrupt {
  card: TaskCard;
  column: ColumnKey;
}

export interface CardMoveOptions {
  /** Runs once the server accepted the move, with the card it returned. */
  onMoved?: (card: TaskCard) => void;
  /** Runs when the move failed for good, with the translated message. A refused running card is not a failure. */
  onError?: (message: string, error: unknown) => void;
}

export interface CardMove {
  /** Moves the card to the column; does nothing when it is already there. */
  move: (card: TaskCard, column: ColumnKey) => void;
  isPending: boolean;
  pendingInterrupt: PendingInterrupt | null;
  /** Sends the refused move again, now interrupting the running job. */
  confirmInterrupt: () => void;
  cancelInterrupt: () => void;
}

type BoardSnapshot = Array<[QueryKey, TaskCard[] | undefined]>;

/**
 * The move of a card to another column, shared by the drag and the move dialog (D4): optimistic update of
 * every cached board of the project, rollback on failure, and the "interrupt the running job" round trip.
 */
export function useCardMove({ onMoved, onError }: CardMoveOptions = {}): CardMove {
  const queryClient = useQueryClient();
  const [pendingInterrupt, setPendingInterrupt] = useState<PendingInterrupt | null>(null);
  // The callbacks live on the mutation, so they still run if the caller unmounts mid-request; the ref keeps
  // them current without rebuilding the mutation.
  const callbacks = useRef({ onMoved, onError });
  callbacks.current = { onMoved, onError };

  const mutation = useMutation({
    mutationFn: ({ card, column, force }: MoveVars) => api.moveCard(card.id, column, { force }),
    onMutate: ({ card, column }): { previous: BoardSnapshot } => {
      const queryKey = queryKeyPrefixes.board(card.project_id);
      const previous = queryClient.getQueriesData<TaskCard[]>({ queryKey });
      queryClient.setQueriesData<TaskCard[]>({ queryKey }, (old) =>
        old?.map((c) => (c.id === card.id ? { ...c, column } : c)),
      );
      return { previous };
    },
    onError: (err, vars, context) => {
      for (const [key, data] of context?.previous ?? []) queryClient.setQueryData(key, data);
      if (errorCode(err) === 'job_running') {
        if (!vars.force) setPendingInterrupt({ card: vars.card, column: vars.column });
        return;
      }
      callbacks.current.onError?.(dispatchErrorMessage(err), err);
    },
    onSuccess: (card) => {
      upsertBoardCard(queryClient, card);
      callbacks.current.onMoved?.(card);
    },
  });

  return {
    move: (card, column) => {
      if (card.column === column) return;
      mutation.mutate({ card, column, force: false });
    },
    isPending: mutation.isPending,
    pendingInterrupt,
    confirmInterrupt: () => {
      if (!pendingInterrupt) return;
      setPendingInterrupt(null);
      mutation.mutate({ ...pendingInterrupt, force: true });
    },
    cancelInterrupt: () => setPendingInterrupt(null),
  };
}
