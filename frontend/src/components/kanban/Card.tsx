import { useDraggable } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { ArrowRightLeft, GitBranch, GitPullRequest, Package } from 'lucide-react';
import { useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { useCurrentUserId } from '../../hooks/useCurrentUsername';
import { Button } from '../ui';
import type { TaskCard } from '../../types/api';
import { CardTypeChip } from './CardTypeChip';
import { MoveCardDialog } from './MoveCardDialog';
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

/** Readable key of the card, e.g. SPEC-7 (feature 026). */
export const CardKey = styled.span`
  display: block;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 10px;
  letter-spacing: 0.02em;
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** Key and type share the row above the title; the type chip sits at the opposite end of the key. */
const TopLine = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
`;

const Heading = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 6px;
  ${Title} { flex: 1; }
`;

const EpicIcon = styled.span`
  display: inline-flex;
  margin-top: 2px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** The card's action: kept compact so it does not compete with the title. */
const MoveButton = styled(Button)`
  padding: 2px;
`;

/** Batch-selection checkbox, shown only in selection mode (feature 037); enlarged on touch screens (FR-016). */
const SelectCheck = styled.input`
  align-self: flex-start;
  margin: 0 0 2px;
  width: 18px;
  height: 18px;
  accent-color: ${({ theme }) => theme.colors.primary};
  @media (max-width: 640px) {
    width: 24px;
    height: 24px;
  }
`;

/** Linked cards show which epic they belong to; standalone cards show nothing (FR-012). */
function EpicBadge({ card }: { card: TaskCard }) {
  if (card.epic_id === null) return null;
  const label = card.epic_title ? `Épico: ${card.epic_title}` : 'Épico';
  return (
    <EpicIcon title={label} aria-label={label} role="img">
      <Package size={12} />
    </EpicIcon>
  );
}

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

const Conflict = styled.p`
  margin: 0;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.warning};
`;

export const MERGE_CONFLICT_TEXT = 'Conflito com a feature branch: o agente está resolvendo';

interface ContentProps {
  card: TaskCard;
  /** Position in the owner's runner slot queue (features 028 and AD-137); null/omitted when unknown. */
  queuePosition?: number | null;
}

interface CardContentProps extends ContentProps {
  /** Shows the "Mover para outro quadro" action; omitted in the drag overlay. */
  onMove?: () => void;
}

export function CardContent({ card, queuePosition, onMove }: CardContentProps) {
  const currentUserId = useCurrentUserId();
  return (
    <>
      <TopLine>
        <CardKey>{card.key}</CardKey>
        <CardTypeChip type={card.type} />
      </TopLine>
      <Heading>
        <Title>{card.title}</Title>
        <EpicBadge card={card} />
        {onMove && (
          <MoveButton
            type="button"
            $variant="ghost"
            aria-label="Mover para outro quadro"
            title="Mover para outro quadro"
            onPointerDown={(event) => event.stopPropagation()}
            onKeyDown={(event) => event.stopPropagation()}
            onClick={(event) => {
              event.stopPropagation();
              onMove();
            }}
          >
            <ArrowRightLeft size={13} />
          </MoveButton>
        )}
      </Heading>
      <StatusBadge
        status={card.status}
        queuePosition={queuePosition}
        requestedBy={card.requested_by}
        currentUserId={currentUserId}
      />
      {card.branch_name && (
        <Meta title={card.branch_name}>
          <GitBranch size={11} /> {card.branch_name}
        </Meta>
      )}
      {card.pr_url && (
        <Meta title={card.pr_url}>
          <GitPullRequest size={11} aria-hidden /> {card.pr_merged_at ? 'PR mergeado' : 'PR aberto'}
        </Meta>
      )}
      {card.merge_conflict_at && <Conflict role="status">{MERGE_CONFLICT_TEXT}</Conflict>}
      {card.last_error && <Error>{card.last_error}</Error>}
    </>
  );
}

export function Card({
  card,
  onOpen,
  queuePosition,
  selection,
}: ContentProps & {
  onOpen: (card: TaskCard) => void;
  /** When provided, the card participates in batch selection instead of opening on click (feature 037). */
  selection?: { selected: boolean; onToggle: (id: string) => void };
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: card.id, data: { card } });
  const [moving, setMoving] = useState(false);

  /**
   * Enter/Space open the card, as a button does. The dnd-kit listeners are composed around this so a key on the
   * inner "Mover para outro quadro" button keeps reaching only that button; holding Shift keeps the keyboard drag
   * sensor available for moving the card between columns.
   */
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if ((event.target as HTMLElement).closest('button')) return;
    const opens = event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar';
    if (opens && !event.shiftKey) {
      event.preventDefault();
      event.stopPropagation();
      onOpen(card);
      return;
    }
    listeners?.onKeyDown?.(event);
  };

  return (
    <>
      <CardBox
        ref={setNodeRef}
        $dragging={isDragging}
        style={{ transform: CSS.Translate.toString(transform) }}
        onClick={() => (selection ? selection.onToggle(card.id) : onOpen(card))}
        data-testid={`card-${card.id}`}
        {...attributes}
        {...listeners}
        onKeyDown={onKeyDown}
      >
        {selection && (
          <SelectCheck
            type="checkbox"
            checked={selection.selected}
            aria-label={`Selecionar ${card.title}`}
            onClick={(event) => event.stopPropagation()}
            onPointerDown={(event) => event.stopPropagation()}
            onKeyDown={(event) => event.stopPropagation()}
            onChange={() => selection.onToggle(card.id)}
          />
        )}
        <CardContent card={card} queuePosition={queuePosition} onMove={() => setMoving(true)} />
      </CardBox>
      {moving && <MoveCardDialog card={card} onClose={() => setMoving(false)} />}
    </>
  );
}
