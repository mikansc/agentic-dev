import { act, screen, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyServerEvent } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeCard, makeRun } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CardChain as Chain, ChainStep } from '../../types/api';
import { CardChain } from './CardChain';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function step(overrides: Partial<ChainStep> = {}): ChainStep {
  const index = overrides.step_index ?? 0;
  return {
    step_index: index,
    agent_id: `agent-${index}`,
    agent: { name: `Agent ${index}`, model: null, skills: [], can_write: false },
    agent_version: 1,
    latest_run: null,
    status: 'not_run',
    can_restart: false,
    can_stop: false,
    can_run: false,
    restart_blocked_reason: 'previous_step_not_done',
    run_blocked_reason: 'step_not_runnable',
    ...overrides,
  };
}

function chain(steps: ChainStep[], overrides: Partial<Chain> = {}): Chain {
  return {
    card_id: 'card-1',
    column: 'doing',
    column_name: 'Doing',
    card_status: 'failed',
    current_job_id: null,
    resume_step_index: null,
    isolated_step_index: null,
    steps,
    ...overrides,
  };
}

function conflict(detail: string, code: string): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status: 409,
    statusText: '',
    headers: {},
    config,
    data: { detail, code },
  });
}

const FAILED_AT_SECOND = [
  step({ step_index: 0, agent: { name: 'Planner', model: null, skills: [], can_write: false }, status: 'success', can_restart: true, restart_blocked_reason: null }),
  step({ step_index: 1, agent: { name: 'Coder', model: null, skills: [], can_write: true }, status: 'failed', can_restart: true, restart_blocked_reason: null }),
  step({ step_index: 2, agent: { name: 'Reviewer', model: null, skills: [], can_write: false }, status: 'skipped' }),
];

