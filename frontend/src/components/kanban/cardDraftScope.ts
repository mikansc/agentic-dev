/** The draft scope of the card form on a board; the Kanban and the epic shortcut build theirs from it. */
export function cardDraftScope(projectId: string, boardId?: string): string {
  return `card-form:${projectId}:${boardId ?? 'none'}`;
}
