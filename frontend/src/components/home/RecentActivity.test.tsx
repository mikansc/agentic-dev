import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { RecentActivity } from './RecentActivity';
import type { ActivityItem } from '../../types/api';

function item(overrides: Partial<ActivityItem> = {}): ActivityItem {
  return {
    id: 'a1',
    project_id: 'p1',
    project_name: 'Demo',
    kind: 'card',
    state: 'running',
    title: 'Add login endpoint',
    updated_at: '2026-12-09T14:00:00Z',
    ...overrides,
  };
}

describe('RecentActivity', () => {
  it('lists items and links each to its project', () => {
    renderWithProviders(
      <RecentActivity
        items={[
          item({ id: 'a1', project_id: 'p1', title: 'Add login endpoint', state: 'running' }),
          item({ id: 'a2', project_id: 'p2', title: 'Fix timeout', state: 'failed' }),
        ]}
      />,
      { route: '/' },
    );
    expect(screen.getByText('Add login endpoint')).toBeInTheDocument();
    expect(screen.getByText('Fix timeout')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Add login endpoint/ })).toHaveAttribute('href', '/projects/p1/board');
    expect(screen.getByRole('link', { name: /Fix timeout/ })).toHaveAttribute('href', '/projects/p2/board');
    expect(screen.getByText('Em execução')).toBeInTheDocument();
    expect(screen.getByText('Falhou')).toBeInTheDocument();
  });

  it('shows an empty state with no activity', () => {
    renderWithProviders(<RecentActivity items={[]} />, { route: '/' });
    expect(screen.getByText('Sem atividade recente')).toBeInTheDocument();
  });
});
