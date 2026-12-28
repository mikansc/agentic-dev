import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import {
  makeGitHubRepository,
  makeGitHubRepositoryList,
  makeProject,
  makeProjectRepository,
} from '../../test/factories';
import { apiError } from '../../test/errors';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Project, ProjectRepository } from '../../types/api';
import { ProjectRepositories } from './ProjectRepositories';

const API_LINK = makeProjectRepository({
  id: 'repo-1',
  alias: 'api',
  label: 'api',
  repo_slug: 'acme/api',
  repo_url: 'https://github.com/acme/api',
  default_branch: 'main',
  worktree_setup_command: 'make deps',
  adr_dir: 'docs/adr',
  position: 0,
});
const WEB_LINK = makeProjectRepository({
  id: 'repo-2',
  alias: null,
  label: 'acme/web',
  repo_slug: 'acme/web',
  repo_url: 'https://github.com/acme/web',
  default_branch: 'main',
  position: 1,
});
const LIB_REPO = makeGitHubRepository({
  full_name: 'acme/lib',
  html_url: 'https://github.com/acme/lib',
  default_branch: 'develop',
  private: false,
});

function projectWith(...repositories: ProjectRepository[]): Project {
  return makeProject({ repositories });
}

function setup(project: Project = projectWith(API_LINK, WEB_LINK)) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(queryKeys.project(project.id), project);
  client.setQueryData(queryKeys.projects, [project]);
  renderWithProviders(<ProjectRepositories project={project} />, client);
  return { client, user: setupUser() };
}

function validationError(field: string, msg: string): AxiosError {
  return new AxiosError('Unprocessable', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 422,
    data: { detail: [{ loc: ['body', field], msg }] },
  } as AxiosResponse);
}

function blockedError(cards: { card_id: string; key: string }[], epics: { epic_id: string; title: string }[]) {
  const error = apiError(409, 'repository_unlink_blocked');
  const data = error.response!.data as Record<string, unknown>;
  data.blockers = { cards, epics };
  return error;
}

function listItem(label: string): HTMLElement {
  const item = screen
    .getAllByText(label)
    .map((element) => element.closest('li'))
    .find((element): element is HTMLLIElement => element !== null);
  if (!item) throw new Error(`ListItem ${label} não encontrado`);
  return item;
}

