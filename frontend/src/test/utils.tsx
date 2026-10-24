import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../styles/theme';
import type { Agent, AgentRun, DeliverySummary, Pipeline, TaskCard } from '../types/api';

export function renderWithProviders(ui: ReactElement, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ThemeProvider theme={theme}>{ui}</ThemeProvider>
      </QueryClientProvider>,
    ),
  };
}

export function makeCard(overrides: Partial<TaskCard> = {}): TaskCard {
  return {
    id: 'card-1',
    project_id: 'p1',
    delivery_id: 'd1',
    title: 'Setup auth',
    description: '',
    column: 'backlog',
    position: 0,
    status: 'idle',
    branch_name: null,
    commit_hash: null,
    last_summary: null,
    last_error: null,
    current_job_id: null,
    is_archived: false,
    archived_at: null,
    created_at: '2026-10-23T00:00:00Z',
    updated_at: '2026-10-23T00:00:00Z',
    ...overrides,
  };
}

export function emptyPipeline(): Pipeline {
  const col = { steps: [], auto_advance: false };
  return {
    phases: { discovery: [], technical_studies: [], technical_decisions: [], task_breakdown: [], execution: [] },
    columns: { backlog: col, todo: col, doing: col, review: col, staging: col, production: col },
  };
}

export function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    id: 'agent-1',
    project_id: 'p1',
    name: 'Reviewer',
    description: '',
    model: 'claude-sonnet-5-5',
    prompt: 'Review the diff',
    skills: ['review'],
    command: null,
    can_write: false,
    version: 1,
    usage_count: 0,
    created_at: '2026-10-24T00:00:00Z',
    updated_at: '2026-10-24T00:00:00Z',
    ...overrides,
  };
}

export function makeRun(overrides: Partial<AgentRun> = {}): AgentRun {
  return {
    id: 'run-1',
    job_id: 'job-1',
    card_id: 'card-1',
    delivery_id: null,
    scope: 'column',
    target: 'review',
    step_index: 0,
    agent_id: 'agent-1',
    agent_snapshot: {
      name: 'Reviewer',
      model: null,
      prompt: 'Review',
      skills: ['review'],
      command: null,
      can_write: false,
      version: 1,
    },
    chained_input: null,
    output: '',
    skills_called: [],
    warnings: [],
    status: 'pending',
    error: null,
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

export function makeDelivery(overrides: Partial<DeliverySummary> = {}): DeliverySummary {
  return {
    id: 'd1',
    project_id: 'p1',
    title: 'Autenticação via GitHub',
    objective: 'Login com GitHub',
    phase: 'discovery',
    archived_at: null,
    archived_by: null,
    archive_reason: null,
    created_at: '2026-10-20T10:00:00Z',
    updated_at: '2026-10-20T10:00:00Z',
    ...overrides,
  };
}
