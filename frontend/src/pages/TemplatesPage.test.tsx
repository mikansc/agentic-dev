import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../services/api';
import {
  makeAppSettings,
  makeGitHubOwnerList,
  makeGitHubRepository,
  makeProject,
  makeRepoOptions,
  makeRepoTemplate,
} from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import type { ProjectFromTemplateResult, RepoTemplate } from '../types/api';
import { TemplatesPage } from './TemplatesPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Acme' }));
  vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([
    makeRepoTemplate(),
    makeRepoTemplate({
      id: 't-service',
      name: 'serviço HTTP',
      description: 'Serviço com Docker e CI.',
      is_builtin: false,
    }),
  ]);
  vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(makeGitHubOwnerList());
  vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions());
});

afterEach(() => vi.restoreAllMocks());

function renderPage() {
  return renderWithProviders(<TemplatesPage />, { route: '/templates', path: '/templates' });
}

const PARAMETER_TEMPLATE: RepoTemplate = makeRepoTemplate({
  id: 't-params',
  name: 'serviço HTTP',
  description: 'Serviço com Docker e CI.',
  is_builtin: false,
  definition: {
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: 'Nome do serviço.',
        required: true,
        default: 'api',
        options: null,
      },
      {
        name: 'docker',
        type: 'boolean',
        label: 'Docker',
        description: null,
        required: false,
        default: true,
        options: null,
      },
      {
        name: 'language',
        type: 'select',
        label: 'Linguagem',
        description: null,
        required: false,
        default: 'node',
        options: ['node', 'python'],
      },
      {
        name: 'region',
        type: 'select',
        label: 'Região',
        description: null,
        required: false,
        default: null,
        options: ['us', 'eu'],
      },
    ],
    files: {},
    project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
  },
});

function makeResult(overrides: Partial<ProjectFromTemplateResult> = {}): ProjectFromTemplateResult {
  return {
    project: makeProject({ id: 'p9', name: 'widgets' }),
    repository: {
      full_name: 'alice/widgets',
      html_url: 'https://github.com/alice/widgets',
      default_branch: 'main',
      private: true,
      owner: 'alice',
    },
    warnings: [],
    ...overrides,
  };
}

const location = () => screen.getByTestId('location').textContent;

function apiError(status: number, body: object): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data: body,
    headers,
    config: { headers },
  });
}

const EXISTING_REPO = {
  full_name: 'alice/widgets',
  html_url: 'https://github.com/alice/widgets',
  default_branch: 'main',
  private: true,
  owner: 'alice',
};

