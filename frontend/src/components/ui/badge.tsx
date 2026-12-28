import { X } from 'lucide-react';
import type { HTMLAttributes } from 'react';
import styled, { css, keyframes, type DefaultTheme } from 'styled-components';

/** Tons semânticos compartilhados pelos selos de telemetria. */
export type StatusTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';

/** Tons de `Badge`: os semânticos mais `primary`, reservado a tags de marca. */
export type BadgeTone = StatusTone | 'primary';

/** Variantes visuais de `Badge`: fundo tingido (`subtle`) ou contorno (`outline`). */
export type BadgeVariant = 'subtle' | 'outline';

/** Tamanhos de `Badge`: `sm` (11px) e `md` (12px). */
export type BadgeSize = 'sm' | 'md';

/** Menor diâmetro permitido para o ponto de `StatusDotBadge`, em pixels. */
const DOT_SIZE_MIN = 7;

/** Maior diâmetro permitido para o ponto de `StatusDotBadge`, em pixels. */
const DOT_SIZE_MAX = 8;

/** Opacidade do fundo tingido das variantes `subtle`. */
const SUBTLE_ALPHA = 0.14;

const pulse = keyframes`
  50% { opacity: 0.35; }
`;

/** Resolve a cor de um tom semântico a partir dos tokens de `theme.colors`. */
function toneColor(tone: StatusTone | 'primary', theme: DefaultTheme): string {
  if (tone === 'neutral') return theme.colors.textMuted;
  return theme.colors[tone];
}

/** Aplica transparência a um token hexadecimal de `theme.colors`. */
function withAlpha(hex: string, alpha: number): string {
  const value = hex.replace('#', '');
  const red = Number.parseInt(value.slice(0, 2), 16);
  const green = Number.parseInt(value.slice(2, 4), 16);
  const blue = Number.parseInt(value.slice(4, 6), 16);
  return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
}

/** Fundo do selo: tingido em `subtle`, transparente em `outline`. */
function badgeBackground(tone: BadgeTone, variant: BadgeVariant, theme: DefaultTheme): string {
  if (variant === 'outline') return 'transparent';
  if (tone === 'neutral') return theme.colors.surfaceRaised;
  if (tone === 'primary') return theme.colors.primaryMuted;
  return withAlpha(theme.colors[tone], SUBTLE_ALPHA);
}

