import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, Save } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import type { PipelinesTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Label, Muted, Panel, Row } from '../../styles/ui';
import { COLUMN_LABELS, KANBAN_COLUMNS, type Agent, type KanbanColumn, type Pipeline, type PipelineStep } from '../../types/api';
import { tabElementId, TabPanel } from '../layout/RouteTabs';
import { Grid, nextStepUid, PipelineBox } from './PipelineBox';
import type { StepDraft } from './StepEditor';

type Draft = Record<KanbanColumn, StepDraft[]>;

const toEntry = (s: PipelineStep): StepDraft => ({ uid: nextStepUid(), agent_id: s.agent_id, chain_previous: s.chain_previous });

function toDraft(p: Pipeline): Draft {
  return Object.fromEntries(KANBAN_COLUMNS.map((col) => [col, p.columns[col].steps.map(toEntry)])) as Draft;
}

/** Discover agents only read the repository and run the platform's own command (feature 019, R10). */
export const isDiscoverCompatible = (agent: Agent) => !agent.can_write && !agent.command;

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

const EmptyState = styled.div`
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
`;

const Toggle = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  cursor: pointer;
`;

export const PIPELINES_PANEL = 'pipelines-panel';

interface Props {
  projectId: string;
  /** Which tab is shown; the page keeps it in the URL. The phases tab is DeliveryPhasesTab (autosaved). */
  tab: Exclude<PipelinesTab, 'phases'>;
  /** Tab list, rendered below the save bar so saving stays reachable from both tabs. */
  tabs?: ReactNode;
  onOpenAgents: () => void;
}

/** The draft covers columns and discover, so switching between them keeps unsaved edits and one save stores both. */
export function PipelineSettings({ projectId, tab, tabs, onOpenAgents }: Props) {
  const queryClient = useQueryClient();
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [draft, setDraft] = useState<Draft | null>(null);
  // Discover agent id ('' = none); kept apart because the discover pipeline has a single step without chaining.
  const [discover, setDiscover] = useState('');
  const [discoverTouched, setDiscoverTouched] = useState(false);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (pipeline.data && !dirty) {
      setDraft(toDraft(pipeline.data));
      setDiscover(pipeline.data.discover?.[0]?.agent_id ?? '');
      setDiscoverTouched(false);
    }
  }, [pipeline.data, dirty]);

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const steps = (column: KanbanColumn) => d[column].map(({ agent_id, chain_previous }) => ({ agent_id, chain_previous }));
      const current = pipeline.data!;
      // Phases are autosaved by DeliveryPhasesTab: sending them here would overwrite them with a stale draft.
      return api.updatePipeline(projectId, {
        columns: Object.fromEntries(
          KANBAN_COLUMNS.map((c) => [c, { steps: steps(c), auto_advance: current.columns[c].auto_advance }]),
        ),
        // Omitted = unchanged (an API without discover support never sees the field unless the user edited it).
        ...(current.discover !== undefined || discoverTouched ? { discover: discover ? [{ agent_id: discover }] : [] } : {}),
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
  if (catalog.length === 0) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        {tabs}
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

  const update = (key: KanbanColumn) => (entries: StepDraft[]) => {
    setDraft({ ...draft, [key]: entries });
    setDirty(true);
  };
  const known = new Set(catalog.map((a) => a.id));
  const invalid =
    Object.values(draft).some((entries) => entries.some((e) => !known.has(e.agent_id))) ||
    (discover !== '' && !known.has(discover));
  const discoverAgents = catalog.filter(isDiscoverCompatible);
  const linked = catalog.find((a) => a.id === discover);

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
        {tab === 'columns' && (
          <Grid>
            {KANBAN_COLUMNS.map((column) => (
              <PipelineBox
                key={column}
                title={COLUMN_LABELS[column]}
                entries={draft[column]}
                agents={catalog}
                onChange={update(column)}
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
        {tab === 'discover' && (
          <Panel data-testid="pipeline-discover" style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 560 }}>
            <strong>Agente de Discover</strong>
            <Muted>
              Conversa com você para refinar ideias até virarem um PRD. Precisa ser somente leitura e sem comando próprio.
            </Muted>
            <Label>
              Agente
              <Select
                aria-label="Agente de Discover"
                value={discover}
                onChange={(e) => {
                  setDiscover(e.target.value);
                  setDiscoverTouched(true);
                  setDirty(true);
                }}
              >
                <option value="">Nenhum</option>
                {discoverAgents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
                {linked && !isDiscoverCompatible(linked) && (
                  <option value={linked.id}>{linked.name} (incompatível)</option>
                )}
              </Select>
            </Label>
            {linked && !isDiscoverCompatible(linked) && (
              <ErrorText>O agente vinculado pode gravar ou tem comando próprio: escolha outro agente.</ErrorText>
            )}
            {discover === '' && <Muted>Sem agente vinculado, o Discover fica bloqueado neste projeto.</Muted>}
            {discoverAgents.length === 0 && (
              <Muted>Nenhum agente compatível: cadastre um agente sem permissão de escrita e sem comando.</Muted>
            )}
          </Panel>
        )}
      </TabPanel>
    </div>
  );
}
