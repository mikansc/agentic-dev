import { act, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyServerEvent, queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { emptyPipeline, makeAppSettings, makeIdea, makeProject } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { GitHubIssue, IdeaSummary, Pipeline } from '../types/api';
import { DiscoverPage } from './DiscoverPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const linked: Pipeline = { ...emptyPipeline(), discover: [{ agent_id: 'disc', chain_previous: false }] };

function summary(overrides: Partial<IdeaSummary> = {}): IdeaSummary {
  const { messages: _m, active_turn: _t, draft: _d, initial_text: _i, closed_at: _c, discarded_at: _x, ...rest } = makeIdea();
  return { ...rest, ...overrides };
}

function renderPage({ items = [] as IdeaSummary[], pipeline = linked } = {}) {
  vi.spyOn(api, 'listIdeas').mockResolvedValue({ items, next_offset: null, total: items.length, project_total: items.length });
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  return renderWithProviders(withProject(<DiscoverPage />, makeProject()), {
    route: '/projects/p1/discover',
    path: '/projects/:projectId/discover',
  });
}

const HEADING = 'Exportar PDF\nacme/demo#7\nhttps://github.com/acme/demo/issues/7';

function gitHubIssue(overrides: Partial<GitHubIssue> = {}): GitHubIssue {
  return {
    number: 7,
    title: 'Exportar PDF',
    html_url: 'https://github.com/acme/demo/issues/7',
    labels: [],
    created_at: '2026-10-28T12:00:00Z',
    comments: 0,
    body: 'Corpo da issue',
    repository: 'acme/demo',
    ...overrides,
  };
}

/** Goes through the modal and imports the issue, as the user does. */
async function importIssue(issue: GitHubIssue = gitHubIssue()) {
  const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue({ items: [issue], next_page: null, truncated: false });
  await user.click(await screen.findByRole('button', { name: 'Importar ideias' }));
  await user.click(screen.getByRole('button', { name: 'Abrir Issues do repositório' }));
  await user.click(await screen.findByRole('button', { name: `Importar issue #${issue.number}` }));
  return list;
}

const composer = () => screen.getByLabelText('Descreva sua ideia');
const register = () => screen.getByRole('button', { name: 'Registrar ideia' });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'listGitHubLabels').mockResolvedValue({ items: [], truncated: false });
});

