import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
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
});
