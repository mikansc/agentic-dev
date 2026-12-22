import { act, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router';
import { useToast } from '../ui';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Project } from '../../types/api';
import { ProjectLayout } from './ProjectLayout';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getRepositoryAccess').mockResolvedValue({ access: 'granted', repositories: [] });
  vi.spyOn(api, 'getPendingClone').mockResolvedValue(null);
});

vi.mock('../../hooks/useWebSocket', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../hooks/useWebSocket')>();
  return { ...actual, useWebSocket: () => ({ connected: true }) };
});

vi.mock('../../hooks/useRecentProjects', () => ({
  useRecentProjects: () => ({ ready: false, touch: vi.fn(), remove: vi.fn() }),
}));

async function renderLayout(project: Project, route = '/projects/p1/kanban') {
  vi.spyOn(api, 'getProject').mockResolvedValue(project);
  const result = renderWithProviders(<ProjectLayout />, { route, path: '/projects/:projectId/*' });
  const nav = await screen.findByRole('navigation', { name: 'Localização' });
  const heading = within(nav).getByRole('heading', { level: 1 });
  return { ...result, nav, heading, header: screen.getByRole('banner') };
}

function ToastProbe() {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast({ message: 'Toast do projeto' })}>
      Mostrar toast do projeto
    </button>
  );
}

describe('ProjectLayout toast', () => {
  afterEach(() => vi.restoreAllMocks());

  it('hosts the toast for the project pages (D6)', async () => {
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
    renderWithProviders(
      <Routes>
        <Route path="/projects/:projectId" element={<ProjectLayout />}>
          <Route path="board" element={<ToastProbe />} />
        </Route>
      </Routes>,
      { route: '/projects/p1/board' },
    );

    await user.click(await screen.findByRole('button', { name: 'Mostrar toast do projeto' }));
    expect(screen.getByTestId('toast')).toHaveTextContent('Toast do projeto');
  });
});

describe('ProjectLayout header', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows the location bar with the project name once, not the repository URL (H1)', async () => {
    const { header, nav } = await renderLayout(makeProject());
    expect(within(nav).getByRole('link', { name: 'Demo' })).toHaveAttribute('href', '/projects/p1/board');
    expect(within(header).queryByText(/github\.com\/acme\/demo/)).not.toBeInTheDocument();
  });

  it('shows the description below the location bar (H2)', async () => {
    const { header, heading } = await renderLayout(makeProject({ description: 'Plataforma de orquestração de agentes' }));
    const description = within(header).getByTestId('project-description');
    expect(description).toHaveTextContent('Plataforma de orquestração de agentes');
    expect(heading.compareDocumentPosition(description) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('renders markup in the description as literal text (H4)', async () => {
    const { header } = await renderLayout(makeProject({ description: '<b>teste</b>' }));
    expect(within(header).getByTestId('project-description')).toHaveTextContent('<b>teste</b>');
    expect(header.querySelector('b')).toBeNull();
  });

  it('updates the description when the project cache changes, without remounting (H5)', async () => {
    const project = makeProject({ description: 'antiga' });
    const { client, heading } = await renderLayout(project);
    act(() => client.setQueryData(queryKeys.project('p1'), { ...project, description: 'nova' }));
    await waitFor(() => expect(screen.getByTestId('project-description')).toHaveTextContent('nova'));
    expect(screen.getByRole('heading', { level: 1 })).toBe(heading);
  });

  it.each(['/projects/p1/settings', '/projects/p1/deliveries', '/projects/p1/pipelines'])(
    'shows the description on %s (H6)',
    async (route) => {
      const { header } = await renderLayout(makeProject({ description: 'Descrição' }), route);
      expect(within(header).getByTestId('project-description')).toHaveTextContent('Descrição');
    },
  );

  it.each([null, '', '   \n '])('shows only the location bar when the description is %j (H3)', async (description) => {
    const { header } = await renderLayout(makeProject({ description }));
    expect(within(header).queryByTestId('project-description')).not.toBeInTheDocument();
    expect(header.children).toHaveLength(1);
  });

  it('hides the description once it is cleared', async () => {
    const project = makeProject({ description: 'algo' });
    const { client } = await renderLayout(project);
    act(() => client.setQueryData(queryKeys.project('p1'), { ...project, description: null }));
    await waitFor(() => expect(screen.queryByTestId('project-description')).not.toBeInTheDocument());
  });

  it('shows a description added later', async () => {
    const project = makeProject({ description: null });
    const { client } = await renderLayout(project);
    act(() => client.setQueryData(queryKeys.project('p1'), { ...project, description: 'nova' }));
    expect(await screen.findByTestId('project-description')).toHaveTextContent('nova');
  });
});

describe('ProjectLayout repository access', () => {
  afterEach(() => vi.restoreAllMocks());

  it('warns naming the denied repositories, without blocking, when the user has partial or no access', async () => {
    vi.spyOn(api, 'getRepositoryAccess').mockResolvedValue({
      access: 'denied',
      repositories: [
        { repo_url: 'https://github.com/acme/demo', label: 'acme/demo', access: 'granted' },
        { repo_url: 'https://github.com/acme/api', label: 'API', access: 'denied' },
        { repo_url: 'https://github.com/acme/web', label: 'acme/web', access: 'denied' },
      ],
    });
    await renderLayout(makeProject());
    expect(
      await screen.findByText(
        'Você não tem acesso no GitHub a: API, acme/web. Peça acesso a esses repositórios para disparar agentes neste projeto.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
  });

  it.each(['granted', 'unknown'] as const)('shows nothing when access is %s', async (access) => {
    const check = vi.spyOn(api, 'getRepositoryAccess').mockResolvedValue({
      access,
      repositories: [{ repo_url: 'https://github.com/acme/demo', label: 'acme/demo', access }],
    });
    await renderLayout(makeProject());
    await waitFor(() => expect(check).toHaveBeenCalledWith('p1'));
    expect(screen.queryByText(/não tem acesso/)).not.toBeInTheDocument();
  });
});