describe('DiscoverPage', () => {
  it('lists ideas with title, status and relative activity', async () => {
    const recent = new Date(Date.now() - 5 * 60_000).toISOString();
    renderPage({
      items: [
        summary({ id: 'i1', title: 'Exportar PDF', updated_at: recent, has_active_turn: true }),
        summary({ id: 'i2', title: 'Login social', status: 'closed', epic_id: 'd1' }),
      ],
    });
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    const list = within(screen.getByRole('list', { name: 'Ideias' }));
    expect(list.getByText('Em refinamento')).toBeInTheDocument();
    expect(list.getByText('Fechada')).toBeInTheDocument();
    expect(screen.getByText('há 5 minutos')).toBeInTheDocument();
    expect(screen.getByText('Pensando…')).toBeInTheDocument();
  });

  it('shows a renamed idea in its new position, with the title as plain text, when the update event arrives', async () => {
    const { client } = renderPage({
      items: [summary({ id: 'i1', title: 'Primeira ideia' }), summary({ id: 'i2', title: 'Segunda ideia' })],
    });
    await screen.findByText('Primeira ideia');
    const renamed = summary({ id: 'i2', title: '<b>Segunda</b> https://exemplo.com' });
    vi.spyOn(api, 'listIdeas').mockResolvedValue({
      items: [renamed, summary({ id: 'i1', title: 'Primeira ideia' })],
      next_offset: null,
      total: 2,
      project_total: 2,
    });
    act(() => applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: 'i2' }));
    await waitFor(() => expect(screen.getByText('<b>Segunda</b> https://exemplo.com')).toBeInTheDocument());
    const rows = within(screen.getByRole('list', { name: 'Ideias' })).getAllByRole('link');
    expect(rows[0]).toHaveTextContent('<b>Segunda</b> https://exemplo.com');
    expect(rows[1]).toHaveTextContent('Primeira ideia');
    expect(rows[0]!.querySelector('b, a')).toBeNull();
  });

  it('shows an empty state', async () => {
    renderPage();
    const empty = await screen.findByTestId('ideas-empty');
    expect(empty).toHaveTextContent(/nenhuma ideia ainda/i);
    expect(empty).toHaveTextContent(/registre-a/i);
    expect(empty).toHaveTextContent(/inicie o refinamento/i);
  });

  it('shows the welcome when the project has no ideas, even with filters in the link', async () => {
    vi.spyOn(api, 'getPipeline').mockResolvedValue(linked);
    vi.spyOn(api, 'listIdeas').mockResolvedValue({ items: [], next_offset: null, total: 0, project_total: 0 });
    renderWithProviders(withProject(<DiscoverPage />, makeProject()), {
      route: '/projects/p1/discover?status=closed&q=pdf',
      path: '/projects/:projectId/discover',
    });
    expect(await screen.findByTestId('ideas-empty')).toHaveTextContent(/nenhuma ideia ainda/i);
    expect(screen.queryByText('Nenhuma ideia encontrada')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Limpar filtros' })).not.toBeInTheDocument();
  });

  it('opens the chat when an idea is clicked', async () => {
    renderPage({ items: [summary({ id: 'i7', title: 'Ideia sete' })] });
    await user.click(await screen.findByText('Ideia sete'));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/i7');
  });

  it('registers an idea and opens its page', async () => {
    const create = vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'new' }));
    renderPage();
    const button = await screen.findByRole('button', { name: 'Registrar ideia' });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText('Descreva sua ideia'), '  Exportar relatórios  ');
    await user.click(button);
    expect(create).toHaveBeenCalledWith('p1', 'Exportar relatórios');
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/new'));
  });

  it('informs where to link the discover agent without blocking the registration', async () => {
    renderPage({ pipeline: { ...emptyPipeline(), discover: [] } });
    const link = await screen.findByRole('link', { name: /pipelines → discover/i });
    expect(link).toHaveAttribute('href', '/projects/p1/settings/pipelines');
    // Registering calls no agent: the notice only informs, and the button stays available.
    expect(link.closest('[role="status"]')).toHaveTextContent(/você pode registrar a ideia/i);
    await user.type(screen.getByLabelText('Descreva sua ideia'), 'Ideia');
    expect(screen.getByRole('button', { name: 'Registrar ideia' })).toBeEnabled();
  });

  it('registers the idea without a discover agent and opens its page', async () => {
    const create = vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'new', status: 'awaiting' }));
    renderPage({ pipeline: { ...emptyPipeline(), discover: [] } });
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Ideia');
    await user.click(screen.getByRole('button', { name: 'Registrar ideia' }));
    expect(create).toHaveBeenCalledWith('p1', 'Ideia');
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/new'));
  });

  it('explains the two steps next to the composer', async () => {
    renderPage();
    expect(await screen.findByText(/registre a ideia, sem acionar o agente/i)).toBeInTheDocument();
    expect(screen.getByText(/na tela da ideia, inicie o refinamento/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /iniciar refinamento/i })).not.toBeInTheDocument();
  });

  it('registers a single idea when the button is clicked repeatedly', async () => {
    let resolve: (idea: ReturnType<typeof makeIdea>) => void = () => {};
    const create = vi.spyOn(api, 'createIdea').mockReturnValue(new Promise((done) => (resolve = done)));
    renderPage();
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Ideia');
    const button = screen.getByRole('button', { name: 'Registrar ideia' });
    await user.dblClick(button);
    await user.click(button);
    expect(button).toBeDisabled();
    expect(create).toHaveBeenCalledTimes(1);
    resolve(makeIdea({ id: 'new', status: 'awaiting' }));
    // The location probe renders from the start: wait for its text, not for the element.
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/new'));
    expect(create).toHaveBeenCalledTimes(1);
  });

  it('shows the error of a refused registration and keeps the text', async () => {
    const config = { headers: new AxiosHeaders() };
    vi.spyOn(api, 'createIdea').mockRejectedValue(
      new AxiosError('403', 'ERR_BAD_REQUEST', config, null, {
        status: 403,
        statusText: 'Forbidden',
        headers: {},
        config,
        data: { detail: 'Sem acesso', code: 'repo_access_denied' },
      }),
    );
    renderPage();
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Ideia');
    await user.click(screen.getByRole('button', { name: 'Registrar ideia' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/não tem acesso no github/i);
    expect(composer()).toHaveValue('Ideia');
    expect(register()).toBeEnabled();
  });

  it('lists an awaiting idea with its badge and without "Pensando…"', async () => {
    renderPage({ items: [summary({ id: 'i3', title: 'Ideia nova', status: 'awaiting' })] });
    expect(await screen.findByText('Ideia nova')).toBeInTheDocument();
    expect(within(screen.getByRole('list', { name: 'Ideias' })).getByText('Aguardando refinamento')).toHaveAttribute('data-status', 'awaiting');
    expect(screen.queryByText('Pensando…')).not.toBeInTheDocument();
  });

  it('opens Importar ideias with the issues source and its call to action', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Importar ideias' }));
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(screen.getByText('Issues do repositório')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Abrir Issues do repositório' })).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it('keeps Importar ideias available without a discover agent', async () => {
    renderPage({ pipeline: { ...emptyPipeline(), discover: [] } });
    await screen.findByRole('link', { name: /pipelines → discover/i });
    const button = screen.getByRole('button', { name: 'Importar ideias' });
    expect(button).toBeEnabled();
    await user.click(button);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
  });

  it('replaces the typed text with the issue and closes the modal, without confirmation or a new call', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderPage();
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Texto já digitado');
    const list = await importIssue();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(composer()).toHaveValue(`${HEADING}\n\nCorpo da issue`);
    expect(list).toHaveBeenCalledTimes(1);
    expect(create).not.toHaveBeenCalled();
  });

  it('keeps the modal open and starts nothing on Enter in the search field', async () => {
    const create = vi.spyOn(api, 'createIdea');
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue({ items: [gitHubIssue()], next_page: null, truncated: false });
    renderPage();
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Rascunho');
    await user.click(await screen.findByRole('button', { name: 'Importar ideias' }));
    await user.click(screen.getByRole('button', { name: 'Abrir Issues do repositório' }));
    const dialog = await screen.findByRole('dialog', { name: 'Importar ideias' });
    await user.type(await within(dialog).findByRole('searchbox'), 'pdf{Enter}');
    expect(dialog).toBeInTheDocument();
    expect(within(dialog).getByRole('searchbox')).toHaveValue('pdf');
    expect(create).not.toHaveBeenCalled();
  });

  it('registers the idea with the imported text after it is edited', async () => {
    const create = vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'new' }));
    renderPage();
    await importIssue();
    await user.type(composer(), ' revisado');
    await user.click(register());
    expect(create).toHaveBeenCalledWith('p1', `${HEADING}\n\nCorpo da issue revisado`);
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/new'));
  });

  it.each([
    ['no body', null],
    ['a blank body', ' \n\t '],
  ])('fills only the title and the link for an issue with %s', async (_name, body) => {
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(HEADING);
    expect(register()).toBeEnabled();
  });

  it('takes a text over the limit whole and blocks registering until it is reduced', async () => {
    const body = 'x'.repeat(20_001);
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(`${HEADING}\n\n${body}`);
    expect(screen.getByText(/o texto passa de/i)).toBeInTheDocument();
    expect(register()).toBeDisabled();
    await user.clear(composer());
    await user.type(composer(), 'Ideia reduzida');
    expect(screen.queryByText(/o texto passa de/i)).not.toBeInTheDocument();
    expect(register()).toBeEnabled();
  });

  it('imports an issue and keeps it in the composer', async () => {
    renderPage();
    await importIssue();
    expect(composer()).toHaveValue(`${HEADING}\n\nCorpo da issue`);
    expect(register()).toBeEnabled();
  });

  it('keeps the body as plain text in the composer', async () => {
    const body = '<img src="x" alt="corpo"> **negrito**';
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(`${HEADING}\n\n${body}`);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});

