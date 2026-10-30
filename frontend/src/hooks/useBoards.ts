import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import type { Board } from '../types/api';
import { queryKeys } from './useWebSocket';

/** The project's Kanban boards, the default first (feature 026). */
export function useBoards(projectId: string) {
  return useQuery({ queryKey: queryKeys.boards(projectId), queryFn: () => api.listBoards(projectId) });
}

/** Active columns of a board, in order; disabled until the board is known. */
export function useBoardColumns(boardId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.boardColumns(boardId ?? ''),
    queryFn: () => api.getBoardColumns(boardId as string),
    enabled: !!boardId,
  });
}

/** Agents of each column of a board; disabled until the board is known. */
export function useBoardPipeline(boardId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.boardPipeline(boardId ?? ''),
    queryFn: () => api.getBoardPipeline(boardId as string),
    enabled: !!boardId,
  });
}

export function defaultBoard(boards: Board[] | undefined): Board | undefined {
  return boards?.find((b) => b.is_default);
}

/** The board with `prefix` (case-insensitive), as in `?board=SPEC` and /settings/boards/SPEC. */
export function boardByPrefix(boards: Board[] | undefined, prefix: string | null | undefined): Board | undefined {
  if (!prefix) return undefined;
  const wanted = prefix.toUpperCase();
  return boards?.find((b) => b.prefix === wanted);
}
