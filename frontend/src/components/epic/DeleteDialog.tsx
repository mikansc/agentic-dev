import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { EpicSummary } from '../../types/api';
import { Modal } from '../layout/Modal';
import { actionError } from './ArchiveDialog';

/** Permanent deletion, confirmed by typing the epic title (FR-018). */
export function DeleteDialog({
  epic,
  onClose,
  onDeleted,
}: {
  epic: EpicSummary;
  onClose: () => void;
  onDeleted?: () => void;
}) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState('');
  const matches = typed.trim() === epic.title.trim();
  const remove = useMutation({
    mutationFn: () => api.deleteEpic(epic.project_id, epic.id, typed),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: queryKeys.epic(epic.project_id, epic.id) });
      queryClient.removeQueries({ queryKey: queryKeys.epicReport(epic.project_id, epic.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.epics(epic.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.archivedEpics(epic.project_id) });
      onDeleted?.();
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (matches) remove.mutate();
  };

  return (
    <Modal title={`Excluir "${epic.title}"`} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <ErrorText as="p">
          A exclusão é permanente: o épico, seu épico técnico, cards, execuções e logs serão apagados e não poderão ser
          recuperados.
        </ErrorText>
        <Label>
          Digite o título do épico para confirmar
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={epic.title} autoFocus />
        </Label>
        <Muted>{epic.title}</Muted>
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
