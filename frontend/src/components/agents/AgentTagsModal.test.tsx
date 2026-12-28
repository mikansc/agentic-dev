import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeAgentActionsCatalog } from '../../test/factories';
import { MemoryRouter } from 'react-router';
import { renderWithProviders, setupUser } from '../../test/utils';
import { DEFAULT_HARNESSES } from '../settings/modelRules';
import type { AgentTag } from '../../types/api';
import { AgentCatalog } from './AgentCatalog';
import { AgentTagsModal } from './AgentTagsModal';

let user: ReturnType<typeof setupUser>;

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  });
}

function makeTag(overrides: Partial<AgentTag> = {}): AgentTag {
  return {
    id: 't1',
    name: 'Revisão',
    color: 'violet',
    agent_count: 0,
    global_agent_count: 0,
    project_count: 0,
    created_at: '2026-12-28T00:00:00Z',
    updated_at: '2026-12-28T00:00:00Z',
    ...overrides,
  };
}

beforeEach(() => {
  user = setupUser();
});

describe('AgentTagsModal', () => {
  it('shows the global scope notice and the tags with colors and usage counts', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([
      makeTag({ id: 'a', name: 'Backend', color: 'teal', agent_count: 3, project_count: 2 }),
      makeTag({ id: 'b', name: 'Revisão', agent_count: 1, global_agent_count: 1, project_count: 1 }),
      makeTag({ id: 'c', name: 'Livre' }),
    ]);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    expect(await screen.findByRole('dialog', { name: 'Gerenciar tags' })).toBeInTheDocument();
    expect(screen.getByText(/globais na instância/)).toBeInTheDocument();
    const backend = await screen.findByTestId('tag-Backend');
    expect(within(backend).getByText('3 agentes · 2 projetos')).toBeInTheDocument();
    expect(within(screen.getByTestId('tag-Revisão')).getByText('1 agente · 1 projeto')).toBeInTheDocument();
    expect(within(screen.getByTestId('tag-Livre')).getByText('0 agentes · 0 projetos')).toBeInTheDocument();
  });

  it('explains the empty catalog', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    expect(await screen.findByText('Nenhuma tag criada ainda.')).toBeInTheDocument();
  });

  it('creates a tag with an automatic color, then refreshes and clears the form', async () => {
    const list = vi.spyOn(api, 'listAgentTags').mockResolvedValueOnce([]);
    const create = vi.spyOn(api, 'createAgentTag').mockResolvedValue(makeTag({ name: 'Nova' }));
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);
    await screen.findByText('Nenhuma tag criada ainda.');
    list.mockResolvedValue([makeTag({ name: 'Nova' })]);

    const submit = screen.getByRole('button', { name: 'Criar tag' });
    expect(submit).toBeDisabled();
    await user.type(screen.getByRole('textbox', { name: 'Nome da nova tag' }), 'Nova');
    await user.click(submit);

    await waitFor(() => expect(create).toHaveBeenCalledWith({ name: 'Nova' }));
    expect(await screen.findByTestId('tag-Nova')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Nome da nova tag' })).toHaveValue('');
  });

  it('creates a tag with the chosen palette color', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createAgentTag').mockResolvedValue(makeTag());
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);
    await screen.findByText('Nenhuma tag criada ainda.');

    await user.type(screen.getByRole('textbox', { name: 'Nome da nova tag' }), 'Docs');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Cor da nova tag' }), 'Coral');
    await user.click(screen.getByRole('button', { name: 'Criar tag' }));

    await waitFor(() => expect(create).toHaveBeenCalledWith({ name: 'Docs', color: 'coral' }));
  });

  it('lists every palette color with its pt-BR label', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);
    await screen.findByText('Nenhuma tag criada ainda.');

    const options = within(screen.getByRole('combobox', { name: 'Cor da nova tag' })).getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual([
      'Automática',
      'Ardósia',
      'Violeta',
      'Índigo',
      'Turquesa',
      'Rosa',
      'Fúcsia',
      'Coral',
      'Lima',
    ]);
  });

  it('reports a name collision in pt-BR and keeps what was typed', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    vi.spyOn(api, 'createAgentTag').mockRejectedValue(
      apiError(409, { detail: 'Another tag already has this name', code: 'tag_name_conflict' }),
    );
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);
    await screen.findByTestId('tag-Revisão');

    await user.type(screen.getByRole('textbox', { name: 'Nome da nova tag' }), 'revisao');
    await user.click(screen.getByRole('button', { name: 'Criar tag' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe uma tag com este nome.');
    expect(screen.getByRole('textbox', { name: 'Nome da nova tag' })).toHaveValue('revisao');
  });

  it('renames and recolors a tag, sending both fields', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    const update = vi.spyOn(api, 'updateAgentTag').mockResolvedValue(makeTag({ name: 'Code review', color: 'lime' }));
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Editar tag Revisão' }));
    const name = screen.getByRole('textbox', { name: 'Nome da tag Revisão' });
    expect(name).toHaveFocus();
    await user.clear(name);
    await user.type(name, 'Code review');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Cor da tag Revisão' }), 'Lima');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => expect(update).toHaveBeenCalledWith('t1', { name: 'Code review', color: 'lime' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Salvar' })).not.toBeInTheDocument());
  });

  it('keeps the edit open and explains a name collision', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    vi.spyOn(api, 'updateAgentTag').mockRejectedValue(apiError(409, { detail: 'x', code: 'tag_name_conflict' }));
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Editar tag Revisão' }));
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe uma tag com este nome.');
    expect(screen.getByRole('button', { name: 'Salvar' })).toBeInTheDocument();
  });

  it('cancels an edit without calling the API', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    const update = vi.spyOn(api, 'updateAgentTag');
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Editar tag Revisão' }));
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));

    expect(update).not.toHaveBeenCalled();
    expect(screen.getByTestId('tag-Revisão')).toBeInTheDocument();
  });

  it('deletes an unused tag directly, without confirmation', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    const del = vi.spyOn(api, 'deleteAgentTag').mockResolvedValue(undefined);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Excluir tag Revisão' }));

    await waitFor(() => expect(del).toHaveBeenCalledWith('t1', false));
    expect(screen.queryByRole('dialog', { name: 'Excluir tag em uso' })).not.toBeInTheDocument();
  });

  it('asks for confirmation naming the affected agents and projects before deleting a tag in use', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag({ agent_count: 4, project_count: 2 })]);
    const del = vi.spyOn(api, 'deleteAgentTag').mockResolvedValue(undefined);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Excluir tag Revisão' }));

    const dialog = await screen.findByRole('dialog', { name: 'Excluir tag em uso' });
    expect(del).not.toHaveBeenCalled();
    expect(dialog).toHaveTextContent('está em 4 agentes de 2 projetos');
    await user.click(within(dialog).getByRole('button', { name: 'Excluir e desvincular' }));

    await waitFor(() => expect(del).toHaveBeenCalledWith('t1', true));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Excluir tag em uso' })).not.toBeInTheDocument());
  });

  it('cancelling the confirmation keeps the tag and never calls the API', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag({ agent_count: 1, project_count: 1 })]);
    const del = vi.spyOn(api, 'deleteAgentTag').mockResolvedValue(undefined);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Excluir tag Revisão' }));
    await user.click(within(await screen.findByRole('dialog', { name: 'Excluir tag em uso' })).getByRole('button', { name: 'Cancelar' }));

    expect(del).not.toHaveBeenCalled();
    expect(screen.getByTestId('tag-Revisão')).toBeInTheDocument();
  });

  it('shows the real impact when the tag was linked meanwhile (409 tag_in_use)', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    const del = vi
      .spyOn(api, 'deleteAgentTag')
      .mockRejectedValueOnce(
        apiError(409, { detail: 'in use', code: 'tag_in_use', agent_count: 2, global_agent_count: 1, project_count: 5 }),
      )
      .mockResolvedValue(undefined);
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Excluir tag Revisão' }));

    const dialog = await screen.findByRole('dialog', { name: 'Excluir tag em uso' });
    expect(dialog).toHaveTextContent('está em 2 agentes de 5 projetos');
    await user.click(within(dialog).getByRole('button', { name: 'Excluir e desvincular' }));
    await waitFor(() => expect(del).toHaveBeenLastCalledWith('t1', true));
  });

  it('shows an unexpected delete failure inline', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag()]);
    vi.spyOn(api, 'deleteAgentTag').mockRejectedValue(apiError(404, { detail: 'Tag not found', code: 'not_found' }));
    renderWithProviders(<AgentTagsModal onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: 'Excluir tag Revisão' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Tag not found');
  });

  it('closes with Escape', async () => {
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    const onClose = vi.fn();
    renderWithProviders(<AgentTagsModal onClose={onClose} />);
    await screen.findByText('Nenhuma tag criada ainda.');

    await user.keyboard('{Escape}');

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe('Gerenciar tags button in AgentCatalog', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    vi.spyOn(api, 'getAgentActions').mockResolvedValue(makeAgentActionsCatalog());
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([makeTag({ name: 'Global' })]);
  });

  it('opens the modal even when the project has no agents', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    renderWithProviders(<MemoryRouter initialEntries={['/projects/p1/settings/agents']}><AgentCatalog projectId="p1" /></MemoryRouter>);

    expect(await screen.findByText('Nenhum agente cadastrado ainda.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Gerenciar tags/ }));

    expect(await screen.findByRole('dialog', { name: 'Gerenciar tags' })).toBeInTheDocument();
    expect(await screen.findByTestId('tag-Global')).toBeInTheDocument();
  });

  it('is reachable by keyboard and closes back to the catalog', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    renderWithProviders(<MemoryRouter initialEntries={['/projects/p1/settings/agents']}><AgentCatalog projectId="p1" /></MemoryRouter>);
    await screen.findByText('Nenhum agente cadastrado ainda.');

    const button = screen.getByRole('button', { name: /Gerenciar tags/ });
    button.focus();
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('dialog', { name: 'Gerenciar tags' })).toBeInTheDocument();
    await user.keyboard('{Escape}');

    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Gerenciar tags' })).not.toBeInTheDocument());
    expect(button).toHaveFocus();
  });
});
