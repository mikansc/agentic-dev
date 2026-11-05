import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, PenLine, Plus, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Muted, Panel, Row } from '../../styles/ui';
import { modelLabel, usageLabel, type Agent, type AgentUsage } from '../../types/api';
import { AgentForm } from './AgentForm';
import { filterAgents } from './agentSearch';

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
`;

const Item = styled.li`
  display: flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  > .info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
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
  onDelete,
  deleting,
  blockedBy,
}: {
  agent: Agent;
  onEdit: () => void;
  onDelete: () => void;
  deleting: boolean;
  blockedBy: AgentUsage[] | undefined;
}) {
  return (
    <Item data-testid={`agent-${agent.name}`}>
      <div className="info">
        <Row $gap={2}>
          <strong>{agent.name}</strong>
          {agent.can_write && <CanWriteBadge />}
          <Muted>
            {modelLabel(agent.model)} · v{agent.version}
          </Muted>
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
      <Button $variant="ghost" onClick={onEdit} aria-label={`Editar ${agent.name}`}>
        <Pencil size={14} />
      </Button>
      <Button $variant="ghost" onClick={onDelete} disabled={deleting} aria-label={`Excluir ${agent.name}`}>
        <Trash2 size={14} />
      </Button>
    </Item>
  );
}

export function AgentCatalog({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [editing, setEditing] = useState<Agent | 'new' | null>(null);
  const [blocked, setBlocked] = useState<{ id: string; usages: AgentUsage[] } | null>(null);
  const [query, setQuery] = useState('');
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
        <Button $variant="primary" onClick={() => setEditing('new')}>
          <Plus size={14} /> Novo agente
        </Button>
      </Row>
      {remove.error && !blocked && <ErrorText role="alert">{errorMessage(remove.error)}</ErrorText>}
      {list.length > 0 && (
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
      )}
      {list.length === 0 ? (
        <Muted>Nenhum agente cadastrado ainda.</Muted>
      ) : filtered.length === 0 ? (
        <Muted role="status">Nenhum agente encontrado para "{query.trim()}"</Muted>
      ) : (
        <List>
          {filtered.map((agent) => (
            <AgentItem
              key={agent.id}
              agent={agent}
              onEdit={() => setEditing(agent)}
              onDelete={() => remove.mutate(agent)}
              deleting={remove.isPending}
              blockedBy={blocked?.id === agent.id ? blocked.usages : undefined}
            />
          ))}
        </List>
      )}
      {editing && (
        <AgentForm projectId={projectId} agent={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      )}
    </Panel>
  );
}
