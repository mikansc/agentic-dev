import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../styles/theme';
import type { Pipeline, TaskCard } from '../types/api';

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
  const col = { agents: [], auto_advance: false };
  return {
    phases: { discovery: [], technical_studies: [], technical_decisions: [], task_breakdown: [], execution: [] },
    columns: { backlog: col, todo: col, doing: col, review: col, staging: col, production: col },
  };
}
