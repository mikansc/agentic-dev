import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Archive, ArrowRightLeft, Pencil, Play, RotateCcw, Square, Trash2 } from 'lucide-react';
import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { logStore, taskLogKey, useLiveLogs, type LogLine } from '../../hooks/logStore';
import { useBoardColumns, useBoardPipeline } from '../../hooks/useBoards';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeyPrefixes, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { columnWithRole, isFinalColumn } from '../../utils/boardColumns';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { Button, CheckboxField, ErrorText, InlineCode, Label, Markdown, Modal, Muted, Notice, Row, Select, Tabs, useToast } from '../ui';
import {
  CARD_TYPE_LABELS,
  columnLabel,
  type BoardColumn,
  type CardStatus,
  type CardType,
  type ColumnKey,
  type PipelineStep,
  type TaskCard,
} from '../../types/api';
import { MERGE_CONFLICT_TEXT } from '../kanban/Card';
import { CardFormDialog, upsertBoardCard } from '../kanban/CardFormDialog';
import { CardIssueRef } from '../kanban/CardIssueRef';
import { CardRefs } from '../kanban/CardRefs';
import { canEditRefs, CardRefsEditor } from '../kanban/CardRefsEditor';
import { DeleteCardDialog } from '../kanban/DeleteCardDialog';
import { InterruptMoveDialog } from '../kanban/InterruptMoveDialog';
import { moveResultMessage } from '../kanban/moveResultMessage';
import { MoveCardDialog } from '../kanban/MoveCardDialog';
import { StatusBadge } from '../kanban/StatusBadge';
import { useCardMove } from '../kanban/useCardMove';
import { CardRuns } from '../runs/AgentRunList';
import { CardChain } from '../runs/CardChain';
import { CardHandoff } from '../runs/CardHandoff';
import { Terminal } from './Terminal';

// `waiting_slot` and `waiting_clone` stay out: the card starts on its own when a slot frees (feature 028) or the clone
// ends (epic 3a00a718); moving it leaves the wait.
export const RETRYABLE: ReadonlySet<CardStatus> = new Set<CardStatus>(['failed', 'runner_disconnected', 'cancelled', 'queued']);

/** Statuses with a job about to run or running: the card can't be edited or deleted (backend answers 409). */
const ACTIVE: ReadonlySet<CardStatus> = new Set<CardStatus>(['running', 'queued', 'waiting_slot', 'waiting_clone']);

/** Edit, (un)link and delete only apply to cards waiting in the board's initial column (FR-005, FR-013). */
export function canEdit(card: TaskCard, columns: BoardColumn[] | undefined): boolean {
  return !card.is_archived && columnWithRole(columns, 'initial')?.key === card.column && !ACTIVE.has(card.status);
}

/** Manual run (D12): available for any non-archived, non-epic card whose column has agents; while a
 * run is active (D13) the button stays visible but disabled. */
export function canRunAgents(card: TaskCard, steps: PipelineStep[]): boolean {
  return !card.is_archived && card.type !== 'epic' && steps.length > 0;
}

/** Whether the `candidate` version of a card is strictly later than the `current` one. */
function isNewer(candidate: string, current: string): boolean {
  return Date.parse(candidate) > Date.parse(current);
}

type View = 'answers' | 'logs' | 'handoff';

/** Keys that walk a select's options (arrows, paging, type-ahead) rather than confirm or leave it. */
function isBrowsingKey(key: string): boolean {
  return key.startsWith('Arrow') || key === 'Home' || key === 'End' || key.startsWith('Page') || (key.length === 1 && key !== ' ');
}

