import { Archive, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { usePermissions } from '../../hooks/usePermissions';
import { Button, Row } from '../../styles/ui';
import type { Epic, EpicSummary } from '../../types/api';
import { ArchiveDialog } from './ArchiveDialog';
import { DeleteDialog } from './DeleteDialog';

export const ARCHIVE_IN_REVIEW_TEXT = 'Produto em revisão: confirme o PRD novo antes de arquivar o épico.';

/** Archive and delete actions in an epic's header; archiving is permanent, delete follows /me permissions.
 * Archiving waits while the product is in review: the reopened conversation would be left without its epic. */
export function EpicActions({
  epic,
  onDeleted,
}: {
  epic: EpicSummary & Partial<Pick<Epic, 'product_in_review'>>;
  onDeleted?: () => void;
}) {
  const { can } = usePermissions();
  const [dialog, setDialog] = useState<'archive' | 'delete' | null>(null);
  const archived = epic.archived_at !== null;
  const close = () => setDialog(null);

  return (
    <Row>
      {!archived && (
        <Button
          onClick={() => setDialog('archive')}
          disabled={epic.product_in_review}
          title={epic.product_in_review ? ARCHIVE_IN_REVIEW_TEXT : undefined}
        >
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
