import type { ReactNode } from 'react';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import { Modal } from '../layout/Modal';

interface Props {
  title: string;
  message: ReactNode;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
  pending?: boolean;
  danger?: boolean;
  error?: string | null;
}

/** Asks for an explicit yes before an action that cannot be undone. */
export function ConfirmDialog({ title, message, confirmLabel, onConfirm, onCancel, pending, danger, error }: Props) {
  return (
    <Modal title={title} onClose={onCancel}>
      <Muted style={{ fontSize: 13 }}>{message}</Muted>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="button" $variant={danger ? 'danger' : 'primary'} onClick={onConfirm} disabled={pending}>
          {confirmLabel}
        </Button>
      </Row>
    </Modal>
  );
}
