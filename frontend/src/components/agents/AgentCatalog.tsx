import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, LayoutGrid, Pencil, PenLine, Plus, Trash2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';
import { useCurrentUsername } from '../../hooks/useCurrentUsername';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import { readAgentCatalogView, writeAgentCatalogView, type AgentCatalogView } from '../../services/preferences';
import { Button, ErrorText, Input, Muted, Panel, Row } from '../../styles/ui';
import { modelLabel, usageLabel, type Agent, type AgentUsage } from '../../types/api';
import { AgentForm } from './AgentForm';
import { filterAgents } from './agentSearch';

type ViewMode = AgentCatalogView;

/** What the form modal is open for: one state keeps the create, edit and duplicate flows from opening two modals (D13). */
type FormTarget = { kind: 'new' } | { kind: 'edit'; agent: Agent } | { kind: 'duplicate'; agent: Agent };

const List = styled.ul<{ $view: ViewMode }>`
  list-style: none;
  margin: 0;
  padding: 0;
  display: ${({ $view }) => ($view === 'grid' ? 'grid' : 'flex')};
  flex-direction: column;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: ${({ theme }) => theme.space(2)};
  @media (max-width: 1100px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  @media (max-width: 760px) {
    grid-template-columns: minmax(0, 1fr);
  }
`;

const Item = styled.li`
  display: flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  > .info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; overflow-wrap: anywhere; }
  &[data-view='grid'] {
    flex-direction: column;
    > .info { width: 100%; }
    > .actions { align-self: flex-end; }
  }
  > .actions { display: flex; gap: ${({ theme }) => theme.space(1)}; }
`;

export const WriteBadge = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.warning};
  border: 1px solid ${({ theme }) => theme.colors.warning};
`;

export const HarnessBadge = styled.span`
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 999px;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
`;

export function CanWriteBadge() {
  return (
    <WriteBadge title="Este agente pode criar e alterar arquivos no repositório">
      <PenLine size={11} /> pode gravar
    </WriteBadge>
  );
}

function AgentItem({
  agent,
  onEdit,
  onDuplicate,
  onDelete,
  deleting,
  blockedBy,
  view,
}: {
  agent: Agent;
  onEdit: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  deleting: boolean;
  blockedBy: AgentUsage[] | undefined;
  view: ViewMode;
}) {
  return (
    <Item data-testid={`agent-${agent.name}`} data-view={view}>
      <div className="info">
        <Row $gap={2}>
          <strong>{agent.name}</strong>
          {agent.can_write && <CanWriteBadge />}
          <Muted>{modelLabel(agent.model)}</Muted>
          {agent.model?.harness && <HarnessBadge>{agent.model.harness}</HarnessBadge>}
          <Muted>· v{agent.version}</Muted>
        </Row>
        {agent.description && <span>{agent.description}</span>}
        <Muted>
          {agent.skills.length > 0 ? `Skills: ${agent.skills.join(', ')}` : 'Sem skills'} ·{' '}
          {agent.usage_count === 0
            ? 'não usado em pipelines'
            : `usado em ${agent.usage_count} passo${agent.usage_count > 1 ? 's' : ''}`}
        </Muted>
        {blockedBy && (
          <ErrorText role="alert">
            Não é possível excluir: usado em {blockedBy.map(usageLabel).join(', ')}. Remova-o desses pipelines primeiro.
          </ErrorText>
        )}
      </div>
      <div className="actions">
        <Button $variant="ghost" onClick={onEdit} aria-label={`Editar ${agent.name}`}>
          <Pencil size={14} />
        </Button>
        <Button $variant="ghost" onClick={onDuplicate} aria-label={`Duplicar ${agent.name}`}>
          <Copy size={14} />
        </Button>
        <Button $variant="ghost" onClick={onDelete} disabled={deleting} aria-label={`Excluir ${agent.name}`}>
          <Trash2 size={14} />
        </Button>
      </div>
    </Item>
  );
}

export function AgentCatalog({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const { username } = useCurrentUsername();
  const [target, setTarget] = useState<FormTarget | null>(null);
  const [blocked, setBlocked] = useState<{ id: string; usages: AgentUsage[] } | null>(null);
  const [query, setQuery] = useState('');
  const [view, setView] = useState<ViewMode>(() => readAgentCatalogView(username) ?? 'list');

  useEffect(() => setView(readAgentCatalogView(username) ?? 'list'), [username]);
  const filtered = useMemo(() => filterAgents(agents.data ?? [], query), [agents.data, query]);

  const remove = useMutation({
    mutationFn: (agent: Agent) => api.deleteAgent(projectId, agent.id),
    onMutate: () => setBlocked(null),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) }),
    onError: (error, agent) => {
      const usages = errorField<AgentUsage[]>(error, 'usages');
      if (usages) setBlocked({ id: agent.id, usages });
    },
  });

  if (agents.isLoading) return <Muted>Carregando agentes…</Muted>;
  if (agents.error) return <ErrorText>{errorMessage(agents.error)}</ErrorText>;
  const list = agents.data ?? [];

  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between">
        <div>
          <strong>Agentes do projeto</strong>
          <br />
          <Muted>Cadastre cada agente uma vez e selecione-o nos pipelines do projeto e nas colunas dos quadros.</Muted>
        </div>
        <Button $variant="primary" onClick={() => setTarget({ kind: 'new' })}>
          <Plus size={14} /> Novo agente
        </Button>
      </Row>
      {remove.error && !blocked && <ErrorText role="alert">{errorMessage(remove.error)}</ErrorText>}
      {list.length > 0 && (
        <>
          <Input
            type="search"
            aria-label="Buscar agentes"
            placeholder="Buscar por nome, descrição, modelo ou skill…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setQuery('');
            }}
          />
          <Row $justify="flex-end">
            <Button
              $variant="ghost"
              aria-pressed={view === 'grid'}
              aria-label="Visualizar agentes em grade"
              title="Alternar entre lista e grade (até 3 colunas)"
              onClick={() =>
                setView((current) => {
                  const next = current === 'grid' ? 'list' : 'grid';
                  writeAgentCatalogView(username, next);
                  return next;
                })
              }
            >
              <LayoutGrid size={14} /> Grade
            </Button>
          </Row>
        </>
      )}
      {list.length === 0 ? (
        <Muted>Nenhum agente cadastrado ainda.</Muted>
      ) : filtered.length === 0 ? (
        <Muted role="status">Nenhum agente encontrado para "{query.trim()}"</Muted>
      ) : (
        <List role="list" $view={view}>
          {filtered.map((agent) => (
            <AgentItem
              key={agent.id}
              agent={agent}
              onEdit={() => setTarget({ kind: 'edit', agent })}
              onDuplicate={() => setTarget({ kind: 'duplicate', agent })}
              onDelete={() => remove.mutate(agent)}
              deleting={remove.isPending}
              blockedBy={blocked?.id === agent.id ? blocked.usages : undefined}
              view={view}
            />
          ))}
        </List>
      )}
      {target && (
        <AgentForm
          projectId={projectId}
          agent={target.kind === 'new' ? null : target.agent}
          duplicate={target.kind === 'duplicate'}
          onClose={() => setTarget(null)}
        />
      )}
    </Panel>
  );
}
