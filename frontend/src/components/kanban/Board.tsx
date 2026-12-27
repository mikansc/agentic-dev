import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import styled from 'styled-components';
import { useBoardColumns, useBoardPipeline } from '../../hooks/useBoards';
import { useCardSelection } from '../../hooks/useCardSelection';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import type { ColumnKey, TaskCard } from '../../types/api';
import { Button, ErrorText, LoadingState, Notice, Row } from '../ui';
import { useShell, type CommandAction } from '../layout/ShellContext';
import { BatchActionBar } from './BatchActionBar';
import { CardBox, CardContent } from './Card';
import { Column } from './Column';
import {
  collisionDetectionFor,
  isTouchActivation,
  LongPressTouchSensor,
  NonTouchPointerSensor,
  pointerSensorOptions,
  touchAutoScrollOptions,
  touchSensorOptions,
} from './dragSensors';
import { InterruptMoveDialog } from './InterruptMoveDialog';
import { useCardMove } from './useCardMove';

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
  onOpenCard: (card: TaskCard) => void;
}

export function Board({ projectId, boardId, epicId, onOpenCard }: Props) {
  const queryClient = useQueryClient();
  const boardKey = queryKeys.board(projectId, boardId, epicId);
  const board = useQuery({ queryKey: boardKey, queryFn: () => api.getBoard(projectId, boardId, epicId) });
  const columns = useBoardColumns(boardId);
  const pipeline = useBoardPipeline(boardId);
  // The slot queue is project-wide: a card shows its position among every waiting item (research R24).
  const { positionOfCard } = useSlotQueue(projectId);
  // `touch` is read while rendering (collision, auto-scroll and the lifted overlay), so it lives in state, not a ref (D11).
  const [active, setActive] = useState<{ card: TaskCard; touch: boolean } | null>(null);
  const touch = active?.touch ?? false;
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
  const sensors = useSensors(
    useSensor(NonTouchPointerSensor, pointerSensorOptions),
    useSensor(LongPressTouchSensor, touchSensorOptions),
    useSensor(KeyboardSensor),
  );

  const byColumn = useMemo(() => {
    const groups: Record<ColumnKey, TaskCard[]> = Object.fromEntries(
      (columns.data?.columns ?? []).map((c) => [c.key, [] as TaskCard[]]),
    );
    for (const card of board.data ?? []) groups[card.column]?.push(card);
    for (const list of Object.values(groups)) list.sort((a, b) => a.position - b.position);
    return groups;
  }, [board.data, columns.data]);

  const cardMove = useCardMove({ onError: setError });

  const onDragStart = (event: DragStartEvent) => {
    const card = (event.active.data.current as { card: TaskCard } | undefined)?.card;
    setActive(card ? { card, touch: isTouchActivation(event.activatorEvent) } : null);
  };

  const onDragEnd = (event: DragEndEvent) => {
    setActive(null);
    const card = (event.active.data.current as { card: TaskCard } | undefined)?.card;
    const column = event.over?.id as ColumnKey | undefined;
    if (!card || !column || card.column === column) return;
    setError(null);
    cardMove.move(card, column);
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
  if (board.error || columns.error) return <ErrorText role="alert">{errorMessage(board.error ?? columns.error)}</ErrorText>;

  return (
    <>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      {batchNotice && (
        <Notice $tone="warning" role="status">
          {batchNotice}
        </Notice>
      )}
      <InterruptMoveDialog cardMove={cardMove} />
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
      <DndContext
        sensors={sensors}
        collisionDetection={collisionDetectionFor(touch)}
        autoScroll={touch ? touchAutoScrollOptions : true}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
        onDragCancel={() => setActive(null)}
      >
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
            <DragOverlayCard $lifted={active.touch}>
              <CardContent card={active.card} queuePosition={positionOfCard(active.card.id)} />
            </DragOverlayCard>
          )}
        </DragOverlay>
      </DndContext>
    </>
  );
}
