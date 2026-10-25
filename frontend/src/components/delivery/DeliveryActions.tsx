import { Archive, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { usePermissions } from '../../hooks/usePermissions';
import { Button, Row } from '../../styles/ui';
import type { DeliverySummary } from '../../types/api';
import { ArchiveDialog } from './ArchiveDialog';
import { DeleteDialog } from './DeleteDialog';

/** Archive and delete actions in a delivery's header; archiving is permanent, delete follows /me permissions. */
export function DeliveryActions({
  delivery,
  onDeleted,
}: {
  delivery: DeliverySummary;
  onDeleted?: () => void;
}) {
  const { can } = usePermissions();
  const [dialog, setDialog] = useState<'archive' | 'delete' | null>(null);
  const archived = delivery.archived_at !== null;
  const close = () => setDialog(null);

  return (
    <Row>
      {!archived && (
        <Button onClick={() => setDialog('archive')}>
          <Archive size={14} /> Arquivar
        </Button>
      )}
      {can('delivery.delete') && (
        <Button $variant="danger" onClick={() => setDialog('delete')}>
          <Trash2 size={14} /> Excluir
        </Button>
      )}
      {dialog === 'archive' && <ArchiveDialog delivery={delivery} onClose={close} />}
      {dialog === 'delete' && <DeleteDialog delivery={delivery} onClose={close} onDeleted={onDeleted} />}
    </Row>
  );
}
