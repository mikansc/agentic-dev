import type { BoardColumn, ColumnKey, ColumnRole } from '../types/api';

/** The board's column with `role`; a board has exactly one initial and one final column (issue #681). */
export function columnWithRole(columns: BoardColumn[] | undefined, role: ColumnRole): BoardColumn | undefined {
  return columns?.find((column) => column.role === role);
}

/** Whether `key` is the board's final column. False while the columns are not loaded. */
export function isFinalColumn(columns: BoardColumn[] | undefined, key: ColumnKey): boolean {
  return columns?.find((column) => column.key === key)?.role === 'final';
}
