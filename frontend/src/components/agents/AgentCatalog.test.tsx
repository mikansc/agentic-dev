import { act, screen, waitFor, within } from '@testing-library/react';
import { QueryClient } from '@tanstack/react-query';
import { createMemoryRouter, Outlet, RouterProvider } from 'react-router';
import { AxiosError, AxiosHeaders } from 'axios';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import type { AgentTag, AgentTagRef, RolloutSummary } from '../../types/api';
import { readAgentCatalogView, writeAgentCatalogView } from '../../services/preferences';
import { makeAgent, makeAgentActionsCatalog, makeAgentUsage, makeMe, makeModel } from '../../test/factories';
import { renderWithProviders as renderBase, setupUser } from '../../test/utils';
import { RouterHarness } from '../../test/router';
import { LocationProbe } from '../../test/location';
import { ToastProvider } from '../ui';
import type { ReactElement } from 'react';

function renderWithProviders(ui: ReactElement, options?: { route?: string }) {
  const entry = options?.route ?? '/projects/p1/settings/agents';
  return renderBase(<RouterHarness route={entry}>{ui}</RouterHarness>);
}
import { DEFAULT_HARNESSES } from '../settings/modelRules';
import { TOOL_USE_WARNING } from '../settings/ToolUseWarning';
import { AgentCatalog } from './AgentCatalog';
import { COMMAND_NOTICE, HARNESS_NOTICE } from './AgentNotices';
import { defaultManifest } from './contextManifest';

const summary: RolloutSummary = {
  rollout: '0063',
  version: 4,
  window: { days: 90, from: '2026-09-26T00:00:00+00:00', to: '2026-12-25T00:00:00+00:00' },
  previous_skills: ['old-skill'],
  previous_actions: [],
  filled: { actions: ['get_card', 'move_card'], skills: ['review'] },
  removed_forbidden: ['delete_card'],
  no_history: false,
};

/** Edit opens through `?agent=<uuid>`, so agents that get edited carry real UUIDs. */
const REVIEWER_ID = '00000000-0000-4000-8000-00000000000a';
const AGENT_IDS = {
  a: '00000000-0000-4000-8000-00000000000a',
  b: '00000000-0000-4000-8000-00000000000b',
  c: '00000000-0000-4000-8000-00000000000c',
  d: '00000000-0000-4000-8000-00000000000d',
};

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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

