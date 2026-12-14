import { screen, within } from '@testing-library/react';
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
    const running = screen.getByRole('link', { name: /Add login endpoint/ });
    const failed = screen.getByRole('link', { name: /Fix timeout/ });
    expect(running).toHaveAttribute('href', '/projects/p1/board');
    expect(failed).toHaveAttribute('href', '/projects/p2/board');
    // The whole row is the link, so the state badge stays inside it.
    expect(within(running).getByText('Em execução')).toBeInTheDocument();
    expect(within(failed).getByText('Falhou')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
  });

  it('shows an empty state with no activity', () => {
    renderWithProviders(<RecentActivity items={[]} />, { route: '/' });
    expect(screen.getByText('Sem atividade recente')).toBeInTheDocument();
  });
});
