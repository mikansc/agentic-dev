import { UserRound } from 'lucide-react';
import type { DetailsHTMLAttributes, HTMLAttributes, ReactNode } from 'react';
import styled, { css } from 'styled-components';

/** Converte um valor numérico de comprimento em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

const EmptyStateRoot = styled.div`
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => `${theme.space(6)} ${theme.space(4)}`};
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surface};
  text-align: center;
`;

const EmptyStateIcon = styled.div`
  display: inline-flex;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const EmptyStateTitle = styled.strong`
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize.lg};
  font-weight: 600;
`;

const EmptyStateDescription = styled.p`
  max-width: 420px;
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.md};
  line-height: 1.5;
`;

const EmptyStateAction = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  margin-top: ${({ theme }) => theme.space(1)};
`;

export interface EmptyStateProps extends Omit<HTMLAttributes<HTMLDivElement>, 'title'> {
  /** Título curto que nomeia o estado vazio. */
  title: ReactNode;
  /** Texto de apoio opcional explicando o que fazer a seguir. */
  description?: ReactNode;
  /** Ícone opcional, tratado como decorativo. */
  icon?: ReactNode;
  /** Ação opcional centralizada abaixo do texto, como um botão de criação. */
  action?: ReactNode;
}

/**
 * Bloco centrado para listas e telas sem conteúdo.
 *
 * Usa borda tracejada e superfície elevada para diferenciar o vazio de um
 * painel comum. O `icon` é decorativo; título e descrição carregam o
 * significado. Não define `role` para não anunciar o estado a cada render.
 */
export function EmptyState({ title, description, icon, action, children, ...rest }: EmptyStateProps) {
  return (
    <EmptyStateRoot {...rest}>
      {icon !== undefined && <EmptyStateIcon aria-hidden="true">{icon}</EmptyStateIcon>}
      <EmptyStateTitle>{title}</EmptyStateTitle>
      {description !== undefined && <EmptyStateDescription>{description}</EmptyStateDescription>}
      {children}
      {action !== undefined && <EmptyStateAction>{action}</EmptyStateAction>}
    </EmptyStateRoot>
  );
}

const LoadingStateRoot = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.md};
`;

export interface LoadingStateProps extends HTMLAttributes<HTMLDivElement> {
  /** Mensagem exibida e anunciada. Padrão: `Carregando…`. */
  label?: ReactNode;
}

/**
 * Indicador textual de carregamento com anúncio para leitores de tela.
 *
 * O `role="status"` (implícito `aria-live="polite"`) anuncia a mensagem sem
 * interromper o usuário. O conteúdo pode ser trocado por `children`; o padrão é
 * `Carregando…`.
 */
export function LoadingState({ label = 'Carregando…', children, role = 'status', ...rest }: LoadingStateProps) {
  return (
    <LoadingStateRoot role={role} {...rest}>
      {children ?? label}
    </LoadingStateRoot>
  );
}

/** Layouts aceitos por `DescriptionList`. */
export type DescriptionListLayout = 'rows' | 'grid' | 'inline';

export interface DescriptionListProps extends HTMLAttributes<HTMLDListElement> {
  /**
   * `rows` (padrão) mostra um par `dt`/`dd` por linha, em duas colunas; `grid`
   * distribui vários pares em colunas responsivas; `inline` flui os pares na
   * mesma linha, ideal para métricas compactas.
   */
  $layout?: DescriptionListLayout;
}

/**
 * Lista de descrição (`<dl>`) com três layouts de leitura.
 *
 * Espera pares `<dt>`/`<dd>`; os termos ficam em 12px no tom secundário
 * (`textMuted`) e os valores usam a tinta principal. Para `inline`, agrupe um
 * par em `<div>` para que ele não se separe na quebra de linha.
 */
export const DescriptionList = styled.dl<DescriptionListProps>`
  margin: 0;
  dt {
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: ${({ theme }) => theme.fontSize.sm};
  }
  dd {
    margin: 0;
    color: ${({ theme }) => theme.colors.text};
  }
  ${({ $layout = 'rows', theme }) => {
    if ($layout === 'grid') {
      return css`
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
        gap: ${theme.space(3)};
      `;
    }
    if ($layout === 'inline') {
      return css`
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: ${theme.space(1)} ${theme.space(3)};
        & > div {
          display: inline-flex;
          align-items: baseline;
          gap: ${theme.space(1)};
        }
      `;
    }
    return css`
      display: grid;
      grid-template-columns: max-content 1fr;
      gap: ${theme.space(1)} ${theme.space(4)};
    `;
  }}
