import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { MachineClone } from '../../types/api';
import {
  DATA_KEPT_TEXT,
  DELETE_CLONE_LABEL,
  DELETE_CLONE_TITLE,
  DeleteCloneModal,
  FORCE_DELETE_LABEL,
  gitIssueText,
  type DeleteCloneTarget,
} from './DeleteCloneModal';

const TARGET: DeleteCloneTarget = {
  projectId: 'p1',
  runnerId: 'r1',
  runnerName: 'laptop',
  repoName: 'demo',
  path: '/home/dev/code/demo',
};

function machine(overrides: Partial<MachineClone> = {}): MachineClone {
  return {
    runner_id: 'r1',
    runner_name: 'laptop',
    online: true,
    path: '/home/dev/code/demo',
    repo_name: 'demo',
    cloned: false,
    clone: null,
    size_bytes: null,
    worktrees_size_bytes: null,
    measured_at: null,
    dirty: null,
    branch: null,
    off_default_branch: false,
    can_clone: true,
    can_delete: false,
    removed_externally_at: null,
    removal_reason: null,
    ...overrides,
  };
}

function httpError(status: number, data: Record<string, unknown>): AxiosError {
  return new AxiosError('request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    data,
  } as AxiosResponse);
}

function renderModal(target: DeleteCloneTarget = TARGET) {
  const onClose = vi.fn();
  renderWithProviders(<DeleteCloneModal target={target} onClose={onClose} />);
  return { onClose, user: setupUser(), dialog: screen.getByRole('dialog', { name: DELETE_CLONE_TITLE }) };
}

describe('DeleteCloneModal (epic 2866c246, D2, D3, D8)', () => {
  afterEach(() => vi.restoreAllMocks());

  it('confirms the default deletion showing the folder, the worktrees and the data kept in the cloud', async () => {
    const remove = vi.spyOn(api, 'deleteClone').mockResolvedValue(machine());
    const { onClose, user, dialog } = renderModal();
    expect(dialog).toHaveTextContent('/home/dev/code/demo');
    expect(dialog).toHaveTextContent('worktrees');
    expect(dialog).toHaveTextContent(DATA_KEPT_TEXT);

    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));
    expect(remove).toHaveBeenCalledWith('p1', 'r1', false, undefined);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('lists the active jobs and never offers Forçar (409 clone_active_jobs)', async () => {
    vi.spyOn(api, 'deleteClone').mockRejectedValue(
      httpError(409, {
        code: 'clone_active_jobs',
        detail: 'Há jobs ativos do projeto nessa máquina',
        active_jobs: [
          { job_id: 'j1', kind: 'card', label: 'Card em execução' },
          { job_id: 'j2', kind: 'epic', label: 'Épico em execução' },
        ],
      }),
    );
    const { user, dialog } = renderModal();
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));

    const block = await screen.findByRole('alert', { name: 'Jobs ativos' });
    expect(block).toHaveTextContent('Card em execução (card)');
    expect(block).toHaveTextContent('Épico em execução (epic)');
    expect(block).toHaveTextContent('bloqueada mesmo no modo Forçar');
    expect(within(dialog).queryByRole('button', { name: FORCE_DELETE_LABEL })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Tentar novamente' })).toBeEnabled();
  });

  it('lists the git pendings and only enables Forçar after the exact repository name (409 clone_git_pending)', async () => {
    const remove = vi
      .spyOn(api, 'deleteClone')
      .mockRejectedValueOnce(
        httpError(409, {
          code: 'clone_git_pending',
          detail: 'Há alterações ou commits não enviados no clone',
          git_issues: [
            {
              path: '/home/dev/code/demo',
              scope: 'clone',
              dirty: true,
              unpushed_branches: ['feature/x', 'fix/y'],
              stash_count: 2,
            },
            {
              path: '/home/dev/code/demo/cards/DE-1',
              scope: 'worktree',
              dirty: true,
              unpushed_branches: [],
              stash_count: 0,
            },
          ],
        }),
      );
    const { onClose, user, dialog } = renderModal();
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));

    const block = await screen.findByRole('alert', { name: 'Pendências no git' });
    expect(block).toHaveTextContent('/home/dev/code/demo (clone): mudanças locais; branches não enviados: feature/x, fix/y; 2 stash(es)');
    expect(block).toHaveTextContent('/home/dev/code/demo/cards/DE-1 (worktree): mudanças locais');

    // The git pendings open the typed confirmation, replacing the first dialog.
    const forceDialog = await screen.findByRole('dialog', { name: DELETE_CLONE_TITLE });
    const force = within(forceDialog).getByRole('button', { name: FORCE_DELETE_LABEL });
    expect(force).toBeDisabled();
    const input = within(forceDialog).getByLabelText(/Digite demo/);
    await user.type(input, 'dem');
    expect(force).toBeDisabled();
    await user.type(input, 'o');
    expect(force).toBeEnabled();

    remove.mockResolvedValue(machine());
    await user.click(force);
    expect(remove).toHaveBeenCalledWith('p1', 'r1', true, 'demo');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('cannot force without the repository name', async () => {
    vi.spyOn(api, 'deleteClone').mockRejectedValue(
      httpError(409, {
        code: 'clone_git_pending',
        detail: 'Há alterações ou commits não enviados no clone',
        git_issues: [
          { path: '/home/dev/code/demo', scope: 'clone', dirty: true, unpushed_branches: [], stash_count: 0 },
        ],
      }),
    );
    const { user, dialog } = renderModal({ ...TARGET, repoName: null });
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));

    expect(await screen.findByText(/Não foi possível identificar o nome do repositório/)).toBeInTheDocument();
    const blockedDialog = await screen.findByRole('dialog', { name: DELETE_CLONE_TITLE });
    expect(within(blockedDialog).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(blockedDialog).getByRole('button', { name: FORCE_DELETE_LABEL })).toBeDisabled();
  });

  it('shows any other failure and keeps the modal open', async () => {
    vi.spyOn(api, 'deleteClone').mockRejectedValue(
      httpError(502, { code: 'clone_delete_failed', detail: 'permission denied' }),
    );
    const { user, dialog } = renderModal();
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('permission denied');
    expect(screen.getByRole('dialog', { name: DELETE_CLONE_TITLE })).toBeInTheDocument();
  });

  it('describes each git issue and falls back to a generic pending', () => {
    expect(
      gitIssueText({
        path: '/code/demo',
        scope: 'clone',
        dirty: true,
        unpushed_branches: ['main'],
        stash_count: 1,
      }),
    ).toBe('mudanças locais; branches não enviados: main; 1 stash(es)');
    expect(
      gitIssueText({ path: '/code/demo', scope: 'worktree', dirty: false, unpushed_branches: [], stash_count: 0 }),
    ).toBe('pendência no git');
  });

  it('calls deleteRepositoryClone when target includes repositoryId', async () => {
    const removeRepo = vi.spyOn(api, 'deleteRepositoryClone').mockResolvedValue(machine());
    const { user, dialog } = renderModal({ ...TARGET, repositoryId: 'repo-1' });
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));
    expect(removeRepo).toHaveBeenCalledWith('p1', 'repo-1', 'r1', false, undefined);
  });
});
