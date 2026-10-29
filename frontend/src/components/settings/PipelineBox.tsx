import { closestCenter, DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Lock, Plus } from 'lucide-react';
import type { ReactNode } from 'react';
import styled from 'styled-components';
import { Button, Muted, Panel, Row } from '../../styles/ui';
import type { Agent } from '../../types/api';
import { StepEditor, type StepDraft } from './StepEditor';

let uidCounter = 0;
export const nextStepUid = () => `a${++uidCounter}`;

/** The first step has no previous answer to chain from. */
const normalize = (entries: StepDraft[]): StepDraft[] =>
  entries.map((e, i) => (i === 0 && e.chain_previous ? { ...e, chain_previous: false } : e));

export const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
`;

const Agents = styled.ol`
  margin: 8px 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

/** Steps of one phase or column; every change (add, swap, reorder, chain, remove) calls `onChange` once. */
export function PipelineBox({
  title,
  entries,
  agents,
  onChange,
  onOpenAgents,
  extra,
  disabled = false,
}: {
  title: string;
  entries: StepDraft[];
  agents: Agent[];
  onChange: (entries: StepDraft[]) => void;
  onOpenAgents: () => void;
  extra?: ReactNode;
  disabled?: boolean;
}) {
  const sensors = useSensors(useSensor(PointerSensor));
  const change = (next: StepDraft[]) => onChange(normalize(next));
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const from = entries.findIndex((e) => e.uid === active.id);
    const to = entries.findIndex((e) => e.uid === over.id);
    change(arrayMove(entries, from, to));
  };
  return (
    <Panel data-testid={`pipeline-${title}`} aria-disabled={disabled || undefined}>
      <Row $justify="space-between">
        <strong>{title}</strong>
        {extra}
      </Row>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={entries.map((e) => e.uid)} strategy={verticalListSortingStrategy} disabled={disabled}>
          <Agents>
            {entries.map((entry, index) => (
              <StepEditor
                key={entry.uid}
                step={entry}
                index={index}
                agents={agents}
                disabled={disabled}
                onChange={(step) => change(entries.map((e) => (e.uid === entry.uid ? step : e)))}
                onRemove={() => change(entries.filter((e) => e.uid !== entry.uid))}
                onOpenAgent={onOpenAgents}
              />
            ))}
          </Agents>
        </SortableContext>
      </DndContext>
      {entries.length === 0 && <Muted>Nenhum passo — a etapa não dispara execução.</Muted>}
      <div style={{ marginTop: 8 }}>
        <Button
          type="button"
          disabled={disabled}
          onClick={() => change([...entries, { uid: nextStepUid(), agent_id: agents[0]!.id, chain_previous: false }])}
        >
          <Plus size={14} /> Passo
        </Button>
      </div>
    </Panel>
  );
}

/** Execution's agents live in the Kanban columns, so its box only points there (research R8). */
export function LockedPhaseBox({ title, onGoToColumns }: { title: string; onGoToColumns: () => void }) {
  return (
    <Panel data-testid={`pipeline-${title}`} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <Row>
        <Lock size={14} aria-hidden />
        <strong>{title}</strong>
      </Row>
      <Muted>Os agentes da Execução são configurados nas colunas do Kanban.</Muted>
      <div>
        <Button type="button" $variant="ghost" onClick={onGoToColumns}>
          Colunas do Kanban
        </Button>
      </div>
    </Panel>
  );
}
