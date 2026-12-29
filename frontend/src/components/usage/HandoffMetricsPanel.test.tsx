import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeHandoffMetrics } from '../../test/usage';
import { renderWithProviders } from '../../test/utils';
import { HandoffMetricsPanel } from './HandoffMetricsPanel';

const QUERY = { from: '2026-12-01', to: '2026-12-29', tz: 'UTC', project_id: 'p1' };

describe('HandoffMetricsPanel', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows warning counters and compares pre/post rollout chars by column and step', async () => {
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(
      makeHandoffMetrics({
        steps: [
          {
            board_id: 'b1',
            column_key: 'doing',
            column_name: 'Doing',
            step_index: 0,
            executions: 4,
            failures: 1,
            failures_per_100: 25,
            rework: 1,
            rework_per_card: 0.5,
            agents: [
              { agent_id: 'a1', agent_name: 'Coder', agent_version: 1, runs: 2 },
              { agent_id: 'a2', agent_name: 'Coder Copy', agent_version: 2, runs: 2 },
            ],
            consumed_versions: [
              { handoff_id: 'h1', agent_name: 'Planner', agent_version: 1, seq: 1, column_key: 'todo', count: 3 },
            ],
            pre_rollout_chars: { samples: 2, median: 500, p90: 700, max: 700 },
            post_rollout_chars: { samples: 2, median: 220, p90: 300, max: 300 },
            missing_input_warnings: 2,
            extras_truncated: 3,
            handoff_invalid: 1,
            handoff_recoveries: 4,
          },
        ],
      }),
    );

    renderWithProviders(<HandoffMetricsPanel query={QUERY} />);

    const region = screen.getByRole('region', { name: 'Métricas por coluna e passo' });
    expect(await within(region).findByText('Avisos de entrada ausente: 2')).toBeInTheDocument();
    expect(within(region).getByText('Cortes de extras: 3')).toBeInTheDocument();
    expect(within(region).getByText('HANDOFF_INVALID: 1')).toBeInTheDocument();
    expect(within(region).getByText('Recuperações: 4')).toBeInTheDocument();
    expect(within(region).getByText('Doing · passo 1')).toBeInTheDocument();
    expect(within(region).getByText('500 / 700 (2)')).toBeInTheDocument();
    expect(within(region).getByText('220 / 300 (2)')).toBeInTheDocument();
    expect(within(region).getByText('Coder v1 (2), Coder Copy v2 (2)')).toBeInTheDocument();
    expect(within(region).getByText('1 (3×)')).toBeInTheDocument();
  });

  it('shows an error alert when the request fails', async () => {
    vi.spyOn(api, 'getHandoffMetrics').mockRejectedValue(new Error('network error'));

    renderWithProviders(<HandoffMetricsPanel query={QUERY} />);

    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });

  it('shows an empty message when there are no step executions', async () => {
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());

    renderWithProviders(<HandoffMetricsPanel query={QUERY} />);

    expect(await screen.findByText('Nenhuma execução de coluna neste período.')).toBeInTheDocument();
  });
});
