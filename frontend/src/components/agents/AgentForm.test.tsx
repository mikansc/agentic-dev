import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { Link, useNavigate } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeAgent, makeAgentActionsCatalog, makeAgentUsage, makeModel } from '../../test/factories';
import { modelLabel, type AgentTag, type RolloutSummary } from '../../types/api';
import { DEFAULT_HARNESSES } from '../settings/modelRules';
import { AgentForm } from './AgentForm';
import { REMOVAL_GLOBAL_NOTICE, REMOVAL_IN_USE_NOTICE } from './AgentActionsField';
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

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('AgentForm', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    vi.spyOn(api, 'getAgentActions').mockResolvedValue(makeAgentActionsCatalog());
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    vi.spyOn(api, 'getAgent').mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id }), usages: [] }));
  });

  describe('duplicando um agente', () => {
    const model = makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' });
    const agent = makeAgent({
      id: 'a',
      name: '[downstream] Desenvolvedor',
      description: 'Implementa a tarefa',
      model,
      prompt: 'Implemente a tarefa do card',
      skills: ['code', 'git'],
      actions: ['get_card', 'list_epics'],
      can_write: true,
    });

    function renderDuplicate() {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={agent} duplicate onClose={onClose} />, { route: '/' });
      return { create, update, onClose };
    }

    it('opens with every field of the original and the suffixed name', () => {
      renderDuplicate();

      expect(screen.getByRole('dialog', { name: 'Duplicar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor - duplicado');
      expect(screen.getByLabelText('Descrição')).toHaveValue('Implementa a tarefa');
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('Implemente a tarefa do card');
      expect(screen.getByLabelText(/skills/i)).toHaveValue('code, git');
      expect(screen.getByLabelText('Modelo')).toHaveValue('opus');
      expect(screen.getByLabelText('Pode gravar no repositório')).toBeChecked();
    });

    it('creates a new agent instead of updating the original', async () => {
      const { create, update, onClose } = renderDuplicate();

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).not.toHaveBeenCalled();
      expect(create).toHaveBeenCalledWith('p1', {
        name: '[downstream] Desenvolvedor - duplicado',
        description: 'Implementa a tarefa',
        model_id: 'opus',
        prompt: 'Implemente a tarefa do card',
        skills: ['code', 'git'],
        actions: ['get_card', 'list_epics'],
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
      expect(onClose).toHaveBeenCalled();
    });

    it('creates a global copy with the actions and skills of a global agent', async () => {
      const globalAgent = makeAgent({
        id: 'g',
        project_id: null,
        is_global: true,
        skills: ['code'],
        actions: ['create_card', 'move_card'],
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={globalAgent} duplicate onClose={vi.fn()} />, { route: '/' });

      expect(await screen.findByLabelText('Agente global')).toBeChecked();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith(
        'p1',
        expect.objectContaining({ is_global: true, skills: ['code'], actions: ['create_card', 'move_card'] }),
      );
    });

    it('copies the effort while the model still offers it', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'high',
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} duplicate onClose={vi.fn()} />, { route: '/' });

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ effort: 'high' });
    });

    it('drops an effort the copied model does not offer', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'max',
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} duplicate onClose={vi.fn()} />, { route: '/' });

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ effort: null });
    });

    it('lets the user rename the copy before saving', async () => {
      const { create } = renderDuplicate();

      const name = screen.getByLabelText('Nome');
      await user.clear(name);
      await user.type(name, 'Outro nome');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ name: 'Outro nome' });
    });

    it('keeps the edit form for the original agent', async () => {
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />, { route: '/' });

      expect(screen.getByRole('dialog', { name: 'Editar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![1]).toBe('a');
    });

    it('keeps the saved effort when editing', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'high',
      });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} onClose={vi.fn()} />, { route: '/' });

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ effort: 'high' });
    });
  });

  describe('ações por grupo (epic 1cc2aba3, D4)', () => {
    const GROUPS: Array<[string, string[]]> = [
      ['Consulta', ['get_card', 'list_epics']],
      ['Cards', ['create_card', 'update_card']],
      ['Movimentação', ['move_card']],
      ['Execução', ['run_card', 'stop_card_agent']],
      ['Épicos', ['create_epic']],
      ['Discover', ['create_idea']],
      ['Notas', ['create_note']],
    ];

    function renderForm(agent = null as ReturnType<typeof makeAgent> | null, duplicate = false) {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={agent} duplicate={duplicate} onClose={onClose} />, { route: '/' });
      return { create, update, onClose };
    }

    async function fillAndSave() {
      await user.type(screen.getByLabelText('Nome'), 'Novo');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Faça algo');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
    }

    const trigger = () => screen.findByRole('button', { name: 'Ações do agente' });
    async function openMenu() {
      await user.click(await trigger());
      return screen.getAllByRole('group', { name: 'Ações do agente' }).find((el) => el.getAttribute('role') === 'group' && !(el instanceof HTMLFieldSetElement))!;
    }
    const option = (menu: HTMLElement, label: string) => within(menu).getByRole('checkbox', { name: new RegExp(`^${label}`) });

    it('starts a new agent with no group selected and no skills', async () => {
      const { create } = renderForm();
      expect(await trigger()).toHaveTextContent('Nenhuma ação liberada');

      const menu = await openMenu();
      for (const [label] of GROUPS) {
        expect(option(menu, label)).toHaveAttribute('aria-checked', 'false');
      }
      await fillAndSave();

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ actions: [], skills: [] }));
    });

    it.each(GROUPS)('selects and unselects the %s group', async (label, names) => {
      const { create } = renderForm();
      const menu = await openMenu();

      await user.click(option(menu, label));
      expect(option(menu, label)).toHaveAttribute('aria-checked', 'true');
      expect(await trigger()).toHaveTextContent(label);
      await user.click(option(menu, label));
      expect(option(menu, label)).toHaveAttribute('aria-checked', 'false');
      await user.click(option(menu, label));
      await fillAndSave();

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ actions: names }));
    });

    it('summarizes many selected groups with a +N in the trigger label', async () => {
      renderForm(makeAgent({ actions: GROUPS.flatMap(([, names]) => names) }));

      expect(await trigger()).toHaveTextContent('Consulta, Cards, Movimentação +4');
    });

    it('unselecting a group removes only its operations from the saved list', async () => {
      const agent = makeAgent({ actions: ['get_card', 'list_epics', 'create_card', 'update_card'] });
      const { update } = renderForm(agent);

      await user.click(option(await openMenu(), 'Cards'));
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['get_card', 'list_epics'] }));
    });

    it('shows a partial group as mixed with X/Y and a click changes nothing until the member confirms', async () => {
      const agent = makeAgent({ actions: ['create_card'] });
      const { update } = renderForm(agent);
      const menu = await openMenu();

      expect(option(menu, 'Cards')).toHaveAttribute('aria-checked', 'mixed');
      expect(option(menu, 'Cards')).toHaveTextContent('1/2');
      expect(option(menu, 'Consulta')).toHaveAttribute('aria-checked', 'false');
      expect(await trigger()).toHaveTextContent('Cards · 1/2');

      await user.click(option(menu, 'Cards'));
      const dialog = await screen.findByRole('dialog', { name: 'Completar o grupo Cards?' });
      expect(within(dialog).getByText('1 ação desligada será religada.')).toBeInTheDocument();
      expect(
        within(dialog)
          .getAllByRole('button')
          .map((button) => button.textContent)
          .filter((text) => ['Cancelar', 'Editar ações', 'Completar grupo'].includes(text ?? '')),
      ).toEqual(['Cancelar', 'Editar ações', 'Completar grupo']);
      expect(await trigger()).toHaveTextContent('Cards · 1/2');

      await user.click(within(dialog).getByRole('button', { name: 'Completar grupo' }));
      expect(screen.queryByRole('dialog', { name: /Completar o grupo/ })).toBeNull();
      expect(await trigger()).toHaveTextContent('Cards');
      expect(await trigger()).not.toHaveTextContent('1/2');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['create_card', 'update_card'] }));
    });

    it('keeps the selection when the partial-group confirmation is cancelled', async () => {
      const agent = makeAgent({ actions: ['create_card'] });
      const { update } = renderForm(agent);
      await user.click(option(await openMenu(), 'Cards'));

      await user.click(within(await screen.findByRole('dialog', { name: /Completar o grupo/ })).getByRole('button', { name: 'Cancelar' }));
      expect(screen.queryByRole('dialog', { name: /Completar o grupo/ })).toBeNull();
      expect(await trigger()).toHaveFocus();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['create_card'] }));
    });

    const editor = () => screen.findByRole('dialog', { name: 'Editar ações · Cards' });
    const inEditor = async () => within(await editor());

    it('opens the editor from the confirmation with Editar ações, without changing the selection', async () => {
      renderForm(makeAgent({ actions: ['create_card'] }));
      await user.click(option(await openMenu(), 'Cards'));

      await user.click(within(await screen.findByRole('dialog', { name: /Completar o grupo/ })).getByRole('button', { name: 'Editar ações' }));

      expect(screen.queryByRole('dialog', { name: /Completar o grupo/ })).toBeNull();
      expect(await editor()).toBeInTheDocument();
      expect((await inEditor()).getByText('1/2 ligadas')).toBeInTheDocument();
      expect(await trigger()).toHaveTextContent('Cards · 1/2');
    });

    it('edits one action from the menu, confirms and saves the exact selection', async () => {
      const agent = makeAgent({ actions: ['get_card', 'create_card'] });
      const { update } = renderForm(agent);

      await user.click(within(await openMenu()).getAllByRole('button', { name: 'Editar ações' })[1]!);
      const dialog = await inEditor();
      await user.click(dialog.getByRole('checkbox', { name: /update_card/ }));
      await user.click(dialog.getByRole('checkbox', { name: /create_card/ }));
      await user.click(dialog.getByRole('button', { name: 'Confirmar' }));
      expect(screen.queryByRole('dialog', { name: 'Editar ações · Cards' })).toBeNull();
      expect(await trigger()).toHaveTextContent('Cards · 1/2');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith(
        'p1',
        agent.id,
        expect.objectContaining({ actions: ['get_card', 'update_card'], declined_actions: ['create_card'] }),
      );
    });

    it('opens and saves a partial group without changes, keeping the selection and not dirtying the form', async () => {
      const agent = makeAgent({ actions: ['create_card'] });
      const { onClose } = renderForm(agent);
      await user.click(within(await openMenu()).getAllByRole('button', { name: 'Editar ações' })[1]!);

      await user.click((await inEditor()).getByRole('button', { name: 'Confirmar' }));
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));

      expect(screen.queryByRole('dialog', { name: 'Descartar alterações?' })).toBeNull();
      expect(onClose).toHaveBeenCalled();
    });

    it('discards only the draft on Escape and keeps the agent form open and clean', async () => {
      const { onClose } = renderForm(makeAgent({ actions: ['create_card'] }));
      await user.click(within(await openMenu()).getAllByRole('button', { name: 'Editar ações' })[1]!);
      await user.click((await inEditor()).getByRole('checkbox', { name: /update_card/ }));

      await user.keyboard('{Escape}');

      expect(screen.queryByRole('dialog', { name: 'Editar ações · Cards' })).toBeNull();
      expect(screen.getByLabelText('Nome')).toBeInTheDocument();
      expect(onClose).not.toHaveBeenCalled();
      expect(await trigger()).toHaveTextContent('Cards · 1/2');
      expect(await trigger()).toHaveFocus();
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));
      expect(onClose).toHaveBeenCalled();
    });

    it('returns focus to the menu trigger after editing from the partial-group confirmation', async () => {
      renderForm(makeAgent({ actions: ['create_card'] }));
      await user.click(option(await openMenu(), 'Cards'));
      await user.click(within(await screen.findByRole('dialog', { name: /Completar o grupo/ })).getByRole('button', { name: 'Editar ações' }));

      await user.click((await inEditor()).getByRole('button', { name: 'Cancelar' }));

      expect(await trigger()).toHaveFocus();
    });

    it('keeps a new operation out of declined_actions and with the mark until it is reviewed', async () => {
      const agent = makeAgent({ actions: ['create_card'] });
      const { update } = renderForm(agent);
      expect(within(option(await openMenu(), 'Cards')).getByText('Nova · desligada')).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['create_card'], declined_actions: [] }));
    });

    it('drops the mark and records the action as declined once the member reviews it', async () => {
      const agent = makeAgent({ actions: ['create_card'] });
      const { update } = renderForm(agent);
      await user.click(within(await openMenu()).getAllByRole('button', { name: 'Editar ações' })[1]!);
      const dialog = await inEditor();
      await user.click(dialog.getByRole('checkbox', { name: /update_card/ }));
      await user.click(dialog.getByRole('checkbox', { name: /update_card/ }));
      await user.click(dialog.getByRole('button', { name: 'Confirmar' }));

      expect(within(option(await openMenu(), 'Cards')).queryByText('Nova · desligada')).toBeNull();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith(
        'p1',
        agent.id,
        expect.objectContaining({ actions: ['create_card'], declined_actions: ['update_card'] }),
      );
    });

    it('shows no mark for a legacy agent that holds none of a group, even after opening its editor', async () => {
      renderForm(makeAgent({ actions: ['get_card', 'list_epics'] }));
      const menu = await openMenu();

      expect(within(menu).queryByText('Nova · desligada')).toBeNull();
      await user.click(within(menu).getAllByRole('button', { name: 'Editar ações' })[1]!);
      expect(within(await editor()).queryByText('Nova · desligada')).toBeNull();
    });

    it('duplicates an agent keeping both its actions and its declined actions', async () => {
      const { create } = renderForm(makeAgent({ actions: ['create_card', 'get_card'], declined_actions: ['update_card'] }), true);
      await trigger();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith(
        'p1',
        expect.objectContaining({ actions: ['create_card', 'get_card'], declined_actions: ['update_card'] }),
      );
    });

    it('shows 0/Y, X/Y and Y/Y per group in the open menu, in the catalog order when completing', async () => {
      renderForm(makeAgent({ actions: ['get_card', 'list_epics', 'create_card'] }));
      const menu = await openMenu();

      expect(option(menu, 'Consulta')).toHaveTextContent('2/2');
      expect(option(menu, 'Cards')).toHaveTextContent('1/2');
      expect(option(menu, 'Notas')).toHaveTextContent('0/1');
      expect(within(menu).getAllByRole('button', { name: 'Editar ações' })).toHaveLength(GROUPS.length);
    });

    it('turns a whole group off and an off group on in canonical order', async () => {
      const agent = makeAgent({ actions: ['create_note', 'get_card', 'list_epics'] });
      const { update } = renderForm(agent);
      const menu = await openMenu();

      await user.click(option(menu, 'Consulta'));
      await user.click(option(menu, 'Cards'));
      expect(screen.queryByRole('dialog', { name: /Completar o grupo/ })).toBeNull();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith(
        'p1',
        agent.id,
        expect.objectContaining({ actions: ['create_card', 'update_card', 'create_note'] }),
      );
    });

    it('flags an active conflict with the live manifest only in the open menu, never on the closed trigger', async () => {
      const manifest = defaultManifest();
      renderForm(makeAgent({ actions: ['get_card', 'list_epics'], context_manifest: { ...manifest, read: { ...manifest.read, card: false } } }));

      expect(await trigger()).not.toHaveTextContent(/conflito/i);
      const menu = await openMenu();
      expect(option(menu, 'Consulta')).toHaveTextContent(/Conflito: get_card lê o card/);
      expect(option(menu, 'Cards')).not.toHaveTextContent(/conflito/i);
      expect(await trigger()).not.toHaveTextContent(/conflito/i);
    });

    it('does not flag a conflict for an operation that is off', async () => {
      const manifest = defaultManifest();
      renderForm(makeAgent({ actions: ['list_epics'], context_manifest: { ...manifest, read: { ...manifest.read, card: false } } }));

      expect(option(await openMenu(), 'Consulta')).not.toHaveTextContent(/conflito/i);
    });

    it('does not treat a declined operation as new', async () => {
      renderForm(makeAgent({ actions: ['create_card'], declined_actions: ['update_card'] }));
      const menu = await openMenu();

      expect(within(option(menu, 'Cards')).queryByText('Nova · desligada')).toBeNull();
    });

    it('marks a new operation of a partial group as new and off, and nowhere else', async () => {
      renderForm(makeAgent({ actions: ['create_card', 'get_card', 'list_epics'] }));
      const menu = await openMenu();

      expect(within(option(menu, 'Cards')).getByText('Nova · desligada')).toBeInTheDocument();
      expect(within(option(menu, 'Consulta')).queryByText(/Nova/)).toBeNull();
      expect(within(option(menu, 'Notas')).queryByText(/Nova/)).toBeNull();
    });

    it('keeps the always-blocked operations in a closed accordion, with their reason', async () => {
      renderForm();

      const summary = await screen.findByText('Sempre bloqueadas (2)');
      expect(summary.closest('details')).not.toHaveAttribute('open');
      await user.click(summary);
      expect(summary.closest('details')).toHaveAttribute('open');
      const list = screen.getByRole('list', { name: 'Ações sempre bloqueadas' });
      expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
        'delete_idea_file — Irreversível',
        'approve_epic — Aprovação ou fechamento que depende de pessoa',
      ]);
      expect(screen.queryByRole('checkbox', { name: /delete_idea_file/ })).toBeNull();
    });

    it('warns about saved operations outside the catalog and keeps them in the payload', async () => {
      const agent = makeAgent({ actions: ['get_card', 'removed_tool'] });
      const { update } = renderForm(agent);

      expect(await screen.findByText(/não estão mais no catálogo: removed_tool/)).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['get_card', 'removed_tool'] }));
    });

    it('shows an error when the catalog fails and still saves the stored operations', async () => {
      vi.spyOn(api, 'getAgentActions').mockRejectedValue(new Error('offline'));
      const agent = makeAgent({ actions: ['get_card'] });
      const { update } = renderForm(agent);

      expect(await screen.findByText(/Não foi possível carregar as ações disponíveis/)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Ações do agente' })).toBeNull();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', agent.id, expect.objectContaining({ actions: ['get_card'] }));
    });

    it('keeps actions and declined_actions in the payload when the catalog fails', async () => {
      vi.spyOn(api, 'getAgentActions').mockRejectedValue(new Error('offline'));
      const agent = makeAgent({ actions: ['get_card', 'create_card'], declined_actions: ['update_card'] });
      const { update } = renderForm(agent);

      await screen.findByText(/Não foi possível carregar as ações disponíveis/);
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith(
        'p1',
        agent.id,
        expect.objectContaining({ actions: ['get_card', 'create_card'], declined_actions: ['update_card'] }),
      );
    });

    describe('aviso de alcance ao remover (epic 94ba4cc2, D10)', () => {
      const inUse = [makeAgentUsage()];
      const withDetail = (usages: ReturnType<typeof makeAgentUsage>[]) =>
        vi.spyOn(api, 'getAgent').mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id }), usages }));
      const removeConsulta = async () => {
        const menu = await openMenu();
        await user.click(option(menu, 'Consulta'));
        await user.keyboard('{Escape}');
      };
      const saveButton = () => screen.getByRole('button', { name: /salvar agente/i });

      it('informs the reach for an agent in use, without blocking save', async () => {
        withDetail(inUse);
        const { update } = renderForm(makeAgent({ actions: ['get_card', 'list_epics', 'move_card'] }));
        await waitFor(() => expect(api.getAgent).toHaveBeenCalled());
        await removeConsulta();

        expect(await screen.findByText(REMOVAL_IN_USE_NOTICE)).toBeInTheDocument();
        expect(screen.getByText(REMOVAL_IN_USE_NOTICE).closest('[role="status"]')).not.toBeNull();
        expect(saveButton()).toBeEnabled();
        await user.click(saveButton());
        expect(update).toHaveBeenCalledWith('p1', expect.anything(), expect.objectContaining({ actions: ['move_card'] }));
      });

      it('informs the global reach even when the detail fails', async () => {
        vi.spyOn(api, 'getAgent').mockRejectedValue(new Error('offline'));
        renderForm(makeAgent({ is_global: true, actions: ['get_card', 'list_epics'] }));
        await removeConsulta();

        expect(await screen.findByText(REMOVAL_GLOBAL_NOTICE)).toBeInTheDocument();
        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
        expect(saveButton()).toBeEnabled();
      });

      it('shows nothing for a local agent that is not in use', async () => {
        withDetail([]);
        renderForm(makeAgent({ actions: ['get_card', 'list_epics'] }));
        await waitFor(() => expect(api.getAgent).toHaveBeenCalled());
        await removeConsulta();

        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
        expect(screen.queryByText(REMOVAL_GLOBAL_NOTICE)).toBeNull();
      });

      it('shows nothing when only adding, or when the removed group is switched back on', async () => {
        withDetail(inUse);
        renderForm(makeAgent({ actions: ['get_card', 'list_epics'] }));
        await waitFor(() => expect(api.getAgent).toHaveBeenCalled());
        let menu = await openMenu();
        await user.click(option(menu, 'Movimentação'));
        await user.keyboard('{Escape}');
        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();

        menu = await openMenu();
        await user.click(option(menu, 'Consulta'));
        await user.click(option(menu, 'Consulta'));
        await user.keyboard('{Escape}');
        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
      });

      it('shows nothing when creating or duplicating', async () => {
        withDetail(inUse);
        renderForm(null);
        let menu = await openMenu();
        await user.click(option(menu, 'Consulta'));
        await user.click(option(menu, 'Consulta'));
        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
        expect(screen.queryByText(REMOVAL_GLOBAL_NOTICE)).toBeNull();
      });

      it('shows nothing when duplicating a local agent that is in use', async () => {
        withDetail(inUse);
        renderForm(makeAgent({ actions: ['get_card', 'list_epics'] }), true);
        const menu = await openMenu();
        await user.click(option(menu, 'Consulta'));
        await user.keyboard('{Escape}');

        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
        expect(screen.queryByText(REMOVAL_GLOBAL_NOTICE)).toBeNull();
      });

      it('shows nothing when a global agent is duplicated and loses actions', async () => {
        renderForm(makeAgent({ is_global: true, actions: ['get_card', 'list_epics'] }), true);
        const menu = await openMenu();
        await user.click(option(menu, 'Consulta'));

        expect(screen.queryByText(REMOVAL_GLOBAL_NOTICE)).toBeNull();
        expect(screen.queryByText(REMOVAL_IN_USE_NOTICE)).toBeNull();
      });
    });
  });

  describe('seletor de modelos (FR-011)', () => {
    it('excludes litellm platform-only models, lists cli harnesses (claude and agy) with harness suffix, and saves agy without online runners', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([
        makeModel({ id: 'sonnet', title: 'Claude Sonnet', identifier: 'claude-sonnet-5', harness: 'claude' }),
        makeModel({ id: 'neon', title: 'Gemini 4 Neon', identifier: 'gemini-4-neon', harness: 'agy' }),
        makeModel({
          id: 'gpt-mini',
          title: 'GPT-4o Mini',
          identifier: 'gpt-4o-mini',
          harness: 'litellm',
          provider_profile_id: 'pp1',
        }),
        makeModel({
          id: 'gemini-flash',
          title: 'Gemini Flash',
          identifier: 'gemini-2.5-flash',
          harness: 'litellm',
          provider_profile_id: 'pp2',
        }),
        makeModel({ id: 'opus', title: 'Claude Opus', identifier: 'claude-opus-4', harness: 'claude' }),
      ]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={onClose} />, { route: '/' });

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Claude Sonnet · claude' });
      const select = screen.getByLabelText('Modelo') as HTMLSelectElement;
      expect(Array.from(select.options).map((o) => o.text)).toEqual([
        'modelo padrão',
        'Claude Sonnet · claude',
        'Gemini 4 Neon · agy',
        'Claude Opus · claude',
      ]);
      expect(screen.queryByRole('option', { name: /GPT-4o Mini/ })).not.toBeInTheDocument();
      expect(screen.queryByRole('option', { name: /Gemini Flash/ })).not.toBeInTheDocument();

      await user.type(screen.getByLabelText('Nome'), 'Coder Agy');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Implemente o card');
      await user.selectOptions(select, 'neon');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ name: 'Coder Agy', model_id: 'neon' }));
      expect(onClose).toHaveBeenCalled();
    });
  });

  describe('seletor de esforço (D12)', () => {
    const opus = makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high', 'max'] });
    const restricted = makeModel({ id: 'restricted', title: 'Restrito', available_efforts: ['low', 'max'] });
    const noLevels = makeModel({ id: 'plain', title: 'Sem níveis', available_efforts: [] });

    async function renderNew() {
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });
    }

    async function fillRequiredFields() {
      await user.type(screen.getByLabelText('Nome'), 'Analista');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Analise o card');
    }

    it('lists the default option plus the levels of the chosen model and sends the effort', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, noLevels]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      await renderNew();

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Opus Principal · claude' });
      expect(screen.queryByLabelText('Esforço')).not.toBeInTheDocument();
      await user.selectOptions(screen.getByLabelText('Modelo'), 'opus');

      const effort = screen.getByLabelText('Esforço');
      expect(Array.from((effort as HTMLSelectElement).options).map((o) => o.text)).toEqual([
        'Nenhum (padrão da CLI)',
        'low',
        'high',
        'max',
      ]);
      await user.selectOptions(effort, 'high');
      await fillRequiredFields();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'opus', effort: 'high' });
    });

    it('hides the field without a model and for a model that offers no level, saving without effort', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, noLevels]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      await renderNew();

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Sem níveis · claude' });
      expect(screen.queryByLabelText('Esforço')).not.toBeInTheDocument();
      await user.selectOptions(screen.getByLabelText('Modelo'), 'plain');
      expect(screen.queryByLabelText('Esforço')).not.toBeInTheDocument();
      await fillRequiredFields();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'plain', effort: null });
    });

    it('clears an effort the new model does not offer and keeps one it does', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, restricted]);
      await renderNew();

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Restrito · claude' });
      const model = screen.getByLabelText('Modelo');
      await user.selectOptions(model, 'opus');
      await user.selectOptions(screen.getByLabelText('Esforço'), 'high');

      await user.selectOptions(model, 'restricted');
      expect(screen.getByLabelText('Esforço')).toHaveValue('');

      await user.selectOptions(screen.getByLabelText('Esforço'), 'max');
      await user.selectOptions(model, 'opus');
      expect(screen.getByLabelText('Esforço')).toHaveValue('max');
    });

    it('keeps a saved effort as an orphan option when the catalog fails', async () => {
      const list = vi.spyOn(api, 'listModels').mockRejectedValue(new Error('offline'));
      const agent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: [] }),
        effort: 'high',
      });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />, { route: '/' });

      await vi.waitFor(() => expect(list).toHaveBeenCalled());
      const effort = screen.getByLabelText('Esforço');
      expect(effort).toHaveValue('high');
      expect(Array.from((effort as HTMLSelectElement).options).map((o) => o.text)).toEqual([
        'Nenhum (padrão da CLI)',
        'high',
      ]);
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ effort: 'high' });
    });

    it('applies the same cleanup when the copy switches models', async () => {
      const agent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'high',
      });
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, restricted]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} duplicate onClose={vi.fn()} />, { route: '/' });

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Restrito · claude' });
      expect(screen.getByLabelText('Esforço')).toHaveValue('high');
      await user.selectOptions(screen.getByLabelText('Modelo'), 'restricted');
      expect(screen.getByLabelText('Esforço')).toHaveValue('');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'restricted', effort: null });
    });
  });

  describe('preview em markdown do prompt', () => {
    it('starts on the Prompt tab and renders Markdown when switching to Preview', async () => {
      const agent = makeAgent({
        name: 'Revisor',
        prompt: '# Instruções\n\nRevise **todos** os arquivos:\n\n- Segurança\n- Testes',
      });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />, { route: '/' });

      const promptTab = screen.getByRole('tab', { name: 'Prompt' });
      const previewTab = screen.getByRole('tab', { name: 'Preview' });
      expect(promptTab).toHaveAttribute('aria-selected', 'true');
      expect(previewTab).toHaveAttribute('aria-selected', 'false');
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toBeInTheDocument();
      expect(screen.queryByTestId('agent-prompt-preview')).not.toBeInTheDocument();

      await user.click(previewTab);

      expect(previewTab).toHaveAttribute('aria-selected', 'true');
      expect(promptTab).toHaveAttribute('aria-selected', 'false');
      expect(screen.queryByRole('textbox', { name: 'Prompt' })).not.toBeInTheDocument();
      const preview = screen.getByTestId('agent-prompt-preview');
      expect(preview).toBeInTheDocument();
      expect(screen.getByRole('heading', { level: 1, name: 'Instruções' })).toBeInTheDocument();
      expect(screen.getByText('todos').tagName).toBe('STRONG');
      expect(screen.getByText('Segurança')).toBeInTheDocument();
    });

    it('shows an empty-state message in Preview when the prompt is blank and disables submit', async () => {
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });

      await user.type(screen.getByLabelText('Nome'), 'Novo agente');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), '   ');
      await user.click(screen.getByRole('tab', { name: 'Preview' }));

      expect(screen.getByTestId('agent-prompt-preview')).toHaveTextContent('Nenhum prompt informado.');
      expect(screen.queryByTestId('markdown')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: /salvar agente/i })).toBeDisabled();
    });

    it('preserves the edited prompt when switching between Prompt and Preview and saves from Preview', async () => {
      const agent = makeAgent({ id: 'a1', name: 'Coder', prompt: 'Prompt inicial' });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...agent, usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={onClose} />, { route: '/' });

      const textarea = screen.getByRole('textbox', { name: 'Prompt' });
      await user.clear(textarea);
      await user.type(textarea, '## Novo prompt');

      await user.click(screen.getByRole('tab', { name: 'Preview' }));
      expect(screen.getByRole('heading', { level: 2, name: 'Novo prompt' })).toBeInTheDocument();

      await user.click(screen.getByRole('tab', { name: 'Prompt' }));
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('## Novo prompt');

      await user.click(screen.getByRole('tab', { name: 'Preview' }));
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', 'a1', expect.objectContaining({ prompt: '## Novo prompt' }));
      expect(onClose).toHaveBeenCalled();
    });
  });

  describe('agente global e promoção', () => {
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

    it('defaults Agente global to unchecked on creation and sends is_global: false', async () => {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={onClose} />, { route: '/' });

      const toggle = screen.getByLabelText('Agente global');
      expect(toggle).not.toBeChecked();
      expect(toggle).toBeEnabled();

      await user.type(screen.getByLabelText('Nome'), 'Revisor');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Revise o código');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ name: 'Revisor', is_global: false }));
      expect(onClose).toHaveBeenCalled();
    });

    it('allows marking Agente global on creation without showing the promotion warning', async () => {
      const create = vi
        .spyOn(api, 'createAgent')
        .mockResolvedValue({ ...makeAgent({ is_global: true, project_id: null }), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={onClose} />, { route: '/' });

      await user.type(screen.getByLabelText('Nome'), 'Revisor Global');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Revise o código');
      await user.click(screen.getByLabelText('Agente global'));

      expect(screen.getByLabelText('Agente global')).toBeChecked();
      expect(screen.queryByText(/promoção para agente global é irreversível/i)).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ name: 'Revisor Global', is_global: true }));
      expect(onClose).toHaveBeenCalled();
    });

    it('shows the irreversibility warning when promoting a local agent and sends is_global: true on PATCH', async () => {
      const localAgent = makeAgent({ id: 'a-local', name: 'Local', is_global: false });
      const update = vi
        .spyOn(api, 'updateAgent')
        .mockResolvedValue({ ...localAgent, is_global: true, project_id: null, usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={localAgent} onClose={onClose} />, { route: '/' });

      const toggle = screen.getByLabelText('Agente global');
      expect(toggle).not.toBeChecked();
      expect(toggle).toBeEnabled();
      expect(screen.queryByText(/promoção para agente global é irreversível/i)).not.toBeInTheDocument();

      await user.click(toggle);

      expect(toggle).toBeChecked();
      expect(screen.getByText(/promoção para agente global é irreversível/i)).toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledWith('p1', 'a-local', expect.objectContaining({ is_global: true }));
      expect(onClose).toHaveBeenCalled();
    });

    it('keeps Agente global disabled when editing a global agent and omits is_global from PATCH', async () => {
      const globalAgent = makeAgent({ id: 'a-global', project_id: null, is_global: true, name: 'Global' });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...globalAgent, usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={globalAgent} onClose={onClose} />, { route: '/' });

      const toggle = screen.getByLabelText('Agente global');
      expect(toggle).toBeChecked();
      expect(toggle).toBeDisabled();
      expect(screen.queryByText(/promoção para agente global é irreversível/i)).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).toHaveBeenCalledTimes(1);
      const patch = update.mock.calls[0]![2];
      expect(patch).not.toHaveProperty('is_global');
      expect(onClose).toHaveBeenCalled();
    });

    it('keeps Agente global checked when duplicating a global agent and preserves other fields', async () => {
      const model = makeModel({ id: 'opus', title: 'Opus Principal' });
      const globalAgent = makeAgent({
        id: 'a-global',
        project_id: null,
        is_global: true,
        name: 'Arquiteto',
        description: 'Define arquitetura',
        model,
        prompt: 'Desenhe a solução',
        skills: ['arch', 'docs'],
        actions: ['get_card'],
        can_write: false,
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={globalAgent} duplicate onClose={onClose} />, { route: '/' });

      const toggle = screen.getByLabelText('Agente global');
      expect(toggle).toBeChecked();
      expect(screen.getByLabelText('Nome')).toHaveValue('Arquiteto - duplicado');
      expect(screen.getByLabelText('Descrição')).toHaveValue('Define arquitetura');
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('Desenhe a solução');
      expect(screen.getByLabelText(/skills/i)).toHaveValue('arch, docs');

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith(
        'p1',
        expect.objectContaining({
          name: 'Arquiteto - duplicado',
          description: 'Define arquitetura',
          model_id: 'opus',
          prompt: 'Desenhe a solução',
          skills: ['arch', 'docs'],
          actions: ['get_card'],
          is_global: true,
        }),
      );
      expect(onClose).toHaveBeenCalled();
    });

    it('keeps the form open and displays the API error on name conflict during promotion', async () => {
      const localAgent = makeAgent({ id: 'a-local', name: 'Reviewer', is_global: false });
      vi.spyOn(api, 'updateAgent').mockRejectedValue(
        apiError(409, { detail: 'Já existe um agente global com o nome "Reviewer".', code: 'conflict' }),
      );
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={localAgent} onClose={onClose} />, { route: '/' });

      await user.click(screen.getByLabelText('Agente global'));
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(
        'Já existe um agente global com o nome "Reviewer".',
      );
      expect(screen.getByRole('dialog')).toBeInTheDocument();
      expect(onClose).not.toHaveBeenCalled();
    });
  });

  describe('modelo de fallback (epic f80aaa16, D7)', () => {
    const opus = makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] });
    const neon = makeModel({
      id: 'neon',
      title: 'Gemini 4 Neon',
      identifier: 'gemini-4-neon',
      harness: 'agy',
      available_efforts: ['low', 'high', 'max'],
    });
    const plain = makeModel({ id: 'plain', title: 'Sem níveis', available_efforts: [] });
    const litellm = makeModel({
      id: 'gpt-mini',
      title: 'GPT-4o Mini',
      identifier: 'gpt-4o-mini',
      harness: 'litellm',
      provider_profile_id: 'pp1',
    });
    const withFallback = (overrides: Parameters<typeof makeAgent>[0] = {}) =>
      makeAgent({ id: 'a', name: 'Dev', model: opus, fallback_model: neon, fallback_effort: 'max', ...overrides });

    function mockSaves() {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      return { create, update };
    }

    const fallbackSelect = () => screen.getByLabelText('Modelo de fallback') as HTMLSelectElement;

    it('lists only CLI harness models, including another harness, and disables the explicit main model', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, neon, litellm]);
      const { create } = mockSaves();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });

      await within(fallbackSelect()).findByRole('option', { name: 'Gemini 4 Neon · agy' });
      expect(Array.from(fallbackSelect().options).map((o) => o.text)).toEqual([
        'Nenhum',
        'Opus Principal · claude',
        'Gemini 4 Neon · agy',
      ]);
      expect(within(fallbackSelect()).getByRole('option', { name: 'Opus Principal · claude' })).toBeEnabled();

      await user.selectOptions(screen.getByLabelText('Modelo'), 'opus');
      expect(within(fallbackSelect()).getByRole('option', { name: 'Opus Principal · claude' })).toBeDisabled();

      await user.type(screen.getByLabelText('Nome'), 'Dev');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Implemente');
      await user.selectOptions(fallbackSelect(), 'neon');
      await user.selectOptions(screen.getByLabelText('Esforço do fallback'), 'max');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ model_id: 'opus', fallback_model_id: 'neon', fallback_effort: 'max' });
    });

    it('lists Codex models as primary and fallback with the tool tag and saves without any runner online', async () => {
      const codex = makeModel({
        id: 'codex1',
        title: 'GPT-5 Codex',
        identifier: 'gpt-5-codex',
        harness: 'codex',
        available_efforts: ['none', 'minimal', 'high'],
      });
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, codex, litellm]);
      const { create } = mockSaves();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });

      const primary = screen.getByLabelText('Modelo') as HTMLSelectElement;
      await within(primary).findByRole('option', { name: 'GPT-5 Codex · codex' });
      expect(Array.from(primary.options).map((o) => o.text)).toEqual([
        modelLabel(null),
        'Opus Principal · claude',
        'GPT-5 Codex · codex',
      ]);
      expect(within(fallbackSelect()).getByRole('option', { name: 'GPT-5 Codex · codex' })).toBeEnabled();

      await user.selectOptions(primary, 'codex1');
      const effort = screen.getByLabelText('Esforço') as HTMLSelectElement;
      expect(Array.from(effort.options).map((o) => o.text)).toEqual([
        'Nenhum (padrão da CLI)',
        'none (sem raciocínio)',
        'minimal',
        'high',
      ]);
      await user.selectOptions(effort, 'none');
      await user.selectOptions(fallbackSelect(), 'opus');
      await user.selectOptions(screen.getByLabelText('Esforço do fallback'), 'high');
      await user.type(screen.getByLabelText('Nome'), 'Dev');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Implemente');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({
        model_id: 'codex1',
        effort: 'none',
        fallback_model_id: 'opus',
        fallback_effort: 'high',
      });
    });

    it('clears the effort when the agent switches to a model that lacks it', async () => {
      const codex = makeModel({ id: 'codex1', title: 'GPT-5 Codex', harness: 'codex', available_efforts: ['none', 'high'] });
      const mini = makeModel({ id: 'codex2', title: 'Codex Mini', harness: 'codex', available_efforts: ['high'] });
      vi.spyOn(api, 'listModels').mockResolvedValue([codex, mini]);
      const { update } = mockSaves();
      renderWithProviders(
        <AgentForm projectId="p1" agent={makeAgent({ id: 'a', model: codex, effort: 'none' })} onClose={vi.fn()} />,
        { route: '/' },
      );
      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Codex Mini · codex' });
      expect(screen.getByLabelText('Esforço')).toHaveValue('none');
      await user.selectOptions(screen.getByLabelText('Modelo'), 'codex2');
      expect(screen.getByLabelText('Esforço')).toHaveValue('');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![2]).toMatchObject({ model_id: 'codex2', effort: null });
    });

    it('describes fallback scope, provider transfer and non-AI exclusion', () => {
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });

      expect(fallbackSelect()).toHaveAccessibleDescription(
        /atua em cards do Kanban, Discover, refinamento técnico e geração de cards: em caso de falha elegível do modelo principal, o conteúdo da etapa será enviado ao modelo de fallback configurado, que pode pertencer a outro provedor\. Não se aplica a etapas sem inteligência artificial\./i,
      );
    });

    it('shows the fallback effort only for a model that declares efforts and clears an incompatible one', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, neon, plain]);
      const { update } = mockSaves();
      renderWithProviders(<AgentForm projectId="p1" agent={withFallback()} onClose={vi.fn()} />, { route: '/' });

      await within(fallbackSelect()).findByRole('option', { name: 'Opus Principal · claude' });
      expect(screen.getByLabelText('Esforço do fallback')).toHaveValue('max');

      await user.selectOptions(fallbackSelect(), 'plain');
      expect(screen.queryByLabelText('Esforço do fallback')).not.toBeInTheDocument();

      await user.selectOptions(fallbackSelect(), 'neon');
      expect(screen.getByLabelText('Esforço do fallback')).toHaveValue('');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ fallback_model_id: 'neon', fallback_effort: null });
    });

    it('clears the fallback model and effort of a global agent', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, neon]);
      const { update } = mockSaves();
      renderWithProviders(
        <AgentForm projectId="p1" agent={withFallback({ is_global: true, project_id: null })} onClose={vi.fn()} />,
        { route: '/' },
      );

      await within(fallbackSelect()).findByRole('option', { name: 'Opus Principal · claude' });
      await user.selectOptions(fallbackSelect(), '');
      expect(screen.queryByLabelText('Esforço do fallback')).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ fallback_model_id: null, fallback_effort: null });
    });

    it('shows an error and blocks saving when the main model is set to the fallback, without clearing it', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, neon]);
      const { update } = mockSaves();
      renderWithProviders(<AgentForm projectId="p1" agent={withFallback()} onClose={vi.fn()} />, { route: '/' });

      await within(screen.getByLabelText('Modelo')).findByRole('option', { name: 'Gemini 4 Neon · agy' });
      expect(screen.queryByText(/deve ser diferente do modelo principal/i)).not.toBeInTheDocument();

      await user.selectOptions(screen.getByLabelText('Modelo'), 'neon');

      expect(screen.getByText(/o modelo de fallback deve ser diferente do modelo principal/i)).toBeInTheDocument();
      expect(fallbackSelect()).toHaveValue('neon');
      expect(fallbackSelect()).toHaveAttribute('aria-invalid', 'true');
      const save = screen.getByRole('button', { name: /salvar agente/i });
      expect(save).toBeDisabled();
      await user.click(save);
      expect(update).not.toHaveBeenCalled();
    });

    it('hides the fallback and saves it empty once a custom command is filled', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([opus, neon]);
      const { update } = mockSaves();
      renderWithProviders(<AgentForm projectId="p1" agent={withFallback()} onClose={vi.fn()} />, { route: '/' });

      await within(fallbackSelect()).findByRole('option', { name: 'Opus Principal · claude' });
      await user.click(screen.getByRole('button', { name: /avançado/i }));
      await user.type(screen.getByLabelText(/comando/i), 'make test');

      expect(screen.queryByLabelText('Modelo de fallback')).not.toBeInTheDocument();
      expect(screen.queryByLabelText('Esforço do fallback')).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({
        command: 'make test',
        fallback_model_id: null,
        fallback_effort: null,
      });
    });

    it('keeps the saved fallback and its orphan effort when the catalog fails', async () => {
      const models = vi.spyOn(api, 'listModels').mockRejectedValue(new Error('offline'));
      const { update } = mockSaves();
      const stale = { id: 'neon', title: 'Gemini 4 Neon', identifier: 'gemini-4-neon', harness: 'agy' as const };
      renderWithProviders(
        <AgentForm projectId="p1" agent={withFallback({ model: null, fallback_model: stale })} onClose={vi.fn()} />,
        { route: '/' },
      );

      await vi.waitFor(() => expect(models).toHaveBeenCalled());
      expect(fallbackSelect()).toHaveValue('neon');
      expect(screen.getByLabelText('Esforço do fallback')).toHaveValue('max');

      await user.type(screen.getByLabelText('Descrição'), ' atualizado');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ fallback_model_id: 'neon', fallback_effort: 'max' });
    });

    it('copies the fallback on duplicate and keeps its effort only while the model still offers it', async () => {
      const { create } = mockSaves();
      const neonNoMax = { ...neon, available_efforts: ['low' as const, 'high' as const] };
      renderWithProviders(
        <AgentForm projectId="p1" agent={withFallback({ fallback_model: neonNoMax })} duplicate onClose={vi.fn()} />,
        { route: '/' },
      );

      expect(fallbackSelect()).toHaveValue('neon');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ fallback_model_id: 'neon', fallback_effort: null });
    });

    it('copies the fallback effort on duplicate when the model still offers it', async () => {
      const { create } = mockSaves();
      renderWithProviders(
        <AgentForm projectId="p1" agent={withFallback({ fallback_effort: 'high' })} duplicate onClose={vi.fn()} />,
        { route: '/' },
      );

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ fallback_model_id: 'neon', fallback_effort: 'high' });
    });
  });
  describe('avisos de aplicação (D11)', () => {
    const claude = makeModel({ id: 'cl', title: 'Claude', harness: 'claude' });
    const agy = makeModel({ id: 'ag', title: 'Antigravity', harness: 'agy' });

    it('não mostra aviso de harness nem de comando para um agente no Claude', () => {
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ model: claude })} onClose={vi.fn()} />, { route: '/' });

      expect(screen.queryByText(/^Avisos/)).not.toBeInTheDocument();
      expect(screen.queryByText(HARNESS_NOTICE)).not.toBeInTheDocument();
      expect(screen.queryByText(COMMAND_NOTICE)).not.toBeInTheDocument();
    });

    it('avisa do harness quando o modelo principal está fora do Claude', async () => {
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ model: agy })} onClose={vi.fn()} />, { route: '/' });

      const summary = screen.getByText('Avisos (1)');
      expect(summary.closest('details')).not.toHaveAttribute('open');
      await user.click(summary);
      expect(summary.closest('details')).toHaveAttribute('open');
      expect(screen.getByText(HARNESS_NOTICE)).toBeInTheDocument();
    });

    it('avisa do harness quando só o fallback está fora do Claude', () => {
      renderWithProviders(
        <AgentForm
          projectId="p1"
          agent={makeAgent({ model: claude, fallback_model: agy, fallback_model_id: agy.id })}
          onClose={vi.fn()}
        />,
        { route: '/' },
      );

      expect(screen.getByText(HARNESS_NOTICE)).toBeInTheDocument();
    });

    it('com comando personalizado mostra só o aviso de comando', () => {
      renderWithProviders(
        <AgentForm projectId="p1" agent={makeAgent({ model: agy, command: 'make test' })} onClose={vi.fn()} />,
        { route: '/' },
      );

      expect(screen.getByText('Avisos (1)')).toBeInTheDocument();
      expect(screen.getByText(COMMAND_NOTICE)).toBeInTheDocument();
      expect(screen.queryByText(HARNESS_NOTICE)).not.toBeInTheDocument();
    });

    it('mostra o aviso de comando assim que o comando é digitado', async () => {
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });
      expect(screen.queryByText(COMMAND_NOTICE)).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /avançado/i }));
      await user.type(screen.getByLabelText(/comando \(opcional/i), 'make');

      expect(screen.getByText(COMMAND_NOTICE)).toBeInTheDocument();
    });

    it('nomeia a skill inexistente da versão atual', async () => {
      vi.spyOn(api, 'getAgent').mockResolvedValue({ ...makeAgent({ id: 'a', name: 'Dev' }), usages: [], skills_not_found: ['ghost'] });
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ id: 'a', name: 'Dev' })} onClose={vi.fn()} />, { route: '/' });

      expect(await screen.findByText(/A skill "ghost" do agente "Dev" não foi encontrada/)).toBeInTheDocument();
    });

    it('não mostra skill inexistente quando o detalhe não traz nenhuma', async () => {
      const get = vi.spyOn(api, 'getAgent');
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ id: 'a' })} onClose={vi.fn()} />, { route: '/' });

      await waitFor(() => expect(get).toHaveBeenCalled());
      expect(screen.queryByText(/não foi encontrada/)).not.toBeInTheDocument();
    });

    it('não consulta nem mostra skill inexistente ao duplicar', () => {
      const get = vi.spyOn(api, 'getAgent').mockResolvedValue({ ...makeAgent(), usages: [], skills_not_found: ['ghost'] });
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ id: 'a' })} duplicate onClose={vi.fn()} />, { route: '/' });

      expect(get).not.toHaveBeenCalled();
      expect(screen.queryByText(/ghost/)).not.toBeInTheDocument();
      });
    });

  describe('catálogo de ações com erro e cache (epic 94ba4cc2, D11)', () => {
    it('keeps the harness and command notices visible while the catalog fails', async () => {
      vi.spyOn(api, 'getAgentActions').mockRejectedValue(new Error('offline'));
      const agy = makeModel({ id: 'ag', title: 'Antigravity', harness: 'agy' });
      renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ model: agy, command: 'run.sh' })} onClose={vi.fn()} />, { route: '/' });

      await screen.findByText(/Não foi possível carregar as ações disponíveis/);
      await user.click(await screen.findByText(/^Avisos/));
      expect(screen.getByText(COMMAND_NOTICE)).toBeInTheDocument();
    });

    it('invalidates the agent detail and the pipeline after saving', async () => {
      vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const agent = makeAgent({ id: 'a1', actions: ['get_card'] });
      const { client } = renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />, { route: '/' });
      await waitFor(() => expect(api.getAgent).toHaveBeenCalled());
      await waitFor(() => expect(client.getQueryState(queryKeys.agent('p1', 'a1'))?.status).toBe('success'));
      client.setQueryData(queryKeys.pipeline('p1'), { stale: true });

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      // The detail is observed by the open form, so invalidating it refetches; the unobserved pipeline stays marked stale.
      await waitFor(() => expect(api.getAgent).toHaveBeenCalledTimes(2));
      expect(client.getQueryState(queryKeys.pipeline('p1'))?.isInvalidated).toBe(true);
    });
  });

  describe('nota da virada', () => {
    it('shows the summary while the agent is still on the rollout version', () => {
      renderWithProviders(
        <AgentForm projectId="p1" agent={makeAgent({ version: 4, rollout_summary: summary })} onClose={vi.fn()} />,
        { route: '/' },
      );

      const note = screen.getByTestId('rollout-note');
      expect(note).toHaveTextContent('Virada para a v4');
      expect(note).toHaveTextContent('Ações: get_card, move_card.');
      expect(note).toHaveTextContent('Retiradas por serem proibidas: delete_card.');
      expect(note).toHaveTextContent('antes: old-skill');
    });

    it('hides the note once the agent moved past the rollout version, and on duplicates and new agents', () => {
      const edited = makeAgent({ version: 5, rollout_summary: summary });
      const { unmount } = renderWithProviders(<AgentForm projectId="p1" agent={edited} onClose={vi.fn()} />, { route: '/' });
      expect(screen.queryByTestId('rollout-note')).not.toBeInTheDocument();
      unmount();

      const current = makeAgent({ version: 4, rollout_summary: summary });
      const duplicate = renderWithProviders(<AgentForm projectId="p1" agent={current} duplicate onClose={vi.fn()} />, { route: '/' });
      expect(screen.queryByTestId('rollout-note')).not.toBeInTheDocument();
      duplicate.unmount();

      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });
      expect(screen.queryByTestId('rollout-note')).not.toBeInTheDocument();
    });
  });

  describe('tags', () => {
    function catalogTag(overrides: Partial<AgentTag> = {}): AgentTag {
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

    function renderNew() {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });
      return { create };
    }

    async function fillRequired() {
      await user.type(screen.getByLabelText('Nome'), 'Novo');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'faça');
    }

    it('states that tags are organizational and do not restrict execution or the version', () => {
      renderNew();
      expect(screen.getByText(/puramente organizacionais/)).toHaveTextContent(
        /não restringem a execução .* nem alteram a versão/,
      );
    });

    it('suggests catalog tags while typing and links the picked one only on save', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue([
        catalogTag({ id: 't1', name: 'Revisão' }),
        catalogTag({ id: 't2', name: 'Backend', color: 'teal' }),
      ]);
      const { create } = renderNew();
      await fillRequired();

      const combobox = screen.getByRole('combobox', { name: 'Tags' });
      await user.type(combobox, 'back');
      const options = within(await screen.findByRole('listbox', { name: 'Sugestões de tags' })).getAllByRole('option');
      // The match comes first; a partial name is not equivalent to it, so creating stays offered.
      expect(options.map((option) => option.textContent?.trim())).toEqual(['Backend', 'Criar tag «back»']);

      await user.keyboard('{Enter}');
      expect(within(screen.getByRole('list', { name: 'Tags selecionadas' })).getByText('Backend')).toBeInTheDocument();
      expect(create).not.toHaveBeenCalled();

      await user.click(screen.getByRole('button', { name: 'Salvar agente' }));
      await waitFor(() => expect(create).toHaveBeenCalled());
      expect(create.mock.calls[0]?.[1]?.tag_ids).toEqual(['t2']);
    });

    it('removes a tag from the draft and saves the empty set', async () => {
      const agent = makeAgent({ id: 'a', tags: [{ id: 't1', name: 'Revisão', color: 'violet' }] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...agent, usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />, { route: '/' });

      await user.click(screen.getByRole('button', { name: 'Remover tag Revisão' }));
      expect(screen.queryByRole('list', { name: 'Tags selecionadas' })).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: 'Salvar agente' }));
      await waitFor(() => expect(update).toHaveBeenCalled());
      expect(update.mock.calls[0]?.[2]?.tag_ids).toEqual([]);
    });

    it('creates a tag at once in the catalog (automatic color) and links it only on save', async () => {
      const createTag = vi.spyOn(api, 'createAgentTag').mockResolvedValue(catalogTag({ id: 'new', name: 'Infra', color: 'lime' }));
      const { create } = renderNew();
      await fillRequired();

      await user.type(screen.getByRole('combobox', { name: 'Tags' }), 'Infra');
      await user.click(await screen.findByRole('option', { name: /Criar tag «Infra»/ }));

      await waitFor(() => expect(createTag).toHaveBeenCalledWith({ name: 'Infra' }));
      expect(await screen.findByRole('button', { name: 'Remover tag Infra' })).toBeInTheDocument();
      expect(create).not.toHaveBeenCalled();

      await user.click(screen.getByRole('button', { name: 'Salvar agente' }));
      await waitFor(() => expect(create).toHaveBeenCalled());
      expect(create.mock.calls[0]?.[1]?.tag_ids).toEqual(['new']);
    });

    it('offers the existing tag instead of creating a duplicate for an equivalent name', async () => {
      vi.spyOn(api, 'listAgentTags').mockResolvedValue([catalogTag({ id: 't1', name: 'Revisão' })]);
      const createTag = vi.spyOn(api, 'createAgentTag');
      renderNew();

      await user.type(screen.getByRole('combobox', { name: 'Tags' }), '  REVISAO ');
      const options = within(await screen.findByRole('listbox', { name: 'Sugestões de tags' })).getAllByRole('option');
      expect(options.map((option) => option.textContent?.trim())).toEqual(['Revisão']);
      expect(screen.queryByRole('option', { name: /Criar tag/ })).not.toBeInTheDocument();

      await user.keyboard('{Enter}');
      expect(screen.getByRole('button', { name: 'Remover tag Revisão' })).toBeInTheDocument();
      expect(createTag).not.toHaveBeenCalled();
    });

    it('on a 409 tag_name_conflict reloads the catalog and links the existing tag', async () => {
      const list = vi.spyOn(api, 'listAgentTags').mockResolvedValueOnce([]);
      vi.spyOn(api, 'createAgentTag').mockRejectedValue(
        apiError(409, { detail: 'Another tag already has this name', code: 'tag_name_conflict' }),
      );
      const { create } = renderNew();
      await fillRequired();
      await waitFor(() => expect(list).toHaveBeenCalledTimes(1));
      list.mockResolvedValue([catalogTag({ id: 'race', name: 'Infra', color: 'pink' })]);

      await user.type(screen.getByRole('combobox', { name: 'Tags' }), 'infra');
      await user.click(await screen.findByRole('option', { name: /Criar tag «infra»/ }));

      expect(await screen.findByRole('button', { name: 'Remover tag Infra' })).toBeInTheDocument();
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: 'Salvar agente' }));
      await waitFor(() => expect(create).toHaveBeenCalled());
      expect(create.mock.calls[0]?.[1]?.tag_ids).toEqual(['race']);
    });

    it('does not submit the form when Enter is pressed in the tag field', async () => {
      const { create } = renderNew();
      await fillRequired();
      await user.type(screen.getByRole('combobox', { name: 'Tags' }), 'nada{Enter}');
      expect(create).not.toHaveBeenCalled();
    });

    it('prefills the copy with the tags of the original', async () => {
      const agent = makeAgent({ id: 'a', tags: [{ id: 't1', name: 'Revisão', color: 'violet' }] });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} duplicate onClose={vi.fn()} />, { route: '/' });

      expect(screen.getByRole('button', { name: 'Remover tag Revisão' })).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Salvar agente' }));
      await waitFor(() => expect(create).toHaveBeenCalled());
      expect(create.mock.calls[0]?.[1]?.tag_ids).toEqual(['t1']);
    });
  });
});

