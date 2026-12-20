import type { MouseEvent } from 'react';
import type { TaskCard } from '../../types/api';
import { InsetCard, Muted, Text } from '../ui';

/** Formata a data de arquivamento em pt-BR no fuso do navegador. */
export function formatFinishedAt(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

interface FinishedCardProps {
  card: TaskCard;
  onOpen: (card: TaskCard) => void;
}

/**
 * Card finalizado (arquivado), somente leitura: um botão nativo que abre o
 * `LogViewer`. Não expõe arraste, checkbox de execução agêntica nem ações de
 * edição, movimentação, execução ou arquivamento.
 */
export function FinishedCard({ card, onOpen }: FinishedCardProps) {
  function handleClick(event: MouseEvent<HTMLElement>) {
    // O Modal captura o elemento ativo ao abrir e devolve o foco ao fechar; focar o botão
    // garante que cliques que não o focam (ex.: Safari) também restaurem o foco no card.
    event.currentTarget.focus();
    onOpen(card);
  }

  return (
    <li>
      <InsetCard
        as="button"
        type="button"
        $width="100%"
        $gap={2}
        $align="stretch"
        $interactive
        onClick={handleClick}
      >
        <Text $size="sm" $tone="muted" $weight={600} $mono>
          {card.key}
        </Text>
        <Text $size="base" $weight={600} $overflowWrap="anywhere">
          {card.title}
        </Text>
        <Muted>Finalizado em {formatFinishedAt(card.archived_at)}</Muted>
      </InsetCard>
    </li>
  );
}
