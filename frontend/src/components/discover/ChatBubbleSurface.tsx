import styled, { css } from 'styled-components';

/**
 * Superfície compartilhada pelas bolhas da conversa: mensagens do chat e o
 * indicador de "pensando". `$mine` alinha à direita e tinge com a cor da marca
 * a mensagem do usuário; sem ele, a bolha fica à esquerda sobre a superfície.
 */
export const ChatBubbleSurface = styled.div<{ $mine?: boolean }>`
  max-width: min(720px, 100%);
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 14px;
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
