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
  renderWithProviders(withProject(<PipelinesPage />), { route: '/projects/p1/pipelines', path: '/projects/:projectId/pipelines/:tab?' });
  return { updatePhases, updatePipeline };
}

const row = () => screen.findByRole('list', { name: 'Fases da entrega' });
const cardNames = () =>
  within(screen.getByRole('list', { name: 'Fases da entrega' }))
    .getAllByRole('listitem')
    .map((li) => li.querySelector('strong')!.textContent);
const gridTitles = () => screen.getAllByTestId(/^pipeline-/).map((box) => box.querySelector('strong')!.textContent);

/** jsdom has no layout: give each free card a slot on a horizontal line so the keyboard sensor can move. */
function layOutCards() {
  const cards = within(screen.getByRole('list', { name: 'Fases da entrega' })).getAllByRole('listitem');
  cards.forEach((card, i) => {
    const rect = { x: i * 230, y: 0, left: i * 230, top: 0, right: i * 230 + 220, bottom: 60, width: 220, height: 60 };
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({ ...rect, toJSON: () => rect } as DOMRect);
  });
}

describe('DeliveryPhasesTab', () => {
  describe('cards (US1)', () => {
    it('keeps the header text and has no manual save buttons', async () => {
      setup();
      await row();
      expect(screen.getByText('Fases da entrega', { selector: 'strong' })).toBeInTheDocument();
      expect(screen.getByText(/Adicione, renomeie ou remova fases de refinamento\./)).toBeInTheDocument();
      expect(screen.getByText(/Lista de Tarefas e Execução são fixas no fim: podem ser renomeadas, mas não removidas\./)).toBeInTheDocument();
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
      const { updatePhases } = setup();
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
      expect(cardNames()[0]).toBe('Estudos Técnicos');
      // The grid follows the cards.
      expect(gridTitles().slice(0, 2)).toEqual(['Estudos Técnicos', 'Discovery']);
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

  describe('agents grid (US2)', () => {
    it('has one box per phase, Execução pointing to the columns', async () => {
      setup();
      await row();
      expect(gridTitles()).toEqual(['Discovery', 'Estudos Técnicos', 'Decisões Técnicas', 'Lista de Tarefas', 'Execução']);
      const execution = screen.getByTestId('pipeline-Execução');
      expect(execution).toHaveTextContent('Os agentes da Execução são configurados nas colunas do Kanban.');
      await userEvent.click(within(execution).getByRole('button', { name: 'Colunas do Kanban' }));
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/pipelines/columns');
    });

    it('autosaves each step change with only that phase', async () => {
      const { updatePipeline } = setup();
      const tasks = await screen.findByTestId('pipeline-Lista de Tarefas');
      await userEvent.click(within(tasks).getByRole('button', { name: /passo/i }));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(1));
      expect(updatePipeline.mock.calls[0]![1]).toEqual({
        phases: { task_breakdown: [{ agent_id: 'dev', chain_previous: false }] },
      });

      await userEvent.click(within(tasks).getByRole('button', { name: /passo/i }));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(2));
      await userEvent.selectOptions(within(tasks).getByLabelText('Agente do passo 2'), 'rev');
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(3));
      await userEvent.click(within(tasks).getByLabelText('Usar resposta do passo anterior no passo 2'));
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(4));
      expect(updatePipeline.mock.calls[3]![1]).toEqual({
        phases: {
          task_breakdown: [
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
      const discovery = await screen.findByTestId('pipeline-Discovery');
      await userEvent.click(within(discovery).getByRole('button', { name: 'Remover Backend Dev' }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      await waitFor(() => expect(updatePipeline).toHaveBeenCalledTimes(1));
      expect(updatePipeline.mock.calls[0]![1]).toEqual({ phases: { discovery: [{ agent_id: 'rev', chain_previous: false }] } });
    });

    it('disables the box of a phase until the server returns its key', async () => {
      const { updatePhases } = setup();
      let finish!: (value: PhaseConfig) => void;
      updatePhases.mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
      await row();
      await userEvent.click(screen.getByRole('button', { name: /adicionar fase/i }));
      await userEvent.type(screen.getByRole('textbox', { name: 'Título' }), 'Nova');
      await userEvent.click(screen.getByRole('button', { name: 'Adicionar' }));
      expect(screen.getByText('Salvando…')).toBeInTheDocument();
      expect(within(screen.getByTestId('pipeline-Nova')).getByRole('button', { name: /passo/i })).toBeDisabled();
      await act(async () => finish(saved(updatePhases.mock.calls[0]![1], makePhaseConfig())));
      await waitFor(() => expect(within(screen.getByTestId('pipeline-Nova')).getByRole('button', { name: /passo/i })).toBeEnabled());
    });

    it('replaces only the grid when there are no agents', async () => {
      setup({ agents: [] });
      await row();
      expect(screen.getByText('Nenhum agente cadastrado')).toBeInTheDocument();
      expect(screen.queryByTestId('pipeline-Discovery')).not.toBeInTheDocument();
      expect(cardNames()).toHaveLength(5);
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
