import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { CloneConfirmation, CloneMachineOption } from '../../types/api';
import { Modal } from '../layout/Modal';

export const CLONE_MODAL_TITLE = 'Clonar o repositório?';

const Machines = styled.fieldset`
  border: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  legend { font-size: 13px; margin-bottom: ${({ theme }) => theme.space(2)}; }
  label {
    display: flex;
    align-items: flex-start;
    gap: ${({ theme }) => theme.space(2)};
    padding: ${({ theme }) => theme.space(2)};
    border: 1px solid ${({ theme }) => theme.colors.border};
    border-radius: ${({ theme }) => theme.radii.sm};
    font-size: 13px;
    cursor: pointer;
  }
  label > span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
`;

const Path = styled.code`
  word-break: break-all;
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** "1 de 2 vagas ocupadas": the occupation the pre-selection is based on (RF-06). */
export function occupationText(machine: CloneMachineOption): string {
  return `${machine.slot_jobs} de ${machine.max_parallel} vagas ocupadas`;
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
  const confirm = useMutation({
    mutationFn: () => api.confirmClone(projectId, confirmation.request_id, selected),
    onSuccess: answered,
  });
  const refuse = useMutation({
    mutationFn: () => api.refuseClone(projectId, confirmation.request_id),
    onSuccess: answered,
  });
  const pending = confirm.isPending || refuse.isPending;
  const error = confirm.error ?? refuse.error;
  const machines = confirmation.machines;
  const [only] = machines;
  return (
    <Modal title={CLONE_MODAL_TITLE} onClose={onClose}>
      <Muted style={{ fontSize: 13 }}>
        Os cards deste projeto aguardam o clone de <strong>{confirmation.repo}</strong>, que não está em nenhuma das suas
        máquinas online. Eles começam sozinhos quando o clone terminar.
      </Muted>
      {machines.length > 1 && (
        // More than one machine online: the user picks, the least busy pre-selected (RF-06).
        <Machines>
          <legend>Escolha a máquina que vai clonar:</legend>
          {machines.map((machine) => (
            <label key={machine.runner_id}>
              <input
                type="radio"
                name="clone-machine"
                value={machine.runner_id}
                checked={selected === machine.runner_id}
                onChange={() => setSelected(machine.runner_id)}
              />
              <span>
                <strong>{machine.runner_name}</strong>
                <Path>{pathOf(machine)}</Path>
                <Muted>{occupationText(machine)}</Muted>
              </span>
            </label>
          ))}
        </Machines>
      )}
      {machines.length === 1 && only && (
        // A single machine: only the confirmation (RF-07).
        <Muted style={{ fontSize: 13 }} data-testid="clone-single-machine">
          O clone vai para <strong>{only.runner_name}</strong>, em <Path>{pathOf(only)}</Path>.
        </Muted>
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
