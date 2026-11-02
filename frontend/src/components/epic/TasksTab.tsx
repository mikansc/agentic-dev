import { useQuery } from '@tanstack/react-query';
import { KanbanSquare } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useBoards } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicBoardPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { Epic } from '../../types/api';
import { EpicProgressBar } from './EpicsView';

const Table = styled.table`
  border-collapse: collapse;
  font-size: 13px;
  th, td { text-align: left; padding: 6px 10px; border-bottom: 1px solid ${({ theme }) => theme.colors.border}; }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
`;

const BoardLink = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: ${({ theme }) => theme.colors.primary};
`;

/**
 * Progress of the epic's cards: done over total and the active ones per board column. The cards themselves are
 * followed on the Kanban, filtered by the epic (no columns are copied here, SC-004).
 */
export function TasksTab({ epic }: { epic: Epic }) {
  const progress = useQuery({
    queryKey: queryKeys.epicProgress(epic.project_id, epic.id),
    queryFn: () => api.getEpicProgress(epic.project_id, epic.id),
  });
  const boards = useBoards(epic.project_id);
  // The boards holding the epic's cards, else its target board, else the default one.
  const boardIds = [...new Set(epic.cards.map((c) => c.board_id))];
  if (boardIds.length === 0) boardIds.push(epic.target_board_id ?? boards.data?.find((b) => b.is_default)?.id ?? '');
  const linked = (boards.data ?? []).filter((b) => boardIds.includes(b.id));

  if (progress.error) return <ErrorText>{errorMessage(progress.error)}</ErrorText>;
  const data = progress.data;
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Row>
        <strong>Progresso</strong>
        {data ? <EpicProgressBar done={data.done} total={data.total} /> : <Muted>Carregando…</Muted>}
      </Row>
      {data && data.by_column.length > 0 && (
        <Table aria-label="Cards por coluna">
          <thead>
            <tr>
              <th>Quadro</th>
              <th>Coluna</th>
              <th>Cards</th>
            </tr>
          </thead>
          <tbody>
            {data.by_column.map((item) => (
              <tr key={`${item.board_id}-${item.column}`}>
                <td>{item.board_name}</td>
                <td>{item.column_name}</td>
                <td>{item.count}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {data && data.total === 0 && (
        <Muted>Os cards deste épico aparecem aqui assim que forem criados no Kanban, vinculados ao épico.</Muted>
      )}
      <Row>
        {linked.map((board) => (
          <BoardLink key={board.id} to={epicBoardPath(epic.project_id, epic.id, board.is_default ? null : board.prefix)}>
            <KanbanSquare size={14} aria-hidden /> Abrir no Kanban{linked.length > 1 ? ` (${board.name})` : ''}
          </BoardLink>
        ))}
      </Row>
    </Panel>
  );
}
