import { useDroppable } from '@dnd-kit/core';
import { Bot, FastForward } from 'lucide-react';
import styled from 'styled-components';
import type { BoardColumn, PipelineStep, TaskCard } from '../../types/api';
import { Card } from './Card';

const Wrapper = styled.div<{ $over: boolean }>`
  flex: 1 0 220px;
  min-width: 220px;
  display: flex;
  flex-direction: column;
  background: ${({ theme, $over }) => ($over ? theme.colors.primaryMuted : theme.colors.surface)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  transition: background 0.15s;
`;

const Header = styled.header`
  display: flex;
  align-items: center;
  gap: 8px;
  padding: ${({ theme }) => theme.space(3)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  font-weight: 600;
`;

const Count = styled.span`
  font-size: 11px;
  padding: 0 7px;
  border-radius: ${({ theme }) => theme.radii.pill};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Icons = styled.span`
  margin-left: auto;
  display: flex;
  gap: 6px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const List = styled.div`
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: ${({ theme }) => theme.space(2)};
  min-height: 120px;
  flex: 1;
  overflow-y: auto;
`;

interface Props {
  column: BoardColumn;
  cards: TaskCard[];
  steps: PipelineStep[];
  onOpenCard: (card: TaskCard) => void;
  /** Project-wide slot queue position of a card (feature 028); null when it is not waiting. */
  queuePositionOf?: (cardId: string) => number | null;
}

export function Column({ column, cards, steps, onOpenCard, queuePositionOf }: Props) {
  const { setNodeRef, isOver } = useDroppable({ id: column.key });
  return (
    <Wrapper ref={setNodeRef} $over={isOver} data-testid={`column-${column.key}`}>
      <Header title={column.description ?? undefined}>
        {column.name}
        <Count>{cards.length}</Count>
        <Icons>
          {steps.length > 0 && (
            <span title={`Agentes: ${steps.map((s) => s.agent?.name ?? '?').join(' → ')}`}>
              <Bot size={14} />
            </span>
          )}
          {column.auto_advance && (
            <span title="Auto-advance ativo">
              <FastForward size={14} />
            </span>
          )}
        </Icons>
      </Header>
      <List>
        {cards.map((card) => (
          <Card key={card.id} card={card} onOpen={onOpenCard} queuePosition={queuePositionOf?.(card.id)} />
        ))}
      </List>
    </Wrapper>
  );
}
