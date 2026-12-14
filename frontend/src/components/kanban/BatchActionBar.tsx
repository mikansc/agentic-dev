import { useState, type RefObject } from 'react';
import type { BoardColumn } from '../../types/api';
import { Button, ConfirmDialog, Panel, Row, Select, Text } from '../ui';

interface Props {
  count: number;
  columns: BoardColumn[];
  pending?: boolean;
  onConfirmMove: (columnKey: string) => void;
  onRun: () => void;
  onCancel: () => void;
  onClear: () => void;
  /** Select every visible card (feature 038, FR-017). */
  onSelectAll?: () => void;
  /** Lets the command palette focus the target-column chooser for a selection move (feature 038). */
  targetSelectRef?: RefObject<HTMLSelectElement | null>;
}

/**
 * Batch actions for the selected cards (feature 037, FR-016). A batch **move** asks for confirmation
 * naming the agent dispatch (Constitution II) and preserves the target column's `auto_advance`.
 */
export function BatchActionBar({ count, columns, pending, onConfirmMove, onRun, onCancel, onClear, onSelectAll, targetSelectRef }: Props) {
  const [target, setTarget] = useState('');
  const [confirming, setConfirming] = useState(false);
  if (count === 0) return null;

  return (
    <Panel role="toolbar" aria-label="Ações em lote">
      <Row $gap={2} $align="center">
        <Text $weight={600}>{count} selecionado(s)</Text>
        {onSelectAll && (
          <Button $variant="ghost" onClick={onSelectAll}>
            Selecionar todos
          </Button>
        )}
        <Select
          ref={targetSelectRef}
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
      </Row>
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
    </Panel>
  );
}
