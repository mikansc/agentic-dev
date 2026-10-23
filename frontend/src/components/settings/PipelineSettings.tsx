import { closestCenter, DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Save } from 'lucide-react';
import { useEffect, useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import {
  COLUMN_LABELS,
  DELIVERY_PHASES,
  KANBAN_COLUMNS,
  PHASE_LABELS,
  type AgentSpec,
  type DeliveryPhase,
  type KanbanColumn,
  type Pipeline,
} from '../../types/api';
import { AgentEditor } from './AgentEditor';

type Entry = { uid: string; agent: AgentSpec };
type DraftKey = `phase:${DeliveryPhase}` | `column:${KanbanColumn}`;
type Draft = Record<DraftKey, Entry[]>;

let uidCounter = 0;
const nextUid = () => `a${++uidCounter}`;

function toDraft(p: Pipeline): Draft {
  const draft = {} as Draft;
  for (const phase of DELIVERY_PHASES) draft[`phase:${phase}`] = p.phases[phase].map((agent) => ({ uid: nextUid(), agent }));
  for (const col of KANBAN_COLUMNS) draft[`column:${col}`] = p.columns[col].agents.map((agent) => ({ uid: nextUid(), agent }));
  return draft;
}

const Grid = styled.div`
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

const Toggle = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  cursor: pointer;
`;

function PipelineBox({
  title,
  entries,
  onChange,
  extra,
}: {
  title: string;
  entries: Entry[];
  onChange: (entries: Entry[]) => void;
  extra?: React.ReactNode;
}) {
  const sensors = useSensors(useSensor(PointerSensor));
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const from = entries.findIndex((e) => e.uid === active.id);
    const to = entries.findIndex((e) => e.uid === over.id);
    onChange(arrayMove(entries, from, to));
  };
  return (
    <Panel data-testid={`pipeline-${title}`}>
      <Row $justify="space-between">
        <strong>{title}</strong>
        {extra}
      </Row>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={entries.map((e) => e.uid)} strategy={verticalListSortingStrategy}>
          <Agents>
            {entries.map((entry, index) => (
              <AgentEditor
                key={entry.uid}
                uid={entry.uid}
                index={index}
                agent={entry.agent}
                onChange={(agent) => onChange(entries.map((e) => (e.uid === entry.uid ? { ...e, agent } : e)))}
                onRemove={() => onChange(entries.filter((e) => e.uid !== entry.uid))}
              />
            ))}
          </Agents>
        </SortableContext>
      </DndContext>
      {entries.length === 0 && <Muted>Nenhum agente — a etapa não dispara execução.</Muted>}
      <div style={{ marginTop: 8 }}>
        <Button
          type="button"
          onClick={() => onChange([...entries, { uid: nextUid(), agent: { name: '', prompt: '', skills: [] } }])}
        >
          <Plus size={14} /> Agente
        </Button>
      </div>
    </Panel>
  );
}

export function PipelineSettings({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (pipeline.data && !dirty) setDraft(toDraft(pipeline.data));
  }, [pipeline.data, dirty]);

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const agents = (key: DraftKey) => d[key].map((e) => e.agent);
      const current = pipeline.data!;
      return api.updatePipeline(projectId, {
        phases: Object.fromEntries(DELIVERY_PHASES.map((p) => [p, agents(`phase:${p}`)])) as Pipeline['phases'],
        columns: Object.fromEntries(
          KANBAN_COLUMNS.map((c) => [c, { agents: agents(`column:${c}`), auto_advance: current.columns[c].auto_advance }]),
        ) as Pipeline['columns'],
      });
    },
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.pipeline(projectId), data);
      setDirty(false);
    },
  });

  const autoAdvance = useMutation({
    mutationFn: ({ column, value }: { column: KanbanColumn; value: boolean }) => api.setAutoAdvance(projectId, column, value),
    onSuccess: (data) =>
      queryClient.setQueryData<Pipeline>(queryKeys.pipeline(projectId), (old) =>
        old ? { ...old, columns: Object.fromEntries(KANBAN_COLUMNS.map((c) => [c, { ...old.columns[c], auto_advance: data.columns[c].auto_advance }])) as Pipeline['columns'] } : data,
      ),
  });

  if (pipeline.isLoading || !draft) return <Muted>Carregando pipeline…</Muted>;
  if (pipeline.error) return <ErrorText>{errorMessage(pipeline.error)}</ErrorText>;

  const update = (key: DraftKey) => (entries: Entry[]) => {
    setDraft({ ...draft, [key]: entries });
    setDirty(true);
  };
  const invalid = Object.values(draft).some((entries) => entries.some((e) => !e.agent.name.trim()));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Row $justify="space-between">
        <Muted>A ordem da lista define a sequência de execução: o agente seguinte só inicia se o anterior concluir com sucesso.</Muted>
        <Button $variant="primary" onClick={() => save.mutate(draft)} disabled={!dirty || invalid || save.isPending}>
          <Save size={14} /> Salvar pipeline
        </Button>
      </Row>
      {invalid && <ErrorText>Todo agente precisa de um nome.</ErrorText>}
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}

      <h3 style={{ margin: 0 }}>Fases da entrega</h3>
      <Grid>
        {DELIVERY_PHASES.map((phase) => (
          <PipelineBox key={phase} title={PHASE_LABELS[phase]} entries={draft[`phase:${phase}`]} onChange={update(`phase:${phase}`)} />
        ))}
      </Grid>

      <h3 style={{ margin: 0 }}>Colunas do Kanban</h3>
      <Grid>
        {KANBAN_COLUMNS.map((column) => (
          <PipelineBox
            key={column}
            title={COLUMN_LABELS[column]}
            entries={draft[`column:${column}`]}
            onChange={update(`column:${column}`)}
            extra={
              <Toggle>
                <input
                  type="checkbox"
                  aria-label={`Auto-advance ${COLUMN_LABELS[column]}`}
                  checked={pipeline.data?.columns[column].auto_advance ?? false}
                  disabled={autoAdvance.isPending || column === 'production'}
                  onChange={(e) => autoAdvance.mutate({ column, value: e.target.checked })}
                />
                Auto-advance
              </Toggle>
            }
          />
        ))}
      </Grid>
    </div>
  );
}
