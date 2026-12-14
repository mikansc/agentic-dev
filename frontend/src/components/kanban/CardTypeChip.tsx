import styled from 'styled-components';
import { CARD_TYPE_LABELS, type CardType } from '../../types/api';
import { Row } from '../ui';

const Chip = styled(Row).attrs({ as: 'span', $gap: 0, $wrap: false })<{ $type: CardType }>`
  display: inline-flex;
  padding: ${({ theme }) => `${theme.space(0.25)} ${theme.space(1.75)}`};
  border-radius: ${({ theme }) => theme.radii.pill};
  background: ${({ theme, $type }) => theme.colors.cardType[$type].background};
  color: ${({ theme, $type }) => theme.colors.cardType[$type].text};
  font-size: ${({ theme }) => theme.fontSize['2xs']};
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: 0.02em;
  white-space: nowrap;
`;

interface Props {
  type: CardType;
}

/**
 * Chip with the card type in pt-BR (D8). The visible text and the `aria-label` carry the type, so the
 * color reinforces it without being the only signal. It is deliberately separate from the `Package`
 * icon that marks a link to an epic: the icon stays in the title row, the chip in the key row.
 */
export function CardTypeChip({ type }: Props) {
  const label = CARD_TYPE_LABELS[type];
  return (
    <Chip $type={type} role="note" aria-label={`Tipo: ${label}`} data-type={type}>
      {label}
    </Chip>
  );
}