`;

/** Props puramente de estilo de `CodeBlock`. */
export interface CodeBlockProps {
  /**
   * Altura máxima do bloco. Números são interpretados como pixels e habilitam
   * rolagem (`overflow: auto`). `none` desativa o limite e o override de overflow.
   */
  $maxHeight?: string | number;
  /** Quebra linhas longas (`white-space: pre-wrap; word-break: break-word`) em vez de rolar na horizontal. */
  $wrap?: boolean;
}

/**
 * Bloco de código em fonte monoespaçada sobre o fundo de terminal.
 *
 * Usa `terminalBg`, borda de 1px do tema e JetBrains Mono em 12px, com scroll
 * horizontal para linhas longas. O conteúdo é renderizado literalmente, então
 * quebras e espaços são preservados. `$maxHeight` limita a altura com rolagem;
 * `$wrap` troca o scroll horizontal por quebra de linha.
 */
export const CodeBlock = styled.pre<CodeBlockProps>`
  margin: 0;
  padding: ${({ theme }) => theme.space(3)};
  overflow-x: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.terminalBg};
  color: ${({ theme }) => theme.colors.text};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.6;
  white-space: pre;
  ${({ $maxHeight }) =>
    $maxHeight !== undefined &&
    $maxHeight !== 'none' &&
    css`
      max-height: ${cssLength($maxHeight)};
      overflow: auto;
    `}
  ${({ $wrap }) =>
    $wrap &&
    css`
      white-space: pre-wrap;
      word-break: break-word;
    `}
`;

/** Tamanhos de `Disclosure`: `sm` (12px) e `md` (13px). */
export type DisclosureSize = 'sm' | 'md';

export interface DisclosureProps extends DetailsHTMLAttributes<HTMLDetailsElement> {
  /** Conteúdo do `<summary>`; o restante dos filhos é revelado quando aberto. */
  summary: ReactNode;
  /** Tamanho do `summary`: `sm` (12px, padrão) ou `md` (13px). */
  $size?: DisclosureSize;
  /** `plain` (padrão) é o resumo solto; `panel` é um accordion com borda, fundo e corpo recuado. */
  $variant?: 'plain' | 'panel';
}

const DisclosureRoot = styled.details<{ $variant?: 'plain' | 'panel' }>`
  margin: 0;
  ${({ $variant, theme }) =>
    $variant === 'panel' &&
    css`
      border: 1px solid ${theme.colors.border};
      border-radius: ${theme.radii.sm};
      background: ${theme.colors.surface};
      > :not(summary) {
        padding: ${theme.space(1)} ${theme.space(3)} ${theme.space(3)};
      }
    `}
`;

const DisclosureSummary = styled.summary<{ $size?: DisclosureSize; $variant?: 'plain' | 'panel' }>`
  cursor: pointer;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ $size = 'sm', theme }) => theme.fontSize[$size]};
  ${({ $variant, theme }) =>
    $variant === 'panel' &&
    css`
      padding: ${theme.space(2)} ${theme.space(3)};
      color: ${theme.colors.text};
      font-weight: 600;
      border-radius: ${theme.radii.sm};
      &:focus-visible {
        outline: 2px solid ${theme.colors.primary};
        outline-offset: -2px;
      }
    `}
