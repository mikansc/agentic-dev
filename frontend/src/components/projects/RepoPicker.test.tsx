import { screen } from '@testing-library/react';
import { useState } from 'react';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeGitHubRepository, makeGitHubRepositoryList } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { GitHubRepository, GitHubRepositoryList } from '../../types/api';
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

function Harness({
  initial = [],
  multiple = true,
  onChange,
}: {
  initial?: GitHubRepository[];
  multiple?: boolean;
  onChange?: (repos: GitHubRepository[]) => void;
}) {
  const [selected, setSelected] = useState<GitHubRepository[]>(initial);
  return (
    <RepoPicker
      value={selected}
      multiple={multiple}
      onChange={(repos) => {
        setSelected(repos);
        onChange?.(repos);
      }}
    />
  );
}

describe('RepoPicker', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists, filters and picks several repositories as chips', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const onChange = vi.fn();
    renderWithProviders(<Harness onChange={onChange} />);
    const listbox = await screen.findByRole('listbox', { name: 'Repositórios' });
    expect(listbox).toHaveAttribute('aria-multiselectable', 'true');
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toHaveTextContent('privado');

    await user.click(screen.getByRole('option', { name: /acme\/demo/ }));
    expect(onChange).toHaveBeenLastCalledWith([DEMO]);
    expect(screen.getByRole('button', { name: 'Remover acme/demo' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /acme\/demo/ })).toHaveAttribute('aria-selected', 'true');

    await user.type(screen.getByLabelText('Buscar repositório'), 'LIB');
    expect(screen.queryByRole('option', { name: /acme\/demo/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('option', { name: /acme\/lib/ }));
    expect(onChange).toHaveBeenLastCalledWith([DEMO, LIB]);
    expect(screen.getByRole('option', { name: /acme\/lib/ })).toHaveAttribute('aria-selected', 'true');

    await user.click(screen.getByRole('button', { name: 'Remover acme/demo' }));
    expect(onChange).toHaveBeenLastCalledWith([LIB]);
  });

  it('toggles a selected repository off when it is clicked again', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const onChange = vi.fn();
    renderWithProviders(<Harness initial={[DEMO]} onChange={onChange} />);
    await screen.findByRole('option', { name: /acme\/demo/ });
    await user.click(screen.getByRole('option', { name: /acme\/demo/ }));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it('in single mode replaces the selection and is not multiselectable', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    const onChange = vi.fn();
    renderWithProviders(<Harness initial={[DEMO]} multiple={false} onChange={onChange} />);
    const listbox = await screen.findByRole('listbox', { name: 'Repositórios' });
    expect(listbox).not.toHaveAttribute('aria-multiselectable');
    expect(screen.getByRole('option', { name: /acme\/demo/ })).toHaveAttribute('aria-selected', 'true');
    await user.click(screen.getByRole('option', { name: /acme\/lib/ }));
    expect(onChange).toHaveBeenLastCalledWith([LIB]);
  });

  it('links to installing the GitHub App and refreshes the list', async () => {
    const listRepos = vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
    renderWithProviders(<RepoPicker value={[]} onChange={() => {}} />);
    const link = await screen.findByRole('link', { name: /Instale ou configure o app/ });
    expect(link).toHaveAttribute('href', 'https://github.com/apps/agentic-dev/installations/new');
    expect(link).toHaveAttribute('target', '_blank');
    await user.click(screen.getByRole('button', { name: 'Atualizar lista' }));
    expect(listRepos).toHaveBeenCalledTimes(2);
  });

  it('asks to reauthorize GitHub without signing out', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockRejectedValue(apiError(409, 'github_authorization_required'));
    renderWithProviders(<RepoPicker value={[]} onChange={() => {}} />);
    const link = await screen.findByRole('link', { name: 'Reautorize o GitHub' });
    expect(link.getAttribute('href')).toMatch(/\/api\/v1\/auth\/github\/login\?next=/);
  });

  it('offers a retry when GitHub is down', async () => {
    const listRepos = vi
      .spyOn(api, 'listGitHubRepositories')
      .mockRejectedValueOnce(apiError(503, 'github_unavailable'))
      .mockResolvedValue(list());
    renderWithProviders(<RepoPicker value={[]} onChange={() => {}} />);
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toBeInTheDocument();
    expect(listRepos).toHaveBeenCalledTimes(2);
  });

  it('warns when the list was cut', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list({ truncated: true }));
    renderWithProviders(<RepoPicker value={[]} onChange={() => {}} />);
    expect(await screen.findByText(/primeiros 1.000/)).toBeInTheDocument();
  });
});
