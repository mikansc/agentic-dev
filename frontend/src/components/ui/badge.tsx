import type { HTMLAttributes } from 'react';
import styled, { css, keyframes, type DefaultTheme } from 'styled-components';

/** Tons semânticos compartilhados pelos selos de telemetria. */
export type StatusTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';

/** Menor diâmetro permitido para o ponto de `StatusDotBadge`, em pixels. */
const DOT_SIZE_MIN = 7;

/** Maior diâmetro permitido para o ponto de `StatusDotBadge`, em pixels. */
const DOT_SIZE_MAX = 8;

const pulse = keyframes`
  50% { opacity: 0.35; }
`;

/** Resolve a cor de um tom semântico a partir dos tokens de `theme.colors`. */
function toneColor(tone: StatusTone, theme: DefaultTheme): string {
  if (tone === 'neutral') return theme.colors.textMuted;
  return theme.colors[tone];
}

/** Mantém o ponto entre 7px e 8px, qualquer que seja o valor recebido. */
function normalizeDotSize(size: number): number {
  return Math.min(DOT_SIZE_MAX, Math.max(DOT_SIZE_MIN, size));
}

export interface StatusDotBadgeProps extends HTMLAttributes<HTMLSpanElement> {
  /**
   * Tom semântico do texto e do ponto: `neutral` (padrão), `info`, `success`,
   * `warning` ou `danger`. Não use os tons como decoração fora de telemetria.
   */
  $tone?: StatusTone;
  /**
   * Liga o pulso de opacidade (`1.2s ease-in-out infinite`) que sinaliza
   * execução em andamento. Desligado por padrão e neutralizado quando o
   * usuário pede menos movimento em `prefers-reduced-motion: reduce`.
   */
  $pulse?: boolean;
  /**
   * Diâmetro do ponto em pixels. Valores fora da faixa 7–8px são normalizados
   * para o limite mais próximo. Padrão: `7`.
   */
  $dotSize?: number;
}

/**
 * Selo de telemetria com ponto colorido e rótulo curto.
 *
 * É agnóstico de domínio: recebe apenas texto e um tom semântico, então serve
 * tanto para estados de card quanto para qualquer outro sinal operacional. O
 * ponto usa `currentColor`, acompanhando a cor do tom, e o pulso contínuo é
 * reservado a indicadores de execução ativa (`$pulse`), respeitando
 * `prefers-reduced-motion`.
 */
export const StatusDotBadge = styled.span<StatusDotBadgeProps>`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: ${({ $tone = 'neutral', theme }) => toneColor($tone, theme)};
  font-size: ${({ theme }) => theme.fontSize.xs};
  font-weight: 500;
  line-height: 1.4;
  white-space: nowrap;
  &::before {
    content: '';
    flex: none;
    width: ${({ $dotSize = DOT_SIZE_MIN }) => `${normalizeDotSize($dotSize)}px`};
    height: ${({ $dotSize = DOT_SIZE_MIN }) => `${normalizeDotSize($dotSize)}px`};
    border-radius: ${({ theme }) => theme.radii.full};
    background: currentColor;
    animation: ${({ $pulse }) => ($pulse ? css`${pulse} 1.2s ease-in-out infinite` : 'none')};
    @media (prefers-reduced-motion: reduce) {
      animation: none;
    }
  }
`;
