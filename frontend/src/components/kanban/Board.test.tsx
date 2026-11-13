import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeBoardColumns, makeCard, renderWithProviders } from '../../test/utils';
import { Board } from './Board';

describe('Board', () => {
  it("renders the board's columns, in order, with their cards", async () => {
    const getBoard = vi.spyOn(api, 'getBoard').mockResolvedValue([
      makeCard({ id: 'a', title: 'Model', column: 'backlog' }),
      makeCard({ id: 'b', title: 'Endpoint', column: 'doing', status: 'running', branch_name: 'feature/x' }),
      makeCard({ id: 'c', title: 'Broken', column: 'doing', status: 'failed', last_error: 'tests failed', position: 1 }),
      makeCard({ id: 'd', title: 'Spec', column: 'c_1a2b3c4d' }),
    ]);
    const columns = makeBoardColumns([{}, {}, { auto_advance: true }]);
    columns.columns.splice(1, 0, {
      key: 'c_1a2b3c4d',
      name: 'Spec review',
      description: 'Revisão da spec',
      role: 'free',
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: false,
      active_cards: 1,
    });
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(columns);
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({
      columns: {
        doing: [{ agent_id: 'a1', chain_previous: false, agent: { name: 'Dev', model: null, skills: [], can_write: true } }],
      },
    });

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);

    expect(await screen.findByText('Model')).toBeInTheDocument();
    expect(getBoard).toHaveBeenCalledWith('p1', 'b2', undefined);
    const headers = screen.getAllByTestId(/^column-/).map((c) => c.getAttribute('data-testid'));
    expect(headers).toEqual([
      'column-backlog',
      'column-c_1a2b3c4d',
      'column-todo',
      'column-doing',
      'column-review',
      'column-staging',
      'column-production',
    ]);
    expect(within(screen.getByTestId('column-c_1a2b3c4d')).getByText('Spec review')).toBeInTheDocument();
    expect(within(screen.getByTestId('column-c_1a2b3c4d')).getByText('Spec')).toBeInTheDocument();
    const doing = screen.getByTestId('column-doing');
    expect(within(doing).getByText('Endpoint')).toBeInTheDocument();
    expect(within(doing).getByText('Executando')).toBeInTheDocument();
    expect(within(doing).getByText('tests failed')).toBeInTheDocument();
    expect(within(doing).getByTitle('Auto-advance ativo')).toBeInTheDocument();
    expect(within(screen.getByTestId('column-backlog')).queryByText('Endpoint')).not.toBeInTheDocument();
  });

  it('asks only for the cards of the epic it filters by (feature 029)', async () => {
    const getBoard = vi.spyOn(api, 'getBoard').mockResolvedValue([makeCard({ id: 'a', title: 'Login', epic_id: 'e1' })]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });

    renderWithProviders(<Board projectId="p1" boardId="b2" epicId="e1" onOpenCard={() => {}} />);

    expect(await screen.findByText('Login')).toBeInTheDocument();
    expect(getBoard).toHaveBeenCalledWith('p1', 'b2', 'e1');
  });

  it('shows the project-wide slot queue position of waiting cards (feature 028)', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([
      makeCard({ id: 'w', title: 'Waiting', column: 'doing', status: 'waiting_slot' }),
    ]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const queue = vi.spyOn(api, 'getSlotQueue').mockResolvedValue({
      items: [
        { kind: 'card', card_id: 'other', board_id: 'b1', position: 1 },
        { kind: 'card', card_id: 'w', board_id: 'b2', position: 2 },
      ],
    });

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);

    expect(await screen.findByText('Aguardando vaga (posição 2)')).toBeInTheDocument();
    expect(queue).toHaveBeenCalledWith('p1');
  });
});
