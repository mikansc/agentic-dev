import { X } from 'lucide-react';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import styled, { css } from 'styled-components';
import { Button } from './button';
import { Input, Label } from './form';
import { Row } from './layout';
import { ErrorText, Text } from './typography';

/** Larguras de `Modal` em pixels, por chave de `$size`. */
const MODAL_WIDTHS = { sm: '440px', md: '600px', lg: '960px' } as const;

/** Tamanho de `Modal`: `sm` (440px), `md` (600px) ou `lg` (960px). */
export type ModalSize = keyof typeof MODAL_WIDTHS;

/** Converte um comprimento numérico em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

/** Posição vertical do `Backdrop`: `center` centra o diálogo, `top` o aproxima do topo. */
export type BackdropPlacement = 'center' | 'top';

/** Props puramente de estilo de `Backdrop`. */
export interface BackdropProps {
  /** `center` centraliza na viewport; `top` usa `padding-top: 12vh`. Padrão: `center`. */
  $placement?: BackdropPlacement;
}

/**
 * Superfície de fundo que cobre a viewport atrás de um diálogo.
 *
 * Usa os tokens `theme.colors.backdrop` e `theme.zIndex.modal`. Com
 * `$placement="top"` (paleta de comandos) alinha o conteúdo ao topo com
 * `12vh` de respiro; no padrão (`center`) centraliza em uma grade.
 */
export const Backdrop = styled.div<BackdropProps>`
  position: fixed;
  inset: 0;
  background: ${({ theme }) => theme.colors.backdrop};
  z-index: ${({ theme }) => theme.zIndex.modal};
  ${({ $placement = 'center', theme }) =>
    $placement === 'top'
      ? css`
          display: flex;
          align-items: flex-start;
          justify-content: center;
          padding-top: 12vh;
        `
      : css`
          display: grid;
          place-items: center;
          padding: ${theme.space(4)};
        `}
`;

/** Props puramente de estilo de `Dialog`. */
export interface DialogProps {
  /**
   * Largura máxima base do diálogo: `sm` (440px), `md` (600px) ou `lg` (960px).
   * Padrão: `md`. O `Modal` continua passando `lg` por padrão.
   */
  $size?: ModalSize;
  /**
   * Limite adicional de largura, aplicado como `max-width`; números são
   * interpretados como pixels e strings passam intactas.
   */
  $maxWidth?: string | number;
}

/**
 * Superfície do diálogo do Design System, despida de comportamento.
 *
 * Centraliza a largura em `$size` (padrão `md`), limita a altura a `90vh`,
 * empilha o conteúdo em coluna e aceita `$maxWidth` para casos como a paleta
 * de comandos. O foco, o empilhamento e a restauração ficam a cargo de quem
 * usa o `Dialog` (o `Modal` implementa esse comportamento).
 */
export const Dialog = styled.div<DialogProps>`
  width: min(${({ $size = 'md' }) => MODAL_WIDTHS[$size]}, 100%);
  ${({ $maxWidth }) =>
    $maxWidth !== undefined &&
    css`
      max-width: ${cssLength($maxWidth)};
    `}
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.lg};
  box-shadow: ${({ theme }) => theme.shadow};
  &:focus-visible { outline: none; }
`;

const Header = styled.header`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(4)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  h2 { margin: 0; font-size: ${({ theme }) => theme.fontSize.xl}; flex: 1; }
`;

