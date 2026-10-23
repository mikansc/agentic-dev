import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { ErrorText } from '../../styles/ui';
import { KANBAN_COLUMNS, type KanbanColumn, type TaskCard } from '../../types/api';
import { CardBox, CardContent } from './Card';
import { Column } from './Column';

const Columns = styled.div`
  display: flex;
  gap: ${({ theme }) => theme.space(3)};
  overflow-x: auto;
  padding-bottom: ${({ theme }) => theme.space(2)};
  min-height: 60vh;
`;

interface Props {
  projectId: string;
  deliveryId?: string;
  onOpenCard: (card: TaskCard) => void;
  /** Asked before interrupting a running agent job; defaults to window.confirm. */
  confirmInterrupt?: (card: TaskCard) => boolean;
}

const defaultConfirm = (card: TaskCard) =>
  window.confirm(`Um agente está executando em "${card.title}". Interromper o job atual e mover o card?`);

export function Board({ projectId, deliveryId, onOpenCard, confirmInterrupt = defaultConfirm }: Props) {
  const queryClient = useQueryClient();
  const boardKey = queryKeys.board(projectId, deliveryId);
  const board = useQuery({ queryKey: boardKey, queryFn: () => api.getBoard(projectId, deliveryId) });
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const [active, setActive] = useState<TaskCard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));

  const byColumn = useMemo(() => {
    const groups = Object.fromEntries(KANBAN_COLUMNS.map((c) => [c, [] as TaskCard[]])) as Record<
      KanbanColumn,
      TaskCard[]
    >;
    for (const card of board.data ?? []) groups[card.column].push(card);
    for (const list of Object.values(groups)) list.sort((a, b) => a.position - b.position);
    return groups;
  }, [board.data]);

  const move = useMutation({
    mutationFn: ({ card, column, force }: { card: TaskCard; column: KanbanColumn; force: boolean }) =>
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
      if (errorCode(err) === 'job_running' && !vars.force && confirmInterrupt(vars.card)) {
        move.mutate({ ...vars, force: true });
        return;
      }
      if (errorCode(err) !== 'job_running') setError(errorMessage(err));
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
    const column = event.over?.id as KanbanColumn | undefined;
    if (!card || !column || card.column === column) return;
    move.mutate({ card, column, force: false });
  };

  if (board.isLoading) return <p>Carregando quadro…</p>;
  if (board.error) return <ErrorText>{errorMessage(board.error)}</ErrorText>;

  return (
    <>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <DndContext sensors={sensors} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setActive(null)}>
        <Columns>
          {KANBAN_COLUMNS.map((column) => (
            <Column
              key={column}
              column={column}
              cards={byColumn[column]}
              pipeline={pipeline.data?.columns[column]}
              onOpenCard={onOpenCard}
            />
          ))}
        </Columns>
        <DragOverlay>
          {active && (
            <CardBox style={{ cursor: 'grabbing' }}>
              <CardContent card={active} />
            </CardBox>
          )}
        </DragOverlay>
      </DndContext>
    </>
  );
}
