import { screen } from '@testing-library/react';
import { TEMPLATES_CREATE_LABEL } from '../../routes/paths';
import { api } from '../../services/api';
import { readDraft } from '../../services/preferences';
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
    expect(screen.getByRole('button', { name: TEMPLATES_CREATE_LABEL })).toBeInTheDocument();
  });

  it('writes the complete draft without submitting, closes the form and navigates to /templates', async () => {
    const onClose = vi.fn();
    const create = vi.spyOn(api, 'createProject');
    const expectedDraft = {
      name: 'Projeto Alfa',
      repo: makeGitHubRepository(),
      branch: 'develop',
      description: 'Descrição do projeto',
    };
    renderForm(onClose);

    await user.type(screen.getByLabelText('Nome'), 'Projeto Alfa');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.clear(screen.getByLabelText('Branch base'));
    await user.type(screen.getByLabelText('Branch base'), 'develop');
    await user.type(screen.getByLabelText('Descrição'), 'Descrição do projeto');
    // The draft is complete before the shortcut is taken, so leaving the form loses nothing (D6).
    expect(readDraft('project-form')).toEqual(expectedDraft);

    await user.click(screen.getByRole('button', { name: TEMPLATES_CREATE_LABEL }));

    expect(create).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
    expect(screen.getByTestId('location').textContent).toBe('/templates');
    expect(readDraft('project-form')).toEqual(expectedDraft);
  });

  it('restores the complete draft when the form is opened again', async () => {
    const first = renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Projeto Alfa');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.clear(screen.getByLabelText('Branch base'));
    await user.type(screen.getByLabelText('Branch base'), 'develop');
    await user.type(screen.getByLabelText('Descrição'), 'Descrição do projeto');
    await user.click(screen.getByRole('button', { name: TEMPLATES_CREATE_LABEL }));
    first.unmount();

    renderForm();
    expect(screen.getByLabelText('Nome')).toHaveValue('Projeto Alfa');
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByLabelText('Branch base')).toHaveValue('develop');
    expect(screen.getByLabelText('Descrição')).toHaveValue('Descrição do projeto');
  });

  it('disables the template shortcut while the project creation is pending', async () => {
    vi.spyOn(api, 'createProject').mockReturnValue(new Promise<never>(() => {}));
    const onClose = vi.fn();
    renderForm(onClose);
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    const shortcut = screen.getByRole('button', { name: TEMPLATES_CREATE_LABEL });
    expect(shortcut).toBeDisabled();
    await user.click(shortcut);
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByTestId('location').textContent).toBe('/');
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