/** Borda do selo: contorno tonal em `outline`, quase invisível em `subtle`. */
function badgeBorder(tone: BadgeTone, variant: BadgeVariant, theme: DefaultTheme): string {
  if (variant === 'outline' || tone === 'neutral') {
    return tone === 'neutral' ? theme.colors.border : toneColor(tone, theme);
  }
  return 'transparent';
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
  gap: ${({ theme }) => theme.space(1.25)};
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

export interface BadgeStyleProps {
  /** Tom semântico do selo. Padrão: `neutral`. */
  $tone?: BadgeTone;
  /** Variante visual: fundo tingido (`subtle`, padrão) ou contorno (`outline`). */
  $variant?: BadgeVariant;
  /** Usa a família monoespaçada para chaves, slugs e identificadores. */
  $mono?: boolean;
  /** Tamanho do selo: `sm` (11px, padrão) ou `md` (12px). */
  $size?: BadgeSize;
  /** Exibe um ponto de 7px em `currentColor` antes do texto, no gap da pílula. */
  $dot?: boolean;
  /**
   * Anima o ponto com o pulso de opacidade (`1.2s ease-in-out infinite`).
   * Só tem efeito com `$dot` e é neutralizado em `prefers-reduced-motion: reduce`.
   */
  $pulse?: boolean;
}

const BadgeRoot = styled.span<BadgeStyleProps>`
  display: inline-flex;
  align-items: center;
  gap: ${({ $size = 'sm', theme }) => ($size === 'md' ? theme.space(1.5) : theme.space(1))};
  padding: ${({ $size = 'sm', theme }) =>
    $size === 'md' ? `${theme.space(0.75)} ${theme.space(2.5)}` : `${theme.space(0.5)} ${theme.space(2)}`};
  border-radius: ${({ theme }) => theme.radii.pill};
  border: 1px solid ${({ $tone = 'neutral', $variant = 'subtle', theme }) => badgeBorder($tone, $variant, theme)};
  background: ${({ $tone = 'neutral', $variant = 'subtle', theme }) => badgeBackground($tone, $variant, theme)};
  color: ${({ $tone = 'neutral', theme }) => toneColor($tone, theme)};
  font-size: ${({ $size = 'sm', theme }) => ($size === 'md' ? theme.fontSize.sm : theme.fontSize.xs)};
  font-weight: 500;
  line-height: 1.4;
  white-space: nowrap;
  ${({ $mono, theme }) =>
    $mono &&
    css`
      font-family: ${theme.font.mono};
      letter-spacing: 0.01em;
    `}
  ${({ $dot, $pulse, theme }) =>
    $dot &&
    css`
      &::before {
        content: '';
        flex: none;
        width: 7px;
        height: 7px;
        border-radius: ${theme.radii.full};
        background: currentColor;
        animation: ${$pulse ? css`${pulse} 1.2s ease-in-out infinite` : 'none'};
        @media (prefers-reduced-motion: reduce) {
          animation: none;
        }
      }
    `}
`;

const RemoveButton = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  margin: ${({ theme }) => `${theme.space(-0.5)} ${theme.space(-0.5)} ${theme.space(-0.5)} 0`};
  padding: 0;
  border: 0;
  border-radius: ${({ theme }) => theme.radii.full};
  background: transparent;
  color: inherit;
  cursor: pointer;
  &:hover {
    opacity: 0.75;
  }
  &:focus-visible {
    outline: 2px solid currentColor;
    outline-offset: 1px;
  }
`;

export interface BadgeProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'onRemove'> {
  /**
   * Tom semântico: `neutral` (padrão), `primary`, `info`, `success`, `warning`
   * ou `danger`. Tons operacionais representam estado, não decoração.
   */
  $tone?: BadgeTone;
  /** Variante visual: fundo tingido (`subtle`, padrão) ou contorno (`outline`). */
  $variant?: BadgeVariant;
  /** Usa a família monoespaçada para chaves, slugs e identificadores. */
  $mono?: boolean;
  /** Tamanho do selo: `sm` (11px, padrão) ou `md` (12px). */
  $size?: BadgeSize;
  /** Exibe um ponto de 7px em `currentColor` antes do texto, no gap da pílula. */
  $dot?: boolean;
  /**
   * Anima o ponto com o pulso de opacidade (`1.2s ease-in-out infinite`).
   * Só tem efeito com `$dot` e é neutralizado em `prefers-reduced-motion: reduce`.
   */
  $pulse?: boolean;
  /** Quando informado, exibe um botão acessível de remoção com ícone de fechar. */
  onRemove?: () => void;
  /** Nome acessível do botão de remoção. Padrão: `Remover`. */
  removeLabel?: string;
}

/**
 * Selo em formato de pílula com tons, variantes, monoespaçada, ponto e remoção opcionais.
 *
 * `subtle` tinge o fundo a partir dos tokens de `theme.colors`; `outline` deixa
 * o fundo transparente e desenha apenas o contorno tonal. `$dot` acrescenta um
 * ponto de 7px em `currentColor` no gap da pílula, e `$pulse` reaproveita o
 * pulso de `StatusDotBadge`, respeitando `prefers-reduced-motion`. Quando
 * `onRemove` é informado, o selo ganha um botão interno com `aria-label` em
 * pt-BR (padrão `Remover`) que interrompe a propagação do clique para não
 * acionar o contêiner clicável ao redor. Não usa `box-shadow`, mantendo o
 * repouso achatado.
 */
export function Badge({
  $tone = 'neutral',
  $variant = 'subtle',
  $mono = false,
  $size = 'sm',
  $dot = false,
  $pulse = false,
  onRemove,
  removeLabel = 'Remover',
  children,
  ...rest
}: BadgeProps) {
  return (
    <BadgeRoot
      $tone={$tone}
      $variant={$variant}
      $mono={$mono}
      $size={$size}
      $dot={$dot}
      $pulse={$pulse}
      {...rest}
    >
      {children}
      {onRemove && (
        <RemoveButton
          type="button"
          aria-label={removeLabel}
          onClick={(event) => {
            event.stopPropagation();
            onRemove();
          }}
        >
          <X size={12} aria-hidden="true" />
        </RemoveButton>
      )}
    </BadgeRoot>
  );
}

/** Chave de uma das 8 cores categóricas de `theme.colors.agentTag`, igual ao valor gravado pela API. */
export type AgentTagColor = keyof DefaultTheme['colors']['agentTag'];

/** Cor de uma tag; uma chave desconhecida cai em `slate` em vez de quebrar a renderização. */
function agentTagPair(color: string, theme: DefaultTheme) {
  const palette: Record<string, DefaultTheme['colors']['agentTag'][AgentTagColor]> = theme.colors.agentTag;
  return palette[color] ?? theme.colors.agentTag.slate;
}

interface AgentTagStyleProps {
  $color: string;
  $dot: boolean;
}

const AgentTagRoot = styled(BadgeRoot)<AgentTagStyleProps>`
  border-color: transparent;
  background: ${({ $color, theme }) => agentTagPair($color, theme).background};
  color: ${({ $color, theme }) => agentTagPair($color, theme).text};
  font-family: ${({ theme }) => theme.font.body};
`;

export interface AgentTagBadgeProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'onRemove' | 'color'> {
  /** Cor categórica da tag, uma das chaves de `theme.colors.agentTag`. */
  $color: AgentTagColor | (string & {});
  /** Exibe o ponto colorido antes do nome. Padrão: `true`. */
  $dot?: boolean;
  /** Tamanho do selo: `sm` (11px, padrão) ou `md` (12px). */
  $size?: BadgeSize;
  /** Quando informado, exibe um botão acessível de remoção com ícone de fechar. */
  onRemove?: () => void;
  /** Nome acessível do botão de remoção. Padrão: `Remover`. */
  removeLabel?: string;
}

/**
 * Pílula categórica de tag de agente (D2).
 *
 * Usa as cores de `theme.colors.agentTag`, o ponto `$dot` em `currentColor` e a fonte `Inter` (nunca
 * monoespaçada), o que a distingue dos selos operacionais de `Badge`, que carregam estado do sistema.
 * `onRemove` acrescenta o mesmo botão de remoção de `Badge`.
 */
export function AgentTagBadge({
  $color,
  $dot = true,
  $size = 'sm',
  onRemove,
  removeLabel = 'Remover',
  children,
  ...rest
}: AgentTagBadgeProps) {
  return (
    <AgentTagRoot $color={$color} $dot={$dot} $size={$size} {...rest}>
      {children}
      {onRemove && (
        <RemoveButton
          type="button"
          aria-label={removeLabel}
          onClick={(event) => {
            event.stopPropagation();
            onRemove();
          }}
        >
          <X size={12} aria-hidden="true" />
        </RemoveButton>
      )}
    </AgentTagRoot>
  );
}
