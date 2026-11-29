import { useMutation } from '@tanstack/react-query';
import { ArrowRightLeft } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useBoardColumns, useBoards } from '../../hooks/useBoards';
import { boardCardPath } from '../../routes/paths';
import { api, errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import {
  FINAL_COLUMN_KEY,
  INITIAL_COLUMN_KEY,
  type BoardColumn,
  type TaskCard,
} from '../../types/api';
import { useToast } from '../common/Toast';
import { Notice } from '../discover/DiscoverNotices';
import { Modal } from '../layout/Modal';

/** Columns that can receive a card from another board: every active one but the final (D7). */
export function targetColumns(columns: BoardColumn[]): BoardColumn[] {
  return columns.filter((column) => column.role !== 'final' && column.key !== FINAL_COLUMN_KEY);
}

/** Same key when the destination has it, else the Backlog, else the first eligible column (D12). */
export function preselectColumn(columns: BoardColumn[], current: string): string {
  const eligible = targetColumns(columns);
  if (eligible.some((column) => column.key === current)) return current;
  if (eligible.some((column) => column.key === INITIAL_COLUMN_KEY)) return INITIAL_COLUMN_KEY;
  return eligible[0]?.key ?? '';
}

/**
 * "Mover para outro quadro" (RF-01, RF-02, D12): picks another board of the project and one of its active
 * columns, preselecting the column with the card's key. A running card needs an explicit confirmation and
 * only then the move interrupts its job (`force`); the dialog closes and the origin board stays on screen.
 */
export function MoveCardDialog({ card, onClose }: { card: TaskCard; onClose: () => void }) {
  const { showToast } = useToast();
  const boards = useBoards(card.project_id);
  const otherBoards = (boards.data ?? []).filter((board) => board.id !== card.board_id);
  const [chosenBoardId, setChosenBoardId] = useState('');
  const boardId = otherBoards.some((board) => board.id === chosenBoardId) ? chosenBoardId : (otherBoards[0]?.id ?? '');
  const columns = useBoardColumns(boardId || undefined);
  const eligible = targetColumns(columns.data?.columns ?? []);
  const [chosenColumn, setChosenColumn] = useState('');
  const column = eligible.some((c) => c.key === chosenColumn)
    ? chosenColumn
    : preselectColumn(eligible, card.column);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const move = useMutation({
    mutationFn: (force: boolean) => api.moveCard(card.id, column, { boardId, force }),
    onSuccess: (moved) => {
      // D8: the toast announces the new key; the old one must not appear anywhere.
      const destination = boards.data?.find((board) => board.id === moved.board_id);
      const prefix = destination && !destination.is_default ? destination.prefix : null;
      showToast({
        message: destination
          ? `Card ${moved.key} movido para o quadro ${destination.name}.`
          : `Card ${moved.key} movido para outro quadro.`,
        // D11: without the destination board loaded there is no address to link to.
        action: destination
          ? { label: 'Abrir card no destino', to: boardCardPath(card.project_id, moved.id, prefix) }
          : undefined,
      });
      onClose();
    },
    onError: (err) => {
      // The card started running after the dialog opened: ask before interrupting the job.
      if (errorCode(err) === 'job_running' && !confirming) {
        setConfirming(true);
        return;
      }
      setError(errorMessage(err));
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!boardId || !column) return;
    setError(null);
    if (card.status === 'running' && !confirming) {
      setConfirming(true);
      return;
    }
    move.mutate(card.status === 'running' || confirming);
  };

  const confirm = () => {
    setError(null);
    move.mutate(true);
  };

  return (
    <Modal title="Mover para outro quadro" onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {boards.isLoading ? (
          <Muted>Carregando quadros…</Muted>
        ) : boards.error ? (
          <ErrorText role="alert">{errorMessage(boards.error)}</ErrorText>
        ) : otherBoards.length === 0 ? (
          <Muted>Não há outro quadro neste projeto.</Muted>
        ) : (
          <>
            <Label>
              Quadro
              <Input
                as="select"
                value={boardId}
                autoFocus
                onChange={(event) => {
                  setChosenBoardId(event.target.value);
                  setChosenColumn('');
                }}
              >
                {otherBoards.map((board) => (
                  <option key={board.id} value={board.id}>
                    {board.name}
                  </option>
                ))}
              </Input>
            </Label>
            <Label>
              Coluna
              <Input
                as="select"
                value={column}
                disabled={eligible.length === 0}
                onChange={(event) => setChosenColumn(event.target.value)}
              >
                {eligible.map((target) => (
                  <option key={target.key} value={target.key}>
                    {target.name}
                  </option>
                ))}
              </Input>
            </Label>
            {confirming && (
              <Notice role="status">
                Um agente está executando neste card. Mover para outro quadro interrompe o job atual.
                Deseja continuar?
              </Notice>
            )}
          </>
        )}
        {error && <ErrorText role="alert">{error}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          {confirming ? (
            <Button $variant="danger" type="button" onClick={confirm} disabled={move.isPending}>
              <ArrowRightLeft size={14} /> Mover mesmo assim
            </Button>
          ) : (
            <Button
              $variant="primary"
              type="submit"
              disabled={!boardId || !column || move.isPending}
            >
              <ArrowRightLeft size={14} /> Mover
            </Button>
          )}
        </Row>
      </form>
    </Modal>
  );
}
