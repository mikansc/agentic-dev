import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { act } from 'react';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { MachineClone } from '../../types/api';
import {
  checkoutWarnings,
  cloneSizeText,
  cloneStatusText,
  failureLabel,
  formatBytes,
  ProjectMachines,
  removalWarning,
  repoNameFromPath,
  repoNameFromUrl,
  RESCAN_LABEL,
  RESCAN_SENT_TEXT,
} from './ProjectMachines';
import { DELETE_CLONE_TITLE } from './DeleteCloneModal';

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

function cloning(percent: number | null, phase: string | null = 'Receiving objects'): MachineClone['clone'] {
  return {
    id: 'c1',
    status: 'cloning',
    phase,
    percent,
    category: null,
    message: null,
    attempt: 1,
    created_at: '2026-11-17T12:00:00Z',
    finished_at: null,
  };
}

function setup(machines: MachineClone[]) {
  vi.spyOn(api, 'getProjectClones').mockResolvedValue(machines);
  vi.spyOn(api, 'getProjectClonesGrouped').mockResolvedValue({ machines, repositories: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  renderWithProviders(<ProjectMachines project={makeProject()} />, client);
  return { client, user: setupUser() };
}

describe('ProjectMachines', () => {
  beforeEach(() => {
    // Opening the screen rescans every online machine (D5); tests may override the answer.
    vi.spyOn(api, 'rescanMachine').mockResolvedValue(machine());
  });

  afterEach(() => vi.restoreAllMocks());

  it('shows the path, the status and "Clonar" for an online machine without the clone', async () => {
    setup([machine()]);
    const row = await screen.findByRole('listitem', { name: 'laptop' });
    expect(within(row).getByText('/home/dev/code/demo')).toBeInTheDocument();
    expect(within(row).getByText('Não clonado')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Clonar' })).toBeEnabled();
  });

  // RF-26, RF-27: a clone made by hand is recognized right away, and the row follows CLONE_STATE.
  it('"Verificar agora" asks the machine to scan its root and the row follows the clone it finds', async () => {
    const rescan = vi.mocked(api.rescanMachine);
    const failed = machine({
      can_clone: true,
      clone: { ...cloning(null)!, status: 'failed', category: 'network', message: 'Rede.' },
    });
    const { client, user } = setup([failed]);
    await user.click(await screen.findByRole('button', { name: RESCAN_LABEL }));
    expect(rescan).toHaveBeenCalledWith('p1', 'r1');
    expect(await screen.findByText(RESCAN_SENT_TEXT)).toBeInTheDocument();
    act(() => {
      applyServerEvent(client, 'p1', {
        type: 'CLONE_STATE',
        project_id: 'p1',
        runner_id: 'r1',
        machine: machine({ cloned: true, can_clone: false }),
      });
    });
    const row = await screen.findByRole('listitem', { name: 'laptop' });
    expect(await within(row).findByText('Pronto')).toBeInTheDocument();
    // D5: the on-demand verification stays available for a cloned project.
    expect(within(row).getByRole('button', { name: RESCAN_LABEL })).toBeEnabled();
  });

  it('offers "Verificar agora" on every online machine, cloned or not, but not while cloning (D5)', async () => {
    setup([
      machine({ runner_id: 'r1', runner_name: 'ready', cloned: true, can_clone: false }),
      machine({ runner_id: 'r2', runner_name: 'off', online: false, can_clone: false }),
      machine({ runner_id: 'r3', runner_name: 'busy', can_clone: false, clone: cloning(10) }),
      machine({ runner_id: 'r4', runner_name: 'waiting', can_clone: true }),
    ]);
    const waiting = await screen.findByRole('listitem', { name: 'waiting' });
    expect(within(waiting).getByRole('button', { name: RESCAN_LABEL })).toBeEnabled();
    const ready = screen.getByRole('listitem', { name: 'ready' });
    expect(within(ready).getByRole('button', { name: RESCAN_LABEL })).toBeEnabled();
    for (const name of ['off', 'busy']) {
      const row = screen.getByRole('listitem', { name });
      expect(within(row).queryByRole('button', { name: RESCAN_LABEL })).not.toBeInTheDocument();
    }
  });

  it('rescans every online machine once when the screen opens (D5)', async () => {
    const rescan = vi.mocked(api.rescanMachine);
    setup([
      machine({ runner_id: 'r1', online: true }),
      machine({ runner_id: 'r2', runner_name: 'off', online: false, can_clone: false }),
      machine({ runner_id: 'r3', runner_name: 'ready', cloned: true, can_clone: false }),
    ]);
    await waitFor(() => expect(rescan).toHaveBeenCalledWith('p1', 'r1'));
    expect(rescan).toHaveBeenCalledWith('p1', 'r3');
    expect(rescan).not.toHaveBeenCalledWith('p1', 'r2');
    expect(rescan).toHaveBeenCalledTimes(2);
  });

  it('offers "Excluir clone" only with can_delete and opens the shared modal', async () => {
    setup([
      machine({ cloned: true, can_clone: false, can_delete: true }),
      machine({ runner_id: 'r2', runner_name: 'old', cloned: true, can_clone: false, can_delete: false }),
    ]);
    const deletable = await screen.findByRole('listitem', { name: 'laptop' });
    expect(within(deletable).getByRole('button', { name: 'Excluir clone' })).toBeEnabled();
    const old = screen.getByRole('listitem', { name: 'old' });
    expect(within(old).queryByRole('button', { name: 'Excluir clone' })).not.toBeInTheDocument();
    expect(within(old).getByText('Atualize o runner desta máquina para excluir o clone.')).toBeInTheDocument();

    const user = setupUser();
    await user.click(within(deletable).getByRole('button', { name: 'Excluir clone' }));
    expect(await screen.findByRole('dialog', { name: DELETE_CLONE_TITLE })).toHaveTextContent('/home/dev/code/demo');
  });

  it('shows the total size with the worktrees share (D5)', async () => {
    setup([
      machine({
        cloned: true,
        can_clone: false,
        size_bytes: 1288490189,
        worktrees_size_bytes: 524288000,
        measured_at: '2026-11-17T12:00:00Z',
      }),
    ]);
    expect(await screen.findByText(/1,2 GB em disco \(500 MB em worktrees\), medido em/)).toBeInTheDocument();
  });

  it('warns that the folder was removed or invalidated outside the platform (D6)', async () => {
    setup([
      machine({
        cloned: false,
        can_clone: true,
        removed_externally_at: '2026-12-02T12:00:00Z',
        removal_reason: 'invalid_git',
      }),
    ]);
    const row = await screen.findByRole('listitem', { name: 'laptop' });
    expect(within(row).getByRole('status')).toHaveTextContent('a pasta não é um repositório git válido');
    expect(within(row).getByRole('status')).toHaveTextContent('pedirá confirmação de clone');
  });

  it('clones on click and shows the request right away', async () => {
    const clone = vi
      .spyOn(api, 'cloneProject')
      .mockResolvedValue(machine({ can_clone: false, clone: { ...cloning(null)!, status: 'pending' } }));
    const { user } = setup([machine()]);
    await user.click(await screen.findByRole('button', { name: 'Clonar' }));
    expect(clone).toHaveBeenCalledWith('p1', 'r1');
    expect(await screen.findByText('Clonando: aguardando a máquina')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Clonar' })).not.toBeInTheDocument();
  });

  it('follows the progress and then the size from CLONE_STATE', async () => {
    const { client } = setup([machine()]);
    await screen.findByRole('listitem', { name: 'laptop' });
    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_STATE',
        project_id: 'p1',
        runner_id: 'r1',
        machine: machine({ can_clone: false, clone: cloning(42) }),
      }),
    );
    expect(await screen.findByText('Clonando: Receiving objects 42%')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Progresso do clone em laptop' })).toHaveAttribute(
      'aria-valuenow',
      '42',
    );

    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_STATE',
        project_id: 'p1',
        runner_id: 'r1',
        machine: machine({
          cloned: true,
          can_clone: false,
          size_bytes: 1288490189,
          measured_at: '2026-11-17T12:00:00Z',
        }),
      }),
    );
    expect(await screen.findByText('Pronto')).toBeInTheDocument();
    expect(screen.getByText(/1,2 GB em disco, medido em/)).toBeInTheDocument();
  });

  it('shows no disabled button: an offline machine says why, a cloned one is ready', async () => {
    setup([
      machine({ runner_id: 'r1', runner_name: 'desktop', online: false, can_clone: false }),
      machine({ runner_id: 'r2', runner_name: 'laptop', cloned: true, can_clone: false }),
    ]);
    const offline = await screen.findByRole('listitem', { name: 'desktop' });
    expect(within(offline).getByText('Ligue o runner dessa máquina para clonar o projeto.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Clonar' })).not.toBeInTheDocument();
    expect(within(screen.getByRole('listitem', { name: 'laptop' })).getByText('Pronto')).toBeInTheDocument();
  });

  it('warns, without blocking, about local changes and another branch (RF-29, CA-15)', async () => {
    setup([
      machine({ cloned: true, can_clone: false, dirty: true, branch: 'feature/x', off_default_branch: true }),
      machine({ runner_id: 'r2', runner_name: 'desktop', cloned: true, can_clone: false, dirty: false, branch: 'main' }),
    ]);
    const warned = await screen.findByRole('listitem', { name: 'laptop' });
    expect(within(warned).getByRole('status')).toHaveTextContent(
      'O clone tem mudanças locais. O clone está no branch feature/x, fora do branch padrão (main). Os cards rodam normalmente, em worktrees próprias.',
    );
    expect(within(screen.getByRole('listitem', { name: 'desktop' })).queryByRole('status')).not.toBeInTheDocument();
  });

  it('tells the user without machines how to get one', async () => {
    setup([]);
    expect(await screen.findByText(/Nenhuma máquina sua conectou ainda/)).toBeInTheDocument();
  });

  it('shows the message of a refused request', async () => {
    vi.spyOn(api, 'cloneProject').mockRejectedValue(
      new AxiosError('Forbidden', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 403,
        data: { detail: 'Só o dono da máquina pode clonar projetos nela', code: 'forbidden' },
      } as AxiosResponse),
    );
    const { user } = setup([machine()]);
    await user.click(await screen.findByRole('button', { name: 'Clonar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Só o dono da máquina pode clonar projetos nela');
  });

  it('shows the classified failure and enables "Clonar" again', async () => {
    const message = 'Autenticação ou permissão. Rode `gh auth login` ou configure sua chave SSH.';
    const { client } = setup([machine({ can_clone: false, clone: cloning(30) })]);
    const row = await screen.findByRole('listitem', { name: 'laptop' });
    expect(within(row).queryByRole('button', { name: 'Clonar' })).not.toBeInTheDocument();
    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_STATE',
        project_id: 'p1',
        runner_id: 'r1',
        machine: machine({ clone: { ...cloning(30)!, status: 'failed', category: 'auth_permission', message } }),
      }),
    );
    expect(await within(row).findByText('Erro: autenticação ou permissão')).toBeInTheDocument();
    expect(within(row).getByText(message)).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Clonar' })).toBeEnabled();
  });

  it('refetches when the machine of the event is not listed yet', async () => {
    const { client } = setup([]);
    await screen.findByText(/Nenhuma máquina sua conectou ainda/);
    act(() =>
      applyServerEvent(client, 'p1', { type: 'CLONE_STATE', project_id: 'p1', runner_id: 'r9', machine: machine() }),
    );
    await waitFor(() => expect(api.getProjectClonesGrouped).toHaveBeenCalledTimes(2));
    expect(client.getQueryState(queryKeys.projectClonesGrouped('p1'))).toBeDefined();
  });
});

