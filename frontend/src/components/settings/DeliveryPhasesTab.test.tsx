import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { CONFLICT_NOTICE } from '../../hooks/usePhaseAutosave';
import { PipelinesPage } from '../../pages/PipelinesPage';
import { api, type PhaseConfigUpdate } from '../../services/api';
import { emptyPipeline, makeAgent, makePhaseConfig, phaseSteps, renderWithProviders, withProject } from '../../test/utils';
import type { Agent, PhaseConfig, Pipeline } from '../../types/api';
import { lockedMessage } from './phaseRules';

const dev = makeAgent({ id: 'dev', name: 'Backend Dev' });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, { status, statusText: '', headers: {}, config, data });
}

function saved(body: PhaseConfigUpdate, base: PhaseConfig): PhaseConfig {
  return {
    ...base,
    version: body.version + 1,
    phases: body.phases.map((p, position) => ({
      key: p.key ?? `p_new${position}`,
      name: p.name,
      description: p.description ?? null,
      position,
      fixed: p.key === 'task_breakdown' || p.key === 'execution',
      agent_count: 0,
    })),
  };
}

function setup({
  config = makePhaseConfig(),
  pipeline = emptyPipeline(),
  agents = [dev, reviewer],
}: { config?: PhaseConfig; pipeline?: Pipeline; agents?: Agent[] } = {}) {
  vi.spyOn(api, 'getPhases').mockResolvedValue(config);
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  vi.spyOn(api, 'listAgents').mockResolvedValue(agents);
  const updatePhases = vi.spyOn(api, 'updatePhases').mockImplementation(async (_id, body) => saved(body, config));
  const updatePipeline = vi.spyOn(api, 'updatePipeline').mockImplementation(async (_id, body) => ({
    ...pipeline,
    phases: pipeline.phases.map((p) => {
      const steps = body.phases?.[p.key];
      return steps ? { ...p, steps } : p;
    }),
  }));
  renderWithProviders(withProject(<PipelinesPage />), {
    route: '/projects/p1/settings/pipelines',
    path: '/projects/:projectId/settings/pipelines/:tab?',
  });
  return { updatePhases, updatePipeline };
}

const row = () => screen.findByRole('list', { name: 'Fases da entrega' });
/** The phase cards only: each card holds its own list of steps. */
const cards = () => [...screen.getByRole('list', { name: 'Fases da entrega' }).children] as HTMLElement[];
const cardNames = () => cards().map((li) => li.querySelector('strong')!.textContent);
const card = (key: string) => within(screen.getByTestId(`phase-card-${key}`));

function mockRect(el: Element, x: number, y: number, width: number, height: number) {
  const rect = { x, y, left: x, top: y, right: x + width, bottom: y + height, width, height };
  vi.spyOn(el, 'getBoundingClientRect').mockReturnValue({ ...rect, toJSON: () => rect } as DOMRect);
}

/** jsdom has no layout: give each card a slot on a horizontal line so the keyboard sensor can move. */
function layOutCards() {
  cards().forEach((li, i) => mockRect(li, i * 330, 0, 320, 200));
}

