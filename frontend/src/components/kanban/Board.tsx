import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import styled from 'styled-components';
import { useBoardColumns, useBoardPipeline } from '../../hooks/useBoards';
import { useCardSelection } from '../../hooks/useCardSelection';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import type { ColumnKey, TaskCard } from '../../types/api';
import { Button, ConfirmDialog, ErrorText, LoadingState, Notice, Row } from '../ui';
import { useShell, type CommandAction } from '../layout/ShellContext';
import { BatchActionBar } from './BatchActionBar';
import { CardBox, CardContent } from './Card';
import { Column } from './Column';

const DragOverlayCard = styled(CardBox)`
  cursor: grabbing;
`;

const Columns = styled(Row).attrs({ $gap: 3, $align: 'stretch', $wrap: false })`
  overflow-x: auto;
  padding-bottom: ${({ theme }) => theme.space(2)};
  /* Compact enough that an idle board reads as healthy, not as a wall of empty columns (feature 037, F6). */
  min-height: 320px;
`;

const SelectionBar = styled(Row).attrs({ $justify: 'flex-end' })`
  margin-bottom: ${({ theme }) => theme.space(2)};
`;

interface Props {
  projectId: string;
  /** The board shown (feature 026): its columns and cards. */
  boardId: string;
  /** Shows only the cards of this epic (feature 029). */
  epicId?: string;
  /** Deep link (D5): opens this card in the drawer once, when the board loads. */
  openCardId?: string;
  onOpenCard: (card: TaskCard) => void;
}

