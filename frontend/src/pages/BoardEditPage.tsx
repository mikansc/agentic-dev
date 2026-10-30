import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router';
import { BoardColumnsEditor } from '../components/boards/BoardColumnsEditor';
import { BoardHeaderForm } from '../components/boards/BoardHeaderForm';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { boardByPrefix, useBoards } from '../hooks/useBoards';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { boardPath, projectPath, projectSettingsPath, PROPERTIES_LABELS } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../styles/ui';
import type { Board } from '../types/api';
import type { BoardsLocationState } from './BoardsSettingsPage';

/** Why the board cannot be deleted, or null when it can (FR-006). */
export function deleteBlockedReason(board: Board): string | null {
  if (board.is_default) return 'Torne outro quadro padrão antes de excluir este';
  if (board.active_cards > 0)
    return `Há ${board.active_cards} ${board.active_cards === 1 ? 'card ativo' : 'cards ativos'} neste quadro`;
  return null;
}

/** Properties › Quadros Kanban › one board: title, description, default, delete and columns (feature 026). */
export function BoardEditPage() {
  const { project } = useProjectContext();
  const { prefix } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const boards = useBoards(project.id);
  const board = boardByPrefix(boards.data, prefix);
  const [confirm, setConfirm] = useState<'default' | 'delete' | null>(null);
  useDocumentTitle(board?.name ?? PROPERTIES_LABELS.boards, project.name);
  const listPath = projectSettingsPath(project.id, 'boards');

  const makeDefault = useMutation({
    mutationFn: (b: Board) => api.updateBoard(b.id, { is_default: true }),
    onSuccess: () => {
      setConfirm(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(project.id) });
    },
  });
  const remove = useMutation({
    mutationFn: (b: Board) => api.deleteBoard(b.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(project.id) });
      void navigate(listPath);
    },
  });

  if (boards.isLoading) return <Muted>Carregando quadro…</Muted>;
  if (boards.error) return <ErrorText>{errorMessage(boards.error)}</ErrorText>;
  // A board created or renamed elsewhere may be on its way: wait for the refetch before giving up.
  if (!board && boards.isFetching) return <Muted>Carregando quadro…</Muted>;
  if (!board) return <Navigate replace to={listPath} state={{ notFound: true } satisfies BoardsLocationState} />;
  const blocked = deleteBlockedReason(board);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Link to={listPath} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
        <ArrowLeft size={14} /> {PROPERTIES_LABELS.boards}
      </Link>
      <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <BoardHeaderForm key={board.id} board={board} />
        <Row $justify="space-between">
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input
              type="checkbox"
              checked={board.is_default}
              disabled={board.is_default || makeDefault.isPending}
              onChange={() => setConfirm('default')}
            />
            Tornar padrão
            {board.is_default && <Muted>· Este é o quadro padrão</Muted>}
          </label>
          <Row>
            <Link to={boardPath(project.id, board.is_default ? null : board.prefix)}>
              Abrir no Kanban
            </Link>
            <span title={blocked ?? undefined}>
              <Button $variant="danger" type="button" disabled={!!blocked} onClick={() => setConfirm('delete')}>
                <Trash2 size={14} /> Excluir quadro
              </Button>
            </span>
          </Row>
        </Row>
        {blocked && !board.is_default && <Muted>{blocked}.</Muted>}
      </Panel>
      <BoardColumnsEditor
        key={board.id}
        projectId={project.id}
        boardId={board.id}
        onOpenAgents={() => void navigate(projectPath(project.id, 'agents'))}
      />

      {confirm === 'default' && (
        <ConfirmDialog
          title="Tornar padrão"
          message={`Novas idas à Execução criarão cards em "${board.name}". Os cards existentes ficam onde estão.`}
          confirmLabel="Tornar padrão"
          pending={makeDefault.isPending}
          error={makeDefault.error ? errorMessage(makeDefault.error) : null}
          onConfirm={() => makeDefault.mutate(board)}
          onCancel={() => setConfirm(null)}
        />
      )}
      {confirm === 'delete' && (
        <ConfirmDialog
          danger
          title={`Excluir o quadro "${board.name}"`}
          message="O quadro, suas colunas, agentes configurados e cards arquivados serão apagados. Esta ação não pode ser desfeita."
          confirmLabel="Excluir quadro"
          pending={remove.isPending}
          error={remove.error ? errorMessage(remove.error) : null}
          onConfirm={() => remove.mutate(board)}
          onCancel={() => setConfirm(null)}
        />
      )}
    </div>
  );
}
