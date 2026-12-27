import styled, { css } from 'styled-components';

export type TextSize = 'xs' | 'sm' | 'md' | 'base';

/** Pesos numéricos aceitos por `Text`; omitir preserva o peso herdado. */
export type TextWeight = 400 | 500 | 600 | 700;

export type TextTone = 'default' | 'muted' | 'primary' | 'info' | 'success' | 'warning' | 'danger';

export interface TextProps {
  /** Escala do texto: `xs` (11px), `sm` (12px), `md` (13px, padrão) ou `base` (14px). */
  $size?: TextSize;
  /** Cor semântica do texto; `default` usa a tinta principal. Padrão: `default`. */
  $tone?: TextTone;
  /** Peso da fonte: `400`, `500`, `600` ou `700`. Omitido, herda o peso do contexto. */
  $weight?: TextWeight;
  /** Aplica a família monoespaçada (JetBrains Mono). */
  $mono?: boolean;
  /** Trunca em linhas com `line-clamp`; `true` usa 2 linhas ou informe o número desejado. */
  $clamp?: boolean | number;
  /** Trunca em uma única linha com elipse, sem quebrar o texto. */
  $truncate?: boolean;
  /** Alinha dígitos com `font-variant-numeric: tabular-nums`, útil em tabelas e métricas. */
  $numeric?: boolean;
  /** Fator de crescimento flexível quando usado dentro de um container flex. */
  $flex?: number | string;
  /** Controle de quebra de espaço em branco (`white-space`). */
  $whiteSpace?: 'normal' | 'nowrap' | 'pre' | 'pre-wrap' | 'pre-line';
  /** Controle de quebra de palavras longas (`overflow-wrap`). */
  $overflowWrap?: 'normal' | 'break-word' | 'anywhere';
  /** Alinhamento horizontal do texto (`text-align`). Omitido, herda do contexto. */
  $align?: 'left' | 'center' | 'right';
}

/** Texto de interface com escala, tom, monoespaçada e truncamento configuráveis. */
export const Text = styled.span<TextProps>`
  margin: 0;
  font-size: ${({ $size = 'md', theme }) => theme.fontSize[$size]};
  color: ${({ $tone = 'default', theme }) => {
    if ($tone === 'default') return theme.colors.text;
    if ($tone === 'muted') return theme.colors.textMuted;
    return theme.colors[$tone];
  }};
  ${({ $weight }) =>
    $weight !== undefined &&
    css`
      font-weight: ${$weight};
    `}
  ${({ $mono, theme }) =>
    $mono &&
    css`
      font-family: ${theme.font.mono};
    `}
  ${({ $clamp }) =>
    $clamp !== undefined &&
    $clamp !== false &&
    css`
      display: -webkit-box;
      -webkit-box-orient: vertical;
      -webkit-line-clamp: ${typeof $clamp === 'number' ? $clamp : 2};
      overflow: hidden;
    `}
  ${({ $truncate }) =>
    $truncate &&
    css`
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      min-width: 0;
    `}
  ${({ $numeric }) =>
    $numeric &&
    css`
      font-variant-numeric: tabular-nums;
    `}
  ${({ $flex }) =>
    $flex !== undefined &&
    css`
      flex: ${$flex};
    `}
  ${({ $whiteSpace }) =>
    $whiteSpace !== undefined &&
    css`
      white-space: ${$whiteSpace};
    `}
  ${({ $overflowWrap }) =>
    $overflowWrap !== undefined &&
    css`
      overflow-wrap: ${$overflowWrap};
    `}
  ${({ $align }) =>
    $align !== undefined &&
    css`
      text-align: ${$align};
    `}
`;

/** Especialização retrocompatível de `Text`: 12px na cor de texto secundário. */
export const Muted = styled(Text).attrs({ $size: 'sm', $tone: 'muted' } as const)``;

/** Props puramente de estilo de `InlineCode`. */
export interface InlineCodeProps {
  /** Força a quebra de palavras longas com `word-break: break-all` (ex.: hashes e caminhos). */
  $breakAll?: boolean;
}

/** Código inline com fundo elevado, raio pequeno e fonte monoespaçada. */
export const InlineCode = styled.code<InlineCodeProps>`
  padding: ${({ theme }) => `${theme.space(0.25)} ${theme.space(1)}`};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: ${({ theme }) => theme.fontSize.sm};
  ${({ $breakAll }) =>
    $breakAll &&
    css`
      word-break: break-all;
    `}
`;

/** Mensagem de erro em 13px, na cor `danger`, sem margem. */
export const ErrorText = styled.p`
  color: ${({ theme }) => theme.colors.danger};
  margin: 0;
  font-size: ${({ theme }) => theme.fontSize.md};
`;
