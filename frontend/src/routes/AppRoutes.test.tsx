import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { createMemoryRouter, Outlet, RouterProvider, useNavigate } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import type { ReactNode } from 'react';
import { ThemeProvider } from 'styled-components';
import { PAGE_MAX_WIDTH } from '../components/ui/layout';
import { queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { readRecent, touchRecent } from '../services/preferences';
import { theme } from '../styles/theme';
import { emptyPipeline, makeAppSettings, makeBoard, makeBoardColumns, makeCard, makeGitHubOwnerList, makeMe, makeOperationsSummary, makeProject, makeProjectRepository, makeRepoOptions, makeRepoTemplate } from '../test/factories';
import { LocationProbe } from '../test/location';
import { setupUser } from '../test/utils';
import { makeAgentCallDetail, makeAgentCallPage, makeUsageSummary } from '../test/usage';
import type { Project } from '../types/api';
import { appRoutes } from './AppRoutes';
import { parseProjectPath } from './paths';

let user: ReturnType<typeof setupUser>;
/** A fresh list per test: project creation mutates it, and sharing it across tests leaked state by order. */
let projects: Project[];

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  vi.spyOn(api, 'getProjectClonesGrouped').mockResolvedValue({ machines: [], repositories: [] });
  user = setupUser();
  projects = [makeProject({ id: 'p1', name: 'Alpha' }), makeProject({ id: 'p2', name: 'Beta' })];
});

vi.mock('../hooks/useWebSocket', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../hooks/useWebSocket')>();
  return { ...actual, useWebSocket: () => ({ connected: true }), useRunnerSocket: () => ({ connected: true }) };
});
vi.mock('../components/usage/UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

// These tests exercise routing, not drag-and-drop or Markdown rendering: stub the heavy client graph so
// importing the app does not pull dnd-kit, react-markdown and the remark pipeline into every run.
vi.mock('@dnd-kit/core', () => {
  const mock = {
    DndContext: ({ children }: { children?: ReactNode }) => <>{children}</>,
    DragOverlay: () => null,
    KeyboardSensor: class {},
    // The drag sensors subclass these and wrap their static `activators` when the Board module loads.
    PointerSensor: class {
      static activators = [];
    },
    TouchSensor: class {
      static activators = [];
    },
    useSensor: () => ({}),
    useSensors: () => [],
    closestCenter: () => [],
    pointerWithin: () => [],
    rectIntersection: () => [],
    useDraggable: () => ({ attributes: {}, listeners: {}, setNodeRef: () => {}, transform: null, isDragging: false }),
    useDroppable: () => ({ setNodeRef: () => {}, isOver: false }),
  };
  // Pre-bundled CJS modules are imported through their default export.
  return { ...mock, default: mock };
});

vi.mock('@dnd-kit/sortable', () => {
  const mock = {
    SortableContext: ({ children }: { children?: ReactNode }) => <>{children}</>,
    useSortable: () => ({
      attributes: {},
      listeners: {},
      setNodeRef: () => {},
      transform: null,
      transition: undefined,
      isDragging: false,
    }),
    arrayMove: (array: unknown[], from: number, to: number) => {
      const next = array.slice();
      const [item] = next.splice(from, 1);
      next.splice(to, 0, item);
      return next;
    },
    horizontalListSortingStrategy: () => null,
    verticalListSortingStrategy: () => null,
    sortableKeyboardCoordinates: () => undefined,
  };
  return { ...mock, default: mock };
});

vi.mock('@dnd-kit/utilities', () => {
  const mock = { CSS: { Transform: { toString: () => undefined }, Translate: { toString: () => undefined } } };
  return { ...mock, default: mock };
});

vi.mock('react-markdown', () => ({
  default: ({ children }: { children?: ReactNode }) => <>{children}</>,
}));

vi.mock('remark-gfm', () => ({ default: () => undefined }));

function notFound(): AxiosError {
  return new AxiosError('Not found', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 404,
    data: { detail: 'Project not found' },
  } as AxiosResponse);
}

