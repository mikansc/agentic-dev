import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, type AxiosResponse } from 'axios';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject, renderWithProviders } from '../../test/utils';
import type { Project } from '../../types/api';
import { ProjectSettingsForm } from './ProjectSettingsForm';

function setup(project: Project = makeProject({ description: 'Descrição antiga' })) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(queryKeys.project(project.id), project);
  client.setQueryData(queryKeys.projects, [project, makeProject({ id: 'p2', name: 'Outro' })]);
  renderWithProviders(<ProjectSettingsForm project={project} />, client);
  return { client, user: userEvent.setup() };
}

const nameInput = () => screen.getByRole('textbox', { name: 'Nome' });
const descriptionInput = () => screen.getByRole('textbox', { name: 'Descrição' });
const saveButton = () => screen.getByRole('button', { name: /Salvar/ });
const discardButton = () => screen.getByRole('button', { name: 'Descartar alterações' });
const parallelInput = () => screen.getByRole('spinbutton', { name: 'Jobs em paralelo por runner' });
const setupInput = () => screen.getByRole('textbox', { name: 'Comando de setup da cópia de trabalho' });
const adrInput = () => screen.getByRole('textbox', { name: 'Diretório de ADRs' });

function validationError(field: string, msg: string): AxiosError {
  return new AxiosError('Unprocessable', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 422,
    data: { detail: [{ loc: ['body', field], msg }] },
  } as AxiosResponse);
}

