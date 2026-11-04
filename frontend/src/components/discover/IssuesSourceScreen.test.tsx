import { screen, within } from '@testing-library/react';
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

const more = () => screen.getByRole('button', { name: 'Carregar mais' });

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('IssuesSourceScreen', () => {
  it('shows title, labels, opening date, comments and a link that opens in a new tab', async () => {
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    const item = within(await screen.findByRole('listitem'));
    expect(list).toHaveBeenCalledWith('p1', 1);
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
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    expect(await screen.findByText(/comentários das issues não são importados/i)).toBeInTheDocument();
  });

  it('shows a loading state, then the empty state', async () => {
    let resolve: (value: GitHubIssuePage) => void = () => {};
    vi.spyOn(api, 'listGitHubIssues').mockReturnValue(new Promise((r) => (resolve = r)));
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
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
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    expect(await screen.findByText('Primeira')).toBeInTheDocument();
    await userEvent.click(more());
    expect(await screen.findByText('Segunda')).toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('p1', 2);
    expect(screen.getByText('Primeira')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('shows an issue once when a new issue shifts it to the next page', async () => {
    vi.spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' })], next_page: 2 }))
      .mockResolvedValueOnce(page({ items: [issue({ number: 2, title: 'Repetida' }), issue({ number: 1, title: 'Nova' })] }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    await screen.findByText('Repetida');
    await userEvent.click(more());
    await screen.findByText('Nova');
    expect(screen.getAllByText('Repetida')).toHaveLength(1);
  });

  it('warns when the results were truncated', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page({ truncated: true }));
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    expect(await screen.findByRole('status')).toHaveTextContent(/nem todas as issues abertas/i);
  });

  it('has no warning when nothing was cut', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue(page());
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    await screen.findByText('Exportar PDF');
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('shows the error of the first page', async () => {
    vi.spyOn(api, 'listGitHubIssues').mockRejectedValue(new Error('GitHub fora do ar'));
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub fora do ar');
    expect(screen.queryByTestId('issues-empty')).not.toBeInTheDocument();
  });

  it('keeps the loaded issues and the button when the next page fails', async () => {
    vi.spyOn(api, 'listGitHubIssues')
      .mockResolvedValueOnce(page({ next_page: 2 }))
      .mockRejectedValueOnce(new Error('GitHub fora do ar'));
    renderWithProviders(<IssuesSourceScreen projectId="p1" />);
    await screen.findByText('Exportar PDF');
    await userEvent.click(more());
    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub fora do ar');
    expect(screen.getByText('Exportar PDF')).toBeInTheDocument();
    expect(more()).toBeEnabled();
  });
});
