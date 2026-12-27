import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useNavigationType, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { Board } from '../components/kanban/Board';
import { BoardSelector } from '../components/kanban/BoardSelector';
import { CardFormDialog } from '../components/kanban/CardFormDialog';
import { activeEpics } from '../components/kanban/epicFilter';
import { EpicFilterSelect } from '../components/kanban/EpicFilterSelect';
import { RunnerOfflineBanner } from '../components/kanban/RunnerOfflineBanner';
import { useProjectContext } from '../components/layout/ProjectContext';
import { useShell } from '../components/layout/ShellContext';
import { Badge, Button, ErrorText, LoadingState, Muted, Notice, Row } from '../components/ui';
import { boardByPrefix, defaultBoard, useBoards } from '../hooks/useBoards';
import { useCurrentUsername } from '../hooks/useCurrentUsername';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { boardPath, epicBoardPath, SECTION_LABELS } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import { readLastBoardId, writeLastBoardId } from '../services/preferences';
import { down } from '../styles/theme';

export const BOARD_NOT_FOUND = 'Quadro não encontrado; exibindo o padrão';

/** One row, one primary action: the board selector on the left, "Novo card" as the single focal action (F7). */
const HeaderRow = styled(Row).attrs({ $justify: 'space-between', $gap: 3 })`
  /* On phones, pin the primary action to the bottom of the viewport so it sits in the thumb zone (F17). */
  ${down('sm')} {
    position: sticky;
    bottom: 0;
    z-index: ${({ theme }) => theme.zIndex.navbar};
    padding: ${({ theme }) => theme.space(2)} 0;
    background: ${({ theme }) => theme.colors.bg};
  }
`;

/**
 * The project's Kanban. Which board shows comes from `?board=PREFIX` (feature 026, R13): without it, the
 * default board; an unknown prefix falls back to the default, drops the query (replace) and says so.
 * Without it, on entering the Kanban or on a new navigation (PUSH) to it, the last non-default board seen in the
 * project (localStorage) is restored into the URL; going back (POP) inside the visit does not. The board shown is
 * always the one saved. `?epic=<id>` shows only the cards of that epic (feature 029), with a chip that removes the filter.
 */
