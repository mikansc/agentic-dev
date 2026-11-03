import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, Save } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import type { PipelinesTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Label, Muted, Panel, Row } from '../../styles/ui';
import type { Agent } from '../../types/api';
import { tabElementId, TabPanel } from '../layout/RouteTabs';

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

  useEffect(() => {
    if (pipeline.data && !dirty) {
      const data = pipeline.data;
      setSelected(Object.fromEntries(KEYS.map((key) => [key, data[key]?.[0]?.agent_id ?? ''])) as Record<PipelinesTab, string>);
    }
  }, [pipeline.data, dirty]);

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

  if (pipeline.error || agents.error) return <ErrorText>{errorMessage(pipeline.error ?? agents.error)}</ErrorText>;
  if (pipeline.isLoading || agents.isLoading) return <Muted>Carregando pipeline…</Muted>;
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

  const known = new Set(catalog.map((a) => a.id));
  const invalid = KEYS.some((key) => selected[key] !== '' && !known.has(selected[key]));
  const config = PIPELINES[tab];
  const value = selected[tab];
  const compatible = (agent: Agent) => !config.chat || isDiscoverCompatible(agent);
  const options = catalog.filter(compatible);
  const linked = catalog.find((a) => a.id === value);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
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
        <Panel data-testid={`pipeline-${tab}`} style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 560 }}>
          <strong>{config.title}</strong>
          <Muted>{config.help}</Muted>
          <Label>
            Agente
            <Select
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
                  {a.name}
                </option>
              ))}
              {linked && !compatible(linked) && <option value={linked.id}>{linked.name} (incompatível)</option>}
            </Select>
          </Label>
          {linked && !compatible(linked) && (
            <ErrorText>O agente vinculado pode gravar ou tem comando próprio: escolha outro agente.</ErrorText>
          )}
          {value === '' && <Muted>{config.empty}</Muted>}
          {config.chat && options.length === 0 && (
            <Muted>Nenhum agente compatível: cadastre um agente sem permissão de escrita e sem comando.</Muted>
          )}
        </Panel>
      </TabPanel>
    </div>
  );
}
