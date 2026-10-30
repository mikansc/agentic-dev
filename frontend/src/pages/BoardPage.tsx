import { Plus, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { Board } from '../components/kanban/Board';
import { BoardSelector } from '../components/kanban/BoardSelector';
import { CardFormDialog } from '../components/kanban/CardFormDialog';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { boardByPrefix, defaultBoard, useBoards } from '../hooks/useBoards';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { boardPath, SECTION_LABELS } from '../routes/paths';
import { errorMessage } from '../services/api';
import { Button, ErrorText, Muted, Row } from '../styles/ui';

export const BOARD_NOT_FOUND = 'Quadro não encontrado; exibindo o padrão';

const Notice = styled.p`
  margin: 0 0 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

/**
 * The project's Kanban. Which board shows comes from `?board=PREFIX` (feature 026, R13): without it, the
 * default board; an unknown prefix falls back to the default, drops the query (replace) and says so.
 */
export function BoardPage() {
  const { project, openCard } = useProjectContext();
  const [creating, setCreating] = useState(false);
  const [notFound, setNotFound] = useState(false);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const boards = useBoards(project.id);
  useDocumentTitle(SECTION_LABELS.board, project.name);

  const requested = params.get('board');
  const fromQuery = boardByPrefix(boards.data, requested);
  const board = fromQuery ?? defaultBoard(boards.data);
  const unknown = !!requested && !!boards.data && !fromQuery;

  useEffect(() => {
    if (!unknown) return;
    setNotFound(true);
    setParams({}, { replace: true });
  }, [unknown, setParams]);

  if (boards.isLoading) return <Muted>Carregando quadros…</Muted>;
  if (boards.error) return <ErrorText>{errorMessage(boards.error)}</ErrorText>;
  if (!board) return <ErrorText>O projeto não tem quadro padrão.</ErrorText>;

  return (
    <>
      {notFound && (
        <Notice role="status">
          {BOARD_NOT_FOUND}
          <Button type="button" $variant="ghost" aria-label="Fechar aviso" onClick={() => setNotFound(false)}>
            <X size={12} />
          </Button>
        </Notice>
      )}
      <Row $justify="space-between" style={{ marginBottom: 12 }}>
        <Row>
          <BoardSelector
            boards={boards.data ?? []}
            value={board.id}
            onChange={(next) => {
              setNotFound(false);
              // A new history entry per switch; the default board keeps the canonical URL, without the query.
              void navigate(boardPath(project.id, next.is_default ? null : next.prefix));
            }}
          />
          <Muted>
            {board.description ?? 'Mover um card dispara os agentes da coluna de destino.'}
          </Muted>
        </Row>
        <Button $variant="primary" onClick={() => setCreating(true)}>
          <Plus size={14} /> Novo card
        </Button>
      </Row>
      <Board key={board.id} projectId={project.id} boardId={board.id} onOpenCard={openCard} />
      {creating && <CardFormDialog projectId={project.id} boardId={board.id} onClose={() => setCreating(false)} />}
    </>
  );
}