describe('TemplatesPage', () => {
  it('opens on the create tab and lists the catalog with the blank template selected by default', async () => {
    renderPage();

    expect(await screen.findByRole('tab', { name: 'Criar projeto' })).toHaveAttribute('aria-selected', 'true');
    const blank = await screen.findByRole('option', { name: /em branco/i });
    expect(blank).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: /serviço HTTP/i })).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByText('Padrão')).toBeInTheDocument();
  });

  it('shows the personal account with the PAT status and a link to configure it', async () => {
    renderPage();

    const personal = await screen.findByRole('radio', { name: /@alice/i });
    expect(personal).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText('PAT configurado')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /configurar token pessoal/i })).toHaveAttribute(
      'href',
      '/settings/tokens#github-pat',
    );
  });

  it('lists the installed organizations and blocks the ones without creation permission', async () => {
    vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(
      makeGitHubOwnerList({
        organizations: [
          { login: 'acme', avatar_url: null, repository_selection: 'all', can_create_repositories: true },
          { login: 'blocked', avatar_url: null, repository_selection: 'selected', can_create_repositories: false },
          { login: 'unknown', avatar_url: null, repository_selection: null, can_create_repositories: null },
        ],
      }),
    );
    renderPage();

    const blocked = await screen.findByRole('radio', { name: /@blocked/i });
    expect(blocked).toBeDisabled();
    expect(screen.getByText('Sem permissão de criação')).toBeInTheDocument();

    const unknown = screen.getByRole('radio', { name: /@unknown/i });
    expect(unknown).toBeEnabled();
    expect(screen.getByText('Permissão de criação desconhecida')).toBeInTheDocument();

    expect(screen.getByRole('radio', { name: /@acme/i })).toBeEnabled();
  });

  it('lets the owner be switched to an organization', async () => {
    renderPage();

    await user.click(await screen.findByRole('radio', { name: /@acme/i }));
    expect(screen.getByRole('radio', { name: /@acme/i })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /@alice/i })).toHaveAttribute('aria-checked', 'false');
  });

  it('lists the templates in the management tab and protects the built-in', async () => {
    renderPage();

    await user.click(await screen.findByRole('tab', { name: 'Gerenciar templates' }));

    expect(await screen.findByText('Templates cadastrados')).toBeInTheDocument();
    expect(screen.getByText('Embutido')).toBeInTheDocument();
    expect(screen.getByText('Serviço com Docker e CI.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Excluir em branco' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Excluir serviço HTTP' })).toBeEnabled();
  });

  it('creates a template in the management tab and refreshes the creation catalog', async () => {
    const catalog = [makeRepoTemplate()];
    vi.spyOn(api, 'listRepoTemplates').mockImplementation(() => Promise.resolve([...catalog]));
    const created = makeRepoTemplate({
      id: 't-new',
      name: 'novo template',
      description: null,
      is_builtin: false,
    });
    vi.spyOn(api, 'createRepoTemplate').mockImplementation(async () => {
      catalog.push(created);
      return created;
    });
    renderPage();

    await user.click(await screen.findByRole('tab', { name: 'Gerenciar templates' }));
    await user.click(await screen.findByRole('button', { name: 'Novo template' }));
    await user.type(screen.getByLabelText('Nome do template *'), 'novo template');
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(await screen.findByText('novo template')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Criar projeto' }));
    expect(await screen.findByRole('option', { name: /novo template/i })).toBeInTheDocument();
  });

  it('renders the repository fields with the .gitignore and license options from GitHub', async () => {
    renderPage();

    expect(await screen.findByLabelText(/nome do repositório/i)).toBeInTheDocument();
    const gitignore = screen.getByLabelText(/\.gitignore/i);
    expect(gitignore).toBeEnabled();
    expect(screen.getByRole('option', { name: 'Node' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'MIT License' })).toBeInTheDocument();
    expect(screen.getByLabelText(/licença/i)).toBeEnabled();
  });

  it('offers a retry when the template catalog fails and refetches it', async () => {
    vi.spyOn(api, 'listRepoTemplates').mockRejectedValueOnce(
      apiError(500, { code: 'github_unavailable', detail: 'Falha ao carregar templates.' }),
    );
    renderPage();

    expect(await screen.findByText('Falha ao carregar templates.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /tentar de novo.*recarregar templates/i }));

    expect(await screen.findByRole('option', { name: /em branco/i })).toBeInTheDocument();
  });

  it('does not retry the template catalog automatically and refetches only on demand', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: 1, retryDelay: 0 } } });
    const list = vi
      .spyOn(api, 'listRepoTemplates')
      .mockRejectedValueOnce(apiError(500, { code: 'github_unavailable', detail: 'Falha ao carregar templates.' }))
      .mockResolvedValue([makeRepoTemplate()]);
    renderWithProviders(<TemplatesPage />, { route: '/templates', path: '/templates', client });

    expect(await screen.findByText('Falha ao carregar templates.')).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: /tentar de novo.*recarregar templates/i }));

    expect(await screen.findByRole('option', { name: /em branco/i })).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('offers a retry when the owners fail and refetches them', async () => {
    vi.spyOn(api, 'listGitHubOwners').mockRejectedValueOnce(
      apiError(500, { code: 'github_unavailable', detail: 'Falha ao carregar donos.' }),
    );
    renderPage();

    expect(await screen.findByText('Falha ao carregar donos.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /tentar de novo.*recarregar donos/i }));

    expect(await screen.findByRole('radio', { name: /@alice/i })).toBeInTheDocument();
  });

  it('offers a retry when the repository options fail and enables the selects after refetch', async () => {
    vi.spyOn(api, 'getGitHubRepoOptions').mockRejectedValueOnce(
      apiError(500, { code: 'github_unavailable', detail: 'Falha ao carregar opções.' }),
    );
    renderPage();

    expect(await screen.findByText(/não foi possível carregar as opções do github/i)).toBeInTheDocument();
    const gitignore = screen.getByLabelText(/\.gitignore/i);
    expect(gitignore).toBeDisabled();

    await user.click(screen.getByRole('button', { name: /tentar de novo.*recarregar opções/i }));

    await waitFor(() => expect(gitignore).toBeEnabled());
    expect(screen.getByRole('option', { name: 'Node' })).toBeInTheDocument();
  });

  it('creates the project with the selected template and sends the dynamic parameters', async () => {
    vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([makeRepoTemplate(), PARAMETER_TEMPLATE]);
    const create = vi.spyOn(api, 'createProjectFromTemplate').mockResolvedValue(makeResult());
    renderPage();

    await user.click(await screen.findByRole('option', { name: /serviço HTTP/i }));
    const service = await screen.findByLabelText(/serviço \*/i);
    await user.clear(service);
    await user.type(service, 'billing');
    await user.selectOptions(screen.getByLabelText(/linguagem/i), 'python');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'widgets');
    await user.selectOptions(screen.getByLabelText(/\.gitignore/i), 'Node');
    await user.selectOptions(screen.getByLabelText(/licença/i), 'mit');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({
        template_id: 't-params',
        repo_name: 'widgets',
        parameters: { service: 'billing', docker: true, language: 'python' },
        gitignore_template: 'Node',
        license_template: 'mit',
        write_adrs: true,
      }),
    );
    expect(location()).toBe('/projects/p9/board');
  });

  it('validates the repository name before calling the API', async () => {
    const create = vi.spyOn(api, 'createProjectFromTemplate');
    renderPage();

    await user.click(await screen.findByRole('button', { name: 'Criar projeto' }));

    expect(screen.getByText('Informe o nome do repositório.')).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it('shows the creation warnings with the install link before navigating to the project', async () => {
    const create = vi.spyOn(api, 'createProjectFromTemplate').mockResolvedValue(
      makeResult({
        warnings: [
          {
            code: 'github_app_access_missing',
            detail: 'O GitHub App não vê o repositório criado.',
            install_url: 'https://github.com/apps/agentic-dev/installations/new',
          },
        ],
      }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Projeto criado com avisos')).toBeInTheDocument();
    expect(screen.getByText('O GitHub App não vê o repositório criado.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /revisar acesso do app/i })).toHaveAttribute(
      'href',
      'https://github.com/apps/agentic-dev/installations/new',
    );
    expect(create).toHaveBeenCalled();
    expect(location()).toBe('/templates');

    await user.click(screen.getByRole('button', { name: 'Abrir projeto' }));
    expect(location()).toBe('/projects/p9/board');
  });

  it('keeps the form filled on 409 and links the visible existing repository', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(409, {
        code: 'repo_already_exists',
        detail: 'Já existe um repositório com este nome.',
        existing_repo: EXISTING_REPO,
      }),
    );
    const link = vi.spyOn(api, 'createProject').mockResolvedValue(makeProject({ id: 'p9', name: 'Widgets App' }));
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.type(screen.getByLabelText(/nome do projeto/i), 'Widgets App');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();
    expect(screen.getByLabelText(/nome do repositório/i)).toHaveValue('widgets');
    expect(screen.getByLabelText(/nome do projeto/i)).toHaveValue('Widgets App');
    expect(screen.getByText('alice/widgets')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Vincular repositório existente' }));

    await waitFor(() =>
      expect(link).toHaveBeenCalledWith({
        name: 'Widgets App',
        description: undefined,
        write_adrs: true,
        repositories: [{ repo_url: 'https://github.com/alice/widgets', default_branch: 'main' }],
      }),
    );
    expect(location()).toBe('/projects/p9/board');
  });

  it('clears the stale 409 error when the repository name or owner changes', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(409, {
        code: 'repo_already_exists',
        detail: 'Já existe um repositório com este nome.',
        existing_repo: EXISTING_REPO,
      }),
    );
    renderPage();

    const repoName = await screen.findByLabelText(/nome do repositório/i);
    await user.type(repoName, 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();

    // Editing the name discards the conflict and must not resurface the old 409 as a generic alert.
    await user.type(repoName, '-2');
    expect(screen.queryByText('Já existe um repositório com esse nome')).not.toBeInTheDocument();
    expect(screen.queryByText('Não foi possível criar o projeto')).not.toBeInTheDocument();

    // A second 409 followed by an owner change follows the same rule.
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: /@acme/i }));
    expect(screen.queryByText('Já existe um repositório com esse nome')).not.toBeInTheDocument();
    expect(screen.queryByText('Não foi possível criar o projeto')).not.toBeInTheDocument();
  });

  it('explains when the existing repository is not visible to the token', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(409, { code: 'repo_already_exists', detail: 'Já existe um repositório com este nome.' }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText(/não está acessível para vinculação/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Vincular repositório existente' })).not.toBeInTheDocument();
  });

  it('offers the PAT settings shortcut when the personal token is missing', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(422, { code: 'github_pat_required', detail: 'GitHub PAT is required.' }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Token pessoal do GitHub necessário')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Configurar token pessoal' })).toHaveAttribute(
      'href',
      '/settings/tokens#github-pat',
    );
  });

  it('offers the PAT settings shortcut when the personal token lacks permission', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(403, {
        code: 'github_pat_permission_missing',
        detail: 'The personal GitHub token is missing the required permissions.',
      }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Permissão do token pessoal insuficiente')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Configurar token pessoal' })).toHaveAttribute(
      'href',
      '/settings/tokens#github-pat',
    );
  });

  it('shows the repository left on GitHub when the automatic cleanup fails', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(500, {
        code: 'github_unavailable',
        detail: 'GitHub is unavailable',
        repository_leftover: {
          code: 'repository_leftover',
          detail: 'O repositório alice/widgets ficou no GitHub e precisa ser removido manualmente.',
        },
      }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText(/ficou no GitHub e precisa ser removido manualmente/i)).toBeInTheDocument();
  });

  it('offers the installation shortcut when the app lacks permission', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(403, {
        code: 'github_app_permission_missing',
        detail: 'The GitHub App installation cannot create repositories.',
        install_url: 'https://github.com/apps/agentic-dev/installations/new',
      }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Permissão do GitHub App ausente')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /revisar acesso do app/i })).toHaveAttribute(
      'href',
      'https://github.com/apps/agentic-dev/installations/new',
    );
  });

  it('blocks the submission when a required template parameter is empty', async () => {
    vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([makeRepoTemplate(), PARAMETER_TEMPLATE]);
    const create = vi.spyOn(api, 'createProjectFromTemplate');
    renderPage();

    await user.click(await screen.findByRole('option', { name: /serviço HTTP/i }));
    await user.clear(await screen.findByLabelText(/serviço \*/i));
    await user.type(screen.getByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(screen.getByText('Campo obrigatório.')).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it('sends the selected organization as the owner of the repository', async () => {
    const create = vi.spyOn(api, 'createProjectFromTemplate').mockResolvedValue(makeResult());
    renderPage();

    await user.click(await screen.findByRole('radio', { name: /@acme/i }));
    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(expect.objectContaining({ owner: 'acme', repo_name: 'widgets' })),
    );
  });

  it('shows the fallback text when the template files commit fails', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockResolvedValue(
      makeResult({ warnings: [{ code: 'template_files_commit_failed', detail: '' }] }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(
      await screen.findByText('O repositório foi criado, mas os arquivos do template não foram enviados.'),
    ).toBeInTheDocument();
  });

  it('shows the link error when linking the existing repository fails', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(409, {
        code: 'repo_already_exists',
        detail: 'Já existe um repositório com este nome.',
        existing_repo: EXISTING_REPO,
      }),
    );
    vi.spyOn(api, 'createProject').mockRejectedValue(
      apiError(403, { code: 'repo_access_denied', detail: 'O app não vê este repositório.' }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    await user.click(await screen.findByRole('button', { name: 'Vincular repositório existente' }));

    expect(await screen.findByText('Repositório fora do alcance do GitHub App')).toBeInTheDocument();
  });

  it('offers GitHub reauthorization when the creation authorization expired', async () => {
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(
      apiError(409, { code: 'github_authorization_required', detail: 'Reautorize o GitHub.' }),
    );
    renderPage();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Sua autorização do GitHub expirou ou foi revogada.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Reautorize o GitHub' }).getAttribute('href')).toContain('next=');
  });

  it('offers GitHub reauthorization when the owners payload requires it', async () => {
    vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(
      makeGitHubOwnerList({ github_authorization_required: true }),
    );
    renderPage();

    expect(
      await screen.findByText('Reautorize o GitHub para listar as organizações com o app instalado.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Reautorize o GitHub' })).toBeInTheDocument();
  });

  it('explains when the repository options came from the fallback catalog', async () => {
    vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions({ source: 'fallback' }));
    renderPage();

    expect(await screen.findByText(/catálogo de reserva/i)).toBeInTheDocument();
  });

  it('shows the loading states while templates and owners are pending', () => {
    vi.spyOn(api, 'listRepoTemplates').mockReturnValue(new Promise<never>(() => {}));
    vi.spyOn(api, 'listGitHubOwners').mockReturnValue(new Promise<never>(() => {}));
    renderPage();

    expect(screen.getByText('Carregando templates…')).toBeInTheDocument();
    expect(screen.getByText('Carregando donos do GitHub…')).toBeInTheDocument();
  });

  it('sets the tab title', async () => {
    renderPage();
    await waitFor(() => expect(document.title).toBe('Templates · Acme'));
  });

  it('creates a repository from template inside an existing project from the page', async () => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    const createInProject = vi.spyOn(api, 'createProjectRepositoryFromTemplate').mockResolvedValue({
      repository: {
        id: 'r-2',
        project_id: 'p-1',
        repo_url: 'https://github.com/admin/billing',
        repo_slug: 'admin/billing',
        alias: 'billing',
        label: 'billing',
        default_branch: 'main',
        worktree_setup_command: null,
        adr_dir: 'docs/adr',
        position: 1,
        unlinked_at: null,
        unlinked_by_id: null,
        created_at: '2026-12-20T00:00:00Z',
        updated_at: '2026-12-20T00:00:00Z',
      },
      github: makeGitHubRepository({ full_name: 'admin/billing' }),
      warnings: [{ code: 'branch_rename_failed', detail: 'A branch inicial continua main.' }],
    });
    renderPage();

    await user.click(await screen.findByRole('radio', { name: 'Projeto existente' }));
    await user.selectOptions(await screen.findByLabelText(/projeto existente/i), 'p-1');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'billing');
    await user.type(screen.getByLabelText('Rótulo'), 'billing');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));

    expect(await screen.findByText('Repositório criado e vinculado com avisos')).toBeInTheDocument();
    expect(screen.getByText('A branch inicial continua main.')).toBeInTheDocument();
    expect(createInProject).toHaveBeenCalledWith('p-1', {
      template_id: 't-blank',
      repo_name: 'billing',
      alias: 'billing',
      parameters: {},
    });
  });
});
