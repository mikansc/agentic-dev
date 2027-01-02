import { QueryClient } from '@tanstack/react-query';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { logStore, taskLogKey } from '../../hooks/logStore';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { ProjectContext } from '../layout/ProjectContext';
import { makeBoard, makeBoardColumns, makeCard, makeEpic, makeProject, makeProjectRepository, makeRun, makeTechDecision } from '../../test/factories';
import { apiError } from '../../test/errors';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { TaskCard } from '../../types/api';
import { LogViewer, RETRYABLE } from './LogViewer';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
  user = setupUser();
});

/** A client with the board pipeline already loaded, so the manual-run button is decided on the first render. */
function pipelineClient(columns: Record<string, { agent_id: string }[]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(queryKeys.boardPipeline('b1'), { columns });
  return client;
}

describe('LogViewer', () => {
  const columnAgents = [{ agent_id: 'agent-1' }];
  const withColumnAgents = () => vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: { doing: columnAgents } });

  beforeEach(() => {
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'getCardChain').mockResolvedValue({
      card_id: 'card-1',
      column: 'doing',
      column_name: 'Doing',
      card_status: 'idle',
      current_job_id: null,
      resume_step_index: null,
      isolated_step_index: null,
      steps: [],
    });
  });

  it('shows persisted logs followed by live chunks, and retries failed cards', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([
      { job_id: 'j', column: 'doing', seq: 1, stream: 'stdout', chunk: 'old line\n', created_at: '' },
    ]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const retry = vi.spyOn(api, 'retryCard').mockResolvedValue(makeCard({ status: 'running', column: 'doing' }));
    renderWithProviders(
      <LogViewer card={makeCard({ status: 'failed', column: 'doing', last_error: 'boom' })} onClose={() => {}} />,
    );

    await user.click(screen.getByRole('tab', { name: 'Logs' }));
    expect(await screen.findByText('old line')).toBeInTheDocument();
    act(() => logStore.append(taskLogKey('card-1'), { stream: 'stderr', chunk: 'live line\n' }));
    expect(screen.getByTestId('terminal')).toHaveTextContent('old line live line');
    expect(screen.getByText('boom')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /tentar novamente/i }));
    expect(retry).toHaveBeenCalledWith('card-1');
    expect(await screen.findByRole('button', { name: /interromper/i })).toBeInTheDocument();
  });

  it('moves between tabs with the arrow keys (WAI-ARIA), switching the panel', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard()} onClose={() => {}} />);

    const answers = screen.getByRole('tab', { name: 'Respostas' });
    answers.focus();
    await user.keyboard('{ArrowRight}');

    expect(screen.getByRole('tab', { name: 'Logs' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Logs' })).toHaveFocus();
    expect(answers).toHaveAttribute('aria-selected', 'false');
    expect(await screen.findByTestId('terminal')).toBeInTheDocument();
  });

  it('renders the card description as Markdown (GFM)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(
      <LogViewer
        card={makeCard({
          description: '# Título\n\nDescrição com **negrito** e [link](https://example.com)\n\n- um\n- dois',
        })}
        onClose={() => {}}
      />,
    );

    const markdown = screen.getByTestId('markdown');
    expect(within(markdown).getByRole('heading', { name: 'Título' })).toBeInTheDocument();
    expect(within(markdown).getByText('negrito').tagName).toBe('STRONG');
    expect(within(markdown).getByRole('link', { name: 'link' })).toHaveAttribute('href', 'https://example.com');
    expect(within(markdown).getAllByRole('listitem')).toHaveLength(2);
  });

  it('does not render raw HTML from the card description', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(
      <LogViewer
        card={makeCard({ description: 'Texto <script>alert(1)</script> e <b>negrito</b>' })}
        onClose={() => {}}
      />,
    );

    const markdown = screen.getByTestId('markdown');
    expect(markdown.querySelector('script')).toBeNull();
    expect(markdown.querySelector('b')).toBeNull();
    // The tags are skipped; their inner text stays as inert plain text.
    expect(markdown).toHaveTextContent('Texto alert(1) e negrito');
  });

  it('cancels the wait of a card waiting for the clone, and it cannot be edited meanwhile (RF-23)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const cancel = vi.spyOn(api, 'cancelCard').mockResolvedValue(makeCard({ status: 'cancelled', column: 'backlog' }));
    renderWithProviders(<LogViewer card={makeCard({ status: 'waiting_clone', column: 'backlog' })} onClose={() => {}} />);
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /tentar novamente/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /cancelar espera/i }));
    expect(cancel).toHaveBeenCalledWith('card-1');
  });

  it('shows the agents of the column above the card actions', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getCardChain').mockResolvedValue({
      card_id: 'card-1',
      column: 'doing',
      column_name: 'Doing',
      card_status: 'failed',
      current_job_id: null,
      resume_step_index: null,
      isolated_step_index: null,
      steps: [
        {
          step_index: 0,
          agent_id: 'agent-1',
          agent: { name: 'Coder', model: null, skills: [], can_write: true },
          agent_version: 3,
          latest_run: null,
          status: 'failed',
          can_restart: true,
          can_stop: false,
          can_run: false,
          restart_blocked_reason: null,
          run_blocked_reason: 'step_not_runnable',
        },
      ],
    });
    renderWithProviders(<LogViewer card={makeCard({ status: 'failed', column: 'doing' })} onClose={() => {}} />);
    const agents = await screen.findByRole('list', { name: 'Agentes da coluna' });
    expect(within(agents).getByRole('button', { name: 'Reiniciar agente' })).toBeInTheDocument();
    // The card-level actions stay (FR-015).
    expect(screen.getByRole('button', { name: /tentar novamente/i })).toBeInTheDocument();
  });

  it('opens on the agent answers of the card', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([
      makeRun({ status: 'success', output: 'LGTM', skills_called: ['review'] }),
    ]);
    renderWithProviders(<LogViewer card={makeCard({ column: 'review' })} onClose={() => {}} />);
    await user.click(await screen.findByRole('button', { name: 'Resposta' }));
    expect(screen.getByTestId('run-output')).toHaveTextContent('LGTM');
    expect(screen.getByText('Skills chamadas: review')).toBeInTheDocument();
  });

  it.each([
    ['todo', 'idle'],
    ['backlog', 'running'],
    ['backlog', 'queued'],
  ] as const)('hides edit and delete for a %s card that is %s', (column, status) => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ column, status })} onClose={() => {}} />);
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
  });

  it('offers no retry, edit or delete while the card waits for a runner slot (feature 028)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({
      items: [{ kind: 'card', card_id: 'card-1', board_id: 'b1', position: 1 }],
    });
    renderWithProviders(
      <LogViewer card={makeCard({ status: 'waiting_slot', column: 'backlog', epic_id: null })} onClose={() => {}} />,
    );

    expect(await screen.findByText('Aguardando vaga (posição 1)')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /tentar novamente/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
    expect(RETRYABLE.has('waiting_slot')).toBe(false);
  });

  it('hides edit and delete for archived cards', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ is_archived: true })} onClose={() => {}} />);
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
  });

  it.each([
    ['running', 'doing'],
    ['waiting_clone', 'backlog'],
    ['failed', 'doing'],
    ['idle', 'backlog'],
    ['success', 'production'],
  ] as const)('offers no card action for an archived card that is %s (in %s)', async (status, column) => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const chain = vi.spyOn(api, 'getCardChain').mockResolvedValue({
      card_id: 'card-1',
      column,
      column_name: column,
      card_status: status,
      current_job_id: null,
      resume_step_index: null,
      isolated_step_index: null,
      steps: [
        {
          step_index: 0,
          agent_id: 'agent-1',
          agent: { name: 'Coder', model: null, skills: [], can_write: true },
          agent_version: 1,
          latest_run: null,
          status: 'failed',
          can_restart: true,
          can_stop: false,
          can_run: false,
          restart_blocked_reason: null,
          run_blocked_reason: null,
        },
        {
          step_index: 1,
          agent_id: 'agent-2',
          agent: { name: 'Runner', model: null, skills: [], can_write: false },
          agent_version: 1,
          latest_run: null,
          status: 'not_run',
          can_restart: false,
          can_stop: false,
          can_run: true,
          restart_blocked_reason: null,
          run_blocked_reason: null,
        },
        {
          step_index: 2,
          agent_id: 'agent-3',
          agent: { name: 'Stopper', model: null, skills: [], can_write: false },
          agent_version: 1,
          latest_run: null,
          status: 'running',
          can_restart: false,
          can_stop: true,
          can_run: false,
          restart_blocked_reason: null,
          run_blocked_reason: null,
        },
      ],
    });
    withColumnAgents();
    renderWithProviders(
      <LogViewer
        card={makeCard({ is_archived: true, status, column, agentic_execution: true, epic_id: 'e1' })}
        onClose={() => {}}
      />,
      pipelineClient({ doing: columnAgents }),
    );

    expect(await screen.findByRole('list', { name: 'Agentes da coluna' })).toBeInTheDocument();
    expect(chain).toHaveBeenCalledWith('card-1');
    expect(screen.getByText('Arquivado')).toBeInTheDocument();
    for (const action of [
      /editar/i,
      /excluir/i,
      /mover para outro quadro/i,
      /executar agentes/i,
      /interromper/i,
      /cancelar espera/i,
      /tentar novamente/i,
      /confirmar deploy e arquivar/i,
      /executar agente/i,
      /reiniciar agente/i,
      /parar agente/i,
    ]) {
      expect(screen.queryByRole('button', { name: action })).not.toBeInTheDocument();
    }
    expect(screen.queryByRole('combobox', { name: 'Tipo' })).not.toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Execução Agêntica' })).not.toBeInTheDocument();
  });

  it('shows the agentic execution checkbox for a non-archived card in any column (RF-19, D12)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ column: 'review', agentic_execution: true })} onClose={() => {}} />);

    expect(screen.getByRole('checkbox', { name: 'Execução Agêntica' })).toBeChecked();
  });

  it('saves the checkbox through the dedicated endpoint and reflects the saved value (D5)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const save = vi
      .spyOn(api, 'setAgenticExecution')
      .mockResolvedValue(makeCard({ column: 'doing', agentic_execution: false }));
    renderWithProviders(
      <LogViewer card={makeCard({ column: 'doing', agentic_execution: true })} onClose={() => {}} />,
    );

    await user.click(screen.getByRole('checkbox', { name: 'Execução Agêntica' }));

    expect(save).toHaveBeenCalledWith('card-1', false);
    expect(await screen.findByRole('checkbox', { name: 'Execução Agêntica' })).not.toBeChecked();
  });

  it('hides the agentic execution checkbox for archived cards', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ is_archived: true })} onClose={() => {}} />);

    expect(screen.queryByRole('checkbox', { name: 'Execução Agêntica' })).not.toBeInTheDocument();
  });

  it.each([
    ['backlog', 'idle'],
    ['todo', 'idle'],
    ['doing', 'running'],
    ['review', 'queued'],
    ['production', 'waiting_slot'],
    ['c_1a2b3c4d', 'waiting_clone'],
  ] as const)('shows the type selector for a non-archived card in %s at %s (D7)', (column, status) => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ column, status })} onClose={() => {}} />);

    expect(screen.getByRole('combobox', { name: 'Tipo' })).toHaveValue('task');
  });

  it('hides the type selector for archived cards (D7)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ is_archived: true })} onClose={() => {}} />);

    expect(screen.queryByRole('combobox', { name: 'Tipo' })).not.toBeInTheDocument();
  });

  it('saves only the type, keeping the status, job and column, without touching the job actions (D3, D7)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const card = makeCard({ column: 'doing', status: 'running', current_job_id: 'job-7' });
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue({ ...card, type: 'bug' });
    const retry = vi.spyOn(api, 'retryCard');
    const cancel = vi.spyOn(api, 'cancelCard');
    const runCard = vi.spyOn(api, 'runCard');
    const archive = vi.spyOn(api, 'archiveCard');
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [card]);
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    renderWithProviders(<LogViewer card={card} onClose={() => {}} />, client);

    await user.selectOptions(screen.getByRole('combobox', { name: 'Tipo' }), 'bug');

    expect(update).toHaveBeenCalledWith('card-1', { type: 'bug' });
    expect(update).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('combobox', { name: 'Tipo' })).toHaveValue('bug');
    expect(screen.getByRole('button', { name: /interromper/i })).toBeInTheDocument();
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]).toMatchObject({
      type: 'bug',
      status: 'running',
      current_job_id: 'job-7',
      column: 'doing',
    });
    for (const jobAction of [retry, cancel, runCard, archive]) expect(jobAction).not.toHaveBeenCalled();
    expect(invalidate).not.toHaveBeenCalled();
  });

  it('displays the 409 detail and keeps the previous type when reclassifying to epic fails', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const card = makeCard({ column: 'backlog', status: 'idle', type: 'task' });
    vi.spyOn(api, 'updateCard').mockRejectedValue(
      new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 409,
        statusText: 'Conflict',
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: { code: 'epic_card_already_exists', detail: 'Epic already has an epic controller card' },
      }),
    );
    renderWithProviders(<LogViewer card={card} onClose={() => {}} />);

    await user.selectOptions(screen.getByRole('combobox', { name: 'Tipo' }), 'epic');

    expect(await screen.findByRole('alert')).toHaveTextContent('Epic already has an epic controller card');
    expect(screen.getByRole('combobox', { name: 'Tipo' })).toHaveValue('task');
  });

  it('disables the Épico option for standalone cards and enables it when epic_id is present', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const first = renderWithProviders(
      <LogViewer card={makeCard({ column: 'backlog', status: 'idle', type: 'task', epic_id: null })} onClose={() => {}} />,
    );
    const standaloneSelect = screen.getByRole('combobox', { name: 'Tipo' });
    expect(within(standaloneSelect).getByRole('option', { name: 'Épico' })).toBeDisabled();
    first.unmount();

    renderWithProviders(
      <LogViewer card={makeCard({ column: 'backlog', status: 'idle', type: 'task', epic_id: 'e1' })} onClose={() => {}} />,
    );
    const linkedSelect = screen.getByRole('combobox', { name: 'Tipo' });
    expect(within(linkedSelect).getByRole('option', { name: 'Épico' })).toBeEnabled();
  });

  it.each([
    ['idle with the flag off', makeCard({ column: 'doing', status: 'idle', agentic_execution: false })],
    ['idle with the flag on', makeCard({ column: 'doing', status: 'idle', agentic_execution: true })],
    ['failed with the flag on', makeCard({ column: 'doing', status: 'failed', agentic_execution: true })],
    ['ready_for_review with the flag off', makeCard({ column: 'doing', status: 'ready_for_review', agentic_execution: false })],
  ])('offers Executar agentes for a card that is %s (D12)', async (_label, card) => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    withColumnAgents();
    renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({ doing: columnAgents }));

    expect(await screen.findByRole('button', { name: /executar agentes/i })).toBeEnabled();
  });

  it('hides Executar agentes for archived cards (D12)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    withColumnAgents();
    renderWithProviders(
      <LogViewer
        card={makeCard({ column: 'doing', status: 'idle', agentic_execution: false, is_archived: true })}
        onClose={() => {}}
      />,
      pipelineClient({ doing: columnAgents }),
    );

    expect(screen.queryByRole('button', { name: /executar agentes/i })).not.toBeInTheDocument();
  });

  it('hides Executar agentes when the column has no agents (D12)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: { doing: [] } });
    renderWithProviders(
      <LogViewer card={makeCard({ column: 'doing', status: 'idle', agentic_execution: false })} onClose={() => {}} />,
      pipelineClient({ doing: [] }),
    );

    expect(screen.queryByRole('button', { name: /executar agentes/i })).not.toBeInTheDocument();
  });

  it.each(['running', 'queued', 'waiting_slot', 'waiting_clone'] as const)(
    'keeps Executar agentes visible and disabled while the card is %s (D13)',
    (status) => {
      vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
      vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
      withColumnAgents();
      renderWithProviders(
        <LogViewer card={makeCard({ column: 'doing', status, agentic_execution: true })} onClose={() => {}} />,
        pipelineClient({ doing: columnAgents }),
      );

      const button = screen.getByRole('button', { name: /executar agentes/i });
      expect(button).toBeVisible();
      expect(button).toBeDisabled();
    },
  );

  it('keeps Executar agentes disabled while the manual run request is pending (D13)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    withColumnAgents();
    let resolveRun!: (card: TaskCard) => void;
    const run = vi.spyOn(api, 'runCard').mockImplementation(
      () =>
        new Promise<TaskCard>((resolve) => {
          resolveRun = resolve;
        }),
    );
    renderWithProviders(
      <LogViewer card={makeCard({ column: 'doing', status: 'failed', agentic_execution: true })} onClose={() => {}} />,
      pipelineClient({ doing: columnAgents }),
    );

    const button = screen.getByRole('button', { name: /executar agentes/i });
    await user.click(button);

    expect(run).toHaveBeenCalledWith('card-1');
    await waitFor(() => expect(button).toBeDisabled());
    await act(async () => {
      resolveRun(makeCard({ column: 'doing', status: 'queued', agentic_execution: true }));
    });
    expect(screen.getByRole('button', { name: /executar agentes/i })).toBeDisabled();
  });

  it.each([false, true])('runs the column agents manually and keeps the flag as %s', async (flag) => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    withColumnAgents();
    const run = vi
      .spyOn(api, 'runCard')
      .mockResolvedValue(makeCard({ column: 'doing', status: 'queued', agentic_execution: flag }));
    renderWithProviders(
      <LogViewer card={makeCard({ column: 'doing', status: 'failed', agentic_execution: flag })} onClose={() => {}} />,
      pipelineClient({ doing: columnAgents }),
    );

    await user.click(screen.getByRole('button', { name: /executar agentes/i }));

    await waitFor(() => expect(run).toHaveBeenCalledWith('card-1'));
    const checkbox = await screen.findByRole('checkbox', { name: 'Execução Agêntica' });
    if (flag) expect(checkbox).toBeChecked();
    else expect(checkbox).not.toBeChecked();
    expect(screen.getByRole('button', { name: /executar agentes/i })).toBeDisabled();
  });

  it('opens the same move dialog from the card modal (RF-02, D12)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b1' }),
      makeBoard({ id: 'b2', prefix: 'SP', name: 'Spec', is_default: false }),
    ]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    renderWithProviders(<LogViewer card={makeCard({ epic_id: null })} onClose={() => {}} />);

    await user.click(screen.getByRole('button', { name: /mover para outro quadro/i }));

    expect(screen.getByRole('heading', { name: 'Mover para outro quadro' })).toBeInTheDocument();
    expect(await screen.findByRole('option', { name: 'Spec' })).toBeInTheDocument();
    expect(screen.getByLabelText('Quadro')).toHaveValue('b2');
  });

  it('hides the move action for archived cards', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ is_archived: true })} onClose={() => {}} />);
    expect(screen.queryByRole('button', { name: /mover para outro quadro/i })).not.toBeInTheDocument();
  });

  it('opens the edit form for an idle Backlog card', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<LogViewer card={makeCard({ epic_id: null })} onClose={() => {}} />);
    await user.click(await screen.findByRole('button', { name: /editar/i }));
    expect(screen.getByRole('heading', { name: 'Editar card' })).toBeInTheDocument();
    expect(screen.getByLabelText(/título/i)).toHaveValue('Setup auth');
  });

  it('lets the card be edited in the board initial column, whatever its key', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(
      makeBoardColumns([{ role: 'free' }, { role: 'initial' }]),
    );
    renderWithProviders(<LogViewer card={makeCard({ column: 'todo', epic_id: null })} onClose={() => {}} />);

    expect(await screen.findByRole('button', { name: /editar/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /excluir/i })).toBeInTheDocument();
  });

  it('does not offer edit in a column named backlog that is no longer the initial one', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(
      makeBoardColumns([{ role: 'free' }, { role: 'initial' }]),
    );
    renderWithProviders(<LogViewer card={makeCard({ column: 'backlog', epic_id: null })} onClose={() => {}} />);

    // The column select only shows once the board columns are loaded: the answer is settled from here on.
    expect(await screen.findByRole('combobox', { name: 'Coluna' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
  });

  it('offers the manual archive in the final column, whatever its key, and not in a column named production', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(
      makeBoardColumns([{}, {}, {}, {}, { role: 'final' }, { role: 'free' }]),
    );
    const { unmount } = renderWithProviders(<LogViewer card={makeCard({ column: 'staging' })} onClose={() => {}} />);
    expect(await screen.findByRole('button', { name: /confirmar deploy e arquivar/i })).toBeInTheDocument();
    unmount();

    renderWithProviders(<LogViewer card={makeCard({ column: 'production' })} onClose={() => {}} />);
    expect(await screen.findByRole('combobox', { name: 'Coluna' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /confirmar deploy e arquivar/i })).not.toBeInTheDocument();
  });

  it('closes only the edit form on Escape, returning the focus to the button that opened it', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const onClose = vi.fn();
    renderWithProviders(<LogViewer card={makeCard({ epic_id: null })} onClose={onClose} />);
    const edit = await screen.findByRole('button', { name: /editar/i });
    await user.click(edit);
    expect(screen.getByLabelText(/título/i)).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('heading', { name: 'Editar card' })).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(edit).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('deletes after confirmation and closes', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const remove = vi.spyOn(api, 'deleteCard').mockResolvedValue(undefined);
    const onClose = vi.fn();
    renderWithProviders(<LogViewer card={makeCard({ epic_id: null })} onClose={onClose} />);

    await user.click(await screen.findByRole('button', { name: /excluir/i }));
    const dialog = screen.getByRole('heading', { name: /excluir card/i }).closest('[role="dialog"]') as HTMLElement;
    expect(within(dialog).getByText(/definitiva/i)).toBeInTheDocument();
    expect(remove).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: /^excluir$/i }));
    expect(remove).toHaveBeenCalledWith('card-1');
    expect(onClose).toHaveBeenCalled();
  });

  it('closes when the card is deleted by someone else', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.board('p1', 'b1'), [makeCard({ epic_id: null })]);
    const onClose = vi.fn();
    renderWithProviders(<LogViewer card={makeCard({ epic_id: null })} onClose={onClose} />, client);

    act(() => client.setQueryData(queryKeys.board('p1', 'b1'), []));
    expect(onClose).toHaveBeenCalled();
  });

  it('hides agentic checkbox, run/retry buttons, and agent chain for epic cards (D3)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const getChain = vi.spyOn(api, 'getCardChain');
    withColumnAgents();

    renderWithProviders(
      <LogViewer card={makeCard({ type: 'epic', column: 'doing', status: 'failed' })} onClose={() => {}} />,
      pipelineClient({ doing: columnAgents }),
    );

    expect(screen.queryByRole('checkbox', { name: 'Execução Agêntica' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /executar agentes/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /tentar novamente/i })).not.toBeInTheDocument();
    expect(getChain).not.toHaveBeenCalled();

    renderWithProviders(
      <LogViewer card={makeCard({ id: 'card-2', type: 'epic', column: 'doing', status: 'idle' })} onClose={() => {}} />,
      pipelineClient({ doing: columnAgents }),
    );

    expect(screen.queryByRole('button', { name: /executar agentes/i })).not.toBeInTheDocument();
  });

  it('shows Closes #XXX as a GitHub link in the header when the project uses GitHub (D6)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);

    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <LogViewer card={makeCard({ github_issue_number: 204 })} onClose={() => {}} />
      </ProjectContext.Provider>,
    );

    const link = screen.getByRole('link', { name: 'Closes #204' });
    expect(link).toHaveAttribute('href', 'https://github.com/acme/demo/issues/204');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('shows Closes #XXX without a link when the project repo is not GitHub (D6)', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);

    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://gitlab.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <LogViewer card={makeCard({ github_issue_number: 99 })} onClose={() => {}} />
      </ProjectContext.Provider>,
    );

    expect(screen.getByText('Closes #99')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Closes #99' })).not.toBeInTheDocument();
  });

  it('omits Closes #XXX in the header when github_issue_number is null', () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);

    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <LogViewer card={makeCard({ github_issue_number: null })} onClose={() => {}} />
      </ProjectContext.Provider>,
    );

    expect(screen.queryByText(/Closes #/)).not.toBeInTheDocument();
  });

  it('calls onKeyChange only when the card key changes in the board cache (D12)', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const onKeyChange = vi.fn();
    const card = makeCard({ id: 'c1', project_id: 'p1', board_id: 'b1', key: 'AD-1', updated_at: '2026-12-01T00:00:00Z' });
    const client = pipelineClient({});
    client.setQueryData(queryKeys.board('p1', 'b1'), [card]);

    renderWithProviders(<LogViewer card={card} onClose={() => {}} onKeyChange={onKeyChange} />, client);
    expect(onKeyChange).not.toHaveBeenCalled();

    // Updating another field without changing `key` does not fire `onKeyChange`.
    act(() => {
      client.setQueryData(queryKeys.board('p1', 'b1'), [{ ...card, updated_at: '2026-12-01T00:01:00Z' }]);
    });
    expect(onKeyChange).not.toHaveBeenCalled();

    // Moving the card to another board changes `key` and notifies the layout.
    const moved = { ...card, board_id: 'b2', key: 'SPEC-4', updated_at: '2026-12-01T00:02:00Z' };
    act(() => {
      client.setQueryData(queryKeys.board('p1', 'b1'), [moved]);
    });
    await waitFor(() => expect(onKeyChange).toHaveBeenCalledWith('SPEC-4', moved));
  });

  describe('column select', () => {
    const card = makeCard({ id: 'c1', project_id: 'p1', board_id: 'b1', key: 'AD-1', column: 'doing', updated_at: '2026-12-01T00:00:00Z' });

    beforeEach(() => {
      vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
      vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    });

    const columnSelect = () => screen.findByRole('combobox', { name: 'Coluna' });
    const dispatchErrorText = 'Você não tem acesso no GitHub a um ou mais repositórios do projeto.';

    /** A move that stays in flight until the test settles it. */
    function deferredMove() {
      let resolve!: (value: TaskCard) => void;
      let reject!: (reason: unknown) => void;
      const promise = new Promise<TaskCard>((res, rej) => {
        resolve = res;
        reject = rej;
      });
      const spy = vi.spyOn(api, 'moveCard').mockReturnValue(promise);
      return { spy, resolve, reject };
    }

    it('lists every active column, with the current one selected and named "Coluna"', async () => {
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      const select = await columnSelect();
      expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Backlog',
        'To Do',
        'Doing',
        'Review',
        'Staging',
        'Production',
      ]);
      expect(select).toHaveValue('doing');
      expect(screen.queryByText('Coluna: Doing')).not.toBeInTheDocument();
    });

    it('keeps the column as text for an archived card, even once the columns loaded', async () => {
      renderWithProviders(
        <LogViewer card={makeCard({ column: 'production', is_archived: true, board_id: 'b1' })} onClose={() => {}} />,
        pipelineClient({}),
      );

      await waitFor(() => expect(api.getBoardColumns).toHaveBeenCalled());
      expect(await screen.findByText('Coluna: Production')).toBeInTheDocument();
      expect(screen.queryByRole('combobox', { name: 'Coluna' })).not.toBeInTheDocument();
    });

    it('shows the column as text while the columns load, then the select', async () => {
      let resolveColumns!: (value: ReturnType<typeof makeBoardColumns>) => void;
      vi.spyOn(api, 'getBoardColumns').mockReturnValue(new Promise((res) => (resolveColumns = res)));
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      expect(screen.getByText('Coluna: Doing')).toBeInTheDocument();
      expect(screen.queryByRole('combobox', { name: 'Coluna' })).not.toBeInTheDocument();

      await act(async () => resolveColumns(makeBoardColumns()));
      expect(await columnSelect()).toHaveValue('doing');
      expect(screen.queryByText('Coluna: Doing')).not.toBeInTheDocument();
    });

    it('does nothing when the current column is chosen again', async () => {
      const move = vi.spyOn(api, 'moveCard');
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      await user.selectOptions(await columnSelect(), 'Doing');

      expect(move).not.toHaveBeenCalled();
    });

    it('moves the card at once, disables the select meanwhile, then toasts and closes the modal', async () => {
      const { spy, resolve } = deferredMove();
      const onClose = vi.fn();
      renderWithProviders(<LogViewer card={card} onClose={onClose} />, pipelineClient({}));

      const select = await columnSelect();
      await user.selectOptions(select, 'Review');

      expect(spy).toHaveBeenCalledExactlyOnceWith('c1', 'review', { force: false });
      await waitFor(() => expect(select).toBeDisabled());
      expect(select).toHaveValue('review');
      expect(onClose).not.toHaveBeenCalled();

      await act(async () => resolve(makeCard({ ...card, column: 'review', status: 'idle' })));

      expect(onClose).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId('toast')).toHaveTextContent('AD-1 movido para Review.');
    });

    it('says the column agents were started when the moved card is running', async () => {
      vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ ...card, column: 'review', status: 'running' }));
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      await user.selectOptions(await columnSelect(), 'Review');

      expect(await screen.findByTestId('toast')).toHaveTextContent('Agentes da coluna acionados.');
    });

    it('names the column by its current name in the toast', async () => {
      vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns([{}, {}, {}, { name: 'Homologação' }]));
      vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ ...card, column: 'review', status: 'idle' }));
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      await user.selectOptions(await columnSelect(), 'Homologação');

      expect(await screen.findByTestId('toast')).toHaveTextContent('AD-1 movido para Homologação.');
    });

    it('announces an archived card and links to Finalizados', async () => {
      vi.spyOn(api, 'moveCard').mockResolvedValue(
        makeCard({ ...card, column: 'production', status: 'success', is_archived: true }),
      );
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, { client: pipelineClient({}), route: '/projects/p1/board' });

      await user.selectOptions(await columnSelect(), 'Production');

      const toast = await screen.findByTestId('toast');
      expect(toast).toHaveTextContent('AD-1 movido para Production e arquivado.');
      expect(within(toast).getByRole('link', { name: 'Ver Finalizados' })).toHaveAttribute('href', '/projects/p1/finished');
    });

    it('keeps the modal open, shows the reason and returns the select to the current column when refused', async () => {
      vi.spyOn(api, 'moveCard').mockRejectedValue(apiError(403, 'repo_access_denied'));
      const onClose = vi.fn();
      const client = pipelineClient({});
      renderWithProviders(<LogViewer card={card} onClose={onClose} />, client);

      const select = await columnSelect();
      await user.selectOptions(select, 'Review');

      expect(await screen.findByRole('alert')).toHaveTextContent(dispatchErrorText);
      expect(select).toHaveValue('doing');
      expect(select).toBeEnabled();
      expect(onClose).not.toHaveBeenCalled();
      expect(screen.queryByTestId('toast')).not.toBeInTheDocument();
    });

    it('clears the previous reason when another move is tried', async () => {
      const move = vi.spyOn(api, 'moveCard').mockRejectedValueOnce(apiError(403, 'repo_access_denied'));
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      const select = await columnSelect();
      await user.selectOptions(select, 'Review');
      expect(await screen.findByRole('alert')).toBeInTheDocument();

      move.mockReturnValue(new Promise(() => {}));
      await user.selectOptions(select, 'Staging');

      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });

    it('asks to interrupt a running agent, disabling the select, and moves with force once confirmed', async () => {
      const move = vi
        .spyOn(api, 'moveCard')
        .mockRejectedValueOnce(apiError(409, 'job_running'))
        .mockResolvedValueOnce(makeCard({ ...card, column: 'review', status: 'idle' }));
      const onClose = vi.fn();
      renderWithProviders(<LogViewer card={card} onClose={onClose} />, pipelineClient({}));

      const select = await columnSelect();
      await user.selectOptions(select, 'Review');

      const dialog = await screen.findByRole('dialog', { name: 'Interromper execução' });
      expect(select).toBeDisabled();
      expect(select).toHaveValue('review');
      expect(onClose).not.toHaveBeenCalled();

      await user.click(within(dialog).getByRole('button', { name: 'Interromper e mover' }));

      await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
      expect(move).toHaveBeenNthCalledWith(2, 'c1', 'review', { force: true });
      expect(screen.getByTestId('toast')).toHaveTextContent('AD-1 movido para Review.');
    });

    it('keeps the card and the modal as they were when the interruption is cancelled', async () => {
      const move = vi.spyOn(api, 'moveCard').mockRejectedValue(apiError(409, 'job_running'));
      const onClose = vi.fn();
      renderWithProviders(<LogViewer card={card} onClose={onClose} />, pipelineClient({}));

      const select = await columnSelect();
      await user.selectOptions(select, 'Review');
      const dialog = await screen.findByRole('dialog', { name: 'Interromper execução' });
      await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));

      expect(screen.queryByRole('dialog', { name: 'Interromper execução' })).not.toBeInTheDocument();
      expect(select).toHaveValue('doing');
      expect(select).toBeEnabled();
      expect(move).toHaveBeenCalledTimes(1);
      expect(onClose).not.toHaveBeenCalled();
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });

    // Firefox and Chrome/Edge on Windows/Linux change a closed select's value on each arrow key and fire `change`;
    // jsdom does not, so the browser's sequence (keydown, then change) is dispatched by hand. Awaited because a move
    // would reach the API only on a later tick.
    async function browseWithArrow(select: HTMLElement, value: string) {
      await act(async () => {
        fireEvent.keyDown(select, { key: 'ArrowDown' });
        fireEvent.change(select, { target: { value } });
      });
    }

    it('does not move while the options are browsed with the arrow keys, and moves with Enter (WCAG 3.2.2)', async () => {
      const move = vi.spyOn(api, 'moveCard').mockReturnValue(new Promise(() => {}));
      const onClose = vi.fn();
      renderWithProviders(<LogViewer card={card} onClose={onClose} />, pipelineClient({}));

      const select = await columnSelect();
      select.focus();
      await browseWithArrow(select, 'review');
      await browseWithArrow(select, 'staging');

      expect(move).not.toHaveBeenCalled();
      expect(select).toHaveValue('staging');
      expect(select).toHaveAccessibleDescription('Pressione Enter para mover');

      // The mutation calls the API on a later tick.
      await act(async () => fireEvent.keyDown(select, { key: 'Enter' }));

      expect(move).toHaveBeenCalledExactlyOnceWith('c1', 'staging', { force: false });
    });

    it('drops the column browsed with the arrow keys when the select loses focus', async () => {
      const move = vi.spyOn(api, 'moveCard');
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      const select = await columnSelect();
      select.focus();
      await browseWithArrow(select, 'review');
      fireEvent.blur(select);

      expect(select).toHaveValue('doing');
      expect(screen.queryByText('Pressione Enter para mover')).not.toBeInTheDocument();
      expect(move).not.toHaveBeenCalled();
    });

    it('moves at once when an option is picked from the list opened with the keyboard and confirmed with Enter', async () => {
      const move = vi.spyOn(api, 'moveCard').mockReturnValue(new Promise(() => {}));
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, pipelineClient({}));

      const select = await columnSelect();
      select.focus();
      fireEvent.keyDown(select, { key: 'ArrowDown', altKey: true });
      fireEvent.keyDown(select, { key: 'Enter' });
      await act(async () => fireEvent.change(select, { target: { value: 'review' } }));

      expect(move).toHaveBeenCalledExactlyOnceWith('c1', 'review', { force: false });
    });

    it('still toasts but does not close again when the modal was closed before the move ended', async () => {
      const { resolve } = deferredMove();
      const onClose = vi.fn();
      function Host() {
        const [open, setOpen] = useState(true);
        return open ? (
          <LogViewer
            card={card}
            onClose={() => {
              onClose();
              setOpen(false);
            }}
          />
        ) : null;
      }
      renderWithProviders(<Host />, pipelineClient({}));

      await user.selectOptions(await columnSelect(), 'Review');
      await user.click(screen.getByRole('button', { name: 'Fechar' }));
      expect(onClose).toHaveBeenCalledTimes(1);

      await act(async () => resolve(makeCard({ ...card, column: 'review', status: 'idle' })));

      expect(screen.getByTestId('toast')).toHaveTextContent('AD-1 movido para Review.');
      expect(onClose).toHaveBeenCalledTimes(1);
    });

    it('reflects a column change pushed by card_updated while the modal is open', async () => {
      const client = pipelineClient({});
      client.setQueryData(queryKeys.board('p1', 'b1'), [card]);
      renderWithProviders(<LogViewer card={card} onClose={() => {}} />, client);
      const select = await columnSelect();
      expect(select).toHaveValue('doing');

      act(() =>
        applyServerEvent(client, 'p1', {
          type: 'CARD_UPDATED',
          card: { ...card, column: 'review', updated_at: '2026-12-01T00:05:00Z' },
        }),
      );

      await waitFor(() => expect(select).toHaveValue('review'));
    });
  });

  describe('follows the cardByKey cache (RF-19)', () => {
    const base = makeCard({ id: 'c1', project_id: 'p1', board_id: 'b1', key: 'AD-1', column: 'doing', updated_at: '2026-12-01T00:00:00Z' });

    beforeEach(() => {
      vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
      vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    });

    const columnSelect = () => screen.findByRole('combobox', { name: 'Coluna' });

    it('shows the column of a card no board lists when its cardByKey entry gets a newer version', async () => {
      const client = pipelineClient({});
      client.setQueryData(queryKeys.cardByKey('p1', 'AD-1'), base);
      renderWithProviders(<LogViewer card={base} onClose={() => {}} />, client);
      const select = await columnSelect();
      expect(select).toHaveValue('doing');

      act(() =>
        applyServerEvent(client, 'p1', {
          type: 'CARD_UPDATED',
          card: { ...base, column: 'review', updated_at: '2026-12-01T00:05:00Z' },
        }),
      );

      await waitFor(() => expect(select).toHaveValue('review'));
    });

    it('ignores a cardByKey entry that is older than the card shown', async () => {
      const client = pipelineClient({});
      const shown = { ...base, updated_at: '2026-12-01T00:10:00Z' };
      renderWithProviders(<LogViewer card={shown} onClose={() => {}} />, client);
      const select = await columnSelect();

      act(() =>
        client.setQueryData(queryKeys.cardByKey('p1', 'AD-1'), { ...base, column: 'review', updated_at: '2026-12-01T00:05:00Z' }),
      );

      expect(select).toHaveValue('doing');
    });

    it('keeps the newest version when the board list and cardByKey disagree', async () => {
      const client = pipelineClient({});
      renderWithProviders(<LogViewer card={base} onClose={() => {}} />, client);
      const select = await columnSelect();

      act(() => {
        client.setQueryData(queryKeys.board('p1', 'b1'), [{ ...base, column: 'staging', updated_at: '2026-12-01T00:03:00Z' }]);
        client.setQueryData(queryKeys.cardByKey('p1', 'AD-1'), { ...base, column: 'review', updated_at: '2026-12-01T00:07:00Z' });
      });

      await waitFor(() => expect(select).toHaveValue('review'));
    });

    it('does not follow the cardByKey entry of another card', async () => {
      const client = pipelineClient({});
      renderWithProviders(<LogViewer card={base} onClose={() => {}} />, client);
      const select = await columnSelect();

      act(() =>
        client.setQueryData(queryKeys.cardByKey('p1', 'AD-2'), {
          ...base,
          id: 'c2',
          key: 'AD-2',
          column: 'review',
          updated_at: '2026-12-01T00:07:00Z',
        }),
      );

      expect(select).toHaveValue('doing');
    });
  });
});

