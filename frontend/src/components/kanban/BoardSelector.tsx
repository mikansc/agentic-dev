import styled from 'styled-components';
import type { Board } from '../../types/api';
import { Select } from '../ui';

/** The native DS select keeps keyboard, mobile and screen-reader behavior while matching the epic filter. */
const BoardSelect = styled(Select)`
  min-width: 150px;
  font-weight: 600;
`;

/** Which board the Kanban shows (feature 026); the default board is marked. */
export function BoardSelector({
  boards,
  value,
  onChange,
}: {
  boards: Board[];
  value: string;
  onChange: (board: Board) => void;
}) {
  return (
    <BoardSelect
      aria-label="Quadro"
      value={value}
      onChange={(e) => {
        const board = boards.find((b) => b.id === e.target.value);
        if (board) onChange(board);
      }}
    >
      {boards.map((board) => (
        <option key={board.id} value={board.id}>
          {board.name}
          {board.is_default ? ' (padrão)' : ''}
        </option>
      ))}
    </BoardSelect>
  );
}
