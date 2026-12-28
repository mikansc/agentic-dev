import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, LayoutGrid, Pencil, PenLine, Plus, Tags, Trash2, TriangleAlert } from 'lucide-react';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { useAgentFilters } from '../../hooks/useAgentFilters';
import { useAgentTags } from '../../hooks/useAgentTags';
import { useCurrentUsername } from '../../hooks/useCurrentUsername';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import { readAgentCatalogView, writeAgentCatalogView, type AgentCatalogView } from '../../services/preferences';
import { down } from '../../styles/theme';
import { modelLabel, usageLabel, type Agent, type AgentUsage } from '../../types/api';
import {
  AgentTagBadge,
  Badge,
  Button,
  ErrorText,
  InsetCard,
  Muted,
  Notice,
  Panel,
  Row,
  SearchInput,
  SectionHeader,
  SegmentedControl,
  Stack,
  Tooltip,
} from '../ui';
import { AgentForm } from './AgentForm';
import { AgentTagQuickEdit } from './AgentTagQuickEdit';
import { AgentTagsModal } from './AgentTagsModal';
import { agentNoticeMessages } from './AgentNotices';
import { filterAgents, type AgentScopeFilter, type AgentTagMode } from './agentSearch';
import { GlobalBadge } from './GlobalBadge';
import { RolloutNote } from './RolloutNote';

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
  ${down('xl')} {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  ${down('md')} {
    grid-template-columns: minmax(0, 1fr);
  }
`;

export function CanWriteBadge() {
  return (
    <Badge $tone="warning" $variant="outline" title="Este agente pode criar e alterar arquivos no repositório">
      <PenLine size={11} /> pode gravar
    </Badge>
  );
}

/** The harness a model runs on, in the monospaced badge style shared by the catalog and the runs. */
export function HarnessBadge({ children, ...rest }: { children: ReactNode } & React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <Badge $mono $size="sm" {...rest}>
      {children}
    </Badge>
  );
}

/**
 * Texto do tooltip do ícone de alerta: lista os avisos que a listagem conhece (comando e modelo fora do Claude).
 * As skills não encontradas só vêm no detalhe do agente, então ficam na seção "Avisos" do modal de edição.
 */
const NOTICES_TOOLTIP_SUFFIX = ' Abra a edição para ver todos os avisos, inclusive de skills não encontradas.';

/** Most tags a Grid card shows; the rest collapse into a neutral `+N` badge (epic b88e5fc2, D2). */
export const GRID_TAGS_MAX = 4;

/** Tags of an agent below its description: all of them in the List, up to four plus `+N` in the Grid. */
function AgentTagList({ agent, view }: { agent: Agent; view: ViewMode }) {
  const limit = view === 'grid' ? GRID_TAGS_MAX : agent.tags.length;
  const shown = agent.tags.slice(0, limit);
  const hidden = agent.tags.slice(limit);
  return (
    <Row $gap={1} role="list" aria-label={`Tags de ${agent.name}`}>
      {shown.map((tag) => (
        <span key={tag.id} role="listitem">
          <AgentTagBadge $color={tag.color}>{tag.name}</AgentTagBadge>
        </span>
      ))}
      {hidden.length > 0 && (
        <span role="listitem">
          <Tooltip content={hidden.map((tag) => tag.name).join(', ')}>
            <Badge $size="sm">+{hidden.length}</Badge>
          </Tooltip>
        </span>
      )}
    </Row>
  );
}

const AgentInfoStack = styled(Stack)`
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
`;

function AgentItem({
  agent,
  projectId,
  onEdit,
  onDuplicate,
  onDelete,
  deleting,
  blockedBy,
  view,
}: {
  agent: Agent;
  projectId: string;
  onEdit: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  deleting: boolean;
  blockedBy: AgentUsage[] | undefined;
  view: ViewMode;
}) {
  const notices = agentNoticeMessages({
    agentName: agent.name,
    model: agent.model,
    fallbackModel: agent.fallback_model,
    command: agent.command,
  });
  const hasNotices = notices.length > 0;
  return (
    <InsetCard
      as="li"
      data-testid={`agent-${agent.name}`}
      data-view={view}
      $row={view === 'list'}
      $align={view === 'list' ? 'flex-start' : undefined}
      $gap={3}
      $radius="sm"
    >
      <AgentInfoStack $gap={1}>
        <Row $gap={2}>
          <strong>{agent.name}</strong>
          {agent.is_global && <GlobalBadge />}
          {agent.can_write && <CanWriteBadge />}
          <Muted>{modelLabel(agent.model)}</Muted>
          {agent.model?.harness && <HarnessBadge>{agent.model.harness}</HarnessBadge>}
          {agent.effort !== null && <HarnessBadge>{agent.effort}</HarnessBadge>}
          <Muted>· v{agent.version}</Muted>
          {hasNotices && (
            <Tooltip content={`${notices.join(' ')}${NOTICES_TOOLTIP_SUFFIX}`}>
              <TriangleAlert size={14} role="img" aria-label={`${agent.name} possui avisos`} />
            </Tooltip>
          )}
        </Row>
        {agent.description && <span>{agent.description}</span>}
        {agent.tags.length > 0 && <AgentTagList agent={agent} view={view} />}
        <Muted>
          {agent.skills.length > 0 ? `Skills: ${agent.skills.join(', ')}` : 'Sem skills'} ·{' '}
          {agent.usage_count === 0
            ? 'não usado em pipelines'
            : `usado em ${agent.usage_count} passo${agent.usage_count > 1 ? 's' : ''}`}
        </Muted>
        <RolloutNote agent={agent} />
        {blockedBy && (
          <ErrorText role="alert">
            Não é possível excluir: usado em {blockedBy.map((usage) => usageLabel(usage, projectId)).join(', ')}. Remova-o desses pipelines primeiro.
          </ErrorText>
        )}
      </AgentInfoStack>
      <Row $gap={1} $wrap={false} $justify="flex-end">
        <AgentTagQuickEdit agent={agent} projectId={projectId} />
        <Button $variant="ghost" onClick={onEdit} aria-label={`Editar ${agent.name}`}>
          <Pencil size={14} />
        </Button>
        <Button $variant="ghost" onClick={onDuplicate} aria-label={`Duplicar ${agent.name}`}>
          <Copy size={14} />
        </Button>
        <Button $variant="ghost" onClick={onDelete} disabled={deleting} aria-label={`Excluir ${agent.name}`}>
          <Trash2 size={14} />
        </Button>
      </Row>
    </InsetCard>
  );
}

export function AgentCatalog({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const tagsQuery = useAgentTags();
  const {
    filters,
    search,
    setSearch,
    setScope,
    toggleTag,
    setTagMode,
    setUntagged,
    clear,
    removedTagsCount,
    dismissRemovedTagsNotice,
  } = useAgentFilters({ catalogTags: tagsQuery.data });
  const { username } = useCurrentUsername();
  const [target, setTarget] = useState<FormTarget | null>(null);
  const [blocked, setBlocked] = useState<{ id: string; usages: AgentUsage[] } | null>(null);
  const [tagsOpen, setTagsOpen] = useState(false);
  const [view, setView] = useState<ViewMode>(() => readAgentCatalogView(username) ?? 'list');

  useEffect(() => setView(readAgentCatalogView(username) ?? 'list'), [username]);
  const filtered = useMemo(
    () =>
      filterAgents(agents.data ?? [], search, filters.scope, {
        tagIds: filters.tagIds,
        mode: filters.tagMode,
        untagged: filters.untagged,
      }),
    [agents.data, search, filters.scope, filters.tagIds, filters.tagMode, filters.untagged],
  );
  const catalogTags = tagsQuery.data ?? [];
  const catalogLoaded = tagsQuery.isSuccess;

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
  if (agents.error) return <ErrorText role="alert">{errorMessage(agents.error)}</ErrorText>;
  const list = agents.data ?? [];

  return (
    <Panel>
      <Stack $gap={3}>
        <SectionHeader
          title="Agentes do projeto"
          description="Cadastre cada agente uma vez e selecione-o nos pipelines do projeto e nas colunas dos quadros."
          actions={
            <Row $gap={2}>
              <Button onClick={() => setTagsOpen(true)}>
                <Tags size={14} /> Gerenciar tags
              </Button>
              <Button $variant="primary" onClick={() => setTarget({ kind: 'new' })}>
                <Plus size={14} /> Novo agente
              </Button>
            </Row>
          }
        />
        {remove.error && !blocked && <ErrorText role="alert">{errorMessage(remove.error)}</ErrorText>}
        {removedTagsCount > 0 && (
          <Notice $tone="info" role="status" onDismiss={dismissRemovedTagsNotice}>
            {removedTagsCount === 1
              ? 'Uma tag do link não existe mais e foi removida do filtro.'
              : `${removedTagsCount} tags do link não existem mais e foram removidas do filtro.`}
          </Notice>
        )}
        {list.length > 0 && (
          <>
            <SearchInput
              aria-label="Buscar agentes"
              placeholder="Buscar por nome, descrição, modelo ou skill…"
              value={search}
              onValueChange={setSearch}
            />
            <Row $justify="space-between" $gap={2}>
              <SegmentedControl
                aria-label="Filtrar escopo dos agentes"
                options={[
                  { value: 'all', label: 'Todos' },
                  { value: 'project', label: 'Do projeto' },
                  { value: 'global', label: 'Globais' },
                ]}
                value={filters.scope}
                onChange={(next) => setScope(next as AgentScopeFilter)}
              />
              <SegmentedControl
                aria-label="Visualizar agentes"
                options={[
                  { value: 'list', label: 'Lista' },
                  { value: 'grid', label: <><LayoutGrid size={14} /> Grade</> },
                ]}
                value={view}
                onChange={(next) => {
                  setView(next as ViewMode);
                  writeAgentCatalogView(username, next as ViewMode);
                }}
              />
            </Row>
            <Row $gap={2} $align="center" role="group" aria-label="Filtrar agentes por tags">
              <Button
                type="button"
                $size="sm"
                $variant={filters.untagged ? 'primary' : undefined}
                aria-pressed={filters.untagged}
                onClick={() => setUntagged(!filters.untagged)}
              >
                Sem tag
              </Button>
              {catalogTags.length > 0 ? (
                <>
                  {catalogTags.map((tag) => {
                    const selected = !filters.untagged && filters.tagIds.includes(tag.id.toLowerCase());
                    return (
                      <Button
                        key={tag.id}
                        type="button"
                        $size="sm"
                        $variant={selected ? 'primary' : undefined}
                        aria-pressed={selected}
                        onClick={() => toggleTag(tag.id)}
                      >
                        {tag.name}
                      </Button>
                    );
                  })}
                  {!filters.untagged && (
                    <SegmentedControl
                      aria-label="Combinação das tags"
                      options={[
                        { value: 'and', label: 'Todas as tags (E)' },
                        { value: 'or', label: 'Qualquer uma (OU)' },
                      ]}
                      value={filters.tagMode}
                      onChange={(next) => setTagMode(next as AgentTagMode)}
                    />
                  )}
                </>
              ) : (
                catalogLoaded && (
                  <Muted>Nenhuma tag criada ainda. Use Gerenciar tags para organizar seus agentes.</Muted>
                )
              )}
            </Row>
          </>
        )}
        {list.length === 0 ? (
          <Muted>Nenhum agente cadastrado ainda.</Muted>
        ) : filtered.length === 0 ? (
          <Stack $gap={2} $align="flex-start">
            <Muted role="status">
              {search.trim()
                ? `Nenhum agente encontrado para "${search.trim()}"`
                : 'Nenhum agente encontrado neste filtro.'}
            </Muted>
            <Button type="button" $size="sm" onClick={clear}>
              Limpar filtros
            </Button>
          </Stack>
        ) : (
          <List role="list" $view={view}>
            {filtered.map((agent) => (
              <AgentItem
                key={agent.id}
                agent={agent}
                projectId={projectId}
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
      </Stack>
      {tagsOpen && <AgentTagsModal onClose={() => setTagsOpen(false)} />}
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