describe('AgentCatalog', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    vi.spyOn(api, 'getAgentActions').mockResolvedValue(makeAgentActionsCatalog());
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    // The edit form reads the agent's detail (skills not found).
    vi.spyOn(api, 'getAgent').mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id }), usages: [] }));
  });

  it('mostra só um ícone de alerta nos agentes com aviso, sem o texto dos avisos', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Plain', model: makeModel({ harness: 'claude' }) }),
      makeAgent({ id: 'b', name: 'Other', model: makeModel({ id: 'x', harness: 'agy' }) }),
      makeAgent({ id: 'c', name: 'Cmd', command: 'make test' }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    const plain = await screen.findByTestId('agent-Plain');
    expect(within(plain).queryByRole('img', { name: /possui avisos/ })).toBeNull();
    expect(within(screen.getByTestId('agent-Other')).getByRole('img', { name: 'Other possui avisos' })).toBeInTheDocument();
    expect(within(screen.getByTestId('agent-Cmd')).getByRole('img', { name: 'Cmd possui avisos' })).toBeInTheDocument();
    expect(screen.queryByText(HARNESS_NOTICE)).toBeNull();
    expect(screen.queryByText(COMMAND_NOTICE)).toBeNull();
  });

  it('explica o ícone de alerta num tooltip', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'c', name: 'Cmd', command: 'make test' })]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await user.hover(await screen.findByRole('img', { name: 'Cmd possui avisos' }));

    expect(await screen.findByRole('tooltip')).toHaveTextContent(COMMAND_NOTICE);
  });

  it('lists agents and flags the ones that can write', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Dev', can_write: true, usage_count: 2 }),
      makeAgent({ id: 'b', name: 'Reviewer' }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    const dev = await screen.findByTestId('agent-Dev');
    expect(within(dev).getByText('pode gravar')).toBeInTheDocument();
    expect(within(dev).getByText(/usado em 2 passos/)).toBeInTheDocument();
    expect(within(screen.getByTestId('agent-Reviewer')).queryByText('pode gravar')).not.toBeInTheDocument();
  });

  it('shows the title and discrete harness badge of the agent model, or the default label', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Dev', model: makeModel({ title: 'Sonnet Rápido', identifier: 'claude-sonnet-5-5', harness: 'claude' }) }),
      makeAgent({ id: 'c', name: 'Coder', model: makeModel({ id: 'm2', title: 'Gemini 4 Neon', identifier: 'gemini-4-neon', harness: 'agy' }) }),
      makeAgent({ id: 'b', name: 'Reviewer', model: null }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    const dev = await screen.findByTestId('agent-Dev');
    expect(within(dev).getByText(/Sonnet Rápido/)).toBeInTheDocument();
    expect(within(dev).getByText('claude')).toBeInTheDocument();
    expect(within(dev).queryByText(/claude-sonnet-5-5/)).not.toBeInTheDocument();

    const coder = screen.getByTestId('agent-Coder');
    expect(within(coder).getByText(/Gemini 4 Neon/)).toBeInTheDocument();
    expect(within(coder).getByText('agy')).toBeInTheDocument();

    const reviewer = screen.getByTestId('agent-Reviewer');
    expect(within(reviewer).getByText(/modelo padrão/)).toBeInTheDocument();
    expect(within(reviewer).queryByText('claude')).not.toBeInTheDocument();
  });

  it('shows the raw effort badge next to the harness, and nothing without an effort', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Dev', model: makeModel({ title: 'Sonnet Rápido', harness: 'claude' }), effort: 'xhigh' }),
      makeAgent({ id: 'b', name: 'Reviewer', model: makeModel({ title: 'Sonnet Rápido', harness: 'claude' }) }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    const dev = await screen.findByTestId('agent-Dev');
    expect(within(dev).getByText('claude')).toBeInTheDocument();
    expect(within(dev).getByText('xhigh')).toBeInTheDocument();

    const reviewer = screen.getByTestId('agent-Reviewer');
    expect(within(reviewer).getByText('claude')).toBeInTheDocument();
    expect(within(reviewer).queryByText('xhigh')).not.toBeInTheDocument();
  });

  it('creates an agent with write access off by default', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await user.click(await screen.findByRole('button', { name: /novo agente/i }));
    expect(screen.getByLabelText('Pode gravar no repositório')).not.toBeChecked();
    await user.type(screen.getByLabelText('Nome'), 'Analyst');
    await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Gather requirements');
    await user.type(screen.getByLabelText(/skills/i), 'docs, search');
    await user.click(screen.getByRole('button', { name: /salvar agente/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      name: 'Analyst',
      description: '',
      model_id: null,
      prompt: 'Gather requirements',
      skills: ['docs', 'search'],
      actions: [],
      declined_actions: [],
      command: null,
      can_write: false,
      effort: null,
      fallback_model_id: null,
      fallback_effort: null,
      is_global: false,
      tag_ids: [],
      context_manifest: defaultManifest(),
    });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  describe('modelo do agente', () => {
    const sonnet = makeModel({ id: 'sonnet', title: 'Sonnet Rápido', identifier: 'claude-sonnet-5-5' });
    const opus = makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' });

    async function openEdit(agent = makeAgent({ id: REVIEWER_ID, name: 'Reviewer', model: sonnet })) {
      vi.spyOn(api, 'listAgents').mockResolvedValue([agent]);
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...agent, usages: [] });
      renderWithProviders(<AgentCatalog projectId="p1" />);
      await user.click(await screen.findByRole('button', { name: `Editar ${agent.name}` }));
      return update;
    }

    const options = () => within(screen.getByLabelText('Modelo')).getAllByRole('option').map((o) => o.textContent);

    it('lists the default option and the catalog by title', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: /novo agente/i }));
      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Sonnet Rápido · claude' });
      expect(options()).toEqual(['modelo padrão', 'Opus Principal · claude', 'Sonnet Rápido · claude']);
      expect(screen.getByLabelText('Modelo')).toHaveValue('');
    });

    it('creates an agent with the chosen model', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: /novo agente/i }));
      await user.type(screen.getByLabelText('Nome'), 'Analyst');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'x');
      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Opus Principal · claude' });
      await user.selectOptions(screen.getByLabelText('Modelo'), 'opus');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'opus' });
      expect(create.mock.calls[0]![1]).not.toHaveProperty('model');
    });

    it('shows the tool use/MCP warning with the shared text, in the new and edit forms', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: REVIEWER_ID, name: 'Reviewer', model: sonnet })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: /novo agente/i }));
      expect(screen.getByRole('status')).toHaveTextContent(TOOL_USE_WARNING);
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));
      await user.click(screen.getByRole('button', { name: 'Editar Reviewer' }));
      expect(screen.getByRole('status')).toHaveTextContent(TOOL_USE_WARNING);
    });

    it('does not block choosing a model or saving the agent', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: /novo agente/i }));
      await user.type(screen.getByLabelText('Nome'), 'Analyst');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'x');
      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Sonnet Rápido · claude' });
      await user.selectOptions(screen.getByLabelText('Modelo'), 'sonnet');
      expect(screen.getByRole('status')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /salvar agente/i })).toBeEnabled();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      await waitFor(() => expect(create).toHaveBeenCalled());
      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'sonnet' });
    });

    it('sends null when an agent goes back to the default model', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      const update = await openEdit();

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Opus Principal · claude' });
      expect(screen.getByLabelText('Modelo')).toHaveValue('sonnet');
      await user.selectOptions(screen.getByLabelText('Modelo'), '');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ model_id: null });
      expect(update.mock.calls[0]![2]).not.toHaveProperty('model');
    });

    it('does not repeat the current model that is in the catalog', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, sonnet]);
      await openEdit();

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Opus Principal · claude' });
      expect(options()).toEqual(['modelo padrão', 'Opus Principal · claude', 'Sonnet Rápido · claude']);
    });

    it('keeps the current model and saves it while the catalog loads', async () => {
      vi.spyOn(api, 'listModels').mockReturnValue(new Promise(() => {}));
      const update = await openEdit();

      expect(options()).toEqual(['modelo padrão', 'Sonnet Rápido · claude']);
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![2]).toMatchObject({ model_id: 'sonnet' });
    });

    it('keeps the current model and saves it when the catalog fails', async () => {
      const list = vi.spyOn(api, 'listModels').mockRejectedValue(new Error('offline'));
      const update = await openEdit();

      await waitFor(() => expect(list).toHaveBeenCalled());
      expect(screen.getByLabelText('Modelo')).toHaveValue('sonnet');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![2]).toMatchObject({ model_id: 'sonnet' });
    });
  });

  describe('duplicar agente', () => {
    const agent = makeAgent({
      id: 'a',
      name: '[downstream] Desenvolvedor',
      description: 'Implementa a tarefa',
      model: makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' }),
      prompt: 'Implemente a tarefa do card',
      skills: ['code', 'git'],
      actions: ['get_card'],
      can_write: true,
    });

    async function openDuplicate() {
      vi.spyOn(api, 'listAgents').mockResolvedValue([agent]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentCatalog projectId="p1" />);
      await user.click(await screen.findByRole('button', { name: 'Duplicar [downstream] Desenvolvedor' }));
      return { create, update };
    }

    it('offers the action next to edit and delete', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([agent]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-[downstream] Desenvolvedor');
      expect(within(item).getByRole('button', { name: 'Duplicar [downstream] Desenvolvedor' })).toBeInTheDocument();
    });

    it('opens the creation form prefilled with the agent and the suffixed name', async () => {
      await openDuplicate();

      expect(screen.getByRole('dialog', { name: 'Duplicar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor - duplicado');
      expect(screen.getByLabelText('Descrição')).toHaveValue('Implementa a tarefa');
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('Implemente a tarefa do card');
      expect(screen.getByLabelText(/skills/i)).toHaveValue('code, git');
      expect(screen.getByLabelText('Modelo')).toHaveValue('opus');
      expect(screen.getByLabelText('Pode gravar no repositório')).toBeChecked();
    });

    it('creates a new agent on save instead of changing the original', async () => {
      const { create, update } = await openDuplicate();

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).not.toHaveBeenCalled();
      expect(create).toHaveBeenCalledWith('p1', {
        name: '[downstream] Desenvolvedor - duplicado',
        description: 'Implementa a tarefa',
        model_id: 'opus',
        prompt: 'Implemente a tarefa do card',
        skills: ['code', 'git'],
        actions: ['get_card'],
        declined_actions: [],
        command: null,
        can_write: true,
        effort: null,
        fallback_model_id: null,
        fallback_effort: null,
        is_global: false,
        tag_ids: [],
        context_manifest: defaultManifest(),
      });
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    it('keeps the form open with the conflict error when the name is already taken', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([agent]);
      vi.spyOn(api, 'createAgent').mockRejectedValue(
        apiError(409, { detail: 'Agent name already in use', code: 'conflict' }),
      );
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: 'Duplicar [downstream] Desenvolvedor' }));
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Agent name already in use');
    });
  });

  it('shows a duplicate-name error inside the form', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    vi.spyOn(api, 'createAgent').mockRejectedValue(apiError(409, { detail: 'Agent name already in use', code: 'conflict' }));
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await user.click(await screen.findByRole('button', { name: /novo agente/i }));
    await user.type(screen.getByLabelText('Nome'), 'Reviewer');
    await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'x');
    await user.click(screen.getByRole('button', { name: /salvar agente/i }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Agent name already in use');
  });

  it('explains where an agent is used when deletion is blocked', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Reviewer', usage_count: 2 })]);
    vi.spyOn(api, 'deleteAgent').mockRejectedValue(
      apiError(409, {
        detail: 'Agent is used by pipelines',
        code: 'conflict',
        usages: [
          { project_id: 'p1', project_name: 'Demo', scope: 'technical', target: 'technical', target_name: 'Refinamento técnico', position: 0 },
          // Column usages carry their board (feature 026).
          { project_id: 'p1', project_name: 'Demo', scope: 'column', target: 'review', target_name: 'Review', position: 1, board_name: 'Speckit' },
        ],
      }),
    );
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await user.click(await screen.findByRole('button', { name: 'Excluir Reviewer' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('usado em Refinamento técnico, Speckit · Review #2');
  });

  describe('busca', () => {
    const opus = makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' });
    const sonnet = makeModel({ id: 'sonnet', title: 'Sonnet Rápido', identifier: 'claude-sonnet-5-5' });
    const agents = () => [
      makeAgent({ id: AGENT_IDS.a, name: 'Revisor', description: 'revisa pull requests', model: opus, skills: ['review'] }),
      makeAgent({ id: AGENT_IDS.b, name: 'Implementador', model: sonnet, skills: ['code'] }),
      makeAgent({ id: AGENT_IDS.c, name: 'Testador', model: opus, skills: ['speckit-plan'] }),
      makeAgent({ id: AGENT_IDS.d, name: 'Revisão', model: opus, skills: [] }),
    ];
    const allNames = ['Revisor', 'Implementador', 'Testador', 'Revisão'];

    const visible = () => screen.queryAllByTestId(/^agent-/).map((el) => el.dataset.testid!.slice('agent-'.length));

    async function renderCatalog() {
      const list = vi.spyOn(api, 'listAgents').mockResolvedValue(agents());
      renderWithProviders(<AgentCatalog projectId="p1" />);
      const search = await screen.findByRole('searchbox', { name: 'Buscar agentes' });
      return { list, search };
    }

    it('shows the search placeholder', async () => {
      const { search } = await renderCatalog();
      expect(search).toHaveAttribute('placeholder', 'Buscar por nome, descrição, modelo ou skill…');
    });

    it('filters by name as the user types', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'revisor');
      expect(visible()).toEqual(['Revisor']);
      await user.clear(search);
      await user.type(search, 'rev');
      expect(visible()).toEqual(['Revisor', 'Revisão']);
    });

    it('ignores case', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'REVISOR');
      expect(visible()).toEqual(['Revisor']);
    });

    it('ignores accents', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'revisao');
      expect(visible()).toEqual(['Revisão']);
    });

    it('restores the list when the term is cleared or Esc is pressed', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'rev');
      await user.clear(search);
      expect(visible()).toEqual(allNames);

      await user.type(search, 'rev{Escape}');
      expect(search).toHaveValue('');
      expect(visible()).toEqual(allNames);
    });

    it('filters in memory without new requests', async () => {
      const { list, search } = await renderCatalog();
      await user.type(search, 'rev');
      expect(list).toHaveBeenCalledTimes(1);
    });

    it('shows every agent when the term is only spaces', async () => {
      const { search } = await renderCatalog();
      await user.type(search, '   ');
      expect(visible()).toEqual(allNames);
    });

    it.each([
      ['plan', 'Testador'],
      ['pull', 'Revisor'],
      ['rapido', 'Implementador'],
    ])('matches skills, description and model title (%s)', async (term, name) => {
      const { search } = await renderCatalog();
      await user.type(search, term);
      expect(visible()).toEqual([name]);
    });

    it('explains when nothing matches', async () => {
      const { search } = await renderCatalog();
      await user.type(search, '  xyz123  ');
      expect(screen.getByRole('status')).toHaveTextContent(/^Nenhum agente encontrado para "xyz123"$/);
      expect(visible()).toEqual([]);

      await user.clear(search);
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
      expect(visible()).toEqual(allNames);
    });

    it('hides the search when the project has no agents', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      renderWithProviders(<AgentCatalog projectId="p1" />);
      expect(await screen.findByText('Nenhum agente cadastrado ainda.')).toBeInTheDocument();
      expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    });

    it('keeps the blocked-deletion alert on the visible agent', async () => {
      vi.spyOn(api, 'deleteAgent').mockRejectedValue(
        apiError(409, {
          detail: 'Agent is used by pipelines',
          code: 'conflict',
          usages: [{ project_id: 'p1', project_name: 'Demo', scope: 'technical', target: 'technical', target_name: 'Refinamento técnico', position: 0 }],
        }),
      );
      const { search } = await renderCatalog();
      await user.type(search, 'revisor');
      await user.click(screen.getByRole('button', { name: 'Excluir Revisor' }));
      const alert = await screen.findByRole('alert');
      expect(screen.getByTestId('agent-Revisor')).toContainElement(alert);
    });

    it('re-applies the term after the list is reloaded', async () => {
      const { list, search } = await renderCatalog();
      vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent({ id: AGENT_IDS.a, name: 'Auditor' }), usages: [] });
      list.mockResolvedValue([makeAgent({ id: AGENT_IDS.a, name: 'Auditor', skills: [] }), ...agents().slice(1)]);

      await user.type(search, 'revisor');
      await user.click(screen.getByRole('button', { name: 'Editar Revisor' }));
      const name = screen.getByLabelText('Nome');
      await user.clear(name);
      await user.type(name, 'Auditor');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      // The edit dialog's tool use warning is a status too and may still be closing: find the empty list's one.
      expect(await screen.findByText('Nenhum agente encontrado para "revisor"')).toHaveAttribute('role', 'status');
      expect(screen.getByRole('searchbox', { name: 'Buscar agentes' })).toHaveValue('revisor');
    });

    it('starts with an empty term after switching projects', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue(agents());
      function Harness() {
        const [projectId, setProjectId] = useState('p1');
        return (
          <>
            <button onClick={() => setProjectId('p2')}>trocar</button>
            <AgentCatalog key={projectId} projectId={projectId} />
          </>
        );
      }
      renderWithProviders(<Harness />);
      await user.type(await screen.findByRole('searchbox', { name: 'Buscar agentes' }), 'rev');
      await user.click(screen.getByRole('button', { name: 'trocar' }));
      expect(await screen.findByRole('searchbox', { name: 'Buscar agentes' })).toHaveValue('');
    });

    it('still opens the new-agent form while filtering', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'xyz');
      await user.click(screen.getByRole('button', { name: /novo agente/i }));
      expect(screen.getByRole('dialog')).toBeInTheDocument();
    });
  });

  describe('tags', () => {
    const tagNames = ['Alfa', 'Beta', 'Gama', 'Delta', 'Épsilon', 'Zeta'];
    const tags = tagNames.map((name, index) => ({ id: `t${index}`, name, color: 'teal' as const }));

    it('lists every tag of the agent in the list view', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      const list = within(item).getByRole('list', { name: 'Tags de Dev' });
      expect(within(list).getAllByRole('listitem').map((entry) => entry.textContent)).toEqual(tagNames);
      expect(within(item).queryByText(/^\+\d+$/)).toBeNull();
    });

    it('shows up to four tags in the grid and collapses the rest into a +N badge with a tooltip', async () => {
      writeAgentCatalogView('anonymous', 'grid');
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      const list = within(item).getByRole('list', { name: 'Tags de Dev' });
      expect(within(list).getByText('Delta')).toBeInTheDocument();
      expect(within(list).queryByText('Épsilon')).toBeNull();
      expect(within(list).queryByText('Zeta')).toBeNull();

      await user.hover(within(list).getByText('+2'));
      expect(await screen.findByRole('tooltip')).toHaveTextContent('Épsilon, Zeta');
    });

    it('shows no +N badge in the grid with four tags or fewer', async () => {
      writeAgentCatalogView('anonymous', 'grid');
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: tags.slice(0, 4) })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      expect(within(item).getAllByRole('listitem')).toHaveLength(4);
      expect(within(item).queryByText(/^\+\d+$/)).toBeNull();
    });

    it('renders no tag list for an agent without tags', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      expect(within(await screen.findByTestId('agent-Dev')).queryByRole('list', { name: 'Tags de Dev' })).toBeNull();
    });

    describe('atalho rápido de tags', () => {
      const alfa: AgentTagRef = { id: 't0', name: 'Alfa', color: 'teal' };
      const beta: AgentTagRef = { id: 't1', name: 'Beta', color: 'violet' };
      const catalog = [alfa, beta];
      const asCatalog = (items: AgentTagRef[]): AgentTag[] =>
        items.map((tag) => ({ ...tag, agent_count: 0, global_agent_count: 0, project_count: 0, created_at: '', updated_at: '' }));

      async function openShortcut(view: 'list' | 'grid') {
        writeAgentCatalogView('anonymous', view);
        vi.spyOn(api, 'listAgentTags').mockResolvedValue(asCatalog(catalog));
        renderWithProviders(<AgentCatalog projectId="p1" />);
        const item = await screen.findByTestId('agent-Dev');
        await user.click(within(item).getByRole('button', { name: 'Editar tags de Dev' }));
        return { item, dialog: await screen.findByRole('dialog', { name: 'Tags de Dev' }) };
      }

      it.each(['list', 'grid'] as const)('adds an existing tag at once and keeps the popover open (%s)', async (view) => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: [alfa] })]);
        const update = vi
          .spyOn(api, 'updateAgent')
          .mockResolvedValue({ ...makeAgent({ id: 'a', name: 'Dev', tags: catalog }), usages: [] });
        const { dialog } = await openShortcut(view);

        await user.click(within(dialog).getByRole('combobox'));
        await user.click(await within(dialog).findByRole('option', { name: /Beta/ }));

        await waitFor(() => expect(update).toHaveBeenCalledWith('p1', 'a', { tag_ids: ['t0', 't1'] }));
        expect(update).toHaveBeenCalledTimes(1);
        expect(screen.getByRole('dialog', { name: 'Tags de Dev' })).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Salvar' })).toBeNull();
        const list = await screen.findByRole('list', { name: 'Tags de Dev' });
        await waitFor(() => expect(within(list).getByText('Beta')).toBeInTheDocument());
      });

      it('removes a tag at once without bumping the agent version shown', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', version: 3, tags: catalog })]);
        const update = vi
          .spyOn(api, 'updateAgent')
          .mockResolvedValue({ ...makeAgent({ id: 'a', name: 'Dev', version: 3, tags: [beta] }), usages: [] });
        const { item, dialog } = await openShortcut('list');

        await user.click(within(dialog).getByRole('button', { name: 'Remover tag Alfa' }));

        await waitFor(() => expect(update).toHaveBeenCalledWith('p1', 'a', { tag_ids: ['t1'] }));
        await waitFor(() => expect(within(item).queryByRole('list', { name: 'Tags de Dev' })?.textContent).toBe('Beta'));
        expect(within(item).getByText('· v3')).toBeInTheDocument();
        expect(screen.getByRole('dialog', { name: 'Tags de Dev' })).toBeInTheDocument();
      });

      it('creates a tag quickly and links it with a single PATCH', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: [] })]);
        const created: AgentTag = { id: 't9', name: 'Nova', color: 'teal', agent_count: 0, global_agent_count: 0, project_count: 0, created_at: '', updated_at: '' };
        vi.spyOn(api, 'createAgentTag').mockResolvedValue(created);
        const update = vi
          .spyOn(api, 'updateAgent')
          .mockResolvedValue({
            ...makeAgent({ id: 'a', name: 'Dev', tags: [{ id: created.id, name: created.name, color: created.color }] }),
            usages: [],
          });
        const { dialog } = await openShortcut('list');

        await user.type(within(dialog).getByRole('combobox'), 'Nova');
        await user.click(await within(dialog).findByRole('option', { name: /Criar tag/ }));

        await waitFor(() => expect(update).toHaveBeenCalledWith('p1', 'a', { tag_ids: ['t9'] }));
        expect(screen.getByRole('dialog', { name: 'Tags de Dev' })).toBeInTheDocument();
        const list = await screen.findByRole('list', { name: 'Tags de Dev' });
        await waitFor(() => expect(within(list).getByText('Nova')).toBeInTheDocument());
      });

      it('queues the requests of a batch triage in the order of the clicks', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: [] })]);
        const releases: Array<() => void> = [];
        const update = vi.spyOn(api, 'updateAgent').mockImplementation(
          (_p, _a, body) =>
            new Promise((resolve) =>
              releases.push(() =>
                resolve({
                  ...makeAgent({ id: 'a', name: 'Dev', tags: catalog.filter((tag) => body.tag_ids?.includes(tag.id)) }),
                  usages: [],
                }),
              ),
            ),
        );
        const { dialog } = await openShortcut('list');

        await user.click(within(dialog).getByRole('combobox'));
        await user.click(await within(dialog).findByRole('option', { name: /Alfa/ }));
        expect(await within(dialog).findByRole('status')).toHaveTextContent('Salvando…');
        await user.click(within(dialog).getByRole('combobox'));
        await user.click(await within(dialog).findByRole('option', { name: /Beta/ }));

        // The second request only goes out when the first settles.
        expect(update).toHaveBeenCalledTimes(1);
        releases[0]?.();
        await waitFor(() => expect(update).toHaveBeenCalledTimes(2));
        expect(update.mock.calls[1]?.[2]).toEqual({ tag_ids: ['t0', 't1'] });
        releases[1]?.();
        await waitFor(() => expect(within(dialog).queryByText('Salvando…')).toBeNull());
      });

      it('reverts to the confirmed tags and explains the failure in pt-BR', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: [alfa] })]);
        vi.spyOn(api, 'updateAgent').mockRejectedValue(apiError(500, { detail: 'boom' }));
        const { item, dialog } = await openShortcut('list');

        await user.click(within(dialog).getByRole('button', { name: 'Remover tag Alfa' }));

        expect(await within(dialog).findByRole('alert')).toHaveTextContent('Não foi possível salvar as tags de Dev. Tente novamente.');
        // The draft is gone: the tag is back in the picker and in the list.
        await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Remover tag Alfa' })).toBeInTheDocument());
        expect(within(item).getByRole('list', { name: 'Tags de Dev' })).toHaveTextContent('Alfa');
        expect(screen.getByRole('dialog', { name: 'Tags de Dev' })).toBeInTheDocument();
      });

      it('is reachable by keyboard and closes with Escape returning focus to the trigger', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
        vi.spyOn(api, 'listAgentTags').mockResolvedValue(asCatalog(catalog));
        renderWithProviders(<AgentCatalog projectId="p1" />);
        const trigger = within(await screen.findByTestId('agent-Dev')).getByRole('button', { name: 'Editar tags de Dev' });

        trigger.focus();
        await user.keyboard('{Enter}');
        const dialog = await screen.findByRole('dialog', { name: 'Tags de Dev' });
        await waitFor(() => expect(within(dialog).getByRole('combobox')).toHaveFocus());
        // The first Escape closes the suggestions of the combobox, the second closes the popover.
        await user.keyboard('{Escape}');
        expect(screen.getByRole('dialog', { name: 'Tags de Dev' })).toBeInTheDocument();
        await user.keyboard('{Escape}');

        expect(screen.queryByRole('dialog', { name: 'Tags de Dev' })).toBeNull();
        expect(trigger).toHaveFocus();
      });

      it('moves focus to the first enabled control and closes with Escape when at the 20-tag limit', async () => {
        const twentyTags: AgentTagRef[] = Array.from({ length: 20 }, (_, i) => ({
          id: `t${i}`,
          name: `Tag ${i}`,
          color: 'teal',
        }));
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: twentyTags })]);
        vi.spyOn(api, 'listAgentTags').mockResolvedValue(asCatalog(twentyTags));
        renderWithProviders(<AgentCatalog projectId="p1" />);
        const trigger = within(await screen.findByTestId('agent-Dev')).getByRole('button', { name: 'Editar tags de Dev' });

        trigger.focus();
        await user.keyboard('{Enter}');
        const dialog = await screen.findByRole('dialog', { name: 'Tags de Dev' });
        expect(within(dialog).getByRole('combobox')).toBeDisabled();
        await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Remover tag Tag 0' })).toHaveFocus());

        await user.keyboard('{Escape}');
        expect(screen.queryByRole('dialog', { name: 'Tags de Dev' })).toBeNull();
        expect(trigger).toHaveFocus();
      });

      it('clears the error when closing and reopening the popover', async () => {
        vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev', tags: [alfa] })]);
        vi.spyOn(api, 'updateAgent').mockRejectedValue(apiError(500, { detail: 'boom' }));
        const { item, dialog } = await openShortcut('list');

        await user.click(within(dialog).getByRole('button', { name: 'Remover tag Alfa' }));
        expect(await within(dialog).findByRole('alert')).toHaveTextContent('Não foi possível salvar as tags de Dev. Tente novamente.');

        const trigger = within(item).getByRole('button', { name: 'Editar tags de Dev' });
        await user.click(trigger);
        expect(screen.queryByRole('dialog', { name: 'Tags de Dev' })).toBeNull();

        await user.click(trigger);
        const reopened = await screen.findByRole('dialog', { name: 'Tags de Dev' });
        expect(within(reopened).queryByRole('alert')).toBeNull();
      });
    });
  });

  describe('view mode', () => {
    it('renders every agent as a list item of the catalog list', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      expect(item.tagName).toBe('LI');
      expect(item.closest('ul')).not.toBeNull();
    });

    it('toggles between list and grid, defaulting to list', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      expect(item).toHaveAttribute('data-view', 'list');
      expect(screen.getByRole('radiogroup', { name: 'Visualizar agentes' })).toBeInTheDocument();
      expect(screen.getByRole('radio', { name: 'Lista' })).toBeChecked();
      expect(screen.getByRole('radio', { name: /grade/i })).not.toBeChecked();

      await user.click(screen.getByRole('radio', { name: /grade/i }));
      expect(screen.getByTestId('agent-Dev')).toHaveAttribute('data-view', 'grid');
      expect(screen.getByRole('radio', { name: /grade/i })).toBeChecked();

      await user.click(screen.getByRole('radio', { name: 'Lista' }));
      expect(screen.getByTestId('agent-Dev')).toHaveAttribute('data-view', 'list');
      expect(screen.getByRole('radio', { name: 'Lista' })).toBeChecked();
    });

    it('hides the toggle when there are no agents', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      renderWithProviders(<AgentCatalog projectId="p1" />);
      await screen.findByText(/nenhum agente cadastrado/i);
      expect(screen.queryByRole('radiogroup', { name: 'Visualizar agentes' })).not.toBeInTheDocument();
    });

    it('restores the saved view', async () => {
      writeAgentCatalogView('anonymous', 'grid');
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      expect(await screen.findByTestId('agent-Dev')).toHaveAttribute('data-view', 'grid');
      expect(screen.getByRole('radio', { name: /grade/i })).toBeChecked();
    });

    it('saves the chosen view for the current user', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('radio', { name: /grade/i }));
      expect(readAgentCatalogView('anonymous')).toBe('grid');

      await user.click(screen.getByRole('radio', { name: 'Lista' }));
      expect(readAgentCatalogView('anonymous')).toBe('list');
    });

    it('restores the saved view of the signed-in user', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ username: 'ana' }));
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Dev' })]);
      writeAgentCatalogView('ana', 'grid');
      writeAgentCatalogView('bob', 'list');
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const item = await screen.findByTestId('agent-Dev');
      await waitFor(() => expect(item).toHaveAttribute('data-view', 'grid'));
    });
  });

  describe('escopo global e bloqueio multi-projeto', () => {
    it('shows the Global badge only on global agents', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: 'local-1', name: 'LocalOnly', is_global: false }),
        makeAgent({ id: 'global-1', name: 'GlobalOnly', is_global: true, project_id: null }),
      ]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const localItem = await screen.findByTestId('agent-LocalOnly');
      const globalItem = screen.getByTestId('agent-GlobalOnly');
      expect(within(localItem).queryByText('Global')).not.toBeInTheDocument();
      expect(within(globalItem).getByText('Global')).toBeInTheDocument();
    });

    it('renders homonymous local and global agents in API order, distinguished by the Global badge', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: 'local-rev', name: 'Reviewer', is_global: false, description: 'Local version' }),
        makeAgent({ id: 'global-rev', name: 'Reviewer', is_global: true, project_id: null, description: 'Global version' }),
      ]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      const items = await screen.findAllByTestId('agent-Reviewer');
      expect(items).toHaveLength(2);
      expect(within(items[0]!).getByText('Local version')).toBeInTheDocument();
      expect(within(items[0]!).queryByText('Global')).not.toBeInTheDocument();
      expect(within(items[1]!).getByText('Global version')).toBeInTheDocument();
      expect(within(items[1]!).getByText('Global')).toBeInTheDocument();
    });

    it('filters by scope (Todos, Do projeto, Globais) and combines with text search', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: 'a', name: 'Alpha', is_global: false, skills: ['code'] }),
        makeAgent({ id: 'b', name: 'Beta', is_global: true, project_id: null, skills: ['review'] }),
        makeAgent({ id: 'c', name: 'Gamma', is_global: true, project_id: null, skills: ['code'] }),
      ]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await screen.findByTestId('agent-Alpha');
      const scopeGroup = screen.getByRole('radiogroup', { name: 'Filtrar escopo dos agentes' });
      expect(within(scopeGroup).getByRole('radio', { name: 'Todos' })).toBeChecked();

      await user.click(within(scopeGroup).getByRole('radio', { name: 'Do projeto' }));
      expect(screen.getByTestId('agent-Alpha')).toBeInTheDocument();
      expect(screen.queryByTestId('agent-Beta')).not.toBeInTheDocument();
      expect(screen.queryByTestId('agent-Gamma')).not.toBeInTheDocument();

      await user.click(within(scopeGroup).getByRole('radio', { name: 'Globais' }));
      expect(screen.queryByTestId('agent-Alpha')).not.toBeInTheDocument();
      expect(screen.getByTestId('agent-Beta')).toBeInTheDocument();
      expect(screen.getByTestId('agent-Gamma')).toBeInTheDocument();

      const search = screen.getByRole('searchbox', { name: 'Buscar agentes' });
      await user.type(search, 'code');
      expect(screen.queryByTestId('agent-Beta')).not.toBeInTheDocument();
      expect(screen.getByTestId('agent-Gamma')).toBeInTheDocument();

      await user.clear(search);
      await user.type(search, 'alpha');
      expect(screen.getByRole('status')).toHaveTextContent('Nenhum agente encontrado para "alpha"');

      await user.click(within(scopeGroup).getByRole('radio', { name: 'Todos' }));
      expect(screen.getByTestId('agent-Alpha')).toBeInTheDocument();
    });

    it('shows the scope empty-state message when no agents match the selected scope without search query', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Alpha', is_global: false })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await screen.findByTestId('agent-Alpha');
      await user.click(screen.getByRole('radio', { name: 'Globais' }));
      expect(screen.getByRole('status')).toHaveTextContent('Nenhum agente encontrado neste filtro.');
    });

    it('hides the scope filter when the project has no agents', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([]);
      renderWithProviders(<AgentCatalog projectId="p1" />);
      await screen.findByText(/nenhum agente cadastrado/i);
      expect(screen.queryByRole('radiogroup', { name: 'Filtrar escopo dos agentes' })).not.toBeInTheDocument();
    });

    it('lists project name and pipeline for usages in other projects when deletion is blocked', async () => {
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: 'g1', name: 'GlobalReviewer', is_global: true, project_id: null, usage_count: 2 }),
      ]);
      vi.spyOn(api, 'deleteAgent').mockRejectedValue(
        apiError(409, {
          detail: 'Agent is used by pipelines',
          code: 'conflict',
          usages: [
            makeAgentUsage({
              project_id: 'p1',
              project_name: 'Projeto A',
              scope: 'technical',
              target: 'technical',
              target_name: 'Refinamento técnico',
            }),
            makeAgentUsage({
              project_id: 'p2',
              project_name: 'Projeto B',
              scope: 'column',
              target: 'review',
              target_name: 'Review',
              position: 1,
              board_name: 'Kanban',
            }),
          ],
        }),
      );
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await user.click(await screen.findByRole('button', { name: 'Excluir GlobalReviewer' }));
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('usado em Refinamento técnico, Projeto B · Kanban · Review #2');
    });
  });

  it('shows the rollout note only on agents still on the rollout version', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Fresh', version: 4, rollout_summary: summary }),
      makeAgent({ id: 'b', name: 'Edited', version: 5, rollout_summary: summary }),
      makeAgent({ id: 'c', name: 'Never', version: 4, rollout_summary: null }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    expect(await within(await screen.findByTestId('agent-Fresh')).findByTestId('rollout-note')).toHaveTextContent(
      'Virada para a v4',
    );
    expect(within(screen.getByTestId('agent-Edited')).queryByTestId('rollout-note')).not.toBeInTheDocument();
    expect(within(screen.getByTestId('agent-Never')).queryByTestId('rollout-note')).not.toBeInTheDocument();
  });

  describe('filtro combinável por tags e URL', () => {
    const TAG_A = '11111111-1111-4111-8111-111111111111';
    const TAG_B = '22222222-2222-4222-8222-222222222222';
    const TAG_MISSING = '33333333-3333-4333-8333-333333333333';
    const refA: AgentTagRef = { id: TAG_A, name: 'Backend', color: 'teal' };
    const refB: AgentTagRef = { id: TAG_B, name: 'Revisão', color: 'violet' };
    const catalog: AgentTag[] = [
      { ...refA, agent_count: 2, global_agent_count: 0, project_count: 1, created_at: '', updated_at: '' },
      { ...refB, agent_count: 1, global_agent_count: 0, project_count: 1, created_at: '', updated_at: '' },
    ];
    const visible = () => screen.queryAllByTestId(/^agent-/).map((el) => el.dataset.testid!.slice('agent-'.length));

    it('inicia em Todas as tags (E), alterna para Qualquer uma (OU) e mantém Sem tag exclusiva', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue(catalog);
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: '1', name: 'AB', tags: [refA, refB] }),
        makeAgent({ id: '2', name: 'OnlyA', tags: [refA] }),
        makeAgent({ id: '3', name: 'NoTag', tags: [] }),
      ]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await screen.findByTestId('agent-AB');
      const modeGroup = await screen.findByRole('radiogroup', { name: 'Combinação das tags' });
      expect(within(modeGroup).getByRole('radio', { name: 'Todas as tags (E)' })).toBeChecked();

      const tagGroup = screen.getByRole('group', { name: 'Filtrar agentes por tags' });
      await user.click(within(tagGroup).getByRole('button', { name: 'Backend' }));
      await user.click(within(tagGroup).getByRole('button', { name: 'Revisão' }));
      expect(visible()).toEqual(['AB']);

      await user.click(within(modeGroup).getByRole('radio', { name: 'Qualquer uma (OU)' }));
      expect(visible()).toEqual(['AB', 'OnlyA']);

      // Sem tag é mutuamente exclusiva com tags específicas
      await user.click(within(tagGroup).getByRole('button', { name: 'Sem tag' }));
      expect(visible()).toEqual(['NoTag']);
      expect(within(tagGroup).getByRole('button', { name: 'Backend' })).toHaveAttribute('aria-pressed', 'false');
    });

    it('orienta a criar tags quando o catálogo está vazio e mantém Sem tag funcional', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: '1', name: 'Solo', tags: [] })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      expect(await screen.findByText(/Nenhuma tag criada ainda/)).toBeInTheDocument();
      const untaggedBtn = screen.getByRole('button', { name: 'Sem tag' });
      await user.click(untaggedBtn);
      expect(untaggedBtn).toHaveAttribute('aria-pressed', 'true');
      expect(visible()).toEqual(['Solo']);
    });

    it('exibe botão Limpar filtros no estado vazio filtrado', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue(catalog);
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: '1', name: 'Tagged', tags: [refA] })]);
      renderWithProviders(<AgentCatalog projectId="p1" />);

      await screen.findByTestId('agent-Tagged');
      await user.click(screen.getByRole('button', { name: 'Sem tag' }));
      expect(screen.getByRole('status')).toHaveTextContent('Nenhum agente encontrado neste filtro.');

      await user.click(screen.getByRole('button', { name: 'Limpar filtros' }));
      expect(visible()).toEqual(['Tagged']);
    });

    it('remove tags inexistentes da URL e exibe Notice dispensável', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue(catalog);
      vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: '1', name: 'AB', tags: [refA] })]);
      renderWithProviders(<AgentCatalog projectId="p1" />, {
        route: `/projects/p1/settings/agents?tag=${TAG_A}&tag=${TAG_MISSING}`,
      });

      const noticeText = await screen.findByText('Uma tag do link não existe mais e foi removida do filtro.');
      const notice = noticeText.closest('[role="status"]') as HTMLElement;
      expect(notice).not.toBeNull();
      await screen.findByTestId('agent-AB');
      expect(visible()).toEqual(['AB']);

      await user.click(within(notice).getByRole('button', { name: 'Fechar aviso' }));
      expect(screen.queryByText(/não existe mais/)).not.toBeInTheDocument();
    });

    it('remove o agente da lista filtrada imediatamente após perder a tag pelo atalho rápido', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue(catalog);
      vi.spyOn(api, 'listAgents').mockResolvedValue([
        makeAgent({ id: '1', name: 'Dev', tags: [refA] }),
        makeAgent({ id: '2', name: 'Other', tags: [refA] }),
      ]);
      vi.spyOn(api, 'updateAgent').mockResolvedValue({
        ...makeAgent({ id: '1', name: 'Dev', tags: [] }),
        usages: [],
      });
      renderWithProviders(<AgentCatalog projectId="p1" />, {
        route: `/projects/p1/settings/agents?tag=${TAG_A}`,
      });

      const item = await screen.findByTestId('agent-Dev');
      await user.click(within(item).getByRole('button', { name: 'Editar tags de Dev' }));
      const dialog = await screen.findByRole('dialog', { name: 'Tags de Dev' });
      await user.click(within(dialog).getByRole('button', { name: 'Remover tag Backend' }));

      await waitFor(() => expect(screen.queryByTestId('agent-Dev')).not.toBeInTheDocument());
      expect(screen.getByTestId('agent-Other')).toBeInTheDocument();
    });
  });

  describe('edição pela URL (?agent=)', () => {
    const LIST = '/projects/p1/settings/agents';
    const ALFA = '00000000-0000-4000-8000-0000000000a1';
    const BETA = '00000000-0000-4000-8000-0000000000b2';
    const GLOBAL = '00000000-0000-4000-8000-0000000000c3';
    const MISSING = '00000000-0000-4000-8000-0000000000d4';
    const FROM_LIST = { agentEditFromList: true };

    const catalog = () => [
      makeAgent({ id: ALFA, name: 'Alfa' }),
      makeAgent({ id: BETA, name: 'Beta' }),
      makeAgent({ id: GLOBAL, name: 'Global Dev', is_global: true }),
    ];

    function Root() {
      return (
        <ToastProvider>
          <Outlet />
          <LocationProbe />
        </ToastProvider>
      );
    }

    /** `entries` are the history stack, the last one being the current page. */
    function renderCatalogRouter(entries: Array<string | { pathname: string; search?: string; state?: unknown }>, client?: QueryClient) {
      const router = createMemoryRouter(
        [
          {
            element: <Root />,
            children: [
              { path: '/projects/:projectId/settings/agents', element: <AgentCatalog projectId="p1" /> },
              { path: '/elsewhere', element: <p>Outra tela</p> },
            ],
          },
        ],
        { initialEntries: entries, initialIndex: entries.length - 1 },
      );
      renderBase(<RouterProvider router={router} />, client);
      return router;
    }

    const search = (router: ReturnType<typeof renderCatalogRouter>) => router.state.location.search;
    const editDialog = (name: string) => screen.findByRole('dialog', { name: `Editar agente — ${name}` });

    beforeEach(() => {
      vi.spyOn(api, 'listAgents').mockResolvedValue(catalog());
    });

    it('abre a edição ao carregar a URL (recarregar ou colar o link)', async () => {
      const router = renderCatalogRouter([`${LIST}?agent=${ALFA}`]);

      expect(await editDialog('Alfa')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${ALFA}`);
    });

    it('abrir pela listagem grava ?agent= e Voltar/Avançar fecham e reabrem o modal', async () => {
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Beta' }));
      expect(await editDialog('Beta')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${BETA}`);
      expect(router.state.location.state).toEqual(FROM_LIST);

      await act(() => router.navigate(-1));
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');

      await act(() => router.navigate(1));
      expect(await editDialog('Beta')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${BETA}`);
    });

    it('fechar pelo modal volta uma entrada quando a edição foi aberta pela listagem', async () => {
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Alfa' }));
      await editDialog('Alfa');
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(router.state.location.pathname).toBe(LIST);
      expect(search(router)).toBe('');
      expect(router.state.historyAction).toBe('POP');
    });

    const discardDialog = () => screen.queryByRole('dialog', { name: 'Descartar alterações?' });
    const dirtyPrompt = async () => {
      await editDialog('Alfa');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), ' extra');
    };

    it('com alterações, Cancelar pede confirmação e descartar volta uma única entrada', async () => {
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Alfa' }));
      await dirtyPrompt();
      await user.click(within(screen.getByRole('dialog', { name: 'Editar agente — Alfa' })).getByRole('button', { name: 'Cancelar' }));

      expect(discardDialog()).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${ALFA}`);
      await user.click(within(discardDialog()!).getByRole('button', { name: 'Descartar alterações' }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');
      expect(router.state.historyAction).toBe('POP');
      expect(router.state.location.pathname).toBe(LIST);
    });

    it('com alterações, Voltar pede confirmação e cancelar mantém o modal, as edições e a URL', async () => {
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Alfa' }));
      await dirtyPrompt();
      await act(() => router.navigate(-1));

      expect(discardDialog()).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${ALFA}`);
      await user.click(within(discardDialog()!).getByRole('button', { name: 'Cancelar' }));

      expect(discardDialog()).toBeNull();
      expect(search(router)).toBe(`?agent=${ALFA}`);
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue(`${makeAgent().prompt} extra`);
    });

    it('com alterações, trocar para outro ?agent= pede confirmação antes de abrir o outro agente', async () => {
      const router = renderCatalogRouter([`${LIST}?agent=${ALFA}`]);

      await dirtyPrompt();
      await act(() => router.navigate(`${LIST}?agent=${BETA}`));

      expect(discardDialog()).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${ALFA}`);
      await user.click(within(discardDialog()!).getByRole('button', { name: 'Descartar alterações' }));

      expect(await editDialog('Beta')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${BETA}`);
    });

    it('salvar com alterações fecha sem confirmação e sem diálogo residual', async () => {
      vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent({ id: ALFA, name: 'Alfa' }), usages: [] });
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Alfa' }));
      await dirtyPrompt();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');
    });

    it('salvar fecha o modal e remove ?agent= ao voltar uma entrada', async () => {
      vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent({ id: ALFA, name: 'Alfa' }), usages: [] });
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: 'Editar Alfa' }));
      await editDialog('Alfa');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');
    });

    it('chegando de outra tela, fechar substitui a entrada e um Voltar leva à tela anterior', async () => {
      const router = renderCatalogRouter(['/elsewhere', `${LIST}?agent=${ALFA}`]);

      await editDialog('Alfa');
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');
      expect(router.state.historyAction).toBe('REPLACE');
      await act(() => router.navigate(-1));
      expect(router.state.location.pathname).toBe('/elsewhere');
    });

    it('salvar com a URL aberta de fora também substitui a entrada', async () => {
      vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent({ id: ALFA, name: 'Alfa' }), usages: [] });
      const router = renderCatalogRouter(['/elsewhere', `${LIST}?agent=${ALFA}`]);

      await editDialog('Alfa');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(router.state.historyAction).toBe('REPLACE');
      expect(search(router)).toBe('');
    });

    it('Novo agente e Duplicar não alteram a URL', async () => {
      const router = renderCatalogRouter([LIST]);

      await user.click(await screen.findByRole('button', { name: /novo agente/i }));
      expect(await screen.findByRole('dialog', { name: 'Novo agente' })).toBeInTheDocument();
      expect(search(router)).toBe('');
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));

      await user.click(screen.getByRole('button', { name: 'Duplicar Alfa' }));
      expect(await screen.findByRole('dialog', { name: 'Duplicar agente — Alfa' })).toBeInTheDocument();
      expect(search(router)).toBe('');
    });

    it('carrega o agente oculto pelos filtros e mantém os filtros ao fechar', async () => {
      const router = renderCatalogRouter([`${LIST}?scope=global&agent=${ALFA}`]);

      expect(await editDialog('Alfa')).toBeInTheDocument();
      expect(screen.queryByTestId('agent-Alfa')).toBeNull();
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('?scope=global');
      expect(screen.getByTestId('agent-Global Dev')).toBeInTheDocument();
    });

    it('abre agente global pela URL mesmo com scope=project', async () => {
      const router = renderCatalogRouter([`${LIST}?scope=project&agent=${GLOBAL}`]);

      expect(await editDialog('Global Dev')).toBeInTheDocument();
      expect(api.getAgent).toHaveBeenCalledTimes(1); // only the form's own detail read, not the fallback
      expect(search(router)).toBe(`?scope=project&agent=${GLOBAL}`);
    });

    it('UUID inválido mostra o toast, limpa agent com replace e mantém a listagem', async () => {
      const router = renderCatalogRouter(['/elsewhere', `${LIST}?scope=project&agent=nao-e-uuid`]);

      expect(await screen.findByTestId('toast')).toHaveTextContent('Agente não encontrado');
      await waitFor(() => expect(search(router)).toBe('?scope=project'));
      expect(router.state.historyAction).toBe('REPLACE');
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(await screen.findByTestId('agent-Alfa')).toBeInTheDocument();
      expect(api.getAgent).not.toHaveBeenCalled();
    });

    it('404 do detalhe mostra o toast, limpa agent com replace e preserva os filtros', async () => {
      vi.spyOn(api, 'getAgent').mockRejectedValue(apiError(404, { detail: 'not found' }));
      const router = renderCatalogRouter(['/elsewhere', `${LIST}?scope=project&agent=${MISSING}`]);

      expect(await screen.findByTestId('toast')).toHaveTextContent('Agente não encontrado');
      await waitFor(() => expect(search(router)).toBe('?scope=project'));
      expect(router.state.historyAction).toBe('REPLACE');
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(api.getAgent).toHaveBeenCalledTimes(1);
      expect(await screen.findByTestId('agent-Alfa')).toBeInTheDocument();
    });

    it('falha temporária mantém a URL, oferece Tentar novamente e Fechar', async () => {
      const client = new QueryClient({ defaultOptions: { queries: { retry: 1, retryDelay: 0, refetchOnWindowFocus: false } } });
      const getAgent = vi
        .spyOn(api, 'getAgent')
        .mockRejectedValueOnce(apiError(500, { detail: 'Servidor indisponível' }))
        .mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id, name: 'Recuperado' }), usages: [] }));
      const router = renderCatalogRouter([`${LIST}?agent=${MISSING}`], client);

      const errorDialog = await screen.findByRole('dialog', { name: 'Não foi possível carregar o agente' });
      expect(within(errorDialog).getByRole('alert')).toHaveTextContent('Servidor indisponível');
      expect(getAgent).toHaveBeenCalledTimes(1); // no automatic retry despite the client's retry: 1
      expect(search(router)).toBe(`?agent=${MISSING}`);
      expect(screen.queryByTestId('toast')).toBeNull();

      await user.click(within(errorDialog).getByRole('button', { name: 'Tentar novamente' }));
      expect(await editDialog('Recuperado')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${MISSING}`);
    });

    it('falha da listagem ainda carrega o agente da URL e oferece Tentar novamente', async () => {
      vi.spyOn(api, 'listAgents').mockRejectedValue(apiError(500, { detail: 'Listagem indisponível' }));
      vi.spyOn(api, 'getAgent')
        .mockRejectedValueOnce(apiError(500, { detail: 'Servidor indisponível' }))
        .mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id, name: 'Recuperado' }), usages: [] }));
      const router = renderCatalogRouter([`${LIST}?agent=${MISSING}`]);

      const errorDialog = await screen.findByRole('dialog', { name: 'Não foi possível carregar o agente' });
      expect(within(errorDialog).getByRole('alert')).toHaveTextContent('Servidor indisponível');
      expect(search(router)).toBe(`?agent=${MISSING}`);

      await user.click(within(errorDialog).getByRole('button', { name: 'Tentar novamente' }));
      expect(await editDialog('Recuperado')).toBeInTheDocument();
      expect(search(router)).toBe(`?agent=${MISSING}`);
    });

    it('Fechar no erro temporário remove agent com replace', async () => {
      vi.spyOn(api, 'getAgent').mockRejectedValue(apiError(500, { detail: 'Servidor indisponível' }));
      const router = renderCatalogRouter(['/elsewhere', `${LIST}?agent=${MISSING}`]);

      const errorDialog = await screen.findByRole('dialog', { name: 'Não foi possível carregar o agente' });
      // The modal's own X is also named "Fechar"; the text button is the one the user reads.
      await user.click(within(errorDialog).getByText('Fechar'));

      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(search(router)).toBe('');
      expect(router.state.historyAction).toBe('REPLACE');
    });
  });
});
