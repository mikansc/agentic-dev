import { Archive, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { usePermissions } from '../../hooks/usePermissions';
import { Button, Row } from '../../styles/ui';
import type { EpicSummary } from '../../types/api';
import { ArchiveDialog } from './ArchiveDialog';
import { DeleteDialog } from './DeleteDialog';

/** Archive and delete actions in an epic's header; archiving is permanent, delete follows /me permissions. */
export function EpicActions({
  epic,
  onDeleted,
}: {
  epic: EpicSummary;
  onDeleted?: () => void;
}) {
  const { can } = usePermissions();
  const [dialog, setDialog] = useState<'archive' | 'delete' | null>(null);
  const archived = epic.archived_at !== null;
  const close = () => setDialog(null);

  return (
    <Row>
      {!archived && (
        <Button onClick={() => setDialog('archive')}>
          <Archive size={14} /> Arquivar
        </Button>
      )}
      {can('epic.delete') && (
        <Button $variant="danger" onClick={() => setDialog('delete')}>
          <Trash2 size={14} /> Excluir
        </Button>
      )}
      {dialog === 'archive' && <ArchiveDialog epic={epic} onClose={close} />}
      {dialog === 'delete' && <DeleteDialog epic={epic} onClose={close} onDeleted={onDeleted} />}
    </Row>
  );
}
