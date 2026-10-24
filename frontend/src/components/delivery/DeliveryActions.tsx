import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Archive, ArchiveRestore, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { usePermissions } from '../../hooks/usePermissions';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { DeliverySummary } from '../../types/api';
import { Modal } from '../layout/Modal';
import { ArchiveDialog } from './ArchiveDialog';
import { DeleteDialog } from './DeleteDialog';

function UnarchiveDialog({
  delivery,
  onClose,
  onUnarchived,
}: {
  delivery: DeliverySummary;
  onClose: () => void;
  onUnarchived?: (id: string) => void;
}) {
  const queryClient = useQueryClient();
  const unarchive = useMutation({
    mutationFn: () => api.unarchiveDelivery(delivery.project_id, delivery.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(delivery.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.archivedDeliveries(delivery.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.delivery(delivery.project_id, delivery.id) });
      onUnarchived?.(delivery.id);
      onClose();
    },
  });
  return (
    <Modal title={`Desarquivar "${delivery.title}"`} onClose={onClose}>
      <Muted>A entrega volta para a lista de entregas ativas na mesma fase, com as tarefas nas mesmas colunas.</Muted>
      {unarchive.error && <ErrorText role="alert">{errorMessage(unarchive.error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button onClick={onClose}>Cancelar</Button>
        <Button $variant="primary" onClick={() => unarchive.mutate()} disabled={unarchive.isPending}>
          <ArchiveRestore size={14} /> Desarquivar
        </Button>
      </Row>
    </Modal>
  );
}

/** Archive / unarchive / delete actions in a delivery's header; restricted ones follow /me permissions. */
export function DeliveryActions({
  delivery,
  onUnarchived,
  onDeleted,
}: {
  delivery: DeliverySummary;
  onUnarchived?: (id: string) => void;
  onDeleted?: () => void;
}) {
  const { can } = usePermissions();
  const [dialog, setDialog] = useState<'archive' | 'unarchive' | 'delete' | null>(null);
  const archived = delivery.archived_at !== null;
  const close = () => setDialog(null);

  return (
    <Row>
      {!archived && (
        <Button onClick={() => setDialog('archive')}>
          <Archive size={14} /> Arquivar
        </Button>
      )}
      {archived && can('delivery.unarchive') && (
        <Button onClick={() => setDialog('unarchive')}>
          <ArchiveRestore size={14} /> Desarquivar
        </Button>
      )}
      {can('delivery.delete') && (
        <Button $variant="danger" onClick={() => setDialog('delete')}>
          <Trash2 size={14} /> Excluir
        </Button>
      )}
      {dialog === 'archive' && <ArchiveDialog delivery={delivery} onClose={close} />}
      {dialog === 'unarchive' && <UnarchiveDialog delivery={delivery} onClose={close} onUnarchived={onUnarchived} />}
      {dialog === 'delete' && <DeleteDialog delivery={delivery} onClose={close} onDeleted={onDeleted} />}
    </Row>
  );
}
