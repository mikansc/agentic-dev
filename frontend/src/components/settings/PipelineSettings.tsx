import { closestCenter, DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, Plus, Save } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import type { PipelinesTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import {
  COLUMN_LABELS,
  KANBAN_COLUMNS,
  type Agent,
  type DeliveryPhase,
  type KanbanColumn,
  type Pipeline,
  type PipelineStep,
} from '../../types/api';
import { tabElementId, TabPanel } from '../layout/RouteTabs';
import { PhaseListEditor } from './PhaseListEditor';
import { StepEditor, type StepDraft } from './StepEditor';

type Entry = StepDraft;
type DraftKey = `phase:${DeliveryPhase}` | `column:${KanbanColumn}`;
type Draft = Record<DraftKey, Entry[]>;

let uidCounter = 0;
const nextUid = () => `a${++uidCounter}`;

const toEntry = (s: PipelineStep): Entry => ({ uid: nextUid(), agent_id: s.agent_id, chain_previous: s.chain_previous });

function toDraft(p: Pipeline): Draft {
  const draft = {} as Draft;
  for (const phase of p.phases) draft[`phase:${phase.key}`] = phase.steps.map(toEntry);
  for (const col of KANBAN_COLUMNS) draft[`column:${col}`] = p.columns[col].steps.map(toEntry);
  return draft;
}

/** The first step has no previous answer to chain from. */
const normalize = (entries: Entry[]): Entry[] =>
  entries.map((e, i) => (i === 0 && e.chain_previous ? { ...e, chain_previous: false } : e));

const EmptyState = styled.div`
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
`;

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
  agents,
  onChange,
  onOpenAgents,
  extra,
}: {
  title: string;
  entries: Entry[];
  agents: Agent[];
  onChange: (entries: Entry[]) => void;
  onOpenAgents: () => void;
  extra?: React.ReactNode;
}) {
  const sensors = useSensors(useSensor(PointerSensor));
  const change = (next: Entry[]) => onChange(normalize(next));
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const from = entries.findIndex((e) => e.uid === active.id);
    const to = entries.findIndex((e) => e.uid === over.id);
    change(arrayMove(entries, from, to));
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
              <StepEditor
                key={entry.uid}
                step={entry}
                index={index}
                agents={agents}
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
          onClick={() => change([...entries, { uid: nextUid(), agent_id: agents[0]!.id, chain_previous: false }])}
        >
          <Plus size={14} /> Passo
        </Button>
      </div>
    </Panel>
  );
}

export const PIPELINES_PANEL = 'pipelines-panel';

interface Props {
  projectId: string;
  /** Which half of the pipeline is shown; the page keeps it in the URL. */
  tab: PipelinesTab;
  /** Tab list, rendered below the save bar so saving stays reachable from both tabs. */
  tabs?: ReactNode;
  onOpenAgents: () => void;
}

/** The draft covers phases and columns, so switching tabs keeps unsaved edits and one save stores both. */
export function PipelineSettings({ projectId, tab, tabs, onOpenAgents }: Props) {
  const queryClient = useQueryClient();
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (pipeline.data && !dirty) setDraft(toDraft(pipeline.data));
  }, [pipeline.data, dirty]);

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const steps = (key: DraftKey) => (d[key] ?? []).map(({ agent_id, chain_previous }) => ({ agent_id, chain_previous }));
      const current = pipeline.data!;
      return api.updatePipeline(projectId, {
        phases: Object.fromEntries(current.phases.map((p) => [p.key, steps(`phase:${p.key}`)])),
        columns: Object.fromEntries(
          KANBAN_COLUMNS.map((c) => [c, { steps: steps(`column:${c}`), auto_advance: current.columns[c].auto_advance }]),
        ),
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

  if (pipeline.error || agents.error) return <ErrorText>{errorMessage(pipeline.error ?? agents.error)}</ErrorText>;
  if (pipeline.isLoading || agents.isLoading || !draft) return <Muted>Carregando pipeline…</Muted>;
  const catalog = agents.data ?? [];
  // Editing the phases themselves needs no agents, so it is shown even before the first one exists.
  const phaseEditor = tab === 'phases' ? <PhaseListEditor projectId={projectId} /> : null;
  if (catalog.length === 0) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        {phaseEditor}
        <Panel>
          <EmptyState>
            <strong>Nenhum agente cadastrado</strong>
            <Muted>Os pipelines são montados escolhendo agentes do catálogo do projeto. Cadastre o primeiro agente para começar.</Muted>
            <Button $variant="primary" onClick={onOpenAgents}>
              <BrainCircuit size={14} /> Cadastrar agente
            </Button>
          </EmptyState>
        </Panel>
      </div>
    );
  }

  const update = (key: DraftKey) => (entries: Entry[]) => {
    setDraft({ ...draft, [key]: entries });
    setDirty(true);
  };
  const known = new Set(catalog.map((a) => a.id));
  const invalid = Object.values(draft).some((entries) => entries.some((e) => !known.has(e.agent_id)));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Row $justify="space-between">
        <Muted>Escolha os agentes de cada etapa. A ordem define a sequência: um passo só inicia se o anterior concluir com sucesso.</Muted>
        <Button $variant="primary" onClick={() => save.mutate(draft)} disabled={!dirty || invalid || save.isPending}>
          <Save size={14} /> Salvar pipeline
        </Button>
      </Row>
      {invalid && <ErrorText>Há passos com um agente que não existe mais: escolha outro agente ou remova o passo.</ErrorText>}
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}

      {tabs}
      <TabPanel id={PIPELINES_PANEL} aria-labelledby={tabElementId(PIPELINES_PANEL, tab)}>
        {tab === 'phases' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {phaseEditor}
            <Grid>
              {pipeline.data!.phases.map(({ key, name }) => (
                <PipelineBox
                  key={key}
                  title={name}
                  entries={draft[`phase:${key}`] ?? []}
                  agents={catalog}
                  onChange={update(`phase:${key}`)}
                  onOpenAgents={onOpenAgents}
                />
              ))}
            </Grid>
          </div>
        )}
        {tab === 'columns' && (
          <Grid>
            {KANBAN_COLUMNS.map((column) => (
              <PipelineBox
                key={column}
                title={COLUMN_LABELS[column]}
                entries={draft[`column:${column}`]}
                agents={catalog}
                onChange={update(`column:${column}`)}
                onOpenAgents={onOpenAgents}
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
        )}
      </TabPanel>
    </div>
  );
}
