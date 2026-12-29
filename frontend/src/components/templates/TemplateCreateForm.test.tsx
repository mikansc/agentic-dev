import { useState } from 'react';
import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import type { RepoTemplate } from '../../types/api';
import {
  makeGitHubOwnerList,
  makeGitHubRepository,
  makeProject,
  makeProjectRepository,
  makeRepoOptions,
  makeRepoTemplate,
} from '../../test/factories';
import { LocationProbe } from '../../test/location';
import { renderWithProviders, setupUser } from '../../test/utils';
import { TemplateCreateForm } from './TemplateCreateForm';

const TEMPLATE = makeRepoTemplate({
  id: 't-params',
  name: 'serviço HTTP',
  description: null,
  is_builtin: false,
  updated_at: '2026-12-15T00:00:00Z',
  definition: {
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: null,
        required: true,
        default: 'api',
        options: null,
      },
    ],
    files: {},
    project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
  },
});

const REFETCHED: RepoTemplate = {
  ...TEMPLATE,
  updated_at: '2026-12-16T00:00:00Z',
  definition: {
    ...TEMPLATE.definition,
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: null,
        required: true,
        default: 'billing',
        options: null,
      },
    ],
  },
};

/** Same version as TEMPLATE, but a fresh parameters array with a new default. */
const REFETCHED_SAME_VERSION: RepoTemplate = {
  ...TEMPLATE,
  definition: {
    ...TEMPLATE.definition,
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: null,
        required: true,
        default: 'billing',
        options: null,
      },
    ],
  },
};

/** Swaps the catalog for a refetched definition with the same template id. */
function Harness({ initial, updated }: { initial: RepoTemplate; updated: RepoTemplate }) {
  const [templates, setTemplates] = useState([initial]);
  return (
    <>
      <button type="button" onClick={() => setTemplates([updated])}>
        Atualizar catálogo
      </button>
      <TemplateCreateForm templates={templates} owners={makeGitHubOwnerList()} />
    </>
  );
}

function renderForm(initial: RepoTemplate = TEMPLATE, updated: RepoTemplate = REFETCHED) {
  return renderWithProviders(<Harness initial={initial} updated={updated} />, {
    route: '/templates',
    path: '/templates',
  });
}

function renderFormOnly(client?: QueryClient) {
  return renderWithProviders(
    <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />,
    { route: '/templates', path: '/templates', client },
  );
}

/**
 * Tracks mutation resets through the observer detach emitted by React Query.
 *
 * The rendering branch already hides residual `repo_already_exists` and `linkExisting` errors,
 * so asserting the DOM alone would stay green even without `create.reset()`/`linkExisting.reset()`
 * in `clearConflict`. Watching `observerRemoved` proves the stale mutation state was discarded.
 */
function trackMutationResets(client: QueryClient) {
  const resetMutationIds: number[] = [];
  const unsubscribe = client.getMutationCache().subscribe((event) => {
    if (event.type === 'observerRemoved') resetMutationIds.push(event.mutation.mutationId);
  });
  return {
    resetMutationIds,
    stop: unsubscribe,
  };
}

const EXISTING_REPO = {
  full_name: 'alice/widgets',
  html_url: 'https://github.com/alice/widgets',
  default_branch: 'main',
  private: true,
  owner: 'alice',
};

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

beforeEach(() => {
  vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions());
});

afterEach(() => vi.restoreAllMocks());

describe('TemplateCreateForm parameter defaults', () => {
  it('reapplies the defaults when a refetched definition changes under the same id', async () => {
    const user = setupUser();
    renderForm();

    const service = await screen.findByLabelText(/serviço \*/i);
    expect(service).toHaveValue('api');

    await user.clear(service);
    await user.type(service, 'custom');

    await user.click(screen.getByRole('button', { name: 'Atualizar catálogo' }));

    await waitFor(() => expect(service).toHaveValue('billing'));
  });

  it('reapplies the defaults when the parameters array changes without a new version', async () => {
    const user = setupUser();
    renderForm(TEMPLATE, REFETCHED_SAME_VERSION);

    const service = await screen.findByLabelText(/serviço \*/i);
    await user.clear(service);
    await user.type(service, 'custom');

    await user.click(screen.getByRole('button', { name: 'Atualizar catálogo' }));

    await waitFor(() => expect(service).toHaveValue('billing'));
  });

  it('keeps the typed value when a new parameters array has the same content and version', async () => {
    const user = setupUser();
    renderForm(TEMPLATE, structuredClone(TEMPLATE));

    const service = await screen.findByLabelText(/serviço \*/i);
    await user.clear(service);
    await user.type(service, 'custom');

    await user.click(screen.getByRole('button', { name: 'Atualizar catálogo' }));

    expect(service).toHaveValue('custom');
  });
});

