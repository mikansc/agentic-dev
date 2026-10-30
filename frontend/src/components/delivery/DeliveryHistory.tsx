import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { useBoardColumns } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Muted, Row } from '../../styles/ui';
import { columnLabel, type TaskCard } from '../../types/api';
import { StatusBadge } from '../kanban/StatusBadge';

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
  tbody tr { cursor: pointer; }
  tbody tr:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  td.mono { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

/** Every card of the delivery — active and archived (FR-013). */
export function DeliveryHistory({ deliveryId, onOpenCard }: { deliveryId: string; onOpenCard: (card: TaskCard) => void }) {
  const [onlyArchived, setOnlyArchived] = useState(false);
  const cards = useQuery({ queryKey: queryKeys.deliveryCards(deliveryId), queryFn: () => api.listDeliveryCards(deliveryId) });
  // A delivery's cards are created together on one board (the default one at the time, feature 026).
  const columns = useBoardColumns(cards.data?.[0]?.board_id);
  const names = new Map(columns.data?.columns.map((c) => [c.key, c.name]));

  if (cards.isLoading) return <Muted>Carregando histórico…</Muted>;
  if (cards.error) return <ErrorText>{errorMessage(cards.error)}</ErrorText>;
  const rows = (cards.data ?? [])
    .filter((c) => !onlyArchived || c.is_archived)
    .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.position - b.position);
  const archivedCount = (cards.data ?? []).filter((c) => c.is_archived).length;

  return (
    <div>
      <Row $justify="space-between">
        <Muted>
          {cards.data?.length ?? 0} cards · {archivedCount} arquivados
        </Muted>
        <label>
          <input type="checkbox" checked={onlyArchived} onChange={(e) => setOnlyArchived(e.target.checked)} /> Somente
          arquivados
        </label>
      </Row>
      <Table>
        <thead>
          <tr>
            <th>Tarefa</th>
            <th>Coluna</th>
            <th>Status</th>
            <th>Commit</th>
            <th>Arquivado em</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((card) => (
            <tr key={card.id} onClick={() => onOpenCard(card)}>
              <td>{card.title}</td>
              <td>{names.get(card.column) ?? columnLabel(card.column)}</td>
              <td>
                <StatusBadge status={card.status} />
              </td>
              <td className="mono">{card.commit_hash ?? '—'}</td>
              <td>{card.archived_at ? new Date(card.archived_at).toLocaleString() : '—'}</td>
            </tr>
          ))}
          {rows.length === 0 && (
            <tr>
              <td colSpan={5}>
                <Muted>Nenhum card.</Muted>
              </td>
            </tr>
          )}
        </tbody>
      </Table>
    </div>
  );
}
