import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { readDraft } from '../../services/preferences';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { GitHubRepository, GitHubRepositoryList } from '../../types/api';
import { ProjectForm } from './ProjectForm';

let user: ReturnType<typeof setupUser>;

const DEMO: GitHubRepository = {
  full_name: 'acme/demo',
  html_url: 'https://github.com/acme/demo',
  default_branch: 'trunk',
  private: true,
  owner: 'acme',
};

function list(): GitHubRepositoryList {
  return {
    repositories: [DEMO],
    install_url: 'https://github.com/apps/agentic-dev/installations/new',
    truncated: false,
  };
}

function renderForm(onClose = () => {}) {
  return renderWithProviders(<ProjectForm onClose={onClose} onCreated={() => {}} />, { route: '/' });
}

describe('ProjectForm template shortcut', () => {
  beforeEach(() => {
    user = setupUser();
    localStorage.clear();
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(list());
  });
  afterEach(() => vi.restoreAllMocks());

  it('keeps the RepoPicker as the only repository selector and offers the template shortcut', async () => {
    renderForm();

    expect(await screen.findByRole('listbox', { name: 'Repositórios' })).toBeInTheDocument();
    expect(screen.getAllByRole('listbox', { name: 'Repositórios' })).toHaveLength(1);
    expect(screen.queryByPlaceholderText(/github.com\/org\/repo/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Criar a partir de um template' })).toBeInTheDocument();
  });

  it('writes the draft, closes the form and navigates to /templates', async () => {
    const onClose = vi.fn();
    renderForm(onClose);

    await user.type(screen.getByLabelText('Nome'), 'Projeto Alfa');
    await user.click(screen.getByRole('button', { name: 'Criar a partir de um template' }));

    expect(onClose).toHaveBeenCalled();
    expect(screen.getByTestId('location').textContent).toBe('/templates');
    expect(readDraft<{ name: string }>('project-form')).toMatchObject({ name: 'Projeto Alfa' });
  });

  it('restores the draft when the form is opened again', async () => {
    const first = renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Projeto Alfa');
    await user.click(screen.getByRole('button', { name: 'Criar a partir de um template' }));
    first.unmount();

    renderForm();
    expect(screen.getByLabelText('Nome')).toHaveValue('Projeto Alfa');
  });
});