describe('DiscoverPage ideas filters, total and paging', () => {
  const list = () => within(screen.getByRole('list', { name: 'Ideias' }));
  const page = (items: IdeaSummary[], next_offset: number | null = null, total = items.length) => ({
    items,
    next_offset,
    total,
    project_total: 9,
  });

  function renderAt(route = '/projects/p1/discover') {
    vi.spyOn(api, 'getPipeline').mockResolvedValue(linked);
    return renderWithProviders(withProject(<DiscoverPage />, makeProject()), {
      route,
      path: '/projects/:projectId/discover',
    });
  }

  it.each([
    [0, '0 ideias'],
    [1, '1 ideia'],
    [7, '7 ideias'],
  ])('announces the total as a status: %i', async (total, text) => {
    const items = total > 0 ? [summary({ id: 'i1', title: 'Exportar PDF' })] : [];
    vi.spyOn(api, 'listIdeas').mockResolvedValue(page(items, null, total));
    renderAt();
    const status = await screen.findByTestId('ideas-total');
    expect(status).toHaveTextContent(text);
    expect(status).toHaveAttribute('role', 'status');
    expect(status).toHaveAttribute('aria-live', 'polite');
  });

  it('keeps the bar visible and shows the loading state during a new query', async () => {
    const first = page([summary({ id: 'i1', title: 'Primeira' })]);
    let release: (value: ReturnType<typeof page>) => void = () => {};
    const spy = vi
      .spyOn(api, 'listIdeas')
      .mockResolvedValueOnce(first)
      .mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
    renderAt();
    await screen.findByText('Primeira');
    await user.click(screen.getByRole('checkbox', { name: 'Fechada' }));
    expect(await screen.findByText('Carregando ideias…')).toBeInTheDocument();
    expect(screen.getByRole('search', { name: 'Filtros de ideias' })).toBeInTheDocument();
    expect(screen.queryByText('Primeira')).not.toBeInTheDocument();
    expect(spy).toHaveBeenLastCalledWith('p1', { status: ['closed'], limit: 50, offset: 0 });
    await act(async () => release(page([summary({ id: 'i2', title: 'Segunda', status: 'closed' })])));
    expect(await screen.findByText('Segunda')).toBeInTheDocument();
    expect(screen.queryByText('Carregando ideias…')).not.toBeInTheDocument();
  });

  it('sends two checked situations in order and records them in the link', async () => {
    const spy = vi.spyOn(api, 'listIdeas').mockResolvedValue(page([]));
    renderAt();
    await screen.findByTestId('ideas-total');
    await user.click(screen.getByRole('checkbox', { name: 'Fechada' }));
    await user.click(screen.getByRole('checkbox', { name: 'Em refinamento' }));
    await waitFor(() =>
      expect(spy).toHaveBeenLastCalledWith('p1', { status: ['refining', 'closed'], limit: 50, offset: 0 }),
    );
    expect(new URLSearchParams(screen.getByTestId('location').dataset.search).get('status')).toBe('refining,closed');
  });

  it('reproduces the view of the link and ignores its invalid values', async () => {
    const spy = vi.spyOn(api, 'listIdeas').mockResolvedValue(page([]));
    renderAt('/projects/p1/discover?status=bogus,closed&q=pdf');
    await screen.findByTestId('ideas-total');
    expect(spy).toHaveBeenCalledWith('p1', { status: ['closed'], q: 'pdf', limit: 50, offset: 0 });
    expect(screen.getByRole('checkbox', { name: 'Fechada' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Descartada' })).not.toBeChecked();
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toHaveValue('pdf');
  });

  it('shows an idea once when two pages bring the same one', async () => {
    const a = summary({ id: 'a', title: 'Ideia A' });
    const b = summary({ id: 'b', title: 'Ideia B' });
    const c = summary({ id: 'c', title: 'Ideia C' });
    vi.spyOn(api, 'listIdeas')
      .mockResolvedValueOnce(page([a, b], 2, 3))
      .mockResolvedValueOnce(page([b, c], null, 3));
    renderAt();
    await screen.findByText('Ideia A');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText('Ideia C');
    expect(list().getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      expect.stringContaining('Ideia A'),
      expect.stringContaining('Ideia B'),
      expect.stringContaining('Ideia C'),
    ]);
  });

  it('disables Carregar mais with Carregando… while fetching and hides it on the last block', async () => {
    let release: (value: ReturnType<typeof page>) => void = () => {};
    vi.spyOn(api, 'listIdeas')
      .mockResolvedValueOnce(page([summary({ id: 'a', title: 'Ideia A' })], 1, 2))
      .mockImplementationOnce(() => new Promise((resolve) => (release = resolve)));
    renderAt();
    await screen.findByText('Ideia A');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByRole('button', { name: 'Carregando…' })).toBeDisabled();
    await act(async () => release(page([summary({ id: 'b', title: 'Ideia B' })], null, 2)));
    await screen.findByText('Ideia B');
    expect(screen.queryByRole('button', { name: /carregar mais|carregando…/i })).not.toBeInTheDocument();
  });

  it('takes the idea out and shrinks the total when someone else changes it, and inserts a new match on top', async () => {
    let rows = [
      summary({ id: 'a', title: 'Ideia A', status: 'awaiting' }),
      summary({ id: 'b', title: 'Ideia B', status: 'awaiting' }),
    ];
    vi.spyOn(api, 'listIdeas').mockImplementation(async () => page(rows));
    const { client } = renderAt('/projects/p1/discover?status=awaiting');
    await screen.findByText('Ideia A');
    expect(screen.getByTestId('ideas-total')).toHaveTextContent('2 ideias');

    // The agent started refining A: it no longer matches "Aguardando refinamento".
    rows = [rows[1]!];
    await act(async () => void client.invalidateQueries({ queryKey: queryKeys.ideas('p1') }));
    await waitFor(() => expect(screen.queryByText('Ideia A')).not.toBeInTheDocument());
    expect(screen.getByTestId('ideas-total')).toHaveTextContent('1 ideia');

    // A new matching idea arrives and takes the top, with no page reload.
    rows = [summary({ id: 'c', title: 'Ideia C', status: 'awaiting' }), rows[0]!];
    await act(async () => void client.invalidateQueries({ queryKey: queryKeys.ideas('p1') }));
    await screen.findByText('Ideia C');
    expect(list().getAllByRole('listitem')[0]).toHaveTextContent('Ideia C');
    expect(screen.getByTestId('ideas-total')).toHaveTextContent('2 ideias');
  });

  it('tells a filter without results from an empty project and clears it with Limpar filtros', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const spy = vi.spyOn(api, 'listIdeas').mockImplementation(async (_p, query) =>
        query?.status || query?.q
          ? { items: [], next_offset: null, total: 0, project_total: 2 }
          : { items: [summary({ id: 'a', title: 'Ideia A' }), summary({ id: 'b', title: 'Ideia B' })], next_offset: null, total: 2, project_total: 2 },
      );
      renderAt('/projects/p1/discover?status=closed&q=zzz');
      expect(await screen.findByText('Nenhuma ideia encontrada')).toBeInTheDocument();
      expect(screen.getByTestId('ideas-total')).toHaveTextContent('0 ideias');
      expect(screen.queryByTestId('ideas-empty')).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: 'Limpar filtros' }));
      await screen.findByText('Ideia A');
      expect(screen.getByRole('checkbox', { name: 'Fechada' })).not.toBeChecked();
      expect(screen.getByRole('searchbox', { name: 'Buscar' })).toHaveValue('');
      expect(screen.getByTestId('location').dataset.search).toBe('');
      expect(screen.getByTestId('ideas-total')).toHaveTextContent('2 ideias');
      expect(spy).toHaveBeenLastCalledWith('p1', { limit: 50, offset: 0 });
      expect(screen.queryByRole('button', { name: 'Limpar filtros' })).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows an error notice on the first load failure and retries the query', async () => {
    const spy = vi
      .spyOn(api, 'listIdeas')
      .mockRejectedValueOnce(new Error('falhou a consulta'))
      .mockResolvedValue(page([summary({ id: 'a', title: 'Ideia A' })]));
    renderAt();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('falhou a consulta');
    expect(screen.queryByTestId('ideas-total')).not.toBeInTheDocument();
    await user.click(within(alert).getByRole('button', { name: 'Tentar novamente' }));
    await screen.findByText('Ideia A');
    expect(spy).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
