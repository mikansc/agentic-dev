import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, LayoutGrid, Pencil, PenLine, Plus, Tags, Trash2, TriangleAlert } from 'lucide-react';
import { isAxiosError } from 'axios';
import { useCallback, useEffect, useEffectEvent, useMemo, useState, type ReactNode } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { useAgentFilters } from '../../hooks/useAgentFilters';
import { useAgentTags } from '../../hooks/useAgentTags';
import { useCurrentUsername } from '../../hooks/useCurrentUsername';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import { readAgentCatalogView, writeAgentCatalogView, type AgentCatalogView } from '../../services/preferences';
import { AGENT_EDIT_PARAM } from '../../routes/paths';
import { down } from '../../styles/theme';
import { modelLabel, usageLabel, type Agent, type AgentUsage } from '../../types/api';
import { isUuid } from '../../utils/uuid';
import {
  AgentTagBadge,
  Badge,
  Button,
  ErrorText,
  InsetCard,
  Modal,
  Muted,
  Notice,
  Panel,
  Row,
  SearchInput,
  SectionHeader,
  SegmentedControl,
  Stack,
  Tooltip,
  useToast,
} from '../ui';
import { AgentForm } from './AgentForm';
import { AgentTagQuickEdit } from './AgentTagQuickEdit';
import { AgentTagsModal } from './AgentTagsModal';
import { agentNoticeMessages } from './AgentNotices';
import { filterAgents, type AgentScopeFilter, type AgentTagMode } from './agentSearch';
import { GlobalBadge } from './GlobalBadge';
import { RolloutNote } from './RolloutNote';

type ViewMode = AgentCatalogView;

/** Local modes of the form modal; editing lives in the URL (`?agent=<uuid>`, D1), so it is not part of this state. */
type FormTarget = { kind: 'new' } | { kind: 'duplicate'; agent: Agent };

/** History state set when the edit modal is opened from the list: closing it then goes back one entry (D2). */
interface AgentEditState {
  agentEditFromList: true;
}

const AGENT_NOT_FOUND_MESSAGE = 'Agente não encontrado';

interface AgentEditTarget {
  /** The agent to edit, once resolved from the list or from its detail. */
  agent: Agent | null;
  /** Temporary failure (network, 5xx) while loading the agent: the URL stays and the modal offers a retry. */
  error: unknown;
  retry: () => void;
}

/**
 * Resolves `?agent=<uuid>` (D4): invalid UUID → toast and clear; else the full list (global agents hidden by the
 * filters included); else the agent detail (also when the list itself failed), where 404 → toast and clear, and any other error keeps the URL.
 */
function useAgentEditTarget(
  projectId: string,
  agentId: string | null,
  list: readonly Agent[] | undefined,
  listFailed: boolean,
  clearAgent: () => void,
): AgentEditTarget {
  const { showToast } = useToast();
  const valid = agentId !== null && isUuid(agentId);
  const fromList = valid && list ? list.find((item) => item.id.toLowerCase() === agentId.toLowerCase()) : undefined;

  const query = useQuery({
    queryKey: queryKeys.agent(projectId, agentId ?? ''),
    queryFn: () => api.getAgent(projectId, agentId!),
    enabled: valid && (list !== undefined || listFailed) && !fromList,
    retry: false,
  });

  const notFound = useEffectEvent(() => {
    showToast({ message: AGENT_NOT_FOUND_MESSAGE });
    clearAgent();
  });

  const invalid = agentId !== null && !valid;
  useEffect(() => {
    if (invalid) notFound();
  }, [invalid, agentId]);

  const missing = !fromList && isAxiosError(query.error) && query.error.response?.status === 404;
  useEffect(() => {
    if (missing) notFound();
  }, [missing, query.errorUpdatedAt]);

  const refetch = query.refetch;
  const retry = useCallback(() => void refetch(), [refetch]);
  const error = !fromList && !missing && query.error ? query.error : null;
  return { agent: fromList ?? (valid ? (query.data ?? null) : null), error, retry };
}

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
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const editId = params.get(AGENT_EDIT_PARAM);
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
  const clearAgent = useCallback(() => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete(AGENT_EDIT_PARAM);
        return next;
      },
      { replace: true },
    );
  }, [setParams]);
  const editTarget = useAgentEditTarget(projectId, editId, agents.data, agents.isError, clearAgent);
  const cameFromList = (location.state as Partial<AgentEditState> | null)?.agentEditFromList === true;

  /** Opening from the list pushes a history entry (Voltar closes the modal); reopening the open agent does nothing (D2). */
  const openEdit = (agent: Agent) => {
    if (editId?.toLowerCase() === agent.id.toLowerCase()) return;
    setTarget(null);
    const state: AgentEditState = { agentEditFromList: true };
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set(AGENT_EDIT_PARAM, agent.id);
        return next;
      },
      { state },
    );
  };

  /** Back one entry when the modal was opened from the list; otherwise replace, so leaving takes a single step. */
  const closeEdit = () => {
    if (cameFromList) navigate(-1);
    else clearAgent();
  };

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

  const editModal = (
    editTarget.agent ? (
      <AgentForm key={editTarget.agent.id} projectId={projectId} agent={editTarget.agent} onClose={closeEdit} />
    ) : editTarget.error ? (
      <Modal title="Não foi possível carregar o agente" onClose={closeEdit} $size="sm">
        <Stack $gap={3}>
          <ErrorText role="alert">{errorMessage(editTarget.error)}</ErrorText>
          <Row $gap={2} $justify="flex-end">
            <Button onClick={closeEdit}>Fechar</Button>
            <Button $variant="primary" onClick={editTarget.retry}>
              Tentar novamente
            </Button>
          </Row>
        </Stack>
      </Modal>
    ) : (
      target && (
        <AgentForm
          projectId={projectId}
          agent={target.kind === 'new' ? null : target.agent}
          duplicate={target.kind === 'duplicate'}
          onClose={() => setTarget(null)}
        />
      )
    )
  );

  if (agents.isLoading) return <Muted>Carregando agentes…</Muted>;
  if (agents.error) {
    return (
      <>
        <ErrorText role="alert">{errorMessage(agents.error)}</ErrorText>
        {editModal}
      </>
    );
  }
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
                onEdit={() => openEdit(agent)}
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
      {editModal}
    </Panel>
  );
}
