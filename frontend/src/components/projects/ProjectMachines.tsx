import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, RefreshCw, Trash2 } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import styled from 'styled-components';
import { applyCloneState, queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted } from '../../styles/ui';
import type { CloneRemovalReason, MachineClone, Project } from '../../types/api';
import { formatBytes } from '../../utils/formatBytes';
import { DeleteCloneModal } from './DeleteCloneModal';

export { formatBytes };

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

const REMOVAL_REASONS: Record<CloneRemovalReason, string> = {
  missing: 'a pasta não foi encontrada',
  invalid_git: 'a pasta não é um repositório git válido',
  origin_mismatch: 'o repositório da pasta não corresponde ao projeto',
};

/** The warning of a clone whose folder was removed or invalidated outside the platform (D6). */
export function removalWarning(machine: MachineClone): string | null {
  if (!machine.removed_externally_at) return null;
  const when = new Date(machine.removed_externally_at).toLocaleString('pt-BR');
  const reason = machine.removal_reason ? REMOVAL_REASONS[machine.removal_reason] : 'a pasta foi removida';
  return (
    `A pasta do clone foi removida ou invalidada externamente em ${when}: ${reason}. ` +
    'O projeto não está mais clonado nesta máquina; a próxima ação que precise do código pedirá confirmação de clone.'
  );
}

/** Total size of the clone and the worktrees measured on the machine (D5). */
export function cloneSizeText(machine: MachineClone): string | null {
  if (machine.size_bytes === null) return null;
  const worktrees = machine.worktrees_size_bytes;
  if (worktrees === null || worktrees === undefined || worktrees === 0) return `${formatBytes(machine.size_bytes)} em disco`;
  return `${formatBytes(machine.size_bytes)} em disco (${formatBytes(worktrees)} em worktrees)`;
}

/** `<repo>` of `<root>/<repo>`; fallback for a backend that does not send `repo_name` yet (D12). */
export function repoNameFromPath(path: string | null): string | null {
  if (!path) return null;
  const name = path.replace(/[\\/]+$/, '').split(/[\\/]/).at(-1);
  return name || null;
}

/** `<repo>` of the repository URL; fallback for a backend that does not send `repo_name` yet (D12). */
export function repoNameFromUrl(repoUrl: string): string | null {
  const name = repoUrl.trim().replace(/[\\/]+$/, '').split(/[\\/:]/).at(-1)?.replace(/\.git$/, '');
  return name || null;
}

function expectedRepoName(project: Project, machine: MachineClone): string | null {
  return machine.repo_name ?? repoNameFromPath(machine.path) ?? repoNameFromUrl(project.repo_url);
}

/** One "Verificar agora" per online machine when the screen opens (D5), never again for the same machine. */
function useRescanOnOpen(projectId: string, machines: MachineClone[] | undefined): void {
  const requested = useRef(new Set<string>());
  useEffect(() => {
    requested.current.clear();
  }, [projectId]);
  useEffect(() => {
    for (const machine of machines ?? []) {
      if (!machine.online || requested.current.has(machine.runner_id)) continue;
      requested.current.add(machine.runner_id);
      void api.rescanMachine(projectId, machine.runner_id).catch(() => undefined);
    }
  }, [projectId, machines]);
}

function MachineRow({ project, machine }: { project: Project; machine: MachineClone }) {
  const queryClient = useQueryClient();
  const [deleting, setDeleting] = useState(false);
  const clone = useMutation({
    mutationFn: () => api.cloneProject(project.id, machine.runner_id),
    onSuccess: (row) => applyCloneState(queryClient, project.id, row),
  });
  // The machine answers with RUNNER_REPOS: a clone made by hand reaches the row as CLONE_STATE (RF-26, RF-27).
  const rescan = useMutation({ mutationFn: () => api.rescanMachine(project.id, machine.runner_id) });
  const cloning = isActive(machine);
  const failed = !machine.cloned && !cloning && machine.clone?.status === 'failed' ? machine.clone.message : null;
  const warnings = checkoutWarnings(machine, project.default_branch);
  const removal = removalWarning(machine);
  const size = cloneSizeText(machine);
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
        {machine.cloned && size && (
          <Muted>
            {size}
            {machine.measured_at && `, medido em ${new Date(machine.measured_at).toLocaleString('pt-BR')}`}
          </Muted>
        )}
        {removal && <Notice role="note">{removal}</Notice>}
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
        {machine.online && machine.cloned && !machine.can_delete && (
          <Muted>Atualize o runner desta máquina para excluir o clone.</Muted>
        )}
      </div>
      {machine.online && !cloning && (
        <Actions>
          {machine.can_clone && (
            <Button type="button" disabled={clone.isPending} onClick={() => clone.mutate()}>
              <Download size={14} aria-hidden /> Clonar
            </Button>
          )}
          <Button type="button" disabled={rescan.isPending} onClick={() => rescan.mutate()}>
            <RefreshCw size={14} aria-hidden /> {RESCAN_LABEL}
          </Button>
          {machine.can_delete && (
            <Button type="button" $variant="danger" onClick={() => setDeleting(true)}>
              <Trash2 size={14} aria-hidden /> Excluir clone
            </Button>
          )}
        </Actions>
      )}
      {deleting && (
        <DeleteCloneModal
          target={{
            projectId: project.id,
            runnerId: machine.runner_id,
            runnerName: machine.runner_name,
            repoName: expectedRepoName(project, machine),
            path: machine.path,
          }}
          onClose={() => setDeleting(false)}
        />
      )}
    </Machine>
  );
}

/**
 * One row per machine of the current user (epic 3a00a718, D12): `<root>/<repo>`, status, progress, total size
 * with worktrees and the checkout warnings. Opening the screen rescans every online machine (epic 2866c246, D5).
 * "Clonar" appears only on an online machine without the clone, never to reclone (RF-10, RF-11); "Verificar agora"
 * works with or without a clone (D5), and "Excluir clone" only when the machine supports the deletion (D1, D7).
 */
export function ProjectMachines({ project }: { project: Project }) {
  const headingId = useId();
  const machines = useQuery({
    queryKey: queryKeys.projectClones(project.id),
    queryFn: () => api.getProjectClones(project.id),
  });
  useRescanOnOpen(project.id, machines.data);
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
