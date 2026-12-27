import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject, makeProjectRepository } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { GitHubIssue, GitHubIssuePage, GitHubLabelList } from '../../types/api';
import { IssuesSourceScreen, SEARCH_DEBOUNCE_MS } from './IssuesSourceScreen';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  // The search waits for a 400 ms debounce: fake timers let each test advance it instead of waiting.
  vi.useFakeTimers({ shouldAdvanceTime: true });
  user = setupUser({ advanceTimers: vi.advanceTimersByTime });
});

function issue(overrides: Partial<GitHubIssue> = {}): GitHubIssue {
  return {
    number: 7,
    title: 'Exportar PDF',
    html_url: 'https://github.com/acme/demo/issues/7',
    labels: ['bug', 'ui'],
    created_at: '2026-10-28T12:00:00Z',
    comments: 3,
    body: 'Corpo da issue',
    repository: 'acme/demo',
    ...overrides,
  };
}

function page(overrides: Partial<GitHubIssuePage> = {}): GitHubIssuePage {
  return { items: [issue()], next_page: null, truncated: false, ...overrides };
}

function apiError(status: number, code: string, extra: object = {}) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_RESPONSE', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data: { detail: 'GitHub is unavailable', code, ...extra },
  });
}

const NO_FILTERS = { q: '', labels: [], order: 'desc' };

const more = () => screen.getByRole('button', { name: 'Carregar mais' });
const searchBox = () => screen.getByRole('searchbox', { name: 'Buscar por palavras do título' });
const orderSelect = () => screen.getByRole('combobox', { name: 'Ordenar' });

const labelsTrigger = () => screen.findByRole('button', { name: /^Labels:/ });
// The options live in a dropdown: opens it when it is closed.
async function labelBox(name: string) {
  const trigger = await labelsTrigger();
  if (trigger.getAttribute('aria-expanded') !== 'true') await user.click(trigger);
  return screen.findByRole('checkbox', { name });
}
const retry = () => screen.findByRole('button', { name: 'Tentar de novo' });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
  vi.spyOn(api, 'listGitHubLabels').mockResolvedValue({ items: ['bug', 'melhoria', 'ui'], truncated: false });
});

