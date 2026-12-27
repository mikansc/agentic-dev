import { useDraggable } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { ArrowRightLeft, FolderGit2, GitBranch, GitPullRequest, Package } from 'lucide-react';
import { useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { useCurrentUserId } from '../../hooks/useCurrentUsername';
import { down } from '../../styles/theme';
import { Button, ErrorText, InsetCard, Row, Text, Tooltip } from '../ui';
import type { TaskCard } from '../../types/api';
import { CardIssueRef } from './CardIssueRef';
import { CardTypeChip } from './CardTypeChip';
import { MoveCardDialog } from './MoveCardDialog';
import { StatusBadge } from './StatusBadge';

export const CardBox = styled(InsetCard).attrs({
  as: 'article',
  $radius: 'sm',
  $gap: 1.5,
  $padding: 3,
})<{ $dragging?: boolean }>`
  cursor: grab;
  /* A long press must lift the card, not open the system menu or select/magnify its text (touch drag, D3). */
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  opacity: ${({ $dragging }) => ($dragging ? 0.4 : 1)};
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
`;

const Title = styled(Text)`
  margin: 0;
  flex: 1;
`;

/** Readable key of the card, e.g. SPEC-7 (feature 026). */
export const CardKey = styled(Text).attrs({ $mono: true, $tone: 'muted' })`
  display: block;
  font-size: ${({ theme }) => theme.fontSize['2xs']};
  letter-spacing: 0.02em;
`;

/** Key and type share the row above the title; the type chip sits at the opposite end of the key. */
const TopLine = styled(Row).attrs({ $justify: 'space-between', $gap: 1.5, $wrap: false })``;

const Heading = styled(Row).attrs({ $align: 'flex-start', $gap: 1.5, $wrap: false })``;

const EpicIcon = styled(Text).attrs({ $tone: 'muted' })`
  display: inline-flex;
  margin-top: ${({ theme }) => theme.space(0.5)};
`;

/** Batch-selection checkbox, shown only in selection mode (feature 037); enlarged on touch screens (FR-016). */
const SelectCheck = styled.input`
  align-self: flex-start;
  margin: 0 0 ${({ theme }) => theme.space(0.5)};
  width: 18px;
  height: 18px;
  accent-color: ${({ theme }) => theme.colors.primary};
  ${down('sm')} {
    width: 24px;
    height: 24px;
  }
`;

/** Linked cards show which epic they belong to; standalone cards show nothing (FR-012). */
function EpicBadge({ card }: { card: TaskCard }) {
  if (card.epic_id === null) return null;
  const label = card.epic_title ? `Épico: ${card.epic_title}` : 'Épico';
  return (
    <Tooltip content={label}>
      <EpicIcon aria-label={label} role="img">
        <Package size={12} />
      </EpicIcon>
    </Tooltip>
  );
}

const Meta = styled(Text).attrs({ $mono: true, $size: 'xs', $tone: 'muted', $truncate: true })`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(1)};
`;

const Error = styled(ErrorText)`
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
`;

const Conflict = styled(ErrorText)`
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
        <Title as="h4" $weight={600}>{card.title}</Title>
        <EpicBadge card={card} />
        {onMove && (
          <Button
            type="button"
            $variant="ghost"
            $size="icon"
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
          </Button>
        )}
      </Heading>
      <StatusBadge
        status={card.status}
        queuePosition={queuePosition}
        requestedBy={card.requested_by}
        currentUserId={currentUserId}
      />
      {card.type !== 'epic' && card.repository && (
        <Meta title={card.repository.slug}>
          <FolderGit2 size={11} aria-hidden /> {card.repository.label}
          {card.repository.unlinked ? ' (desvinculado)' : ''}
        </Meta>
      )}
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
      <CardIssueRef
        issueNumber={card.github_issue_number}
        issue={card.issue}
        repositorySlug={card.repository?.slug}
      />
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
    if ((event.target as HTMLElement).closest('button, a')) return;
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
        onClick={(event) => {
          if (selection) {
            selection.onToggle(card.id);
            return;
          }
          event.currentTarget.focus();
          onOpen(card);
        }}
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
