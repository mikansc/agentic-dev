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

interface Props {
  projectId: string;
  /** Which tab is shown; the page keeps it in the URL. The phases tab is DeliveryPhasesTab (autosaved). */
  tab: Exclude<PipelinesTab, 'phases'>;
  /** Tab list, rendered below the save bar. */
  tabs?: ReactNode;
  onOpenAgents: () => void;
}

/** The discover agent, saved with "Salvar pipeline". Column agents live on each board (feature 026). */
export function PipelineSettings({ projectId, tab, tabs, onOpenAgents }: Props) {
  const queryClient = useQueryClient();
  const pipeline = useQuery({ queryKey: queryKeys.pipeline(projectId), queryFn: () => api.getPipeline(projectId) });
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  // Discover agent id ('' = none): the discover pipeline has a single step without chaining.
  const [discover, setDiscover] = useState('');
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (pipeline.data && !dirty) setDiscover(pipeline.data.discover?.[0]?.agent_id ?? '');
  }, [pipeline.data, dirty]);

  const save = useMutation({
    // Phases are autosaved by DeliveryPhasesTab: sending them here would overwrite them with a stale draft.
    mutationFn: () => api.updatePipeline(projectId, { discover: discover ? [{ agent_id: discover }] : [] }),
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
  const invalid = discover !== '' && !known.has(discover);
  const discoverAgents = catalog.filter(isDiscoverCompatible);
  const linked = catalog.find((a) => a.id === discover);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Row $justify="space-between">
        <Muted>Escolha o agente que conversa com você no Discover.</Muted>
        <Button $variant="primary" onClick={() => save.mutate()} disabled={!dirty || invalid || save.isPending}>
          <Save size={14} /> Salvar pipeline
        </Button>
      </Row>
      {invalid && <ErrorText>O agente vinculado não existe mais: escolha outro agente.</ErrorText>}
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}

      {tabs}
      <TabPanel id={PIPELINES_PANEL} aria-labelledby={tabElementId(PIPELINES_PANEL, tab)}>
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
