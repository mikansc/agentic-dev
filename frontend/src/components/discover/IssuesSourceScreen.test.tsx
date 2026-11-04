import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import type { GitHubIssue, GitHubIssuePage } from '../../types/api';
import { IssuesSourceScreen } from './IssuesSourceScreen';

function issue(overrides: Partial<GitHubIssue> = {}): GitHubIssue {
  return {
    number: 7,
    title: 'Exportar PDF',
    html_url: 'https://github.com/acme/demo/issues/7',
    labels: ['bug', 'ui'],
    created_at: '2026-10-28T12:00:00Z',
    comments: 3,
    body: 'Corpo da issue',
    ...overrides,
  };
}

function page(overrides: Partial<GitHubIssuePage> = {}): GitHubIssuePage {
  return { items: [issue()], next_page: null, truncated: false, ...overrides };
}

const NO_FILTERS = { q: '', labels: [], order: 'desc' };

const more = () => screen.getByRole('button', { name: 'Carregar mais' });
const searchBox = () => screen.getByRole('searchbox', { name: 'Buscar por palavras do título' });
const orderSelect = () => screen.getByRole('combobox', { name: 'Ordenar' });

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('IssuesSourceScreen', () => {
  it('shows title, labels, opening date, comments and a link that opens in a new tab', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    const item = within(await screen.findByRole('listitem'));
    expect(list).toHaveBeenCalledWith('p1', 1, NO_FILTERS, expect.any(AbortSignal));
    expect(item.getByText('Exportar PDF')).toBeInTheDocument();
    expect(item.getByText('bug')).toBeInTheDocument();
    expect(item.getByText('ui')).toBeInTheDocument();
    expect(item.getByText('Aberta em 28/10/2026')).toBeInTheDocument();
    expect(item.getByLabelText('Comentários: 3')).toHaveTextContent('3');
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
    vi.spyOn(api, 'listGitHubIssues').mockReturnValue(new Promise((r) => (resolve = r)));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(screen.getByText('Carregando issues…')).toBeInTheDocument();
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
    await userEvent.click(more());
    expect(await screen.findByText('Segunda')).toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 2, NO_FILTERS, expect.any(AbortSignal));
    expect(screen.getByText('Primeira')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('shows an issue once when a new issue shifts it to the next page', async () => {
    vi.spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' }), issue({ number: 1, title: 'Nova' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Repetida');
    await userEvent.click(more());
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
    await userEvent.click(more());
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
    await userEvent.click(button);
    expect(onImport).toHaveBeenCalledTimes(1);
    expect(onImport).toHaveBeenCalledWith('Exportar PDF\nhttps://github.com/acme/demo/issues/7\n\nCorpo da issue');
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
    await userEvent.type(searchBox(), ' exportar ');
    expect(await screen.findByText('Exportar CSV')).toBeInTheDocument();
    expect(screen.queryByText('Exportar PDF')).not.toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, q: 'exportar' }, expect.any(AbortSignal));
  });

  it('does not search again for spaces alone', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await userEvent.type(searchBox(), '   ');
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('limits the term to what the API accepts', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(searchBox()).toHaveAttribute('maxlength', '128');
    await screen.findByText('Exportar PDF');
  });

  it('inverts the order right away', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await userEvent.selectOptions(orderSelect(), 'Mais antigas primeiro');
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, order: 'asc' }, expect.any(AbortSignal)),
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
    await userEvent.click(more());
    await screen.findByText('Segunda');
    await userEvent.selectOptions(orderSelect(), 'asc');
    expect(await screen.findByText('Invertida')).toBeInTheDocument();
    expect(screen.queryByText('Primeira')).not.toBeInTheDocument();
    expect(screen.queryByText('Segunda')).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, order: 'asc' }, expect.any(AbortSignal));
    await userEvent.type(searchBox(), 'pdf');
    expect(await screen.findByText('Buscada')).toBeInTheDocument();
    expect(screen.queryByText('Invertida')).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 1, { ...NO_FILTERS, q: 'pdf', order: 'asc' }, expect.any(AbortSignal));
  });

  it('says that the filters found nothing, not that the repository has no issues', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValueOnce(page()).mockResolvedValueOnce(page({ items: [] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await userEvent.type(searchBox(), 'nada');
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
    await userEvent.type(searchBox(), 'pdf');
    expect(await screen.findByRole('alert')).toHaveTextContent('O GitHub recusou esta busca.');
    expect(searchBox()).toHaveValue('pdf');
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('reuses a recent result instead of asking GitHub again', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Exportar PDF');
    await userEvent.selectOptions(orderSelect(), 'asc');
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    await userEvent.selectOptions(orderSelect(), 'desc');
    await screen.findByText('Exportar PDF');
    expect(list).toHaveBeenCalledTimes(2);
  });
});
