import {
  KeyboardSensor,
  pointerWithin,
  rectIntersection,
  type AutoScrollOptions,
  type CollisionDetection,
  type DragEndEvent,
  type DragStartEvent,
  type SensorDescriptor,
} from '@dnd-kit/core';
import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import type { ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeBoard, makeBoardColumns, makeCard, makeMe } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { TaskCard } from '../../types/api';
import { Board } from './Board';
import { LongPressTouchSensor, NonTouchPointerSensor } from './dragSensors';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
  vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
});

// The drag itself needs layout APIs jsdom does not implement: capture the DndContext callback instead, so the
// move flow that starts a drag can be driven from the test.
const dnd = vi.hoisted(() => ({
  sensors: undefined as SensorDescriptor<object>[] | undefined,
  collisionDetection: undefined as CollisionDetection | undefined,
  autoScroll: undefined as boolean | AutoScrollOptions | undefined,
  onDragStart: undefined as ((event: DragStartEvent) => void) | undefined,
  onDragEnd: undefined as ((event: DragEndEvent) => void) | undefined,
}));

vi.mock('@dnd-kit/core', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@dnd-kit/core')>();
  // The pre-bundled CJS build exposes the real exports under `default`.
  const mod = (actual as { default?: typeof actual }).default ?? actual;
  const DndContext = ({
    children,
    sensors,
    collisionDetection,
    autoScroll,
    onDragStart,
    onDragEnd,
  }: {
    children: ReactNode;
    sensors?: SensorDescriptor<object>[];
    collisionDetection?: CollisionDetection;
    autoScroll?: boolean | AutoScrollOptions;
    onDragStart?: (event: DragStartEvent) => void;
    onDragEnd?: (event: DragEndEvent) => void;
  }) => {
    dnd.sensors = sensors;
    dnd.collisionDetection = collisionDetection;
    dnd.autoScroll = autoScroll;
    dnd.onDragStart = onDragStart;
    dnd.onDragEnd = onDragEnd;
    return <>{children}</>;
  };
  // The real overlay needs layout APIs jsdom lacks; rendering its children directly lets the test
  // assert what the overlay carries while the drag is in flight.
  const DragOverlay = ({ children }: { children?: ReactNode }) => (
    <div data-testid="drag-overlay">{children}</div>
  );
  return {
    ...mod,
    DndContext,
    DragOverlay,
    default: { ...mod, DndContext, DragOverlay },
  };
});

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

/** A conflict error shaped like the API's `epic_completion_blocked` answer. */
function epicCompletionBlocked(detail = 'Não é possível concluir o épico "Auth": ainda existem 2 card(s) filho(s) ativo(s).'): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('epic completion blocked', 'ERR_BAD_REQUEST', config, null, {
    status: 409,
    statusText: 'Conflict',
    headers: {},
    config,
    data: { detail, code: 'epic_completion_blocked' },
  });
}

