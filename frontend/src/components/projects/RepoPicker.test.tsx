import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import type { GitHubRepository, GitHubRepositoryList } from '../../types/api';
import { ProjectForm } from './ProjectForm';
import { RepoPicker } from './RepoPicker';

const DEMO: GitHubRepository = {
  full_name: 'acme/demo',
  html_url: 'https://github.com/acme/demo',
  default_branch: 'trunk',
  private: true,
  owner: 'acme',
};
const LIB: GitHubRepository = { ...DEMO, full_name: 'acme/lib', html_url: 'https://github.com/acme/lib', private: false };

function list(overrides: Partial<GitHubRepositoryList> = {}): GitHubRepositoryList {
  return {
    repositories: [DEMO, LIB],
    install_url: 'https://github.com/apps/agentic-dev/installations/new',
    truncated: false,
    ...overrides,
  };
}

function apiError(status: number, code: string) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data: { detail: code, code },
  });
}

describe('RepoPicker', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists, filters and picks repositories', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const onChange = vi.fn();
    renderWithProviders(<RepoPicker value={null} onChange={onChange} />);
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toHaveTextContent('privado');
    await userEvent.type(screen.getByLabelText('Buscar repositório'), 'LIB');
    expect(screen.queryByRole('option', { name: /acme\/demo/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('option', { name: /acme\/lib/ }));
    expect(onChange).toHaveBeenCalledWith(LIB);
  });

  it('links to installing the GitHub App and refreshes the list', async () => {
    const listRepos = vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    const link = await screen.findByRole('link', { name: /Instale ou configure o app/ });
    expect(link).toHaveAttribute('href', 'https://github.com/apps/agentic-dev/installations/new');
    expect(link).toHaveAttribute('target', '_blank');
    await userEvent.click(screen.getByRole('button', { name: 'Atualizar lista' }));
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
    await userEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toBeInTheDocument();
    expect(listRepos).toHaveBeenCalledTimes(2);
  });

  it('warns when the list was cut', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list({ truncated: true }));
    renderWithProviders(<RepoPicker value={null} onChange={() => {}} />);
    expect(await screen.findByText(/primeiros 1.000/)).toBeInTheDocument();
  });
});

describe('ProjectForm', () => {
  afterEach(() => vi.restoreAllMocks());

  it('has no free-text repository field and creates with the picked repository and its branch', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const create = vi.spyOn(api, 'createProject').mockResolvedValue({} as never);
    renderWithProviders(<ProjectForm onClose={() => {}} onCreated={() => {}} />);
    expect(screen.queryByPlaceholderText(/github.com\/org\/repo/)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Nome'), 'Demo');
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeDisabled();
    await userEvent.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    expect(screen.getByLabelText('Branch base')).toHaveValue('trunk');
    await userEvent.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(create).toHaveBeenCalledWith({
      name: 'Demo',
      repo_url: 'https://github.com/acme/demo',
      default_branch: 'trunk',
      description: undefined,
    });
  });

  it('explains a refused repository', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    vi.spyOn(api, 'createProject').mockRejectedValue(apiError(403, 'repo_access_denied'));
    renderWithProviders(<ProjectForm onClose={() => {}} onCreated={() => {}} />);
    await userEvent.type(screen.getByLabelText('Nome'), 'Demo');
    await userEvent.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Você não tem acesso a este repositório no GitHub.');
  });
});
