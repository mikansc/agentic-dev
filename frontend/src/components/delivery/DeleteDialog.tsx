import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { DeliverySummary } from '../../types/api';
import { Modal } from '../layout/Modal';
import { actionError } from './ArchiveDialog';

/** Permanent deletion, confirmed by typing the delivery title (FR-018). */
export function DeleteDialog({
  delivery,
  onClose,
  onDeleted,
}: {
  delivery: DeliverySummary;
  onClose: () => void;
  onDeleted?: () => void;
}) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState('');
  const matches = typed.trim() === delivery.title.trim();
  const remove = useMutation({
    mutationFn: () => api.deleteDelivery(delivery.project_id, delivery.id, typed),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: queryKeys.delivery(delivery.project_id, delivery.id) });
      queryClient.removeQueries({ queryKey: queryKeys.deliveryReport(delivery.project_id, delivery.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(delivery.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.archivedDeliveries(delivery.project_id) });
      onDeleted?.();
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (matches) remove.mutate();
  };

  return (
    <Modal title={`Excluir "${delivery.title}"`} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <ErrorText as="p">
          A exclusão é permanente: a entrega, suas etapas, tarefas, execuções e logs serão apagados e não poderão ser
          recuperados.
        </ErrorText>
        <Label>
          Digite o título da entrega para confirmar
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={delivery.title} autoFocus />
        </Label>
        <Muted>{delivery.title}</Muted>
        {remove.error && <ErrorText role="alert">{actionError(remove.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="danger" type="submit" disabled={!matches || remove.isPending}>
            <Trash2 size={14} /> Excluir definitivamente
          </Button>
        </Row>
      </form>
    </Modal>
  );
}