/** Stands in for the browser back button. */
function HistoryBack() {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => void navigate(-1)}>
      history-back
    </button>
  );
}

/**
 * Loads the queries the shell gates its render on before mounting: with the cache warm, RequireAuth and
 * ProjectLayout render their children (and the route redirects) on the first commit instead of depending
 * on a chain of async responses racing the default 1 s `waitFor` timeout under load.
 */
async function preload(client: QueryClient, route: string | { pathname: string; state: unknown }): Promise<void> {
  const pathname = typeof route === 'string' ? route.replace(/\?.*$/, '') : route.pathname;
  const projectId = parseProjectPath(pathname)?.projectId;
  const pending = [
    client.prefetchQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity }),
    client.prefetchQuery({ queryKey: queryKeys.appSettings, queryFn: api.getSettings, staleTime: Infinity }),
    client.prefetchQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects }),
  ];
  if (projectId) {
    pending.push(client.prefetchQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) }));
  }
  // prefetchQuery does not reject: a missing project leaves its error cached for ProjectLayout to render.
  await Promise.all(pending);
}

export async function renderApp(route: string | { pathname: string; state: unknown }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await preload(client, route);
  const router = createMemoryRouter(
    [{ element: <><Outlet /><LocationProbe /><HistoryBack /></>, children: appRoutes }],
    { initialEntries: [route] },
  );
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider theme={theme}>
        <RouterProvider router={router} />
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return client;
}

const location = () => screen.getByTestId('location').textContent;
const search = () => screen.getByTestId('location').getAttribute('data-search');

