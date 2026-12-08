import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import type { EpicSummary } from '../../types/api';
import { ErrorText, Muted, TypedConfirmDialog } from '../ui';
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
  const remove = useMutation({
    mutationFn: (typed: string) => api.deleteEpic(epic.project_id, epic.id, typed),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: queryKeys.epic(epic.project_id, epic.id) });
      queryClient.removeQueries({ queryKey: queryKeys.epicReport(epic.project_id, epic.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.epics(epic.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.archivedEpics(epic.project_id) });
      onDeleted?.();
      onClose();
    },
  });

  return (
    <TypedConfirmDialog
      title={`Excluir "${epic.title}"`}
      expectedText={epic.title}
      inputLabel="Digite o título do épico para confirmar"
      confirmLabel="Excluir definitivamente"
      confirmIcon={<Trash2 size={14} aria-hidden />}
      pending={remove.isPending}
      error={remove.error ? actionError(remove.error) : null}
      onConfirm={(typed) => remove.mutate(typed)}
      onCancel={onClose}
    >
      <ErrorText as="p">
        A exclusão é permanente: o épico, seu épico técnico, cards, execuções e logs serão apagados e não poderão ser
        recuperados.
      </ErrorText>
      <Muted>{epic.title}</Muted>
    </TypedConfirmDialog>
  );
}
