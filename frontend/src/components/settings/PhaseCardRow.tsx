import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type UniqueIdentifier,
} from '@dnd-kit/core';
import { horizontalListSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from '@dnd-kit/sortable';
import { FastForward, FileInput, FileOutput, GripVertical, Lock, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import styled from 'styled-components';
import { Button, Muted, Row } from '../../styles/ui';
import type { Agent } from '../../types/api';
import { Modal } from '../layout/Modal';
import { StepList } from './PipelineBox';
import type { StepDraft } from './StepEditor';

const CardRow = styled.ol`
  list-style: none;
  margin: 0;
  padding: 2px 2px 8px;
  display: flex;
  flex-wrap: nowrap;
  align-items: flex-start;
  overflow-x: auto;
  gap: ${({ theme }) => theme.space(2)};
`;

const Card = styled.li<{ $pending?: boolean }>`
  flex: 0 0 320px;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  opacity: ${({ $pending }) => ($pending ? 0.7 : 1)};
  position: relative;
`;

const Head = styled.div`
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
`;

const Title = styled.strong`
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const Description = styled(Muted)`
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
`;

const Handle = styled.button`
  border: none;
  background: none;
  padding: 2px;
  display: inline-flex;
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: grab;
  touch-action: none;
  &[aria-disabled='true'] {
    cursor: not-allowed;
    opacity: 0.5;
  }
`;

const LockIcon = styled.span`
  display: inline-flex;
  padding: 2px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Menu = styled.div`
  position: absolute;
  top: 36px;
  right: 8px;
  z-index: 5;
  min-width: 120px;
  padding: 4px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surface};
  box-shadow: ${({ theme }) => theme.shadow};
`;

/** An item of the row: a board column (feature 026). The row was first written for the delivery phases,
 * removed by feature 029, hence the "phase" names below. */
export interface RowItem {
  key: string;
  name: string;
  description: string | null;
  position: number;
  /** The fixed columns (initial and final): renamable, never removed or moved. */
  fixed: boolean;
  agent_count: number;
  auto_advance?: boolean;
  /** Handoff flags of a board column (feature 027). */
  handoff_produces?: boolean;
  handoff_consumes?: boolean;
}

/** Words of the row's items: delivery phases, or the columns of a board (feature 026). */
export interface RowNoun {
  /** "fase" / "coluna". */
  one: string;
  /** "Esta fase" / "Esta coluna". */
  this: string;
  /** Second line of the remove dialog. */
  removeNote: string;
}

export const PHASE_NOUN: RowNoun = {
  one: 'fase',
  this: 'Esta fase',
  removeNote: 'A fase é removida ao confirmar.',
};

export const COLUMN_NOUN: RowNoun = {
  one: 'coluna',
  this: 'Esta coluna',
  removeNote: 'Cards arquivados mantêm a referência a esta coluna. A coluna é removida ao confirmar.',
};

export function RemoveDialog({
  phase,
  noun = PHASE_NOUN,
  onConfirm,
  onClose,
}: {
  phase: RowItem;
  noun?: RowNoun;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Modal title={`Remover a ${noun.one} "${phase.name}"`} onClose={onClose}>
      <Muted>
        {phase.agent_count === 0
          ? `${noun.this} não tem agentes configurados.`
          : `${noun.this} tem ${phase.agent_count} ${phase.agent_count === 1 ? 'agente configurado' : 'agentes configurados'}; essa configuração será perdida. Os agentes continuam no catálogo.`}
      </Muted>
      <Muted>{noun.removeNote}</Muted>
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button $variant="danger" type="button" onClick={onConfirm}>
          <Trash2 size={14} /> Remover
        </Button>
      </Row>
    </Modal>
  );
}

/** What every card needs to show and change its phase's steps. */
interface StepProps {
  stepsByKey: Record<string, StepDraft[]>;
  agents: Agent[];
  onStepsChange: (phaseKey: string, steps: StepDraft[]) => void;
  onOpenAgents: () => void;
}

interface CardProps extends StepProps {
  phase: RowItem;
  disabledStructure: boolean;
  pending: boolean;
  onEdit: (phase: RowItem) => void;
  onRemove: (phase: RowItem) => void;
}

/** Shown on columns that move their cards on when the agents succeed (feature 026). */
function AutoAdvanceIcon({ phase }: { phase: RowItem }) {
  if (!phase.auto_advance) return null;
  return (
    <LockIcon role="img" aria-label="Avança automaticamente" title="Avança automaticamente">
      <FastForward size={14} aria-hidden />
    </LockIcon>
  );
}

/** Shown on columns that produce and/or consume handoff (feature 027), so the modal need not be opened. */
function HandoffIcons({ phase }: { phase: RowItem }) {
  if (!phase.handoff_produces && !phase.handoff_consumes) return null;
  return (
    <>
      {phase.handoff_produces && (
        <LockIcon role="img" aria-label="Produz handoff" title="Produz handoff">
          <FileOutput size={14} aria-hidden />
        </LockIcon>
      )}
      {phase.handoff_consumes && (
        <LockIcon role="img" aria-label="Consome handoff" title="Consome handoff">
          <FileInput size={14} aria-hidden />
        </LockIcon>
      )}
    </>
  );
}

function PhaseSteps({ phase, stepsByKey, agents, onStepsChange, onOpenAgents, disabled }: StepProps & { phase: RowItem; disabled: boolean }) {
  return (
    <StepList
      entries={stepsByKey[phase.key] ?? []}
      agents={agents}
      disabled={disabled}
      onChange={(steps) => onStepsChange(phase.key, steps)}
      onOpenAgents={onOpenAgents}
    />
  );
}

function MoreMenu({ phase, disabled, onRemove }: { phase: RowItem; disabled: boolean; onRemove: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [open]);
  return (
    <div ref={ref}>
      <Button
        ref={trigger}
        type="button"
        $variant="ghost"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Mais ações de ${phase.name}`}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
      >
        <MoreHorizontal size={14} />
      </Button>
      {open && (
        <Menu role="menu" aria-label={`Ações de ${phase.name}`}>
          <Button
            type="button"
            $variant="ghost"
            role="menuitem"
            autoFocus
            onClick={() => {
              // The item leaves with the menu: the modal must remember the trigger as the one that opened it.
              trigger.current?.focus();
              setOpen(false);
              onRemove();
            }}
          >
            <Trash2 size={14} /> Remover
          </Button>
        </Menu>
      )}
    </div>
  );
}

function FreeCard({ phase, disabledStructure, pending, onEdit, onRemove, ...steps }: CardProps) {
  const disabled = disabledStructure || pending;
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition } = useSortable({
    id: phase.key,
    disabled,
  });
  // Horizontal axis only: the y offset is dropped instead of adding @dnd-kit/modifiers.
  const style = { transform: transform ? `translate3d(${transform.x}px, 0, 0)` : undefined, transition };
  return (
    <Card ref={setNodeRef} style={style} $pending={pending} data-testid={`phase-card-${phase.key}`}>
      <Head>
        <Handle
          ref={setActivatorNodeRef}
          type="button"
          {...attributes}
          {...listeners}
          aria-label={`Reordenar ${phase.name}`}
          aria-disabled={disabled}
        >
          <GripVertical size={14} aria-hidden />
        </Handle>
        <Title title={phase.name}>{phase.name}</Title>
        <AutoAdvanceIcon phase={phase} />
        <HandoffIcons phase={phase} />
        <Button type="button" $variant="ghost" aria-label={`Editar ${phase.name}`} disabled={pending} onClick={() => onEdit(phase)}>
          <Pencil size={14} />
        </Button>
        <MoreMenu phase={phase} disabled={disabled} onRemove={() => onRemove(phase)} />
      </Head>
      {phase.description && <Description>{phase.description}</Description>}
      <PhaseSteps phase={phase} disabled={pending} {...steps} />
    </Card>
  );
}

/** A fixed item (a board's initial and final columns): editable texts, never moved or removed. */
function FixedCard({
  phase,
  noun,
  onEdit,
  ...steps
}: StepProps & Pick<CardProps, 'phase' | 'onEdit'> & { noun: RowNoun }) {
  const fixedLabel = `${noun.one[0]!.toUpperCase()}${noun.one.slice(1)} fixa`;
  return (
    <Card data-testid={`phase-card-${phase.key}`}>
      <Head>
        <LockIcon role="img" aria-label={fixedLabel} title={fixedLabel}>
          <Lock size={14} aria-hidden />
        </LockIcon>
        <Title title={phase.name}>{phase.name}</Title>
        <AutoAdvanceIcon phase={phase} />
        <HandoffIcons phase={phase} />
        <Button type="button" $variant="ghost" aria-label={`Editar ${phase.name}`} onClick={() => onEdit(phase)}>
          <Pencil size={14} />
        </Button>
      </Head>
      {phase.description && <Description>{phase.description}</Description>}
      <PhaseSteps phase={phase} disabled={false} {...steps} />
    </Card>
  );
}

interface Props extends StepProps {
  phases: RowItem[];
  /** Active deliveries: adding, moving and removing are off; editing the texts stays on. */
  disabledStructure: boolean;
  /** Phases added on screen whose key the server has not returned yet. */
  pendingKeys: Set<string>;
  onEdit: (phase: RowItem) => void;
  onRemove: (phase: RowItem) => void;
  /** `toIndex` counts the free phases only. */
  onMove: (key: string, toIndex: number) => void;
  /** Phases by default; the columns of a board reuse the row (feature 026). */
  noun?: RowNoun;
  ariaLabel?: string;
}

/**
 * One horizontal row of phase cards, each with its title, description and steps (feature 024).
 * Phases and steps sort in separate dnd-kit contexts, each started only from its own handle.
 * Only the free phases are sortable; the fixed ones are rendered outside the sortable context — the
 * leading ones (a board's initial column) before it, the others after it — so nothing can be dropped
 * past them (FR-010).
 */
export function PhaseCardRow({
  phases,
  disabledStructure,
  pendingKeys,
  onEdit,
  onRemove,
  onMove,
  noun = PHASE_NOUN,
  ariaLabel = 'Colunas',
  ...steps
}: Props) {
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const free = phases.filter((p) => !p.fixed);
  const firstFree = phases.findIndex((p) => !p.fixed);
  const leading = firstFree === -1 ? [] : phases.slice(0, firstFree);
  const fixed = phases.filter((p) => p.fixed && !leading.includes(p));
  const Noun = `${noun.one[0]!.toUpperCase()}${noun.one.slice(1)}`;
  const nameOf = (id: UniqueIdentifier) => phases.find((p) => p.key === id)?.name ?? String(id);
  const positionOf = (id: UniqueIdentifier) => free.findIndex((p) => p.key === id) + 1;
  const announcements: Announcements = {
    onDragStart: ({ active }) => `${Noun} ${nameOf(active.id)} selecionada, na posição ${positionOf(active.id)}.`,
    onDragOver: ({ active, over }) =>
      over ? `${Noun} ${nameOf(active.id)} sobre a posição ${positionOf(over.id)}.` : `${Noun} ${nameOf(active.id)} fora da lista.`,
    onDragEnd: ({ active, over }) =>
      over ? `${Noun} ${nameOf(active.id)} solta na posição ${positionOf(over.id)}.` : `${Noun} ${nameOf(active.id)} solta.`,
    onDragCancel: ({ active }) => `Movimento cancelado. A ${noun.one} ${nameOf(active.id)} voltou à posição original.`,
  };

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const to = free.findIndex((p) => p.key === over.id);
    if (to !== -1) onMove(String(active.id), to);
  };

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragEnd={onDragEnd}
      accessibility={{
        announcements,
        screenReaderInstructions: {
          draggable:
            'Para reordenar, pressione espaço ou enter, use as setas para mover e pressione espaço ou enter de novo para soltar. Esc cancela.',
        },
      }}
    >
      <CardRow aria-label={ariaLabel}>
        {leading.map((phase) => (
          <FixedCard key={phase.key} phase={phase} noun={noun} onEdit={onEdit} {...steps} />
        ))}
        <SortableContext items={free.map((p) => p.key)} strategy={horizontalListSortingStrategy}>
          {free.map((phase) => (
            <FreeCard
              key={phase.key}
              phase={phase}
              disabledStructure={disabledStructure}
              pending={pendingKeys.has(phase.key)}
              onEdit={onEdit}
              onRemove={onRemove}
              {...steps}
            />
          ))}
        </SortableContext>
        {fixed.map((phase) => (
          <FixedCard key={phase.key} phase={phase} noun={noun} onEdit={onEdit} {...steps} />
        ))}
      </CardRow>
    </DndContext>
  );
}
