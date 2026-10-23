import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { emptyPipeline, makeCard, renderWithProviders } from '../../test/utils';
import { Board } from './Board';

describe('Board', () => {
  it('renders the six fixed columns with their cards', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([
      makeCard({ id: 'a', title: 'Model', column: 'backlog' }),
      makeCard({ id: 'b', title: 'Endpoint', column: 'doing', status: 'running', branch_name: 'feature/x' }),
      makeCard({ id: 'c', title: 'Broken', column: 'doing', status: 'failed', last_error: 'tests failed', position: 1 }),
    ]);
    const pipeline = emptyPipeline();
    pipeline.columns.doing = { agents: [{ name: 'Dev', prompt: '', skills: [] }], auto_advance: true };
    vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);

    renderWithProviders(<Board projectId="p1" onOpenCard={() => {}} />);

    expect(await screen.findByText('Model')).toBeInTheDocument();
    for (const label of ['Backlog', 'To Do', 'Doing', 'Review', 'Staging', 'Production']) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    const doing = screen.getByTestId('column-doing');
    expect(within(doing).getByText('Endpoint')).toBeInTheDocument();
    expect(within(doing).getByText('Executando')).toBeInTheDocument();
    expect(within(doing).getByText('tests failed')).toBeInTheDocument();
    expect(within(doing).getByTitle('Auto-advance ativo')).toBeInTheDocument();
    expect(within(screen.getByTestId('column-backlog')).queryByText('Endpoint')).not.toBeInTheDocument();
  });
});