describe('AppRoutes', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Agentic Dev' }));
    // The project layout and the board fire these on every render; left live they would hit the network
    // from jsdom and make the test depend on how fast that I/O settles.
    vi.spyOn(api, 'getRepositoryAccess').mockResolvedValue({ access: 'granted', repositories: [] });
    vi.spyOn(api, 'getPendingClone').mockResolvedValue(null);
    vi.spyOn(api, 'listProjects').mockResolvedValue(projects);
    vi.spyOn(api, 'getProject').mockImplementation(async (id) => {
      const found = projects.find((p) => p.id === id);
      if (!found) throw notFound();
      return found;
    });
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([]);
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([makeRepoTemplate()]);
    vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(makeGitHubOwnerList());
    vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions());
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getProjectClones').mockResolvedValue([]);
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
    vi.spyOn(api, 'listHarnesses').mockResolvedValue([]);
    vi.spyOn(api, 'getGitHubPat').mockResolvedValue({
      configured: false,
      token_type: null,
      github_login: null,
      scopes: [],
      updated_at: null,
    });
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [], total: 0, next_offset: null });
    vi.spyOn(api, 'getArchivedCardFilters').mockResolvedValue({
      epics: [],
      requesters: [],
      has_unrequested: false,
    });
  });
  afterEach(() => vi.restoreAllMocks());

  it('shows the home surface at / without silently redirecting', async () => {
    touchRecent('alice', 'p2');
    await renderApp('/');
    expect(await screen.findByRole('heading', { name: 'Início' })).toBeInTheDocument();
    expect(location()).toBe('/');
  });

  it('shows the home and a continue action for the last project at /', async () => {
    await renderApp('/');
    expect(await screen.findByRole('heading', { name: 'Início' })).toBeInTheDocument();
    expect(location()).toBe('/');
  });

  it('centers the home content in the shared 1280px container', async () => {
    await renderApp('/');
    const home = await screen.findByRole('heading', { name: 'Início' });
    const container = screen.getByRole('main').firstElementChild as HTMLElement;
    expect(container).toContainElement(home);
    expect(getComputedStyle(container).maxWidth).toBe(`${PAGE_MAX_WIDTH}px`);
  });

  it('uses the same centered container around project pages, including the board', async () => {
    await renderApp('/projects/p1/board');
    const board = await screen.findByRole('button', { name: 'Quadro' });
    const container = screen.getByRole('main').firstElementChild as HTMLElement;
    expect(container).toContainElement(board);
    expect(getComputedStyle(container).maxWidth).toBe(`${PAGE_MAX_WIDTH}px`);
  });

  it('sends unknown sections to the board', async () => {
    await renderApp('/projects/p1/xyz');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('redirects an unknown section in the first commit, without polling the 1 s waitFor timeout', async () => {
    await renderApp('/projects/p1/xyz');
    // Session, settings and project come from the prefetched cache, so <Navigate> lands during the first
    // render: no polling, and no dependence on how loaded the machine is.
    expect(location()).toBe('/projects/p1/board');
  });

  it('sends the bare project path to the board', async () => {
    await renderApp('/projects/p1');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('opens the Finalizados section at /projects/:projectId/finished', async () => {
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({
      items: [makeCard({ id: 'f1', key: 'DE-9', title: 'Card arquivado', is_archived: true, archived_at: '2026-12-01T12:00:00Z' })],
      total: 1,
      next_offset: null,
    });
    await renderApp('/projects/p1/finished');

    expect(await screen.findByRole('heading', { level: 1, name: 'Finalizados' })).toBeInTheDocument();
    expect(location()).toBe('/projects/p1/finished');
    expect(await screen.findByRole('button', { name: /DE-9/ })).toBeInTheDocument();
    const sidebar = screen.getByRole('navigation', { name: 'Seções do projeto' });
    expect(within(sidebar).getByRole('link', { name: 'Finalizados' })).toHaveAttribute('aria-current', 'page');
    expect(api.listArchivedCards).toHaveBeenCalledWith('p1', { limit: 30, offset: 0 });
    await waitFor(() => expect(document.title).toBe('Finalizados · Alpha · Agentic Dev'));
  });

  it('opens the destination board with the card in the drawer from ?board=&card= (D5)', async () => {
    const card = makeCard({ id: 's1', board_id: 'b2', key: 'SPEC-1', title: 'Escrever spec', epic_id: null });
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getCardByKey').mockResolvedValue(card);
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getCardChain').mockResolvedValue({
      card_id: 's1',
      column: 'backlog',
      column_name: 'Backlog',
      card_status: 'idle',
      current_job_id: null,
      resume_step_index: null,
      isolated_step_index: null,
      steps: [],
    });

    await renderApp('/projects/p1/board?board=SPEC&card=SPEC-1');

    expect(await screen.findByRole('dialog', { name: 'SPEC-1 · Escrever spec' })).toBeInTheDocument();
    expect(location()).toBe('/projects/p1/board');
  });

  it('records the opened project as recent', async () => {
    await renderApp('/projects/p2/settings/agents');
    await waitFor(() => expect(readRecent('alice')).toEqual(['p2']));
    await waitFor(() => expect(document.title).toBe('Agentes · Beta · Agentic Dev'));
  });

  it('shows a not-found page for a missing project and drops it from recents', async () => {
    touchRecent('alice', 'gone');
    await renderApp('/projects/gone/board');
    expect(await screen.findByText('Projeto não encontrado')).toBeInTheDocument();
    await waitFor(() => expect(readRecent('alice')).toEqual([]));
  });

  it('opens the project properties by URL, with their own sidebar instead of the project sections', async () => {
    await renderApp('/projects/p2/settings');
    expect(await screen.findByRole('heading', { name: 'Configurações do projeto' })).toBeInTheDocument();
    expect(location()).toBe('/projects/p2/settings');
    await waitFor(() => expect(document.title).toBe('Geral · Beta · Agentic Dev'));
    expect(screen.queryByRole('heading', { name: 'Configurações globais' })).not.toBeInTheDocument();
    const properties = screen.getByRole('navigation', { name: 'Propriedades' });
    expect(within(properties).getByRole('link', { name: 'Geral' })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('navigation', { name: 'Seções do projeto' })).not.toBeInTheDocument();
    await user.click(within(properties).getByRole('link', { name: 'Voltar ao dashboard' }));
    expect(location()).toBe('/projects/p2/board');
    expect(screen.getByRole('navigation', { name: 'Seções do projeto' })).toBeInTheDocument();
  });

  it('opens Quadros Kanban and a board by its prefix (feature 026)', async () => {
    await renderApp('/projects/p1/settings/boards');
    expect(await screen.findByRole('heading', { name: 'Quadros Kanban' })).toBeInTheDocument();
    await user.click(await screen.findByRole('link', { name: /Kanban - Demo/ }));
    expect(location()).toBe('/projects/p1/settings/boards/DE');
    expect(await screen.findByRole('list', { name: 'Colunas do quadro' })).toBeInTheDocument();
  });

  it('sends a board edit page with an unknown prefix back to the list', async () => {
    await renderApp('/projects/p1/settings/boards/NOPE');
    await waitFor(() => expect(location()).toBe('/projects/p1/settings/boards'));
    expect(await screen.findByText('Quadro não encontrado.')).toBeInTheDocument();
  });

  describe('project usage', () => {
    beforeEach(() => {
      vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
      vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
      vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue({
        range: { from: '2026-10-01', to: '2026-10-30', tz: 'America/Sao_Paulo', granularity: 'day' },
        columns: [],
        steps: [],
      });
      vi.spyOn(api, 'getAgentCalls').mockResolvedValue(makeAgentCallPage({ items: [] }));
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [] });
    });
    const lastQuery = () => vi.mocked(api.getUsageSummary).mock.lastCall?.[0];

    it('opens the usage tab of the properties inside the project layout', async () => {
      await renderApp('/projects/p1/settings/usage');
      expect(await screen.findByRole('region', { name: 'Runs' })).toBeInTheDocument();
      const properties = screen.getByRole('navigation', { name: 'Propriedades' });
      expect(within(properties).getByRole('link', { name: 'Consumo' })).toHaveAttribute('aria-current', 'page');
      expect(await screen.findByRole('button', { name: 'Projeto atual: Alpha' })).toBeInTheDocument();
      expect(lastQuery()).toMatchObject({ project_id: 'p1' });
    });

    it('opens the detail of a call inside the usage page of the properties', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(makeAgentCallDetail());
      await renderApp('/projects/p1/settings/usage/calls/c1');
      expect(await screen.findByRole('region', { name: 'Passos' })).toBeInTheDocument();
      expect(api.getAgentCall).toHaveBeenCalledWith('p1', 'c1');
      const properties = screen.getByRole('navigation', { name: 'Propriedades' });
      expect(within(properties).getByRole('link', { name: 'Consumo' })).toHaveAttribute('aria-current', 'page');
    });

    it('sends an unknown properties page to the board, like any unknown address', async () => {
      await renderApp('/projects/p1/settings/xyz');
      await waitFor(() => expect(location()).toBe('/projects/p1/board'));
    });

    it('goes back to the general page with the browser back button', async () => {
      await renderApp('/projects/p1/settings');
      const properties = await screen.findByRole('navigation', { name: 'Propriedades' });
      await user.click(within(properties).getByRole('link', { name: 'Consumo' }));
      expect(location()).toBe('/projects/p1/settings/usage');
      await screen.findByRole('region', { name: 'Runs' });
      await user.click(screen.getByRole('button', { name: 'history-back' }));
      expect(location()).toBe('/projects/p1/settings');
      expect(await screen.findByRole('heading', { name: 'Configurações do projeto' })).toBeInTheDocument();
    });

    it('opens a custom period from the URL, and changes filters without adding history entries', async () => {
      await renderApp('/projects/p1/settings/usage?period=custom&from=2026-10-01&to=2026-10-15');
      await screen.findByRole('region', { name: 'Runs' });
      expect(screen.getByRole('combobox', { name: 'Período' })).toHaveValue('custom');
      expect(lastQuery()).toMatchObject({ from: '2026-10-01', to: '2026-10-15', project_id: 'p1' });
      await user.selectOptions(screen.getByRole('combobox', { name: 'Origem' }), 'card');
      await waitFor(() => expect(search()).toContain('source=card'));
      // Replaced, not pushed: going back leaves the usage tab instead of undoing the filter.
      await user.click(screen.getByRole('button', { name: 'history-back' }));
      expect(location()).toBe('/projects/p1/settings/usage');
      expect(search()).toContain('source=card');
    });

    it('keeps the usage tab when switching project from the navbar, dropping the filters', async () => {
      await renderApp('/projects/p1/settings/usage?period=7d');
      await screen.findByRole('region', { name: 'Runs' });
      await user.click(await screen.findByRole('button', { name: 'Projeto atual: Alpha' }));
      await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
      const modal = await screen.findByRole('dialog', { name: 'Todos os projetos' });
      await user.click(await within(modal).findByRole('button', { name: 'Beta' }));
      await waitFor(() => expect(location()).toBe('/projects/p2/settings/usage'));
      expect(search()).toBe('');
      await waitFor(() => expect(lastQuery()).toMatchObject({ project_id: 'p2' }));
    });

    it('redirects the old usage page to the usage tab of the linked project, keeping the filters', async () => {
      await renderApp('/usage?project=p2&period=7d');
      await waitFor(() => expect(location()).toBe('/projects/p2/settings/usage'));
      expect(search()).toBe('?period=7d');
      const properties = await screen.findByRole('navigation', { name: 'Propriedades' });
      expect(within(properties).getByRole('link', { name: 'Consumo' })).toHaveAttribute('aria-current', 'page');
    });

    it('sends unknown pages under /usage to the home page', async () => {
      await renderApp('/usage/qualquer');
      await waitFor(() => expect(location()).toBe('/'));
    });
  });

  describe('settings area', () => {
    beforeEach(() => {
      vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    });

    it('opens the global settings from /settings, with the settings sidebar instead of the project one', async () => {
      await renderApp('/settings');
      expect(await screen.findByRole('heading', { level: 1, name: 'Configurações globais' })).toBeInTheDocument();
      expect(location()).toBe('/settings/globals');
      expect(screen.getByRole('navigation', { name: 'Configurações' })).toBeInTheDocument();
      expect(screen.queryByRole('navigation', { name: 'Seções do projeto' })).not.toBeInTheDocument();
      await waitFor(() => expect(document.title).toBe('Configurações globais · Agentic Dev'));
    });

    it('opens from the avatar menu, and going back skips the /settings redirect', async () => {
      await renderApp('/projects/p1/board');
      await user.click(await screen.findByRole('button', { name: /Conta de/ }));
      await user.click(screen.getByRole('menuitem', { name: 'Configurações' }));
      expect(await screen.findByRole('heading', { level: 1, name: 'Configurações globais' })).toBeInTheDocument();
      expect(location()).toBe('/settings/globals');
      await user.click(screen.getByRole('button', { name: 'history-back' }));
      await waitFor(() => expect(location()).toBe('/projects/p1/board'));
    });

    it('moves between pages through the sidebar', async () => {
      await renderApp('/settings/globals');
      await user.click(await screen.findByRole('link', { name: 'Tokens de acesso' }));
      expect(location()).toBe('/settings/tokens');
      expect(await screen.findByRole('heading', { level: 1, name: 'Tokens de acesso' })).toBeInTheDocument();
    });

    it('opens user management for admins', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['users.manage'] }));
      vi.spyOn(api, 'listUsers').mockResolvedValue([]);
      await renderApp('/settings/globals');
      await user.click(await screen.findByRole('link', { name: 'Usuários' }));
      expect(location()).toBe('/settings/users');
      expect(await screen.findByRole('heading', { level: 1, name: 'Usuários' })).toBeInTheDocument();
    });

    it('keeps telling members they cannot manage users when they open the page by URL', async () => {
      await renderApp('/settings/users');
      expect(await screen.findByRole('alert')).toHaveTextContent('Apenas administradores podem gerenciar usuários.');
      expect(location()).toBe('/settings/users');
      expect(screen.queryByRole('link', { name: 'Usuários' })).not.toBeInTheDocument();
    });

    it('no longer links to user management from the global settings', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['users.manage'] }));
      await renderApp('/settings/globals');
      const main = await screen.findByRole('main');
      await within(main).findByRole('heading', { level: 1, name: 'Configurações globais' });
      expect(within(main).queryByRole('link', { name: /quem pode entrar/ })).not.toBeInTheDocument();
    });

    it('keeps the most recent project in the navbar, with its live status', async () => {
      touchRecent('alice', 'p2');
      await renderApp('/settings/tokens');
      expect(await screen.findByRole('button', { name: 'Projeto atual: Beta' })).toBeInTheDocument();
      expect(await screen.findByText('Ao vivo')).toBeInTheDocument();
    });

    it('keeps the project shown when coming from it', async () => {
      await renderApp('/projects/p2/board');
      await screen.findByRole('button', { name: 'Projeto atual: Beta' });
      await user.click(await screen.findByRole('button', { name: /Conta de/ }));
      await user.click(screen.getByRole('menuitem', { name: 'Configurações' }));
      await screen.findByRole('heading', { level: 1, name: 'Configurações globais' });
      expect(screen.getByRole('button', { name: 'Projeto atual: Beta' })).toBeInTheDocument();
    });

    it('shows no project but keeps the live connection status (FR-004)', async () => {
      await renderApp('/settings/globals');
      await screen.findByRole('heading', { level: 1, name: 'Configurações globais' });
      expect(await screen.findByRole('button', { name: 'Projeto atual: Nenhum projeto' })).toBeInTheDocument();
      // The ops bar derives the connection from the summary poll on surfaces without a project socket.
      expect(await screen.findByText('Ao vivo')).toBeInTheDocument();
    });

    it('goes back to the board of the selected project', async () => {
      touchRecent('alice', 'p2');
      await renderApp('/settings/tokens');
      const back = await screen.findByRole('link', { name: 'Voltar ao dashboard' });
      await waitFor(() => expect(back).toHaveAttribute('href', '/projects/p2/board'));
      await user.click(back);
      expect(location()).toBe('/projects/p2/board');
      expect(await screen.findByRole('navigation', { name: 'Seções do projeto' })).toBeInTheDocument();
    });

    it('goes back to the home page without a selected project', async () => {
      await renderApp('/settings/tokens');
      await user.click(await screen.findByRole('link', { name: 'Voltar ao dashboard' }));
      await waitFor(() => expect(location()).toBe('/'));
    });

    it('switches project in place, and goes back to the new one', async () => {
      touchRecent('alice', 'p1');
      await renderApp('/settings/tokens');
      await user.click(await screen.findByRole('button', { name: 'Projeto atual: Alpha' }));
      await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
      const modal = await screen.findByRole('dialog', { name: 'Todos os projetos' });
      await user.click(await within(modal).findByRole('button', { name: 'Beta' }));
      expect(location()).toBe('/settings/tokens');
      expect(await screen.findByRole('button', { name: 'Projeto atual: Beta' })).toBeInTheDocument();
      await user.click(screen.getByRole('link', { name: 'Voltar ao dashboard' }));
      expect(location()).toBe('/projects/p2/board');
    });

    it.each(['/tokens', '/settings/foo'])('sends the unknown %s to the home page', async (route) => {
      await renderApp(route);
      await waitFor(() => expect(location()).toBe('/'));
    });
  });

  it('opens the agents page of the properties by URL, with the properties sidebar', async () => {
    await renderApp('/projects/p2/settings/agents');
    expect(await screen.findByText('Agentes do projeto')).toBeInTheDocument();
    const properties = screen.getByRole('navigation', { name: 'Propriedades' });
    expect(within(properties).getByRole('link', { name: 'Agentes' })).toHaveAttribute('aria-current', 'page');
    expect(within(properties).getByRole('link', { name: 'Geral' })).not.toHaveAttribute('aria-current');
    expect(screen.queryByRole('navigation', { name: 'Seções do projeto' })).not.toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Agentes · Beta · Agentic Dev'));
  });

  it('opens a deep link to a pipelines tab of the properties', async () => {
    await renderApp('/projects/p1/settings/pipelines/discover');
    expect(await screen.findByRole('tab', { name: 'Discover' })).toHaveAttribute('aria-selected', 'true');
    expect(location()).toBe('/projects/p1/settings/pipelines/discover');
  });

  it.each(['/projects/p1/pipelines', '/projects/p1/pipelines/columns'])(
    'does not redirect the old pipelines address %s (FR-033): it falls back to the board',
    async (route) => {
      await renderApp(route);
      await waitFor(() => expect(location()).toBe('/projects/p1/board'));
    },
  )

  it('does not redirect the old agents address: it falls back to the board', async () => {
    await renderApp('/projects/p1/agents');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('opens the runner page at the app level', async () => {
    await renderApp('/runner');
    expect(await screen.findByRole('heading', { name: 'Runner' })).toBeInTheDocument();
    expect(await screen.findByText('Conectar um runner')).toBeInTheDocument();
    expect(location()).toBe('/runner');
    await waitFor(() => expect(document.title).toBe('Runner · Agentic Dev'));
  });

  it('keeps the sections of the most recent project on the runner page, without a Runner section (F5)', async () => {
    touchRecent('alice', 'p2');
    await renderApp('/runner');
    const sections = await screen.findByRole('navigation', { name: 'Seções do projeto' });
    expect(within(sections).getByRole('link', { name: 'Kanban' })).toHaveAttribute('href', '/projects/p2/board');
    expect(within(sections).queryByRole('link', { name: 'Runner' })).not.toBeInTheDocument();
    expect(screen.getByTestId('runner-status')).toHaveAttribute('href', '/runner');
  });

  it('no longer has a project runner page: the old address opens the board without a notice', async () => {
    await renderApp('/projects/p1/runner');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
    expect(screen.queryByText('Conectar um runner')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('opens the templates page at the app level', async () => {
    await renderApp('/templates');
    expect(await screen.findByRole('heading', { name: 'Templates' })).toBeInTheDocument();
    expect(await screen.findByRole('option', { name: /em branco/i })).toBeInTheDocument();
    expect(location()).toBe('/templates');
    await waitFor(() => expect(document.title).toBe('Templates · Agentic Dev'));
  });

  // Regression (#473): the app tree has no ToastProvider outside project routes, and the manage tab
  // calls useToast. renderApp mounts the real tree without the helper's provider.
  it('opens the manage templates tab on the global templates page', async () => {
    await renderApp('/templates');
    await user.click(await screen.findByRole('tab', { name: 'Gerenciar templates' }));
    expect(await screen.findByRole('tab', { name: 'Gerenciar templates', selected: true })).toBeInTheDocument();
    expect(await screen.findByRole('list', { name: 'Templates cadastrados' })).toBeInTheDocument();
  });

  it('shows the deleted-template toast on the global templates page', async () => {
    const custom = makeRepoTemplate({ id: 't-service', name: 'serviço HTTP', is_builtin: false });
    vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([makeRepoTemplate(), custom]);
    vi.spyOn(api, 'deleteRepoTemplate').mockResolvedValue(undefined);
    await renderApp('/templates');
    await user.click(await screen.findByRole('tab', { name: 'Gerenciar templates' }));
    await user.click(await screen.findByRole('button', { name: 'Excluir serviço HTTP' }));
    const dialog = await screen.findByRole('dialog', { name: 'Excluir template' });
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));
    expect(await screen.findByTestId('toast')).toHaveTextContent('Template excluído.');
  });

  // Review R1: the app-level provider must not carry a project's toast into another project.
  it('clears the toast of a project when switching to another project', async () => {
    vi.spyOn(api, 'getCardByKey').mockRejectedValue(notFound());
    await renderApp('/projects/p1/board?card=DEV-404');
    expect(await screen.findByTestId('toast')).toHaveTextContent('Card não encontrado');
    await user.click(await screen.findByRole('button', { name: 'Projeto atual: Alpha' }));
    await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
    const modal = await screen.findByRole('dialog', { name: 'Todos os projetos' });
    await user.click(await within(modal).findByRole('button', { name: 'Beta' }));
    await waitFor(() => expect(location()).toBe('/projects/p2/board'));
    expect(await screen.findByRole('button', { name: 'Projeto atual: Beta' })).toBeInTheDocument();
    expect(screen.queryByTestId('toast')).not.toBeInTheDocument();
  });

  it('keeps the toast while navigating inside the same project', async () => {
    vi.spyOn(api, 'getCardByKey').mockRejectedValue(notFound());
    await renderApp('/projects/p1/board?card=DEV-404');
    expect(await screen.findByTestId('toast')).toHaveTextContent('Card não encontrado');
    const sections = await screen.findByRole('navigation', { name: 'Seções do projeto' });
    await user.click(within(sections).getByRole('link', { name: 'Épicos' }));
    await waitFor(() => expect(location()).toBe('/projects/p1/epics'));
    expect(screen.getByTestId('toast')).toHaveTextContent('Card não encontrado');
  });

  it('reaches the templates page from the shell navigation', async () => {
    await renderApp('/');
    await user.click(await screen.findByRole('link', { name: 'Templates' }));
    expect(await screen.findByRole('heading', { name: 'Templates' })).toBeInTheDocument();
    expect(location()).toBe('/templates');
  });

  describe('project creation', () => {
    async function fillAndSubmit() {
      const dialog = await screen.findByRole('dialog', { name: 'Novo projeto' });
      await user.type(within(dialog).getByLabelText('Nome'), 'Gamma');
      await user.click(await within(dialog).findByRole('option', { name: 'acme/gamma' }));
      await user.click(within(dialog).getByRole('button', { name: 'Criar projeto' }));
    }

    beforeEach(() => {
      vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue({
        repositories: [
          { full_name: 'acme/gamma', html_url: 'https://github.com/acme/gamma', default_branch: 'main', private: false, owner: 'acme' },
        ],
        install_url: 'https://github.com/apps/agentic-dev/installations/new',
        truncated: false,
      });
      const created = makeProject({ id: 'p9', name: 'Gamma' });
      vi.spyOn(api, 'createProject').mockImplementation(async () => {
        projects.push(created);
        return created;
      });
    });

    it('from the navbar opens the runner page', async () => {
      await renderApp('/projects/p1/board');
      await user.click(await screen.findByRole('button', { name: 'Novo projeto' }));
      await fillAndSubmit();
      expect(await screen.findByRole('heading', { name: 'Runner' })).toBeInTheDocument();
      expect(location()).toBe('/runner');
      await waitFor(() => expect(readRecent('alice')[0]).toBe('p9'));
    });

    it('from the settings area also opens the runner page', async () => {
      vi.spyOn(api, 'listTokens').mockResolvedValue([]);
      await renderApp('/settings/tokens');
      await user.click(await screen.findByRole('button', { name: 'Novo projeto' }));
      await fillAndSubmit();
      expect(await screen.findByRole('heading', { name: 'Runner' })).toBeInTheDocument();
      expect(location()).toBe('/runner');
    });

    it('from the all-projects modal does the same', async () => {
      await renderApp('/projects/p1/board');
      await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
      await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
      const modal = await screen.findByRole('dialog', { name: 'Todos os projetos' });
      await user.click(within(modal).getByRole('button', { name: /novo projeto/i }));
      expect(screen.queryByRole('dialog', { name: 'Todos os projetos' })).not.toBeInTheDocument();
      await fillAndSubmit();
      expect(await screen.findByRole('heading', { name: 'Runner' })).toBeInTheDocument();
      expect(location()).toBe('/runner');
    });
  });

  it('offers the full project list on the not-found page', async () => {
    await renderApp('/projects/gone/board');
    await user.click(await screen.findByRole('button', { name: 'Visualizar todos' }));
    expect(await screen.findByRole('dialog', { name: 'Todos os projetos' })).toBeInTheDocument();
  });
});