describe('Board', () => {
  /** Renders one board over a fake server state, so a refetch sees the post-commit data. */
  function renderBoard(
    server: Record<string, TaskCard[]>,
    boardId: string,
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  ) {
    const getBoard = vi
      .spyOn(api, 'getBoard')
      .mockImplementation(async (_projectId, id) => server[id ?? boardId] ?? []);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    return {
      getBoard,
      ...renderWithProviders(<Board projectId="p1" boardId={boardId} onOpenCard={() => {}} />, { client }),
    };
  }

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
    expect(within(doing).getByRole('img', { name: 'Auto-avanço' })).toBeInTheDocument();
    expect(within(screen.getByTestId('column-backlog')).queryByText('Endpoint')).not.toBeInTheDocument();
  });

  it('asks only for the cards of the epic it filters by and keeps their type chip (feature 029, D8)', async () => {
    const getBoard = vi
      .spyOn(api, 'getBoard')
      .mockResolvedValue([makeCard({ id: 'a', title: 'Login', epic_id: 'e1', type: 'epic' })]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });

    renderWithProviders(<Board projectId="p1" boardId="b2" epicId="e1" onOpenCard={() => {}} />);

    expect(await screen.findByText('Login')).toBeInTheDocument();
    expect(getBoard).toHaveBeenCalledWith('p1', 'b2', 'e1');
    expect(screen.getByLabelText('Tipo: Épico')).toHaveAttribute('data-type', 'epic');
    expect(screen.getByLabelText('Épico: Autenticação via GitHub')).toBeInTheDocument();
  });

  it('keeps the type chip in the drag overlay (D8)', async () => {
    const card = makeCard({ id: 'card-1', title: 'Corrigir login', type: 'bug' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });

    renderWithProviders(<Board projectId="p1" boardId="b1" onOpenCard={() => {}} />);
    await screen.findByText('Corrigir login');

    act(() => dnd.onDragStart?.({ active: { data: { current: { card } } } } as unknown as DragStartEvent));

    const overlay = screen.getByTestId('drag-overlay');
    expect(within(overlay).getByText('Corrigir login')).toBeInTheDocument();
    expect(within(overlay).getByLabelText('Tipo: Bug')).toHaveAttribute('data-type', 'bug');
  });

  describe('collision and auto-scroll by activation (D2)', () => {
    const card = makeCard({ id: 'card-1', title: 'Corrigir login' });

    async function renderIdleBoard() {
      vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
      vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
      vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
      renderWithProviders(<Board projectId="p1" boardId="b1" onOpenCard={() => {}} />);
      await screen.findByText('Corrigir login');
    }

    function startDrag(activatorEvent: unknown) {
      act(() =>
        dnd.onDragStart?.({ active: { data: { current: { card } } }, activatorEvent } as unknown as DragStartEvent),
      );
    }

    /** The card box inside the overlay (an `article`), not the overlay wrapper. */
    function overlayCard(): HTMLElement {
      return within(screen.getByTestId('drag-overlay')).getByText('Corrigir login').closest('article') as HTMLElement;
    }

    it('keeps the rectangle collision and the stock auto-scroll before any drag', async () => {
      await renderIdleBoard();

      expect(dnd.collisionDetection).toBe(rectIntersection);
      expect(dnd.autoScroll).toBe(true);
    });

    it('a touch drag reads the column under the finger and scrolls with the tuned auto-scroll', async () => {
      await renderIdleBoard();

      startDrag({ touches: [] });

      expect(dnd.collisionDetection).toBe(pointerWithin);
      expect(dnd.autoScroll).toEqual({ threshold: { x: 0.25, y: 0.2 }, acceleration: 5 });
    });

    it.each([
      ['mouse', { pointerType: 'mouse', clientX: 1, clientY: 1 }],
      ['keyboard', { key: ' ', code: 'Space' }],
    ])('a %s drag keeps the rectangle collision and the stock auto-scroll', async (_name, activatorEvent) => {
      await renderIdleBoard();

      startDrag(activatorEvent);

      expect(dnd.collisionDetection).toBe(rectIntersection);
      expect(dnd.autoScroll).toBe(true);
    });

    it('a touch drag lifts the overlay card with the theme shadow and the primary border', async () => {
      await renderIdleBoard();

      startDrag({ touches: [] });

      const lifted = overlayCard();
      expect(lifted).toHaveStyle({ boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)', borderColor: '#6c8cff' });
    });

    it('a mouse drag keeps the overlay card without shadow or primary border', async () => {
      await renderIdleBoard();

      startDrag({ pointerType: 'mouse', clientX: 1, clientY: 1 });

      const plain = overlayCard();
      expect(plain).not.toHaveStyle({ boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)' });
      expect(plain).not.toHaveStyle({ borderColor: '#6c8cff' });
    });

    it('goes back to the stock behaviour once a touch drag ends', async () => {
      await renderIdleBoard();
      startDrag({ touches: [] });

      act(() => dnd.onDragEnd?.({ active: { data: { current: { card } } }, over: null } as unknown as DragEndEvent));

      expect(dnd.collisionDetection).toBe(rectIntersection);
      expect(dnd.autoScroll).toBe(true);
    });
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

  it('removes the card from the origin board when another board receives it (D11)', async () => {
    const moved = makeCard({ id: 'card-1', board_id: 'b2', title: 'Setup auth' });
    const server: Record<string, TaskCard[]> = {
      b1: [makeCard({ id: 'card-1', board_id: 'b1', title: 'Setup auth' })],
      b2: [],
    };
    const { client } = renderBoard(server, 'b1');
    expect(await screen.findByText('Setup auth')).toBeInTheDocument();

    // The backend commits before the broadcast: the refetch after the event already sees the move.
    server.b1 = [];
    server.b2 = [moved];
    act(() => applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: moved }));

    await waitFor(() => expect(screen.queryByText('Setup auth')).not.toBeInTheDocument());
  });

  it('inserts the card into the destination board when it arrives from another board (D11)', async () => {
    const origin = makeCard({ id: 'card-1', board_id: 'b1', title: 'Setup auth' });
    const moved = makeCard({ id: 'card-1', board_id: 'b2', title: 'Setup auth', column: 'doing' });
    const server: Record<string, TaskCard[]> = { b1: [], b2: [] };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    // The origin list was opened earlier and is still cached; the move must invalidate it too.
    client.setQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'), [origin]);
    renderBoard(server, 'b2', client);
    await screen.findByTestId('column-backlog');
    expect(screen.queryByText('Setup auth')).not.toBeInTheDocument();

    server.b1 = [];
    server.b2 = [moved];
    act(() => applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: moved }));

    expect(await screen.findByText('Setup auth')).toBeInTheDocument();
    expect(within(screen.getByTestId('column-doing')).getByText('Setup auth')).toBeInTheDocument();
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(true);
  });

  it("does not change the shown list for a card of another board (D11)", async () => {
    const server: Record<string, TaskCard[]> = {
      b1: [makeCard({ id: 'card-1', board_id: 'b1', title: 'Setup auth' })],
      b2: [],
    };
    const { client, getBoard } = renderBoard(server, 'b1');
    expect(await screen.findByText('Setup auth')).toBeInTheDocument();
    const callsBefore = getBoard.mock.calls.length;

    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CARD_UPDATED',
        card: makeCard({ id: 'card-2', board_id: 'b2', title: 'Elsewhere' }),
      }),
    );

    expect(screen.getByText('Setup auth')).toBeInTheDocument();
    expect(screen.queryByText('Elsewhere')).not.toBeInTheDocument();
    expect(getBoard.mock.calls.length).toBe(callsBefore);
    expect(client.getQueryState(queryKeys.board('p1', 'b1'))?.isInvalidated).toBe(false);
  });

  it('asks in a dialog before interrupting a running card and forces the move only after the confirmation (RF-02, D4)', async () => {
    const card = makeCard({ id: 'card-1', title: 'Agente rodando', column: 'todo', status: 'running' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const move = vi
      .spyOn(api, 'moveCard')
      .mockRejectedValueOnce(jobRunning())
      .mockResolvedValue(makeCard({ ...card, column: 'doing' }));

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);
    await screen.findByText('Agente rodando');

    act(() =>
      dnd.onDragEnd?.({
        active: { data: { current: { card } } },
        over: { id: 'doing' },
      } as unknown as DragEndEvent),
    );

    const dialog = await screen.findByRole('dialog', { name: 'Interromper execução' });
    expect(move).toHaveBeenCalledWith('card-1', 'doing', { force: false });
    expect(within(dialog).getByText(/interromper o job atual/i)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Interromper e mover' }));

    await waitFor(() => expect(move).toHaveBeenLastCalledWith('card-1', 'doing', { force: true }));
    expect(screen.queryByRole('dialog', { name: 'Interromper execução' })).not.toBeInTheDocument();
  });

  it('closes the interrupt dialog without moving when cancelled', async () => {
    const card = makeCard({ id: 'card-1', title: 'Agente rodando', column: 'todo', status: 'running' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const move = vi.spyOn(api, 'moveCard').mockRejectedValueOnce(jobRunning());

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);
    await screen.findByText('Agente rodando');
    act(() =>
      dnd.onDragEnd?.({
        active: { data: { current: { card } } },
        over: { id: 'doing' },
      } as unknown as DragEndEvent),
    );

    const dialog = await screen.findByRole('dialog', { name: 'Interromper execução' });
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));

    expect(screen.queryByRole('dialog', { name: 'Interromper execução' })).not.toBeInTheDocument();
    expect(move).toHaveBeenCalledTimes(1);
  });

  it('moves a card to another board from its action and stays on the origin board (RF-01, D12)', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([
      makeCard({ id: 'card-1', board_id: 'b1', title: 'Setup auth', column: 'doing' }),
    ]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b1' }),
      makeBoard({ id: 'b2', prefix: 'SP', name: 'Spec', is_default: false }),
    ]);
    const move = vi
      .spyOn(api, 'moveCard')
      .mockResolvedValue(makeCard({ id: 'card-1', board_id: 'b2', title: 'Setup auth', column: 'doing' }));
    const onOpenCard = vi.fn();
    renderWithProviders(<Board projectId="p1" boardId="b1" onOpenCard={onOpenCard} />);

    const card = await screen.findByTestId('card-card-1');
    await user.click(within(card).getByRole('button', { name: 'Mover para outro quadro' }));
    expect(onOpenCard).not.toHaveBeenCalled();

    const dialog = screen.getByRole('dialog', { name: 'Mover para outro quadro' });
    await within(dialog).findByRole('option', { name: 'Spec' });
    await waitFor(() => expect(within(dialog).getByLabelText('Coluna')).toHaveValue('doing'));
    await user.click(within(dialog).getByRole('button', { name: 'Mover' }));

    expect(move).toHaveBeenCalledWith('card-1', 'doing', { boardId: 'b2', force: false });
    // The dialog closes and the origin board is still what is on screen.
    expect(screen.queryByRole('dialog', { name: 'Mover para outro quadro' })).not.toBeInTheDocument();
    expect(within(screen.getByTestId('column-doing')).getByText('Setup auth')).toBeInTheDocument();
    expect(onOpenCard).not.toHaveBeenCalled();
  });

  it('reverts optimistic move and shows the 409 error when epic completion is blocked (D5, D13)', async () => {
    const controller = makeCard({
      id: 'ctrl-1',
      type: 'epic',
      epic_id: 'epic-1',
      title: 'Épico Auth',
      column: 'backlog',
    });
    vi.spyOn(api, 'getBoard').mockResolvedValue([controller]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const move = vi.spyOn(api, 'moveCard').mockRejectedValueOnce(epicCompletionBlocked());

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);
    await screen.findByText('Épico Auth');

    act(() =>
      dnd.onDragEnd?.({
        active: { data: { current: { card: controller } } },
        over: { id: 'production' },
      } as unknown as DragEndEvent),
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não é possível concluir o épico "Auth": ainda existem 2 card(s) filho(s) ativo(s).',
    );
    expect(move).toHaveBeenCalledWith('ctrl-1', 'production', { force: false });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(within(screen.getByTestId('column-backlog')).getByText('Épico Auth')).toBeInTheDocument();
    expect(within(screen.getByTestId('column-production')).queryByText('Épico Auth')).not.toBeInTheDocument();
  });

  it('drags with the mouse after 5 px, with a 500 ms / 8 px long press for touch, and keeps the keyboard (RF-01, D1)', async () => {
    renderBoard({ b1: [makeCard({ id: 'a', title: 'Model' })] }, 'b1');
    await screen.findByText('Model');

    expect(dnd.sensors?.map(({ sensor }) => sensor)).toEqual([NonTouchPointerSensor, LongPressTouchSensor, KeyboardSensor]);
    expect(dnd.sensors?.map(({ options }) => options)).toEqual([
      { activationConstraint: { distance: 5 } },
      { activationConstraint: { delay: 500, tolerance: 8 } },
      {},
    ]);
  });

  it('moves only the dragged card when others are selected (RF-08)', async () => {
    const dragged = makeCard({ id: 'dragged', title: 'Arrastado', column: 'todo' });
    const other = makeCard({ id: 'other', title: 'Selecionado', column: 'todo', position: 1 });
    vi.spyOn(api, 'getBoard').mockResolvedValue([dragged, other]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const move = vi.spyOn(api, 'moveCard').mockResolvedValue(makeCard({ ...dragged, column: 'doing' }));

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);
    await screen.findByText('Arrastado');
    await user.click(screen.getByRole('button', { name: 'Selecionar cards' }));
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Arrastado' }));
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Selecionado' }));

    act(() =>
      dnd.onDragEnd?.({
        active: { data: { current: { card: dragged } } },
        over: { id: 'doing' },
      } as unknown as DragEndEvent),
    );

    await waitFor(() => expect(move).toHaveBeenCalledTimes(1));
    expect(move).toHaveBeenCalledWith('dragged', 'doing', { force: false });
  });

  it('excludes epic cards from Executar seleção and warns when none are eligible (D3, D13, D14)', async () => {
    const epicCard = makeCard({ id: 'epic-card', type: 'epic', title: 'Épico Auth', column: 'doing' });
    const taskCard = makeCard({ id: 'task-card', type: 'task', title: 'Implementar Auth', column: 'doing' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([epicCard, taskCard]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    const runCard = vi.spyOn(api, 'runCard').mockResolvedValue(taskCard);

    renderWithProviders(<Board projectId="p1" boardId="b2" onOpenCard={() => {}} />);
    await screen.findByText('Épico Auth');

    await user.click(screen.getByRole('button', { name: 'Selecionar cards' }));
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Épico Auth' }));
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Implementar Auth' }));
    await user.click(within(screen.getByRole('toolbar', { name: 'Ações em lote' })).getByRole('button', { name: 'Executar' }));

    await waitFor(() => expect(runCard).toHaveBeenCalledTimes(1));
    expect(runCard).toHaveBeenCalledWith('task-card');

    runCard.mockClear();
    await user.click(screen.getByRole('button', { name: 'Selecionar cards' }));
    await user.click(screen.getByRole('checkbox', { name: 'Selecionar Épico Auth' }));
    await user.click(within(screen.getByRole('toolbar', { name: 'Ações em lote' })).getByRole('button', { name: 'Executar' }));

    expect(runCard).not.toHaveBeenCalled();
    expect(await screen.findByRole('status')).toHaveTextContent(/nenhum card elegível/i);
  });
});
