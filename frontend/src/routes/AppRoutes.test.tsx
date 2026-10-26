import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, type AxiosResponse } from 'axios';
import { MemoryRouter } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { readRecent, touchRecent } from '../services/preferences';
import { theme } from '../styles/theme';
import { emptyPipeline, LocationProbe, makeAppSettings, makeMe, makeProject } from '../test/utils';
import type { Project } from '../types/api';
import { AppRoutes } from './AppRoutes';

vi.mock('../hooks/useWebSocket', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../hooks/useWebSocket')>();
  return { ...actual, useWebSocket: () => ({ connected: true }) };
});

const projects = [makeProject({ id: 'p1', name: 'Alpha' }), makeProject({ id: 'p2', name: 'Beta' })];

function notFound(): AxiosError {
  return new AxiosError('Not found', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 404,
    data: { detail: 'Project not found' },
  } as AxiosResponse);
}

export function renderApp(route: string | { pathname: string; state: unknown }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider theme={theme}>
        <MemoryRouter initialEntries={[route]}>
          <AppRoutes />
          <LocationProbe />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return client;
}

const location = () => screen.getByTestId('location').textContent;

describe('AppRoutes', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Agentic Dev' }));
    vi.spyOn(api, 'listProjects').mockResolvedValue(projects);
    vi.spyOn(api, 'getProject').mockImplementation(async (id) => {
      const found = projects.find((p) => p.id === id);
      if (!found) throw notFound();
      return found;
    });
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('opens the most recent project from /', async () => {
    touchRecent('alice', 'p2');
    renderApp('/');
    await waitFor(() => expect(location()).toBe('/projects/p2/board'));
  });

  it('opens the first project from / without history', async () => {
    renderApp('/');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('sends unknown sections to the board', async () => {
    renderApp('/projects/p1/xyz');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('sends the bare project path to the board', async () => {
    renderApp('/projects/p1');
    await waitFor(() => expect(location()).toBe('/projects/p1/board'));
  });

  it('records the opened project as recent', async () => {
    renderApp('/projects/p2/agents');
    await waitFor(() => expect(readRecent('alice')).toEqual(['p2']));
    await waitFor(() => expect(document.title).toBe('Agentes · Beta · Agentic Dev'));
  });

  it('shows a not-found page for a missing project and drops it from recents', async () => {
    touchRecent('alice', 'gone');
    renderApp('/projects/gone/board');
    expect(await screen.findByText('Projeto não encontrado')).toBeInTheDocument();
    await waitFor(() => expect(readRecent('alice')).toEqual([]));
  });

  it('opens the settings page by URL', async () => {
    renderApp('/projects/p2/settings');
    expect(await screen.findByRole('heading', { name: 'Configurações do projeto' })).toBeInTheDocument();
    expect(location()).toBe('/projects/p2/settings');
    await waitFor(() => expect(document.title).toBe('Configurações · Beta · Agentic Dev'));
    expect(screen.queryByRole('heading', { name: 'Configurações globais' })).not.toBeInTheDocument();
  });

  it('opens the global settings page by URL, without the project sidebar', async () => {
    renderApp('/settings');
    expect(await screen.findByRole('heading', { level: 1, name: 'Configurações globais' })).toBeInTheDocument();
    expect(location()).toBe('/settings');
    expect(screen.queryByRole('navigation', { name: 'Seções do projeto' })).not.toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Configurações globais · Agentic Dev'));
  });

  it('opens the global settings from the navbar inside a project', async () => {
    renderApp('/projects/p1/board');
    await userEvent.click(await screen.findByRole('link', { name: 'Configurações globais' }));
    expect(location()).toBe('/settings');
    expect(await screen.findByRole('heading', { level: 1, name: 'Configurações globais' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Seções do projeto' })).not.toBeInTheDocument();
  });

  it('opens a deep link to a pipelines tab', async () => {
    renderApp('/projects/p1/pipelines/columns');
    expect(await screen.findByText('Nenhum agente cadastrado')).toBeInTheDocument();
    expect(location()).toBe('/projects/p1/pipelines/columns');
  });

  it('shows a fresh runner token from history state once, without putting it in the URL', async () => {
    renderApp({ pathname: '/projects/p1/runner', state: { runnerToken: 'proj_tok_secret' } });
    expect(await screen.findByTestId('runner-command')).toHaveTextContent('proj_tok_secret');
    expect(location()).toBe('/projects/p1/runner');
  });

  it('opens the runner page from the navbar status, with no sidebar item selected', async () => {
    renderApp('/projects/p1/board');
    await userEvent.click(await screen.findByTestId('runner-status'));
    expect(location()).toBe('/projects/p1/runner');
    expect(await screen.findByText('Local Runner')).toBeInTheDocument();
    const sections = screen.getByRole('navigation', { name: 'Seções do projeto' });
    for (const link of within(sections).getAllByRole('link')) expect(link).not.toHaveAttribute('aria-current');
  });

  it('updates the navbar status when the runner connects', async () => {
    const client = renderApp('/projects/p1/board');
    expect(await screen.findByText('Runner offline')).toBeInTheDocument();
    act(() => client.setQueryData<Project>(queryKeys.project('p1'), { ...projects[0]!, runner_online: true }));
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
  });

  describe('project creation', () => {
    async function fillAndSubmit() {
      const dialog = await screen.findByRole('dialog', { name: 'Novo projeto' });
      await userEvent.type(within(dialog).getByLabelText('Nome'), 'Gamma');
      await userEvent.click(await within(dialog).findByRole('option', { name: 'acme/gamma' }));
      await userEvent.click(within(dialog).getByRole('button', { name: 'Criar projeto' }));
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
        return { ...created, runner_token: 'proj_tok_secret' };
      });
    });
    afterEach(() => {
      projects.splice(2);
    });

    it('from the navbar opens the new project runner page with the token, keeping it out of the URL', async () => {
      renderApp('/projects/p1/board');
      await userEvent.click(await screen.findByRole('button', { name: 'Novo projeto' }));
      await fillAndSubmit();
      expect(await screen.findByTestId('runner-command')).toHaveTextContent('proj_tok_secret');
      expect(location()).toBe('/projects/p9/runner');
      await waitFor(() => expect(readRecent('alice')[0]).toBe('p9'));
    });

    it('from the all-projects modal does the same', async () => {
      renderApp('/projects/p1/board');
      await userEvent.click(await screen.findByRole('button', { name: /Projeto atual/ }));
      await userEvent.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
      const modal = await screen.findByRole('dialog', { name: 'Todos os projetos' });
      await userEvent.click(within(modal).getByRole('button', { name: /novo projeto/i }));
      expect(screen.queryByRole('dialog', { name: 'Todos os projetos' })).not.toBeInTheDocument();
      await fillAndSubmit();
      expect(await screen.findByTestId('runner-command')).toHaveTextContent('proj_tok_secret');
      expect(location()).toBe('/projects/p9/runner');
    });
  });

  it('offers the full project list on the not-found page', async () => {
    renderApp('/projects/gone/board');
    await userEvent.click(await screen.findByRole('button', { name: 'Visualizar todos' }));
    expect(await screen.findByRole('dialog', { name: 'Todos os projetos' })).toBeInTheDocument();
  });
});