describe('DeliveryPhasesTab', () => {
  describe('cards (US1)', () => {
    it('has one header text for phases and steps and no manual save buttons', async () => {
      setup();
      await row();
      expect(screen.getByText('Fases da entrega', { selector: 'strong' })).toBeInTheDocument();
      expect(screen.getByText(/Adicione, renomeie, reordene ou remova fases e escolha os agentes de cada uma\./)).toBeInTheDocument();
      expect(screen.getByText(/Os passos rodam em sequência: um só inicia se o anterior concluir com sucesso\./)).toBeInTheDocument();
      expect(screen.getByText(/Lista de Tarefas e Execução são fixas no fim\./)).toBeInTheDocument();
      expect(screen.queryByText(/Escolha os agentes de cada etapa/)).not.toBeInTheDocument();
      for (const name of [/descartar/i, /salvar fases/i, /salvar pipeline/i]) {
        expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
      }
      expect(screen.getByRole('button', { name: /adicionar fase/i })).toBeEnabled();
    });

    it('shows the cards in order with their description, the fixed ones last and locked', async () => {
      setup();
      await row();
      expect(cardNames()).toEqual(['Discovery', 'Estudos Técnicos', 'Decisões Técnicas', 'Lista de Tarefas', 'Execução']);
      const discovery = screen.getByTestId('phase-card-discovery');
      expect(within(discovery).getByText('Requisitos, escopo e critérios de aceite')).toBeInTheDocument();
      expect(within(discovery).getByRole('button', { name: 'Reordenar Discovery' })).toBeInTheDocument();
      expect(within(discovery).getByRole('button', { name: 'Mais ações de Discovery' })).toBeInTheDocument();
      for (const key of ['task_breakdown', 'execution']) {
        const card = screen.getByTestId(`phase-card-${key}`);
        expect(within(card).getByRole('img', { name: 'Fase fixa' })).toBeInTheDocument();
        expect(within(card).getByRole('button', { name: /^Editar / })).toBeInTheDocument();
        expect(within(card).queryByRole('button', { name: /^Reordenar / })).not.toBeInTheDocument();
        expect(within(card).queryByRole('button', { name: /^Mais ações / })).not.toBeInTheDocument();
      }
    });

    it('adds a phase through the modal, right before Lista de Tarefas', async () => {
      const { updatePhases } = setup();
      await row();
      await userEvent.click(screen.getByRole('button', { name: /adicionar fase/i }));
      const dialog = screen.getByRole('dialog', { name: 'Adicionar fase' });
      await userEvent.type(within(dialog).getByRole('textbox', { name: 'Título' }), 'Revisão');
      await userEvent.type(within(dialog).getByRole('textbox', { name: 'Descrição' }), 'Segurança');
      await userEvent.click(within(dialog).getByRole('button', { name: 'Adicionar' }));

      expect(cardNames()).toEqual(['Discovery', 'Estudos Técnicos', 'Decisões Técnicas', 'Revisão', 'Lista de Tarefas', 'Execução']);
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(1));
      expect(updatePhases.mock.calls[0]![1].phases[3]).toEqual({ name: 'Revisão', description: 'Segurança' });
      expect(await screen.findByText('Salvo')).toBeInTheDocument();
    });

    it('edits title and description with the pencil', async () => {
      const { updatePhases } = setup();
      await row();
      await userEvent.click(screen.getByRole('button', { name: 'Editar Discovery' }));
      const dialog = screen.getByRole('dialog', { name: 'Editar fase' });
      const name = within(dialog).getByRole('textbox', { name: 'Título' });
      await userEvent.clear(name);
      await userEvent.type(name, 'Descoberta');
      await userEvent.clear(within(dialog).getByRole('textbox', { name: 'Descrição' }));
      await userEvent.click(within(dialog).getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(1));
      expect(updatePhases.mock.calls[0]![1].phases[0]).toEqual({ key: 'discovery', name: 'Descoberta', description: null });
    });

    it('reorders with the keyboard and ignores a drop on the same place', async () => {
      const pipeline = emptyPipeline();
      phaseSteps(pipeline, 'discovery').push({ agent_id: 'dev', chain_previous: false });
      const { updatePhases, updatePipeline } = setup({ pipeline });
      await row();
      layOutCards();
      const handle = screen.getByRole('button', { name: 'Reordenar Discovery' });

      // dnd-kit measures the droppables on a timer after picking up.
      const press = async (code: string) => {
        fireEvent.keyDown(handle, { code });
        await act(() => new Promise((resolve) => setTimeout(resolve, 20)));
      };

      // Pick up and drop without moving: nothing is saved.
      handle.focus();
      await press('Space');
      await press('Space');
      expect(updatePhases).not.toHaveBeenCalled();

      await press('Space');
      await press('ArrowRight');
      await press('Space');
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(1));
      expect(updatePhases.mock.calls[0]![1].phases.map((p) => p.key)).toEqual([
        'technical_studies',
        'discovery',
        'technical_decisions',
        'task_breakdown',
        'execution',
      ]);
      expect(cardNames().slice(0, 2)).toEqual(['Estudos Técnicos', 'Discovery']);
      // The steps move with their card, and moving a phase saves no steps.
      expect(card('discovery').getByLabelText('Agente do passo 1')).toHaveValue('dev');
      expect(updatePipeline).not.toHaveBeenCalled();
    });

    it('removes a phase after the confirmation dialog', async () => {
      const config = makePhaseConfig();
      config.phases[2]!.agent_count = 2;
      const pipeline = emptyPipeline();
      phaseSteps(pipeline, 'technical_decisions').push({ agent_id: 'dev', chain_previous: false }, { agent_id: 'rev', chain_previous: false });
      const { updatePhases } = setup({ config, pipeline });
      await row();
      await userEvent.click(screen.getByRole('button', { name: 'Mais ações de Decisões Técnicas' }));
      await userEvent.click(screen.getByRole('menuitem', { name: /remover/i }));
      const dialog = screen.getByRole('dialog');
      expect(dialog).toHaveTextContent('Esta fase tem 2 agentes configurados');
      expect(dialog).toHaveTextContent('Os agentes continuam no catálogo.');
      expect(dialog).toHaveTextContent('A fase é removida ao confirmar.');
      await userEvent.click(within(dialog).getByRole('button', { name: /remover/i }));
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(1));
      expect(updatePhases.mock.calls[0]![1].phases.map((p) => p.key)).not.toContain('technical_decisions');
      expect(cardNames()).not.toContain('Decisões Técnicas');
    });

    it('disables "Adicionar fase" at 12 phases', async () => {
      const config = makePhaseConfig();
      const extra = Array.from({ length: 7 }, (_, i) => ({
        key: `p_${i}`,
        name: `Extra ${i}`,
        description: null,
        position: 0,
        fixed: false,
        agent_count: 0,
      }));
      config.phases = [...extra, ...config.phases];
      setup({ config });
      await row();
      expect(screen.getByRole('button', { name: /adicionar fase/i })).toBeDisabled();
      expect(screen.getByText('Limite de 12 fases atingido.')).toBeInTheDocument();
    });
  });

  describe('unified cards (feature 024)', () => {
    it('shows title, description and steps in the same card and no separate grid', async () => {
      const pipeline = emptyPipeline();
      phaseSteps(pipeline, 'discovery').push({ agent_id: 'dev', chain_previous: false });
      setup({ pipeline });
      await row();
      const discovery = card('discovery');
      expect(discovery.getByText('Discovery')).toBeInTheDocument();
      expect(discovery.getByText('Requisitos, escopo e critérios de aceite')).toBeInTheDocument();
      expect(discovery.getByLabelText('Agente do passo 1')).toHaveValue('dev');
      expect(discovery.getByRole('button', { name: /passo/i })).toBeEnabled();
      expect(screen.queryAllByTestId(/^pipeline-/)).toHaveLength(0);
    });

    it('autosaves each step change with only that phase', async () => {
      const { updatePipeline } = setup();
      await row();
      const discovery = card('discovery');
      await userEvent.click(discovery.getByRole('button', { name: /passo/i }));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(1));
      expect(updatePipeline.mock.calls[0]![1]).toEqual({
        phases: { discovery: [{ agent_id: 'dev', chain_previous: false }] },
      });

      await userEvent.click(discovery.getByRole('button', { name: /passo/i }));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(2));
      await userEvent.selectOptions(discovery.getByLabelText('Agente do passo 2'), 'rev');
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(3));
      await userEvent.click(discovery.getByLabelText('Usar resposta do passo anterior no passo 2'));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(4));
      expect(updatePipeline.mock.calls[3]![1]).toEqual({
        phases: {
          discovery: [
            { agent_id: 'dev', chain_previous: false },
            { agent_id: 'rev', chain_previous: true },
          ],
        },
      });
    });

    it('removes a step at once, without a dialog', async () => {
      const pipeline = emptyPipeline();
      phaseSteps(pipeline, 'discovery').push({ agent_id: 'dev', chain_previous: false }, { agent_id: 'rev', chain_previous: true });
      const { updatePipeline } = setup({ pipeline });
      await row();
      await userEvent.click(card('discovery').getByRole('button', { name: 'Remover Backend Dev' }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(1));
      expect(updatePipeline.mock.calls[0]![1]).toEqual({ phases: { discovery: [{ agent_id: 'rev', chain_previous: false }] } });
    });

    it('reorders steps inside a card without touching the phase order', async () => {
      const pipeline = emptyPipeline();
      phaseSteps(pipeline, 'discovery').push({ agent_id: 'dev', chain_previous: false }, { agent_id: 'rev', chain_previous: false });
      const { updatePhases, updatePipeline } = setup({ pipeline });
      await row();
      layOutCards();
      const steps = screen.getByTestId('phase-card-discovery').querySelectorAll('ol > li');
      steps.forEach((li, i) => mockRect(li, 10, 100 + i * 60, 300, 50));
      const handle = card('discovery').getByLabelText('Reordenar Backend Dev');

      fireEvent.pointerDown(handle, { isPrimary: true, button: 0, clientX: 20, clientY: 110 });
      fireEvent.pointerMove(document, { isPrimary: true, clientX: 20, clientY: 140 });
      await act(() => new Promise((resolve) => setTimeout(resolve, 20)));
      fireEvent.pointerMove(document, { isPrimary: true, clientX: 20, clientY: 175 });
      await act(() => new Promise((resolve) => setTimeout(resolve, 20)));
      fireEvent.pointerUp(document, { isPrimary: true, clientX: 20, clientY: 175 });

      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(1));
      expect(updatePipeline.mock.calls[0]![1]).toEqual({
        phases: {
          discovery: [
            { agent_id: 'rev', chain_previous: false },
            { agent_id: 'dev', chain_previous: false },
          ],
        },
      });
      expect(updatePhases).not.toHaveBeenCalled();
      expect(cardNames()[0]).toBe('Discovery');
    });

    it('fixed cards: Lista de Tarefas takes steps, Execução points to the boards', async () => {
      setup();
      await row();
      expect(card('task_breakdown').getByRole('button', { name: /passo/i })).toBeEnabled();
      const execution = card('execution');
      expect(
        execution.getByText('Os agentes da Execução são configurados nas colunas de cada quadro Kanban.'),
      ).toBeInTheDocument();
      expect(execution.queryByRole('button', { name: /passo/i })).not.toBeInTheDocument();
      // The navigation itself is covered in PipelineSettings.test.tsx.
      expect(execution.getByRole('button', { name: 'Quadros Kanban' })).toBeEnabled();
    });

    it('disables the steps of a phase until the server returns its key', async () => {
      const { updatePhases } = setup();
      let finish!: (value: PhaseConfig) => void;
      updatePhases.mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
      await row();
      await userEvent.click(screen.getByRole('button', { name: /adicionar fase/i }));
      await userEvent.type(screen.getByRole('textbox', { name: 'Título' }), 'Nova');
      await userEvent.click(screen.getByRole('button', { name: 'Adicionar' }));
      expect(screen.getByText('Salvando…')).toBeInTheDocument();
      const added = () => within(cards().find((li) => li.querySelector('strong')!.textContent === 'Nova')!);
      expect(added().getByRole('button', { name: /passo/i })).toBeDisabled();
      await act(async () => finish(saved(updatePhases.mock.calls[0]![1], makePhaseConfig())));
      await waitFor(() => expect(added().getByRole('button', { name: /passo/i })).toBeEnabled());
    });

    it('warns once when there are no agents and keeps the cards', async () => {
      setup({ agents: [] });
      await row();
      expect(screen.getAllByText('Nenhum agente cadastrado')).toHaveLength(1);
      const panel = screen.getByRole('region', { name: 'Fases da entrega' });
      expect(within(panel).getByText('Nenhum agente cadastrado')).toBeInTheDocument();
      expect(within(panel).getByRole('list', { name: 'Fases da entrega' })).toBeInTheDocument();
      expect(cardNames()).toHaveLength(5);
      for (const key of ['discovery', 'technical_studies', 'technical_decisions', 'task_breakdown']) {
        expect(card(key).getByRole('button', { name: /passo/i })).toBeDisabled();
      }
      await userEvent.click(within(panel).getByRole('button', { name: /cadastrar agente/i }));
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/agents');
    });
  });
  describe('save feedback (US3)', () => {
    it('undoes a failed action and shows the error', async () => {
      const { updatePhases } = setup();
      updatePhases.mockRejectedValueOnce(apiError(500, { detail: 'Erro interno' }));
      await row();
      await userEvent.click(screen.getByRole('button', { name: 'Mais ações de Discovery' }));
      await userEvent.click(screen.getByRole('menuitem', { name: /remover/i }));
      await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /remover/i }));
      expect(await screen.findByRole('alert')).toHaveTextContent('Erro interno');
      expect(cardNames()).toContain('Discovery');
    });

    it('reloads and warns on phases_changed', async () => {
      const { updatePhases } = setup();
      updatePhases.mockRejectedValueOnce(apiError(409, { code: 'phases_changed', detail: 'Changed', version: 3 }));
      await row();
      const getPhases = vi.mocked(api.getPhases);
      getPhases.mockClear();
      await userEvent.click(screen.getByRole('button', { name: 'Editar Discovery' }));
      await userEvent.type(screen.getByRole('textbox', { name: 'Título' }), '!');
      await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
      expect(await screen.findByText(CONFLICT_NOTICE)).toBeInTheDocument();
      expect(getPhases).toHaveBeenCalled();
      expect(cardNames()[0]).toBe('Discovery');
    });

    it('sends quick actions one after the other, with the version of the previous answer', async () => {
      const { updatePhases } = setup();
      await row();
      for (const name of ['Editar Discovery', 'Editar Estudos Técnicos']) {
        await userEvent.click(screen.getByRole('button', { name }));
        await userEvent.type(screen.getByRole('textbox', { name: 'Título' }), ' 2');
        await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
      }
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(2));
      expect(updatePhases.mock.calls.map(([, body]) => body.version)).toEqual([0, 1]);
      expect(updatePhases.mock.calls[1]![1].phases.slice(0, 2).map((p) => p.name)).toEqual(['Discovery 2', 'Estudos Técnicos 2']);
      expect(await screen.findByText('Salvo')).toBeInTheDocument();
    });
  });

  describe('active deliveries (US4)', () => {
    it('locks adding, moving and removing but keeps editing the texts', async () => {
      const config = makePhaseConfig({ editable: false, active_deliveries: 2 });
      const { updatePhases } = setup({ config });
      await row();
      expect(screen.getByText(lockedMessage(2))).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /adicionar fase/i })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Reordenar Discovery' })).toHaveAttribute('aria-disabled', 'true');
      expect(screen.getByRole('button', { name: 'Mais ações de Discovery' })).toBeDisabled();
      expect(card('discovery').getByRole('button', { name: /passo/i })).toBeEnabled();
      expect(card('task_breakdown').getByRole('button', { name: /passo/i })).toBeEnabled();

      const edit = screen.getByRole('button', { name: 'Editar Execução' });
      expect(edit).toBeEnabled();
      await userEvent.click(edit);
      await userEvent.type(screen.getByRole('textbox', { name: 'Descrição' }), ' e revisão');
      await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(updatePhases).toHaveBeenCalledTimes(1));
      const body = updatePhases.mock.calls[0]![1];
      expect(body.phases.map((p) => p.key)).toEqual(config.phases.map((p) => p.key));
      expect(body.phases[4]!.description).toBe('Implementação das tarefas no Kanban e revisão');
    });
  });
});
