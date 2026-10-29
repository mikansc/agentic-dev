import type { UsageAgentRow, UsageSummary } from '../types/api';

const tokens = (total: number) => ({ input: total / 4, output: total / 4, cache_read: total / 4, cache_write: total / 4, total });

export function makeUsageAgent(overrides: Partial<UsageAgentRow> = {}): UsageAgentRow {
  return {
    key: 'a1',
    agent_id: 'a1',
    name: 'Implementer',
    project_id: 'p1',
    project_name: 'Alpha',
    deleted: false,
    cost_usd: 7.1,
    tokens: tokens(4000),
    runs: 40,
    avg_cost_per_run: 0.1775,
    avg_duration_ms: 61234,
    avg_num_turns: 7.2,
    no_data_runs: 0,
    versions: [
      { version: 3, runs: 25, avg_cost_per_run: 0.16 },
      { version: 2, runs: 15, avg_cost_per_run: 0.21 },
    ],
    ...overrides,
  };
}

export function makeUsageSummary(overrides: Partial<UsageSummary> = {}): UsageSummary {
  return {
    data_since: '2026-10-02T13:02:11Z',
    range: { from: '2026-10-01', to: '2026-10-30', tz: 'America/Sao_Paulo', granularity: 'day' },
    totals: {
      cost_usd: 12.84,
      tokens: { input: 120000, output: 340000, cache_read: 8_500_000, cache_write: 910_000, total: 9_870_000 },
      runs: 142,
      runs_with_cost: 139,
      avg_cost_per_run: 0.0924,
      no_data_runs: 0,
    },
    series: { series_keys: ['a1'], buckets: [{ start: '2026-10-01', cost_usd: { a1: 1 }, tokens: { a1: 100 } }] },
    agents: [makeUsageAgent()],
    models: [{ model: 'claude-opus-5-5', cost_usd: 11.9, tokens: tokens(9_000_000) }],
    ...overrides,
  };
}
