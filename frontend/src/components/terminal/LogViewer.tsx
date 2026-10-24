import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Archive, RotateCcw, Square } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';
import { logStore, taskLogKey, useLiveLogs, type LogLine } from '../../hooks/logStore';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import { COLUMN_LABELS, type TaskCard } from '../../types/api';
import { StatusBadge } from '../kanban/StatusBadge';
import { CardRuns } from '../runs/AgentRunList';
import { Modal } from '../layout/Modal';
import { Terminal } from './Terminal';

const RETRYABLE = new Set(['failed', 'runner_disconnected', 'cancelled', 'queued']);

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
  const [view, setView] = useState<'answers' | 'logs'>('answers');
  const key = taskLogKey(card.id);

  // Live lines from before opening are already part of the persisted history.
  useEffect(() => logStore.clear(key), [key]);

  // Follow card updates pushed over the WebSocket.
  useEffect(() => {
    const unsubscribe = queryClient.getQueryCache().subscribe(() => {
      for (const [, cards] of queryClient.getQueriesData<TaskCard[]>({ queryKey: ['board', card.project_id] })) {
        const found = cards?.find((c) => c.id === card.id);
        if (found && found.updated_at !== card.updated_at) setCard(found);
      }
    });
    return unsubscribe;
  }, [queryClient, card.id, card.project_id, card.updated_at]);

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

  return (
    <Modal title={card.title} onClose={onClose}>
      <Row $gap={3}>
        <StatusBadge status={card.status} />
        <Muted>Coluna: {COLUMN_LABELS[card.column]}</Muted>
        {card.branch_name && <Muted>Branch: {card.branch_name}</Muted>}
        {card.commit_hash && <Muted>Commit: {card.commit_hash}</Muted>}
        {card.is_archived && <Muted>Arquivado</Muted>}
      </Row>
      {card.description && <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{card.description}</p>}
      {card.last_summary && <Muted>{card.last_summary}</Muted>}
      {card.last_error && <ErrorText>{card.last_error}</ErrorText>}
      <Tabs role="tablist">
        <Tab role="tab" aria-selected={view === 'answers'} $active={view === 'answers'} onClick={() => setView('answers')}>
          Respostas
        </Tab>
        <Tab role="tab" aria-selected={view === 'logs'} $active={view === 'logs'} onClick={() => setView('logs')}>
          Logs
        </Tab>
      </Tabs>
      {view === 'answers' ? (
        <CardRuns cardId={card.id} />
      ) : (
        <Terminal lines={lines} emptyText={history.isLoading ? 'Carregando logs…' : 'Nenhum log para este card.'} />
      )}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        {card.status === 'running' && (
          <Button $variant="danger" onClick={() => action.mutate('cancel')} disabled={action.isPending}>
            <Square size={14} /> Interromper
          </Button>
        )}
        {RETRYABLE.has(card.status) && (
          <Button onClick={() => action.mutate('retry')} disabled={action.isPending}>
            <RotateCcw size={14} /> Tentar novamente
          </Button>
        )}
        {card.column === 'production' && !card.is_archived && (
          <Button $variant="primary" onClick={() => action.mutate('archive')} disabled={action.isPending}>
            <Archive size={14} /> Confirmar deploy e arquivar
          </Button>
        )}
      </Row>
    </Modal>
  );
}
