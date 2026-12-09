import { useState } from 'react';
import styled from 'styled-components';
import type { BoardColumn } from '../../types/api';
import { Button, ConfirmDialog, Select } from '../ui';

const Bar = styled.div`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(2)} ${({ theme }) => theme.space(3)};
  margin-bottom: ${({ theme }) => theme.space(2)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const Count = styled.span`
  font-size: ${({ theme }) => theme.fontSize.md};
  font-weight: 600;
  color: ${({ theme }) => theme.colors.text};
`;

interface Props {
  count: number;
  columns: BoardColumn[];
  pending?: boolean;
  onConfirmMove: (columnKey: string) => void;
  onRun: () => void;
  onCancel: () => void;
  onClear: () => void;
}

/**
 * Batch actions for the selected cards (feature 037, FR-016). A batch **move** asks for confirmation
 * naming the agent dispatch (Constitution II) and preserves the target column's `auto_advance`.
 */
export function BatchActionBar({ count, columns, pending, onConfirmMove, onRun, onCancel, onClear }: Props) {
  const [target, setTarget] = useState('');
  const [confirming, setConfirming] = useState(false);
  if (count === 0) return null;

  return (
    <Bar role="toolbar" aria-label="Ações em lote">
      <Count>{count} selecionado(s)</Count>
      <Select
        aria-label="Coluna de destino"
        value={target}
        onChange={(event) => setTarget(event.target.value)}
      >
        <option value="">Mover para…</option>
        {columns.map((column) => (
          <option key={column.key} value={column.key}>
            {column.name}
          </option>
        ))}
      </Select>
      <Button $variant="ghost" disabled={!target || pending} onClick={() => setConfirming(true)}>
        Mover
      </Button>
      <Button $variant="ghost" disabled={pending} onClick={onRun}>
        Executar
      </Button>
      <Button $variant="ghost" disabled={pending} onClick={onCancel}>
        Cancelar
      </Button>
      <Button $variant="ghost" onClick={onClear}>
        Limpar
      </Button>
      {confirming && (
        <ConfirmDialog
          title="Mover cards"
          message={`Mover ${count} card(s) dispara os agentes da coluna de destino. Continuar?`}
          confirmLabel="Mover e disparar"
          onConfirm={() => {
            setConfirming(false);
            onConfirmMove(target);
          }}
          onCancel={() => setConfirming(false)}
          pending={pending}
        />
      )}
    </Bar>
  );
}
