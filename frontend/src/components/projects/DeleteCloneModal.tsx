import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { applyCloneState, queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorField, errorMessage } from '../../services/api';
import type { CloneActiveJob, CloneGitIssue } from '../../types/api';
import {
  Button,
  ErrorText,
  InlineCode,
  Modal,
  Muted,
  Notice,
  Row,
  Text,
  TypedConfirmDialog,
} from '../ui';

export const DELETE_CLONE_TITLE = 'Excluir o clone local?';
export const DELETE_CLONE_LABEL = 'Excluir clone';
export const FORCE_DELETE_LABEL = 'Forçar exclusão';
export const DATA_KEPT_TEXT =
  'Nada é apagado na nuvem: o repositório e os dados do projeto continuam disponíveis, e o clone pode ser feito de novo depois.';

export interface DeleteCloneTarget {
  projectId: string;
  repositoryId?: string;
  runnerId: string;
  runnerName: string;
  /** Repository folder name the user repeats to force the deletion (D3); null when it is unknown. */
  repoName: string | null;
  /** `<root>/<repo>` on the machine; null when it never reported its root folder. */
  path: string | null;
}

/** What blocks the deletion from a `clone_git_pending` answer, in one line. */
export function gitIssueText(issue: CloneGitIssue): string {
  const parts: string[] = [];
  if (issue.dirty) parts.push('mudanças locais');
  if (issue.unpushed_branches.length > 0) parts.push(`branches não enviados: ${issue.unpushed_branches.join(', ')}`);
  if (issue.stash_count > 0) parts.push(`${issue.stash_count} stash(es)`);
  return parts.length > 0 ? parts.join('; ') : 'pendência no git';
}

function jobsBlock(jobs: CloneActiveJob[]) {
  return (
    <Notice $tone="warning" role="alert" aria-label="Jobs ativos">
      <strong>Há jobs ativos deste projeto nesta máquina.</strong>
      <span>Espere os jobs terminarem: a exclusão fica bloqueada mesmo no modo Forçar.</span>
      <ul>
        {jobs.map((job) => (
          <li key={job.job_id}>
            {job.label} ({job.kind})
          </li>
        ))}
      </ul>
    </Notice>
  );
}

function gitBlock(issues: CloneGitIssue[]) {
  return (
    <Notice $tone="warning" role="alert" aria-label="Pendências no git">
      <strong>Há alterações ou commits não enviados no clone.</strong>
      <span>Forçar a exclusão descarta esse conteúdo local de forma permanente.</span>
      <ul>
        {issues.map((issue) => (
          <li key={`${issue.scope}:${issue.path}`}>
            <InlineCode $breakAll>{issue.path}</InlineCode> ({issue.scope === 'clone' ? 'clone' : 'worktree'}):{' '}
            {gitIssueText(issue)}
          </li>
        ))}
      </ul>
    </Notice>
  );
}

interface Props {
  target: DeleteCloneTarget;
  onClose: () => void;
}

interface RemoveVariables {
  force: boolean;
  typed?: string;
}

/**
 * Shared deletion flow of a project's clone on one machine (epic 2866c246, D2, D3, D8).
 *
 * The first confirmation deletes without `force`. A `clone_active_jobs` answer lists the jobs and never offers
 * Forçar; a `clone_git_pending` answer opens `TypedConfirmDialog`, which only enables Forçar after the user types the
 * repository folder name exactly. Success closes the modal and refreshes the project row and the machines.
 */
export function DeleteCloneModal({ target, onClose }: Props) {
  const queryClient = useQueryClient();
  const [activeJobs, setActiveJobs] = useState<CloneActiveJob[] | null>(null);
  const [gitIssues, setGitIssues] = useState<CloneGitIssue[] | null>(null);
  const [otherError, setOtherError] = useState<string | null>(null);

  const remove = useMutation({
    mutationFn: ({ force, typed }: RemoveVariables) =>
      target.repositoryId
        ? api.deleteRepositoryClone(
            target.projectId,
            target.repositoryId,
            target.runnerId,
            force,
            force ? typed?.trim() : undefined,
          )
        : api.deleteClone(
            target.projectId,
            target.runnerId,
            force,
            force ? typed?.trim() : undefined,
          ),
    onMutate: () => {
      setOtherError(null);
    },
    onSuccess: (row) => {
      applyCloneState(queryClient, target.projectId, row, target.repositoryId);
      // The machine's total size, last activity and project list follow the deletion (D5, D6).
      void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners });
      onClose();
    },
    onError: (error) => {
      const code = errorCode(error);
      if (code === 'clone_active_jobs') {
        setActiveJobs(errorField<CloneActiveJob[]>(error, 'active_jobs') ?? []);
        return;
      }
      if (code === 'clone_git_pending') {
        setGitIssues(errorField<CloneGitIssue[]>(error, 'git_issues') ?? []);
        return;
      }
      setOtherError(errorMessage(error));
    },
  });

  const repoName = target.repoName;
  const path = target.path ?? 'a pasta do clone';

  if (gitIssues !== null) {
    return (
      <TypedConfirmDialog
        title={DELETE_CLONE_TITLE}
        description={
          <>
            Excluir o clone de <strong>{repoName ?? 'repositório'}</strong> em{' '}
            <strong>{target.runnerName}</strong>? Serão apagados <InlineCode $breakAll>{path}</InlineCode> e as cópias de trabalho (worktrees)
            dos jobs deste projeto nesta máquina.
          </>
        }
        expectedText={repoName}
        inputLabel={
          <>
            Digite <strong>{repoName}</strong> para confirmar a exclusão forçada
          </>
        }
        confirmLabel={FORCE_DELETE_LABEL}
        onConfirm={(typed) => remove.mutate({ force: true, typed })}
        onCancel={onClose}
        pending={remove.isPending}
        error={otherError}
        blockedMessage={
          repoName === null
            ? 'Não foi possível identificar o nome do repositório: resolva as pendências no git para excluir.'
            : undefined
        }
      >
        <Muted>{DATA_KEPT_TEXT}</Muted>
        {gitBlock(gitIssues)}
      </TypedConfirmDialog>
    );
  }

  return (
    <Modal title={DELETE_CLONE_TITLE} onClose={onClose}>
      <Text $size="md" $tone="muted">
        Excluir o clone de <strong>{repoName ?? 'repositório'}</strong> em <strong>{target.runnerName}</strong>?
      </Text>
      <Text $size="md" $tone="muted">
        Serão apagados <InlineCode $breakAll>{path}</InlineCode> e as cópias de trabalho (worktrees) dos jobs deste
        projeto nesta máquina.
      </Text>
      <Text $size="md" $tone="muted">{DATA_KEPT_TEXT}</Text>
      {activeJobs !== null && jobsBlock(activeJobs)}
      {otherError && <ErrorText role="alert">{otherError}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose} disabled={remove.isPending}>
          Cancelar
        </Button>
        {activeJobs === null && (
          <Button
            type="button"
            $variant="danger"
            onClick={() => remove.mutate({ force: false })}
            disabled={remove.isPending}
          >
            {DELETE_CLONE_LABEL}
          </Button>
        )}
        {activeJobs !== null && (
          // The jobs may have finished: the normal (non-forced) deletion can be retried; Forçar never appears.
          <Button
            type="button"
            $variant="danger"
            onClick={() => remove.mutate({ force: false })}
            disabled={remove.isPending}
          >
            Tentar novamente
          </Button>
        )}
      </Row>
    </Modal>
  );
}
