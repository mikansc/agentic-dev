import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Archive, ArrowRightLeft, Pencil, Play, RotateCcw, Square, Trash2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';
import { logStore, taskLogKey, useLiveLogs, type LogLine } from '../../hooks/logStore';
import { useBoardColumns, useBoardPipeline } from '../../hooks/useBoards';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import {
  columnLabel,
  FINAL_COLUMN_KEY,
  INITIAL_COLUMN_KEY,
  type CardStatus,
  type PipelineStep,
  type TaskCard,
} from '../../types/api';
import { Markdown } from '../common/Markdown';
import { Notice } from '../discover/DiscoverNotices';
import { MERGE_CONFLICT_TEXT } from '../kanban/Card';
import { CardFormDialog, upsertBoardCard } from '../kanban/CardFormDialog';
import { CardRefs } from '../kanban/CardRefs';
import { DeleteCardDialog } from '../kanban/DeleteCardDialog';
import { MoveCardDialog } from '../kanban/MoveCardDialog';
import { StatusBadge } from '../kanban/StatusBadge';
import { CardRuns } from '../runs/AgentRunList';
import { CardChain } from '../runs/CardChain';
import { CardHandoff } from '../runs/CardHandoff';
import { Modal } from '../layout/Modal';
import { Terminal } from './Terminal';

// `waiting_slot` and `waiting_clone` stay out: the card starts on its own when a slot frees (feature 028) or the clone
// ends (epic 3a00a718); moving it leaves the wait.
export const RETRYABLE: ReadonlySet<CardStatus> = new Set<CardStatus>(['failed', 'runner_disconnected', 'cancelled', 'queued']);

/** Statuses with a job about to run or running: the card can't be edited or deleted (backend answers 409). */
const ACTIVE: ReadonlySet<CardStatus> = new Set<CardStatus>(['running', 'queued', 'waiting_slot', 'waiting_clone']);

/** Edit, (un)link and delete only apply to cards waiting in the Backlog (FR-005, FR-013). */
export function canEdit(card: TaskCard): boolean {
  return !card.is_archived && card.column === INITIAL_COLUMN_KEY && !ACTIVE.has(card.status);
}

/** Manual run (D6): only a non-archived, idle card whose column has agents and whose flag is off. */
export function canRunAgents(card: TaskCard, steps: PipelineStep[]): boolean {
  return !card.is_archived && card.status === 'idle' && !card.agentic_execution && steps.length > 0;
}

const Tabs = styled.div`
  display: flex;
  gap: 4px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const Tab = styled.button<{ $active: boolean }>`
  padding: 6px 10px;
  border: none;
  background: none;
  cursor: pointer;
  border-bottom: 2px solid ${({ $active, theme }) => ($active ? theme.colors.primary : 'transparent')};
  color: ${({ $active, theme }) => ($active ? theme.colors.text : theme.colors.textMuted)};
