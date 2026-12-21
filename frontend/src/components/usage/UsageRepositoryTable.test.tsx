import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import type { UsageRepositoryRow } from '../../types/api';
import { PROJECT_LEVEL_LABEL, UsageRepositoryTable } from './UsageRepositoryTable';

const ROWS: UsageRepositoryRow[] = [
  {
    repository_id: 'repo-1',
    label: 'api',
    project_id: 'p1',
    project_name: 'Demo',
    unlinked: false,
    cost_usd: 2.5,
    tokens: { input: 100, output: 200, cache_read: 0, cache_write: 0, total: 300 },
    runs: 4,
    no_data_runs: 1,
  },
  {
    repository_id: 'repo-2',
    label: 'web',
    project_id: 'p1',
    project_name: 'Demo',
    unlinked: true,
    cost_usd: 1.0,
    tokens: { input: 50, output: 50, cache_read: 0, cache_write: 0, total: 100 },
    runs: 2,
    no_data_runs: 0,
  },
  {
    repository_id: null,
    label: null,
    project_id: null,
    project_name: null,
    unlinked: false,
    cost_usd: 0.5,
    tokens: { input: 20, output: 30, cache_read: 0, cache_write: 0, total: 50 },
    runs: 1,
    no_data_runs: 0,
  },
];

describe('UsageRepositoryTable', () => {
  it('renders repository rows, unlinked badge and project-level planning row', () => {
    renderWithProviders(<UsageRepositoryTable rows={ROWS} />);
    expect(screen.getByRole('region', { name: 'Consumo por repositório' })).toBeInTheDocument();
    expect(screen.getByText('api')).toBeInTheDocument();
    expect(screen.getByText('web')).toBeInTheDocument();
    expect(screen.getByText('Desvinculado')).toBeInTheDocument();
    expect(screen.getByText(PROJECT_LEVEL_LABEL)).toBeInTheDocument();
    expect(screen.getByText('(1 sem dados)')).toBeInTheDocument();
  });
});
