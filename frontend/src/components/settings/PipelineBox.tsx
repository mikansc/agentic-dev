import { closestCenter, DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Plus } from 'lucide-react';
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

/** Steps of one pipeline or column; every change (add, swap, reorder, chain, remove) calls `onChange` once. */
export function StepList({
  entries,
  agents,
  onChange,
  onOpenAgents,
  disabled = false,
}: {
  entries: StepDraft[];
  agents: Agent[];
  onChange: (entries: StepDraft[]) => void;
  onOpenAgents: () => void;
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
  const first = agents[0];
  return (
    <>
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
          disabled={disabled || !first}
          onClick={() => first && change([...entries, { uid: nextStepUid(), agent_id: first.id, chain_previous: false }])}
        >
          <Plus size={14} /> Passo
        </Button>
      </div>
    </>
  );
}

/** A column's (or pipeline's) box: title, optional `extra` next to it, and its steps. */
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
  return (
    <Panel data-testid={`pipeline-${title}`} aria-disabled={disabled || undefined}>
      <Row $justify="space-between">
        <strong>{title}</strong>
        {extra}
      </Row>
      <StepList entries={entries} agents={agents} onChange={onChange} onOpenAgents={onOpenAgents} disabled={disabled} />
    </Panel>
  );
}