describe('CardChain', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('links the agent name to its edit page and keeps the run actions (D9)', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([step({ step_index: 0, agent_id: '0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f', agent: { name: 'Planner', model: null, skills: [], can_write: false }, agent_version: 3, status: 'success', can_restart: true, restart_blocked_reason: null })]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    const row = await screen.findByTestId('chain-step-0');
    expect(within(row).getByRole('link', { name: 'Editar agente Planner' })).toHaveAttribute(
      'href',
      '/projects/p1/settings/agents?agent=0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f',
    );
    expect(within(row).getByText('v3')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Reiniciar agente' })).toBeInTheDocument();
  });

  it('shows the agent name as plain text when the id is not a valid UUID', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(chain([step({ step_index: 0, agent_id: 'agent-0' })]));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    const row = await screen.findByTestId('chain-step-0');
    expect(within(row).getByText('Agent 0')).toBeInTheDocument();
    expect(within(row).queryByRole('link')).not.toBeInTheDocument();
  });

  it('keeps the link in read-only mode (Finalizados) without action buttons', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([step({ step_index: 0, agent_id: '0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f', status: 'success', can_restart: true, restart_blocked_reason: null })]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" readOnly />);
    const row = await screen.findByTestId('chain-step-0');
    expect(within(row).getByRole('link', { name: 'Editar agente Agent 0' })).toHaveAttribute(
      'href',
      '/projects/p1/settings/agents?agent=0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f',
    );
    expect(within(row).queryByRole('button')).not.toBeInTheDocument();
  });

  it('shows the manifest warnings of each step', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([
        step({ step_index: 0, warnings: [{ code: 'command_without_prompt', message: 'Comando sem {prompt} no passo 1.' }] }),
        step({ step_index: 1 }),
      ]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    const first = await screen.findByTestId('chain-step-0');
    expect(within(first).getByText('Comando sem {prompt} no passo 1.')).toBeInTheDocument();
    expect(within(screen.getByTestId('chain-step-1')).queryByText(/prompt/)).not.toBeInTheDocument();
  });

  it('shows the manifest summary of each agent (read, scope, produce and extras)', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([
        step({
          step_index: 0,
          agent: {
            name: 'Coder',
            model: null,
            skills: [],
            can_write: true,
            context_manifest: {
              schema_version: 1,
              read: {
                card: true,
                epic: false,
                scope: true,
                source: 'previous_step',
                default_fields: ['summary'],
                extras: ['checklist'],
              },
              produce: {
                default_fields: ['summary', 'decisions'],
                extras: [{ key: 'diff_notes', description: 'Notas', max_chars: 500 }],
              },
            },
          },
        }),
      ]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    const first = await screen.findByTestId('chain-step-0');
    expect(
      within(first).getByText(
        'Lê: card · escopo · resumo (passo anterior) · extras: checklist | Entrega: resumo, decisões, extra: diff_notes',
      ),
    ).toBeInTheDocument();
  });

  it('shows only "Parar agente" on the running step and stops it', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain(
        [
          step({
            step_index: 0,
            status: 'running',
            can_stop: true,
            can_run: true,
            run_blocked_reason: null,
            can_restart: true,
            restart_blocked_reason: null,
          }),
          step({ step_index: 1, status: 'pending', restart_blocked_reason: 'card_busy' }),
        ],
        { card_status: 'running', current_job_id: 'job-1' },
      ),
    );
    const stop = vi.spyOn(api, 'stopCardStep').mockResolvedValue(makeCard({ status: 'cancelled' }));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const running = await screen.findByTestId('chain-step-0');
    const button = within(running).getByRole('button', { name: 'Parar agente' });
    expect(button).toHaveAttribute('title', 'Parar agente');
    expect(within(running).queryByRole('button', { name: 'Executar agente' })).not.toBeInTheDocument();
    expect(within(running).queryByRole('button', { name: 'Reiniciar agente' })).not.toBeInTheDocument();
    expect(within(screen.getByTestId('chain-step-1')).queryByRole('button')).not.toBeInTheDocument();

    await user.click(button);
    expect(stop).toHaveBeenCalledWith('card-1', 0, 'agent-0');
  });

  it('restarts a failed step and hides actions on blocked ones', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(chain(FAILED_AT_SECOND));
    const restart = vi.spyOn(api, 'restartCardStep').mockResolvedValue(makeCard({ status: 'running' }));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const failed = await screen.findByTestId('chain-step-1');
    expect(within(failed).getByText('Falhou')).toBeInTheDocument();
    expect(within(failed).getByText('Coder')).toBeInTheDocument();
    expect(within(failed).queryByRole('button', { name: 'Parar agente' })).not.toBeInTheDocument();
    expect(within(failed).queryByRole('button', { name: 'Executar agente' })).not.toBeInTheDocument();
    expect(within(screen.getByTestId('chain-step-2')).queryByRole('button')).not.toBeInTheDocument();
    expect(within(screen.getByTestId('chain-step-2')).getByText('Não executado')).toBeInTheDocument();

    const button = within(failed).getByRole('button', { name: 'Reiniciar agente' });
    expect(button).toHaveAttribute('title', 'Reiniciar agente');
    await user.click(button);
    expect(restart).toHaveBeenCalledWith('card-1', 1, 'agent-1');
  });

  it('offers restart on a single failed agent', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([step({ status: 'failed', can_restart: true, restart_blocked_reason: null })]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    expect(await screen.findByRole('button', { name: 'Reiniciar agente' })).toBeEnabled();
  });

  it.each(['success', 'failed'] as const)(
    'shows only restart on a %s step that can restart (CA-02)',
    async (status) => {
      vi.spyOn(api, 'getCardChain').mockResolvedValue(
        chain([step({ status, can_restart: true, restart_blocked_reason: null })]),
      );
      renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

      const item = await screen.findByTestId('chain-step-0');
      expect(within(item).getByRole('button', { name: 'Reiniciar agente' })).toBeInTheDocument();
      expect(within(item).queryByRole('button', { name: 'Executar agente' })).not.toBeInTheDocument();
      expect(within(item).queryByRole('button', { name: 'Parar agente' })).not.toBeInTheDocument();
    },
  );

  it.each(['not_run', 'skipped', 'cancelled'] as const)(
    'shows only Play on a %s step that can run and runs only that step',
    async (status) => {
      vi.spyOn(api, 'getCardChain').mockResolvedValue(
        chain([
          step({
            status,
            can_run: true,
            run_blocked_reason: null,
            can_restart: true,
            restart_blocked_reason: null,
          }),
        ]),
      );
      const runStep = vi.spyOn(api, 'runCardStep').mockResolvedValue(makeCard({ status: 'running' }));
      renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

      const item = await screen.findByTestId('chain-step-0');
      const button = within(item).getByRole('button', { name: 'Executar agente' });
      expect(button).toHaveAttribute('title', 'Executar agente');
      expect(within(item).queryByRole('button', { name: 'Parar agente' })).not.toBeInTheDocument();
      expect(within(item).queryByRole('button', { name: 'Reiniciar agente' })).not.toBeInTheDocument();

      await user.click(button);
      expect(runStep).toHaveBeenCalledWith('card-1', 0, 'agent-0');
    },
  );

  it('offers Play on an idle card whose agents never ran (CA-03)', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain(
        [
          step({ step_index: 0, can_run: true, run_blocked_reason: null, restart_blocked_reason: 'card_not_restartable' }),
          step({ step_index: 1, can_run: true, run_blocked_reason: null, restart_blocked_reason: 'card_not_restartable' }),
        ],
        { card_status: 'idle' },
      ),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    expect(await screen.findAllByRole('button', { name: 'Executar agente' })).toHaveLength(2);
    expect(screen.getAllByText('Não executado')).toHaveLength(2);
    expect(screen.queryByRole('button', { name: 'Reiniciar agente' })).not.toBeInTheDocument();
  });

  it.each(['cancelled', 'not_run', 'skipped'] as const)(
    'never offers restart on a %s step, even when the API allows it (D12)',
    async (status) => {
      vi.spyOn(api, 'getCardChain').mockResolvedValue(
        chain([step({ status, can_restart: true, restart_blocked_reason: null })]),
      );
      renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

      const item = await screen.findByTestId('chain-step-0');
      expect(within(item).queryByRole('button', { name: 'Reiniciar agente' })).not.toBeInTheDocument();
      expect(within(item).queryByRole('button')).not.toBeInTheDocument();
    },
  );

  it('disables Play while the isolated run request is pending', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([step({ can_run: true, run_blocked_reason: null })]),
    );
    const runStep = vi.spyOn(api, 'runCardStep').mockReturnValue(new Promise(() => {}));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const button = await screen.findByRole('button', { name: 'Executar agente' });
    await user.click(button);
    expect(button).toBeDisabled();
    await user.click(button);
    expect(runStep).toHaveBeenCalledTimes(1);
  });

  it('disables the actions while a request is pending', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(chain(FAILED_AT_SECOND));
    const restart = vi.spyOn(api, 'restartCardStep').mockReturnValue(new Promise(() => {}));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const [first, second] = await screen.findAllByRole('button', { name: 'Reiniciar agente' });
    await user.click(second!);
    expect(second).toBeDisabled();
    expect(first).toBeDisabled();
    await user.click(second!);
    expect(restart).toHaveBeenCalledTimes(1);
  });

  it('shows the server message of a conflict and reloads the chain', async () => {
    const load = vi.spyOn(api, 'getCardChain').mockResolvedValue(chain(FAILED_AT_SECOND));
    const message = 'A cadeia da coluna mudou desde a última leitura.';
    vi.spyOn(api, 'restartCardStep').mockRejectedValue(conflict(message, 'chain_changed'));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const [, coder] = await screen.findAllByRole('button', { name: 'Reiniciar agente' });
    await user.click(coder!);
    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(load.mock.calls.length).toBeGreaterThan(1);
  });

  it('explains where a queued restart resumes', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain(FAILED_AT_SECOND, { card_status: 'queued', resume_step_index: 1 }),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    expect(await screen.findByText('Na fila: retoma a partir de Coder quando o runner conectar.')).toBeInTheDocument();
  });

  it.each(['queued', 'waiting_slot', 'waiting_clone'] as const)(
    'explains that the isolated agent waits for the runner in %s',
    async (card_status) => {
      vi.spyOn(api, 'getCardChain').mockResolvedValue(
        chain(FAILED_AT_SECOND, { card_status, isolated_step_index: 1 }),
      );
      renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
      expect(await screen.findByText('O agente 2 executa quando o runner conectar')).toBeInTheDocument();
    },
  );

  it('shows the isolated queue note beside a queued resume note', async () => {
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain(FAILED_AT_SECOND, {
        card_status: 'queued',
        resume_step_index: 0,
        isolated_step_index: 1,
      }),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    expect(await screen.findByText('Na fila: retoma a partir de Planner quando o runner conectar.')).toBeInTheDocument();
    expect(screen.getByText('O agente 2 executa quando o runner conectar')).toBeInTheDocument();
  });

  it('hides the isolated queue note when the card is not waiting or has no isolated step', async () => {
    const load = vi.spyOn(api, 'getCardChain').mockResolvedValueOnce(
      chain(FAILED_AT_SECOND, { card_status: 'running', current_job_id: 'job-1', isolated_step_index: 1 }),
    );
    const { unmount } = renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    await screen.findByTestId('chain-step-0');
    expect(screen.queryByText(/executa quando o runner conectar/)).not.toBeInTheDocument();
    unmount();

    load.mockResolvedValue(chain(FAILED_AT_SECOND, { card_status: 'queued', isolated_step_index: null }));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    await screen.findByTestId('chain-step-0');
    expect(screen.queryByText(/executa quando o runner conectar/)).not.toBeInTheDocument();
  });

  it('renders nothing for a column without agents', async () => {
    const load = vi.spyOn(api, 'getCardChain').mockResolvedValue(chain([]));
    const { container } = renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    await vi.waitFor(() => expect(load).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it('refreshes the versions when the agents change', async () => {
    const run = makeRun({ step_index: 0, status: 'cancelled' });
    vi.spyOn(api, 'getCardChain')
      .mockResolvedValueOnce(chain([step({ status: 'cancelled', latest_run: run, can_restart: true })]))
      .mockResolvedValue(chain([step({ status: 'cancelled', latest_run: run, can_restart: true, agent_version: 2 })]));
    const { client } = renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);
    expect(await screen.findByText('v1')).toBeInTheDocument();

    act(() => applyServerEvent(client, 'p1', { type: 'AGENTS_CHANGED', project_id: 'p1' }));
    expect(await screen.findByText('v2')).toBeInTheDocument();
    expect(screen.getByText('última execução: v1')).toHaveAttribute('title', 'O próximo reinício usará a versão atual');
  });

  it('does not render any fallback badge or notice in the chain view (D8)', async () => {
    const run = makeRun({
      step_index: 0,
      status: 'success',
      fallback: {
        status: 'success',
        reason_code: 'quota_or_rate_limit',
        reason_summary: 'Cota esgotada',
        model: 'gpt-5',
        title: 'GPT-5',
        primary_model: 'claude-sonnet-4',
      },
    });
    vi.spyOn(api, 'getCardChain').mockResolvedValue(
      chain([step({ step_index: 0, status: 'success', latest_run: run, can_restart: true })]),
    );
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const item = await screen.findByTestId('chain-step-0');
    expect(within(item).queryByTestId('fallback-notice')).not.toBeInTheDocument();
    expect(within(item).queryByText(/fallback/i)).not.toBeInTheDocument();
    expect(within(item).queryByText(/tentativa principal/i)).not.toBeInTheDocument();
  });
});