`;

/**
 * Disclosure nativo (`<details>`/`<summary>`) com resumo padronizado.
 *
 * Mantém o elemento nativo para preservar `open`, o toggle do navegador e o
 * evento `onToggle` — útil para carregar conteúdo sob demanda. O `summary`
 * recebe `cursor: pointer`, a cor `textMuted` e o tamanho `$size` (`sm` 12px
 * padrão ou `md` 13px); os demais filhos ficam no corpo revelável.
 */
export function Disclosure({ summary, $size = 'sm', $variant = 'plain', children, ...rest }: DisclosureProps) {
  return (
    <DisclosureRoot $variant={$variant} {...rest}>
      <DisclosureSummary $size={$size} $variant={$variant}>{summary}</DisclosureSummary>
      {children}
    </DisclosureRoot>
  );
}

/** Tamanhos de `Avatar`: `sm` (24px), `md` (32px) e `lg` (40px). */
export type AvatarSize = 'sm' | 'md' | 'lg';

const AVATAR_DIAMETERS: Record<AvatarSize, number> = { sm: 24, md: 32, lg: 40 };
const AVATAR_ICON_SIZES: Record<AvatarSize, number> = { sm: 14, md: 16, lg: 20 };

const AvatarRoot = styled.span<{ $size?: AvatarSize }>`
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: ${({ $size = 'md' }) => `${AVATAR_DIAMETERS[$size]}px`};
  height: ${({ $size = 'md' }) => `${AVATAR_DIAMETERS[$size]}px`};
  overflow: hidden;
  border-radius: ${({ theme }) => theme.radii.full};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
  img {
    display: block;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
`;

export interface AvatarProps extends HTMLAttributes<HTMLSpanElement> {
  /** URL da imagem; quando ausente, exibe o ícone `UserRound` como fallback. */
  src?: string | null;
  /**
   * Nome acessível do avatar. Com `src`, vira o `alt` da imagem; no fallback,
   * vira `aria-label` de uma imagem (`role="img"`). Vazio mantém decorativo.
   */
  alt?: string;
  /** Diâmetro do avatar: `sm` 24px, `md` 32px (padrão) ou `lg` 40px. */
  $size?: AvatarSize;
}

/**
 * Avatar circular com imagem ou fallback `UserRound`.
 *
 * Usa `radii.full` para o círculo e recorta a imagem em `object-fit: cover`.
 * Sem `src`, mostra o ícone de usuário; quando `alt` é informado, o fallback
 * recebe `role="img"` e `aria-label` para não perder o nome acessível.
 */
export function Avatar({ src, alt = '', $size = 'md', role, ...rest }: AvatarProps) {
  const fallbackLabel = !src && alt ? alt : undefined;

  return (
    <AvatarRoot
      $size={$size}
      role={role ?? (fallbackLabel ? 'img' : undefined)}
      aria-label={fallbackLabel}
      {...rest}
    >
      {src ? <img src={src} alt={alt} /> : <UserRound size={AVATAR_ICON_SIZES[$size]} aria-hidden="true" />}
    </AvatarRoot>
  );
}

const ProgressRoot = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1)};
  width: 100%;
`;

const ProgressTrack = styled.div`
  overflow: hidden;
  width: 100%;
  height: 6px;
  border-radius: ${({ theme }) => theme.radii.pill};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const ProgressFill = styled.div<{ $percent: number }>`
  width: ${({ $percent }) => `${$percent}%`};
  height: 100%;
  border-radius: inherit;
  background: ${({ theme }) => theme.colors.primary};
`;

export interface ProgressBarProps extends Omit<HTMLAttributes<HTMLDivElement>, 'role'> {
  /** Valor atual; é limitado ao intervalo `0..max`. */
  value: number;
  /** Valor máximo da escala. Padrão: `100`. */
  max?: number;
  /** Nome acessível da barra, anunciado como `aria-label`. */
  label?: string;
}

/**
 * Barra de progresso com semântica ARIA completa.
 *
 * O contêiner expõe `role="progressbar"` e `aria-valuenow`, `aria-valuemin` e
 * `aria-valuemax`; o valor é limitado entre zero e `max`, e `max` inválido cai
 * para 100. O preenchimento usa a cor `primary` sobre a superfície elevada.
 */
export function ProgressBar({ value, max = 100, label, ...rest }: ProgressBarProps) {
  const safeMax = max > 0 ? max : 100;
  const current = Math.min(safeMax, Math.max(0, value));
  const percent = (current / safeMax) * 100;

  return (
    <ProgressRoot
      role="progressbar"
      aria-valuenow={current}
      aria-valuemin={0}
      aria-valuemax={safeMax}
      aria-label={label}
      {...rest}
    >
      <ProgressTrack>
        <ProgressFill $percent={percent} />
      </ProgressTrack>
    </ProgressRoot>
  );
}
