import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { Epic } from '../../types/api';
import { ConfirmDialog, Label, Muted, TextArea } from '../ui';

export const COMPLEMENT_OBJECTIVE_MAX = 2000;

const ERROR_TEXT: Record<string, string> = {
  validation_error: 'Informe o objetivo da rodada, com até 2000 caracteres.',
  epic_state: 'O épico não aceita uma rodada complementar agora: verifique o status, as decisões e os jobs em andamento.',
  round_open: 'Já existe uma rodada do refinamento técnico aberta.',
  turn_in_progress: 'O agente ainda está respondendo. Aguarde o fim do turno.',
  product_in_review: 'O produto do épico está em revisão: confirme o PRD novo antes de continuar.',
  runner_offline: 'Runner offline: conecte um runner ao projeto para continuar.',
  round_not_open: 'O refinamento técnico ainda não começou.',
};

function complementError(error: unknown): string {
  const code = errorCode(error);
  return (code && ERROR_TEXT[code]) || errorMessage(error);
}

/** Opens a complement round: the objective is mandatory, and existing decisions stay as they are. */
export function ComplementDialog({
  epic,
  onClose,
  onOpened,
}: {
  epic: Epic;
  onClose: () => void;
  onOpened: (next: Epic) => void;
}) {
  const queryClient = useQueryClient();
  const [objective, setObjective] = useState('');
  const length = objective.trim().length;
  const valid = length >= 1 && length <= COMPLEMENT_OBJECTIVE_MAX;
  const open = useMutation({
    mutationFn: () => api.complementTechnical(epic.project_id, epic.id, objective.trim()),
    onSuccess: (next) => {
      onOpened(next);
      if (epic.technical_conversation_id) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.idea(epic.technical_conversation_id) });
      }
      onClose();
    },
  });
  return (
    <ConfirmDialog
      title="Nova rodada complementar"
      message="A rodada acrescenta decisões sem reabrir as aprovadas. Diga ao agente o que ela precisa cobrir."
      confirmLabel="Abrir rodada"
      pending={!valid || open.isPending}
      error={open.error ? complementError(open.error) : null}
      onConfirm={() => open.mutate()}
      onCancel={onClose}
    >
      <Label>
        Objetivo da rodada
        <TextArea rows={4} value={objective} onChange={(e) => setObjective(e.target.value)} autoFocus />
      </Label>
      <Muted aria-live="polite">
        {valid ? `${length}/${COMPLEMENT_OBJECTIVE_MAX}` : 'Informe o objetivo da rodada (1 a 2000 caracteres).'}
      </Muted>
    </ConfirmDialog>
  );
}