describe('IssuesSourceScreen', () => {
  it('shows title, labels, opening date, comments and a link that opens in a new tab', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const item = within(await screen.findByRole('listitem'));
    expect(list).toHaveBeenCalledWith('p1', 1, NO_FILTERS, 'repo-1', expect.any(AbortSignal));
    expect(item.getByText('Exportar PDF')).toBeInTheDocument();
    expect(item.getByText('bug')).toBeInTheDocument();
    expect(item.getByText('ui')).toBeInTheDocument();
    expect(item.getByText('Aberta em 28/10/2026')).toBeInTheDocument();
    expect(item.getByRole('group', { name: 'Comentários: 3' })).toHaveTextContent('3');
    const link = item.getByRole('link', { name: /#7 no github/i });
    expect(link).toHaveAttribute('href', 'https://github.com/acme/demo/issues/7');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('says that comments are not imported', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText(/comentários das issues não são importados/i)).toBeInTheDocument();
  });

  it('shows a loading state, then the empty state', async () => {
    let resolve: (value: GitHubIssuePage) => void = () => {};
    const list = vi.spyOn(api, 'listGitHubIssues').mockReturnValue(new Promise((r) => (resolve = r)));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText('Carregando issues…')).toBeInTheDocument();
    await waitFor(() => expect(list).toHaveBeenCalled());
    expect(await screen.findByText('Carregando issues…')).toBeInTheDocument();
    resolve(page({ items: [] }));
    expect(await screen.findByTestId('issues-empty')).toHaveTextContent(/nenhuma issue aberta/i);
    expect(screen.queryByText('Carregando issues…')).not.toBeInTheDocument();
  });

  it('appends the next page and hides the button on the last one', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Primeira' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 1, title: 'Segunda' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText('Primeira')).toBeInTheDocument();
    await user.click(more());
    expect(await screen.findByText('Segunda')).toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 2, NO_FILTERS, 'repo-1', expect.any(AbortSignal));
    expect(screen.getByText('Primeira')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('shows an issue once when a new issue shifts it to the next page', async () => {
    vi.spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' }), issue({ number: 1, title: 'Nova' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Repetida');
    await user.click(more());
    await screen.findByText('Nova');
    expect(screen.getAllByText('Repetida')).toHaveLength(1);
  });

  it('warns when the results were truncated', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page({ truncated: true }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('status')).toHaveTextContent(/nem todas as issues abertas/i);
  });

  it('has no warning when nothing was cut', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('shows the error of the first page', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockRejectedValue(new Error('GitHub fora do ar'));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub fora do ar');
    expect(screen.queryByTestId('issues-empty')).not.toBeInTheDocument();
  });

  it('keeps the loaded issues and the button when the next page fails', async () => {
    vi.spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ next_page: 2 }))
      .mockRejectedValueOnce(new Error('GitHub fora do ar'));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.click(more());
    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub fora do ar');
    expect(screen.getByText('Exportar PDF')).toBeInTheDocument();
    expect(more()).toBeEnabled();
  });

  it('imports only the chosen issue, from the list already loaded', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(
      page({
        items: [
          issue({ number: 2, title: 'Outra', html_url: 'https://github.com/acme/demo/issues/2', body: 'Outro corpo' }),
          issue(),
        ],
      }),
    );
    const onImport = vi.fn();
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={onImport} />);
    const button = await screen.findByRole('button', { name: 'Importar issue #7' });
    expect(button).toHaveTextContent('Importar');
    await user.click(button);
    expect(onImport).toHaveBeenCalledTimes(1);
    expect(onImport).toHaveBeenCalledWith('Exportar PDF\nacme/demo#7\nhttps://github.com/acme/demo/issues/7\n\nCorpo da issue');
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('does not show the body of the issue', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page({ items: [issue({ body: '<img src="x" alt="corpo">' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.queryByText(/corpo/)).not.toBeInTheDocument();
  });

  it('opens with the newest issues first', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    expect(orderSelect()).toHaveValue('desc');
  });

  it('makes a single call for a term typed in sequence and shows its results', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page())
      .mockResolvedValueOnce(page({ items: [issue({ number: 9, title: 'Exportar CSV' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.type(searchBox(), ' exportar ');
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByText('Exportar CSV')).toBeInTheDocument();
    expect(screen.queryByText('Exportar PDF')).not.toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, q: 'exportar' }, 'repo-1', expect.any(AbortSignal));
  });

  it('does not search again for spaces alone', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.type(searchBox(), '   ');
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('limits the term to what the API accepts', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('searchbox', { name: 'Buscar por palavras do título' })).toHaveAttribute(
      'maxlength',
      '128',
    );
    await screen.findByText('Exportar PDF');
  });

  it('inverts the order right away', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.selectOptions(orderSelect(), 'Mais antigas primeiro');
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, order: 'asc' }, 'repo-1', expect.any(AbortSignal)),
    );
  });

  it('starts over from the first page when the order or the term changes', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 3, title: 'Primeira' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Segunda' })] }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 1, title: 'Invertida' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 4, title: 'Buscada' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Primeira');
    await user.click(more());
    await screen.findByText('Segunda');
    await user.selectOptions(orderSelect(), 'asc');
    expect(await screen.findByText('Invertida')).toBeInTheDocument();
    expect(screen.queryByText('Primeira')).not.toBeInTheDocument();
    expect(screen.queryByText('Segunda')).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, order: 'asc' }, 'repo-1', expect.any(AbortSignal));
    await user.type(searchBox(), 'pdf');
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByText('Buscada')).toBeInTheDocument();
    expect(screen.queryByText('Invertida')).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, q: 'pdf', order: 'asc' }, 'repo-1', expect.any(AbortSignal));
  });

  it('says that the filters found nothing, not that the repository has no issues', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValueOnce(page()).mockResolvedValueOnce(page({ items: [] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.type(searchBox(), 'nada');
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByTestId('issues-empty')).toHaveTextContent('Nenhuma issue encontrada com esses filtros.');
  });

  it('keeps the term when the search fails, and does not retry on its own', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: 3 } } });
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page())
      .mockRejectedValue(new Error('O GitHub recusou esta busca.'));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />, { client });
    await screen.findByText('Exportar PDF');
    await user.type(searchBox(), 'pdf');
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByRole('alert')).toHaveTextContent('O GitHub recusou esta busca.');
    expect(searchBox()).toHaveValue('pdf');
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('reuses a recent result instead of asking GitHub again', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.selectOptions(orderSelect(), 'asc');
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    await user.selectOptions(orderSelect(), 'desc');
    await screen.findByText('Exportar PDF');
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('offers the labels of the repository as options', async () => {
    const labels = vi.mocked(api.listGitHubLabels);
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const trigger = await labelsTrigger();
    expect(trigger).toHaveTextContent('Nenhuma label selecionada');
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    await user.click(trigger);
    const group = within(await screen.findByRole('group', { name: 'Labels' }));
    expect(group.getAllByRole('checkbox').map((box) => box.parentElement?.textContent)).toEqual(['bug', 'melhoria', 'ui']);
    expect(labels).toHaveBeenCalledWith('p1', 'repo-1', expect.any(AbortSignal));
  });

  it('makes a single call for labels ticked in sequence', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.click(await labelBox('melhoria'));
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(list).toHaveBeenLastCalledWith(
      'p1',
      1,
      { ...NO_FILTERS, labels: ['bug', 'melhoria'] },
      'repo-1',
      expect.any(AbortSignal),
    );
    expect(await labelsTrigger()).toHaveTextContent('2 labels selecionadas');
  });

  it('makes a single call for a term followed by a label', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.type(searchBox(), 'pdf');
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(list).toHaveBeenLastCalledWith(
      'p1',
      1,
      { ...NO_FILTERS, q: 'pdf', labels: ['bug'] },
      'repo-1',
      expect.any(AbortSignal),
    );
  });

  it('removes a label when it is unticked', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    await user.click(await labelBox('bug'));
    expect(await labelBox('bug')).not.toBeChecked();
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    // Back to the list without filters, which is still fresh.
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('starts over from the first page when a label is ticked', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 3, title: 'Primeira' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Segunda' })] }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 1, title: 'Filtrada' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Primeira');
    await user.click(more());
    await screen.findByText('Segunda');
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByText('Filtrada')).toBeInTheDocument();
    expect(screen.queryByText('Primeira')).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, labels: ['bug'] }, 'repo-1', expect.any(AbortSignal));
  });

  it('holds the other labels once the limit is reached', async () => {
    const names = Array.from({ length: 11 }, (_, n) => `label-${String(n).padStart(2, '0')}`);
    vi.mocked(api.listGitHubLabels).mockResolvedValue({ items: names, truncated: false });
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    for (const name of names.slice(0, 10)) await user.click(await labelBox(name));
    expect(await labelBox('label-10')).toBeDisabled();
    expect(await labelBox('label-00')).toBeEnabled();
    expect(screen.getByText('Selecione até 10 labels por busca.')).toBeInTheDocument();
    await user.click(await labelBox('label-00'));
    expect(await labelBox('label-10')).toBeEnabled();
  });

  it('says when the repository has more labels than the options', async () => {
    vi.mocked(api.listGitHubLabels).mockResolvedValue({ items: ['bug'], truncated: true });
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText(/mais labels do que os listados/i)).toBeInTheDocument();
  });

  it('has no label filter in a repository without labels', async () => {
    vi.mocked(api.listGitHubLabels).mockResolvedValue({ items: [], truncated: false });
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await waitFor(() => expect(api.listGitHubLabels).toHaveBeenCalled());
    expect(screen.queryByRole('group', { name: 'Labels' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Labels:/ })).not.toBeInTheDocument();
  });

  it('waits for the labels before searching', async () => {
    let resolve: (value: GitHubLabelList) => void = () => {};
    vi.mocked(api.listGitHubLabels).mockReturnValue(new Promise((r) => (resolve = r)));
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await waitFor(() => expect(api.listGitHubLabels).toHaveBeenCalled());
    expect(await screen.findByText('Carregando issues…')).toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
    resolve({ items: [], truncated: false });
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
  });

  it('does not show cached issues while the labels fail', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.githubIssues('p1', 'repo-1', NO_FILTERS), { pages: [page()], pageParams: [1] });
    vi.mocked(api.listGitHubLabels).mockRejectedValue(apiError(403, 'github_issues_permission_missing'));
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />, { client });
    await screen.findByRole('alert');
    expect(screen.queryByText('Exportar PDF')).not.toBeInTheDocument();
    expect(screen.queryByTestId('issues-empty')).not.toBeInTheDocument();
  });

  it('explains the missing permission instead of an empty list, and loads after a retry', async () => {
    vi.mocked(api.listGitHubLabels)
      .mockRejectedValueOnce(apiError(403, 'github_issues_permission_missing'))
      .mockResolvedValue({ items: ['bug'], truncated: false });
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Issues: Read');
    expect(alert).toHaveTextContent('administrador da instalação');
    expect(screen.queryByTestId('issues-empty')).not.toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
    await user.click(await retry());
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it.each(['labels', 'issues'])('offers to reauthorize GitHub when the %s need it', async (source) => {
    const refused = apiError(409, 'github_authorization_required');
    if (source === 'labels') vi.mocked(api.listGitHubLabels).mockRejectedValue(refused);
    vi.spyOn(api, 'listGitHubIssues').mockRejectedValue(refused);
    window.history.replaceState(null, '', '/projects/p1/discover');
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const link = await screen.findByRole('link', { name: 'Reautorize o GitHub' });
    expect(link.getAttribute('href')).toContain(`next=${encodeURIComponent('/projects/p1/discover')}`);
    expect(screen.getByText('Para listar as issues, reautorize o GitHub.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    window.history.replaceState(null, '', '/');
  });

  it('says how long a limit of GitHub lasts, from the labels or from the search', async () => {
    const limit = apiError(503, 'github_unavailable', { reason: 'rate_limited', retry_after: 120 });
    vi.mocked(api.listGitHubLabels).mockRejectedValueOnce(limit).mockResolvedValue({ items: [], truncated: false });
    vi.spyOn(api, 'listGitHubIssues').mockRejectedValue(limit);
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Tente de novo em 2 minutos.');
    await user.click(await retry());
    await waitFor(() => expect(api.listGitHubIssues).toHaveBeenCalled());
    expect(await screen.findByRole('alert')).toHaveTextContent('Tente de novo em 2 minutos.');
  });

  it('does not make up a wait when GitHub gives none', async () => {
    const limit = apiError(503, 'github_unavailable', { reason: 'rate_limited', retry_after: null });
    vi.mocked(api.listGitHubLabels).mockRejectedValue(limit);
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Tente de novo em alguns minutos.');
  });

  it('searches for the term typed while the labels were failing', async () => {
    vi.mocked(api.listGitHubLabels)
      .mockRejectedValueOnce(apiError(503, 'github_unavailable'))
      .mockResolvedValue({ items: [], truncated: false });
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByRole('alert');
    await user.type(searchBox(), 'pdf');
    expect(list).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    await user.click(await retry());
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, q: 'pdf' }, 'repo-1', expect.any(AbortSignal)),
    );
    expect(searchBox()).toHaveValue('pdf');
  });

  it('keeps the filters after a failure and repeats the same search', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page())
      .mockResolvedValueOnce(page())
      .mockRejectedValueOnce(apiError(503, 'github_unavailable'))
      .mockResolvedValue(page({ items: [issue({ number: 9, title: 'Depois do erro' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.selectOptions(orderSelect(), 'asc');
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    await user.type(searchBox(), 'pdf');
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(await screen.findByRole('alert')).toHaveTextContent('Não foi possível falar com o GitHub agora.');
    expect(searchBox()).toHaveValue('pdf');
    expect(await labelBox('bug')).toBeChecked();
    expect(orderSelect()).toHaveValue('asc');
    await user.click(await retry());
    expect(await screen.findByText('Depois do erro')).toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith(
      'p1',
      1,
      { q: 'pdf', labels: ['bug'], order: 'asc' },
      'repo-1',
      expect.any(AbortSignal),
    );
    expect(searchBox()).toHaveValue('pdf');
  });

  it('keeps the filters when the labels fail on a refetch', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />, { client });
    await user.click(await labelBox('bug'));
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    vi.mocked(api.listGitHubLabels).mockRejectedValue(apiError(503, 'github_unavailable'));
    await client.refetchQueries({ queryKey: queryKeys.githubLabels('p1', 'repo-1') });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(await labelBox('bug')).toBeChecked();
  });

  it('shows the refusal of a search and repeats it', async () => {
    const detail = 'O GitHub recusou esta busca. Confira o termo, os labels e o acesso ao repositório.';
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockRejectedValueOnce(apiError(422, 'validation_error', { detail }))
      .mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(detail);
    await user.click(await retry());
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('repeats only the page that failed', async () => {
    const list = vi
      .spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ next_page: 2 }))
      .mockRejectedValueOnce(apiError(503, 'github_unavailable'))
      .mockResolvedValue(page({ items: [issue({ number: 1, title: 'Segunda' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await user.click(more());
    await user.click(await retry());
    expect(await screen.findByText('Segunda')).toBeInTheDocument();
    expect(screen.getByText('Exportar PDF')).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(3);
    expect(list).toHaveBeenLastCalledWith('p1', 2, NO_FILTERS, 'repo-1', expect.any(AbortSignal));
  });

  it('requires selecting a repository before loading labels and issues in multi-repo projects, and resets filters on switch', async () => {
    const repoA = makeProjectRepository({ id: 'repo-a', repo_slug: 'acme/api', label: 'API', position: 0 });
    const repoB = makeProjectRepository({ id: 'repo-b', repo_slug: 'acme/web', label: 'Web', position: 1 });
    const unlinked = makeProjectRepository({
      id: 'repo-old',
      repo_slug: 'acme/old',
      label: 'Old',
      unlinked_at: '2026-10-26T00:00:00Z',
      position: 2,
    });
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject({ repositories: [repoA, repoB, unlinked] }));
    const labelsSpy = vi.mocked(api.listGitHubLabels).mockResolvedValue({ items: ['bug'], truncated: false });
    const issuesSpy = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());

    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const repoSelect = await screen.findByRole('combobox', { name: 'Repositório' });
    expect(repoSelect).toHaveValue('');
    expect(screen.queryByRole('option', { name: 'Old' })).not.toBeInTheDocument();
    expect(labelsSpy).not.toHaveBeenCalled();
    expect(issuesSpy).not.toHaveBeenCalled();

    await user.selectOptions(repoSelect, 'repo-a');
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(labelsSpy).toHaveBeenCalledWith('p1', 'repo-a', expect.any(AbortSignal));
    expect(issuesSpy).toHaveBeenCalledWith('p1', 1, NO_FILTERS, 'repo-a', expect.any(AbortSignal));

    // Apply filters (including pending debounce) and switch repository immediately.
    await user.selectOptions(orderSelect(), 'asc');
    await user.click(await labelBox('bug'));
    await user.type(searchBox(), 'urgente');
    await user.selectOptions(repoSelect, 'repo-b');

    await waitFor(() =>
      expect(issuesSpy).toHaveBeenLastCalledWith('p1', 1, NO_FILTERS, 'repo-b', expect.any(AbortSignal)),
    );
    expect(searchBox()).toHaveValue('');
    expect(orderSelect()).toHaveValue('desc');
    expect(await labelsTrigger()).toHaveTextContent('Nenhuma label selecionada');

    // Advancing the old debounce timer must not leak the previous repository's search term.
    await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS);
    expect(issuesSpy).toHaveBeenLastCalledWith('p1', 1, NO_FILTERS, 'repo-b', expect.any(AbortSignal));
  });
});
