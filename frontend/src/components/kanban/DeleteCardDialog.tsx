import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Row } from '../../styles/ui';
import type { TaskCard } from '../../types/api';
import { Modal } from '../layout/Modal';

/** Permanent deletion of an idle Backlog card, with its runs and logs (FR-006, FR-014). */
export function DeleteCardDialog({ card, onClose, onDeleted }: { card: TaskCard; onClose: () => void; onDeleted: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteCard(card.id),
    onSuccess: () => {
      for (const [key] of queryClient.getQueriesData<TaskCard[]>({ queryKey: ['board', card.project_id] })) {
        queryClient.setQueryData<TaskCard[]>(key, (old) => old?.filter((c) => c.id !== card.id));
      }
      onDeleted();
    },
  });

  return (
    <Modal title="Excluir card" onClose={onClose}>
      <p style={{ margin: 0 }}>
        Excluir o card &quot;{card.title}&quot;? Esta ação é definitiva e apaga também as execuções e os logs.
      </p>
      {remove.error && <ErrorText role="alert">{errorMessage(remove.error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button $variant="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
          <Trash2 size={14} /> Excluir
        </Button>
      </Row>
    </Modal>
  );
}
