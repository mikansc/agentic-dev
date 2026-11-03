import { CheckCircle2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { defaultBoard, useBoards } from '../../hooks/useBoards';
import { Button, ErrorText, Label, Muted, Row } from '../../styles/ui';
import type { Epic } from '../../types/api';
import { Modal } from '../layout/Modal';

const Select = styled.select`
  padding: 6px 8px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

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
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (boardId) onConfirm(boardId);
  };
  return (
    <Modal title={`Aprovar "${epic.title}"`} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Muted>
          Aprovar registra quem aprovou e prepara o épico: feature branch com as ADRs, PR de feature e os cards das
          decisões no Backlog do quadro escolhido.
        </Muted>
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
        {error && <ErrorText role="alert">{error}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={!boardId || pending}>
            <CheckCircle2 size={14} /> Aprovar épico
          </Button>
        </Row>
      </form>
    </Modal>
  );
}