`;

/** Card details with persisted logs followed by the live stream for that card. */
export function LogViewer({ card: initial, onClose }: { card: TaskCard; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [card, setCard] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<'answers' | 'logs' | 'handoff'>('answers');
  const [dialog, setDialog] = useState<'edit' | 'delete' | 'move' | null>(null);
  const key = taskLogKey(card.id);

  // Live lines from before opening are already part of the persisted history.
  useEffect(() => logStore.clear(key), [key]);

  // Follow card updates pushed over the WebSocket; close when the card is deleted elsewhere.
  useEffect(() => {
    const boards = () => queryClient.getQueriesData<TaskCard[]>({ queryKey: ['board', card.project_id] });
    let seen = boards().some(([, cards]) => cards?.some((c) => c.id === card.id));
    const unsubscribe = queryClient.getQueryCache().subscribe(() => {
      let present = false;
      for (const [, cards] of boards()) {
        const found = cards?.find((c) => c.id === card.id);
        if (!found) continue;
        present = true;
        if (found.updated_at !== card.updated_at) setCard(found);
      }
      if (seen && !present && !card.is_archived) onClose();
      seen = seen || present;
    });
    return unsubscribe;
  }, [queryClient, card.id, card.project_id, card.updated_at, card.is_archived, onClose]);

  const columns = useBoardColumns(card.board_id);
  const pipeline = useBoardPipeline(card.board_id);
  const { positionOfCard } = useSlotQueue(card.project_id);
  const columnName = columns.data?.columns.find((c) => c.key === card.column)?.name ?? columnLabel(card.column);
  const columnSteps = pipeline.data?.columns[card.column] ?? [];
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
      void queryClient.invalidateQueries({ queryKey: ['board', card.project_id] });
    },
    onError: (err) => setError(errorMessage(err)),
  });

  // The dedicated endpoint changes the flag from any non-archived column (D5); the answer is the saved card.
  const agentic = useMutation({
    mutationFn: (enabled: boolean) => api.setAgenticExecution(card.id, enabled),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      upsertBoardCard(queryClient, updated);
    },
    onError: (err) => setError(errorMessage(err)),
  });

  // Manual dispatch of the column chain (D6): a new execution that leaves the card's flag as it is.
  const run = useMutation({
    mutationFn: () => api.runCard(card.id),
    onSuccess: (updated) => {
      setError(null);
      setCard(updated);
      upsertBoardCard(queryClient, updated);
    },
    onError: (err) => setError(errorMessage(err)),
  });

  return (
    <Modal title={`${card.key} · ${card.title}`} onClose={onClose}>
      <Row $gap={3}>
        <StatusBadge status={card.status} queuePosition={positionOfCard(card.id)} />
        <Muted>Coluna: {columnName}</Muted>
        {card.epic_id && <Muted>Épico: {card.epic_title ?? '…'}</Muted>}
        {card.pr_url && (
          <a href={card.pr_url} target="_blank" rel="noreferrer">
            {card.pr_merged_at ? 'Pull request (mergeado)' : 'Pull request'}
          </a>
        )}
        {card.branch_name && <Muted>Branch: {card.branch_name}</Muted>}
        {card.commit_hash && <Muted>Commit: {card.commit_hash}</Muted>}
        {card.is_archived && <Muted>Arquivado</Muted>}
      </Row>
      <CardRefs card={card} />
      {!card.is_archived && (
        <Row>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input
              type="checkbox"
              checked={card.agentic_execution}
              disabled={agentic.isPending}
              onChange={(e) => agentic.mutate(e.target.checked)}
            />
            Execução Agêntica
          </label>
        </Row>
      )}
      {card.merge_conflict_at && <Notice role="status">{MERGE_CONFLICT_TEXT}</Notice>}
      {card.description && <Markdown>{card.description}</Markdown>}
      {card.last_summary && <Muted>{card.last_summary}</Muted>}
      {card.last_error && <ErrorText>{card.last_error}</ErrorText>}
      <CardChain cardId={card.id} />
      <Tabs role="tablist">
        <Tab role="tab" aria-selected={view === 'answers'} $active={view === 'answers'} onClick={() => setView('answers')}>
          Respostas
        </Tab>
        <Tab role="tab" aria-selected={view === 'logs'} $active={view === 'logs'} onClick={() => setView('logs')}>
          Logs
        </Tab>
        <Tab role="tab" aria-selected={view === 'handoff'} $active={view === 'handoff'} onClick={() => setView('handoff')}>
          Handoff
        </Tab>
      </Tabs>
      {view === 'answers' ? (
        <CardRuns cardId={card.id} projectId={card.project_id} />
      ) : view === 'handoff' ? (
        <CardHandoff card={card} />
      ) : (
        <Terminal lines={lines} emptyText={history.isLoading ? 'Carregando logs…' : 'Nenhum log para este card.'} />
      )}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        {!card.is_archived && (
          <Button onClick={() => setDialog('move')}>
            <ArrowRightLeft size={14} /> Mover para outro quadro
          </Button>
        )}
        {canEdit(card) && (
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
          <Button onClick={() => run.mutate()} disabled={run.isPending}>
            <Play size={14} /> Executar agentes
          </Button>
        )}
        {card.status === 'running' && (
          <Button $variant="danger" onClick={() => action.mutate('cancel')} disabled={action.isPending}>
            <Square size={14} /> Interromper
          </Button>
        )}
        {card.status === 'waiting_clone' && (
          // Leaves the wait only: the clone goes on (RF-23).
          <Button $variant="danger" onClick={() => action.mutate('cancel')} disabled={action.isPending}>
            <Square size={14} /> Cancelar espera
          </Button>
        )}
        {RETRYABLE.has(card.status) && (
          <Button onClick={() => action.mutate('retry')} disabled={action.isPending}>
            <RotateCcw size={14} /> Tentar novamente
          </Button>
        )}
        {card.column === FINAL_COLUMN_KEY && !card.is_archived && (
          <Button $variant="primary" onClick={() => action.mutate('archive')} disabled={action.isPending}>
            <Archive size={14} /> Confirmar deploy e arquivar
          </Button>
        )}
      </Row>
      {dialog === 'edit' && <CardFormDialog projectId={card.project_id} card={card} onClose={() => setDialog(null)} />}
      {dialog === 'delete' && <DeleteCardDialog card={card} onClose={() => setDialog(null)} onDeleted={onClose} />}
      {dialog === 'move' && <MoveCardDialog card={card} onClose={() => setDialog(null)} />}
    </Modal>
  );
}
