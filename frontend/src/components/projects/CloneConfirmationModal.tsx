import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { CloneConfirmation, CloneMachineOption } from '../../types/api';
import { Button, ChoiceCard, ErrorText, Fieldset, InlineCode, Modal, Muted, PlainList, Row, Text } from '../ui';

export const CLONE_MODAL_TITLE = 'Clonar o repositório?';
export const CLONE_BATCH_MODAL_TITLE = 'Clonar os repositórios?';

/** "1 de 2 vagas ocupadas" (with optional missing count in multi-repo batches, D14). */
export function occupationText(machine: CloneMachineOption): string {
  const slots = `${machine.slot_jobs} de ${machine.max_parallel} vagas ocupadas`;
  if (machine.missing === undefined) return slots;
  const missingText = machine.missing === 1 ? '1 repositório faltante' : `${machine.missing} repositórios faltantes`;
  return `${missingText} · ${slots}`;
}

function pathOf(machine: CloneMachineOption | undefined): string {
  return machine?.path ?? 'pasta raiz desconhecida';
}

interface DialogProps {
  projectId: string;
  confirmation: CloneConfirmation;
  onClose: () => void;
}

function CloneConfirmationDialog({ projectId, confirmation, onClose }: DialogProps) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState(confirmation.runner_id);
  // The request is answered: the modal closes here; CLONE_REQUEST_STATE closes it in the other tabs (D9).
  const answered = () => queryClient.setQueryData(queryKeys.pendingClone(projectId), null);
  const actionId = confirmation.batch_id ?? confirmation.request_id;
  const confirm = useMutation({
    mutationFn: () => api.confirmClone(projectId, actionId, selected),
    onSuccess: answered,
  });
  const refuse = useMutation({
    mutationFn: () => api.refuseClone(projectId, actionId),
    onSuccess: answered,
  });
  const pending = confirm.isPending || refuse.isPending;
  const error = confirm.error ?? refuse.error;
  const machines = confirmation.machines;
  const repos = confirmation.repositories ?? [];
  const isBatch = repos.length > 1;
  const [only] = machines;
  return (
    <Modal title={isBatch ? CLONE_BATCH_MODAL_TITLE : CLONE_MODAL_TITLE} onClose={onClose}>
      {isBatch ? (
        <>
          <Text $size="md" $tone="muted">
            O planejamento deste projeto aguarda o clone de {repos.length} repositórios faltantes. Ele começa sozinho
            quando todos terminarem.
          </Text>
          <PlainList $bullets aria-label="Repositórios faltantes">
            {repos.map((repo) => (
              <li key={repo.repository_id}>
                <strong>{repo.label}</strong>
                {repo.repo ? ` (${repo.repo})` : ''}
              </li>
            ))}
          </PlainList>
        </>
      ) : (
        <Text $size="md" $tone="muted">
          Os cards deste projeto aguardam o clone de <strong>{confirmation.repo}</strong>, que não está em nenhuma das suas
          máquinas online. Eles começam sozinhos quando o clone terminar.
        </Text>
      )}
      {machines.length > 1 && (
        // More than one machine online: the user picks, the least busy pre-selected (RF-06).
        <Fieldset>
          <legend>Escolha a máquina que vai clonar:</legend>
          {machines.map((machine) => (
            <ChoiceCard
              key={machine.runner_id}
              type="button"
              aria-pressed={selected === machine.runner_id}
              $selected={selected === machine.runner_id}
              onClick={() => setSelected(machine.runner_id)}
            >
              <strong>{machine.runner_name}</strong>
              {!isBatch && <InlineCode $breakAll>{pathOf(machine)}</InlineCode>}
              <Muted>{occupationText(machine)}</Muted>
            </ChoiceCard>
          ))}
        </Fieldset>
      )}
      {machines.length === 1 && only && (
        // A single machine: only the confirmation (RF-07).
        <Text $size="md" $tone="muted" data-testid="clone-single-machine">
          {isBatch ? (
            <>
              Os clones faltantes vão para <strong>{only.runner_name}</strong>
              {only.missing !== undefined ? ` (${only.missing} faltantes)` : ''}.
            </>
          ) : (
            <>
              O clone vai para <strong>{only.runner_name}</strong>, em <InlineCode $breakAll>{pathOf(only)}</InlineCode>.
            </>
          )}
        </Text>
      )}
      {machines.length === 0 && (
        <ErrorText role="status">Nenhuma máquina sua está online para clonar agora. Ligue o runner e tente de novo.</ErrorText>
      )}
      {error && <ErrorText role="alert">{errorMessage(error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" $variant="danger" onClick={() => refuse.mutate()} disabled={pending}>
          Recusar
        </Button>
        <Button type="button" $variant="primary" onClick={() => confirm.mutate()} disabled={pending || !selected}>
          Clonar
        </Button>
      </Row>
    </Modal>
  );
}

interface Props {
  projectId: string;
  /** The request whose modal this tab closed without answering: it stays closed until reopened (`onReopen`). */
  dismissed: string | null;
  onDismiss: (requestId: string) => void;
}

/**
 * The global confirmation of a clone a card asked for (epic 3a00a718, D9, D12), in the project's layout: it opens in
 * every tab of the requester, from the GET on load and from CLONE_REQUEST_STATE, and the first answer wins. Nothing is
 * cloned before "Clonar" (RF-09); "Recusar" fails the waiting cards (RF-08).
 */
export function CloneConfirmationModal({ projectId, dismissed, onDismiss }: Props) {
  const pending = useQuery({
    queryKey: queryKeys.pendingClone(projectId),
    queryFn: () => api.getPendingClone(projectId),
  });
  const confirmation = pending.data;
  if (!confirmation || confirmation.request_id === dismissed) return null;
  return (
    <CloneConfirmationDialog
      // A new request (or new machines) starts from its own pre-selection.
      key={`${confirmation.request_id}:${confirmation.runner_id ?? ''}`}
      projectId={projectId}
      confirmation={confirmation}
      onClose={() => onDismiss(confirmation.request_id)}
    />
  );
}
