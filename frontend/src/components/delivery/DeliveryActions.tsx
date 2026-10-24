import { Archive } from 'lucide-react';
import { useState } from 'react';
import { Button, Row } from '../../styles/ui';
import type { DeliverySummary } from '../../types/api';
import { ArchiveDialog } from './ArchiveDialog';

/** Archive / unarchive / delete actions in a delivery's header. */
export function DeliveryActions({ delivery }: { delivery: DeliverySummary }) {
  const [dialog, setDialog] = useState<'archive' | null>(null);
  const archived = delivery.archived_at !== null;

  return (
    <Row>
      {!archived && (
        <Button onClick={() => setDialog('archive')}>
          <Archive size={14} /> Arquivar
        </Button>
      )}
      {dialog === 'archive' && <ArchiveDialog delivery={delivery} onClose={() => setDialog(null)} />}
    </Row>
  );
}
