import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, Save } from 'lucide-react';
import { useEffect, useEffectEvent, useState, type ReactNode } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import type { PipelinesTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, EmptyState, ErrorText, Label, Muted, Panel, Row, SectionHeader, Select, Stack, TabPanel, tabElementId } from '../ui';
import { modelLabel, type Agent } from '../../types/api';
import { AgentEditLink } from '../agents/AgentEditLink';
import { CanWriteBadge } from '../agents/AgentCatalog';
import { GlobalBadge, agentOptionLabel } from '../agents/GlobalBadge';

/** Discover agents only read the repository and run the platform's own command (feature 019, R10). */
export const isDiscoverCompatible = (agent: Agent) => !agent.can_write && !agent.command;

export const PIPELINES_PANEL = 'pipelines-panel';

/** What each project-level pipeline does, and whether its agent must be read-only (a resumed chat). */
const PIPELINES: Record<PipelinesTab, { title: string; help: string; chat: boolean; empty: string }> = {
  discover: {
    title: 'Agente de Discover',
    help: 'Conversa com você para refinar ideias até virarem um PRD. Precisa ser somente leitura e sem comando próprio.',
    chat: true,
    empty: 'Sem agente vinculado, o Discover fica bloqueado neste projeto.',
  },
  technical: {
    title: 'Agente de refinamento técnico',
    help:
      'Conversa sobre o PRD de um épico e gera as decisões técnicas, ligadas aos requisitos. ' +
      'Precisa ser somente leitura e sem comando próprio.',
    chat: true,
    empty: 'Sem agente vinculado, o refinamento técnico dos épicos fica bloqueado.',
  },
  card_generation: {
    title: 'Agente de geração de cards',
    help: 'Transforma o épico aprovado em cards no Backlog, cada um ligado aos requisitos e decisões que atende.',
    chat: false,
    empty: 'Sem agente vinculado, os cards de um épico aprovado não são gerados.',
  },
};
const KEYS = Object.keys(PIPELINES) as PipelinesTab[];
const NONE: Record<PipelinesTab, string> = { discover: '', technical: '', card_generation: '' };

interface Props {
  projectId: string;
  /** Which pipeline is shown; the page keeps it in the URL. */
  tab: PipelinesTab;
  /** Tab list, rendered below the save bar. */
  tabs?: ReactNode;
  onOpenAgents: () => void;
}

/** The agents of the project-level pipelines (one each), saved with "Salvar pipeline". Column agents live on
 * each board (feature 026). */
export function PipelineSettings({ projectId, tab, tabs, onOpenAgents }: Props) {
  const queryClient = useQueryClient();
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  // Agent id of each pipeline ('' = none): a single step without chaining.
  const [selected, setSelected] = useState<Record<PipelinesTab, string>>(NONE);
  const [dirty, setDirty] = useState(false);

  // Rehydrate only when the saved agents change semantically, not when a refetch yields a new object.
  const pipelineKey = pipeline.data
    ? JSON.stringify(KEYS.map((key) => pipeline.data?.[key]?.[0]?.agent_id ?? ''))
    : 'pending';
  const resetSelected = useEffectEvent(() => {
    if (!pipeline.data || dirty) return;
    const data = pipeline.data;
    setSelected(
      Object.fromEntries(KEYS.map((key) => [key, data[key]?.[0]?.agent_id ?? ''])) as Record<PipelinesTab, string>,
    );
  });
  useEffect(() => {
    resetSelected();
  }, [pipelineKey, dirty]);

  const save = useMutation({
    mutationFn: () =>
      api.updatePipeline(
        projectId,
        Object.fromEntries(KEYS.map((key) => [key, selected[key] ? [{ agent_id: selected[key] }] : []])),
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.pipeline(projectId), data);
      setDirty(false);
    },
  });

  if (pipeline.error || agents.error) return <ErrorText role="alert">{errorMessage(pipeline.error ?? agents.error)}</ErrorText>;
  if (pipeline.isLoading || agents.isLoading) return <Muted>Carregando pipeline…</Muted>;
  const catalog = agents.data ?? [];
  if (catalog.length === 0) {
    return (
      <Stack $gap={4}>
        {tabs}
        <Panel>
          <EmptyState
            icon={<BrainCircuit size={20} />}
            title="Nenhum agente cadastrado"
            description="Os pipelines são montados escolhendo agentes do catálogo do projeto. Cadastre o primeiro agente para começar."
            action={
              <Button $variant="primary" onClick={onOpenAgents}>
                <BrainCircuit size={14} /> Cadastrar agente
              </Button>
            }
          />
        </Panel>
      </Stack>
    );
  }

  const known = new Set(catalog.map((a) => a.id));
  const invalid = KEYS.some((key) => selected[key] !== '' && !known.has(selected[key]));
  const config = PIPELINES[tab];
  const value = selected[tab];
  const compatible = (agent: Agent) => !config.chat || isDiscoverCompatible(agent);
  const options = catalog.filter(compatible);
  const linked = catalog.find((a) => a.id === value);

  return (
    <Stack $gap={4}>
      <Row $justify="space-between">
        <Muted>Escolha o agente de cada pipeline do projeto.</Muted>
        <Button $variant="primary" onClick={() => save.mutate()} disabled={!dirty || invalid || save.isPending}>
          <Save size={14} /> Salvar pipeline
        </Button>
      </Row>
      {invalid && <ErrorText>Um agente vinculado não existe mais: escolha outro agente.</ErrorText>}
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}

      {tabs}
      <TabPanel id={PIPELINES_PANEL} aria-labelledby={tabElementId(PIPELINES_PANEL, tab)}>
        <Panel data-testid={`pipeline-${tab}`}>
          <Stack $gap={2} $maxWidth={560}>
            <SectionHeader level={3} title={config.title} description={config.help} />
            <Row $align="flex-end" $wrap={false} $gap={2}>
              <Stack $flex={1} $minWidth={0}>
                <Label>
                  Agente
                  <Select
                    $fullWidth
                    aria-label={config.title}
                    value={value}
                    onChange={(e) => {
                      setSelected({ ...selected, [tab]: e.target.value });
                      setDirty(true);
                    }}
                  >
                    <option value="">Nenhum</option>
                    {options.map((a) => (
                      <option key={a.id} value={a.id}>
                        {agentOptionLabel(a)}
                      </option>
                    ))}
                    {linked && !compatible(linked) && (
                      <option value={linked.id}>{agentOptionLabel(linked)} (incompatível)</option>
                    )}
                  </Select>
                </Label>
              </Stack>
              <AgentEditLink variant="icon" projectId={projectId} agentId={linked?.id ?? null} name={linked?.name} />
            </Row>
            {linked && (
              <Row $gap={2}>
                <Muted>
                  {modelLabel(linked.model)}
                  {linked.skills.length > 0 && ` · ${linked.skills.join(', ')}`}
                </Muted>
                {linked.is_global && <GlobalBadge />}
                {linked.can_write && <CanWriteBadge />}
              </Row>
            )}
            {linked && !compatible(linked) && (
              <ErrorText>O agente vinculado pode gravar ou tem comando próprio: escolha outro agente.</ErrorText>
            )}
            {value === '' && <Muted>{config.empty}</Muted>}
            {config.chat && options.length === 0 && (
              <Muted>Nenhum agente compatível: cadastre um agente sem permissão de escrita e sem comando.</Muted>
            )}
          </Stack>
        </Panel>
      </TabPanel>
    </Stack>
  );
}
