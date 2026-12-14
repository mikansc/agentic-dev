import { useDroppable } from '@dnd-kit/core';
import { Bot, FastForward } from 'lucide-react';
import styled from 'styled-components';
import type { BoardColumn, PipelineStep, TaskCard } from '../../types/api';
import { Badge, Muted, PlainList, Row, Text, Tooltip } from '../ui';
import { Card } from './Card';

const Wrapper = styled.div<{ $over: boolean }>`
  flex: 1 0 220px;
  min-width: 220px;
  display: flex;
  flex-direction: column;
  background: ${({ theme, $over }) => ($over ? theme.colors.primaryMuted : theme.colors.surface)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  transition: background ${({ theme }) => theme.transition.fast};
`;

const Header = styled(Row).attrs({ $gap: 2, $wrap: false })`
  padding: ${({ theme }) => theme.space(3)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const HeaderTop = styled(Row).attrs({ $gap: 2, $wrap: false })`
  min-width: 0;
  font-weight: 600;
`;

/** The column's behavior, icon-only: the agent chain and auto-advance, named by tooltips. */
const Meta = styled(Row).attrs({ $gap: 2.5, $wrap: false })`
  margin-left: auto;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const MetaItem = styled(Text).attrs({ $tone: 'muted' })`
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

const List = styled(PlainList).attrs({ $gap: 2 })`
  padding: ${({ theme }) => theme.space(2)};
  min-height: 120px;
  flex: 1;
  overflow-y: auto;
`;

const Empty = styled(Muted)`
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  min-height: 120px;
  padding: ${({ theme }) => theme.space(4)};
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
      <Header as="header">
        <HeaderTop>
          <Tooltip content={column.description}>
            <Text $size="base" $truncate>{column.name}</Text>
          </Tooltip>
          <Badge>{cards.length}</Badge>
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
      {cards.length === 0 ? (
        <Empty>Sem cards</Empty>
      ) : (
        <List>
          {cards.map((card) => (
            <li key={card.id}>
              <Card
                card={card}
                onOpen={onOpenCard}
                queuePosition={queuePositionOf?.(card.id)}
                selection={selection ? { selected: selection.isSelected(card.id), onToggle: selection.onToggle } : undefined}
              />
            </li>
          ))}
        </List>
      )}
    </Wrapper>
  );
}
