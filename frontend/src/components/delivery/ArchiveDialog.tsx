import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Archive } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Label, Muted, Row, TextArea } from '../../styles/ui';
import type { DeliverySummary } from '../../types/api';
import { Modal } from '../layout/Modal';

export const MAX_REASON = 1000;

export const BUSY_MESSAGE =
  'Há execuções de agentes em andamento. Aguarde o término ou cancele-as antes de continuar.';

/** Message for archive/delete failures; `delivery_busy` gets a plain explanation (FR-005, FR-020). */
export function actionError(error: unknown): string {
  return errorCode(error) === 'delivery_busy' ? BUSY_MESSAGE : errorMessage(error);
}

export function ArchiveDialog({
  delivery,
  onClose,
  onArchived,
}: {
  delivery: DeliverySummary;
  onClose: () => void;
  onArchived?: () => void;
}) {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const length = reason.trim().length;
  const valid = length >= 1 && length <= MAX_REASON;
  const archive = useMutation({
    mutationFn: () => api.archiveDelivery(delivery.project_id, delivery.id, reason.trim()),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(delivery.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.archivedDeliveries(delivery.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.delivery(delivery.project_id, delivery.id) });
      onArchived?.();
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid) archive.mutate();
  };

  return (
    <Modal title={`Arquivar "${delivery.title}"`} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Muted>
          A entrega sai da lista e do quadro, vai para o Arquivo e fica somente leitura. Os dados são preservados.
          <strong> O arquivamento é permanente: não é possível desarquivar depois.</strong>
        </Muted>
        <Label>
          Motivo do arquivamento
          <TextArea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
        </Label>
        <Muted aria-live="polite">
          {length}/{MAX_REASON}
        </Muted>
        {archive.error && <ErrorText role="alert">{actionError(archive.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={!valid || archive.isPending}>
            <Archive size={14} /> Arquivar
          </Button>
        </Row>
      </form>
    </Modal>
  );
}
