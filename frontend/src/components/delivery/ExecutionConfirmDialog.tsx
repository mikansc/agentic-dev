import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { ExecutionPreview } from '../../types/api';
import { Modal } from '../layout/Modal';

export const executionMessage = ({ board, card_count }: ExecutionPreview) =>
  `${card_count === 1 ? 'O card será criado' : `Os ${card_count} cards serão criados`} no quadro '${board.name}'.`;

/** Asked before a delivery enters Execution: where its cards will be created (feature 026, FR-034). */
export function ExecutionConfirmDialog({
  preview,
  pending,
  error,
  onConfirm,
  onCancel,
}: {
  preview: ExecutionPreview;
  pending?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal title="Ir para Execução" onClose={onCancel}>
      <p style={{ margin: 0 }}>{executionMessage(preview)}</p>
      <Muted>O quadro padrão do projeto recebe os cards das entregas. Para usar outro, torne-o padrão antes.</Muted>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="button" $variant="primary" onClick={onConfirm} disabled={pending}>
          Ir para Execução
        </Button>
      </Row>
    </Modal>
  );
}
