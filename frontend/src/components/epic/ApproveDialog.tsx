import { CheckCircle2 } from 'lucide-react';
import { useState } from 'react';
import { defaultBoard, useBoards } from '../../hooks/useBoards';
import type { Epic } from '../../types/api';
import { ConfirmDialog, Label, Select } from '../ui';

interface Props {
  epic: Epic;
  pending: boolean;
  error: string | null;
  onConfirm: (boardId: string) => void;
  onClose: () => void;
}

/** "Aprovar épico": asks which board receives the cards, the default one preselected (FR-019). */
export function ApproveDialog({ epic, pending, error, onConfirm, onClose }: Props) {
  const boards = useBoards(epic.project_id);
  const [chosen, setChosen] = useState<string | null>(null);
  const boardId = chosen ?? epic.target_board_id ?? defaultBoard(boards.data)?.id ?? '';
  return (
    <ConfirmDialog
      title={`Aprovar "${epic.title}"`}
      message="Aprovar registra quem aprovou e prepara o épico: feature branch com as ADRs, PR de feature e os cards das decisões no Backlog do quadro escolhido."
      confirmLabel="Aprovar épico"
      confirmIcon={<CheckCircle2 size={14} aria-hidden />}
      pending={!boardId || pending}
      error={error}
      onConfirm={() => onConfirm(boardId)}
      onCancel={onClose}
    >
      <Label>
        Quadro dos cards
        <Select value={boardId} onChange={(e) => setChosen(e.target.value)} disabled={!boards.data}>
          {(boards.data ?? []).map((board) => (
            <option key={board.id} value={board.id}>
              {board.name}
              {board.is_default ? ' (padrão)' : ''}
            </option>
          ))}
        </Select>
      </Label>
    </ConfirmDialog>
  );
}
