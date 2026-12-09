import type { Board } from '../../types/api';
import { SelectMenu } from '../ui';

/**
 * The board name without the project name the location bar already shows (feature 038, FR-008 /
 * SC-005): a default board is stored as "Kanban - <projeto>", so its distinguishing part is extracted.
 */
export function boardLabel(name: string, projectName?: string): string {
  if (!projectName) return name;
  const stripped = name.replace(projectName, '').replace(/[\s\-–—·|]+/g, ' ').trim();
  return stripped || name;
}

/** Which board the Kanban shows (feature 026); the default board is marked with a separate "padrão" chip. */
export function BoardSelector({
  boards,
  value,
  onChange,
  projectName,
}: {
  boards: Board[];
  value: string;
  onChange: (board: Board) => void;
  projectName?: string;
}) {
  return (
    <SelectMenu
      ariaLabel="Quadro"
      value={value}
      width={200}
      options={boards.map((board) => ({
        value: board.id,
        label: boardLabel(board.name, projectName),
        description: board.is_default ? 'padrão' : null,
      }))}
      onChange={(id) => {
        const board = boards.find((b) => b.id === id);
        if (board) onChange(board);
      }}
    />
  );
}