export function Board({ projectId, boardId, epicId, openCardId, onOpenCard }: Props) {
  const queryClient = useQueryClient();
  const boardKey = queryKeys.board(projectId, boardId, epicId);
  const board = useQuery({ queryKey: boardKey, queryFn: () => api.getBoard(projectId, boardId, epicId) });
  const columns = useBoardColumns(boardId);
  const pipeline = useBoardPipeline(boardId);
  // The slot queue is project-wide: a card shows its position among every waiting item (research R24).
  const { positionOfCard } = useSlotQueue(projectId);
  const [active, setActive] = useState<TaskCard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [batchPending, setBatchPending] = useState(false);
  const [batchNotice, setBatchNotice] = useState<string | null>(null);
  const selection = useCardSelection(`${boardId}:${epicId ?? ''}`);
  const selectedCards = useMemo(
    () => (board.data ?? []).filter((card) => selection.selectedIds.has(card.id)),
    [board.data, selection.selectedIds],
  );
  const { registerCommands } = useShell();
  const targetColumnRef = useRef<HTMLSelectElement>(null);
  /** A move refused because the card is running: the confirmation is rendered as a real, focus-trapped dialog. */
  const [pendingInterrupt, setPendingInterrupt] = useState<{ card: TaskCard; column: ColumnKey } | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor),
  );
  /** Last card opened from the deep link: a refetch must not reopen the drawer the user already closed (D9). */
  const openedCardId = useRef<string | null>(null);

  useEffect(() => {
    if (!openCardId || openedCardId.current === openCardId) return;
    const card = board.data?.find((item) => item.id === openCardId);
    if (!card) return;
    openedCardId.current = openCardId;
    onOpenCard(card);
  }, [openCardId, board.data, onOpenCard]);

  const byColumn = useMemo(() => {
    const groups: Record<ColumnKey, TaskCard[]> = Object.fromEntries(
      (columns.data?.columns ?? []).map((c) => [c.key, [] as TaskCard[]]),
    );
    for (const card of board.data ?? []) groups[card.column]?.push(card);
    for (const list of Object.values(groups)) list.sort((a, b) => a.position - b.position);
    return groups;
  }, [board.data, columns.data]);

  const move = useMutation({
    mutationFn: ({ card, column, force }: { card: TaskCard; column: ColumnKey; force: boolean }) =>
      api.moveCard(card.id, column, { force }),
    onMutate: ({ card, column }) => {
      setError(null);
      const previous = queryClient.getQueryData<TaskCard[]>(boardKey);
      queryClient.setQueryData<TaskCard[]>(boardKey, (old) =>
        old?.map((c) => (c.id === card.id ? { ...c, column } : c)),
      );
      return { previous };
    },
    onError: (err, vars, context) => {
      queryClient.setQueryData(boardKey, context?.previous);
      if (errorCode(err) === 'job_running') {
        if (!vars.force) setPendingInterrupt({ card: vars.card, column: vars.column });
        return;
      }
      setError(dispatchErrorMessage(err));
    },
    onSuccess: (card) => {
      queryClient.setQueryData<TaskCard[]>(boardKey, (old) =>
        card.is_archived ? old?.filter((c) => c.id !== card.id) : old?.map((c) => (c.id === card.id ? card : c)),
      );
    },
  });

  const onDragStart = (event: DragStartEvent) => {
    setActive((event.active.data.current as { card: TaskCard } | undefined)?.card ?? null);
  };

  const onDragEnd = (event: DragEndEvent) => {
    setActive(null);
    const card = (event.active.data.current as { card: TaskCard } | undefined)?.card;
    const column = event.over?.id as ColumnKey | undefined;
    if (!card || !column || card.column === column) return;
    move.mutate({ card, column, force: false });
  };

  const confirmForcedMove = () => {
    if (!pendingInterrupt) return;
    const target = pendingInterrupt;
    setPendingInterrupt(null);
    setError(null);
    move.mutate({ card: target.card, column: target.column, force: true });
  };

  /** Runs one action over every selected card, then clears the selection and refreshes the board (FR-016). */
  const runBatch = async (action: (id: string) => Promise<TaskCard>, cards = selectedCards) => {
    setBatchPending(true);
    setError(null);
    setBatchNotice(null);
    try {
      await Promise.all(cards.map((card) => action(card.id)));
    } catch (err) {
      setError(dispatchErrorMessage(err));
    } finally {
      setBatchPending(false);
      selection.stop();
      void queryClient.invalidateQueries({ queryKey: boardKey });
    }
  };

  /** Runs agents only on non-epic selected cards, warning when none are eligible (D3, D13, D14). */
  const runSelected = () => {
    const eligible = selectedCards.filter((card) => card.type !== 'epic');
    if (eligible.length === 0) {
      setError(null);
      setBatchNotice('Nenhum card elegível selecionado para execução (cards do tipo Épico não executam agentes).');
      selection.stop();
      return;
    }
    void runBatch(api.runCard, eligible);
  };

  const moveSelected = (columnKey: string) =>
    void runBatch((id) => api.moveCard(id, columnKey as ColumnKey, { force: false }));

  // Selection-aware palette commands (feature 038, FR-005). A ref keeps the latest handler so the effect
  // only re-registers when the selection count changes (never on every render).
  const runBatchRef = useRef(runBatch);
  runBatchRef.current = runBatch;
  const runSelectedRef = useRef(runSelected);
  runSelectedRef.current = runSelected;
  useEffect(() => {
    if (selection.count === 0) return;
    const hint = `${selection.count} card(s)`;
    const actions: CommandAction[] = [
      { id: 'selection:run', label: 'Executar seleção', hint, run: () => runSelectedRef.current() },
      { id: 'selection:cancel', label: 'Cancelar seleção', hint, run: () => void runBatchRef.current(api.cancelCard) },
      { id: 'selection:move', label: 'Mover seleção…', hint, run: () => targetColumnRef.current?.focus() },
    ];
    return registerCommands('board', actions);
  }, [registerCommands, selection.count]);

  if (board.isLoading || columns.isLoading) return <LoadingState label="Carregando quadro…" />;
  if (board.error || columns.error) return <ErrorText>{errorMessage(board.error ?? columns.error)}</ErrorText>;

  return (
    <>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      {batchNotice && (
        <Notice $tone="warning" role="status">
          {batchNotice}
        </Notice>
      )}
      {pendingInterrupt && (
        <ConfirmDialog
          title="Interromper execução"
          message={`Um agente está executando em "${pendingInterrupt.card.title}". Deseja interromper o job atual e mover o card?`}
          confirmLabel="Interromper e mover"
          onConfirm={confirmForcedMove}
          onCancel={() => setPendingInterrupt(null)}
          pending={move.isPending}
          danger
        />
      )}
      <SelectionBar>
        <Button $variant="ghost" onClick={() => (selection.active ? selection.stop() : selection.start())}>
          {selection.active ? 'Cancelar seleção' : 'Selecionar cards'}
        </Button>
      </SelectionBar>
      {selection.active && (
        <BatchActionBar
          count={selection.count}
          columns={columns.data?.columns ?? []}
          pending={batchPending}
          onConfirmMove={moveSelected}
          onRun={runSelected}
          onCancel={() => void runBatch(api.cancelCard)}
          onClear={selection.clear}
          onSelectAll={() => selection.selectAll((board.data ?? []).map((card) => card.id))}
          targetSelectRef={targetColumnRef}
        />
      )}
      <DndContext sensors={sensors} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setActive(null)}>
        <Columns>
          {(columns.data?.columns ?? []).map((column) => (
            <Column
              key={column.key}
              column={column}
              cards={byColumn[column.key] ?? []}
              steps={pipeline.data?.columns[column.key] ?? []}
              onOpenCard={onOpenCard}
              queuePositionOf={positionOfCard}
              selection={selection.active ? { isSelected: selection.isSelected, onToggle: selection.toggle } : undefined}
            />
          ))}
        </Columns>
        <DragOverlay>
          {active && (
            <DragOverlayCard>
              <CardContent card={active} queuePosition={positionOfCard(active.id)} />
            </DragOverlayCard>
          )}
        </DragOverlay>
      </DndContext>
    </>
  );
}