/** Card details with persisted logs followed by the live stream for that card. */
export function LogViewer({
  card: initial,
  onClose,
  onKeyChange,
}: {
  card: TaskCard;
  onClose: () => void;
  onKeyChange?: (key: string, card: TaskCard) => void;
}) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [card, setCard] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>('answers');
  const [dialog, setDialog] = useState<'edit' | 'delete' | 'move' | null>(null);
  const key = taskLogKey(card.id);
  const isEpic = card.type === 'epic';

  // Live lines from before opening are already part of the persisted history.
  useEffect(() => logStore.clear(key), [key]);

  // Notify the layout when a move changes the card's readable key so `?card=` stays valid (D12).
  const notifyKeyChange = useEffectEvent(() => {
    onKeyChange?.(card.key, card);
  });
  const prevKeyRef = useRef(initial.key);
  useEffect(() => {
    if (prevKeyRef.current === card.key) return;
    prevKeyRef.current = card.key;
    notifyKeyChange();
  }, [card.key]);

  // Follow card updates pushed over the WebSocket; close when the card is deleted elsewhere. The boards' lists
  // are the source; the drawer opened by `?card=` can hold a card no board lists (archived, filtered), whose
  // updates only reach the `cardByKey` cache (RF-19), so that one counts only when strictly newer.
  useEffect(() => {
    const boards = () => queryClient.getQueriesData<TaskCard[]>({ queryKey: queryKeyPrefixes.board(card.project_id) });
    let seen = boards().some(([, cards]) => cards?.some((c) => c.id === card.id));
    const unsubscribe = queryClient.getQueryCache().subscribe(() => {
      let present = false;
      let next: TaskCard | null = null;
      for (const [, cards] of boards()) {
        const found = cards?.find((c) => c.id === card.id);
        if (!found) continue;
        present = true;
        if (found.updated_at !== card.updated_at) next = found;
      }
      for (const [, cached] of queryClient.getQueriesData<TaskCard>({ queryKey: queryKeyPrefixes.cardByKey(card.project_id) })) {
        if (cached?.id === card.id && isNewer(cached.updated_at, next?.updated_at ?? card.updated_at)) next = cached;
      }
      if (next) setCard(next);
      if (seen && !present && !card.is_archived) onClose();
      seen = seen || present;
    });
    return unsubscribe;
  }, [queryClient, card.id, card.project_id, card.updated_at, card.is_archived, onClose]);

  const columns = useBoardColumns(card.board_id);
  const pipeline = useBoardPipeline(card.board_id);
  const { positionOfCard } = useSlotQueue(card.project_id);
  const columnName = columns.data?.columns.find((c) => c.key === card.column)?.name ?? columnLabel(card.column);
  // The select shows the column being asked for while the move (or its interruption prompt) is in flight, and goes
  // back to the card's own column when the move ends: the card only changes when the server accepted it.
  const [moveTarget, setMoveTarget] = useState<ColumnKey>(card.column);
  // The move callbacks outlive the modal (they live on the mutation): once it is closed, the toast still shows but
  // closing again would close whatever card the user opened meanwhile.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const cardMove = useCardMove({
    onMoved: (moved) => {
      const target = columns.data?.columns.find((c) => c.key === moved.column);
      const name = target?.name ?? columnLabel(moved.column);
      showToast(moveResultMessage(moved, name, target?.role === 'final' && target.auto_archive));
      if (mounted.current) onClose();
    },
    onError: setError,
  });
  // Some browsers change a closed select's value on every arrow key; a column reached that way is only a draft,
  // moved with Enter and dropped on blur, so browsing the options never moves the card (WCAG 3.2.2). Pointer, touch
  // and the native picker still move at once (D5).
  const [draftColumn, setDraftColumn] = useState<ColumnKey | null>(null);
  const keyboardBrowsing = useRef(false);
  const moveTo = (column: ColumnKey) => {
    keyboardBrowsing.current = false;
    setDraftColumn(null);
    setError(null);
    setMoveTarget(column);
    cardMove.move(card, column);
  };
  const showDraftHint = draftColumn !== null && draftColumn !== card.column;
  const moving = cardMove.isPending || cardMove.pendingInterrupt !== null;
  const selectedColumn =
    cardMove.pendingInterrupt?.column ?? (cardMove.isPending ? moveTarget : (draftColumn ?? card.column));
  // Only a loaded list that holds the card's column can show it as selected; otherwise the plain text stands in.
  const canPickColumn = !card.is_archived && columns.data?.columns.some((c) => c.key === card.column);
  const columnSteps = pipeline.data?.columns[card.column] ?? [];
  // The epic's decisions and requirements: the seal of removed decisions and the isolated links editor.
  const epicQuery = useQuery({
    queryKey: queryKeys.epic(card.project_id, card.epic_id ?? ''),
    queryFn: () => api.getEpic(card.project_id, card.epic_id!),
    enabled: Boolean(card.epic_id),
  });
  const history = useQuery({ queryKey: queryKeys.cardLogs(card.id), queryFn: () => api.getCardLogs(card.id), staleTime: Infinity });
  const live = useLiveLogs(key);
  const lines = useMemo<LogLine[]>(
    () => [...(history.data ?? []).map((l) => ({ stream: l.stream, chunk: l.chunk })), ...live],
    [history.data, live],
  );

  const action = useMutation({
    mutationFn: (kind: 'retry' | 'cancel' | 'archive') =>
      kind === 'retry' ? api.retryCard(card.id) : kind === 'cancel' ? api.cancelCard(card.id) : api.archiveCard(card.id),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      void queryClient.invalidateQueries({ queryKey: queryKeyPrefixes.board(card.project_id) });
    },
    onError: (err) => setError(dispatchErrorMessage(err)),
  });

  // The dedicated endpoint changes the flag from any non-archived column (D5); the answer is the saved card.
  const agentic = useMutation({
    mutationFn: (enabled: boolean) => api.setAgenticExecution(card.id, enabled),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      upsertBoardCard(queryClient, updated);
    },
    onError: (err) => setError(dispatchErrorMessage(err)),
  });

  // The type is independent of the job (D3, D7): the PATCH carries only `type` and the saved card
  // replaces the local one and the cached board card, without touching jobs, the queue or the column.
  const changeType = useMutation({
    mutationFn: (next: CardType) => api.updateCard(card.id, { type: next }),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      upsertBoardCard(queryClient, updated);
    },
    onError: (err) => setError(dispatchErrorMessage(err)),
  });

  // Manual dispatch of the column chain (D6): a new execution that leaves the card's flag as it is.
  const run = useMutation({
    mutationFn: () => api.runCard(card.id),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      upsertBoardCard(queryClient, updated);
    },
    onError: (err) => setError(dispatchErrorMessage(err)),
  });

  return (
    <Modal title={`${card.key} · ${card.title}`} onClose={onClose}>
      <Row $gap={3}>
        <StatusBadge status={card.status} queuePosition={positionOfCard(card.id)} />
        {canPickColumn ? (
          <>
            <Label>
              Coluna
              <Select
                $size="sm"
                $touchTarget
                value={selectedColumn}
                disabled={moving}
                aria-describedby={showDraftHint ? 'card-column-draft-hint' : undefined}
                onPointerDown={() => {
                  keyboardBrowsing.current = false;
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    // With no draft, Enter picks from the open list: that change moves at once.
                    keyboardBrowsing.current = false;
                    if (draftColumn === null) return;
                    e.preventDefault();
                    moveTo(draftColumn);
                    return;
                  }
                  keyboardBrowsing.current = isBrowsingKey(e.key);
                }}
                onBlur={() => {
                  keyboardBrowsing.current = false;
                  setDraftColumn(null);
                }}
                onChange={(e) => {
                  if (keyboardBrowsing.current) setDraftColumn(e.target.value);
                  else moveTo(e.target.value);
                }}
              >
                {columns.data?.columns.map((column) => (
                  <option key={column.key} value={column.key}>
                    {column.name}
                  </option>
                ))}
              </Select>
            </Label>
            {showDraftHint && <Muted id="card-column-draft-hint">Pressione Enter para mover</Muted>}
          </>
        ) : (
          <Muted>Coluna: {columnName}</Muted>
        )}
        {card.epic_id && <Muted>Épico: {card.epic_title ?? '…'}</Muted>}
        {card.type !== 'epic' && card.repository && (
          <Muted>
            Repositório: <InlineCode>{card.repository.label}</InlineCode>
            {card.repository.unlinked ? ' (desvinculado)' : ''}
          </Muted>
        )}
        {card.pr_url && (
          <a href={card.pr_url} target="_blank" rel="noreferrer">
            {card.pr_merged_at ? 'Pull request (mergeado)' : 'Pull request'}
          </a>
        )}
        <CardIssueRef
          issueNumber={card.github_issue_number}
          issue={card.issue}
          repositorySlug={card.repository?.slug}
        />
        {card.branch_name && (
          <Muted>
            Branch: <InlineCode>{card.branch_name}</InlineCode>
          </Muted>
        )}
        {card.commit_hash && (
          <Muted>
            Commit: <InlineCode>{card.commit_hash}</InlineCode>
          </Muted>
        )}
        {card.is_archived && <Muted>Arquivado</Muted>}
      </Row>
      <CardRefs card={card} removedDecisionKeys={epicQuery.data?.removed_decision_keys} />
      {canEditRefs(card, epicQuery.data) && (
        <CardRefsEditor
          card={card}
          epic={epicQuery.data}
          onSaved={(updated) => {
            setCard(updated);
            upsertBoardCard(queryClient, updated);
          }}
        />
      )}
      {!card.is_archived && (
        <Row>
          <Label>
            Tipo
            <Select
              $size="sm"
              value={card.type}
              disabled={changeType.isPending}
              onChange={(e) => changeType.mutate(e.target.value as CardType)}
            >
              {(Object.keys(CARD_TYPE_LABELS) as CardType[]).map((type) => {
                const epicUnavailable = type === 'epic' && !card.epic_id;
                return (
                  <option
                    key={type}
                    value={type}
                    disabled={epicUnavailable}
                    title={epicUnavailable ? 'Vincule um épico ao card antes de torná-lo Épico' : undefined}
                  >
                    {CARD_TYPE_LABELS[type]}
                  </option>
                );
              })}
            </Select>
          </Label>
        </Row>
      )}
      {!card.is_archived && !isEpic && (
        <Row>
          <CheckboxField
            label="Execução Agêntica"
            checked={card.agentic_execution}
            disabled={agentic.isPending}
            onChange={(e) => agentic.mutate(e.target.checked)}
          />
        </Row>
      )}
      {card.merge_conflict_at && (
        <Notice $tone="warning" role="status">
          {MERGE_CONFLICT_TEXT}
        </Notice>
      )}
      {card.description && <Markdown>{card.description}</Markdown>}
      {card.last_summary && <Muted>{card.last_summary}</Muted>}
      {card.last_error && <ErrorText>{card.last_error}</ErrorText>}
      {!isEpic && <CardChain cardId={card.id} projectId={card.project_id} readOnly={card.is_archived} />}
      <Tabs
        label="Detalhes do card"
        panelId="card-detail"
        active={view}
        onChange={(id) => setView(id as View)}
        tabs={[
          {
            id: 'answers',
            label: 'Respostas',
            content: <CardRuns cardId={card.id} projectId={card.project_id} />,
          },
          {
            id: 'logs',
            label: 'Logs',
            content: (
              <Terminal
                lines={lines}
                emptyText={history.isLoading ? 'Carregando logs…' : 'Nenhum log para este card.'}
              />
            ),
          },
          { id: 'handoff', label: 'Handoff', content: <CardHandoff card={card} /> },
        ]}
      />
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        {!card.is_archived && (
          <Button onClick={() => setDialog('move')}>
            <ArrowRightLeft size={14} /> Mover para outro quadro
          </Button>
        )}
        {canEdit(card, columns.data?.columns) && (
          <>
            <Button onClick={() => setDialog('edit')}>
              <Pencil size={14} /> Editar
            </Button>
            <Button $variant="danger" onClick={() => setDialog('delete')}>
              <Trash2 size={14} /> Excluir
            </Button>
          </>
        )}
        {canRunAgents(card, columnSteps) && (
          <Button onClick={() => run.mutate()} disabled={ACTIVE.has(card.status) || run.isPending}>
            <Play size={14} /> Executar agentes
          </Button>
        )}
        {!card.is_archived && card.status === 'running' && (
          <Button $variant="danger" onClick={() => action.mutate('cancel')} disabled={action.isPending}>
            <Square size={14} /> Interromper
          </Button>
        )}
        {!card.is_archived && card.status === 'waiting_clone' && (
          // Leaves the wait only: the clone goes on (RF-23).
          <Button $variant="danger" onClick={() => action.mutate('cancel')} disabled={action.isPending}>
            <Square size={14} /> Cancelar espera
          </Button>
        )}
        {!card.is_archived && !isEpic && RETRYABLE.has(card.status) && (
          <Button onClick={() => action.mutate('retry')} disabled={action.isPending}>
            <RotateCcw size={14} /> Tentar novamente
          </Button>
        )}
        {isFinalColumn(columns.data?.columns, card.column) && !card.is_archived && (
          <Button $variant="primary" onClick={() => action.mutate('archive')} disabled={action.isPending}>
            <Archive size={14} /> Confirmar deploy e arquivar
          </Button>
        )}
      </Row>
      {dialog === 'edit' && <CardFormDialog projectId={card.project_id} card={card} onClose={() => setDialog(null)} />}
      {dialog === 'delete' && <DeleteCardDialog card={card} onClose={() => setDialog(null)} onDeleted={onClose} />}
      {dialog === 'move' && <MoveCardDialog card={card} onClose={() => setDialog(null)} />}
      <InterruptMoveDialog cardMove={cardMove} />
    </Modal>
  );
}
