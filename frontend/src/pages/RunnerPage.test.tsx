import { act, screen, waitFor, within } from '@testing-library/react';
import { DELETE_CLONE_LABEL, DELETE_CLONE_TITLE } from '../components/projects/DeleteCloneModal';
import { isRunnerOnline, RUNNER_OFFLINE_AFTER_MS } from '../hooks/useMyRunners';
import { applyServerEvent } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { makeAppSettings, makeRunner, makeRunnerProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import type { MachineClone } from '../types/api';
import { RunnerPage } from './RunnerPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
});

vi.mock('../hooks/useWebSocket', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../hooks/useWebSocket')>();
  return { ...actual, useRunnerSocket: () => ({ connected: true }) };
});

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

const renderPage = () => {
  // Opening the page rescans every online machine (D5); tests may assert the spy.
  vi.spyOn(api, 'rescanRunner').mockResolvedValue(makeRunner());
  return renderWithProviders(<RunnerPage />, { route: '/runner' });
};

describe('RunnerPage', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('offline: shows the status and the three steps, each with a copy button, and the tokens link', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([]);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    renderPage();

    expect(await screen.findByRole('status', { name: 'Runner offline' })).toBeInTheDocument();
    const setup = screen.getByRole('region', { name: 'Instalar o runner' });
    const steps = within(setup).getAllByRole('listitem');
    expect(steps.map((s) => s.querySelector('pre')?.textContent)).toEqual([
      'uv tool install ./runner',
      'agentic-runner setup',
      'agentic-runner start',
    ]);
    for (const step of steps) expect(within(step).getByRole('button', { name: /^Copiar / })).toBeInTheDocument();
    expect(within(setup).getByRole('link', { name: 'Criar um token de runner' })).toHaveAttribute('href', '/settings/tokens');

    await user.click(within(setup).getByRole('button', { name: 'Copiar agentic-runner setup' }));
    expect(writeText).toHaveBeenCalledWith('agentic-runner setup');
    expect((await within(setup).findAllByText('Copiado!')).length).toBeGreaterThan(0);
  });

  it('online: shows the machine, its version and the projects it serves, without the steps', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({
        name: 'laptop da Ana',
        version: '1.4.0',
        projects: [
          makeRunnerProject({ id: 'p1', name: 'Alpha' }),
          makeRunnerProject({ id: 'p2', name: 'Beta', repo_name: 'beta', path: '/code/beta' }),
        ],
        active_jobs: 1,
      }),
    ]);
    renderPage();

    expect(await screen.findByRole('status', { name: 'Runner online' })).toBeInTheDocument();
    const machine = screen.getByRole('region', { name: 'laptop da Ana' });
    expect(within(machine).getByText('Online')).toBeInTheDocument();
    expect(within(machine).getByText('1.4.0')).toBeInTheDocument();
    expect(within(machine).getByText('1 de 2')).toBeInTheDocument();
    const projects = within(machine).getByRole('list', { name: 'Projetos atendidos por laptop da Ana' });
    expect(within(projects).getAllByRole('listitem').map((li) => li.querySelector('strong')?.textContent)).toEqual([
      'Alpha',
      'Beta',
    ]);
    expect(within(projects).getByText('/code/alpha')).toBeInTheDocument();
    expect(within(projects).getByText('/code/beta')).toBeInTheDocument();
    expect(within(machine).getByText('Espaço em disco')).toBeInTheDocument();
    expect(within(machine).getByText('1 KB')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Instalar o runner' })).not.toBeInTheDocument();
  });

  it('changes the limit of the machine from 1 to 8', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ id: 'r1', max_parallel: 2 })]);
    const update = vi.spyOn(api, 'updateRunner').mockResolvedValue(makeRunner({ id: 'r1', max_parallel: 8 }));
    renderPage();

    const select = await screen.findByLabelText('Limite de jobs em paralelo nesta máquina');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['1', '2', '3', '4', '5', '6', '7', '8']);
    expect(select).toHaveValue('2');
    await user.selectOptions(select, '8');
    await waitFor(() => expect(update).toHaveBeenCalledWith('r1', { max_parallel: 8 }));
  });

  it('shows the error when the limit is refused', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    vi.spyOn(api, 'updateRunner').mockRejectedValue(new Error('Falhou'));
    renderPage();
    await user.selectOptions(await screen.findByLabelText('Limite de jobs em paralelo nesta máquina'), '3');
    expect(await screen.findByRole('alert')).toHaveTextContent('Falhou');
  });

  it('goes offline without reloading when the RUNNER_STATUS of the machine arrives', async () => {
    const list = vi.spyOn(api, 'getMyRunners').mockResolvedValue([]);
    const { client } = renderPage();
    expect(await screen.findByRole('status', { name: 'Runner offline' })).toBeInTheDocument();

    list.mockResolvedValue([makeRunner({ name: 'pc' })]);
    act(() => applyServerEvent(client, '', { type: 'RUNNER_STATUS', project_id: null, online: true, runners: ['pc'] }));
    expect(await screen.findByRole('status', { name: 'Runner online' })).toBeInTheDocument();

    list.mockResolvedValue([makeRunner({ name: 'pc', online: false })]);
    act(() => applyServerEvent(client, '', { type: 'RUNNER_STATUS', project_id: null, online: false, runners: [] }));
    expect(await screen.findByRole('status', { name: 'Runner offline' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Instalar o runner' })).toBeInTheDocument();
  });

  it('turns offline after more than 30 s without a heartbeat, even with no event', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    // The machine never refreshes its last contact: its heartbeats stopped.
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ last_seen_at: new Date().toISOString() })]);
    renderPage();
    expect(await screen.findByRole('status', { name: 'Runner online' })).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(RUNNER_OFFLINE_AFTER_MS + 5_000));
    expect(screen.getByRole('status', { name: 'Runner offline' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Instalar o runner' })).toBeInTheDocument();
  });

  it('shows detected CLI harness chips on the runner card', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ name: 'laptop da Ana', harnesses: ['agy', 'claude'] }),
    ]);
    renderPage();

    const machine = await screen.findByRole('region', { name: 'laptop da Ana' });
    const harnesses = within(machine).getByRole('list', { name: 'Harnesses CLI de laptop da Ana' });
    expect(within(harnesses).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['agy', 'claude']);
    expect(within(machine).queryByText('Nenhum CLI detectado no PATH desta máquina.')).not.toBeInTheDocument();
  });

  it('lists Codex among the detected tools and does not flag an up-to-date machine', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ name: 'mac', harnesses: ['claude', 'codex'], unsupported_harnesses: [] }),
    ]);
    renderPage();

    const machine = await screen.findByRole('region', { name: 'mac' });
    const harnesses = within(machine).getByRole('list', { name: 'Harnesses CLI de mac' });
    expect(within(harnesses).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['claude', 'codex']);
    expect(within(machine).queryByRole('status', { name: 'Runner desatualizado de mac' })).not.toBeInTheDocument();
  });

  it('highlights, in text and not only color, a machine that cannot run Codex yet', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ name: 'velho', harnesses: ['claude'], unsupported_harnesses: ['codex'] }),
    ]);
    renderPage();

    const machine = await screen.findByRole('region', { name: 'velho' });
    const notice = within(machine).getByRole('status', { name: 'Runner desatualizado de velho' });
    expect(notice).toHaveTextContent('Runner desatualizado');
    expect(notice).toHaveTextContent('ainda não suporta o Codex');
  });

  it('shows empty-state message when no CLI harnesses are detected', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ name: 'servidor', harnesses: [] }),
    ]);
    renderPage();

    const machine = await screen.findByRole('region', { name: 'servidor' });
    expect(within(machine).getByText('Nenhum CLI detectado no PATH desta máquina.')).toBeInTheDocument();
    expect(within(machine).queryByRole('list', { name: 'Harnesses CLI de servidor' })).not.toBeInTheDocument();
  });

  it('updates detected CLI harnesses when RUNNER_STATUS arrives', async () => {
    const list = vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ name: 'pc', harnesses: [] }),
    ]);
    const { client } = renderPage();

    const machine = await screen.findByRole('region', { name: 'pc' });
    expect(within(machine).getByText('Nenhum CLI detectado no PATH desta máquina.')).toBeInTheDocument();

    list.mockResolvedValue([makeRunner({ name: 'pc', harnesses: ['agy', 'claude'] })]);
    act(() => applyServerEvent(client, '', { type: 'RUNNER_STATUS', project_id: null, online: true, runners: ['pc'] }));

    const harnesses = await within(machine).findByRole('list', { name: 'Harnesses CLI de pc' });
    expect(within(harnesses).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['agy', 'claude']);
  });

  it('rescans online machines when opened and from "Verificar agora" (D5)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ id: 'r1' })]);
    renderPage();
    const rescan = vi.mocked(api.rescanRunner);
    await waitFor(() => expect(rescan).toHaveBeenCalledWith('r1'));
    await user.click(await screen.findByRole('button', { name: 'Verificar agora' }));
    await waitFor(() => expect(rescan).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('A máquina está verificando a pasta raiz.')).toBeInTheDocument();
  });

  it('does not rescan an offline machine and hides the button', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ online: false, last_seen_at: null })]);
    renderPage();
    expect(await screen.findByRole('status', { name: 'Runner offline' })).toBeInTheDocument();
    expect(vi.mocked(api.rescanRunner)).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Verificar agora' })).not.toBeInTheDocument();
  });

  it('shows path, size with worktrees, last activity and git state of each project (D5, D7)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({
        total_size_bytes: 2 * 1024 ** 3,
        projects: [
          makeRunnerProject({
            path: '/srv/alpha',
            size_bytes: 2 * 1024 ** 3,
            worktrees_size_bytes: 512 * 1024 ** 2,
            last_activity_at: '2026-12-01T10:00:00Z',
            dirty: true,
            branch: null,
            off_default_branch: true,
          }),
        ],
      }),
    ]);
    renderPage();
    const list = await screen.findByRole('list', { name: 'Projetos atendidos por laptop' });
    expect(within(list).getByText('/srv/alpha')).toBeInTheDocument();
    expect(within(list).getByText('2 GB em disco (512 MB em worktrees)')).toBeInTheDocument();
    expect(within(list).getByText(/Última atividade: /)).toBeInTheDocument();
    expect(within(list).getByText('Git: HEAD desanexado · mudanças locais · fora do branch padrão')).toBeInTheDocument();
  });

  it('warns about a project removed outside the platform (D6, D7)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({
        projects: [],
        removed_projects: [
          {
            id: 'p2',
            name: 'Beta',
            path: null,
            removed_externally_at: '2026-12-02T12:00:00Z',
            removal_reason: 'missing',
          },
        ],
      }),
    ]);
    renderPage();
    const notice = await screen.findByRole('status', { name: 'Projetos removidos de laptop' });
    expect(notice).toHaveTextContent('Beta: a pasta não foi encontrada');
    expect(notice).toHaveTextContent('pedirá confirmação de clone');
  });

  it('deletes a project clone through the shared modal (D8)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ projects: [makeRunnerProject({ can_delete: true })] }),
    ]);
    const remove = vi.spyOn(api, 'deleteClone').mockResolvedValue(machine());
    renderPage();
    await user.click(await screen.findByRole('button', { name: DELETE_CLONE_LABEL }));
    const dialog = await screen.findByRole('dialog', { name: DELETE_CLONE_TITLE });
    expect(dialog).toHaveTextContent('/code/alpha');
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));
    expect(remove).toHaveBeenCalledWith('p1', 'r1', false, undefined);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('points an online machine with an old protocol to the runner update (D1)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ projects: [makeRunnerProject({ can_delete: false })] }),
    ]);
    renderPage();
    expect(await screen.findByText('Atualize o runner desta máquina para excluir clones.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: DELETE_CLONE_LABEL })).not.toBeInTheDocument();
  });

  it('renders consolidated physical clones with linked projects and removed clones (D15)', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({
        projects: [],
        clones: [
          {
            repo_name: 'acme/shared',
            path: '/code/shared',
            size_bytes: 4096,
            worktrees_size_bytes: 512,
            measured_at: '2026-12-01T10:00:00Z',
            last_activity_at: '2026-12-01T10:00:00Z',
            dirty: false,
            branch: 'main',
            off_default_branch: false,
            can_delete: true,
            projects: [
              { id: 'p1', name: 'Alpha', repository_id: 'repo-1', label: 'backend', unlinked: false, off_default_branch: false },
              { id: 'p2', name: 'Beta', repository_id: 'repo-2', label: 'api', unlinked: true, off_default_branch: false },
            ],
          },
        ],
        removed_clones: [
          {
            repo_name: 'acme/gone',
            path: '/code/gone',
            removed_externally_at: '2026-12-02T12:00:00Z',
            removal_reason: 'missing',
            projects: [
              { id: 'p3', name: 'Gamma', repository_id: 'repo-3', label: 'web', unlinked: false, off_default_branch: false },
            ],
          },
        ],
      }),
    ]);
    const removeRepo = vi.spyOn(api, 'deleteRepositoryClone').mockResolvedValue(machine());
    renderPage();

    expect(await screen.findByText('acme/shared')).toBeInTheDocument();
    expect(screen.getByText('Alpha · backend')).toBeInTheDocument();
    expect(screen.getByText('Beta · api (desvinculado)')).toBeInTheDocument();
    expect(screen.getByText('acme/gone')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: DELETE_CLONE_LABEL }));
    const dialog = await screen.findByRole('dialog', { name: DELETE_CLONE_TITLE });
    await user.click(within(dialog).getByRole('button', { name: DELETE_CLONE_LABEL }));
    expect(removeRepo).toHaveBeenCalledWith('p1', 'repo-1', 'r1', false, undefined);
  });
});

describe('isRunnerOnline', () => {
  const now = Date.parse('2026-11-12T12:00:00Z');
  const seen = (secondsAgo: number) => new Date(now - secondsAgo * 1000).toISOString();

  it('needs the server to see it online and a contact within 30 s', () => {
    expect(isRunnerOnline(makeRunner({ last_seen_at: seen(30) }), now)).toBe(true);
    expect(isRunnerOnline(makeRunner({ last_seen_at: seen(31) }), now)).toBe(false);
    expect(isRunnerOnline(makeRunner({ online: false, last_seen_at: seen(1) }), now)).toBe(false);
    expect(isRunnerOnline(makeRunner({ last_seen_at: null }), now)).toBe(true);
  });
});
