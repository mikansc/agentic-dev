import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { readRecent, touchRecent } from '../../services/preferences';
import { makeProject, makeProjectRepository } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { AllProjectsModal } from './AllProjectsModal';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const projects = [
  makeProject({ id: 'p1', name: 'Demo' }),
  makeProject({
    id: 'p2',
    name: 'Ágil Board',
    repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/agil', repo_slug: 'acme/agil' })],
  }),
  ...Array.from({ length: 10 }, (_, i) => makeProject({ id: `x${i}`, name: `Serviço ${i}` })),
];

function renderModal(client?: QueryClient) {
  const onClose = vi.fn();
  const onCreateProject = vi.fn();
  renderWithProviders(<AllProjectsModal onClose={onClose} onCreateProject={onCreateProject} />, {
    client,
    route: '/projects/p1/settings/agents',
    path: '/projects/:projectId/*',
  });
  return { onClose, onCreateProject };
}

const rows = () => within(screen.getAllByRole('rowgroup')[1]!).getAllByRole('row');

describe('AllProjectsModal', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    vi.spyOn(api, 'listProjects').mockResolvedValue(projects);
  });
  afterEach(() => vi.restoreAllMocks());

  it('lists every project in a table with the current one marked', async () => {
    renderModal();
    expect(screen.getByRole('dialog', { name: 'Todos os projetos' })).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'Buscar projeto por nome' })).toHaveFocus();
    await screen.findByText('Ágil Board');
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Nome', 'Repositórios']);
    expect(rows()).toHaveLength(12);
    expect(within(rows()[0]!).getByText('Atual')).toBeInTheDocument();
  });

  it('truncates the repository URL on a single line', async () => {
    renderModal();
    const url = await screen.findByText('https://github.com/acme/agil');
    expect(url.tagName).toBe('DIV');
    expect(url).toHaveStyle({ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' });
  });

  it('shows all repository labels in the title tooltip for multi-repository projects', async () => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([
      makeProject({
        id: 'p-multi',
        name: 'Suite',
        repositories: [
          makeProjectRepository({ id: 'r1', label: 'api' }),
          makeProjectRepository({ id: 'r2', label: 'web' }),
          makeProjectRepository({ id: 'r3', label: 'worker' }),
        ],
      }),
    ]);
    renderModal();
    const summary = await screen.findByText('3 repositórios · api, web…');
    expect(summary.closest('td')).toHaveAttribute('title', 'api, web, worker');
  });

  it('keeps the focus on the search once the list arrives', async () => {
    renderModal();
    await screen.findByText('Ágil Board');
    expect(screen.getByRole('searchbox')).toHaveFocus();
  });

  it('filters by name ignoring case and accents', async () => {
    renderModal();
    await screen.findByText('Ágil Board');
    const search = screen.getByRole('searchbox');
    await user.type(search, 'agil');
    expect(rows()).toHaveLength(1);
    expect(screen.getByText('Ágil Board')).toBeInTheDocument();
    await user.clear(search);
    await user.type(search, 'AGIL');
    expect(rows()).toHaveLength(1);
  });

  it('says when nothing matches', async () => {
    renderModal();
    await screen.findByText('Ágil Board');
    await user.type(screen.getByRole('searchbox'), 'zzz');
    expect(screen.getByText('Nenhum projeto corresponde à busca.')).toBeInTheDocument();
  });

  it('opens a project keeping the current section', async () => {
    const { onClose } = renderModal();
    await user.click(await screen.findByRole('button', { name: 'Ágil Board' }));
    expect(onClose).toHaveBeenCalled();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p2/settings/agents');
  });

  it('starts project creation', async () => {
    const { onCreateProject } = renderModal();
    await user.click(screen.getByRole('button', { name: /novo projeto/i }));
    expect(onCreateProject).toHaveBeenCalled();
  });

  it('refreshes the project list when opened, even if the cached list is fresh', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    client.setQueryData(queryKeys.projects, projects.slice(0, 1));
    renderModal(client);
    await waitFor(() => expect(api.listProjects).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('Ágil Board')).toBeInTheDocument();
  });

  it('in the settings area, selects the project without leaving the page', async () => {
    touchRecent('anonymous', 'p1');
    const onClose = vi.fn();
    renderWithProviders(<AllProjectsModal onClose={onClose} onCreateProject={vi.fn()} />, { route: '/settings/tokens' });
    await screen.findByText('Ágil Board');
    await waitFor(() => expect(within(rows()[0]!).getByText('Atual')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: 'Ágil Board' }));
    expect(onClose).toHaveBeenCalled();
    expect(screen.getByTestId('location')).toHaveTextContent('/settings/tokens');
    expect(readRecent('anonymous')[0]).toBe('p2');
  });
});