describe('clone helpers', () => {
  it('formats sizes in base 1024', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1,5 KB');
    expect(formatBytes(50 * 1024 * 1024)).toBe('50 MB');
  });

  it('describes the total size and the worktrees share (D5)', () => {
    expect(cloneSizeText(machine({ size_bytes: null }))).toBeNull();
    expect(cloneSizeText(machine({ size_bytes: 1024, worktrees_size_bytes: 0 }))).toBe('1 KB em disco');
    expect(cloneSizeText(machine({ size_bytes: 2048, worktrees_size_bytes: 1024 }))).toBe(
      '2 KB em disco (1 KB em worktrees)',
    );
  });

  it('derives the repository name from the path or the URL when the backend omits it (D12)', () => {
    expect(repoNameFromPath('/home/dev/code/demo')).toBe('demo');
    expect(repoNameFromPath('/home/dev/code/demo/')).toBe('demo');
    expect(repoNameFromPath(null)).toBeNull();
    expect(repoNameFromUrl('https://github.com/acme/demo.git')).toBe('demo');
    expect(repoNameFromUrl('git@github.com:acme/demo.git')).toBe('demo');
  });

  it('builds the external removal warning from its reason (D6)', () => {
    expect(removalWarning(machine())).toBeNull();
    expect(
      removalWarning(
        machine({
          removed_externally_at: '2026-12-02T12:00:00Z',
          removal_reason: 'origin_mismatch',
        }),
      ),
    ).toContain('o repositório da pasta não corresponde ao projeto');
  });

  it('lists the checkout warnings of a cloned machine only', () => {
    expect(checkoutWarnings(machine({ cloned: true, dirty: false, branch: 'main' }), 'main')).toEqual([]);
    expect(checkoutWarnings(machine({ cloned: true, dirty: false, off_default_branch: true }), 'main')).toEqual([
      'O clone está com HEAD desanexado, fora do branch padrão (main).',
    ]);
    expect(checkoutWarnings(machine({ cloned: false, dirty: true, off_default_branch: true }), 'main')).toEqual([]);
  });

  it('describes the status of each row', () => {
    expect(cloneStatusText(machine({ cloned: true }))).toBe('Pronto');
    expect(cloneStatusText(machine({ clone: cloning(null, null) }))).toBe('Clonando: iniciando');
    expect(cloneStatusText(machine({ clone: { ...cloning(10)!, status: 'failed', category: 'network' } }))).toBe(
      'Erro: rede',
    );
    expect(cloneStatusText(machine({ clone: { ...cloning(10)!, status: 'succeeded' } }))).toBe('Não clonado');
    expect(cloneStatusText(machine({ clone: { ...cloning(null)!, status: 'awaiting_confirmation' } }))).toBe(
      'Aguardando sua confirmação para clonar',
    );
    expect(cloneStatusText(machine({ clone: { ...cloning(null)!, status: 'refused' } }))).toBe('Não clonado');
    // The machine went offline before the confirmation: the request is cancelled with its own text (D8, D22).
    expect(cloneStatusText(machine({ clone: { ...cloning(null)!, status: 'cancelled' } }))).toBe(
      'Clone cancelado: a máquina desconectou antes da confirmação',
    );
  });

  it('labels each failure category, unknown ones as "outro"', () => {
    expect(failureLabel('auth_permission')).toBe('autenticação ou permissão');
    expect(failureLabel('no_space')).toBe('falta de espaço');
    expect(failureLabel('runner_disconnected')).toBe('máquina desconectada');
    expect(failureLabel('clone_failed')).toBe('outro');
    expect(failureLabel(null)).toBe('outro');
  });

  it('groups machines by repository and calls repository-scoped clone/rescan routes', async () => {
    vi.spyOn(api, 'getProjectClonesGrouped').mockResolvedValue({
      machines: [],
      repositories: [
        {
          repository_id: 'repo-1',
          label: 'backend',
          repo_url: 'https://github.com/acme/backend.git',
          repo_name: 'acme/backend',
          default_branch: 'main',
          machines: [machine({ runner_id: 'r1', runner_name: 'laptop', can_clone: true })],
        },
        {
          repository_id: 'repo-2',
          label: 'frontend',
          repo_url: 'https://github.com/acme/frontend.git',
          repo_name: 'acme/frontend',
          default_branch: 'main',
          machines: [machine({ runner_id: 'r1', runner_name: 'laptop', cloned: true, can_clone: false })],
        },
      ],
    });
    const rescan = vi.spyOn(api, 'rescanMachine').mockResolvedValue(machine());
    const rescanRepo = vi.spyOn(api, 'rescanRepositoryMachine').mockResolvedValue(machine());
    const cloneRepo = vi.spyOn(api, 'cloneRepository').mockResolvedValue(machine({ can_clone: false, clone: cloning(10) }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = setupUser();
    renderWithProviders(<ProjectMachines project={makeProject()} />, client);

    expect(await screen.findByText('backend')).toBeInTheDocument();
    expect(screen.getByText('acme/backend')).toBeInTheDocument();
    expect(screen.getByText('frontend')).toBeInTheDocument();
    expect(screen.getByText('acme/frontend')).toBeInTheDocument();
    // Opening the screen scans each machine once, covering all its repositories, not once per repository (R3).
    await waitFor(() => expect(rescan).toHaveBeenCalledWith('p1', 'r1'));
    expect(rescan).toHaveBeenCalledTimes(1);
    expect(rescanRepo).not.toHaveBeenCalled();

    const backendGroup = screen.getByRole('group', { name: 'Máquinas de backend' });
    await user.click(within(backendGroup).getByRole('button', { name: 'Clonar' }));
    expect(cloneRepo).toHaveBeenCalledWith('p1', 'repo-1', 'r1');
    // "Verificar agora" on a row still scans that repository only.
    const frontendGroup = screen.getByRole('group', { name: 'Máquinas de frontend' });
    await user.click(within(frontendGroup).getByRole('button', { name: RESCAN_LABEL }));
    expect(rescanRepo).toHaveBeenCalledWith('p1', 'repo-2', 'r1');
    expect(rescanRepo).toHaveBeenCalledTimes(1);
  });
});