export function BoardPage() {
  const { project, openCard } = useProjectContext();
  const [creating, setCreating] = useState(false);
  const [notFound, setNotFound] = useState(false);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const navigationType = useNavigationType();
  // The first location of this mount is the entry into the Kanban; once it changes, a POP is going back in history.
  const [entryKey] = useState(location.key);
  const [moved, setMoved] = useState(false);
  const left = moved || location.key !== entryKey;
  useEffect(() => {
    if (left) setMoved(true);
  }, [left]);
  const boards = useBoards(project.id);
  const { username, ready: userReady } = useCurrentUsername();
  useDocumentTitle(SECTION_LABELS.board, project.name);

  const requested = params.get('board');
  const epicId = params.get('epic') ?? undefined;
  const epic = useQuery({
    queryKey: queryKeys.epic(project.id, epicId ?? ''),
    queryFn: () => api.getEpic(project.id, epicId!),
    enabled: !!epicId,
  });
  const epics = useQuery({ queryKey: queryKeys.epics(project.id), queryFn: () => api.listEpics(project.id) });
  const listed = activeEpics(epics.data ?? []);
  // The filtered epic may have left the active list; getEpic still gives its title (D5).
  const epicTitle = epicId ? listed.find((item) => item.id === epicId)?.title ?? epic.data?.title ?? '…' : 'Todos';
  const fromQuery = boardByPrefix(boards.data, requested);
  // Without ?board=, the last non-default board seen is restored when entering the Kanban or on a new navigation to
  // it (e.g. the sidebar link), never when going back in history. Derived from the location alone, so the board
  // stays restored until the URL carries it (the router commits navigations in a transition).
  const restoring = !requested && (!left || navigationType === 'PUSH');
  const savedId = restoring && userReady ? readLastBoardId(username, project.id) : null;
  const restored = savedId ? boards.data?.find((b) => b.id === savedId && !b.is_default) : undefined;
  const board = fromQuery ?? restored ?? defaultBoard(boards.data);
  const unknown = !!requested && !!boards.data && !fromQuery;

  // Contribute a "Novo card" command to the command palette while a board is shown (feature 038, FR-005).
  const { registerCommands } = useShell();
  const boardId = board?.id;
  const boardName = board?.name;
  useEffect(() => {
    if (!boardId) return;
    return registerCommands('board-page', [
      { id: 'board-page:new-card', label: 'Novo card', hint: boardName, run: () => setCreating(true) },
    ]);
  }, [registerCommands, boardId, boardName]);

  // The board shown is the selected board: keep it in localStorage (cleared for the default) and, when it came
  // from storage, put it in the URL by replacing the entry, keeping the other params (epic, card).
  const boardPrefix = board?.prefix;
  const restoredPrefix = restored?.prefix;
  const savedBoardId = board && !board.is_default ? board.id : null;
  useEffect(() => {
    if (!userReady || !boardId || !boardPrefix) return;
    writeLastBoardId(username, project.id, savedBoardId);
    if (!restoredPrefix) return;
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set('board', restoredPrefix);
        return next;
      },
      { replace: true },
    );
  }, [userReady, username, project.id, boardId, boardPrefix, savedBoardId, restoredPrefix, setParams]);

  useEffect(() => {
    if (!unknown) return;
    setNotFound(true);
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete('board');
        return next;
      },
      { replace: true },
    );
  }, [unknown, setParams]);

  // The saved board is per user: wait for /me so the restoration reads the right key.
  if (boards.isLoading || !userReady) return <LoadingState label="Carregando quadros…" />;
  if (boards.error) return <ErrorText role="alert">{errorMessage(boards.error)}</ErrorText>;
  if (!board) return <ErrorText>O projeto não tem quadro padrão.</ErrorText>;

  return (
    <>
      {notFound && (
        <Notice $tone="warning" role="status" onDismiss={() => setNotFound(false)}>
          {BOARD_NOT_FOUND}
        </Notice>
      )}
      <HeaderRow>
        <BoardSelector
          boards={boards.data ?? []}
          value={board.id}
          projectName={project.name}
          onChange={(next) => {
            setNotFound(false);
            // Saved before navigating: choosing the default is a PUSH without ?board=, which must not restore.
            writeLastBoardId(username, project.id, next.is_default ? null : next.id);
            // A new history entry per switch; the default board keeps the canonical URL, without the query.
            const prefix = next.is_default ? null : next.prefix;
            void navigate(epicId ? epicBoardPath(project.id, epicId, prefix) : boardPath(project.id, prefix));
          }}
        />
        <Button $variant="primary" onClick={() => setCreating(true)}>
          <Plus size={14} /> Novo card
        </Button>
      </HeaderRow>
      <Row $gap={3}>
        <EpicFilterSelect
          epics={listed}
          epicId={epicId}
          title={epicTitle}
          onSelect={(nextEpicId) => {
            // The URL stays the source of truth (D3); setParams without replace records a history entry.
            const next = new URLSearchParams(params);
            if (nextEpicId) next.set('epic', nextEpicId);
            else next.delete('epic');
            setParams(next);
          }}
        />
        {epicId ? (
          <Badge
            $tone="primary"
            removeLabel="Remover filtro do épico"
            onRemove={() => {
              const next = new URLSearchParams(params);
              next.delete('epic');
              setParams(next);
            }}
          >
            Épico: {epic.data?.title ?? '…'}
          </Badge>
        ) : (
          board.description && <Muted>{board.description}</Muted>
        )}
      </Row>
      <RunnerOfflineBanner projectId={project.id} boardId={board.id} epicId={epicId} />
      <Board
        key={board.id}
        projectId={project.id}
        boardId={board.id}
        epicId={epicId}
        onOpenCard={openCard}
      />
      {creating && <CardFormDialog projectId={project.id} boardId={board.id} onClose={() => setCreating(false)} />}
    </>
  );
}
