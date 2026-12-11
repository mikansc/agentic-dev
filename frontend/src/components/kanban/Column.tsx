import { useDroppable } from '@dnd-kit/core';
import { Bot, FastForward } from 'lucide-react';
import styled from 'styled-components';
import type { BoardColumn, PipelineStep, TaskCard } from '../../types/api';
import { Tooltip } from '../ui';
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
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(3)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const HeaderTop = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-weight: 600;
`;

const Name = styled.span`
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
`;

const Count = styled.span`
  font-size: 11px;
  padding: 0 7px;
  border-radius: ${({ theme }) => theme.radii.pill};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** The column's behavior, icon-only: the agent chain and auto-advance, named by tooltips. */
const Meta = styled.div`
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const MetaItem = styled.span`
  display: inline-flex;
  transition: color ${({ theme }) => theme.transition.fast};

  &:hover {
    color: ${({ theme }) => theme.colors.text};
  }

  svg {
    flex: none;
    width: 12px;
    height: 12px;
  }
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
      <Header>
        <HeaderTop>
          <Tooltip content={column.description}>
            <Name>{column.name}</Name>
          </Tooltip>
          <Count>{cards.length}</Count>
        </HeaderTop>
        {(steps.length > 0 || column.auto_advance) && (
          <Meta>
            {steps.length > 0 && (
              <Tooltip content={`Agentes: ${chain}`}>
                <MetaItem data-testid="pipeline-agents" role="img" aria-label={`Agentes: ${chain}`}>
                  <Bot aria-hidden />
                </MetaItem>
              </Tooltip>
            )}
            {column.auto_advance && (
              <Tooltip content="Auto-avanço">
                <MetaItem data-testid="pipeline-auto-advance" role="img" aria-label="Auto-avanço">
                  <FastForward aria-hidden />
                </MetaItem>
              </Tooltip>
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
