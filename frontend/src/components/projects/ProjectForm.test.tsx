import { screen, waitFor } from '@testing-library/react';
import { TEMPLATES_CREATE_LABEL } from '../../routes/paths';
import { api } from '../../services/api';
import { readDraft } from '../../services/preferences';
import { apiError } from '../../test/errors';
import {
  makeGitHubRepository,
  makeGitHubRepositoryList,
} from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ProjectForm } from './ProjectForm';

let user: ReturnType<typeof setupUser>;

const DEMO = makeGitHubRepository();
const LIB = makeGitHubRepository({
  full_name: 'acme/lib',
  html_url: 'https://github.com/acme/lib',
  default_branch: 'main',
  private: false,
});

function renderForm(onClose = () => {}) {
  return renderWithProviders(<ProjectForm onClose={onClose} onCreated={() => {}} />, { route: '/' });
}

const aliasInput = (repo: string) => screen.getByRole('textbox', { name: `Rótulo de ${repo}` });
const branchInput = (repo: string) => screen.getByRole('textbox', { name: `Branch base de ${repo}` });

describe('ProjectForm', () => {
  beforeEach(() => {
    user = setupUser();
    localStorage.clear();
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(
      makeGitHubRepositoryList({ repositories: [DEMO, LIB] }),
    );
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
      repositories: [{ repo: DEMO, alias: '', branch: 'develop' }],
      description: 'Descrição do projeto',
      writeAdrs: false,
    };
    renderForm(onClose);

    await user.type(screen.getByLabelText('Nome'), 'Projeto Alfa');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.clear(branchInput('acme/demo'));
    await user.type(branchInput('acme/demo'), 'develop');
    await user.type(screen.getByLabelText('Descrição'), 'Descrição do projeto');
    const writeAdrs = screen.getByRole('switch', { name: /Gravar ADRs nos repositórios/ });
    expect(writeAdrs).toBeChecked();
    await user.click(writeAdrs);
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
    await user.clear(branchInput('acme/demo'));
    await user.type(branchInput('acme/demo'), 'develop');
    await user.type(screen.getByLabelText('Descrição'), 'Descrição do projeto');
    await user.click(screen.getByRole('switch', { name: /Gravar ADRs nos repositórios/ }));
    await user.click(screen.getByRole('button', { name: TEMPLATES_CREATE_LABEL }));
    first.unmount();

    renderForm();
    expect(screen.getByLabelText('Nome')).toHaveValue('Projeto Alfa');
    expect(await screen.findByRole('option', { name: /acme\/demo/ })).toHaveAttribute('aria-selected', 'true');
    expect(branchInput('acme/demo')).toHaveValue('develop');
    expect(screen.getByLabelText('Descrição')).toHaveValue('Descrição do projeto');
    expect(screen.getByRole('switch', { name: /Gravar ADRs nos repositórios/ })).not.toBeChecked();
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

  it('creates the project with every selected repository, its alias and base branch', async () => {
    const create = vi.spyOn(api, 'createProject').mockResolvedValue({} as never);
    renderForm();
    expect(screen.queryByPlaceholderText(/github.com\/org\/repo/)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeDisabled();

    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.click(screen.getByRole('option', { name: /acme\/lib/ }));
    expect(branchInput('acme/demo')).toHaveValue('trunk');
    expect(branchInput('acme/lib')).toHaveValue('main');
    await user.type(aliasInput('acme/lib'), '  biblioteca  ');
    await user.clear(branchInput('acme/lib'));
    await user.type(branchInput('acme/lib'), 'develop');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({
        name: 'Demo',
        description: undefined,
        write_adrs: true,
        repositories: [
          { repo_url: 'https://github.com/acme/demo', alias: undefined, default_branch: 'trunk' },
          { repo_url: 'https://github.com/acme/lib', alias: 'biblioteca', default_branch: 'develop' },
        ],
      }),
    );
  });

  it('removes a repository from the selection and keeps its siblings', async () => {
    renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.click(screen.getByRole('option', { name: /acme\/lib/ }));

    await user.click(screen.getByRole('button', { name: 'Remover acme/demo' }));
    expect(screen.queryByRole('textbox', { name: 'Rótulo de acme/demo' })).not.toBeInTheDocument();
    expect(aliasInput('acme/lib')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: 'Remover acme/lib' }));
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeDisabled();
  });

  it('requires a base branch for every selected repository', async () => {
    const create = vi.spyOn(api, 'createProject');
    renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.clear(branchInput('acme/demo'));
    expect(screen.getByRole('button', { name: 'Criar projeto' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(create).not.toHaveBeenCalled();
  });

  it.each([
    ['repo_access_denied', 403, 'Você não tem acesso a um ou mais repositórios no GitHub. Peça acesso ou escolha outros.'],
    ['duplicate_repository', 409, 'Este repositório já está vinculado ao projeto. Edite o vínculo existente ou escolha outro.'],
    ['duplicate_alias', 409, 'Já existe um vínculo ativo com este rótulo. Escolha outro rótulo.'],
  ])('explains %s', async (code, status, message) => {
    vi.spyOn(api, 'createProject').mockRejectedValue(apiError(status, code));
    renderForm();
    await user.type(screen.getByLabelText('Nome'), 'Demo');
    await user.click(await screen.findByRole('option', { name: /acme\/demo/ }));
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(message);
  });
});
