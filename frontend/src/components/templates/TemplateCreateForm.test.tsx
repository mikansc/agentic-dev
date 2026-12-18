import { useState } from 'react';
import { screen, waitFor } from '@testing-library/react';
import type { QueryClient } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import type { RepoTemplate } from '../../types/api';
import { makeGitHubOwnerList, makeRepoOptions, makeRepoTemplate } from '../../test/factories';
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
});
