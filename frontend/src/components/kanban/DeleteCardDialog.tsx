import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { queryKeyPrefixes } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { TaskCard } from '../../types/api';
import { ConfirmDialog } from '../ui';

/** Permanent deletion of an idle Backlog card, with its runs and logs (FR-006, FR-014). */
export function DeleteCardDialog({ card, onClose, onDeleted }: { card: TaskCard; onClose: () => void; onDeleted: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteCard(card.id),
    onSuccess: () => {
      for (const [key] of queryClient.getQueriesData<TaskCard[]>({ queryKey: queryKeyPrefixes.board(card.project_id) })) {
        queryClient.setQueryData<TaskCard[]>(key, (old) => old?.filter((c) => c.id !== card.id));
      }
      onDeleted();
    },
  });

  return (
    <ConfirmDialog
      title="Excluir card"
      message={`Excluir o card "${card.title}"? Esta ação é definitiva e apaga também as execuções e os logs.`}
      confirmLabel="Excluir"
      confirmIcon={<Trash2 size={14} />}
      onConfirm={() => remove.mutate()}
      onCancel={onClose}
      pending={remove.isPending}
      danger
      error={remove.error ? errorMessage(remove.error) : null}
    />
  );
}
