import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Project } from '../../types/api';
import { ProjectSettingsForm } from './ProjectSettingsForm';

function setup(project: Project = makeProject({ description: 'Descrição antiga' })) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(queryKeys.project(project.id), project);
  client.setQueryData(queryKeys.projects, [project, makeProject({ id: 'p2', name: 'Outro' })]);
  renderWithProviders(<ProjectSettingsForm project={project} />, client);
  return { client, user: setupUser() };
}

const nameInput = () => screen.getByRole('textbox', { name: 'Nome' });
const descriptionInput = () => screen.getByRole('textbox', { name: 'Descrição' });
const writeAdrsSwitch = () => screen.getByRole('switch', { name: /Gravar ADRs nos repositórios/ });
const saveButton = () => screen.getByRole('button', { name: /Salvar/ });
const discardButton = () => screen.getByRole('button', { name: 'Descartar alterações' });

describe('ProjectSettingsForm', () => {
  // The machine and repository rows have their own tests in ProjectMachines.test.tsx and
  // ProjectRepositories.test.tsx.
  beforeEach(() => {
    vi.spyOn(api, 'getProjectClones').mockResolvedValue([]);
    vi.spyOn(api, 'getProjectClonesGrouped').mockResolvedValue({ machines: [], repositories: [] });
  });
  afterEach(() => vi.restoreAllMocks());

  it('starts with the project values and nothing to save', () => {
    setup();
    expect(nameInput()).toHaveValue('Demo');
    expect(descriptionInput()).toHaveValue('Descrição antiga');
    expect(writeAdrsSwitch()).toBeChecked();
    expect(saveButton()).toBeDisabled();
    expect(discardButton()).toBeDisabled();
  });

  it('saves only the trimmed name and the description, then confirms', async () => {
    const update = vi
      .spyOn(api, 'updateProject')
      .mockImplementation(async (id, body) =>
        makeProject({
          id,
          name: body.name,
          description: body.description ?? null,
          write_adrs: body.write_adrs ?? true,
        }),
      );
    const { user } = setup();

    await user.clear(nameInput());
    await user.type(nameInput(), '  Nome novo  ');
    expect(saveButton()).toBeEnabled();
    await user.click(saveButton());

    expect(update).toHaveBeenCalledWith('p1', { name: 'Nome novo', description: 'Descrição antiga', write_adrs: true });
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
    expect(nameInput()).toHaveValue('Nome novo');
    expect(saveButton()).toBeDisabled();
  });

  it('turns write_adrs off and saves without extra confirmation', async () => {
    const update = vi
      .spyOn(api, 'updateProject')
      .mockImplementation(async (id, body) =>
        makeProject({
          id,
          name: body.name,
          description: body.description ?? null,
          write_adrs: body.write_adrs ?? true,
        }),
      );
    const { client, user } = setup();

    await user.click(writeAdrsSwitch());
    expect(writeAdrsSwitch()).not.toBeChecked();
    expect(saveButton()).toBeEnabled();
    await user.click(saveButton());

    expect(update).toHaveBeenCalledWith('p1', { name: 'Demo', description: 'Descrição antiga', write_adrs: false });
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(client.getQueryData<Project>(queryKeys.project('p1'))?.write_adrs).toBe(false);
    expect(writeAdrsSwitch()).not.toBeChecked();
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

    expect(update).toHaveBeenCalledWith('p1', { name: 'Demo', description: null, write_adrs: true });
  });

  it('discards unsaved changes', async () => {
    const { user } = setup();
    await user.type(nameInput(), ' X');
    await user.type(descriptionInput(), ' Y');
    await user.click(writeAdrsSwitch());
    await user.click(discardButton());

    expect(nameInput()).toHaveValue('Demo');
    expect(descriptionInput()).toHaveValue('Descrição antiga');
    expect(writeAdrsSwitch()).toBeChecked();
    expect(discardButton()).toBeDisabled();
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

  it('renders the Repositórios section below the general settings', () => {
    setup();
    expect(screen.getByRole('heading', { name: 'Repositórios', level: 3 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Adicionar repositório' })).toBeInTheDocument();
    expect(screen.getByText('acme/demo')).toBeInTheDocument();
  });
});
