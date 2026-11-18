import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, RefreshCw } from 'lucide-react';
import { useId } from 'react';
import styled from 'styled-components';
import { applyCloneState, queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted } from '../../styles/ui';
import type { MachineClone, Project } from '../../types/api';

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  padding-top: ${({ theme }) => theme.space(3)};
  margin-top: ${({ theme }) => theme.space(3)};
  border-top: 1px solid ${({ theme }) => theme.colors.border};
  max-width: 640px;
  h3 { margin: 0; font-size: 14px; }
  ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: ${({ theme }) => theme.space(2)}; }
`;

const Machine = styled.li`
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(2)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  font-size: 13px;
  > div { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  strong { font-size: 14px; }
  code { word-break: break-all; color: ${({ theme }) => theme.colors.textMuted}; }
  progress { width: 160px; }
`;

const Actions = styled.span`
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: ${({ theme }) => theme.space(1)};
`;

const Notice = styled.span`
  color: ${({ theme }) => theme.colors.warning};
`;

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'];

/** `1,2 GB` style size, in base 1024. */
export function formatBytes(value: number): string {
  let size = value;
  let unit = 0;
  while (size >= 1024 && unit < UNITS.length - 1) {
    size /= 1024;
    unit += 1;
  }
  const digits = unit === 0 || size >= 10 ? 0 : 1;
  return `${size.toLocaleString('pt-BR', { maximumFractionDigits: digits })} ${UNITS[unit]}`;
}

function isActive(machine: MachineClone): boolean {
  return machine.clone?.status === 'pending' || machine.clone?.status === 'cloning';
}

/** Labels of the runner's failure categories (RF-18); any other category reads as "outro". */
const FAILURE_LABELS: Record<string, string> = {
  auth_permission: 'autenticação ou permissão',
  repo_not_found: 'repositório inexistente',
  network: 'rede',
  no_space: 'falta de espaço',
  destination_conflict: 'destino em conflito',
  runner_offline: 'máquina desconectada',
  runner_disconnected: 'máquina desconectada',
};

export const RESCAN_LABEL = 'Verificar agora';
export const RESCAN_SENT_TEXT = 'A máquina está verificando a pasta raiz: um clone feito à mão aparece aqui em instantes.';

export function failureLabel(category: string | null): string {
  return (category && FAILURE_LABELS[category]) || 'outro';
}

/** The row's status: ready, cloning with phase and percentage, failed with its category, or not cloned. */
export function cloneStatusText(machine: MachineClone): string {
  if (machine.cloned) return 'Pronto';
  const clone = machine.clone;
  if (clone && isActive(machine)) {
    if (clone.status === 'pending') return 'Clonando: aguardando a máquina';
    const percent = clone.percent === null ? '' : ` ${clone.percent}%`;
    return `Clonando: ${clone.phase ?? 'iniciando'}${percent}`;
  }
  if (clone?.status === 'awaiting_confirmation') return 'Aguardando sua confirmação para clonar';
  if (clone?.status === 'cancelled') return 'Clone cancelado: a máquina desconectou antes da confirmação';
  if (clone?.status === 'failed') return `Erro: ${failureLabel(clone.category)}`;
  return 'Não clonado';
}

/**
 * Informative warnings about the clone's checkout at the last measurement (RF-29): local changes, another branch
 * than the project's default or a detached HEAD. Jobs run in their own worktrees, so nothing is blocked.
 */
export function checkoutWarnings(machine: MachineClone, defaultBranch: string): string[] {
  if (!machine.cloned) return [];
  const warnings: string[] = [];
  if (machine.dirty) warnings.push('O clone tem mudanças locais.');
  if (machine.off_default_branch) {
    warnings.push(
      machine.branch
        ? `O clone está no branch ${machine.branch}, fora do branch padrão (${defaultBranch}).`
        : `O clone está com HEAD desanexado, fora do branch padrão (${defaultBranch}).`,
    );
  }
  return warnings;
}

function MachineRow({ project, machine }: { project: Project; machine: MachineClone }) {
  const queryClient = useQueryClient();
  const clone = useMutation({
    mutationFn: () => api.cloneProject(project.id, machine.runner_id),
    onSuccess: (row) => applyCloneState(queryClient, project.id, row),
  });
  // The machine answers with RUNNER_REPOS: a clone made by hand reaches the row as CLONE_STATE (RF-26, RF-27).
  const rescan = useMutation({ mutationFn: () => api.rescanMachine(project.id, machine.runner_id) });
  const cloning = isActive(machine);
  const failed = !machine.cloned && !cloning && machine.clone?.status === 'failed' ? machine.clone.message : null;
  const warnings = checkoutWarnings(machine, project.default_branch);
  return (
    <Machine aria-label={machine.runner_name}>
      <div>
        <strong>
          {machine.runner_name} {!machine.online && <Muted>(offline)</Muted>}
        </strong>
        <code>{machine.path ?? 'pasta raiz desconhecida'}</code>
        <span>{cloneStatusText(machine)}</span>
        {cloning && machine.clone?.percent !== null && machine.clone?.percent !== undefined && (
          <progress max={100} value={machine.clone.percent} aria-label={`Progresso do clone em ${machine.runner_name}`} />
        )}
        {machine.cloned && machine.size_bytes !== null && (
          <Muted>
            {formatBytes(machine.size_bytes)}
            {machine.measured_at && ` em disco, medido em ${new Date(machine.measured_at).toLocaleString('pt-BR')}`}
          </Muted>
        )}
        {warnings.length > 0 && (
          <Notice role="note">
            {warnings.join(' ')} Os cards rodam normalmente, em worktrees próprias.
          </Notice>
        )}
        {failed && <ErrorText>{failed}</ErrorText>}
        {!machine.online && !machine.cloned && <Muted>Ligue o runner dessa máquina para clonar o projeto.</Muted>}
        {clone.error && <ErrorText role="alert">{errorMessage(clone.error)}</ErrorText>}
        {rescan.isSuccess && !machine.cloned && <Muted role="status">{RESCAN_SENT_TEXT}</Muted>}
        {rescan.error && <ErrorText role="alert">{errorMessage(rescan.error)}</ErrorText>}
      </div>
      {machine.online && !machine.cloned && !cloning && (
        <Actions>
          {machine.can_clone && (
            <Button type="button" disabled={clone.isPending} onClick={() => clone.mutate()}>
              <Download size={14} aria-hidden /> Clonar
            </Button>
          )}
          <Button type="button" disabled={rescan.isPending} onClick={() => rescan.mutate()}>
            <RefreshCw size={14} aria-hidden /> {RESCAN_LABEL}
          </Button>
        </Actions>
      )}
    </Machine>
  );
}

/**
 * One row per machine of the current user (epic 3a00a718, D12): `<root>/<repo>`, status, progress, size and the
 * checkout warnings.
 * "Clonar" appears only on an online machine without the clone, never to reclone (RF-10, RF-11); "Verificar agora"
 * next to it recognizes a clone made by hand without waiting for the runner's 60 s scan (RF-26).
 */
export function ProjectMachines({ project }: { project: Project }) {
  const headingId = useId();
  const machines = useQuery({
    queryKey: queryKeys.projectClones(project.id),
    queryFn: () => api.getProjectClones(project.id),
  });
  return (
    <Section aria-labelledby={headingId}>
      <h3 id={headingId}>Máquinas</h3>
      {machines.error && <ErrorText role="alert">{errorMessage(machines.error)}</ErrorText>}
      {machines.data?.length === 0 && (
        <Muted>Nenhuma máquina sua conectou ainda. Instale e inicie o runner para clonar o projeto.</Muted>
      )}
      {machines.data && machines.data.length > 0 && (
        <ul>
          {machines.data.map((machine) => (
            <MachineRow key={machine.runner_id} project={project} machine={machine} />
          ))}
        </ul>
      )}
    </Section>
  );
}
