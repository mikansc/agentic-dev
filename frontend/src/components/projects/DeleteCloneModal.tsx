import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import styled from 'styled-components';
import { applyCloneState, queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorField, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { CloneActiveJob, CloneGitIssue } from '../../types/api';
import { Modal } from '../layout/Modal';

export const DELETE_CLONE_TITLE = 'Excluir o clone local?';
export const DELETE_CLONE_LABEL = 'Excluir clone';
export const FORCE_DELETE_LABEL = 'Forçar exclusão';
export const DATA_KEPT_TEXT =
  'Nada é apagado na nuvem: o repositório e os dados do projeto continuam disponíveis, e o clone pode ser feito de novo depois.';

const Path = styled.code`
  word-break: break-all;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Block = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(2)};
  border: 1px solid ${({ theme }) => theme.colors.warning};
  border-radius: ${({ theme }) => theme.radii.sm};
  font-size: 13px;
  ul { margin: 0; padding-left: 18px; }
  li { word-break: break-word; }
`;

export interface DeleteCloneTarget {
  projectId: string;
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
    <Block role="alert" aria-label="Jobs ativos">
      <strong>Há jobs ativos deste projeto nesta máquina.</strong>
      <span>Espere os jobs terminarem: a exclusão fica bloqueada mesmo no modo Forçar.</span>
      <ul>
        {jobs.map((job) => (
          <li key={job.job_id}>
            {job.label} ({job.kind})
          </li>
        ))}
      </ul>
    </Block>
  );
}

function gitBlock(issues: CloneGitIssue[]) {
  return (
    <Block role="alert" aria-label="Pendências no git">
      <strong>Há alterações ou commits não enviados no clone.</strong>
      <span>Forçar a exclusão descarta esse conteúdo local de forma permanente.</span>
      <ul>
        {issues.map((issue) => (
          <li key={`${issue.scope}:${issue.path}`}>
            <Path>{issue.path}</Path> ({issue.scope === 'clone' ? 'clone' : 'worktree'}): {gitIssueText(issue)}
          </li>
        ))}
      </ul>
    </Block>
  );
}

interface Props {
  target: DeleteCloneTarget;
  onClose: () => void;
}

/**
 * Shared deletion flow of a project's clone on one machine (epic 2866c246, D2, D3, D8).
 *
 * The first confirmation deletes without `force`. A `clone_active_jobs` answer lists the jobs and never offers
 * Forçar; a `clone_git_pending` answer lists the git pendings and only enables Forçar after the user types the
 * repository folder name exactly. Success closes the modal and refreshes the project row and the machines.
 */
export function DeleteCloneModal({ target, onClose }: Props) {
  const queryClient = useQueryClient();
  const inputId = useId();
  const [activeJobs, setActiveJobs] = useState<CloneActiveJob[] | null>(null);
  const [gitIssues, setGitIssues] = useState<CloneGitIssue[] | null>(null);
  const [otherError, setOtherError] = useState<string | null>(null);
  const [confirmName, setConfirmName] = useState('');

  const remove = useMutation({
    mutationFn: (force: boolean) =>
      api.deleteClone(
        target.projectId,
        target.runnerId,
        force,
        force ? confirmName.trim() : undefined,
      ),
    onMutate: () => {
      setActiveJobs(null);
      setGitIssues(null);
      setOtherError(null);
    },
    onSuccess: (row) => {
      applyCloneState(queryClient, target.projectId, row);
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
  const forceReady = repoName !== null && confirmName.trim() === repoName;
  const blocked = activeJobs !== null || gitIssues !== null;
  const path = target.path ?? 'a pasta do clone';

  return (
    <Modal title={DELETE_CLONE_TITLE} onClose={onClose}>
      <Muted style={{ fontSize: 13 }}>
        Excluir o clone de <strong>{repoName ?? 'repositório'}</strong> em <strong>{target.runnerName}</strong>?
      </Muted>
      <Muted style={{ fontSize: 13 }}>
        Serão apagados <Path>{path}</Path> e as cópias de trabalho (worktrees) dos jobs deste projeto nesta máquina.
      </Muted>
      <Muted style={{ fontSize: 13 }}>{DATA_KEPT_TEXT}</Muted>
      {activeJobs !== null && jobsBlock(activeJobs)}
      {gitIssues !== null && (
        <>
          {gitBlock(gitIssues)}
          {repoName === null ? (
            <ErrorText role="status">
              Não foi possível identificar o nome do repositório: resolva as pendências no git para excluir.
            </ErrorText>
          ) : (
            <Label htmlFor={inputId}>
              Digite <strong>{repoName}</strong> para confirmar a exclusão forçada
              <Input
                id={inputId}
                value={confirmName}
                autoComplete="off"
                spellCheck={false}
                onChange={(event) => setConfirmName(event.target.value)}
              />
            </Label>
          )}
        </>
      )}
      {otherError && <ErrorText role="alert">{otherError}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose} disabled={remove.isPending}>
          Cancelar
        </Button>
        {!blocked && (
          <Button type="button" $variant="danger" onClick={() => remove.mutate(false)} disabled={remove.isPending}>
            {DELETE_CLONE_LABEL}
          </Button>
        )}
        {activeJobs !== null && (
          // The jobs may have finished: the normal (non-forced) deletion can be retried; Forçar never appears.
          <Button type="button" $variant="danger" onClick={() => remove.mutate(false)} disabled={remove.isPending}>
            Tentar novamente
          </Button>
        )}
        {gitIssues !== null && (
          <Button
            type="button"
            $variant="danger"
            onClick={() => remove.mutate(true)}
            disabled={remove.isPending || !forceReady}
          >
            {FORCE_DELETE_LABEL}
          </Button>
        )}
      </Row>
    </Modal>
  );
}
