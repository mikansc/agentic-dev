import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import {
  apiError,
} from '../../test/errors';
import {
  makeGitHubRepository,
  makeGitHubRepositoryList,
} from '../../test/factories';
import {
  renderWithProviders,
  setupUser,
} from '../../test/utils';
import type { GitHubRepositoryList } from '../../types/api';
import { RepoPicker } from './RepoPicker';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const DEMO = makeGitHubRepository();
const LIB = makeGitHubRepository({ full_name: 'acme/lib', html_url: 'https://github.com/acme/lib', private: false });

function list(overrides: Partial<GitHubRepositoryList> = {}): GitHubRepositoryList {
  return makeGitHubRepositoryList({ repositories: [DEMO, LIB], ...overrides });
}

describe('RepoPicker', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists, filters and picks repositories', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const onChange = vi.fn();
    renderWithProviders(<RepoPicker value={null} onChange={onChange} />);
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toHaveTextContent('privado');
    await user.type(screen.getByLabelText('Buscar repositório'), 'LIB');
    expect(screen.queryByRole('option', { name: /acme\/demo/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('option', { name: /acme\/lib/ }));
    expect(onChange).toHaveBeenCalledWith(LIB);
  });

  it('links to installing the GitHub App and refreshes the list', async () => {
    const listRepos = vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    const link = await screen.findByRole('link', { name: /Instale ou configure o app/ });
    expect(link).toHaveAttribute('href', 'https://github.com/apps/agentic-dev/installations/new');
    expect(link).toHaveAttribute('target', '_blank');
    await user.click(screen.getByRole('button', { name: 'Atualizar lista' }));
    expect(listRepos).toHaveBeenCalledTimes(2);
  });

  it('asks to reauthorize GitHub without signing out', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockRejectedValue(apiError(409, 'github_authorization_required'));
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    const link = await screen.findByRole('link', { name: 'Reautorize o GitHub' });
    expect(link.getAttribute('href')).toMatch(/\/api\/v1\/auth\/github\/login\?next=/);
  });

  it('offers a retry when GitHub is down', async () => {
    const listRepos = vi
      .spyOn(api, 'listGitHubRepositories')
      .mockRejectedValueOnce(apiError(503, 'github_unavailable'))
      .mockResolvedValue(list());
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toBeInTheDocument();
    expect(listRepos).toHaveBeenCalledTimes(2);
  });

  it('warns when the list was cut', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list({ truncated: true }));
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    expect(await screen.findByText(/primeiros 1.000/)).toBeInTheDocument();
  });
});
