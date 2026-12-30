import styled, { css } from 'styled-components';
import { down } from '../../styles/theme';
import type { TextTone } from './typography';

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

/** Props puramente de estilo de `CardGrid`. */
export interface CardGridProps extends PlainListProps {
  /**
   * Modo de exibição: `'grid'` (padrão) mantém a grade responsiva; `'list'`
   * empilha em coluna preservando a identidade do `<ul>` e o estado dos itens.
   */
  $view?: 'grid' | 'list';
}

/**
 * Grade responsiva de cards, com a semântica e o reset de `PlainList`.
 *
 * Três colunas em telas largas, duas abaixo de `xl` (1100px) e uma abaixo
 * de `md` (720px). `$gap` usa os passos de `theme.space` e tem padrão `3`
 * (12px). Com `$view="list"`, alterna para coluna via CSS sem desmontar os
 * itens. Aceita `as="ol"` como `PlainList`.
 */
export const CardGrid = styled(PlainList)<CardGridProps>`
  ${({ $view = 'grid', $gap = 3, theme }) =>
    $view === 'grid'
      ? css`
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: ${theme.space($gap)};
          ${down('xl')} {
            grid-template-columns: repeat(2, minmax(0, 1fr));
          }
          ${down('md')} {
            grid-template-columns: minmax(0, 1fr);
          }
        `
      : css`
          display: flex;
          flex-direction: column;
          gap: ${theme.space($gap)};
        `}
`;

/** Props puramente de estilo de `BulletList`. */
export interface BulletListProps {
  /** Espaçamento entre itens em passos de 4px (`theme.space`). Omitido: sem gap. */
  $gap?: number;
  /** Cor semântica dos itens, com o mesmo mapa de `Text`; omitida, herda a cor do contexto. */
  $tone?: TextTone;
}

/**
 * Lista com marcadores nativos e indentação própria.
 *
 * Diferente de `PlainList`, mantém os marcadores (`list-style: revert`), zera a
 * margem e indenta com `theme.space(4)` para que os marcadores fiquem dentro do
 * contêiner. É polimórfica: `as="ol"` produz uma lista ordenada. `$gap` usa os
 * passos de `theme.space` e `$tone` reaproveita os tons de `Text`.
 */
export const BulletList = styled.ul<BulletListProps>`
  display: flex;
  flex-direction: column;
  list-style: revert;
  list-style-position: outside;
  margin: 0;
  padding-left: ${({ theme }) => theme.space(4)};
  ${({ $gap, theme }) =>
    $gap !== undefined &&
    css`
      gap: ${theme.space($gap)};
    `}
  ${({ $tone, theme }) =>
    $tone !== undefined &&
    css`
      color: ${$tone === 'default'
        ? theme.colors.text
        : $tone === 'muted'
          ? theme.colors.textMuted
          : theme.colors[$tone]};
    `}
`;
