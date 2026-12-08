import styled, { css } from 'styled-components';

export type TextSize = 'xs' | 'sm' | 'md';

export type TextTone = 'default' | 'muted' | 'primary' | 'info' | 'success' | 'warning' | 'danger';

export interface TextProps {
  /** Escala do texto: `xs` (11px), `sm` (12px) ou `md` (13px, padrão). */
  $size?: TextSize;
  /** Cor semântica do texto; `default` usa a tinta principal. Padrão: `default`. */
  $tone?: TextTone;
  /** Aplica a família monoespaçada (JetBrains Mono). */
  $mono?: boolean;
  /** Trunca em linhas com `line-clamp`; `true` usa 2 linhas ou informe o número desejado. */
  $clamp?: boolean | number;
}

/** Texto de interface com escala, tom, monoespaçada e truncamento configuráveis. */
export const Text = styled.span<TextProps>`
  font-size: ${({ $size = 'md', theme }) => theme.fontSize[$size]};
  color: ${({ $tone = 'default', theme }) => {
    if ($tone === 'default') return theme.colors.text;
    if ($tone === 'muted') return theme.colors.textMuted;
    return theme.colors[$tone];
  }};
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
`;

/** Especialização retrocompatível de `Text`: 12px na cor de texto secundário. */
export const Muted = styled(Text).attrs({ $size: 'sm', $tone: 'muted' } as const)``;

/** Código inline com fundo elevado, raio pequeno e fonte monoespaçada. */
export const InlineCode = styled.code`
  padding: 1px 4px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: ${({ theme }) => theme.fontSize.sm};
`;

/** Mensagem de erro em 13px, na cor `danger`, sem margem. */
export const ErrorText = styled.p`
  color: ${({ theme }) => theme.colors.danger};
  margin: 0;
  font-size: ${({ theme }) => theme.fontSize.md};
`;