const Body = styled.div`
  padding: ${({ theme }) => theme.space(4)};
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]';

interface OpenModal {
  dialog: HTMLElement | null;
  opener: HTMLElement | null;
  /** The modal the opener lives in: a swap removes the opener with it, so focus goes back to where that one came from. */
  openedFrom: OpenModal | undefined;
}

/** Open modals, oldest first: only the last one reacts to the keyboard, since nested ones share the same window. */
const openModals: OpenModal[] = [];

function trackOpener(): OpenModal {
  const active = document.activeElement;
  // Focus on the body has no opener to go back to: a submit button disabled while saving drops it there, for one.
  const opener = active instanceof HTMLElement && active !== document.body ? active : null;
  return { dialog: null, opener, openedFrom: openModals.filter((m) => !opener || m.dialog?.contains(opener)).at(-1) };
}

function restoreFocus(closed: OpenModal) {
  // Focus anywhere else means something took it on purpose, such as the modal that replaced this one.
  if (document.activeElement && document.activeElement !== document.body) return;
  let origin: OpenModal | undefined = closed;
  while (origin && !origin.opener?.isConnected) origin = origin.openedFrom;
  const target = origin?.opener ?? null;
  const top = openModals.at(-1)?.dialog;
  (top && !top.contains(target) ? top : target)?.focus();
}

function cycleTab(e: KeyboardEvent, dialog: HTMLElement) {
  const focusable = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.tabIndex >= 0);
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  const outside = !dialog.contains(active);
  if (e.shiftKey && (outside || active === dialog || active === first)) {
    e.preventDefault();
    last?.focus();
  } else if (!e.shiftKey && (outside || active === last)) {
    e.preventDefault();
    first?.focus();
  }
}

export interface ModalProps {
  /** Título exibido no cabeçalho e usado como nome acessível do diálogo. */
  title: string;
  /** Chamado ao clicar no backdrop, no botão de fechar ou pressionar `Escape`. */
  onClose: () => void;
  /** Conteúdo do corpo do modal. */
  children: ReactNode;
  /**
   * Largura máxima do diálogo: `sm` (440px), `md` (600px) ou `lg` (960px).
   * Padrão: `lg`, preservando os modais existentes.
   */
  $size?: ModalSize;
}

/**
 * Diálogo modal com focus trap, restauração de foco e pilha de modais aninhados.
 *
 * Só o modal do topo da pilha responde a `Escape` e `Tab`, então vários modais
 * podem conviver na mesma janela sem disputar o teclado. O foco volta para o
 * elemento que abriu o modal quando ele fecha, exceto se outro elemento já
 * tomou o foco de propósito. Sob `StrictMode`, o efeito é remontado sem fechar
 * o modal, e o foco não é roubado de volta. A largura vem de `$size` e o
 * backdrop e o empilhamento usam os tokens `theme.colors.backdrop` e
 * `theme.zIndex.modal`.
 */
export function Modal({ title, onClose, children, $size = 'lg' }: ModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  // Read while rendering: a child's autoFocus runs before any effect, which would already see the focus inside.
  const [modal] = useState(trackOpener);

  useEffect(() => {
    const dialog = dialogRef.current!;
    modal.dialog = dialog;
    openModals.push(modal);
    if (!dialog.contains(document.activeElement)) dialog.focus();
    return () => {
      openModals.splice(openModals.indexOf(modal), 1);
      // Still in the DOM means StrictMode is replaying the effect, not a close.
      if (!dialog.isConnected) restoreFocus(modal);
    };
  }, [modal]);

  // Apart from the effect above: callers pass onClose inline, and rerunning that one would reorder the stack on each render.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Closing can flush between two listeners of one event, making the modal below the top: defaultPrevented stops it.
      if (e.defaultPrevented || openModals.at(-1) !== modal) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'Tab') {
        cycleTab(e, modal.dialog!);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modal, onClose]);

  return (
    <Backdrop onClick={onClose}>
      <Dialog
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        $size={$size}
        onClick={(e) => e.stopPropagation()}
      >
        <Header>
          <h2>{title}</h2>
          <Button $variant="ghost" onClick={onClose} aria-label="Fechar">
            <X size={16} />
          </Button>
        </Header>
        <Body>{children}</Body>
      </Dialog>
    </Backdrop>
  );
}

export interface ConfirmDialogProps {
  /** Título do diálogo e nome acessível. */
  title: string;
  /** Mensagem principal, normalmente texto simples sobre a ação a confirmar. */
  message: ReactNode;
  /** Texto do botão de confirmação. */
  confirmLabel: string;
  /** Chamado ao confirmar a ação. */
  onConfirm: () => void;
  /** Chamado ao cancelar pelo botão, pelo backdrop ou por `Escape`. */
  onCancel: () => void;
  /** Desabilita a confirmação enquanto a ação está em andamento. */
  pending?: boolean;
  /** Usa a variante de perigo no botão de confirmação. */
  danger?: boolean;
  /** Erro da ação, anunciado em `role="alert"` abaixo da mensagem. */
  error?: string | null;
  /** Conteúdo adicional entre a mensagem e os botões. */
  children?: ReactNode;
  /** Ícone opcional exibido antes do texto de confirmação. */
  confirmIcon?: ReactNode;
  /** Rótulo de uma terceira opção, entre Cancelar e o botão principal; só aparece junto de `onSecondary`. */
  secondaryLabel?: string;
  /** Chamado ao acionar a opção secundária; o diálogo não se fecha sozinho. */
  onSecondary?: () => void;
}

/**
 * Confirmação simples de uma ação, com mensagem, erro e botões de ação.
 *
 * Mantém a compatibilidade das props do componente e usa `$size="sm"` (440px)
 * para uma proporção mais ergonômica. `children` permite detalhar a mensagem e
 * `confirmIcon` acompanha o rótulo do botão principal e `secondaryLabel`/`onSecondary`
 * acrescentam uma opção entre Cancelar e o botão principal.
 */
export function ConfirmDialog({
  title,
  message,
  confirmLabel,
  onConfirm,
  onCancel,
  pending,
  danger,
  error,
  children,
  confirmIcon,
  secondaryLabel,
  onSecondary,
}: ConfirmDialogProps) {
  return (
    <Modal title={title} onClose={onCancel} $size="sm">
      <Text $size="md" $tone="muted">{message}</Text>
      {children}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel}>
          Cancelar
        </Button>
        {secondaryLabel && onSecondary && (
          <Button type="button" onClick={onSecondary}>
            {secondaryLabel}
          </Button>
        )}
        <Button type="button" $variant={danger ? 'danger' : 'primary'} onClick={onConfirm} disabled={pending}>
          {confirmIcon}
          {confirmLabel}
        </Button>
      </Row>
    </Modal>
  );
}

export interface TypedConfirmDialogProps {
  /** Título do diálogo e nome acessível. */
  title: string;
  /** Texto de apoio exibido antes do campo de confirmação. */
  description?: ReactNode;
  /** Conteúdo adicional exibido entre a descrição e o campo. */
  children?: ReactNode;
  /** Texto exato que libera a confirmação; `null` bloqueia a ação. */
  expectedText: string | null;
  /** Rótulo do campo de digitação. */
  inputLabel: ReactNode;
  /** Texto do botão de confirmação. */
  confirmLabel: string;
  /** Ícone opcional exibido antes do texto de confirmação. */
  confirmIcon?: ReactNode;
  /** Recebe o texto digitado quando a confirmação é acionada. */
  onConfirm: (typed: string) => void;
  /** Chamado ao cancelar pelo botão, pelo backdrop ou por `Escape`. */
  onCancel: () => void;
  /** Desabilita a confirmação e o campo enquanto a ação está em andamento. */
  pending?: boolean;
  /** Erro da ação, anunciado em `role="alert"`. */
  error?: string | null;
  /** Explica por que a ação está bloqueada; quando definido, exibe o aviso em `role="status"`. */
  blockedMessage?: ReactNode;
}

/** Aviso exibido quando `expectedText` é `null` e nenhum `blockedMessage` foi informado. */
export const TYPED_CONFIRM_BLOCKED_MESSAGE =
  'Não foi possível identificar o texto de confirmação: a ação está bloqueada.';

/**
 * Confirmação destrutiva que exige digitar um texto exato para liberar a ação.
 *
 * O botão de confirmação só habilita quando `typed.trim()` é igual a
 * `expectedText.trim()`. Quando `expectedText` é `null` ou `blockedMessage` está
 * definido, o campo não é exibido e o motivo aparece em uma região
 * `role="status"`, anunciada por leitores de tela. `onConfirm` recebe o texto
 * digitado sem normalização.
 */
export function TypedConfirmDialog({
  title,
  description,
  children,
  expectedText,
  inputLabel,
  confirmLabel,
  confirmIcon,
  onConfirm,
  onCancel,
  pending,
  error,
  blockedMessage,
}: TypedConfirmDialogProps) {
  const inputId = useId();
  const [typed, setTyped] = useState('');
  const blocked = expectedText === null || blockedMessage !== undefined;
  const matches = expectedText !== null && typed.trim() === expectedText.trim();

  return (
    <Modal title={title} onClose={onCancel} $size="sm">
      {description && <Text $size="md" $tone="muted">{description}</Text>}
      {children}
      {blocked ? (
        <ErrorText role="status">{blockedMessage ?? TYPED_CONFIRM_BLOCKED_MESSAGE}</ErrorText>
      ) : (
        <Label htmlFor={inputId}>
          {inputLabel}
          <Input
            id={inputId}
            value={typed}
            autoComplete="off"
            spellCheck={false}
            autoFocus
            disabled={pending}
            onChange={(event) => setTyped(event.target.value)}
          />
        </Label>
      )}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel}>
          Cancelar
        </Button>
        <Button
          type="button"
          $variant="danger"
          onClick={() => onConfirm(typed)}
          disabled={blocked || !matches || pending}
        >
          {confirmIcon}
          {confirmLabel}
        </Button>
      </Row>
    </Modal>
  );
}
