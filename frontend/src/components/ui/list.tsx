import styled, { css } from 'styled-components';

/** Converte um valor numérico de comprimento em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

export interface PlainListProps {
  /** Espaçamento entre itens em passos de 4px (`theme.space`). Omitido: sem gap. */
  $gap?: number;
  /** Separa os itens com uma linha entre eles, sem padding implícito. */
  $divided?: boolean;
  /** Adiciona contorno e raio de painel ao redor da lista. */
  $bordered?: boolean;
  /** Organiza os itens em linha (`flex-row`) em vez de coluna. */
  $inline?: boolean;
  /** Restaura os marcadores de lista (`list-style: revert`). */
  $bullets?: boolean;
  /** Altura máxima; números são interpretados como pixels e habilitam rolagem vertical. */
  $maxHeight?: string | number;
}

/**
 * Lista semântica sem o estilo nativo de `ul`/`ol`.
 *
 * Centraliza o reset (`list-style: none`, sem margem e sem padding) usado nas
 * páginas. `$divided` desenha separadores apenas entre itens — o primeiro
 * nunca recebe borda e o padding interno é responsabilidade de cada item.
 * Use `as="ol"` para uma lista ordenada; as props `$` não chegam ao DOM.
 */
export const PlainList = styled.ul<PlainListProps>`
  display: flex;
  flex-direction: column;
  list-style: none;
  margin: 0;
  padding: 0;
  ${({ $gap, theme }) =>
    $gap !== undefined &&
    css`
      gap: ${theme.space($gap)};
    `}
  ${({ $divided, theme }) =>
    $divided &&
    css`
      & > li + li {
        border-top: 1px solid ${theme.colors.border};
      }
    `}
  ${({ $bordered, theme }) =>
    $bordered &&
    css`
      border: 1px solid ${theme.colors.border};
      border-radius: ${theme.radii.md};
    `}
  ${({ $inline }) =>
    $inline &&
    css`
      flex-direction: row;
    `}
  ${({ $bullets }) =>
    $bullets &&
    css`
      list-style: revert;
    `}
  ${({ $maxHeight }) =>
    $maxHeight !== undefined &&
    css`
      max-height: ${cssLength($maxHeight)};
      overflow-y: auto;
    `}
`;
