import styled, { css } from 'styled-components';
import { Stack } from '../ui';

/**
 * Superfície compartilhada pelas bolhas da conversa: mensagens do chat e o
 * indicador de "pensando". `$mine` alinha à direita e tinge com a cor da marca
 * a mensagem do usuário; sem ele, a bolha fica à esquerda sobre a superfície.
 */
export const ChatBubbleSurface = styled(Stack).attrs({ $gap: 1.5 })<{ $mine?: boolean }>`
  max-width: min(720px, 100%);
  padding: ${({ theme }) => `${theme.space(2.5)} ${theme.space(3.5)}`};
  border-radius: ${({ theme }) => theme.radii.md};
  border: 1px solid ${({ theme }) => theme.colors.border};
  ${({ $mine = false, theme }) =>
    $mine
      ? css`
          align-self: flex-end;
          background: ${theme.colors.primaryMuted};
          border-color: transparent;
        `
      : css`
          align-self: flex-start;
          background: ${theme.colors.surface};
        `}
`;