describe('ProjectSettingsForm', () => {
  afterEach(() => vi.restoreAllMocks());

  it('starts with the project values and nothing to save', () => {
    setup();
    expect(nameInput()).toHaveValue('Demo');
    expect(descriptionInput()).toHaveValue('Descrição antiga');
    expect(saveButton()).toBeDisabled();
    expect(discardButton()).toBeDisabled();
  });

  it('saves only the trimmed name and the description, then confirms', async () => {
    const update = vi
      .spyOn(api, 'updateProject')
      .mockImplementation(async (id, body) => makeProject({ id, name: body.name, description: body.description ?? null }));
    const { user } = setup();

    await user.clear(nameInput());
    await user.type(nameInput(), '  Nome novo  ');
    expect(saveButton()).toBeEnabled();
    await user.click(saveButton());

    expect(update).toHaveBeenCalledWith('p1', { name: 'Nome novo', description: 'Descrição antiga' });
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
    expect(nameInput()).toHaveValue('Nome novo');
    expect(saveButton()).toBeDisabled();
  });

  it('puts the new name in the project caches', async () => {
    vi.spyOn(api, 'updateProject').mockImplementation(async (id, body) => makeProject({ id, name: body.name }));
    const { client, user } = setup();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Renomeado');
    await user.click(saveButton());

    await waitFor(() => expect(client.getQueryData<Project>(queryKeys.project('p1'))?.name).toBe('Renomeado'));
    expect(client.getQueryData<Project[]>(queryKeys.projects)?.map((p) => p.name)).toEqual(['Renomeado', 'Outro']);
  });

  it('blocks a blank name with a message next to the field', async () => {
    const { user } = setup();
    await user.clear(nameInput());
    await user.type(nameInput(), '   ');

    expect(saveButton()).toBeDisabled();
    expect(nameInput()).toHaveAttribute('aria-invalid', 'true');
    expect(nameInput()).toHaveAccessibleDescription('Informe o nome do projeto.');
  });

  it('sends a cleared description as null', async () => {
    const update = vi.spyOn(api, 'updateProject').mockResolvedValue(makeProject());
    const { user } = setup();

    await user.clear(descriptionInput());
    await user.click(saveButton());

    expect(update).toHaveBeenCalledWith('p1', { name: 'Demo', description: null });
  });

  it('discards unsaved changes', async () => {
    const { user } = setup();
    await user.type(nameInput(), ' X');
    await user.type(descriptionInput(), ' Y');
    await user.click(discardButton());

    expect(nameInput()).toHaveValue('Demo');
    expect(descriptionInput()).toHaveValue('Descrição antiga');
    expect(discardButton()).toBeDisabled();
  });

  it('shows the repository read-only, with a link to its web page in a new tab', async () => {
    const { user } = setup(makeProject({ repo_url: 'git@github.com:acme/demo.git' }));
    const repo = screen.getByRole('textbox', { name: 'Repositório' });
    expect(repo).toHaveAttribute('readonly');
    expect(repo).toHaveValue('git@github.com:acme/demo.git');
    await user.type(repo, 'x');
    expect(repo).toHaveValue('git@github.com:acme/demo.git');

    const link = screen.getByRole('link', { name: 'Abrir repositório em nova aba' });
    expect(link).toHaveAttribute('href', 'https://github.com/acme/demo');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link.getAttribute('rel')).toContain('noopener');
  });

  it('keeps the typed values and shows the error when saving fails', async () => {
    vi.spyOn(api, 'updateProject').mockRejectedValue(new Error('Falha de rede'));
    const { user } = setup();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Tentativa');
    await user.click(saveButton());

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha de rede');
    expect(nameInput()).toHaveValue('Tentativa');
    expect(saveButton()).toBeEnabled();
  });

  describe('Execução no runner (feature 028)', () => {
    it('shows the saved parallel limit and setup command with their help', () => {
      setup(makeProject({ max_parallel: 3, worktree_setup_command: 'npm ci' }));
      expect(screen.getByRole('heading', { name: 'Execução no runner' })).toBeInTheDocument();
      expect(parallelInput()).toHaveValue(3);
      expect(parallelInput()).toHaveAttribute('min', '1');
      expect(parallelInput()).toHaveAttribute('max', '8');
      expect(parallelInput()).toHaveAccessibleDescription(/Jobs de cards e de épicos que cada runner executa ao mesmo tempo/);
      expect(setupInput()).toHaveValue('npm ci');
      expect(setupInput()).toHaveAttribute('maxlength', '2000');
      expect(setupInput()).toHaveAttribute('placeholder', 'npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .');
      expect(setupInput()).toHaveAccessibleDescription(/Executado dentro de cada cópia nova, antes dos agentes/);
    });

    it('sends max_parallel in the same PATCH', async () => {
      const update = vi
        .spyOn(api, 'updateProject')
        .mockImplementation(async (id, body) => makeProject({ id, max_parallel: body.max_parallel ?? 2 }));
      const { user } = setup();

      expect(parallelInput()).toHaveValue(2);
      await user.clear(parallelInput());
      await user.type(parallelInput(), '4');
      await user.click(saveButton());

      expect(update).toHaveBeenCalledWith('p1', { name: 'Demo', description: 'Descrição antiga', max_parallel: 4 });
      expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
      expect(parallelInput()).toHaveValue(4);
    });

    it('blocks a limit outside 1..8 next to the field', async () => {
      const update = vi.spyOn(api, 'updateProject');
      const { user } = setup();

      await user.clear(parallelInput());
      await user.type(parallelInput(), '9');

      expect(parallelInput()).toHaveAttribute('aria-invalid', 'true');
      expect(parallelInput()).toHaveAccessibleDescription(/Use um número inteiro de 1 a 8/);
      expect(saveButton()).toBeDisabled();
      expect(update).not.toHaveBeenCalled();
    });

    it('shows a 422 on max_parallel next to the field', async () => {
      vi.spyOn(api, 'updateProject').mockRejectedValue(validationError('max_parallel', 'Valor inválido'));
      const { user } = setup();

      await user.clear(parallelInput());
      await user.type(parallelInput(), '5');
      await user.click(saveButton());

      await waitFor(() => expect(parallelInput()).toHaveAttribute('aria-invalid', 'true'));
      expect(parallelInput()).toHaveAccessibleDescription(/Valor inválido/);
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });

    it('sends the ADR directory in the same PATCH and shows a 422 next to it (feature 029)', async () => {
      const update = vi
        .spyOn(api, 'updateProject')
        .mockRejectedValueOnce(validationError('adr_dir', 'Diretório inválido'))
        .mockImplementation(async (id, body) => makeProject({ id, adr_dir: body.adr_dir }));
      const { user } = setup(makeProject({ adr_dir: 'docs/adr' }));

      expect(adrInput()).toHaveValue('docs/adr');
      await user.clear(adrInput());
      await user.type(adrInput(), '../fora');
      await user.click(saveButton());
      await waitFor(() => expect(adrInput()).toHaveAccessibleDescription(/Diretório inválido/));

      await user.clear(adrInput());
      await user.type(adrInput(), 'architecture/adr');
      await user.click(saveButton());
      expect(update).toHaveBeenLastCalledWith('p1', { name: 'Demo', description: null, adr_dir: 'architecture/adr' });
      expect(await screen.findByText('Alterações salvas')).toBeInTheDocument();
    });

    it('requires an ADR directory', async () => {
      const { user } = setup();
      await user.clear(adrInput());
      expect(adrInput()).toHaveAccessibleDescription(/Informe o diretório/);
      expect(saveButton()).toBeDisabled();
    });

    it('sends the setup command in the same PATCH, and a cleared one as null', async () => {
      const update = vi
        .spyOn(api, 'updateProject')
        .mockImplementation(async (id, body) => makeProject({ id, worktree_setup_command: body.worktree_setup_command ?? null }));
      const { user } = setup(makeProject({ worktree_setup_command: 'make deps' }));

      await user.clear(setupInput());
      await user.type(setupInput(), 'npm ci');
      await user.click(saveButton());
      expect(update).toHaveBeenLastCalledWith('p1', { name: 'Demo', description: null, worktree_setup_command: 'npm ci' });

      await screen.findByText('Alterações salvas');
      await user.clear(setupInput());
      await user.click(saveButton());
      expect(update).toHaveBeenLastCalledWith('p1', { name: 'Demo', description: null, worktree_setup_command: null });
    });

    it('shows a 422 on the setup command next to the field', async () => {
      vi.spyOn(api, 'updateProject').mockRejectedValue(validationError('worktree_setup_command', 'Comando longo demais'));
      const { user } = setup();

      await user.type(setupInput(), 'x');
      await user.click(saveButton());

      await waitFor(() => expect(setupInput()).toHaveAttribute('aria-invalid', 'true'));
      expect(setupInput()).toHaveAccessibleDescription(/Comando longo demais/);
    });
  });
});