describe('AgentForm: manifesto de contexto', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    vi.spyOn(api, 'getAgentActions').mockResolvedValue(makeAgentActionsCatalog());
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    vi.spyOn(api, 'getAgent').mockImplementation(async (_projectId, id) => ({ ...makeAgent({ id }), usages: [] }));
  });

  it('creates a new agent with the default manifest: reads card, epic and every default field, delivers nothing', async () => {
    const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={vi.fn()} />, { route: '/' });
    expect(screen.getByRole('checkbox', { name: 'Card' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Épico' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Escopo' })).not.toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Entregar resumo' })).not.toBeChecked();
    await user.type(screen.getByLabelText('Nome'), 'Dev');
    await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'Do it');
    await user.click(screen.getByRole('button', { name: /Salvar agente/ }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    const body = create.mock.calls[0]?.[1];
    expect(body?.context_manifest?.read).toMatchObject({
      card: true,
      epic: true,
      scope: false,
      default_fields: ['summary', 'decisions', 'pending', 'risks', 'refs'],
    });
    expect(body?.context_manifest?.produce).toBeNull();
  });

  it('does not send the manifest when an existing agent is saved without touching that section', async () => {
    const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentForm projectId="p1" agent={makeAgent({ context_manifest: null })} onClose={vi.fn()} />, { route: '/' });
    await user.type(screen.getByLabelText('Descrição'), 'x');
    await user.click(screen.getByRole('button', { name: /Salvar agente/ }));
    await waitFor(() => expect(update).toHaveBeenCalled());
    expect(update.mock.calls[0]?.[2]).not.toHaveProperty('context_manifest');
  });

  it('sends the edited manifest and counts extras against the contract limits', async () => {
    const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentForm projectId="p1" agent={makeAgent()} onClose={vi.fn()} />, { route: '/' });
    expect(screen.getByText('0/8 extras · 0/24000 caracteres')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Adicionar extra' }));
    expect(screen.getByText('1/8 extras · 2000/24000 caracteres')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Chave do extra 1'), 'Bad');
    expect(screen.getByRole('alert')).toHaveTextContent('A chave "Bad" é inválida');
    expect(screen.getByRole('button', { name: /Salvar agente/ })).toBeDisabled();
    await user.clear(screen.getByLabelText('Chave do extra 1'));
    await user.type(screen.getByLabelText('Chave do extra 1'), 'plano');
    await user.click(screen.getByRole('button', { name: /Salvar agente/ }));
    await waitFor(() => expect(update).toHaveBeenCalled());
    expect(update.mock.calls[0]?.[2].context_manifest?.produce?.extras).toEqual([
      { key: 'plano', description: '', max_chars: 2000 },
    ]);
  });

  it('stores produce as null once the last delivered field is unchecked', async () => {
    const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentForm projectId="p1" agent={makeAgent()} onClose={vi.fn()} />, { route: '/' });
    await user.click(screen.getByRole('checkbox', { name: 'Entregar resumo' }));
    await user.click(screen.getByRole('checkbox', { name: 'Entregar resumo' }));
    await user.type(screen.getByLabelText('Descrição'), 'x');
    await user.click(screen.getByRole('button', { name: /Salvar agente/ }));
    await waitFor(() => expect(update).toHaveBeenCalled());
    expect(update.mock.calls[0]?.[2].context_manifest?.produce).toBeNull();
  });

  describe('alterações não salvas', () => {
    const agent = makeAgent({ id: 'a1', name: 'Coder', prompt: 'Prompt inicial', skills: ['git'] });
    const discardTitle = 'Descartar alterações?';
    const confirm = () => screen.queryByRole('dialog', { name: discardTitle });
    const form = () => screen.getByRole('dialog', { name: 'Editar agente — Coder' });

    function Nav() {
      const navigate = useNavigate();
      return (
        <>
          <Link to="/?agent=a1">abrir a1</Link>
          <Link to="/?agent=b2">abrir b2</Link>
          <button type="button" onClick={() => void navigate(-1)}>
            voltar do navegador
          </button>
        </>
      );
    }

    function renderEdit(route = '/?agent=a1') {
      const onClose = vi.fn();
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...agent, usages: [] });
      renderWithProviders(
        <>
          <Nav />
          <AgentForm projectId="p1" agent={agent} onClose={onClose} />
        </>,
        { route },
      );
      return { onClose, update };
    }
    const location = () => screen.getByTestId('location').getAttribute('data-search');
    const edit = (value = ' novo') => user.type(screen.getByRole('textbox', { name: 'Prompt' }), value);

    const exits: [string, () => Promise<void>][] = [
      ['Esc', () => user.keyboard('{Escape}')],
      ['Cancelar', () => user.click(within(form()).getByRole('button', { name: 'Cancelar' }))],
      ['botão fechar', () => user.click(within(form()).getByRole('button', { name: /fechar/i }))],
    ];

    it.each(exits)('closes directly via %s when nothing changed', async (_name, exit) => {
      const { onClose } = renderEdit();
      await exit();
      expect(onClose).toHaveBeenCalledTimes(1);
      expect(confirm()).not.toBeInTheDocument();
    });

    it.each(exits)('asks before discarding via %s and keeps edits and URL on cancel', async (_name, exit) => {
      const { onClose } = renderEdit();
      await edit();
      await exit();

      expect(confirm()).toBeInTheDocument();
      expect(onClose).not.toHaveBeenCalled();
      await user.click(within(confirm()!).getByRole('button', { name: 'Cancelar' }));

      expect(confirm()).not.toBeInTheDocument();
      expect(onClose).not.toHaveBeenCalled();
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('Prompt inicial novo');
      await waitFor(() => expect(location()).toBe('?agent=a1'));
    });

    it('asks when the backdrop is clicked and closes on confirming the discard', async () => {
      const { onClose } = renderEdit();
      await edit();
      await user.click(form().parentElement!);

      expect(confirm()).toBeInTheDocument();
      await user.click(within(confirm()!).getByRole('button', { name: 'Descartar alterações' }));
      expect(onClose).toHaveBeenCalledTimes(1);
    });

    it('closes directly after editing and reverting to the original value', async () => {
      const { onClose } = renderEdit();
      await edit('x');
      await user.type(screen.getByRole('textbox', { name: 'Prompt' }), '{Backspace}');
      await user.click(within(form()).getByRole('button', { name: 'Cancelar' }));
      expect(onClose).toHaveBeenCalledTimes(1);
    });

    it('ignores whitespace-only differences in the skills field', async () => {
      const { onClose } = renderEdit();
      await user.type(screen.getByLabelText(/skills/i), ' ,');
      await user.click(within(form()).getByRole('button', { name: 'Cancelar' }));
      expect(onClose).toHaveBeenCalledTimes(1);
    });

    it('returns focus to the form after cancelling the confirmation', async () => {
      renderEdit();
      await edit();
      await user.click(within(form()).getByRole('button', { name: 'Cancelar' }));
      await user.click(within(confirm()!).getByRole('button', { name: 'Cancelar' }));
      await waitFor(() => expect(form()).toContainElement(document.activeElement as HTMLElement));
    });

    it('closes without asking after a successful save', async () => {
      const { onClose, update } = renderEdit();
      await edit();
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      await waitFor(() => expect(update).toHaveBeenCalled());
      expect(onClose).toHaveBeenCalledTimes(1);
      expect(confirm()).not.toBeInTheDocument();
    });

    it('blocks Voltar with edits, keeps them on cancel and leaves on confirming', async () => {
      renderEdit('/');
      await user.click(screen.getByRole('link', { name: 'abrir a1' }));
      await edit();
      await user.click(screen.getByRole('button', { name: 'voltar do navegador' }));

      expect(confirm()).toBeInTheDocument();
      await waitFor(() => expect(location()).toBe('?agent=a1'));
      await user.click(within(confirm()!).getByRole('button', { name: 'Cancelar' }));
      expect(confirm()).not.toBeInTheDocument();
      await waitFor(() => expect(location()).toBe('?agent=a1'));
      expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('Prompt inicial novo');

      await user.click(screen.getByRole('button', { name: 'voltar do navegador' }));
      await user.click(within(confirm()!).getByRole('button', { name: 'Descartar alterações' }));
      await waitFor(() => expect(location()).toBe(''));
    });

    it('goes back without asking when nothing changed', async () => {
      renderEdit('/');
      await user.click(screen.getByRole('link', { name: 'abrir a1' }));
      await user.click(screen.getByRole('button', { name: 'voltar do navegador' }));
      expect(confirm()).not.toBeInTheDocument();
      await waitFor(() => expect(location()).toBe(''));
    });

    it('asks before switching to another ?agent= with pending edits', async () => {
      renderEdit();
      await edit();
      await user.click(screen.getByRole('link', { name: 'abrir b2' }));

      expect(confirm()).toBeInTheDocument();
      await waitFor(() => expect(location()).toBe('?agent=a1'));
      await user.click(within(confirm()!).getByRole('button', { name: 'Descartar alterações' }));
      await waitFor(() => expect(location()).toBe('?agent=b2'));
    });

    it('does not guard navigation when creating a new agent', async () => {
      const onClose = vi.fn();
      renderWithProviders(
        <>
          <Nav />
          <AgentForm projectId="p1" agent={null} onClose={onClose} />
        </>,
        { route: '/' },
      );
      await user.type(screen.getByLabelText('Nome'), 'Novo');
      await user.click(screen.getByRole('link', { name: 'abrir b2' }));
      await waitFor(() => expect(location()).toBe('?agent=b2'));
    });
  });
});
