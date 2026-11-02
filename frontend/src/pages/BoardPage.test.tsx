import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeBoard, makeBoardColumns, makeCard, makeEpic, renderWithProviders, withProject } from '../test/utils';
import { BOARD_NOT_FOUND, BoardPage } from './BoardPage';

const main = makeBoard();
const spec = makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false, description: 'Fluxo speckit' });

const render = (route = '/projects/p1/board') =>
  renderWithProviders(withProject(<BoardPage />), { route, path: '/projects/:projectId/board' });
const location = () => screen.getByTestId('location');

// The board shown comes from ?board=PREFIX (feature 026, R13).
describe('BoardPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([main, spec]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getBoard').mockImplementation(async (_p, boardId) =>
      boardId === 'b2'
        ? [makeCard({ id: 's1', board_id: 'b2', key: 'SPEC-1', title: 'Escrever spec', epic_id: null })]
        : [makeCard({ id: 'm1', title: 'Setup auth' })],
    );
  });

  it('shows the default board without a query, and offers a new card even when empty', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    render();
    const selector = await screen.findByRole('combobox', { name: 'Quadro' });
    expect(selector).toHaveValue('b1');
    expect(within(selector).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Kanban - Demo (padrão)',
      'Speckit',
    ]);
    expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', undefined);
    await userEvent.click(screen.getByRole('button', { name: /novo card/i }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
  });

  it('shows the board of ?board= (any case) with its cards and keys', async () => {
    render('/projects/p1/board?board=spec');
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    expect(screen.getByText('SPEC-1')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Quadro' })).toHaveValue('b2');
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('falls back to the default board for an unknown prefix, dropping the query and saying so', async () => {
    render('/projects/p1/board?board=XYZ');
    expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
    expect(await screen.findByText('Setup auth')).toBeInTheDocument();
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
    await userEvent.click(screen.getByRole('button', { name: 'Fechar aviso' }));
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('switches boards with a history entry; the default board drops the query', async () => {
    render();
    const selector = await screen.findByRole('combobox', { name: 'Quadro' });
    await userEvent.selectOptions(selector, 'b2');
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Quadro' }), 'b1');
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
  });

  it("creates new cards on the board shown, without the delivery field off the default board", async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ board_id: 'b2' }));
    render('/projects/p1/board?board=SPEC');
    await userEvent.click(await screen.findByRole('button', { name: /novo card/i }));
    expect(screen.queryByLabelText(/entrega/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/título/i), 'Nova spec');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Nova spec', description: '', epic_id: null, board_id: 'b2' });
  });

  it('filters by epic from ?epic= and removes the filter from its chip (feature 029)', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: 'Auth' }));
    render('/projects/p1/board?board=SPEC&epic=e1');
    expect(await screen.findByText('Épico: Auth')).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b2', 'e1'));
    await userEvent.click(screen.getByRole('button', { name: 'Remover filtro do épico' }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
  });
});