describe('TemplateCreateForm residual 409', () => {
  const conflict = () =>
    apiError(409, {
      code: 'repo_already_exists',
      detail: 'Já existe um repositório com este nome.',
      existing_repo: EXISTING_REPO,
    });

  it('discards the conflict and the mutation error when the repository name changes', async () => {
    const user = setupUser();
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(conflict());
    const { client } = renderFormOnly();

    const repoName = await screen.findByLabelText(/nome do repositório/i);
    await user.type(repoName, 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();

    const resets = trackMutationResets(client);
    await user.type(repoName, '-2');

    await waitFor(() => expect(resets.resetMutationIds).toHaveLength(1));
    expect(screen.queryByText('Já existe um repositório com esse nome')).not.toBeInTheDocument();
    expect(screen.queryByText('Não foi possível criar o projeto')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('discards the conflict and the mutation error when the owner changes', async () => {
    const user = setupUser();
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(conflict());
    const { client } = renderFormOnly();

    await user.type(await screen.findByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();

    const resets = trackMutationResets(client);
    await user.click(screen.getByRole('radio', { name: /@acme/i }));

    await waitFor(() => expect(resets.resetMutationIds).toHaveLength(1));
    expect(screen.queryByText('Já existe um repositório com esse nome')).not.toBeInTheDocument();
    expect(screen.queryByText('Não foi possível criar o projeto')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('clears a failed link attempt when the repository data changes', async () => {
    const user = setupUser();
    vi.spyOn(api, 'createProjectFromTemplate').mockRejectedValue(conflict());
    vi.spyOn(api, 'createProject').mockRejectedValue(
      apiError(403, { code: 'repo_access_denied', detail: 'O app não vê este repositório.' }),
    );
    const { client } = renderFormOnly();

    const repoName = await screen.findByLabelText(/nome do repositório/i);
    await user.type(repoName, 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));
    await user.click(await screen.findByRole('button', { name: 'Vincular repositório existente' }));
    expect(await screen.findByText('Repositório fora do alcance do GitHub App')).toBeInTheDocument();

    const resets = trackMutationResets(client);
    await user.type(repoName, '-2');

    await waitFor(() => expect(resets.resetMutationIds).toHaveLength(2));
    expect(screen.queryByText('Já existe um repositório com esse nome')).not.toBeInTheDocument();
    expect(screen.queryByText('Repositório fora do alcance do GitHub App')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('loads projects on demand with retry: false even under production-like QueryClient', async () => {
    const user = setupUser();
    const listProjects = vi
      .spyOn(api, 'listProjects')
      .mockRejectedValue(apiError(500, { detail: 'Falha ao listar projetos' }));
    const client = new QueryClient({
      defaultOptions: { queries: { retry: 1, retryDelay: 0, refetchOnWindowFocus: false } },
    });

    renderWithProviders(
      <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />,
      { client, route: '/templates', path: '/templates' },
    );
    expect(listProjects).not.toHaveBeenCalled();

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    expect(await screen.findByText('Falha ao listar projetos')).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(1);
  });

  it('preserves filled fields when toggling destination and validates target project', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    renderFormOnly();

    const repoInput = await screen.findByLabelText(/nome do repositório/i);
    await user.type(repoInput, 'billing');
    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));

    expect(screen.getByLabelText(/nome do repositório/i)).toHaveValue('billing');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));
    expect(await screen.findByText('Selecione um projeto existente.')).toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Novo projeto' }));
    expect(screen.getByLabelText(/nome do repositório/i)).toHaveValue('billing');
  });

  it('creates repository in existing project, invalidates caches, and navigates to settings', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    const createInProject = vi.spyOn(api, 'createProjectRepositoryFromTemplate').mockResolvedValue({
      repository: makeProjectRepository({ id: 'r-2', repo_slug: 'admin/billing', alias: 'billing' }),
      github: makeGitHubRepository({ full_name: 'admin/billing' }),
      warnings: [],
    });

    const { client } = renderWithProviders(
      <>
        <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />
        <LocationProbe />
      </>,
      { route: '/templates', path: '/templates' },
    );
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    await user.selectOptions(await screen.findByLabelText(/projeto existente/i), 'p-1');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'billing');
    await user.type(screen.getByLabelText('Rótulo'), 'billing');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));

    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p-1/settings'),
    );
    expect(createInProject).toHaveBeenCalledWith('p-1', {
      template_id: TEMPLATE.id,
      repo_name: 'billing',
      alias: 'billing',
      parameters: { service: 'api' },
    });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['projects'] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['project', 'p-1'] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['repositoryAccess', 'p-1'] });
  });

  it('shows nonfatal warnings in existing project mode before opening settings', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    vi.spyOn(api, 'createProjectRepositoryFromTemplate').mockResolvedValue({
      repository: makeProjectRepository({ id: 'r-2', repo_slug: 'admin/billing' }),
      github: makeGitHubRepository({ full_name: 'admin/billing' }),
      warnings: [
        {
          code: 'github_app_access_missing',
          detail: 'O GitHub App ainda não enxerga o repositório.',
          install_url: 'https://github.com/apps/agentic-dev/installations/new',
        },
      ],
    });

    renderWithProviders(
      <>
        <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />
        <LocationProbe />
      </>,
      { route: '/templates', path: '/templates' },
    );

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    await user.selectOptions(await screen.findByLabelText(/projeto existente/i), 'p-1');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'billing');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));

    expect(await screen.findByText('Repositório criado e vinculado com avisos')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /revisar acesso do app/i })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Abrir projeto' }));
    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p-1/settings'),
    );
  });

  it('links existing repo on 409 in existing project mode and resets residual errors on edit', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    vi.spyOn(api, 'createProjectRepositoryFromTemplate').mockRejectedValue(conflict());
    const addRepo = vi
      .spyOn(api, 'addProjectRepository')
      .mockRejectedValueOnce(
        apiError(409, {
          code: 'duplicate_alias',
          detail: "Já existe um vínculo ativo com o rótulo 'core'. Escolha outro rótulo.",
        }),
      )
      .mockResolvedValueOnce(makeProjectRepository({ id: 'r-2', alias: 'billing' }));

    const { client } = renderWithProviders(
      <>
        <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />
        <LocationProbe />
      </>,
      { route: '/templates', path: '/templates' },
    );

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    await user.selectOptions(await screen.findByLabelText(/projeto existente/i), 'p-1');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'billing');
    await user.type(screen.getByLabelText('Rótulo'), 'core');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));
    expect(await screen.findByText('Já existe um repositório com esse nome')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Vincular repositório existente' }));
    expect(await screen.findByText('Rótulo já em uso')).toBeInTheDocument();

    const resets = trackMutationResets(client);
    await user.clear(screen.getByLabelText('Rótulo'));
    await user.type(screen.getByLabelText('Rótulo'), 'billing');
    await waitFor(() => expect(resets.resetMutationIds).toHaveLength(2));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    // Retry conflict -> link succeeds via addProjectRepository
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));
    await user.click(await screen.findByRole('button', { name: 'Vincular repositório existente' }));

    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p-1/settings'),
    );
    expect(addRepo).toHaveBeenLastCalledWith('p-1', {
      repo_url: EXISTING_REPO.html_url,
      alias: 'billing',
      default_branch: EXISTING_REPO.default_branch,
    });
  });

  it('shows D21 and repository_leftover errors in existing project mode', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    vi.spyOn(api, 'createProjectRepositoryFromTemplate').mockRejectedValue(
      apiError(500, {
        code: 'provisioning_failed',
        detail: 'O registro não pôde ser concluído.',
        repository_leftover: {
          code: 'repository_leftover',
          detail: 'O repositório admin/billing ficou no GitHub e precisa ser removido manualmente.',
        },
      }),
    );
    renderFormOnly();

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    await user.selectOptions(await screen.findByLabelText(/projeto existente/i), 'p-1');
    await user.type(screen.getByLabelText(/nome do repositório/i), 'billing');
    await user.click(screen.getByRole('button', { name: 'Criar e vincular repositório' }));

    expect(await screen.findByText('Não foi possível criar e vincular o repositório')).toBeInTheDocument();
    expect(screen.getByText(/admin\/billing ficou no github/i)).toBeInTheDocument();
  });

  it('shows write_adrs on by default for new projects, hides it for existing projects and forwards it on create and 409 link', async () => {
    const user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p-1', name: 'Core' })]);
    const createFromTemplate = vi
      .spyOn(api, 'createProjectFromTemplate')
      .mockRejectedValueOnce(conflict());
    const createProject = vi.spyOn(api, 'createProject').mockResolvedValue(makeProject({ id: 'p-new' }));

    renderWithProviders(
      <>
        <TemplateCreateForm templates={[TEMPLATE]} owners={makeGitHubOwnerList()} />
        <LocationProbe />
      </>,
      { route: '/templates', path: '/templates' },
    );

    const toggle = await screen.findByRole('switch', { name: /Gravar ADRs nos repositórios/ });
    expect(toggle).toBeChecked();

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    expect(screen.queryByRole('switch', { name: /Gravar ADRs nos repositórios/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Novo projeto' }));
    const restored = screen.getByRole('switch', { name: /Gravar ADRs nos repositórios/ });
    expect(restored).toBeChecked();
    await user.click(restored);
    expect(restored).not.toBeChecked();

    await user.type(screen.getByLabelText(/nome do repositório/i), 'widgets');
    await user.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() =>
      expect(createFromTemplate).toHaveBeenCalledWith(
        expect.objectContaining({ repo_name: 'widgets', write_adrs: false }),
      ),
    );

    await user.click(await screen.findByRole('button', { name: 'Vincular repositório existente' }));
    await waitFor(() =>
      expect(createProject).toHaveBeenCalledWith(
        expect.objectContaining({ write_adrs: false }),
      ),
    );
  });
});
