import { X } from 'lucide-react';
import type { HTMLAttributes, ReactNode } from 'react';
import styled, { type DefaultTheme } from 'styled-components';

/** Tons semânticos aceitos por `Notice`. */
export type NoticeTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';

/** Papéis ARIA permitidos: `alert` para urgência e `status` para avisos. */
export type NoticeRole = 'alert' | 'status';

/** Opacidade do fundo tingido dos avisos semânticos. */
const TINT_ALPHA = 0.1;

/** Resolve a cor de um tom a partir dos tokens de `theme.colors`. */
function toneColor(tone: NoticeTone, theme: DefaultTheme): string {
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

/** Fundo do aviso: superfície elevada no neutro e tinta tonal nos demais. */
function noticeBackground(tone: NoticeTone, theme: DefaultTheme): string {
  if (tone === 'neutral') return theme.colors.surfaceRaised;
  return withAlpha(theme.colors[tone], TINT_ALPHA);
}

/** Borda do aviso: regra neutra no tom neutro e cor semântica nos demais. */
function noticeBorder(tone: NoticeTone, theme: DefaultTheme): string {
  return tone === 'neutral' ? theme.colors.border : toneColor(tone, theme);
}

export interface NoticeStyleProps {
  /** Tom semântico do aviso. Padrão: `neutral`. */
  $tone?: NoticeTone;
  /** Usa borda tracejada para indicar estado pendente ou provisório. */
  $dashed?: boolean;
}

const NoticeRoot = styled.div<NoticeStyleProps>`
  display: flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(3)}`};
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px ${({ $dashed }) => ($dashed ? 'dashed' : 'solid')}
    ${({ $tone = 'neutral', theme }) => noticeBorder($tone, theme)};
  background: ${({ $tone = 'neutral', theme }) => noticeBackground($tone, theme)};
  color: ${({ $tone = 'neutral', theme }) => toneColor($tone, theme)};
  font-size: ${({ theme }) => theme.fontSize.md};
  line-height: 1.5;
  a {
    color: inherit;
    font-weight: 600;
  }
`;

const IconSlot = styled.span`
  display: inline-flex;
  flex: none;
  align-items: center;
  min-height: 20px;
`;

const Body = styled.div`
  flex: 1;
  min-width: 0;
`;

const ActionSlot = styled.div`
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: ${({ theme }) => theme.space(1)};
  margin-left: auto;
`;

const DismissButton = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  padding: ${({ theme }) => theme.space(0.5)};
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

export interface NoticeProps extends Omit<HTMLAttributes<HTMLDivElement>, 'role'> {
  /**
   * Tom semântico: `neutral` (padrão), `info`, `success`, `warning` ou
   * `danger`. Tons operacionais comunicam estado, não decoração.
   */
  $tone?: NoticeTone;
  /** Usa borda tracejada para indicar estado pendente ou provisório. */
  $dashed?: boolean;
  /** Ícone opcional, marcado como decorativo; o texto do aviso carrega o significado. */
  icon?: ReactNode;
  /** Ação opcional alinhada à direita, como um link de configuração. */
  action?: ReactNode;
  /** Quando informado, exibe um botão acessível de descarte no slot de ação. */
  onDismiss?: () => void;
  /** Nome acessível do botão de descarte. Padrão: `Fechar aviso`. */
  dismissLabel?: string;
  /**
   * Papel ARIA anunciado por leitores de tela. Padrão: `alert` para `danger`
   * e `status` para os demais tons; pode ser sobrescrito explicitamente.
   */
  role?: NoticeRole;
}

/**
 * Aviso inline com tom semântico, ícone, ação e descarte opcionais.
 *
 * Mantém o repouso achatado (*Flat-At-Rest*): não aplica `box-shadow` nem
 * animação. O papel ARIA segue o tom por padrão — `alert` para `danger` e
 * `status` para os demais — e pode ser sobrescrito via `role`. O `icon` é
 * tratado como decorativo para não duplicar o anúncio do texto. Com
 * `onDismiss`, o slot de ação ganha um botão `type="button"` de fechar, com
 * nome acessível em pt-BR (padrão `Fechar aviso`) e foco visível.
 */
export function Notice({
  $tone = 'neutral',
  $dashed = false,
  icon,
  action,
  onDismiss,
  dismissLabel = 'Fechar aviso',
  role,
  children,
  ...rest
}: NoticeProps) {
  return (
    <NoticeRoot
      role={role ?? ($tone === 'danger' ? 'alert' : 'status')}
      $tone={$tone}
      $dashed={$dashed}
      {...rest}
    >
      {icon !== undefined && <IconSlot aria-hidden="true">{icon}</IconSlot>}
      <Body>{children}</Body>
      {(action !== undefined || onDismiss !== undefined) && (
        <ActionSlot>
          {action}
          {onDismiss !== undefined && (
            <DismissButton type="button" aria-label={dismissLabel} onClick={onDismiss}>
              <X size={14} aria-hidden="true" />
            </DismissButton>
          )}
        </ActionSlot>
      )}
    </NoticeRoot>
  );
}
