import type { AnchorHTMLAttributes } from 'react';
import { Link, useInRouterContext } from 'react-router';
import styled, { css } from 'styled-components';

/** Variante visual de `Button`/`ButtonLink`. */
export type ButtonVariant = 'primary' | 'ghost' | 'danger';

/** Tamanho de `Button`/`ButtonLink`: `sm` compacto, `md` padrão e `icon` quadrado. */
export type ButtonSize = 'sm' | 'md' | 'icon';

/** Props puramente de estilo compartilhadas por `Button` e `ButtonLink`. */
export interface ButtonStyleProps {
  /** Variante visual; `primary` usa o azul da marca. Padrão: superfície elevada. */
  $variant?: ButtonVariant;
  /** Tamanho do controle. Padrão: `md` (padding 6px 12px, 14px). */
  $size?: ButtonSize;
}

/**
 * Estilos compartilhados por `Button` e `ButtonLink`.
 *
 * A base define `color` e `text-decoration: none` para que um `<Button as="a">`
 * não herde o azul e o sublinhado de `GlobalStyles`. Use este helper ao criar
 * novos controles que devam parecer botões.
 */
export const buttonStyles = css<ButtonStyleProps>`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  cursor: pointer;
  transition: border-color ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast};
  &:hover:not(:disabled) { border-color: ${({ theme }) => theme.colors.primary}; }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  ${({ $size = 'md', theme }) => {
    if ($size === 'sm') {
      return css`
        gap: 4px;
        padding: 2px 8px;
        font-size: ${theme.fontSize.sm};
      `;
    }
    if ($size === 'icon') {
      return css`
        gap: 0;
        width: 28px;
        height: 28px;
        padding: 0;
      `;
    }
    return css`
      font-size: ${theme.fontSize.base};
    `;
  }}
  ${({ $variant, theme }) =>
    $variant === 'primary' &&
    css`
      background: ${theme.colors.primary};
      border-color: ${theme.colors.primary};
      color: ${theme.colors.onPrimary};
      font-weight: 600;
    `}
  ${({ $variant, theme }) =>
    $variant === 'ghost' &&
    css`
      background: transparent;
      border-color: transparent;
      color: ${theme.colors.textMuted};
      &:hover:not(:disabled) { color: ${theme.colors.text}; }
    `}
  ${({ $variant, theme }) =>
    $variant === 'danger' &&
    css`
      color: ${theme.colors.danger};
      &:hover:not(:disabled) { border-color: ${theme.colors.danger}; }
    `}
`;

/**
 * Botão nativo com variantes e tamanhos do Design System.
 *
 * Aceita polimorfismo (`as="a"`, `as={Link}`): o visual permanece o mesmo e o
 * texto usa `theme.colors.text` em vez do azul de link global.
 */
export const Button = styled.button<ButtonStyleProps>`${buttonStyles}`;

/**
 * Link do `react-router` com a aparência exata de `Button`.
 *
 * Deve ser usado dentro de um Router; para destinos que podem estar fora dele,
 * prefira `SmartLink`.
 */
export const ButtonLink = styled(Link)<ButtonStyleProps>`${buttonStyles}`;

/** Props de `SmartLink`; `to` e `href` são aliases e `external` força o modo. */
export interface SmartLinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> {
  /** Destino de rota interna (alias de `href`). Quando ambos existem, `to` vence. */
  to?: string;
  /** Destino do link; `http(s):` e `mailto:` são detectados como externos. */
  href?: string;
  /**
   * Força o modo do link, ignorando a detecção pela URL: `true` abre em nova aba,
   * `false` renderiza como link interno.
   */
  external?: boolean;
}

const EXTERNAL_URL = /^(https?:|mailto:)/i;

/**
 * Link que decide sozinho entre `Link` do Router e `<a>`.
 *
 * URLs externas (`http(s):` ou `mailto:`) abrem em nova aba com
 * `rel="noopener noreferrer"`. Rotas internas usam `Link` quando há um Router;
 * fora dele, caem em `<a href>` para que componentes isolados não quebrem.
 */
export function SmartLink({ to, href, external, children, ...rest }: SmartLinkProps) {
  const inRouter = useInRouterContext();
  const destination = to ?? href ?? '';
  const isExternal = external ?? EXTERNAL_URL.test(destination);

  if (isExternal) {
    return (
      <a {...rest} href={destination} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  }

  if (inRouter) {
    return (
      <Link to={destination} {...rest}>
        {children}
      </Link>
    );
  }

  return (
    <a {...rest} href={destination}>
      {children}
    </a>
  );
}
