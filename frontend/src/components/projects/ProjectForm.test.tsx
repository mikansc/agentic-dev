import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { readDraft } from '../../services/preferences';
import { apiError, makeGitHubRepositoryList, renderWithProviders, setupUser } from '../../test/utils';
import { ProjectForm } from './ProjectForm';

let user: ReturnType<typeof setupUser>;

function renderForm(onClose = () => {}) {
  return renderWithProviders(<ProjectForm onClose={onClose} onCreated={() => {}} />, { route: '/' });
}

describe('ProjectForm', () => {
  beforeEach(() => {
    user = setupUser();
    localStorage.clear();
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(makeGitHubRepositoryList());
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

  it('has no free-text repository field and creates with the picked repository and its branch', async () => {
    const create = vi.spyOn(api, 'createProject').mockResolvedValue({} as never);
    renderForm();
    expect(screen.queryByPlaceholderText(/github.com\/org\/repo/)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeDisabled();
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    expect(screen.getByLabelText('Branch base')).toHaveValue('trunk');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(create).toHaveBeenCalledWith({
      name: 'Demo',
      repo_url: 'https://github.com/acme/demo',
      default_branch: 'trunk',
      description: undefined,
    });
  });

  it('explains a refused repository', async () => {
    vi.spyOn(api, 'createProject').mockRejectedValue(apiError(403, 'repo_access_denied'));
    renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Você não tem acesso a este repositório no GitHub.');
  });
});
