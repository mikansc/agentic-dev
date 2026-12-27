import { ConfirmDialog } from '../ui';
import type { CardMove } from './useCardMove';

interface Props {
  cardMove: CardMove;
}

/** The confirmation shown when a move was refused because an agent is running on the card. */
export function InterruptMoveDialog({ cardMove }: Props) {
  const { pendingInterrupt } = cardMove;
  if (!pendingInterrupt) return null;
  return (
    <ConfirmDialog
      title="Interromper execução"
      message={`Um agente está executando em "${pendingInterrupt.card.title}". Deseja interromper o job atual e mover o card?`}
      confirmLabel="Interromper e mover"
      onConfirm={cardMove.confirmInterrupt}
      onCancel={cardMove.cancelInterrupt}
      pending={cardMove.isPending}
      danger
    />
  );
}
