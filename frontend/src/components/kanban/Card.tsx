import { useDraggable } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { GitBranch } from 'lucide-react';
import styled from 'styled-components';
import type { TaskCard } from '../../types/api';
import { StatusBadge } from './StatusBadge';

export const CardBox = styled.article<{ $dragging?: boolean }>`
  background: ${({ theme }) => theme.colors.surfaceRaised};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  padding: ${({ theme }) => theme.space(3)};
  cursor: grab;
  opacity: ${({ $dragging }) => ($dragging ? 0.4 : 1)};
  display: flex;
  flex-direction: column;
  gap: 6px;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
`;

const Title = styled.h4`
  margin: 0;
  font-size: 13px;
  font-weight: 600;
`;

const Meta = styled.div`
  display: flex;
  align-items: center;
  gap: 4px;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
`;

const Error = styled.p`
  margin: 0;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.danger};
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
`;

export function CardContent({ card }: { card: TaskCard }) {
  return (
    <>
      <Title>{card.title}</Title>
      <StatusBadge status={card.status} />
      {card.branch_name && (
        <Meta title={card.branch_name}>
          <GitBranch size={11} /> {card.branch_name}
        </Meta>
      )}
      {card.last_error && <Error>{card.last_error}</Error>}
    </>
  );
}

export function Card({ card, onOpen }: { card: TaskCard; onOpen: (card: TaskCard) => void }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: card.id, data: { card } });
  return (
    <CardBox
      ref={setNodeRef}
      $dragging={isDragging}
      style={{ transform: CSS.Translate.toString(transform) }}
      onClick={() => onOpen(card)}
      data-testid={`card-${card.id}`}
      {...attributes}
      {...listeners}
    >
      <CardContent card={card} />
    </CardBox>
  );
}