describe('ProjectRepositories', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getProjectClones').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('lists each link with label, branch, ADR directory, setup and GitHub link', () => {
    const project = projectWith(
      { ...API_LINK, repo_url: 'git@github.com:acme/api.git' },
      WEB_LINK,
    );
    setup(project);

    const list = screen.getByRole('list');
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);

    const apiItem = listItem('api');
    expect(within(apiItem).getByText('acme/api')).toBeInTheDocument();
    expect(within(apiItem).getByText('git@github.com:acme/api.git')).toBeInTheDocument();
    expect(within(apiItem).getByText('main')).toBeInTheDocument();
    expect(within(apiItem).getByText('docs/adr')).toBeInTheDocument();
    expect(within(apiItem).getByText('make deps')).toBeInTheDocument();
    const link = within(apiItem).getByRole('link', { name: 'Abrir api no GitHub' });
    expect(link).toHaveAttribute('href', 'https://github.com/acme/api');
    expect(link).toHaveAttribute('target', '_blank');

    const webItem = listItem('acme/web');
    expect(within(webItem).getByRole('link', { name: 'Abrir acme/web no GitHub' })).toHaveAttribute(
      'href',
      'https://github.com/acme/web',
    );

    expect(screen.getByRole('button', { name: 'Adicionar repositório' })).toBeInTheDocument();
  });

  it('edits alias, base branch, setup command and ADR directory individually and updates both caches', async () => {
    const updated = makeProjectRepository({
      ...API_LINK,
      alias: 'backend',
      label: 'backend',
      default_branch: 'develop',
      worktree_setup_command: null,
      adr_dir: 'architecture/adr',
    });
    const update = vi.spyOn(api, 'updateProjectRepository').mockResolvedValue(updated);
    const { client, user } = setup();

    await user.click(within(listItem('api')).getByRole('button', { name: /Editar/ }));
    const dialog = screen.getByRole('dialog', { name: 'Editar repositório' });
    const urlInput = within(dialog).getByRole('textbox', { name: 'Repositório' });
    expect(urlInput).toHaveAttribute('readonly');
    expect(urlInput).toHaveValue('https://github.com/acme/api');
    await user.type(urlInput, 'x');
    expect(urlInput).toHaveValue('https://github.com/acme/api');

    const aliasInput = within(dialog).getByRole('textbox', { name: 'Rótulo' });
    await user.clear(aliasInput);
    await user.type(aliasInput, 'backend');
    const branchInput = within(dialog).getByRole('textbox', { name: 'Branch base' });
    await user.clear(branchInput);
    await user.type(branchInput, 'develop');
    await user.clear(within(dialog).getByRole('textbox', { name: 'Comando de setup da cópia de trabalho' }));
    const adrInput = within(dialog).getByRole('textbox', { name: 'Diretório de ADRs' });
    await user.clear(adrInput);
    await user.type(adrInput, 'architecture/adr');
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }));

    await waitFor(() =>
      expect(update).toHaveBeenCalledWith('p1', 'repo-1', {
        alias: 'backend',
        default_branch: 'develop',
        worktree_setup_command: null,
        adr_dir: 'architecture/adr',
      }),
    );
    expect(await screen.findByText('backend')).toBeInTheDocument();
    expect(screen.queryByText('api')).not.toBeInTheDocument();
    expect(within(listItem('backend')).getByText('develop')).toBeInTheDocument();
    expect(within(listItem('backend')).getByText('architecture/adr')).toBeInTheDocument();
    expect(within(listItem('backend')).getByText('acme/api')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    const cached = client.getQueryData<Project>(queryKeys.project('p1'));
    expect(cached?.repositories[0]).toMatchObject({ id: 'repo-1', label: 'backend', alias: 'backend' });
    expect(cached?.repositories[1]?.id).toBe('repo-2');
    expect(client.getQueryData<Project[]>(queryKeys.projects)?.[0]?.repositories[0]?.label).toBe('backend');
  });

  it('validates required fields and shows 422 server messages next to the repository field', async () => {
    const update = vi
      .spyOn(api, 'updateProjectRepository')
      .mockRejectedValueOnce(validationError('adr_dir', 'Diretório inválido'))
      .mockResolvedValue({ ...API_LINK, adr_dir: 'architecture/adr' });
    const { user } = setup();

    await user.click(within(listItem('api')).getByRole('button', { name: /Editar/ }));
    const dialog = screen.getByRole('dialog', { name: 'Editar repositório' });
    const adrInput = within(dialog).getByRole('textbox', { name: 'Diretório de ADRs' });
    await user.clear(adrInput);
    expect(within(dialog).getByRole('button', { name: 'Salvar' })).toBeDisabled();
    expect(adrInput).toHaveAttribute('aria-invalid', 'true');
    expect(adrInput).toHaveAccessibleDescription(/Informe o diretório/);

    await user.type(adrInput, '../fora');
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }));
    await waitFor(() => expect(adrInput).toHaveAccessibleDescription(/Diretório inválido/));
    expect(update).toHaveBeenCalledTimes(1);

    await user.clear(adrInput);
    await user.type(adrInput, 'architecture/adr');
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }));
    await waitFor(() => expect(update).toHaveBeenCalledTimes(2));
    expect(update).toHaveBeenLastCalledWith('p1', 'repo-1', {
      alias: 'api',
      default_branch: 'main',
      worktree_setup_command: 'make deps',
      adr_dir: 'architecture/adr',
    });
  });

  it('adds a repository chosen from GitHub with alias and base branch, appending it to the caches', async () => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(
      makeGitHubRepositoryList({ repositories: [LIB_REPO] }),
    );
    const added = makeProjectRepository({
      id: 'repo-3',
      alias: 'lib',
      label: 'lib',
      repo_slug: 'acme/lib',
      repo_url: LIB_REPO.html_url,
      default_branch: 'develop',
      position: 2,
    });
    const add = vi.spyOn(api, 'addProjectRepository').mockResolvedValue(added);
    const { client, user } = setup();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await user.click(screen.getByRole('button', { name: 'Adicionar repositório' }));
    const dialog = screen.getByRole('dialog', { name: 'Adicionar repositório' });
    expect(within(dialog).getByRole('button', { name: 'Adicionar' })).toBeDisabled();

    await user.click(await within(dialog).findByRole('option', { name: /acme\/lib/ }));
    expect(within(dialog).getByRole('textbox', { name: 'Branch base' })).toHaveValue('develop');
    await user.type(within(dialog).getByRole('textbox', { name: 'Rótulo' }), 'lib');
    await user.click(within(dialog).getByRole('button', { name: 'Adicionar' }));

    await waitFor(() =>
      expect(add).toHaveBeenCalledWith('p1', {
        repo_url: 'https://github.com/acme/lib',
        alias: 'lib',
        default_branch: 'develop',
        worktree_setup_command: null,
        adr_dir: 'docs/adr',
      }),
    );
    expect(await screen.findByText('lib')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const cached = client.getQueryData<Project>(queryKeys.project('p1'));
    expect(cached?.repositories.map((repo) => repo.id)).toEqual(['repo-1', 'repo-2', 'repo-3']);
    expect(client.getQueryData<Project[]>(queryKeys.projects)?.[0]?.repositories).toHaveLength(3);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.projectRepositories('p1') });
  });

  it.each([
    ['duplicate_repository', 409, 'Este repositório já está vinculado ao projeto. Edite o vínculo existente ou escolha outro.'],
    ['duplicate_alias', 409, 'Já existe um vínculo ativo com este rótulo. Escolha outro rótulo.'],
    ['repo_access_denied', 403, 'Você não tem acesso a um ou mais repositórios no GitHub. Peça acesso ou escolha outros.'],
  ])('keeps the add dialog open and explains %s', async (code, status, message) => {
    vi.spyOn(api, 'listGitHubRepositories').mockResolvedValue(
      makeGitHubRepositoryList({ repositories: [LIB_REPO] }),
    );
    vi.spyOn(api, 'addProjectRepository').mockRejectedValue(apiError(status, code));
    const { user } = setup();

    await user.click(screen.getByRole('button', { name: 'Adicionar repositório' }));
    const dialog = screen.getByRole('dialog', { name: 'Adicionar repositório' });
    await user.click(await within(dialog).findByRole('option', { name: /acme\/lib/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Adicionar' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(message);
    expect(screen.getByRole('dialog', { name: 'Adicionar repositório' })).toBeInTheDocument();
  });

  it('unlinks after confirmation, removes the link from the UI and both caches', async () => {
    const unlink = vi.spyOn(api, 'unlinkProjectRepository').mockResolvedValue(undefined);
    const { client, user } = setup();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await user.click(within(listItem('api')).getByRole('button', { name: 'Desvincular' }));
    const dialog = screen.getByRole('dialog', { name: 'Desvincular repositório' });
    expect(dialog).toHaveTextContent(/Desvincular api do projeto/);
    await user.click(within(dialog).getByRole('button', { name: 'Desvincular' }));

    await waitFor(() => expect(unlink).toHaveBeenCalledWith('p1', 'repo-1'));
    await waitFor(() => expect(screen.queryByText('api')).not.toBeInTheDocument());
    expect(screen.getByText('acme/web')).toBeInTheDocument();
    expect(client.getQueryData<Project>(queryKeys.project('p1'))?.repositories.map((repo) => repo.id)).toEqual([
      'repo-2',
    ]);
    expect(client.getQueryData<Project[]>(queryKeys.projects)?.[0]?.repositories.map((repo) => repo.id)).toEqual([
      'repo-2',
    ]);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.projectRepositories('p1') });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.boards('p1') });
  });

  it('shows the cards and epics blocking an unlink and lets the user retry', async () => {
    const unlink = vi
      .spyOn(api, 'unlinkProjectRepository')
      .mockRejectedValueOnce(
        blockedError(
          [{ card_id: 'c1', key: 'DE-7' }],
          [{ epic_id: 'e1', title: 'Autenticação via GitHub' }],
        ),
      )
      .mockResolvedValueOnce(undefined);
    const { user } = setup();

    await user.click(within(listItem('api')).getByRole('button', { name: 'Desvincular' }));
    const dialog = screen.getByRole('dialog', { name: 'Desvincular repositório' });
    await user.click(within(dialog).getByRole('button', { name: 'Desvincular' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'O repositório ainda tem trabalho ativo no projeto. Arquive os cards e conclua ou arquive os épicos antes de desvincular.',
    );
    expect(within(dialog).getByText('Cards não arquivados')).toBeInTheDocument();
    expect(within(dialog).getByText('DE-7')).toBeInTheDocument();
    expect(within(dialog).getByText('Épicos não concluídos nem arquivados')).toBeInTheDocument();
    expect(within(dialog).getByText('Autenticação via GitHub')).toBeInTheDocument();
    expect(listItem('api')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Tentar novamente' }));
    await waitFor(() => expect(unlink).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByText('api')).not.toBeInTheDocument());
  });

  it('blocks unlinking the last repository with a clear message', async () => {
    vi.spyOn(api, 'unlinkProjectRepository').mockRejectedValue(apiError(409, 'last_repository'));
    const { user } = setup(projectWith(API_LINK));

    await user.click(screen.getByRole('button', { name: 'Desvincular' }));
    const dialog = screen.getByRole('dialog', { name: 'Desvincular repositório' });
    await user.click(within(dialog).getByRole('button', { name: 'Desvincular' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'Não é possível desvincular o último repositório ativo do projeto. Inclua outro repositório antes.',
    );
    expect(listItem('api')).toBeInTheDocument();
  });

  it('shows PR comment label in list and keeps adr_dir editable with unused hint when write_adrs is off', async () => {
    const project = makeProject({ write_adrs: false, repositories: [API_LINK] });
    const { user } = setup(project);

    const apiItem = listItem('api');
    expect(within(apiItem).getByText(/ADRs no comentário do PR/)).toBeInTheDocument();
    expect(within(apiItem).queryByText('docs/adr')).not.toBeInTheDocument();

    await user.click(within(apiItem).getByRole('button', { name: /Editar/ }));
    const dialog = screen.getByRole('dialog', { name: 'Editar repositório' });
    const adrInput = within(dialog).getByRole('textbox', { name: 'Diretório de ADRs' });
    expect(adrInput).toHaveValue('docs/adr');
    expect(adrInput).toBeEnabled();
    expect(adrInput).toHaveAccessibleDescription(/Não está em uso.*preservado/i);
  });
});
