import styled from 'styled-components';
import type { Board } from '../../types/api';

const Select = styled.select`
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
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
    <Select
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
    </Select>
  );
}
