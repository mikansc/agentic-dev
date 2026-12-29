import type { AgentCall, AgentCallDetail, AgentCallGroup, AgentCallPage, AgentCallStep, HandoffMetricsRead, OriginBucket, OriginSplit, OriginTotals, UsageAgentRow, UsageSummary } from '../types/api';

const tokens = (total: number) => ({ input: total / 4, output: total / 4, cache_read: total / 4, cache_write: total / 4, total });

/** The per-origin split of an agent row or group: main and subagent identified, nothing unidentified. */
export function makeOriginTotals(overrides: Partial<OriginTotals> = {}): OriginTotals {
  return {
    main: tokens(3000),
    subagent: tokens(1000),
    unidentified: tokens(0),
    unidentified_calls: 0,
    partial_calls: 0,
    ...overrides,
  };
}

export function makeUsageAgent(overrides: Partial<UsageAgentRow> = {}): UsageAgentRow {
  return {
    key: 'a1',
    agent_id: 'a1',
    name: 'Implementer',
    project_id: 'p1',
    project_name: 'Alpha',
    is_global: false,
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
    origin_split: null,
    ...overrides,
  };
}

export function makeHandoffMetrics(overrides: Partial<HandoffMetricsRead> = {}): HandoffMetricsRead {
  return {
    range: { from: '2026-10-01', to: '2026-10-30', tz: 'America/Sao_Paulo', granularity: 'day' },
    columns: [],
    steps: [],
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
    origin_since: null,
    ...overrides,
  };
}

export function makeAgentCall(overrides: Partial<AgentCall> = {}): AgentCall {
  return {
    id: 'c1',
    agent_run_id: 'r1',
    discover_turn_id: null,
    retry_of_run_id: null,
    source: 'card',
    agent_id: 'a1',
    agent_name: 'Implementer',
    agent_version: 3,
    stage_kind: 'column',
    stage_key: 'doing',
    stage_label: 'Doing',
    run_status: 'success',
    occurred_at: '2026-10-20T14:05:00Z',
    state: 'complete',
    tokens: tokens(4000),
    cost_usd: 0.42,
    duration_ms: 61234,
    num_turns: 7,
    output_chars: 1200,
    output_kind: 'text',
    tool_signature: 'Bash×3',
    steps_reported: true,
    steps_count: 2,
    mechanical_steps: 1,
    tool_call_count: 3,
    ...overrides,
  };
}

export function makeAgentCallPage(overrides: Partial<AgentCallPage> = {}): AgentCallPage {
  const items = overrides.items ?? [makeAgentCall()];
  return { items, total: items.length, limit: 50, offset: 0, steps_since: '2026-10-02T13:02:11Z', ...overrides };
}

export function makeAgentCallStep(overrides: Partial<AgentCallStep> = {}): AgentCallStep {
  return {
    position: 0,
    model: 'claude-opus-5-5',
    tokens: tokens(1000),
    text_chars: 320,
    tools: [{ name: 'Bash', target: 'git commit' }],
    origin: 'main',
    tokens_reported: true,
    ...overrides,
  };
}

export function makeOriginBucket(steps: number, total = 0): OriginBucket {
  return { steps, tokens: tokens(total) };
}

/** A call whose every step has an origin: both buckets are set, even the one with no steps. */
export function makeOriginSplit(overrides: Partial<OriginSplit> = {}): OriginSplit {
  return {
    reported: true,
    partial: false,
    main: makeOriginBucket(2, 8000),
    subagent: makeOriginBucket(0),
    unidentified: null,
    ...overrides,
  };
}

export function makeAgentCallDetail(overrides: Partial<AgentCallDetail> = {}): AgentCallDetail {
  return {
    ...makeAgentCall(),
    models: [
      {
        model: 'claude-opus-5-5',
        input_tokens: 1000,
        output_tokens: 1000,
        cache_read_tokens: 1000,
        cache_write_tokens: 1000,
        cost_usd: 0.42,
      },
    ],
    steps: [makeAgentCallStep(), makeAgentCallStep({ position: 1, tools: [{ name: 'Read', target: 'src/app.ts' }] })],
    origin_split: makeOriginSplit(),
    ...overrides,
  };
}

export function makeAgentCallGroup(overrides: Partial<AgentCallGroup> = {}): AgentCallGroup {
  return {
    stage_kind: 'column',
    stage_key: 'doing',
    stage_label: 'Doing',
    agent_id: 'a1',
    agent_name: 'Implementer',
    deleted: false,
    calls: 12,
    cost_usd: 3.6,
    avg_cost_usd: 0.4,
    calls_without_cost: 3,
    tokens: tokens(48000),
    top_signatures: [
      { tool_signature: 'Bash×3', calls: 7 },
      { tool_signature: 'Read×2 Edit', calls: 3 },
    ],
    wasted_tokens: 9000,
    signals: [
      { key: 'mechanical_steps', label: 'Passos mecânicos', active: true, value: 0.7, threshold: 0.6, lever: 'Trocar por um script' },
      { key: 'inflated_context', label: 'Contexto inflado', active: false, value: 1200, threshold: 5000, lever: 'Reduzir o contexto' },
    ],
    triage: null,
    agent_changed: false,
    origin_split: null,
    ...overrides,
  };
}
