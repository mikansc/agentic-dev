import { AxiosError, AxiosHeaders } from 'axios';
import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeBoard, makeBoardColumns, makeCard } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Board, BoardColumn, BoardColumns, TaskCard } from '../../types/api';
import { MoveCardDialog, preselectColumn, targetColumns } from './MoveCardDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => vi.restoreAllMocks());

function makeColumn(overrides: Partial<BoardColumn> = {}): BoardColumn {
  return {
    key: 'review',
    name: 'Review',
    description: null,
    role: 'free',
    auto_advance: false,
    handoff_produces: false,
    handoff_consumes: false,
    active_cards: 0,
    ...overrides,
  };
}

/** The move button is disabled until the destination boards and columns load. */
async function clickMove() {
  const button = await screen.findByRole('button', { name: 'Mover' });
  await waitFor(() => expect(button).toBeEnabled());
  await user.click(button);
}

/** A conflict error shaped like the API's `job_running` answer. */
function jobRunning(): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('job running', 'ERR_BAD_REQUEST', config, null, {
    status: 409,
    statusText: 'Conflict',
    headers: {},
    config,
    data: { detail: 'An agent job is running for this card', code: 'job_running' },
  });
}

describe('MoveCardDialog', () => {
  const spec = makeBoard({ id: 'b2', prefix: 'SP', name: 'Spec', is_default: false });
  const docs = makeBoard({ id: 'b3', prefix: 'DOC', name: 'Docs', is_default: false });

  function setup(
    card: Partial<TaskCard> = {},
    options: { boards?: Board[]; columns?: Record<string, BoardColumns> } = {},
  ) {
    vi.spyOn(api, 'listBoards').mockResolvedValue(
      options.boards ?? [makeBoard({ id: 'b1' }), spec, docs],
    );
    vi.spyOn(api, 'getBoardColumns').mockImplementation(async (id) => options.columns?.[id] ?? makeBoardColumns());
    const onClose = vi.fn();
    renderWithProviders(<MoveCardDialog card={makeCard(card)} onClose={onClose} />);
    return { onClose };
  }

  it('lists the project boards without the current one, first one selected', async () => {
    setup({ column: 'backlog' });

    const boardSelect = await screen.findByLabelText('Quadro');
    expect(await screen.findByRole('option', { name: 'Spec' })).toBeInTheDocument();
    expect(within(boardSelect).getAllByRole('option').map((o) => o.textContent)).toEqual(['Spec', 'Docs']);
    expect(boardSelect).toHaveValue('b2');
  });

  it('lists the active columns of the chosen board, without the final one', async () => {
    setup({ column: 'backlog' });

    const columnSelect = await screen.findByLabelText('Coluna');
    await waitFor(() =>
      expect(within(columnSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Backlog',
        'To Do',
        'Doing',
        'Review',
        'Staging',
      ]),
    );
  });

  it('opens on the column with the same key (D12)', async () => {
    setup({ column: 'doing' });

    const columnSelect = await screen.findByLabelText('Coluna');
    await waitFor(() => expect(columnSelect).toHaveValue('doing'));
  });

  it('falls back to the Backlog when the destination has no column with that key (D12)', async () => {
    const columns = makeBoardColumns();
    columns.columns = columns.columns.filter((c) => c.key !== 'doing');
    setup({ column: 'doing' }, { columns: { b2: columns } });

    const columnSelect = await screen.findByLabelText('Coluna');
    await waitFor(() => expect(columnSelect).toHaveValue('backlog'));
  });

  it('re-preselects for the board that was chosen', async () => {
    const noDoing = makeBoardColumns();
    noDoing.columns = noDoing.columns.filter((c) => c.key !== 'doing');
    setup({ column: 'doing' }, { columns: { b2: makeBoardColumns(), b3: noDoing } });

    const boardSelect = await screen.findByLabelText('Quadro');
    const columnSelect = screen.getByLabelText('Coluna');
    await waitFor(() => expect(columnSelect).toHaveValue('doing'));

    await user.selectOptions(boardSelect, 'b3');
    await waitFor(() => expect(columnSelect).toHaveValue('backlog'));
  });

  it('moves to the chosen board without force when the card is not running', async () => {
    const move = vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ board_id: 'b2' }));
    const { onClose } = setup({ column: 'backlog' });

    await user.selectOptions(await screen.findByLabelText('Quadro'), 'b3');
    await waitFor(() => expect(screen.getByLabelText('Coluna')).toHaveValue('backlog'));
    await user.click(screen.getByRole('button', { name: 'Mover' }));

    expect(move).toHaveBeenCalledWith('card-1', 'backlog', { boardId: 'b3', force: false });
    expect(onClose).toHaveBeenCalled();
  });

  it('confirms the move with the new key and a link to the card on the destination board (D8)', async () => {
    vi.spyOn(api, 'moveCard').mockResolvedValue(
      makeCard({ id: 'card-1', key: 'DEV-3', board_id: 'b3', column: 'backlog' }),
    );
    setup({ column: 'backlog', key: 'OLD-1' });

    await user.selectOptions(await screen.findByLabelText('Quadro'), 'b3');
    await waitFor(() => expect(screen.getByLabelText('Coluna')).toHaveValue('backlog'));
    await user.click(screen.getByRole('button', { name: 'Mover' }));

    const toast = await screen.findByTestId('toast');
    expect(toast).toHaveTextContent('Card DEV-3 movido para o quadro Docs.');
    expect(toast).not.toHaveTextContent('OLD-1');
    expect(within(toast).getByRole('link', { name: 'Abrir card no destino' })).toHaveAttribute(
      'href',
      '/projects/p1/board?board=DOC&card=card-1',
    );
    expect(within(toast).getByRole('button', { name: 'Fechar toast' })).toBeInTheDocument();
  });

  it('closes the confirmation toast from its button (D12)', async () => {
    vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ id: 'card-1', key: 'DEV-3', board_id: 'b2' }));
    setup({ column: 'backlog' });

    await clickMove();
    await user.click(within(await screen.findByTestId('toast')).getByRole('button', { name: 'Fechar toast' }));

    expect(screen.queryByTestId('toast')).not.toBeInTheDocument();
  });

  it('leaves ?board out of the link when the destination is the default board (D10)', async () => {
    const spec = makeBoard({ id: 'b2', prefix: 'SP', name: 'Spec', is_default: false });
    vi.spyOn(api, 'moveCard').mockResolvedValue(
      makeCard({ id: 'card-1', key: 'DEV-3', board_id: 'b1', column: 'backlog' }),
    );
    setup({ board_id: 'b2', column: 'backlog' }, { boards: [makeBoard({ id: 'b1' }), spec] });

    await clickMove();

    const toast = await screen.findByTestId('toast');
    expect(within(toast).getByRole('link', { name: 'Abrir card no destino' })).toHaveAttribute(
      'href',
      '/projects/p1/board?card=card-1',
    );
  });

  it('shows the new key without a link when the destination board is not loaded (D11)', async () => {
    vi.spyOn(api, 'moveCard').mockResolvedValue(
      makeCard({ id: 'card-1', key: 'DEV-3', board_id: 'gone', column: 'backlog' }),
    );
    setup({ column: 'backlog' });

    await clickMove();

    const toast = await screen.findByTestId('toast');
    expect(toast).toHaveTextContent('Card DEV-3 movido para outro quadro.');
    expect(within(toast).queryByRole('link')).not.toBeInTheDocument();
  });

  it('asks before moving a running card and sends force only after the confirmation', async () => {
    const move = vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ board_id: 'b2' }));
    const { onClose } = setup({ column: 'doing', status: 'running' });

    await waitFor(() => expect(screen.getByLabelText('Coluna')).toHaveValue('doing'));
    await user.click(screen.getByRole('button', { name: 'Mover' }));

    expect(move).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent(/interrompe o job atual/i);
    expect(onClose).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Mover mesmo assim' }));
    expect(move).toHaveBeenCalledWith('card-1', 'doing', { boardId: 'b2', force: true });
    expect(onClose).toHaveBeenCalled();
  });

  it('asks for confirmation when the card turned running after the dialog opened', async () => {
    const move = vi
      .spyOn(api, 'moveCard')
      .mockRejectedValueOnce(jobRunning())
      .mockResolvedValue(makeCard({ board_id: 'b2' }));
    setup({ column: 'backlog', status: 'idle' });

    await clickMove();

    expect(await screen.findByRole('status')).toHaveTextContent(/interrompe o job atual/i);
    expect(move).toHaveBeenCalledWith('card-1', 'backlog', { boardId: 'b2', force: false });

    await user.click(screen.getByRole('button', { name: 'Mover mesmo assim' }));
    expect(move).toHaveBeenLastCalledWith('card-1', 'backlog', { boardId: 'b2', force: true });
  });

  it('shows the server error and stays open when the move fails', async () => {
    vi.spyOn(api, 'moveCard').mockRejectedValue(new Error('Quadro não encontrado'));
    const { onClose } = setup({ column: 'backlog' });

    await clickMove();

    expect(await screen.findByRole('alert')).toHaveTextContent('Quadro não encontrado');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('has no move to offer when the project has a single board', async () => {
    setup({}, { boards: [makeBoard({ id: 'b1' })] });

    expect(await screen.findByText('Não há outro quadro neste projeto.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Mover' })).toBeDisabled();
  });
});

describe('targetColumns and preselectColumn', () => {
  it('keeps every column but the final one', () => {
    const columns = [
      makeColumn({ key: 'backlog', name: 'Backlog', role: 'initial' }),
      makeColumn({ key: 'production', name: 'Production', role: 'final' }),
    ];
    expect(targetColumns(columns).map((c) => c.key)).toEqual(['backlog']);
  });

  it('uses the first eligible column when there is no column with the key nor a Backlog', () => {
    const columns = [makeColumn({ key: 'todo' }), makeColumn({ key: 'review' })];
    expect(preselectColumn(columns, 'doing')).toBe('todo');
  });
});
