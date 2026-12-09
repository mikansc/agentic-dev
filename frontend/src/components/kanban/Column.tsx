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
  flex-direction: column;
  gap: 6px;
  padding: ${({ theme }) => theme.space(3)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const HeaderTop = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
`;

const Count = styled.span`
  font-size: 11px;
  padding: 0 7px;
  border-radius: ${({ theme }) => theme.radii.pill};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** The column's behavior, shown inline (no hover needed): its agent chain and auto-advance. */
const Meta = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  color: ${({ theme }) => theme.colors.textMuted};
  /* 11px floor: functional micro-text must stay readable (feature 038, FR-014). */
  font-size: ${({ theme }) => theme.fontSize.xs};
`;

const MetaItem = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  svg { flex: none; }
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

const Empty = styled.p`
  margin: auto;
  padding: ${({ theme }) => theme.space(4)};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
  text-align: center;
`;

interface Props {
  column: BoardColumn;
  cards: TaskCard[];
  steps: PipelineStep[];
  onOpenCard: (card: TaskCard) => void;
  /** Project-wide slot queue position of a card (feature 028); null when it is not waiting. */
  queuePositionOf?: (cardId: string) => number | null;
  /** Batch selection (feature 037); omitted outside selection mode. */
  selection?: { isSelected: (id: string) => boolean; onToggle: (id: string) => void };
}

export function Column({ column, cards, steps, onOpenCard, queuePositionOf, selection }: Props) {
  const { setNodeRef, isOver } = useDroppable({ id: column.key });
  const chain = steps.map((s) => s.agent?.name ?? '?').join(' → ');
  return (
    <Wrapper ref={setNodeRef} $over={isOver} data-testid={`column-${column.key}`}>
      <Header title={column.description ?? undefined}>
        <HeaderTop>
          {column.name}
          <Count>{cards.length}</Count>
        </HeaderTop>
        {(steps.length > 0 || column.auto_advance) && (
          <Meta>
            {steps.length > 0 && (
              <MetaItem data-testid="pipeline-agents" title={`Agentes: ${chain}`}>
                <Bot size={12} aria-hidden /> {chain}
              </MetaItem>
            )}
            {column.auto_advance && (
              <MetaItem data-testid="pipeline-auto-advance">
                <FastForward size={12} aria-hidden /> Auto-avanço
              </MetaItem>
            )}
          </Meta>
        )}
      </Header>
      <List>
        {cards.length === 0 ? (
          <Empty>Sem cards</Empty>
        ) : (
          cards.map((card) => (
            <Card
              key={card.id}
              card={card}
              onOpen={onOpenCard}
              queuePosition={queuePositionOf?.(card.id)}
              selection={selection ? { selected: selection.isSelected(card.id), onToggle: selection.onToggle } : undefined}
            />
          ))
        )}
      </List>
    </Wrapper>
  );
}
