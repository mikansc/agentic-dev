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
import { GripVertical, Lock, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import styled from 'styled-components';
import { Button, Muted, Row } from '../../styles/ui';
import type { Agent, ProjectPhase } from '../../types/api';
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

export function RemoveDialog({ phase, onConfirm, onClose }: { phase: ProjectPhase; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal title={`Remover a fase "${phase.name}"`} onClose={onClose}>
      <Muted>
        {phase.agent_count === 0
          ? 'Esta fase não tem agentes configurados.'
          : `Esta fase tem ${phase.agent_count} ${phase.agent_count === 1 ? 'agente configurado' : 'agentes configurados'}; essa configuração será perdida. Os agentes continuam no catálogo.`}
      </Muted>
      <Muted>Entregas arquivadas mantêm o relatório com esta fase. A fase é removida ao confirmar.</Muted>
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
  phase: ProjectPhase;
  disabledStructure: boolean;
  pending: boolean;
  onEdit: (phase: ProjectPhase) => void;
  onRemove: (phase: ProjectPhase) => void;
}

function PhaseSteps({ phase, stepsByKey, agents, onStepsChange, onOpenAgents, disabled }: StepProps & { phase: ProjectPhase; disabled: boolean }) {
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

function MoreMenu({ phase, disabled, onRemove }: { phase: ProjectPhase; disabled: boolean; onRemove: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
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

/** Execution's agents live in the Kanban columns, so its card only points there (research R8 of feature 023). */
function FixedCard({
  phase,
  onEdit,
  onGoToColumns,
  ...steps
}: StepProps & Pick<CardProps, 'phase' | 'onEdit'> & { onGoToColumns: () => void }) {
  return (
    <Card data-testid={`phase-card-${phase.key}`}>
      <Head>
        <LockIcon role="img" aria-label="Fase fixa" title="Fase fixa">
          <Lock size={14} aria-hidden />
        </LockIcon>
        <Title title={phase.name}>{phase.name}</Title>
        <Button type="button" $variant="ghost" aria-label={`Editar ${phase.name}`} onClick={() => onEdit(phase)}>
          <Pencil size={14} />
        </Button>
      </Head>
      {phase.description && <Description>{phase.description}</Description>}
      {phase.key === 'execution' ? (
        <>
          <Muted>Os agentes da Execução são configurados nas colunas do Kanban.</Muted>
          <div>
            <Button type="button" $variant="ghost" onClick={onGoToColumns}>
              Colunas do Kanban
            </Button>
          </div>
        </>
      ) : (
        <PhaseSteps phase={phase} disabled={false} {...steps} />
      )}
    </Card>
  );
}

interface Props extends StepProps {
  phases: ProjectPhase[];
  /** Active deliveries: adding, moving and removing are off; editing the texts stays on. */
  disabledStructure: boolean;
  /** Phases added on screen whose key the server has not returned yet. */
  pendingKeys: Set<string>;
  onEdit: (phase: ProjectPhase) => void;
  onRemove: (phase: ProjectPhase) => void;
  /** `toIndex` counts the free phases only. */
  onMove: (key: string, toIndex: number) => void;
  onGoToColumns: () => void;
}

/**
 * One horizontal row of phase cards, each with its title, description and steps (feature 024).
 * Phases and steps sort in separate dnd-kit contexts, each started only from its own handle.
 * Only the free phases are sortable; the fixed ones are rendered after the sortable context,
 * so nothing can be dropped after them (FR-010).
 */
export function PhaseCardRow({ phases, disabledStructure, pendingKeys, onEdit, onRemove, onMove, onGoToColumns, ...steps }: Props) {
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const free = phases.filter((p) => !p.fixed);
  const fixed = phases.filter((p) => p.fixed);
  const nameOf = (id: UniqueIdentifier) => phases.find((p) => p.key === id)?.name ?? String(id);
  const positionOf = (id: UniqueIdentifier) => free.findIndex((p) => p.key === id) + 1;
  const announcements: Announcements = {
    onDragStart: ({ active }) => `Fase ${nameOf(active.id)} selecionada, na posição ${positionOf(active.id)}.`,
    onDragOver: ({ active, over }) =>
      over ? `Fase ${nameOf(active.id)} sobre a posição ${positionOf(over.id)}.` : `Fase ${nameOf(active.id)} fora da lista.`,
    onDragEnd: ({ active, over }) =>
      over ? `Fase ${nameOf(active.id)} solta na posição ${positionOf(over.id)}.` : `Fase ${nameOf(active.id)} solta.`,
    onDragCancel: ({ active }) => `Movimento cancelado. A fase ${nameOf(active.id)} voltou à posição original.`,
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
      <CardRow aria-label="Fases da entrega">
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
          <FixedCard key={phase.key} phase={phase} onEdit={onEdit} onGoToColumns={onGoToColumns} {...steps} />
        ))}
      </CardRow>
    </DndContext>
  );
}