describe('LogViewer links to decisions and requirements (AD-510)', () => {
  const epic = (overrides: Parameters<typeof makeEpic>[0] = {}) =>
    makeEpic({
      id: 'e1',
      decisions: [makeTechDecision('D1', 'Usar OAuth'), makeTechDecision('D2', 'Sessão em cookie')],
      requirement_ids: ['RF-01', 'US-05'],
      removed_decision_keys: ['D7'],
      ...overrides,
    });

  beforeEach(() => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'getCardChain').mockResolvedValue({
      card_id: 'card-1',
      column: 'doing',
      column_name: 'Doing',
      card_status: 'running',
      current_job_id: null,
      resume_step_index: null,
      isolated_step_index: null,
      steps: [],
    });
  });

  it('shows a removed decision as history with the removida seal', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(epic());
    renderWithProviders(<LogViewer card={makeCard({ decision_keys: ['D1', 'D7'] })} onClose={() => {}} />);

    const group = await screen.findByRole('group', { name: 'Rastreabilidade' });
    await waitFor(() => expect(group).toHaveTextContent('D7 removida'));
    expect(within(group).queryByRole('link', { name: 'D7' })).not.toBeInTheDocument();
    expect(within(group).getByRole('link', { name: 'D1' })).toBeInTheDocument();
  });

  it('edits only the links of a card whose agent is running, in any column', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(epic());
    const update = vi
      .spyOn(api, 'updateCard')
      .mockResolvedValue(makeCard({ column: 'doing', status: 'running', decision_keys: ['D1', 'D2'] }));
    renderWithProviders(
      <LogViewer card={makeCard({ column: 'doing', status: 'running', decision_keys: ['D1'] })} onClose={() => {}} />,
    );

    await user.click(await screen.findByRole('button', { name: 'Editar vínculos' }));
    expect(screen.getByRole('button', { name: 'Salvar vínculos' })).toBeDisabled();
    await user.click(screen.getByRole('checkbox', { name: 'D2 · Sessão em cookie' }));
    await user.click(screen.getByRole('button', { name: 'Salvar vínculos' }));

    // Nothing but the links travels, so the server edits them without touching the job.
    expect(update).toHaveBeenCalledExactlyOnceWith('card-1', { decision_keys: ['D1', 'D2'] });
    await waitFor(() => expect(screen.queryByRole('group', { name: 'Editar vínculos do card' })).not.toBeInTheDocument());
    expect(screen.getByRole('group', { name: 'Rastreabilidade' })).toHaveTextContent('D2');
  });

  it('shows the server refusal and keeps the editor open', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(epic());
    vi.spyOn(api, 'updateCard').mockRejectedValue(apiError(422, 'Decisão técnica desconhecida neste épico: D2'));
    renderWithProviders(<LogViewer card={makeCard({ column: 'doing' })} onClose={() => {}} />);

    await user.click(await screen.findByRole('button', { name: 'Editar vínculos' }));
    await user.click(screen.getByRole('checkbox', { name: 'US-05' }));
    await user.click(screen.getByRole('button', { name: 'Salvar vínculos' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/desconhecida/);
    expect(screen.getByRole('group', { name: 'Editar vínculos do card' })).toBeInTheDocument();
  });

  it.each([
    ['an archived card', makeCard({ is_archived: true, column: 'production' }), epic()],
    ['the epic controller card', makeCard({ type: 'epic' }), epic()],
    ['a completed epic', makeCard(), epic({ status: 'completed' })],
    ['an archived epic', makeCard(), epic({ archived_at: '2026-11-01T10:00:00Z' })],
    ['a standalone card', makeCard({ epic_id: null }), epic()],
  ])('offers no editor for %s', async (_name, card, epicRead) => {
    const getEpic = vi.spyOn(api, 'getEpic').mockResolvedValue(epicRead);
    renderWithProviders(<LogViewer card={card} onClose={() => {}} />);

    await screen.findByRole('heading', { name: new RegExp(card.title) });
    if (card.epic_id) {
      await waitFor(() => expect(getEpic).toHaveBeenCalled());
      // The epic arrived: only the rules of the editor keep it away.
      await act(async () => {
        await getEpic.mock.results[0]!.value;
      });
    }
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Editar vínculos' })).not.toBeInTheDocument());
  });
});
